"""Acceso a datos: resumen, productos por bodega (con su costo) y movimientos.

Modelo (esquema v2):
- Un **producto** (código + nombre) puede estar en varias **bodegas**; cada una con
  su saldo inicial. En la sección PRODUCTO cada fila es «un producto en una bodega».
- El nombre y el costo son comunes a todas las bodegas del producto.
- Cada movimiento pertenece a una bodega donde el producto existe.
- **Cierre de mes** (sección «Inventario Mes»): guarda la foto de cada producto en
  cada bodega y los movimientos del mes; el disponible pasa a ser el nuevo saldo
  inicial y REGISTRO queda solo con lo posterior. Se puede deshacer el último.

Los errores de validación se lanzan como ``ErrorDatos`` con un mensaje en español
listo para mostrar al usuario.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
import sqlite3
from dataclasses import dataclass

from inventario.config import BODEGA_SIN, BODEGA_TODAS
from inventario.servicios import (
    MENSAJE_CODIGO,
    FilaResumen,
    clave_codigo,
    normalizar_codigo,
)


class ErrorDatos(Exception):
    """Operación rechazada; el mensaje se puede mostrar tal cual al usuario."""


@dataclass(frozen=True)
class Producto:
    """Un producto en una bodega, con su costo unitario.

    El nombre y el costo son del producto (iguales en todas sus bodegas); el saldo
    inicial es de esta bodega. Sin bodega se usa «Sin bodega».
    ``costo=None`` significa «sin costo» al leer, y «no tocar el costo» al guardar.
    """

    codigo: str
    producto: str
    saldo_inicial: float = 0
    bodega: str | None = None
    costo: float | None = None


@dataclass(frozen=True)
class Movimiento:
    fecha: dt.date
    codigo: str
    entrada: float = 0
    salida: float = 0
    observaciones: str | None = None
    id: int | None = None
    producto: str = ""  # solo lectura, por JOIN
    # Bodega del movimiento. Vacía: la única bodega del producto (si tiene varias,
    # hay que indicarla).
    bodega: str = ""


# --- Códigos ---------------------------------------------------------------------


def _cod(valor: object) -> str:
    """Código normalizado (texto en mayúsculas); ``ErrorDatos`` si no es válido."""
    try:
        return normalizar_codigo(valor)
    except ValueError:
        if valor is None or not str(valor).strip():
            raise ErrorDatos("Escriba el código del producto.") from None
        raise ErrorDatos(MENSAJE_CODIGO) from None


def _cod_o_none(valor: object) -> str | None:
    """Para búsquedas: un código no válido simplemente no encuentra nada."""
    try:
        return normalizar_codigo(valor)
    except ValueError:
        return None


# --- Resumen ---------------------------------------------------------------------


def leer_resumen(
    conn: sqlite3.Connection, bodega: str | None = None
) -> list[FilaResumen]:
    """Filas de ``v_resumen`` (una por producto y bodega), ordenadas por código.

    En empates de máximo/mínimo gana el código menor (orden natural: 9 antes que 10).
    """
    sql = "SELECT * FROM v_resumen"
    params: tuple[str, ...] = ()
    if bodega is not None and bodega != BODEGA_TODAS:
        sql += " WHERE bodega = ?"
        params = (bodega,)
    filas = [FilaResumen.desde_fila(f) for f in conn.execute(sql, params)]
    return sorted(filas, key=lambda f: (clave_codigo(f.codigo), f.bodega))


def listar_bodegas(conn: sqlite3.Connection) -> list[str]:
    """Bodegas distintas, ordenadas alfabéticamente."""
    filas = conn.execute("SELECT DISTINCT bodega FROM existencias ORDER BY bodega")
    return [f["bodega"] for f in filas]


def bodegas_de(conn: sqlite3.Connection, codigo: object) -> list[str]:
    """Bodegas en las que está el producto (vacía si el código no existe)."""
    codigo = _cod_o_none(codigo)
    filas = conn.execute(
        "SELECT bodega FROM existencias WHERE codigo = ? ORDER BY bodega", (codigo,)
    )
    return [f["bodega"] for f in filas]


def nombre_producto(conn: sqlite3.Connection, codigo: object) -> str | None:
    codigo = _cod_o_none(codigo)
    fila = conn.execute(
        "SELECT producto FROM productos WHERE codigo = ?", (codigo,)
    ).fetchone()
    return fila["producto"] if fila else None


def listar_nombres(conn: sqlite3.Connection) -> dict[str, str]:
    """``{código: nombre}`` de todos los productos, por código (orden natural)."""
    filas = conn.execute("SELECT codigo, producto FROM productos").fetchall()
    return {f["codigo"]: f["producto"]
            for f in sorted(filas, key=lambda f: clave_codigo(f["codigo"]))}


def contar_movimientos(
    conn: sqlite3.Connection, codigo: object = None, bodega: str | None = None
) -> int:
    """Movimientos de toda la base, de un producto o de un producto en una bodega."""
    if codigo is None:
        return conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0]
    codigo = _cod_o_none(codigo)
    if bodega is None:
        return conn.execute(
            "SELECT COUNT(*) FROM movimientos WHERE codigo = ?", (codigo,)
        ).fetchone()[0]
    return conn.execute(
        "SELECT COUNT(*) FROM movimientos WHERE codigo = ? AND bodega = ?", (codigo, bodega)
    ).fetchone()[0]


# --- Validaciones comunes -----------------------------------------------------------


def limpiar_bodega(bodega: str | None) -> str:
    """Bodega sin espacios extremos; vacía o ``None`` → «Sin bodega»."""
    return (bodega or "").strip() or BODEGA_SIN


def _validar_producto(p: Producto) -> Producto:
    codigo = _cod(p.codigo)
    nombre = (p.producto or "").strip()
    if not nombre:
        raise ErrorDatos("El nombre del producto es obligatorio.")
    if p.costo is not None and p.costo < 0:
        raise ErrorDatos("El costo no puede ser negativo.")
    costo = None if p.costo is None else float(p.costo)
    return Producto(codigo, nombre, float(p.saldo_inicial), limpiar_bodega(p.bodega), costo)


def _guardar_costo_sin_commit(conn: sqlite3.Connection, codigo: str, costo: float) -> None:
    conn.execute(
        "INSERT INTO costos (codigo, costo) VALUES (?, ?) "
        "ON CONFLICT (codigo) DO UPDATE SET costo = excluded.costo",
        (codigo, costo),
    )


def _exigir_producto(conn: sqlite3.Connection, codigo: str) -> None:
    if nombre_producto(conn, codigo) is None:
        raise ErrorDatos(f"No existe un producto con el código {codigo}.")


def _existe(conn: sqlite3.Connection, codigo: str, bodega: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM existencias WHERE codigo = ? AND bodega = ?", (codigo, bodega)
    ).fetchone() is not None


def _resolver_bodega(conn: sqlite3.Connection, codigo: str, bodega: str | None) -> str:
    """La bodega indicada, o la única del producto si no se indicó ninguna."""
    bodegas = bodegas_de(conn, codigo)
    if not bodegas:
        raise ErrorDatos(f"No existe un producto con el código {codigo}.")
    if bodega is None or not bodega.strip():
        if len(bodegas) == 1:
            return bodegas[0]
        raise ErrorDatos(
            f"El producto {codigo} está en varias bodegas ({', '.join(bodegas)}): "
            "indique en cuál."
        )
    bodega = bodega.strip()
    if bodega not in bodegas:
        raise ErrorDatos(
            f"El producto {codigo} no está en la bodega «{bodega}» "
            f"(está en: {', '.join(bodegas)})."
        )
    return bodega


# --- Productos --------------------------------------------------------------------------


_SELECT_PRODUCTOS = (
    "SELECT p.codigo, p.producto, e.saldo_inicial, e.bodega, c.costo "
    "FROM existencias AS e JOIN productos AS p ON p.codigo = e.codigo "
    "LEFT JOIN costos AS c ON c.codigo = e.codigo"
)


def _producto(fila: sqlite3.Row) -> Producto:
    return Producto(
        fila["codigo"], fila["producto"], fila["saldo_inicial"], fila["bodega"],
        fila["costo"],
    )


def listar_productos(conn: sqlite3.Connection) -> list[Producto]:
    """Una fila por producto y bodega, por código (orden natural) y bodega."""
    productos = [_producto(f) for f in conn.execute(_SELECT_PRODUCTOS)]
    return sorted(productos, key=lambda p: (clave_codigo(p.codigo), p.bodega))


def obtener_producto(
    conn: sqlite3.Connection, codigo: object, bodega: str | None = None
) -> Producto | None:
    """El producto en esa bodega; sin bodega, el de su primera bodega."""
    codigo = _cod_o_none(codigo)
    if bodega is None:
        fila = conn.execute(
            f"{_SELECT_PRODUCTOS} WHERE p.codigo = ? ORDER BY e.bodega LIMIT 1", (codigo,)
        ).fetchone()
    else:
        fila = conn.execute(
            f"{_SELECT_PRODUCTOS} WHERE p.codigo = ? AND e.bodega = ?",
            (codigo, limpiar_bodega(bodega)),
        ).fetchone()
    return _producto(fila) if fila else None


def crear_producto(conn: sqlite3.Connection, producto: Producto) -> None:
    """Agrega un producto a una bodega.

    Si el código ya existe en otra bodega, se agrega a esta; el nombre (y el costo,
    si se indica) se actualizan para todas sus bodegas.
    """
    p = _validar_producto(producto)
    if _existe(conn, p.codigo, p.bodega):
        raise ErrorDatos(
            f"El producto {p.codigo} ya está en la bodega «{p.bodega}»."
        )
    with conn:
        conn.execute(
            "INSERT INTO productos (codigo, producto) VALUES (?, ?) "
            "ON CONFLICT (codigo) DO UPDATE SET producto = excluded.producto",
            (p.codigo, p.producto),
        )
        conn.execute(
            "INSERT INTO existencias (codigo, bodega, saldo_inicial) VALUES (?, ?, ?)",
            (p.codigo, p.bodega, p.saldo_inicial),
        )
        if p.costo is not None:
            _guardar_costo_sin_commit(conn, p.codigo, p.costo)


def actualizar_producto(
    conn: sqlite3.Connection, codigo_original: object, producto: Producto,
    bodega_original: str | None = None,
) -> None:
    """Actualiza un producto en una bodega (``bodega_original``).

    - Código, nombre y costo son del producto: cambian en todas sus bodegas (sus
      movimientos siguen al nuevo código).
    - Saldo inicial y bodega son de esta fila; si cambia la bodega, sus movimientos
      se mueven con ella.
    Sin ``bodega_original`` se usa la única bodega del producto.
    """
    p = _validar_producto(producto)
    codigo_original = _cod(codigo_original)
    _exigir_producto(conn, codigo_original)
    bodega_original = _resolver_bodega(conn, codigo_original, bodega_original)
    if p.codigo != codigo_original and nombre_producto(conn, p.codigo) is not None:
        raise ErrorDatos(f"Ya existe un producto con el código {p.codigo}.")
    if p.bodega != bodega_original and _existe(conn, codigo_original, p.bodega):
        raise ErrorDatos(f"El producto {codigo_original} ya está en la bodega «{p.bodega}».")
    with conn:
        if p.codigo != codigo_original:
            # ON UPDATE CASCADE: existencias, costo y movimientos siguen al código.
            conn.execute(
                "UPDATE productos SET codigo = ? WHERE codigo = ?", (p.codigo, codigo_original)
            )
        conn.execute("UPDATE productos SET producto = ? WHERE codigo = ?", (p.producto, p.codigo))
        conn.execute(
            "UPDATE existencias SET bodega = ?, saldo_inicial = ? "
            "WHERE codigo = ? AND bodega = ?",
            (p.bodega, p.saldo_inicial, p.codigo, bodega_original),
        )
        if p.costo is not None:
            _guardar_costo_sin_commit(conn, p.codigo, p.costo)


def borrar_producto(
    conn: sqlite3.Connection, codigo: object, bodega: str | None = None
) -> None:
    """Quita el producto de una bodega (sin bodega: de su única bodega).

    Se rechaza si tiene movimientos en esa bodega. Si era su última bodega, se borra
    también el producto y su costo.
    """
    codigo = _cod(codigo)
    nombre = nombre_producto(conn, codigo)
    if nombre is None:
        raise ErrorDatos(f"No existe un producto con el código {codigo}.")
    bodega = _resolver_bodega(conn, codigo, bodega)
    n = contar_movimientos(conn, codigo, bodega)
    if n:
        plural = "movimiento registrado" if n == 1 else "movimientos registrados"
        raise ErrorDatos(
            f"No se puede borrar «{nombre}» (código {codigo}) de la bodega «{bodega}»: "
            f"tiene {n} {plural}.\n"
            "Borre primero esos movimientos en la sección Registro."
        )
    with conn:
        conn.execute("DELETE FROM existencias WHERE codigo = ? AND bodega = ?", (codigo, bodega))
        quedan = conn.execute(
            "SELECT 1 FROM existencias WHERE codigo = ?", (codigo,)
        ).fetchone()
        if not quedan:  # era su última bodega: fuera el producto (y su costo, en cascada)
            conn.execute("DELETE FROM productos WHERE codigo = ?", (codigo,))


# --- Costos ------------------------------------------------------------------------------


def hay_costos(conn: sqlite3.Connection) -> bool:
    """¿Algún producto tiene costo? Si no, la interfaz oculta costo y valor."""
    return conn.execute("SELECT 1 FROM costos LIMIT 1").fetchone() is not None


def obtener_costo(conn: sqlite3.Connection, codigo: object) -> float | None:
    codigo = _cod_o_none(codigo)
    fila = conn.execute("SELECT costo FROM costos WHERE codigo = ?", (codigo,)).fetchone()
    return fila["costo"] if fila else None


def guardar_costo(conn: sqlite3.Connection, codigo: object, costo: float) -> None:
    """Crea o actualiza el costo unitario de un producto (en todas sus bodegas)."""
    codigo = _cod(codigo)
    _exigir_producto(conn, codigo)
    if costo < 0:
        raise ErrorDatos("El costo no puede ser negativo.")
    with conn:
        _guardar_costo_sin_commit(conn, codigo, float(costo))


def borrar_costo(conn: sqlite3.Connection, codigo: object) -> None:
    codigo = _cod(codigo)
    with conn:
        conn.execute("DELETE FROM costos WHERE codigo = ?", (codigo,))


# --- Movimientos ----------------------------------------------------------------------


def _validar_movimiento(conn: sqlite3.Connection, m: Movimiento) -> tuple:
    codigo = _cod(m.codigo)
    _exigir_producto(conn, codigo)
    ultimo = ultimo_cierre(conn)
    if ultimo is not None and m.fecha <= fin_de_mes(ultimo.mes):
        raise ErrorDatos(
            f"{nombre_mes(ultimo.mes)} ya está cerrado: no se pueden registrar ni cambiar "
            f"movimientos con fecha hasta el {fin_de_mes(ultimo.mes):%d/%m/%Y}.\n"
            "Use una fecha posterior o deshaga el último cierre en «Inventario Mes»."
        )
    bodega = _resolver_bodega(conn, codigo, m.bodega)
    if m.entrada < 0 or m.salida < 0:
        raise ErrorDatos("La entrada y la salida no pueden ser negativas.")
    if m.entrada == 0 and m.salida == 0:
        raise ErrorDatos("Indique una entrada o una salida mayor que 0.")
    obs = (m.observaciones or "").strip() or None
    return (m.fecha.isoformat(), codigo, bodega, float(m.entrada), float(m.salida), obs)


def listar_movimientos(conn: sqlite3.Connection) -> list[Movimiento]:
    """Movimientos del más reciente al más antiguo."""
    filas = conn.execute(
        "SELECT m.*, p.producto FROM movimientos AS m "
        "JOIN productos AS p ON p.codigo = m.codigo ORDER BY m.fecha DESC, m.id DESC"
    )
    return [
        Movimiento(
            fecha=dt.date.fromisoformat(f["fecha"]),
            codigo=f["codigo"],
            entrada=f["entrada"],
            salida=f["salida"],
            observaciones=f["observaciones"],
            id=f["id"],
            producto=f["producto"],
            bodega=f["bodega"],
        )
        for f in filas
    ]


def crear_movimiento(conn: sqlite3.Connection, m: Movimiento) -> int:
    valores = _validar_movimiento(conn, m)
    with conn:
        cur = conn.execute(
            "INSERT INTO movimientos (fecha, codigo, bodega, entrada, salida, observaciones) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            valores,
        )
    return int(cur.lastrowid)


def actualizar_movimiento(conn: sqlite3.Connection, m: Movimiento) -> None:
    if m.id is None:
        raise ErrorDatos("El movimiento no tiene identificador.")
    valores = _validar_movimiento(conn, m)
    with conn:
        cur = conn.execute(
            "UPDATE movimientos SET fecha = ?, codigo = ?, bodega = ?, entrada = ?, "
            "salida = ?, observaciones = ? WHERE id = ?",
            (*valores, m.id),
        )
    if cur.rowcount == 0:
        raise ErrorDatos("El movimiento ya no existe.")


def borrar_movimiento(conn: sqlite3.Connection, id_movimiento: int) -> None:
    with conn:
        conn.execute("DELETE FROM movimientos WHERE id = ?", (id_movimiento,))


# --- Cierres de mes ---------------------------------------------------------------------

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")


@dataclass(frozen=True)
class Cierre:
    id: int
    mes: str            # 'AAAA-MM'
    fecha_cierre: str   # ISO, fecha y hora en que se cerró
    filas: int = 0      # productos-bodega guardados
    movimientos: int = 0


@dataclass(frozen=True)
class FilaCierre:
    """Un producto en una bodega, tal como quedó al cerrar el mes."""

    codigo: str
    producto: str
    bodega: str
    saldo_inicial: float
    entradas: float
    salidas: float
    disponible: float
    costo: float | None  # None: sin costo («-»)

    @property
    def valor(self) -> float | None:
        return None if self.costo is None else self.disponible * self.costo


@dataclass(frozen=True)
class ResumenCierre:
    """Lo que hará ``cerrar_mes`` (para mostrarlo antes de confirmar)."""

    mes: str
    filas: int
    movimientos: int     # con fecha hasta fin de mes: se archivan
    posteriores: int     # con fecha posterior: se quedan en REGISTRO


def _validar_texto_mes(mes: str) -> tuple[int, int]:
    if not re.fullmatch(r"\d{4}-\d{2}", mes or ""):
        raise ErrorDatos("El mes debe tener la forma AAAA-MM.")
    anio, numero = int(mes[:4]), int(mes[5:])
    if not 1 <= numero <= 12:
        raise ErrorDatos("El mes debe estar entre 01 y 12.")
    return anio, numero


def fin_de_mes(mes: str) -> dt.date:
    anio, numero = _validar_texto_mes(mes)
    return dt.date(anio, numero, calendar.monthrange(anio, numero)[1])


def nombre_mes(mes: str) -> str:
    """'2026-11' → 'Noviembre 2026'."""
    anio, numero = _validar_texto_mes(mes)
    return f"{MESES[numero - 1].capitalize()} {anio}"


def mes_de(fecha: dt.date) -> str:
    return f"{fecha.year:04d}-{fecha.month:02d}"


def _cierre(fila: sqlite3.Row) -> Cierre:
    return Cierre(fila["id"], fila["mes"], fila["fecha_cierre"],
                  fila["filas"], fila["movimientos"])


_SELECT_CIERRES = (
    "SELECT c.id, c.mes, c.fecha_cierre, "
    "(SELECT COUNT(*) FROM cierre_existencias AS e WHERE e.cierre_id = c.id) AS filas, "
    "(SELECT COUNT(*) FROM cierre_movimientos AS m WHERE m.cierre_id = c.id) AS movimientos "
    "FROM cierres AS c"
)


def listar_cierres(conn: sqlite3.Connection) -> list[Cierre]:
    """Meses cerrados, del más reciente al más antiguo."""
    return [_cierre(f) for f in conn.execute(f"{_SELECT_CIERRES} ORDER BY c.mes DESC")]


def ultimo_cierre(conn: sqlite3.Connection) -> Cierre | None:
    fila = conn.execute(f"{_SELECT_CIERRES} ORDER BY c.mes DESC LIMIT 1").fetchone()
    return _cierre(fila) if fila else None


def _id_cierre(conn: sqlite3.Connection, mes: str) -> int:
    fila = conn.execute("SELECT id FROM cierres WHERE mes = ?", (mes,)).fetchone()
    if fila is None:
        raise ErrorDatos(f"{nombre_mes(mes)} no está cerrado.")
    return fila["id"]


def resumen_cierre(conn: sqlite3.Connection, mes: str) -> ResumenCierre:
    """Valida que se pueda cerrar ``mes`` y cuenta lo que se guardará."""
    fin = fin_de_mes(mes)
    ultimo = ultimo_cierre(conn)
    if ultimo is not None and mes <= ultimo.mes:
        raise ErrorDatos(
            f"{nombre_mes(ultimo.mes)} ya está cerrado: solo se puede cerrar un mes "
            "posterior."
        )
    filas = conn.execute("SELECT COUNT(*) FROM existencias").fetchone()[0]
    if not filas:
        raise ErrorDatos("No hay productos: no hay inventario que cerrar.")
    hasta = conn.execute(
        "SELECT COUNT(*) FROM movimientos WHERE fecha <= ?", (fin.isoformat(),)
    ).fetchone()[0]
    despues = conn.execute(
        "SELECT COUNT(*) FROM movimientos WHERE fecha > ?", (fin.isoformat(),)
    ).fetchone()[0]
    return ResumenCierre(mes, filas, hasta, despues)


def cerrar_mes(conn: sqlite3.Connection, mes: str) -> Cierre:
    """Cierra ``mes`` en una sola transacción.

    1. Guarda la foto de cada producto en cada bodega: saldo inicial, entradas y
       salidas con fecha hasta fin de mes, disponible y costo de hoy.
    2. Pasa esos movimientos al historial (salen de REGISTRO).
    3. El disponible de cada producto-bodega pasa a ser su nuevo saldo inicial.
    Los movimientos con fecha posterior se quedan en REGISTRO para el mes nuevo.
    """
    resumen_cierre(conn, mes)  # valida
    fin = fin_de_mes(mes).isoformat()
    with conn:
        cur = conn.execute(
            "INSERT INTO cierres (mes, fecha_cierre) VALUES (?, ?)",
            (mes, dt.datetime.now().isoformat(timespec="seconds")),
        )
        cierre_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO cierre_existencias
                (cierre_id, codigo, producto, bodega, saldo_inicial, entradas, salidas,
                 disponible, costo)
            SELECT ?, e.codigo, p.producto, e.bodega, e.saldo_inicial,
                   COALESCE(m.entradas, 0), COALESCE(m.salidas, 0),
                   e.saldo_inicial + COALESCE(m.entradas, 0) - COALESCE(m.salidas, 0),
                   c.costo
            FROM existencias AS e
            JOIN productos AS p ON p.codigo = e.codigo
            LEFT JOIN costos AS c ON c.codigo = e.codigo
            LEFT JOIN (
                SELECT codigo, bodega, SUM(entrada) AS entradas, SUM(salida) AS salidas
                FROM movimientos WHERE fecha <= ? GROUP BY codigo, bodega
            ) AS m ON m.codigo = e.codigo AND m.bodega = e.bodega
            """,
            (cierre_id, fin),
        )
        conn.execute(
            "INSERT INTO cierre_movimientos (cierre_id, id, fecha, codigo, bodega, entrada, "
            "salida, observaciones) SELECT ?, id, fecha, codigo, bodega, entrada, salida, "
            "observaciones FROM movimientos WHERE fecha <= ?",
            (cierre_id, fin),
        )
        conn.execute("DELETE FROM movimientos WHERE fecha <= ?", (fin,))
        conn.execute(
            "UPDATE existencias SET saldo_inicial = ("
            "  SELECT ce.disponible FROM cierre_existencias AS ce"
            "  WHERE ce.cierre_id = ? AND ce.codigo = existencias.codigo"
            "  AND ce.bodega = existencias.bodega)",
            (cierre_id,),
        )
    cierre = ultimo_cierre(conn)
    assert cierre is not None
    return cierre


def deshacer_ultimo_cierre(conn: sqlite3.Connection) -> Cierre:
    """Deshace el cierre más reciente: los saldos iniciales vuelven a como estaban
    antes de cerrar y los movimientos archivados vuelven a REGISTRO.

    Si desde el cierre se borró un producto o una bodega, se vuelven a crear (con el
    nombre guardado) para que sus movimientos tengan dónde volver. Los productos y
    movimientos agregados después del cierre no se tocan.
    """
    cierre = ultimo_cierre(conn)
    if cierre is None:
        raise ErrorDatos("No hay ningún mes cerrado.")
    with conn:
        conn.execute(
            "INSERT INTO productos (codigo, producto) "
            "SELECT codigo, producto FROM cierre_existencias WHERE cierre_id = ? "
            "ON CONFLICT (codigo) DO NOTHING",
            (cierre.id,),
        )
        conn.execute(
            "INSERT INTO existencias (codigo, bodega, saldo_inicial) "
            "SELECT codigo, bodega, saldo_inicial FROM cierre_existencias WHERE cierre_id = ? "
            "ON CONFLICT (codigo, bodega) DO UPDATE SET saldo_inicial = excluded.saldo_inicial",
            (cierre.id,),
        )
        conn.execute(
            "INSERT INTO movimientos (id, fecha, codigo, bodega, entrada, salida, observaciones) "
            "SELECT id, fecha, codigo, bodega, entrada, salida, observaciones "
            "FROM cierre_movimientos WHERE cierre_id = ?",
            (cierre.id,),
        )
        conn.execute("DELETE FROM cierres WHERE id = ?", (cierre.id,))
    return cierre


def existencias_cierre(conn: sqlite3.Connection, mes: str) -> list[FilaCierre]:
    """La foto de un mes cerrado, por código y bodega."""
    filas = conn.execute(
        "SELECT * FROM cierre_existencias WHERE cierre_id = ?", (_id_cierre(conn, mes),),
    )
    resultado = [
        FilaCierre(f["codigo"], f["producto"], f["bodega"], f["saldo_inicial"],
                   f["entradas"], f["salidas"], f["disponible"], f["costo"])
        for f in filas
    ]
    return sorted(resultado, key=lambda f: (clave_codigo(f.codigo), f.bodega))


def movimientos_cierre(
    conn: sqlite3.Connection, mes: str, codigo: object, bodega: str
) -> list[Movimiento]:
    """Movimientos archivados de un producto en una bodega en un mes cerrado
    (por fecha, del más antiguo al más reciente)."""
    cierre_id = _id_cierre(conn, mes)
    codigo = _cod_o_none(codigo)
    nombre = conn.execute(
        "SELECT producto FROM cierre_existencias WHERE cierre_id = ? AND codigo = ? "
        "AND bodega = ?", (cierre_id, codigo, bodega),
    ).fetchone()
    filas = conn.execute(
        "SELECT * FROM cierre_movimientos WHERE cierre_id = ? AND codigo = ? AND bodega = ? "
        "ORDER BY fecha, id",
        (cierre_id, codigo, bodega),
    )
    return [
        Movimiento(
            fecha=dt.date.fromisoformat(f["fecha"]), codigo=f["codigo"],
            entrada=f["entrada"], salida=f["salida"], observaciones=f["observaciones"],
            id=f["id"], producto=nombre["producto"] if nombre else "", bodega=f["bodega"],
        )
        for f in filas
    ]
