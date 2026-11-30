"""Replica las fórmulas de tResumen, Módulo3 (KPIs) y MostrarAvisos del Excel."""

from __future__ import annotations

import sqlite3

import pytest

from inventario import db, servicios
from inventario.repositorio import leer_resumen, listar_bodegas
from inventario.servicios import (
    Aviso,
    calcular_kpis,
    filtrar_por_bodega,
    formato_entero,
    formato_moneda,
    formato_pct,
    formato_texto,
    generar_avisos,
    totales_resumen,
)


def _fila(conn: sqlite3.Connection, codigo: int) -> servicios.FilaResumen:
    return next(f for f in leer_resumen(conn) if f.codigo == str(codigo))


# --- v_resumen ------------------------------------------------------------------


def test_producto_sin_movimientos_disponible_es_saldo_inicial(conn, agregar):
    agregar(1, "Tornillos", saldo=120, bodega="B1", costo=2.5)
    f = _fila(conn, 1)
    assert f.entradas_totales == 0
    assert f.salidas_totales == 0
    assert f.disponible == 120
    assert f.valor_inventario == 300


def test_producto_sin_costo_tiene_valor_cero(conn, agregar):
    agregar(1, "Tuercas", saldo=50, movs=[(10, 0)])
    f = _fila(conn, 1)
    assert f.costo_unitario == 0
    assert f.valor_inventario == 0
    assert f.disponible == 60


def test_suma_movimientos_por_codigo_sin_mezclar_productos(conn, agregar):
    agregar(1, "A", saldo=5, costo=10, movs=[(100, 0), (0, 30), (20, 5)])
    agregar(2, "B", saldo=0, costo=1, movs=[(7, 0)])
    a, b = _fila(conn, 1), _fila(conn, 2)
    assert (a.entradas_totales, a.salidas_totales, a.disponible) == (120, 35, 90)
    assert a.valor_inventario == 900
    assert (b.entradas_totales, b.disponible) == (7, 7)


def test_sin_bodega_va_a_sin_bodega(conn, agregar):
    agregar(1, "Sin bodega")
    assert _fila(conn, 1).bodega == "Sin bodega"


def test_stock_negativo(conn, agregar):
    agregar(1, "A", saldo=10, costo=2, movs=[(0, 25)])
    agregar(2, "B", saldo=10)
    f = _fila(conn, 1)
    assert f.disponible == -15
    assert f.valor_inventario == -30
    k = calcular_kpis(leer_resumen(conn))
    assert k.refs_negativas == 1
    assert k.pct_negativas == 0.5
    assert totales_resumen(leer_resumen(conn)).productos_negativos == 1


def test_resumen_ordenado_por_codigo(conn, agregar):
    agregar(30, "C")
    agregar(10, "A")
    agregar(20, "B")
    assert [f.codigo for f in leer_resumen(conn)] == ["10", "20", "30"]


# --- Filtro por bodega ------------------------------------------------------------


@pytest.fixture
def dos_bodegas(conn, agregar):
    agregar(1, "A1", saldo=100, bodega="Norte", costo=1)
    agregar(2, "A2", saldo=0, bodega="Norte", costo=1)
    agregar(3, "S1", saldo=-5, bodega="Sur", costo=2)
    agregar(4, "X", saldo=10, bodega=None, costo=3)
    return conn


def test_filtro_todas_vs_bodega(dos_bodegas):
    todas = leer_resumen(dos_bodegas)
    norte = leer_resumen(dos_bodegas, "Norte")
    assert len(todas) == 4
    assert [f.codigo for f in norte] == ["1", "2"]
    assert leer_resumen(dos_bodegas, "Todas") == todas
    assert filtrar_por_bodega(todas, "Norte") == norte
    assert filtrar_por_bodega(todas, "Todas") == todas
    assert filtrar_por_bodega(todas, None) == todas

    k_todas, k_norte = calcular_kpis(todas), calcular_kpis(norte)
    assert (k_todas.total_unidades, k_todas.valor_total) == (105, 120)
    assert (k_norte.total_unidades, k_norte.valor_total) == (100, 100)
    assert k_norte.cantidad_referencias == 2
    assert k_norte.refs_negativas == 0


def test_producto_sin_bodega_se_filtra_como_sin_bodega(dos_bodegas):
    assert "4" in [f.codigo for f in leer_resumen(dos_bodegas)]
    assert [f.codigo for f in leer_resumen(dos_bodegas, "Sin bodega")] == ["4"]
    for b in ("Norte", "Sur"):
        assert "4" not in [f.codigo for f in leer_resumen(dos_bodegas, b)]


def test_listar_bodegas_unicas_sin_vacias(dos_bodegas, agregar):
    agregar(5, "Y", bodega="Norte")
    agregar(6, "Z", bodega="  ")  # en blanco → «Sin bodega»
    assert listar_bodegas(dos_bodegas) == ["Norte", "Sin bodega", "Sur"]


# --- KPIs ---------------------------------------------------------------------------


def test_kpis_conteos_y_porcentajes(conn, agregar):
    agregar(1, "A", saldo=10)
    agregar(2, "B", saldo=0)
    agregar(3, "C", saldo=-1)
    agregar(4, "D", saldo=5)
    k = calcular_kpis(leer_resumen(conn))
    assert k.cantidad_referencias == 4
    assert (k.refs_con_stock, k.pct_con_stock) == (2, 0.5)
    assert (k.refs_en_cero, k.pct_en_cero) == (1, 0.25)
    assert (k.refs_negativas, k.pct_negativas) == (1, 0.25)
    assert (k.producto_mas_stock, k.stock_maximo) == ("A", 10)
    assert (k.producto_menos_stock, k.stock_minimo) == ("C", -1)


def test_empates_gana_el_primero_por_codigo(conn, agregar):
    # Se insertan desordenados: gana el código menor, no el orden de inserción.
    agregar(300, "Tornillos", saldo=800)
    agregar(100, "Tuercas", saldo=800)
    agregar(200, "Arandelas", saldo=50)
    agregar(400, "Clavos", saldo=50)
    k = calcular_kpis(leer_resumen(conn))
    assert (k.producto_mas_stock, k.stock_maximo) == ("Tuercas", 800)
    assert (k.producto_menos_stock, k.stock_minimo) == ("Arandelas", 50)


def test_kpis_sin_referencias(conn):
    k = calcular_kpis(leer_resumen(conn))
    assert k.cantidad_referencias == 0
    assert (k.total_unidades, k.valor_total) == (0, 0)
    assert (k.pct_con_stock, k.pct_en_cero, k.pct_negativas) == (0, 0, 0)
    assert (k.stock_maximo, k.stock_minimo) == (0, 0)
    assert k.producto_mas_stock is None and k.producto_menos_stock is None
    assert formato_texto(k.producto_mas_stock) == "-"


def test_kpis_bodega_sin_productos(dos_bodegas):
    k = calcular_kpis(leer_resumen(dos_bodegas, "Inexistente"))
    assert k.cantidad_referencias == 0 and k.pct_con_stock == 0


# --- Avisos -------------------------------------------------------------------------


def test_avisos_limites(conn, agregar):
    agregar(1, "Menos uno", saldo=-1)
    agregar(2, "Cero", saldo=0)
    agregar(3, "Quinientos", saldo=500)
    agregar(4, "Quinientos uno", saldo=501)
    agregar(5, "Medio", saldo=499.5)
    bajos, negativos = generar_avisos(leer_resumen(conn), umbral=500)
    assert [a.codigo for a in bajos] == ["2", "3", "5"]
    assert negativos == [Aviso("1", "Menos uno", -1, "Sin bodega")]


def test_avisos_umbral_configurable(conn, agregar):
    agregar(1, "A", saldo=100)
    agregar(2, "B", saldo=50)
    bajos, negativos = generar_avisos(leer_resumen(conn), umbral=60)
    assert [a.codigo for a in bajos] == ["2"]
    assert negativos == []


def test_avisos_respetan_filtro(dos_bodegas):
    _, neg_todas = generar_avisos(leer_resumen(dos_bodegas))
    _, neg_norte = generar_avisos(leer_resumen(dos_bodegas, "Norte"))
    assert [a.codigo for a in neg_todas] == ["3"]
    assert neg_norte == []


def test_totales_resumen(dos_bodegas):
    t = totales_resumen(leer_resumen(dos_bodegas))
    assert (t.total_unidades, t.valor_total, t.productos_negativos) == (105, 120, 1)


# --- Restricciones de la base -------------------------------------------------------


def _mov(conn, fecha="2026-11-24", codigo=1, entrada=0, salida=0):
    with conn:
        conn.execute(
            "INSERT INTO movimientos (fecha, codigo, entrada, salida) VALUES (?,?,?,?)",
            (fecha, codigo, entrada, salida),
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"entrada": 0, "salida": 0},
        {"entrada": -1, "salida": 5},
        {"entrada": 5, "salida": -1},
        {"codigo": 999, "entrada": 1},
        {"fecha": "24/11/2026", "entrada": 1},
        {"fecha": "2026-02-30", "entrada": 1},
    ],
)
def test_movimiento_invalido_rechazado(conn, agregar, kwargs):
    agregar(1, "A")
    with pytest.raises(sqlite3.IntegrityError):
        _mov(conn, **kwargs)


def test_no_se_borra_producto_con_movimientos(conn, agregar):
    agregar(1, "A", costo=5, movs=[(1, 0)])
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("DELETE FROM productos WHERE codigo = 1")
    assert conn.execute("SELECT COUNT(*) FROM costos").fetchone()[0] == 1


def test_borrar_producto_borra_su_costo(conn, agregar):
    agregar(1, "A", costo=5)
    with conn:
        conn.execute("DELETE FROM productos WHERE codigo = 1")
    assert conn.execute("SELECT COUNT(*) FROM costos").fetchone()[0] == 0


def test_costo_de_producto_inexistente_rechazado(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("INSERT INTO costos (codigo, costo) VALUES (1, 5)")


def test_producto_sin_nombre_rechazado(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("INSERT INTO productos (codigo, producto) VALUES (1, '  ')")


def test_crear_esquema_idempotente(conn):
    db.crear_esquema(conn)
    assert db.version_esquema(conn) == len(db.MIGRACIONES)


def test_conectar_archivo_crea_carpeta(tmp_path):
    ruta = tmp_path / "sub" / "inv.db"
    c = db.conectar(ruta)
    db.crear_esquema(c)
    c.close()
    assert ruta.exists()


# --- Formatos ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(1234567, "1,234,567"), (0, "0"), (-1500, "-1,500"), (2.5, "3"), (999.4, "999"),
     (None, "-")],
)
def test_formato_entero(valor, esperado):
    assert formato_entero(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(1234567.6, "$1,234,568"), (0, "$0"), (-300, "-$300"), (None, "-")],
)
def test_formato_moneda(valor, esperado):
    assert formato_moneda(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(0.5, "50%"), (0, "0%"), (1 / 3, "33%"), (0.125, "13%"), (None, "-")],
)
def test_formato_pct(valor, esperado):
    assert formato_pct(valor) == esperado


# --- Un producto en varias bodegas -------------------------------------------------


@pytest.fixture
def multi(conn, agregar):
    # 10 está en PT y MP (el mismo código en dos hojas del libro); 20 solo en PT.
    agregar(10, "Prueba", saldo=4025, bodega="PT", costo=2, movs=[(100, 0)])
    agregar(10, "Prueba", saldo=2100, bodega="MP", movs=[(0, 2200)])
    agregar(20, "Otro", saldo=50, bodega="PT", costo=1)
    return conn


def test_resumen_una_fila_por_producto_y_bodega(multi):
    filas = [(f.codigo, f.bodega, f.disponible, f.valor_inventario) for f in leer_resumen(multi)]
    # Los movimientos cuentan solo en su bodega; el costo es el del producto.
    assert filas == [("10", "MP", -100, -200), ("10", "PT", 4125, 8250),
                     ("20", "PT", 50, 50)]
    assert [f.codigo for f in leer_resumen(multi, "MP")] == ["10"]


def test_combinar_por_producto_suma_bodegas(multi):
    combinadas = servicios.combinar_por_producto(leer_resumen(multi))
    assert [(f.codigo, f.disponible, f.valor_inventario, f.bodega) for f in combinadas] == [
        ("10", 4025, 8050, "MP, PT"),  # 4125 + (-100)
        ("20", 50, 50, "PT"),
    ]
    p = combinadas[0]
    assert (p.entradas_totales, p.salidas_totales, p.costo_unitario) == (100, 2200, 2)
    k = calcular_kpis(combinadas)
    assert k.cantidad_referencias == 2 and k.refs_negativas == 0


def test_avisos_por_bodega_aunque_el_total_sea_positivo(multi):
    # Combinado, el 10 tiene 4,025 (sin aviso); en MP está en -100: sí avisa.
    bajos, negativos = generar_avisos(leer_resumen(multi), umbral=500)
    assert negativos == [Aviso("10", "Prueba", -100, "MP")]
    assert bajos == [Aviso("20", "Otro", 50, "PT")]
