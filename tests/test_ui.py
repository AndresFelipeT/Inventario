"""Pruebas de humo de la interfaz, sin abrir ventanas (plataforma «offscreen»)."""

from __future__ import annotations

import datetime as dt
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import openpyxl  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from inventario import repositorio as repo  # noqa: E402
from inventario.main import aplicar_paleta_clara, crear_aplicacion  # noqa: E402
from inventario.repositorio import ErrorDatos, Movimiento, Producto  # noqa: E402
from inventario.ui.comunes import campo_numero  # noqa: E402
from inventario.ui.dialogo_importar import DialogoImportar  # noqa: E402
from inventario.ui.ventana_principal import VentanaPrincipal  # noqa: E402
from inventario.ui.vista_productos import DialogoProducto  # noqa: E402
from inventario.ui.vista_registro import DialogoMovimiento  # noqa: E402
from tests.test_importar_excel import crear_libro  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return crear_aplicacion([])


@pytest.fixture
def ventana(app, conn):
    repo.crear_producto(conn, Producto(1, "Tornillo Hexagonal", 100, "Norte"))
    repo.crear_producto(conn, Producto(2, "Tuerca", 0, "Sur"))
    repo.guardar_costo(conn, 1, 2)
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 1), 2, salida=5))
    v = VentanaPrincipal(conn, ":memory:")
    yield v
    v.close()


@pytest.fixture
def sin_mensajes(monkeypatch):
    """Sustituye los cuadros de mensaje modales y guarda lo que se habría mostrado."""
    vistos: list[tuple[str, str]] = []
    for tipo in ("information", "warning", "critical"):
        monkeypatch.setattr(
            QMessageBox, tipo,
            lambda _p, titulo, texto, *a, _t=tipo, **k: vistos.append((titulo, texto)),
        )
    return vistos


def test_titulo_y_navegacion(ventana):
    assert ventana.windowTitle() == "Administración del Inventario"
    assert ventana.btn_importar.text() == "Importar"
    assert [b.text() for b in ventana.grupo.buttons()] == [
        "PRODUCTO", "REGISTRO", "RESUMEN", "DASHBOARD", "INVENTARIO MES"
    ]
    for i in range(4):
        ventana.ir_a(i)
        assert ventana.pila.currentIndex() == i
        assert ventana.grupo.checkedId() == i  # sección activa resaltada


def test_productos_muestra_costo_entre_producto_y_saldo(ventana):
    modelo = ventana.productos.modelo
    titulos = [modelo.headerData(i, Qt.Orientation.Horizontal) for i in range(4)]
    assert titulos == ["CÓDIGO", "PRODUCTO", "COSTO", "SALDO INICIAL"]
    assert modelo.data(modelo.index(0, 2)) == "$2.00"
    assert modelo.data(modelo.index(1, 2)) == ""  # sin costo


def test_paleta_clara_aunque_windows_este_en_modo_oscuro(app):
    # Simula el modo oscuro y vuelve a aplicar la paleta de la app.
    oscura = QPalette(QColor("#202020"))
    app.setPalette(oscura)
    aplicar_paleta_clara(app)
    campo = campo_numero()
    paleta = campo.palette()
    assert paleta.color(QPalette.ColorRole.Base) == QColor("white")
    assert paleta.color(QPalette.ColorRole.Text).lightness() < 80


def test_vistas_cargadas(ventana):
    assert ventana.productos.proxy.rowCount() == 2
    assert ventana.registro.proxy.rowCount() == 1
    assert ventana.resumen.total_unidades.valor.text() == "95"
    assert ventana.resumen.total_valor.valor.text() == "$200"
    assert ventana.resumen.total_negativos.valor.text() == "1"


@pytest.mark.parametrize(("texto", "filas"), [
    ("tuerca", 1), ("HEXAGONAL", 1), ("2", 1), ("", 2), ("zzz", 0),
])
def test_busqueda_por_codigo_o_nombre(ventana, texto, filas):
    ventana.productos.busqueda.setText(texto)
    assert ventana.productos.proxy.rowCount() == filas


def test_busqueda_sin_tildes(ventana, conn):
    repo.crear_producto(conn, Producto(3, "Cañería PVC Unión"))
    ventana.refrescar_todo()
    ventana.productos.busqueda.setText("union")
    assert ventana.productos.proxy.rowCount() == 1


def test_borrar_producto_con_movimientos_muestra_mensaje(ventana, sin_mensajes):
    vista = ventana.productos
    vista.refrescar(seleccionar=("2", "Sur"))
    vista._borrar()
    assert sin_mensajes and "1 movimiento registrado" in sin_mensajes[0][1]
    assert repo.obtener_producto(vista.conn, 2) is not None


def test_cambio_de_datos_refresca_resumen(ventana, conn):
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 2), 1, entrada=10))
    ventana.registro.datos_cambiados.emit()
    assert ventana.resumen.total_unidades.valor.text() == "105"


def test_dialogo_producto_guarda_y_valida(app, conn):
    d = DialogoProducto(conn, None)
    d.codigo.setText("7")
    d.nombre.setText("Clavos")
    d.agregar_costo.click()  # la base no tiene costos: el campo está oculto
    d.costo.setValue(3.25)
    d.saldo.setValue(12.5)
    d.bodega.setCurrentText("Centro")
    d.guardar()
    assert repo.obtener_producto(conn, 7) == Producto("7", "Clavos", 12.5, "Centro", 3.25)

    editar = DialogoProducto(conn, repo.obtener_producto(conn, 7))
    assert editar.costo.value() == 3.25
    editar.costo.setValue(4)
    editar.guardar()
    assert repo.obtener_costo(conn, 7) == 4

    otro = DialogoProducto(conn, None)
    otro.codigo.setText("7")
    otro.nombre.setText("Repetido")
    otro.bodega.setCurrentText("Centro")
    with pytest.raises(ErrorDatos, match="ya está en la bodega «Centro»"):
        otro.guardar()


def test_dialogo_producto_codigo_existente_va_a_otra_bodega(app, conn):
    repo.crear_producto(conn, Producto(7, "Clavos", 12, "Centro", costo=3))
    d = DialogoProducto(conn, None)
    d.codigo.setText("7")
    # Trae nombre y costo, y avisa que se agregará a otra bodega.
    assert d.nombre.text() == "Clavos" and d.costo.value() == 3
    assert "ya existe (en Centro)" in d.nota.text()
    d.bodega.setCurrentText("Sur")
    d.saldo.setValue(4)
    d.guardar()
    assert [(p.bodega, p.saldo_inicial) for p in repo.listar_productos(conn)] == [
        ("Centro", 12), ("Sur", 4),
    ]


def test_registro_pide_bodega_si_el_producto_esta_en_varias(app, conn):
    repo.crear_producto(conn, Producto(7, "Clavos", 12, "Centro"))
    repo.crear_producto(conn, Producto(7, "Clavos", 0, "Sur"))
    repo.crear_producto(conn, Producto(8, "Tuercas", 0, "Norte"))
    d = DialogoMovimiento(conn, None)
    d.codigo.setText("8")  # una sola bodega: elegida sola
    assert d.bodega.currentText() == "Norte" and d.bodega.isEnabled()
    d.codigo.setText("7")
    assert [d.bodega.itemText(i) for i in range(d.bodega.count())] == ["Centro", "Sur"]
    assert d.bodega.currentText() == "" and d.bodega.placeholderText() == "Elija la bodega"
    d.entrada.setValue(5)
    with pytest.raises(ErrorDatos, match="indique en cuál"):
        d.guardar()
    d.bodega.setCurrentText("Sur")
    d.guardar()
    assert repo.leer_resumen(conn, "Sur")[0].disponible == 5


def test_registro_autocompleta_nombre(ventana, conn):
    d = DialogoMovimiento(conn, None)
    assert d.fecha.date().toPython() == dt.date.today()
    d.codigo.setText("1")
    assert d.nombre.text() == "Tornillo Hexagonal"
    d.codigo.setText("999")
    assert d.nombre.text() == "Código no encontrado"
    d.codigo.setText("2 — Tuerca")  # texto elegido en la lista
    assert d.nombre.text() == "Tuerca"
    d.salida.setValue(3)
    d.guardar()
    assert repo.contar_movimientos(conn, 2) == 2


def test_registro_guardar_y_nuevo(ventana, conn, sin_mensajes):
    d = DialogoMovimiento(conn, None)
    for _ in range(2):
        d.codigo.setText("1")
        d.entrada.setValue(4)
        d._guardar_y_nuevo()
    assert d.guardados == 2 and d.codigo.text() == "" and d.entrada.value() == 0
    assert repo.contar_movimientos(conn, 1) == 2
    d._guardar_y_nuevo()  # vacío → aviso, no guarda
    assert sin_mensajes and d.guardados == 2


def test_dialogo_importar(ventana, conn, tmp_path, sin_mensajes):
    ruta = crear_libro(tmp_path / "l.xlsx", {
        "PT": [[10000, "Prueba", 4025], [1, "Tornillo Hexagonal", 7]],
        "MP": [[10000, "Prueba", 2100], ["x y", "Malo", 1]],
    })
    d = DialogoImportar(conn, ruta)
    assert d.n_productos.text() == "2"
    assert d.n_saldos.text() == "3"
    assert d.n_costos.text() == "0"  # el libro no trae columna Costo
    assert d.n_bodegas.text() == "PT (2), MP (1)"
    assert "código no válido: 'x y'" in d.advertencias.toPlainText()
    assert not hasattr(d, "omitir_dummy") and not hasattr(d, "reemplazar")
    d._importar()
    assert repo.bodegas_de(conn, 10000) == ["MP", "PT"]
    assert repo.bodegas_de(conn, 1) == ["Norte", "PT"]  # 1 ya estaba en Norte
    assert repo.contar_movimientos(conn) == 1  # los movimientos no se tocan
    assert "Productos importados: 2" in sin_mensajes[-1][1]


def test_dialogo_importar_libro_sin_formato_desactiva_boton(ventana, conn, tmp_path,
                                                             sin_mensajes):
    ruta = tmp_path / "d.xlsx"
    libro = openpyxl.Workbook()
    libro.active["A1"] = "nada que importar"
    libro.save(ruta)
    d = DialogoImportar(conn, ruta)
    assert d.n_productos.text() == "-"
    assert not d.btn_importar.isEnabled()
    assert "Ninguna hoja" in sin_mensajes[-1][1]


# --- Costo oculto mientras no haya costos -------------------------------------------


@pytest.fixture
def sin_costos(app, conn):
    repo.crear_producto(conn, Producto(1, "Tornillo", 100, "Norte"))
    repo.crear_producto(conn, Producto(2, "Tuerca", -5, "Sur"))
    v = VentanaPrincipal(conn, ":memory:")
    v.show()
    yield v
    v.close()


def _visible_costo(v):
    return {
        "producto_columna": not v.productos.tabla.isColumnHidden(2),
        "resumen_costo": not v.resumen.tabla.isColumnHidden(5),
        "resumen_valor": not v.resumen.tabla.isColumnHidden(6),
        "resumen_total": v.resumen.total_valor.isVisible(),
        "tarjeta_valor": not v.dashboard.t_valor.isHidden(),
    }


def test_sin_costos_todo_lo_de_costo_esta_oculto(sin_costos):
    v = sin_costos
    v.ir_a(2)  # RESUMEN a la vista, para que isVisible() tenga sentido
    assert not any(_visible_costo(v).values())
    # TOTAL UNIDADES ocupa el lugar de la tarjeta de valor (dos columnas).
    assert v.dashboard.rejilla.getItemPosition(
        v.dashboard.rejilla.indexOf(v.dashboard.t_unidades)) == (0, 0, 1, 2)


def test_al_agregar_un_costo_aparece_todo(sin_costos, conn):
    v = sin_costos
    repo.guardar_costo(conn, 1, 2.5)
    v.refrescar_todo()
    v.ir_a(2)
    assert all(_visible_costo(v).values())
    assert v.dashboard.rejilla.getItemPosition(
        v.dashboard.rejilla.indexOf(v.dashboard.t_unidades)) == (0, 0, 1, 1)
    repo.borrar_costo(conn, 1)  # sin costos otra vez: se vuelve a ocultar
    v.refrescar_todo()
    assert not any(_visible_costo(v).values())


def test_formulario_sin_costos_no_guarda_costo_cero(sin_costos, conn):
    d = DialogoProducto(conn, None)
    assert not d.costo_visible
    d.codigo.setText("3")
    d.nombre.setText("Arandela")
    d.guardar()
    assert not repo.hay_costos(conn)  # no se creó un costo de $0
    editar = DialogoProducto(conn, repo.obtener_producto(conn, 3))
    editar.saldo.setValue(9)
    editar.guardar()
    assert not repo.hay_costos(conn)


def test_formulario_enlace_agregar_costo(sin_costos, conn):
    d = DialogoProducto(conn, repo.obtener_producto(conn, 1))
    assert not d.costo_visible and not d.agregar_costo.isHidden()
    d.agregar_costo.click()
    assert d.costo_visible
    d.costo.setValue(4)
    d.guardar()
    assert repo.obtener_costo(conn, 1) == 4
    # Con costos en la base, el campo se ve directamente (también en otros productos).
    assert DialogoProducto(conn, repo.obtener_producto(conn, 2)).costo_visible


def test_formulario_con_costos_producto_sin_costo_no_guarda_cero(app, conn):
    repo.crear_producto(conn, Producto(1, "A", 0, "Norte", costo=5))
    repo.crear_producto(conn, Producto(2, "B", 0, "Norte"))
    d = DialogoProducto(conn, repo.obtener_producto(conn, 2))
    assert d.costo_visible
    d.saldo.setValue(3)
    d.guardar()  # el costo no se tocó: B sigue sin costo
    assert repo.obtener_costo(conn, 2) is None



def test_dialogo_importar_confirma_antes_de_reemplazar(ventana, conn, tmp_path, monkeypatch):
    # Tornillo (1) ya está en Norte con 100: el libro trae 250.
    ruta = crear_libro(tmp_path / "l.xlsx", {"Norte": [[1, "Tornillo Hexagonal", 250]]})
    preguntas: list[str] = []
    respuesta = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda _p, _t, texto, *a, **k: preguntas.append(texto) or respuesta[0])
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    d = DialogoImportar(conn, ruta)
    d._importar()  # responde No: no se guarda nada
    assert "1 en Norte: 100 → 250" in preguntas[0]
    assert repo.obtener_producto(conn, 1).saldo_inicial == 100
    respuesta[0] = QMessageBox.StandardButton.Yes
    d._importar()
    assert repo.obtener_producto(conn, 1).saldo_inicial == 250



# --- «Nuevo» con un código existente y otro nombre: confirmar antes de renombrar -----


def _nuevo_con(conn, codigo, nombre, bodega, respuesta, preguntas):
    d = DialogoProducto(conn, None)
    d.codigo.setText(codigo)
    d.nombre.setText(nombre)
    d.bodega.setCurrentText(bodega)
    d._preguntar = lambda _t, texto: preguntas.append(texto) or respuesta
    return d._intentar_guardar()


def test_nuevo_con_otro_nombre_pide_confirmar(app, conn, sin_mensajes):
    repo.crear_producto(conn, Producto("110", "Product", 5, "Norte"))
    preguntas: list[str] = []
    # «No»: no se guarda nada, sin mensaje de error, el formulario sigue abierto.
    assert not _nuevo_con(conn, "110", "Product2", "Sur", False, preguntas)
    assert "ya existe como «Product» (en Norte)" in preguntas[0]
    assert "cambiará a «Product2» en todas sus bodegas" in preguntas[0]
    assert repo.bodegas_de(conn, "110") == ["Norte"] and sin_mensajes == []
    # «Sí»: se agrega a Sur y el nombre cambia en todas sus bodegas.
    assert _nuevo_con(conn, "110", "Product2", "Sur", True, preguntas)
    assert {p.producto for p in repo.listar_productos(conn)} == {"Product2"}
    assert repo.bodegas_de(conn, "110") == ["Norte", "Sur"]


def test_nuevo_con_el_mismo_nombre_no_pregunta(app, conn, sin_mensajes):
    repo.crear_producto(conn, Producto("110", "Product", 5, "Norte"))
    preguntas: list[str] = []
    assert _nuevo_con(conn, "110", "Product", "Sur", False, preguntas)
    assert preguntas == []


def test_nuevo_en_la_misma_bodega_da_el_error_sin_preguntar(app, conn, sin_mensajes):
    repo.crear_producto(conn, Producto("110", "Product", 5, "Norte"))
    preguntas: list[str] = []
    assert not _nuevo_con(conn, "110", "Product2", "Norte", True, preguntas)
    assert preguntas == []
    assert "ya está en la bodega «Norte»" in sin_mensajes[-1][1]
    assert repo.nombre_producto(conn, "110") == "Product"
