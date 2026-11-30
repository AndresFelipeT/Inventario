"""Dashboard: tarjetas, filtro por bodega, gráfica, avisos y umbral configurable."""

from __future__ import annotations

import datetime as dt
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from inventario import config  # noqa: E402
from inventario import repositorio as repo  # noqa: E402
from inventario.main import crear_aplicacion  # noqa: E402
from inventario.repositorio import Movimiento, Producto  # noqa: E402
from inventario.servicios import ordenar_para_grafica  # noqa: E402
from inventario.ui import grafica  # noqa: E402
from inventario.ui import vista_dashboard  # noqa: E402
from inventario.ui.ventana_principal import VentanaPrincipal  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return crear_aplicacion([])


@pytest.fixture
def ventana(app, conn, monkeypatch):
    monkeypatch.setattr(config, "UMBRAL_STOCK_BAJO", 500)
    datos = [
        (1, "Tornillos", 1200, "Norte", 2),
        (2, "Tuercas", 300, "Norte", 1),
        (3, "Arandelas", 0, "Sur", 5),
        (4, "Clavos", 50, "Sur", 10),
        (5, "Brocas", 800, None, 100),
    ]
    for c, n, s, b, k in datos:
        repo.crear_producto(conn, Producto(c, n, s, b, k))
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 1), 4, salida=120))  # → -70
    v = VentanaPrincipal(conn, ":memory:")
    # Los diálogos de avisos se registran en vez de abrirse (son modales).
    v.dialogos = []
    v.dashboard._abrir = v.dialogos.append
    yield v
    v.close()


def _valores(d):
    return {
        nombre: (t.valor.text(), t.detalle.text())
        for nombre, t in [
            ("unidades", d.t_unidades), ("valor", d.t_valor), ("refs", d.t_referencias),
            ("con_stock", d.t_con_stock), ("cero", d.t_cero), ("neg", d.t_negativas),
            ("mas", d.t_mas), ("menos", d.t_menos), ("max", d.t_maximo), ("min", d.t_minimo),
        ]
    }


def test_tarjetas_todas(ventana):
    v = _valores(ventana.dashboard)
    assert v["unidades"] == ("2,230", "")  # 1200 + 300 + 0 - 70 + 800
    assert v["valor"] == ("$82,000", "")  # 2400 + 300 + 0 - 700 + 80000
    assert v["refs"][0] == "5"
    assert v["con_stock"] == ("3", "60% del total")
    assert v["cero"] == ("1", "20%")
    assert v["neg"] == ("1", "20%")
    assert v["mas"][0] == "Tornillos" and v["max"][0] == "1,200"
    assert v["menos"][0] == "Clavos" and v["min"][0] == "-70"


def test_combo_bodegas(ventana):
    combo = ventana.dashboard.bodega
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Todas", "Norte", "Sin bodega", "Sur"  # Brocas no tiene bodega
    ]
    assert combo.currentText() == "Todas"


def test_filtro_bodega_refresca_sin_avisos(ventana):
    ventana.dashboard.bodega.setCurrentText("Sur")
    v = _valores(ventana.dashboard)
    assert v["refs"][0] == "2" and v["unidades"][0] == "-70"
    assert v["mas"][0] == "Arandelas" and v["menos"][0] == "Clavos"
    assert len(ventana.dashboard.grafica.barras) == 2
    assert "bodega Sur" in ventana.dashboard.titulo_grafica.text()
    assert ventana.dialogos == []  # cambiar la bodega no muestra avisos


def test_filtro_se_conserva_al_refrescar(ventana, conn):
    ventana.dashboard.bodega.setCurrentText("Norte")
    repo.crear_producto(conn, Producto(9, "Nuevo", 1, "Este"))
    ventana.refrescar_todo()
    assert ventana.dashboard.bodega.currentText() == "Norte"
    assert ventana.dashboard.bodega.findText("Este") >= 0


def test_filtro_vuelve_a_todas_si_la_bodega_desaparece(ventana, conn):
    ventana.dashboard.bodega.setCurrentText("Sur")
    repo.borrar_movimiento(conn, repo.listar_movimientos(conn)[0].id)
    repo.borrar_producto(conn, 3)
    repo.borrar_producto(conn, 4)
    ventana.refrescar_todo()
    assert ventana.dashboard.bodega.currentText() == "Todas"


def test_actualizar_muestra_avisos(ventana):
    ventana.dashboard.btn_actualizar.click()
    titulos = [d.windowTitle() for d in ventana.dialogos]
    assert titulos == ["Stock bajo", "Stock negativo"]
    bajo, negativo = ventana.dialogos
    assert [a.codigo for a in bajo.avisos] == ["2", "3"]  # 300 y 0 (500 → límite)
    assert not bajo.critico and negativo.critico
    assert [(a.codigo, a.cantidad) for a in negativo.avisos] == [("4", -70)]
    assert "entre 0 y 500" in bajo.findChildren(vista_dashboard.QLabel)[1].text()


def test_actualizar_refresca_toda_la_app(ventana, conn):
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 2), 1, entrada=100))
    ventana.dashboard.btn_actualizar.click()
    assert ventana.dashboard.t_unidades.valor.text() == "2,330"
    assert ventana.resumen.total_unidades.valor.text() == "2,330"


def test_avisos_respetan_filtro(ventana):
    ventana.dashboard.bodega.setCurrentText("Norte")
    ventana.dashboard.btn_actualizar.click()
    assert [d.windowTitle() for d in ventana.dialogos] == ["Stock bajo"]
    assert "en la bodega Norte" in ventana.dialogos[0].findChildren(
        vista_dashboard.QLabel)[1].text()


def test_sin_avisos_mensaje_en_barra_de_estado(ventana, conn):
    ventana.dashboard.bodega.setCurrentText("Norte")
    repo.actualizar_producto(conn, 2, Producto(2, "Tuercas", 900, "Norte"))
    ventana.dashboard.btn_actualizar.click()
    assert ventana.dialogos == []
    assert "Sin avisos" in ventana.statusBar().currentMessage()


def test_grafica_orden_y_colores(ventana):
    g = ventana.dashboard.grafica
    assert [f.codigo for f in g.filas] == ["1", "5", "2", "3", "4"]  # mayor a menor
    assert [b.color for b in g.barras] == [grafica.COLOR_BARRA] * 4 + [grafica.COLOR_NEGATIVO]
    assert [b.etiqueta for b in g.barras if b.etiqueta] == ["-70"]  # solo las negativas


def test_dashboard_sin_datos(app, conn):
    v = VentanaPrincipal(conn, ":memory:")
    d = _valores(v.dashboard)
    assert d["refs"][0] == "0" and d["unidades"][0] == "0" and d["valor"][0] == "$0"
    assert d["mas"][0] == "-" and d["menos"][0] == "-"
    assert d["con_stock"][1] == "0% del total"
    assert v.dashboard.vacio.isVisibleTo(v.dashboard)
    assert v.dashboard.grafica.barras == []
    v.close()


def test_ordenar_para_grafica_empates_por_codigo(conn, agregar):
    agregar(3, "C", saldo=5)
    agregar(1, "A", saldo=5)
    agregar(2, "B", saldo=9)
    assert [f.codigo for f in ordenar_para_grafica(repo.leer_resumen(conn))] == ["2", "1", "3"]


@pytest.mark.parametrize(
    ("contenido", "esperado"),
    [
        ("umbral_stock_bajo = 200\n", 200),
        ("umbral_stock_bajo = 750.5\n", 750.5),
        ("otro = 1\n", 500),
        ("umbral_stock_bajo = -5\n", 500),
        ('umbral_stock_bajo = "mucho"\n', 500),
        ("esto no es toml = = =\n", 500),
        (None, 500),
    ],
)
def test_umbral_desde_config_toml(tmp_path, contenido, esperado):
    ruta = tmp_path / "config.toml"
    if contenido is not None:
        ruta.write_text(contenido, encoding="utf-8")
    assert config.leer_umbral(ruta) == esperado


def test_config_toml_del_proyecto_es_valido():
    assert config.leer_config()["umbral_stock_bajo"] == 500


def _filas(n: int) -> list:
    from inventario.servicios import FilaResumen

    # Disponible = n - código: el código 1 es el de más stock; los últimos, negativos.
    return [FilaResumen(c, f"P{c}", 0, 0, n - c - 3, 0, 0, "") for c in range(1, n + 1)]


def test_grafica_con_pocos_productos_los_muestra_todos(app):
    g = grafica.GraficaDisponible()
    g.dibujar(_filas(20))
    assert len(g.barras) == 20 and not g.recortada
    assert all(isinstance(r, grafica.Barra) for r in g.renglones)  # sin títulos


def test_grafica_con_muchos_productos_muestra_extremos(app):
    g = grafica.GraficaDisponible()
    g.dibujar(_filas(25))
    assert g.recortada and g.total == 25
    assert [b.fila.codigo for b in g.barras] == list(range(1, 11)) + list(range(16, 26))
    titulos = [r for r in g.renglones if isinstance(r, str)]
    assert titulos == ["Los 10 con más stock", "Los 10 con menos stock"]
    assert g.renglones[0] == titulos[0] and g.renglones[11] == titulos[1]
    # Los negativos (los de menos stock) siguen a la vista y en rojo.
    assert [b.fila.disponible for b in g.barras[-3:]] == [-1, -2, -3]
    assert g.barras[-1].color == grafica.COLOR_NEGATIVO


def test_nota_avisa_del_recorte(app, conn, agregar):
    for c in range(100, 125):
        agregar(c, f"Producto {c}", saldo=c)
    v = VentanaPrincipal(conn, ":memory:")
    nota = v.dashboard.nota_grafica.text()
    assert "se muestran los 10 con más stock y los 10 con menos" in nota
    assert "lista completa en RESUMEN" in nota
    v.close()


def test_todas_combina_un_producto_en_varias_bodegas(ventana, conn):
    # Tuercas (2) también en Sur con -400: total 300 − 400 = −100.
    repo.crear_producto(conn, Producto(2, "Tuercas", -400, "Sur"))
    ventana.refrescar_todo()
    d = ventana.dashboard
    assert d.t_referencias.valor.text() == "5"  # productos distintos, no filas
    assert len(d.grafica.barras) == 5
    tuercas = next(b.fila for b in d.grafica.barras if b.fila.codigo == "2")
    assert (tuercas.disponible, tuercas.bodega) == (-100, "Norte, Sur")
    d.bodega.setCurrentText("Sur")
    assert d.t_referencias.valor.text() == "3"  # Arandelas, Clavos y Tuercas en Sur


def test_avisos_por_bodega_con_columna_bodega(ventana, conn):
    # Tornillos: Norte 1,200 + Sur 100 → combinado sin aviso, pero Sur avisa.
    repo.crear_producto(conn, Producto(1, "Tornillos", 100, "Sur"))
    ventana.dashboard.btn_actualizar.click()
    bajo = ventana.dialogos[0]
    assert ("1", "Sur") in [(a.codigo, a.bodega) for a in bajo.avisos]
    encabezados = [bajo.tabla.model().headerData(i, Qt.Orientation.Horizontal)
                   for i in range(bajo.tabla.model().columnCount())]
    assert encabezados == ["CÓDIGO", "PRODUCTO", "BODEGA", "CANTIDAD"]
    assert "revisado bodega por bodega" in bajo.findChildren(vista_dashboard.QLabel)[1].text()
