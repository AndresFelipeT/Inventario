"""Cierre de mes («Inventario Mes»): foto, traspaso de saldos, historial y deshacer."""

from __future__ import annotations

import datetime as dt

import pytest

from inventario import repositorio as repo
from inventario.repositorio import ErrorDatos, Movimiento, Producto


def _mov(conn, dia, codigo, bodega, entrada=0, salida=0, mes=11, obs=None):
    return repo.crear_movimiento(conn, Movimiento(
        dt.date(2026, mes, dia), codigo, entrada, salida, obs, bodega=bodega))


@pytest.fixture
def base(conn):
    repo.crear_producto(conn, Producto(1, "Tornillo", 100, "Norte", costo=2))
    repo.crear_producto(conn, Producto(1, "Tornillo", 10, "Sur"))
    repo.crear_producto(conn, Producto(2, "Tuerca", 5, "Norte"))  # sin costo
    _mov(conn, 3, 1, "Norte", entrada=50, obs="compra")
    _mov(conn, 20, 1, "Norte", salida=30)
    _mov(conn, 15, 2, "Norte", salida=8)          # Tuerca queda en -3
    _mov(conn, 2, 1, "Norte", entrada=7, mes=12)  # diciembre: no entra en noviembre
    return conn


def _foto(conn, mes="2026-11"):
    return {(f.codigo, f.bodega): f for f in repo.existencias_cierre(conn, mes)}


def test_nombres_y_fechas_de_mes():
    assert repo.nombre_mes("2026-11") == "Noviembre 2026"
    assert repo.fin_de_mes("2026-02") == dt.date(2026, 2, 28)
    assert repo.fin_de_mes("2028-02") == dt.date(2028, 2, 29)
    assert repo.mes_de(dt.date(2026, 1, 9)) == "2026-01"
    for malo in ("2026-13", "26-11", "noviembre"):
        with pytest.raises(ErrorDatos):
            repo.fin_de_mes(malo)


def test_resumen_antes_de_cerrar(base):
    r = repo.resumen_cierre(base, "2026-11")
    assert (r.filas, r.movimientos, r.posteriores) == (3, 3, 1)


def test_cerrar_mes_guarda_la_foto(base):
    cierre = repo.cerrar_mes(base, "2026-11")
    assert (cierre.mes, cierre.filas, cierre.movimientos) == ("2026-11", 3, 3)
    foto = _foto(base)
    norte = foto[("1", "Norte")]
    assert (norte.producto, norte.saldo_inicial, norte.entradas, norte.salidas,
            norte.disponible, norte.costo, norte.valor) == ("Tornillo", 100, 50, 30, 120, 2, 240)
    assert (foto[("1", "Sur")].disponible, foto[("1", "Sur")].costo) == (10, 2)
    tuerca = foto[("2", "Norte")]
    assert (tuerca.disponible, tuerca.costo, tuerca.valor) == (-3, None, None)  # «-»


def test_cerrar_mes_traspasa_saldos_y_vacia_registro(base):
    antes = {(f.codigo, f.bodega): f.disponible for f in repo.leer_resumen(base)}
    repo.cerrar_mes(base, "2026-11")
    # El disponible no cambia: el saldo inicial absorbe los movimientos archivados.
    despues = {(f.codigo, f.bodega): f.disponible for f in repo.leer_resumen(base)}
    assert antes == despues
    assert repo.obtener_producto(base, 1, "Norte").saldo_inicial == 120
    assert repo.obtener_producto(base, 2).saldo_inicial == -3
    # En REGISTRO solo queda el movimiento de diciembre.
    assert [m.fecha for m in repo.listar_movimientos(base)] == [dt.date(2026, 12, 2)]


def test_movimientos_del_mes_cerrado_por_producto(base):
    repo.cerrar_mes(base, "2026-11")
    movs = repo.movimientos_cierre(base, "2026-11", 1, "Norte")
    assert [(m.fecha.day, m.entrada, m.salida, m.observaciones) for m in movs] == [
        (3, 50, 0, "compra"), (20, 0, 30, None),
    ]
    assert movs[0].producto == "Tornillo"
    assert repo.movimientos_cierre(base, "2026-11", 1, "Sur") == []


def test_solo_se_cierra_un_mes_posterior(base):
    repo.cerrar_mes(base, "2026-11")
    for mes in ("2026-11", "2026-10"):
        with pytest.raises(ErrorDatos, match="Noviembre 2026 ya está cerrado"):
            repo.cerrar_mes(base, mes)
    repo.cerrar_mes(base, "2026-12")
    assert [c.mes for c in repo.listar_cierres(base)] == ["2026-12", "2026-11"]
    assert repo.obtener_producto(base, 1, "Norte").saldo_inicial == 127  # 120 + 7


def test_no_se_registran_movimientos_en_un_mes_cerrado(base):
    repo.cerrar_mes(base, "2026-11")
    with pytest.raises(ErrorDatos, match="Noviembre 2026 ya está cerrado"):
        _mov(base, 30, 1, "Norte", entrada=1)
    m = repo.listar_movimientos(base)[0]  # el de diciembre
    with pytest.raises(ErrorDatos, match="ya está cerrado"):
        repo.actualizar_movimiento(base, Movimiento(
            dt.date(2026, 11, 5), m.codigo, m.entrada, m.salida, id=m.id, bodega=m.bodega))
    _mov(base, 1, 1, "Norte", entrada=1, mes=12)  # diciembre sí


def test_deshacer_ultimo_cierre_deja_todo_como_estaba(base):
    productos = repo.listar_productos(base)
    movimientos = repo.listar_movimientos(base)
    repo.cerrar_mes(base, "2026-11")
    deshecho = repo.deshacer_ultimo_cierre(base)
    assert deshecho.mes == "2026-11"
    assert repo.listar_productos(base) == productos
    assert repo.listar_movimientos(base) == movimientos  # mismos ids y datos
    assert repo.listar_cierres(base) == []
    with pytest.raises(ErrorDatos, match="No hay ningún mes cerrado"):
        repo.deshacer_ultimo_cierre(base)


def test_deshacer_conserva_lo_registrado_despues(base):
    repo.cerrar_mes(base, "2026-11")
    nuevo = _mov(base, 5, 2, "Norte", entrada=4, mes=12)
    repo.deshacer_ultimo_cierre(base)
    ids = [m.id for m in repo.listar_movimientos(base)]
    assert nuevo in ids and len(ids) == 5


def test_historial_sobrevive_a_borrar_el_producto(base):
    repo.cerrar_mes(base, "2026-11")
    repo.borrar_producto(base, 1, "Sur")  # sin movimientos en REGISTRO: se puede
    assert ("1", "Sur") in _foto(base)      # la foto de noviembre sigue igual
    repo.deshacer_ultimo_cierre(base)     # y al deshacer, vuelve
    assert repo.bodegas_de(base, 1) == ["Norte", "Sur"]


def test_no_se_cierra_sin_productos(conn):
    with pytest.raises(ErrorDatos, match="No hay productos"):
        repo.cerrar_mes(conn, "2026-11")


def test_cierre_es_atomico(base, monkeypatch):
    movimientos = repo.listar_movimientos(base)
    original = base.execute

    class Falla(Exception):
        pass

    def ejecutar(sql, *args):
        if sql.startswith("UPDATE existencias SET saldo_inicial"):
            raise Falla
        return original(sql, *args)

    class Conexion:  # envoltorio: sqlite3.Connection no deja reemplazar execute
        def __getattr__(self, nombre):
            return getattr(base, nombre)

        def __enter__(self):
            return base.__enter__()

        def __exit__(self, *a):
            return base.__exit__(*a)

        execute = staticmethod(ejecutar)

    with pytest.raises(Falla):
        repo.cerrar_mes(Conexion(), "2026-11")
    assert repo.listar_cierres(base) == []
    assert repo.listar_movimientos(base) == movimientos
