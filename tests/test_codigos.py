"""Códigos de producto con letras: texto en MAYÚSCULAS, letras, números y - . / _."""

from __future__ import annotations

import datetime as dt
import os
import sqlite3

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from inventario import db  # noqa: E402
from inventario import repositorio as repo  # noqa: E402
from inventario.importar_excel import importar, leer_libro  # noqa: E402
from inventario.repositorio import ErrorDatos, Movimiento, Producto  # noqa: E402
from inventario.servicios import clave_codigo, normalizar_codigo  # noqa: E402
from tests.test_importar_excel import crear_libro  # noqa: E402

HOY = dt.date(2026, 11, 2)


# --- Reglas -------------------------------------------------------------------------------


@pytest.mark.parametrize("entrada, guardado", [
    ("pt-001", "PT-001"), (" ab12 ", "AB12"), ("MP/3", "MP/3"), ("a.b_c", "A.B_C"),
    (10000, "10000"), (10000.0, "10000"), ("007", "007"), ("ñu-1", "ÑU-1"),
])
def test_normalizar_codigo(entrada, guardado):
    assert normalizar_codigo(entrada) == guardado


@pytest.mark.parametrize("malo", ["a b", "x*", "a,b", "Ú1", 4.5, "", "   ", None, "A" * 31])
def test_codigos_no_validos(malo):
    with pytest.raises(ValueError):
        normalizar_codigo(malo)


def test_orden_natural():
    codigos = ["10", "9", "A10", "A2", "B1", "007", "7", "PT-002", "PT-0010"]
    assert sorted(codigos, key=clave_codigo) == [
        "007", "7", "9", "10", "A2", "A10", "B1", "PT-002", "PT-0010"]


# --- Base de datos -----------------------------------------------------------------------


def test_codigo_con_letras_de_punta_a_punta(conn):
    repo.crear_producto(conn, Producto("pt-001", "Azúcar", 10, "PT", costo=2))
    assert repo.listar_productos(conn) == [Producto("PT-001", "Azúcar", 10, "PT", 2)]
    # Se encuentra escrito en minúsculas o mayúsculas.
    assert repo.nombre_producto(conn, "pt-001") == repo.nombre_producto(conn, "PT-001") == "Azúcar"
    repo.crear_movimiento(conn, Movimiento(HOY, "pt-001", salida=3))
    assert repo.leer_resumen(conn)[0].disponible == 7
    assert repo.listar_movimientos(conn)[0].codigo == "PT-001"
    repo.cerrar_mes(conn, "2026-11")
    assert [m.salida for m in repo.movimientos_cierre(conn, "2026-11", "pt-001", "PT")] == [3]


def test_mayusculas_y_minusculas_son_el_mismo_codigo(conn):
    repo.crear_producto(conn, Producto("ab12", "A", 0, "PT"))
    with pytest.raises(ErrorDatos, match="El producto AB12 ya está en la bodega «PT»"):
        repo.crear_producto(conn, Producto("AB12", "B", 0, "PT"))


def test_ceros_a_la_izquierda_cuentan(conn):
    repo.crear_producto(conn, Producto("007", "Siete con ceros", 0, "PT"))
    repo.crear_producto(conn, Producto("7", "Siete", 0, "PT"))
    assert [p.codigo for p in repo.listar_productos(conn)] == ["007", "7"]


def test_listas_en_orden_natural(conn):
    for codigo in ("10", "9", "A10", "A2"):
        repo.crear_producto(conn, Producto(codigo, f"P{codigo}", 0, "PT"))
    assert [p.codigo for p in repo.listar_productos(conn)] == ["9", "10", "A2", "A10"]
    assert [f.codigo for f in repo.leer_resumen(conn)] == ["9", "10", "A2", "A10"]
    assert list(repo.listar_nombres(conn)) == ["9", "10", "A2", "A10"]


def test_cambiar_a_codigo_con_letras_arrastra_todo(conn):
    repo.crear_producto(conn, Producto(1001, "Tornillo", 5, "Norte", costo=3))
    repo.crear_movimiento(conn, Movimiento(HOY, 1001, entrada=2))
    repo.actualizar_producto(conn, "1001", Producto("tor-1", "Tornillo", 5, "Norte"))
    assert repo.obtener_costo(conn, "TOR-1") == 3
    assert repo.listar_movimientos(conn)[0].codigo == "TOR-1"


def test_codigo_no_valido_da_mensaje_claro(conn):
    with pytest.raises(ErrorDatos, match="solo puede tener letras, números y - . / _"):
        repo.crear_producto(conn, Producto("a b", "X"))


# --- Importación -------------------------------------------------------------------------


def test_importar_codigos_con_letras(conn, tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [
        ["pt-001", "Azúcar", 5], [10000, "Prueba", 1], ["007", "Ceros", 2], ["a b", "Malo", 1],
    ]})
    datos = leer_libro(ruta)
    assert datos.productos == ["PT-001", "10000", "007"]
    assert any("código no válido: 'a b'" in a for a in datos.advertencias)
    importar(conn, datos)
    assert [p.codigo for p in repo.listar_productos(conn)] == ["007", "10000", "PT-001"]


# --- Migración v3 → v4 -------------------------------------------------------------------


def test_migracion_a_codigos_de_texto(tmp_path):
    ruta = tmp_path / "v3.db"
    conn = sqlite3.connect(ruta)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("BEGIN;" + "".join(db.MIGRACIONES[:3]) + "PRAGMA user_version = 3; COMMIT;")
    conn.executescript("""
        INSERT INTO productos VALUES (1001, 'Tornillo'), (9, 'Nueve');
        INSERT INTO existencias VALUES (1001, 'Norte', 100), (1001, 'Sur', 5), (9, 'Norte', 1);
        INSERT INTO costos VALUES (1001, 2.5);
        INSERT INTO movimientos (id, fecha, codigo, bodega, entrada, salida)
            VALUES (7, '2026-12-01', 1001, 'Norte', 3, 0);
        INSERT INTO cierres (id, mes, fecha_cierre) VALUES (1, '2026-11', '2026-11-30T18:00:00');
        INSERT INTO cierre_existencias VALUES (1, 1001, 'Tornillo', 'Norte', 90, 20, 10, 100, 2.5);
        INSERT INTO cierre_movimientos VALUES (1, 12, '2026-11-05', 1001, 'Norte', 20, 0, NULL);
    """)
    conn.commit()
    conn.close()

    conn = db.conectar(ruta)
    db.crear_esquema(conn)
    assert db.version_esquema(conn) == 4
    assert [(p.codigo, p.bodega, p.saldo_inicial, p.costo) for p in repo.listar_productos(conn)] == [
        ("9", "Norte", 1, None), ("1001", "Norte", 100, 2.5), ("1001", "Sur", 5, 2.5)]
    assert repo.listar_movimientos(conn)[0].codigo == "1001"
    assert repo.existencias_cierre(conn, "2026-11")[0].codigo == "1001"
    assert repo.movimientos_cierre(conn, "2026-11", 1001, "Norte")[0].id == 12
    # El contador sigue por encima del id archivado (12): deshacer no chocará.
    nuevo = repo.crear_movimiento(conn, Movimiento(dt.date(2026, 12, 2), "1001", 1, bodega="Sur"))
    assert nuevo > 12
    repo.deshacer_ultimo_cierre(conn)
    assert sorted(m.id for m in repo.listar_movimientos(conn)) == [7, 12, nuevo]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


# --- Interfaz -----------------------------------------------------------------------------


def test_campo_codigo_pasa_a_mayusculas_y_filtra(app_qt):
    from PySide6.QtTest import QTest

    from inventario.ui.vista_productos import campo_codigo

    campo = campo_codigo()
    QTest.keyClicks(campo, "pt-0 01*")  # el espacio y el * no se aceptan
    assert campo.text() == "PT-001"


@pytest.fixture(scope="module")
def app_qt():
    from inventario.main import crear_aplicacion

    return crear_aplicacion([])


def test_registro_con_codigo_de_letras(app_qt, conn):
    from inventario.ui.vista_registro import DialogoMovimiento

    repo.crear_producto(conn, Producto("PT-001", "Azúcar", 5, "PT"))
    d = DialogoMovimiento(conn, None)
    d.codigo.setText("pt-001")
    assert d.nombre.text() == "Azúcar" and d.bodega.currentText() == "PT"
    d.entrada.setValue(2)
    d.guardar()
    assert repo.leer_resumen(conn)[0].disponible == 7
