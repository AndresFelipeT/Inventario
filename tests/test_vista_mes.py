"""Sección INVENTARIO MES: cerrar el mes, ver la foto y los movimientos, deshacer."""

from __future__ import annotations

import datetime as dt
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from inventario import repositorio as repo  # noqa: E402
from inventario.main import crear_aplicacion  # noqa: E402
from inventario.repositorio import ErrorDatos, Movimiento, Producto  # noqa: E402
from inventario.ui.ventana_principal import VentanaPrincipal  # noqa: E402
from inventario.ui.vista_mes import DialogoCerrarMes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return crear_aplicacion([])


@pytest.fixture
def ventana(app, conn, monkeypatch):
    repo.crear_producto(conn, Producto(1, "Tornillo", 100, "Norte", costo=2))
    repo.crear_producto(conn, Producto(1, "Tornillo", 10, "Sur"))
    repo.crear_producto(conn, Producto(2, "Tuerca", 5, "Norte"))
    for dia, codigo, bodega, e, s in [(3, 1, "Norte", 50, 0), (20, 1, "Norte", 0, 30),
                                      (15, 2, "Norte", 0, 8)]:
        repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, dia), codigo, e, s,
                                               bodega=bodega))
    # Los cuadros de mensaje modales se responden solos.
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    v = VentanaPrincipal(conn, ":memory:")
    v.show()
    v.ir_a(4)
    yield v
    v.close()


def _cerrar(v, monkeypatch, mes="2026-11"):
    """Cierra ``mes`` como si el usuario lo eligiera y confirmara en el diálogo."""
    def ejecutar(dialogo):
        dialogo.mes.setCurrentIndex(int(mes[5:]) - 1)
        dialogo.anio.setValue(int(mes[:4]))
        dialogo._cerrar()
        return dialogo.cierre is not None
    monkeypatch.setattr(DialogoCerrarMes, "exec", ejecutar)
    return v.inventario_mes.cerrar_mes()


def test_seccion_vacia_explica_que_hacer(ventana):
    m = ventana.inventario_mes
    assert ventana.SECCIONES[4] == "INVENTARIO MES"
    assert not m.vacio.isHidden() and m.tabla.isHidden()
    assert "Aún no hay meses cerrados" in m.vacio.text()
    assert not m.btn_deshacer.isEnabled()


def test_dialogo_resume_lo_que_hara(ventana, conn):
    d = DialogoCerrarMes(conn)
    d.mes.setCurrentIndex(10)
    d.anio.setValue(2026)
    texto = d.detalle.text()
    assert "Noviembre 2026" in texto and "<b>3</b> movimientos" in texto
    assert d.btn_cerrar.isEnabled()


def test_cerrar_mes_muestra_la_foto(ventana, conn, monkeypatch):
    assert _cerrar(ventana, monkeypatch)
    m = ventana.inventario_mes
    assert m.mes.currentText() == "Noviembre 2026" and m.tabla.isVisible()
    filas = {(f.codigo, f.bodega): f for f in m.modelo.filas()}
    assert len(filas) == 3
    textos = lambda fila: [m.modelo.data(m.modelo.index(fila, c))  # noqa: E731
                           for c in range(m.modelo.columnCount())]
    fila_tuerca = next(i for i, f in enumerate(m.modelo.filas()) if f.codigo == "2")
    # Tuerca no tiene precio: PRECIO y VALOR muestran «-».
    assert textos(fila_tuerca)[-2:] == ["-", "-"]
    fila_norte = next(i for i, f in enumerate(m.modelo.filas())
                      if (f.codigo, f.bodega) == ("1", "Norte"))
    assert textos(fila_norte)[3:] == ["100", "50", "30", "120", "$2.00", "$240"]
    assert "Total unidades al cierre: 127" in m.totales.text()
    # REGISTRO quedó vacío y los saldos iniciales traspasados.
    assert ventana.registro.proxy.rowCount() == 0
    assert repo.obtener_producto(conn, 1, "Norte").saldo_inicial == 120


def test_clic_en_producto_muestra_sus_movimientos(ventana, monkeypatch):
    _cerrar(ventana, monkeypatch)
    m = ventana.inventario_mes
    assert "Haga clic en un producto" in m.titulo_movimientos.text()
    m.refrescar(seleccionar=("1", "Norte"))
    assert "«Tornillo» (1) en Norte — Noviembre 2026: 2 movimientos" in (
        m.titulo_movimientos.text())
    assert m.modelo_movimientos.rowCount() == 2
    m.refrescar(seleccionar=("1", "Sur"))
    assert "sin movimientos" in m.titulo_movimientos.text()


def test_filtro_de_bodega(ventana, monkeypatch):
    _cerrar(ventana, monkeypatch)
    m = ventana.inventario_mes
    assert [m.bodega.itemText(i) for i in range(m.bodega.count())] == ["Todas", "Norte", "Sur"]
    m.bodega.setCurrentText("Sur")
    assert [(f.codigo, f.bodega) for f in m.modelo.filas()] == [("1", "Sur")]


def test_no_se_puede_volver_a_cerrar_el_mismo_mes(ventana, conn, monkeypatch):
    _cerrar(ventana, monkeypatch)
    d = DialogoCerrarMes(conn)
    assert d.mes_elegido() > "2026-11"  # sugiere el mes siguiente al último cerrado
    d.mes.setCurrentIndex(10)
    d.anio.setValue(2026)
    assert not d.btn_cerrar.isEnabled() and "ya está cerrado" in d.detalle.text()


def test_registro_rechaza_fechas_del_mes_cerrado(ventana, conn, monkeypatch):
    _cerrar(ventana, monkeypatch)
    with pytest.raises(ErrorDatos, match="Noviembre 2026 ya está cerrado"):
        repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 30), 2, 1, bodega="Norte"))


def test_deshacer_ultimo_cierre(ventana, conn, monkeypatch):
    _cerrar(ventana, monkeypatch)
    m = ventana.inventario_mes
    assert m.deshacer()
    assert not m.vacio.isHidden()  # ya no hay meses cerrados
    assert ventana.registro.proxy.rowCount() == 3
    assert repo.obtener_producto(conn, 1, "Norte").saldo_inicial == 100


def test_dos_meses_y_el_combo(ventana, conn, monkeypatch):
    _cerrar(ventana, monkeypatch, "2026-11")
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 12, 5), 2, 3, bodega="Norte"))
    _cerrar(ventana, monkeypatch, "2026-12")
    m = ventana.inventario_mes
    assert [m.mes.itemText(i) for i in range(m.mes.count())] == [
        "Diciembre 2026", "Noviembre 2026"]
    m.mes.setCurrentIndex(1)  # ver noviembre otra vez
    tuerca = next(f for f in m.modelo.filas() if f.codigo == "2")
    assert (tuerca.saldo_inicial, tuerca.disponible) == (5, -3)
    m.mes.setCurrentIndex(0)
    tuerca = next(f for f in m.modelo.filas() if f.codigo == "2")
    assert (tuerca.saldo_inicial, tuerca.entradas, tuerca.disponible) == (-3, 3, 0)
