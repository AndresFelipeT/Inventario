"""Conexión a SQLite, creación del esquema y migraciones simples.

El número de versión del esquema se guarda en ``PRAGMA user_version``.
Cada elemento de ``MIGRACIONES`` lleva la base de la versión ``i`` a ``i + 1``;
para cambiar el esquema en el futuro basta con añadir un elemento al final.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from inventario import config

_ESQUEMA_V1 = """
CREATE TABLE productos (
    codigo        INTEGER PRIMARY KEY,
    producto      TEXT    NOT NULL CHECK (trim(producto) <> ''),
    saldo_inicial REAL    NOT NULL DEFAULT 0,
    bodega        TEXT
);

CREATE TABLE costos (
    codigo INTEGER PRIMARY KEY
           REFERENCES productos (codigo) ON UPDATE CASCADE ON DELETE CASCADE,
    costo  REAL NOT NULL
);

CREATE TABLE movimientos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ISO 'YYYY-MM-DD'. El '+0 days' normaliza días imposibles (02-30 → 03-02),
    -- de modo que la comparación también los rechaza.
    fecha         TEXT    NOT NULL CHECK (date(fecha, '+0 days') IS fecha),
    codigo        INTEGER NOT NULL
                  REFERENCES productos (codigo) ON UPDATE CASCADE ON DELETE RESTRICT,
    entrada       REAL    NOT NULL DEFAULT 0 CHECK (entrada >= 0),
    salida        REAL    NOT NULL DEFAULT 0 CHECK (salida >= 0),
    observaciones TEXT,
    CHECK (entrada > 0 OR salida > 0)
);

CREATE INDEX ix_movimientos_codigo ON movimientos (codigo);
CREATE INDEX ix_movimientos_fecha  ON movimientos (fecha);

-- Equivalente a tResumen: se calcula siempre, nunca se almacena.
CREATE VIEW v_resumen AS
SELECT
    p.codigo                                                   AS codigo,
    p.producto                                                 AS producto,
    COALESCE(m.entradas, 0)                                    AS entradas_totales,
    COALESCE(m.salidas, 0)                                     AS salidas_totales,
    COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0)
        + p.saldo_inicial                                      AS disponible,
    COALESCE(c.costo, 0)                                       AS costo_unitario,
    (COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0) + p.saldo_inicial)
        * COALESCE(c.costo, 0)                                 AS valor_inventario,
    COALESCE(p.bodega, '')                                     AS bodega
FROM productos AS p
LEFT JOIN (
    SELECT codigo, SUM(entrada) AS entradas, SUM(salida) AS salidas
    FROM movimientos
    GROUP BY codigo
) AS m ON m.codigo = p.codigo
LEFT JOIN costos AS c ON c.codigo = p.codigo;
"""

# Versión 2: un mismo código puede estar en varias bodegas.
# - productos:   catálogo (código y nombre, comunes a todas las bodegas).
# - existencias: un producto en una bodega, con su saldo inicial (columna «Sistema»).
# - movimientos: cada entrada/salida indica también su bodega.
# - costos:      sin cambios (un costo por producto, igual en todas las bodegas).
# Los datos de la versión 1 se conservan: cada producto queda en su bodega, o en
# «Sin bodega» si no tenía ninguna.
_ESQUEMA_V2 = f"""
CREATE TEMP TABLE _productos_v1 AS SELECT * FROM productos;
CREATE TEMP TABLE _movimientos_v1 AS SELECT * FROM movimientos;
DROP VIEW v_resumen;
DROP TABLE movimientos;
DROP TABLE productos;

CREATE TABLE productos (
    codigo   INTEGER PRIMARY KEY,
    producto TEXT    NOT NULL CHECK (trim(producto) <> '')
);

CREATE TABLE existencias (
    codigo        INTEGER NOT NULL
                  REFERENCES productos (codigo) ON UPDATE CASCADE ON DELETE CASCADE,
    bodega        TEXT    NOT NULL CHECK (trim(bodega) <> ''),
    saldo_inicial REAL    NOT NULL DEFAULT 0,
    PRIMARY KEY (codigo, bodega)
);

CREATE TABLE movimientos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha         TEXT    NOT NULL CHECK (date(fecha, '+0 days') IS fecha),
    codigo        INTEGER NOT NULL,
    bodega        TEXT    NOT NULL,
    entrada       REAL    NOT NULL DEFAULT 0 CHECK (entrada >= 0),
    salida        REAL    NOT NULL DEFAULT 0 CHECK (salida >= 0),
    observaciones TEXT,
    CHECK (entrada > 0 OR salida > 0),
    -- Solo en una bodega donde el producto existe; esa existencia no se puede
    -- borrar mientras tenga movimientos.
    FOREIGN KEY (codigo, bodega) REFERENCES existencias (codigo, bodega)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

INSERT INTO productos (codigo, producto)
    SELECT codigo, producto FROM _productos_v1;
INSERT INTO existencias (codigo, bodega, saldo_inicial)
    SELECT codigo, COALESCE(NULLIF(trim(bodega), ''), '{config.BODEGA_SIN}'), saldo_inicial
    FROM _productos_v1;
INSERT INTO movimientos (id, fecha, codigo, bodega, entrada, salida, observaciones)
    SELECT m.id, m.fecha, m.codigo,
           COALESCE(NULLIF(trim(p.bodega), ''), '{config.BODEGA_SIN}'),
           m.entrada, m.salida, m.observaciones
    FROM _movimientos_v1 AS m JOIN _productos_v1 AS p ON p.codigo = m.codigo;
DROP TABLE _productos_v1;
DROP TABLE _movimientos_v1;

CREATE INDEX ix_movimientos_existencia ON movimientos (codigo, bodega);
CREATE INDEX ix_movimientos_fecha      ON movimientos (fecha);

-- Equivalente a tResumen, ahora una fila por producto y bodega.
CREATE VIEW v_resumen AS
SELECT
    e.codigo                                                   AS codigo,
    p.producto                                                 AS producto,
    COALESCE(m.entradas, 0)                                    AS entradas_totales,
    COALESCE(m.salidas, 0)                                     AS salidas_totales,
    COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0)
        + e.saldo_inicial                                      AS disponible,
    COALESCE(c.costo, 0)                                       AS costo_unitario,
    (COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0) + e.saldo_inicial)
        * COALESCE(c.costo, 0)                                 AS valor_inventario,
    e.bodega                                                   AS bodega
FROM existencias AS e
JOIN productos AS p ON p.codigo = e.codigo
LEFT JOIN (
    SELECT codigo, bodega, SUM(entrada) AS entradas, SUM(salida) AS salidas
    FROM movimientos
    GROUP BY codigo, bodega
) AS m ON m.codigo = e.codigo AND m.bodega = e.bodega
LEFT JOIN costos AS c ON c.codigo = e.codigo;
"""


# Versión 3: cierres de mes (sección «Inventario Mes»).
# - cierres:             un mes cerrado ('AAAA-MM'), en orden.
# - cierre_existencias:  la foto de cada producto en cada bodega al cerrar (nombre,
#                        cantidades y costo de ese momento; costo NULL = «-»).
# - cierre_movimientos:  los movimientos del mes, sacados de REGISTRO (con su id
#                        original, para poder deshacer el último cierre).
# Sin claves foráneas hacia productos: el historial se conserva aunque después se
# borre, renombre o cambie de código un producto.
_ESQUEMA_V3 = """
CREATE TABLE cierres (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    mes          TEXT    NOT NULL UNIQUE
                 CHECK (mes GLOB '[0-9][0-9][0-9][0-9]-[01][0-9]'),
    fecha_cierre TEXT    NOT NULL
);

CREATE TABLE cierre_existencias (
    cierre_id     INTEGER NOT NULL REFERENCES cierres (id) ON DELETE CASCADE,
    codigo        INTEGER NOT NULL,
    producto      TEXT    NOT NULL,
    bodega        TEXT    NOT NULL,
    saldo_inicial REAL    NOT NULL,
    entradas      REAL    NOT NULL,
    salidas       REAL    NOT NULL,
    disponible    REAL    NOT NULL,
    costo         REAL,
    PRIMARY KEY (cierre_id, codigo, bodega)
);

CREATE TABLE cierre_movimientos (
    cierre_id     INTEGER NOT NULL REFERENCES cierres (id) ON DELETE CASCADE,
    id            INTEGER NOT NULL,
    fecha         TEXT    NOT NULL,
    codigo        INTEGER NOT NULL,
    bodega        TEXT    NOT NULL,
    entrada       REAL    NOT NULL,
    salida        REAL    NOT NULL,
    observaciones TEXT,
    PRIMARY KEY (cierre_id, id)
);
CREATE INDEX ix_cierre_movimientos_existencia
    ON cierre_movimientos (cierre_id, codigo, bodega);
"""

# Versión 4: el código de producto pasa de número a TEXTO (letras, números y
# - . / _, en mayúsculas; lo valida ``servicios.normalizar_codigo``). Se rehacen las
# tablas que lo usan; los códigos existentes (1001) quedan como texto ('1001').
_ESQUEMA_V4 = """
CREATE TEMP TABLE _p   AS SELECT * FROM productos;
CREATE TEMP TABLE _e   AS SELECT * FROM existencias;
CREATE TEMP TABLE _c   AS SELECT * FROM costos;
CREATE TEMP TABLE _m   AS SELECT * FROM movimientos;
CREATE TEMP TABLE _ce  AS SELECT * FROM cierre_existencias;
CREATE TEMP TABLE _cm  AS SELECT * FROM cierre_movimientos;
DROP VIEW v_resumen;
DROP TABLE cierre_movimientos;
DROP TABLE cierre_existencias;
DROP TABLE movimientos;
DROP TABLE costos;
DROP TABLE existencias;
DROP TABLE productos;

CREATE TABLE productos (
    codigo   TEXT PRIMARY KEY NOT NULL CHECK (codigo <> '' AND codigo = upper(codigo)),
    producto TEXT NOT NULL CHECK (trim(producto) <> '')
);

CREATE TABLE existencias (
    codigo        TEXT NOT NULL
                  REFERENCES productos (codigo) ON UPDATE CASCADE ON DELETE CASCADE,
    bodega        TEXT NOT NULL CHECK (trim(bodega) <> ''),
    saldo_inicial REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (codigo, bodega)
);

CREATE TABLE costos (
    codigo TEXT PRIMARY KEY NOT NULL
           REFERENCES productos (codigo) ON UPDATE CASCADE ON DELETE CASCADE,
    costo  REAL NOT NULL
);

CREATE TABLE movimientos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha         TEXT NOT NULL CHECK (date(fecha, '+0 days') IS fecha),
    codigo        TEXT NOT NULL,
    bodega        TEXT NOT NULL,
    entrada       REAL NOT NULL DEFAULT 0 CHECK (entrada >= 0),
    salida        REAL NOT NULL DEFAULT 0 CHECK (salida >= 0),
    observaciones TEXT,
    CHECK (entrada > 0 OR salida > 0),
    FOREIGN KEY (codigo, bodega) REFERENCES existencias (codigo, bodega)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE cierre_existencias (
    cierre_id     INTEGER NOT NULL REFERENCES cierres (id) ON DELETE CASCADE,
    codigo        TEXT    NOT NULL,
    producto      TEXT    NOT NULL,
    bodega        TEXT    NOT NULL,
    saldo_inicial REAL    NOT NULL,
    entradas      REAL    NOT NULL,
    salidas       REAL    NOT NULL,
    disponible    REAL    NOT NULL,
    costo         REAL,
    PRIMARY KEY (cierre_id, codigo, bodega)
);

CREATE TABLE cierre_movimientos (
    cierre_id     INTEGER NOT NULL REFERENCES cierres (id) ON DELETE CASCADE,
    id            INTEGER NOT NULL,
    fecha         TEXT    NOT NULL,
    codigo        TEXT    NOT NULL,
    bodega        TEXT    NOT NULL,
    entrada       REAL    NOT NULL,
    salida        REAL    NOT NULL,
    observaciones TEXT,
    PRIMARY KEY (cierre_id, id)
);

INSERT INTO productos SELECT CAST(codigo AS TEXT), producto FROM _p;
INSERT INTO existencias SELECT CAST(codigo AS TEXT), bodega, saldo_inicial FROM _e;
INSERT INTO costos SELECT CAST(codigo AS TEXT), costo FROM _c;
INSERT INTO movimientos (id, fecha, codigo, bodega, entrada, salida, observaciones)
    SELECT id, fecha, CAST(codigo AS TEXT), bodega, entrada, salida, observaciones FROM _m;
INSERT INTO cierre_existencias
    SELECT cierre_id, CAST(codigo AS TEXT), producto, bodega, saldo_inicial, entradas,
           salidas, disponible, costo FROM _ce;
INSERT INTO cierre_movimientos
    SELECT cierre_id, id, fecha, CAST(codigo AS TEXT), bodega, entrada, salida,
           observaciones FROM _cm;
-- El contador de ids de movimientos sigue por encima de todo id usado (también los
-- archivados en cierres): al deshacer un cierre vuelven con su id y no debe chocar.
DELETE FROM sqlite_sequence WHERE name = 'movimientos';
INSERT INTO sqlite_sequence (name, seq)
    SELECT 'movimientos', MAX(id) FROM (SELECT id FROM _m UNION ALL SELECT id FROM _cm)
    HAVING MAX(id) IS NOT NULL;
DROP TABLE _p;
DROP TABLE _e;
DROP TABLE _c;
DROP TABLE _m;
DROP TABLE _ce;
DROP TABLE _cm;

CREATE INDEX ix_movimientos_existencia ON movimientos (codigo, bodega);
CREATE INDEX ix_movimientos_fecha      ON movimientos (fecha);
CREATE INDEX ix_cierre_movimientos_existencia
    ON cierre_movimientos (cierre_id, codigo, bodega);

CREATE VIEW v_resumen AS
SELECT
    e.codigo                                                   AS codigo,
    p.producto                                                 AS producto,
    COALESCE(m.entradas, 0)                                    AS entradas_totales,
    COALESCE(m.salidas, 0)                                     AS salidas_totales,
    COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0)
        + e.saldo_inicial                                      AS disponible,
    COALESCE(c.costo, 0)                                       AS costo_unitario,
    (COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0) + e.saldo_inicial)
        * COALESCE(c.costo, 0)                                 AS valor_inventario,
    e.bodega                                                   AS bodega
FROM existencias AS e
JOIN productos AS p ON p.codigo = e.codigo
LEFT JOIN (
    SELECT codigo, bodega, SUM(entrada) AS entradas, SUM(salida) AS salidas
    FROM movimientos
    GROUP BY codigo, bodega
) AS m ON m.codigo = e.codigo AND m.bodega = e.bodega
LEFT JOIN costos AS c ON c.codigo = e.codigo;
"""

MIGRACIONES: list[str] = [_ESQUEMA_V1, _ESQUEMA_V2, _ESQUEMA_V3, _ESQUEMA_V4]


def conectar(ruta: str | Path = config.DB_PATH) -> sqlite3.Connection:
    """Abre la base con claves foráneas activas. ``":memory:"`` sirve para tests."""
    if str(ruta) != ":memory:":
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ruta)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def version_esquema(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def crear_esquema(conn: sqlite3.Connection) -> None:
    """Crea o actualiza el esquema. Se puede llamar varias veces sin efecto.

    Cada migración va en su propia transacción: si falla, la base queda como estaba.
    Las claves foráneas se desactivan mientras tanto (las migraciones rehacen tablas,
    y borrar una tabla con ellas activas borraría en cascada, p. ej., los costos) y
    se comprueban al final con ``foreign_key_check`` antes de confirmar.
    """
    actual = version_esquema(conn)
    if actual >= len(MIGRACIONES):
        return
    # No se puede cambiar dentro de una transacción: va antes del BEGIN.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for numero, script in enumerate(MIGRACIONES[actual:], start=actual + 1):
            try:
                conn.executescript(f"BEGIN;\n{script}")
                rotas = conn.execute("PRAGMA foreign_key_check").fetchall()
                if rotas:
                    raise sqlite3.IntegrityError(
                        f"La migración a la versión {numero} dejó {len(rotas)} "
                        "referencias rotas; no se aplicó."
                    )
                conn.execute(f"PRAGMA user_version = {numero}")
                conn.commit()
            except sqlite3.Error:
                if conn.in_transaction:
                    conn.rollback()
                raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
