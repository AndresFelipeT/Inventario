"""Sección DASHBOARD (antes hojas Dashboard + SKU y módulo VBA Módulo3).

Solo lectura. El filtro de bodega afecta a tarjetas, gráfica y avisos.
- Cambiar la bodega refresca SIN avisos.
- El botón ACTUALIZAR refresca toda la aplicación y muestra los avisos.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from inventario import config
from inventario import repositorio as repo
from inventario.servicios import (
    KPIs,
    Aviso,
    FilaResumen,
    calcular_kpis,
    combinar_por_producto,
    formato_cantidad,
    formato_entero,
    formato_moneda,
    formato_pct,
    formato_texto,
    generar_avisos,
)
from inventario.ui.comunes import boton, preparar_tabla, titulo_seccion
from inventario.ui.grafica import POR_GRUPO, GraficaDisponible
from inventario.ui.modelos_tabla import Columna, DERECHA, ModeloTabla, columna_codigo



# --- Tarjetas -------------------------------------------------------------------------


class Tarjeta(QFrame):
    def __init__(
        self, titulo: str, *, destacada: bool = False, texto: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("tarjeta", True)
        self.setProperty("destacada", destacada)
        # Altura fija: todas las tarjetas de una fila alineadas aunque un nombre
        # de producto ocupe dos líneas.
        self.setFixedHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.titulo = QLabel(titulo)
        self.titulo.setObjectName("tarjetaTitulo")
        self.valor = QLabel("-")
        self.valor.setObjectName("tarjetaValor")
        self.valor.setProperty("texto", texto)
        # Las tarjetas de texto (nombres de producto) muestran como máximo dos
        # líneas; si no cabe, se corta con «…» y el nombre completo va en la ayuda.
        self._es_texto = texto
        self._texto_completo = "-"
        self.detalle = QLabel("")
        self.detalle.setObjectName("tarjetaDetalle")

        caja = QVBoxLayout(self)
        caja.setContentsMargins(14, 10, 12, 10)
        caja.setSpacing(2)
        caja.addWidget(self.titulo)
        caja.addWidget(self.valor)
        caja.addStretch(1)
        caja.addWidget(self.detalle)

    def mostrar(self, valor: str, detalle: str = "", *, negativo: bool = False) -> None:
        self._texto_completo = valor
        self.detalle.setText(detalle)
        self.valor.setProperty("negativo", negativo)
        self.valor.style().unpolish(self.valor)
        self.valor.style().polish(self.valor)
        self._ajustar_texto()

    @property
    def texto_completo(self) -> str:
        """Valor sin recortar (el que se ve puede llevar «…»)."""
        return self._texto_completo

    def resizeEvent(self, evento: Any) -> None:  # noqa: N802 (nombre de Qt)
        super().resizeEvent(evento)
        self._ajustar_texto()

    def _ajustar_texto(self) -> None:
        if not self._es_texto:
            self.valor.setText(self._texto_completo)
            return
        margenes = self.layout().contentsMargins()
        ancho = max(60, self.width() - margenes.left() - margenes.right() - 8)
        recortado = dos_lineas(self._texto_completo, QFontMetrics(self.valor.font()), ancho)
        self.valor.setText(recortado)
        self.valor.setToolTip(self._texto_completo if recortado != self._texto_completo else "")


def dos_lineas(texto: str, medidas: QFontMetrics, ancho: int) -> str:
    """Reparte ``texto`` en como mucho dos líneas de ``ancho`` píxeles (con «…»)."""
    palabras = texto.split()
    primera = ""
    while palabras:
        candidata = f"{primera} {palabras[0]}".strip()
        if medidas.horizontalAdvance(candidata) > ancho and primera:
            break
        primera = candidata
        palabras.pop(0)
    if not palabras:
        return medidas.elidedText(primera, Qt.TextElideMode.ElideRight, ancho)
    resto = " ".join(palabras)
    segunda = medidas.elidedText(resto, Qt.TextElideMode.ElideRight, ancho)
    return f"{medidas.elidedText(primera, Qt.TextElideMode.ElideRight, ancho)}\n{segunda}"


# --- Diálogo de avisos -------------------------------------------------------------------

COLUMNAS_AVISO = [
    columna_codigo(lambda a: a.codigo),
    Columna("PRODUCTO", lambda a: a.producto),
    Columna("BODEGA", lambda a: a.bodega),
    Columna("CANTIDAD", lambda a: a.cantidad, lambda a: formato_cantidad(a.cantidad),
            DERECHA, rojo=lambda a: a.cantidad < 0),
]


class DialogoAvisos(QDialog):
    """Reemplaza el MsgBox de MostrarAvisos: una tabla, sin límite de caracteres."""

    def __init__(
        self, titulo: str, mensaje: str, avisos: Sequence[Aviso], *, critico: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(620)
        self.critico = critico
        self.avisos = list(avisos)

        icono = QLabel()
        tipo = (QStyle.StandardPixmap.SP_MessageBoxCritical if critico
                else QStyle.StandardPixmap.SP_MessageBoxWarning)
        icono.setPixmap(self.style().standardIcon(tipo).pixmap(36, 36))
        texto = QLabel(mensaje)
        texto.setWordWrap(True)
        texto.setStyleSheet("font-size: 10.5pt;")
        cabecera = QHBoxLayout()
        cabecera.addWidget(icono, 0, Qt.AlignmentFlag.AlignTop)
        cabecera.addWidget(texto, 1)

        modelo = ModeloTabla(COLUMNAS_AVISO, self)
        modelo.set_filas(self.avisos)
        self.tabla = QTableView()
        preparar_tabla(self.tabla)
        self.tabla.setSortingEnabled(False)
        self.tabla.setSelectionMode(QTableView.SelectionMode.NoSelection)
        self.tabla.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabla.setModel(modelo)
        self.tabla.resizeColumnsToContents()
        encabezado = self.tabla.horizontalHeader()
        encabezado.setStretchLastSection(False)
        encabezado.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabla.setColumnWidth(3, max(110, self.tabla.columnWidth(3)))  # CANTIDAD
        alto = encabezado.sizeHint().height() + 28 * len(self.avisos) + 4
        self.tabla.setFixedHeight(min(420, alto))

        botones = QDialogButtonBox()
        aceptar = boton("Aceptar", primario=True)
        aceptar.setDefault(True)
        botones.addButton(aceptar, QDialogButtonBox.ButtonRole.AcceptRole)
        botones.accepted.connect(self.accept)

        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 14)
        caja.setSpacing(12)
        caja.addLayout(cabecera)
        caja.addWidget(self.tabla)
        caja.addWidget(botones)


def _productos(n: int) -> str:
    return "1 producto" if n == 1 else f"{n} productos"


# --- Vista ----------------------------------------------------------------------------------


class VistaDashboard(QWidget):
    actualizar_pedido = Signal()

    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.conn = conn
        # Filas de tarjetas y gráfica: con «Todas», una por producto (sus bodegas
        # sumadas); con una bodega, las de esa bodega.
        self.filas: list[FilaResumen] = []
        # Filas para los avisos: siempre una por producto y bodega, porque cada
        # bodega se puede quedar sin stock por su cuenta.
        self.filas_avisos: list[FilaResumen] = []
        self.kpis: KPIs | None = None

        # Barra superior: título, filtro de bodega y ACTUALIZAR.
        self.bodega = QComboBox()
        self.bodega.setMinimumWidth(200)
        self.bodega.setToolTip("Filtra tarjetas, gráfica y avisos por bodega")
        self.bodega.currentTextChanged.connect(self._bodega_cambiada)
        self.btn_actualizar = boton("ACTUALIZAR", primario=True)
        self.btn_actualizar.setToolTip("Recalcula todo y muestra los avisos de stock (F5)")
        self.btn_actualizar.setShortcut("F5")
        self.btn_actualizar.clicked.connect(self.actualizar_pedido.emit)
        self.hora = QLabel()
        self.hora.setObjectName("nota")

        barra = QHBoxLayout()
        barra.addWidget(titulo_seccion("Dashboard"))
        barra.addSpacing(20)
        barra.addWidget(QLabel("Bodega:"))
        barra.addWidget(self.bodega)
        barra.addStretch(1)
        barra.addWidget(self.hora)
        barra.addSpacing(8)
        barra.addWidget(self.btn_actualizar)

        # Tarjetas: columnas emparejadas (más/máximo arriba, menos/mínimo abajo).
        self.t_unidades = Tarjeta("TOTAL UNIDADES", destacada=True)
        self.t_valor = Tarjeta("VALOR TOTAL INVENTARIO", destacada=True)
        self.t_referencias = Tarjeta("CANTIDAD REFERENCIAS")
        self.t_mas = Tarjeta("PRODUCTO MÁS STOCK", texto=True)
        self.t_maximo = Tarjeta("STOCK MÁXIMO")
        self.t_con_stock = Tarjeta("REFERENCIAS CON STOCK")
        self.t_cero = Tarjeta("REFERENCIAS EN 0")
        self.t_negativas = Tarjeta("REFERENCIAS NEGATIVO")
        self.t_menos = Tarjeta("PRODUCTO MENOS STOCK", texto=True)
        self.t_minimo = Tarjeta("STOCK MÍNIMO")
        rejilla = QGridLayout()
        rejilla.setSpacing(12)
        for i, t in enumerate([
            self.t_unidades, self.t_valor, self.t_referencias, self.t_mas, self.t_maximo,
            self.t_con_stock, self.t_cero, self.t_negativas, self.t_menos, self.t_minimo,
        ]):
            rejilla.addWidget(t, i // 5, i % 5)
        for c in range(5):
            rejilla.setColumnStretch(c, 1)
        self.rejilla = rejilla
        self.con_costos = True

        # Gráfica dentro de un marco con desplazamiento vertical si hay muchos productos.
        self.titulo_grafica = QLabel()
        self.titulo_grafica.setObjectName("tituloGrafica")
        self.nota_grafica = QLabel()
        self.nota_grafica.setObjectName("nota")
        # Dibujada con Qt: solo pinta lo visible, así que es instantánea.
        self.grafica = GraficaDisponible()
        self.vacio = QLabel("No hay productos para mostrar.")
        self.vacio.setObjectName("nota")
        self.vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setFrameShape(QFrame.Shape.NoFrame)
        desplazable.setWidget(self.grafica)
        desplazable.setStyleSheet("QScrollArea { background: white; border: none; }")
        self.desplazable = desplazable

        marco = QFrame()
        marco.setObjectName("marcoGrafica")
        caja_grafica = QVBoxLayout(marco)
        caja_grafica.setContentsMargins(14, 10, 8, 8)
        caja_grafica.setSpacing(2)
        caja_grafica.addWidget(self.titulo_grafica)
        caja_grafica.addWidget(self.nota_grafica)
        caja_grafica.addWidget(desplazable, 1)
        caja_grafica.addWidget(self.vacio, 1)

        cuerpo = QVBoxLayout(self)
        cuerpo.setContentsMargins(20, 16, 20, 12)
        cuerpo.setSpacing(12)
        cuerpo.addLayout(barra)
        cuerpo.addLayout(rejilla)
        cuerpo.addWidget(marco, 1)

    # --- datos ------------------------------------------------------------------------
    def bodega_actual(self) -> str:
        return self.bodega.currentText() or config.BODEGA_TODAS

    def _cargar_bodegas(self) -> None:
        """Rellena el combo conservando la selección (si la bodega sigue existiendo)."""
        actual = self.bodega_actual()
        opciones = [config.BODEGA_TODAS] + repo.listar_bodegas(self.conn)
        self.bodega.blockSignals(True)
        self.bodega.clear()
        self.bodega.addItems(opciones)
        self.bodega.setCurrentText(actual if actual in opciones else config.BODEGA_TODAS)
        self.bodega.blockSignals(False)

    def _mostrar_tarjeta_valor(self, con_costos: bool) -> None:
        """Sin costos no hay valor de inventario: se oculta su tarjeta y TOTAL
        UNIDADES ocupa su lugar (dos columnas), para que las filas sigan alineadas."""
        if con_costos == self.con_costos:
            return
        self.con_costos = con_costos
        self.rejilla.removeWidget(self.t_unidades)
        self.rejilla.addWidget(self.t_unidades, 0, 0, 1, 1 if con_costos else 2)
        if con_costos:
            self.rejilla.addWidget(self.t_valor, 0, 1)
        else:
            self.rejilla.removeWidget(self.t_valor)
        self.t_valor.setVisible(con_costos)

    def refrescar(self) -> None:
        """Recalcula tarjetas y gráfica. Nunca muestra avisos."""
        self._mostrar_tarjeta_valor(repo.hay_costos(self.conn))
        self._cargar_bodegas()
        bodega = self.bodega_actual()
        self.filas_avisos = repo.leer_resumen(self.conn, bodega)
        self.filas = (combinar_por_producto(self.filas_avisos)
                      if bodega == config.BODEGA_TODAS else self.filas_avisos)
        self.kpis = calcular_kpis(self.filas)
        self._mostrar_kpis(self.kpis)
        self._mostrar_grafica(bodega)
        self.hora.setText(f"Actualizado: {dt.datetime.now():%H:%M}")

    def _bodega_cambiada(self, _texto: str) -> None:
        self.refrescar()

    def _mostrar_kpis(self, k: KPIs) -> None:
        hay = k.cantidad_referencias > 0
        self.t_unidades.mostrar(formato_entero(k.total_unidades),
                                negativo=k.total_unidades < 0)
        self.t_valor.mostrar(formato_moneda(k.valor_total), negativo=k.valor_total < 0)
        self.t_referencias.mostrar(str(k.cantidad_referencias))
        self.t_con_stock.mostrar(str(k.refs_con_stock),
                                 f"{formato_pct(k.pct_con_stock)} del total")
        self.t_cero.mostrar(str(k.refs_en_cero), formato_pct(k.pct_en_cero))
        self.t_negativas.mostrar(str(k.refs_negativas), formato_pct(k.pct_negativas),
                                 negativo=k.refs_negativas > 0)
        self.t_mas.mostrar(formato_texto(k.producto_mas_stock))
        self.t_menos.mostrar(formato_texto(k.producto_menos_stock))
        self.t_maximo.mostrar(formato_cantidad(k.stock_maximo) if hay else "-",
                              negativo=k.stock_maximo < 0)
        self.t_minimo.mostrar(formato_cantidad(k.stock_minimo) if hay else "-",
                              negativo=k.stock_minimo < 0)

    def _mostrar_grafica(self, bodega: str) -> None:
        donde = "todas las bodegas" if bodega == config.BODEGA_TODAS else f"bodega {bodega}"
        self.titulo_grafica.setText(f"Disponible por producto — {donde}")
        self.grafica.dibujar(self.filas)
        negativos = sum(1 for f in self.filas if f.disponible < 0)
        partes = []
        if self.grafica.recortada:
            partes.append(f"De {_productos(len(self.filas))}, se muestran los {POR_GRUPO} con "
                          f"más stock y los {POR_GRUPO} con menos (lista completa en RESUMEN).")
        partes.append(
            f"En rojo, a la izquierda del 0: {_productos(negativos)} con disponible negativo."
            if negativos else "Ordenado de mayor a menor disponible. Pase el ratón por una "
            "barra para ver el detalle."
        )
        self.nota_grafica.setText(" ".join(partes))
        hay = bool(self.filas)
        self.desplazable.setVisible(hay)
        self.vacio.setVisible(not hay)
        self.nota_grafica.setVisible(hay)

    # --- avisos (MostrarAvisos) --------------------------------------------------------
    def mostrar_avisos(self) -> tuple[list[Aviso], list[Aviso]]:
        umbral = config.UMBRAL_STOCK_BAJO
        bajos, negativos = generar_avisos(self.filas_avisos, umbral)
        bodega = self.bodega_actual()
        donde = (" (revisado bodega por bodega)" if bodega == config.BODEGA_TODAS
                 else f" en la bodega {bodega}")
        if bajos:
            self._abrir(DialogoAvisos(
                "Stock bajo",
                f"{_productos(len(bajos))}{donde} con stock bajo "
                f"(entre 0 y {formato_cantidad(umbral)} unidades).",
                bajos, critico=False, parent=self,
            ))
        if negativos:
            self._abrir(DialogoAvisos(
                "Stock negativo",
                f"{_productos(len(negativos))}{donde} con stock NEGATIVO.\n"
                "Revise las salidas registradas o el saldo inicial.",
                negativos, critico=True, parent=self,
            ))
        return bajos, negativos

    def _abrir(self, dialogo: DialogoAvisos) -> None:
        dialogo.exec()
