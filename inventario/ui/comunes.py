"""Piezas reutilizables: vista con tabla + búsqueda + CRUD, y diálogo de formulario."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from inventario.repositorio import ErrorDatos
from inventario.servicios import MENSAJE_CODIGO, normalizar_codigo
from inventario.ui.modelos_tabla import Columna, ModeloTabla, ProxyBusqueda

LIMITE_NUMERO = 1e12


def boton(texto: str, *, primario: bool = False, peligro: bool = False) -> QPushButton:
    b = QPushButton(texto)
    if primario:
        b.setProperty("primario", True)
    if peligro:
        b.setProperty("peligro", True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def campo_numero(
    *, minimo: float = -LIMITE_NUMERO, decimales: int = 2, prefijo: str = ""
) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(minimo, LIMITE_NUMERO)
    s.setDecimals(decimales)
    s.setGroupSeparatorShown(True)
    s.setPrefix(prefijo)
    # Con la hoja de estilos, ocultar las flechas (NoButtons) deja el texto con
    # 1 px de ancho y el número no se ve; por eso se mantienen.
    s.setAlignment(Qt.AlignmentFlag.AlignRight)
    s.setMinimumWidth(160)
    s.setMaximumWidth(240)
    # Al entrar con Tab se selecciona todo, para escribir encima del 0.
    s.lineEdit().installEventFilter(_SeleccionarAlEnfocar(s))
    return s


class _SeleccionarAlEnfocar(QObject):
    def eventFilter(self, obj: QObject, evento: QEvent) -> bool:
        if evento.type() == QEvent.Type.FocusIn:
            QTimer.singleShot(0, obj.selectAll)
        return False


def titulo_seccion(texto: str) -> QLabel:
    etiqueta = QLabel(texto)
    etiqueta.setObjectName("tituloSeccion")
    return etiqueta


def preparar_tabla(tabla: QTableView) -> None:
    tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabla.setAlternatingRowColors(True)
    tabla.setSortingEnabled(True)
    tabla.setWordWrap(False)
    tabla.verticalHeader().setVisible(False)
    tabla.verticalHeader().setDefaultSectionSize(28)
    cabecera = tabla.horizontalHeader()
    cabecera.setHighlightSections(False)
    cabecera.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    cabecera.setStretchLastSection(True)


def ajustar_columnas(
    tabla: QTableView, minimos: Sequence[int], elastica: int | None = None
) -> None:
    tabla.resizeColumnsToContents()
    for i, minimo in enumerate(minimos):
        if i != elastica and tabla.columnWidth(i) < minimo:
            tabla.setColumnWidth(i, minimo)


class VistaTabla(QWidget):
    """Sección con título, búsqueda, tabla y (opcional) botones Nuevo/Editar/Borrar.

    Las subclases implementan ``cargar`` y, si son editables, ``nuevo``, ``editar``
    y ``borrar``. Tras cualquier cambio emiten ``datos_cambiados``.
    """

    datos_cambiados = Signal()

    def __init__(
        self,
        conn: Any,
        titulo: str,
        columnas: Sequence[Columna],
        columnas_busqueda: Sequence[int] = (0, 1),
        anchos_minimos: Sequence[int] = (),
        editable: bool = True,
        columna_elastica: int = 1,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.conn = conn
        self._anchos = list(anchos_minimos)
        self._editable = editable

        self.modelo = ModeloTabla(columnas, self)
        self.proxy = ProxyBusqueda(columnas_busqueda, self)
        self.proxy.setSourceModel(self.modelo)

        self.busqueda = QLineEdit()
        self.busqueda.setPlaceholderText("Buscar por código o nombre…")
        self.busqueda.setClearButtonEnabled(True)
        self.busqueda.setMinimumWidth(280)
        self.busqueda.textChanged.connect(self._filtrar)

        self.tabla = QTableView()
        preparar_tabla(self.tabla)
        self.tabla.setModel(self.proxy)
        self.tabla.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        # La columna del nombre ocupa el espacio libre; las demás se ajustan al contenido.
        self._elastica = columna_elastica
        self.tabla.horizontalHeader().setStretchLastSection(False)
        self.tabla.horizontalHeader().setSectionResizeMode(
            columna_elastica, QHeaderView.ResizeMode.Stretch
        )

        self.contador = QLabel()
        self.contador.setObjectName("nota")

        barra = QHBoxLayout()
        barra.addWidget(titulo_seccion(titulo))
        barra.addSpacing(16)
        barra.addWidget(self.busqueda)
        barra.addStretch(1)
        self.barra = barra

        if editable:
            self.btn_nuevo = boton("Nuevo", primario=True)
            self.btn_editar = boton("Editar")
            self.btn_borrar = boton("Borrar", peligro=True)
            for b in (self.btn_nuevo, self.btn_editar, self.btn_borrar):
                barra.addWidget(b)
            self.btn_nuevo.clicked.connect(self._nuevo)
            self.btn_editar.clicked.connect(self._editar)
            self.btn_borrar.clicked.connect(self._borrar)
            self.tabla.doubleClicked.connect(lambda _i: self._editar())
            self.tabla.selectionModel().selectionChanged.connect(self._actualizar_botones)
            QShortcut(QKeySequence.StandardKey.Delete, self.tabla, self._borrar)
            QShortcut(QKeySequence("Ctrl+N"), self, self._nuevo)
            QShortcut(QKeySequence("Ctrl+F"), self, self.busqueda.setFocus)

        self.cuerpo = QVBoxLayout(self)
        self.cuerpo.setContentsMargins(20, 16, 20, 12)
        self.cuerpo.setSpacing(10)
        self.cuerpo.addLayout(barra)
        self.cuerpo.addWidget(self.tabla, 1)
        self.cuerpo.addWidget(self.contador)

    # --- a implementar por las subclases ---------------------------------------
    def cargar(self) -> list[Any]:
        raise NotImplementedError

    def clave(self, obj: Any) -> Any:
        """Identificador para conservar la selección al refrescar."""
        return getattr(obj, "codigo", None)

    def nuevo(self) -> bool:
        return False

    def editar(self, obj: Any) -> bool:
        return False

    def borrar(self, obj: Any) -> bool:
        return False

    # --- comportamiento común ----------------------------------------------------
    def refrescar(self, seleccionar: Any = None) -> None:
        actual = self.seleccionado()
        objetivo = seleccionar if seleccionar is not None else (
            self.clave(actual) if actual is not None else None
        )
        self.modelo.set_filas(self.cargar())
        ajustar_columnas(self.tabla, self._anchos, self._elastica)
        if objetivo is not None:
            self._seleccionar_clave(objetivo)
        self._actualizar_contador()
        self._actualizar_botones()

    def seleccionado(self) -> Any:
        filas = self.tabla.selectionModel().selectedRows()
        if not filas:
            return None
        return self.modelo.fila(self.proxy.mapToSource(filas[0]).row())

    def _seleccionar_clave(self, clave: Any) -> None:
        for i, obj in enumerate(self.modelo.filas()):
            if self.clave(obj) == clave:
                indice = self.proxy.mapFromSource(self.modelo.index(i, 0))
                if indice.isValid():
                    self.tabla.selectionModel().select(
                        indice,
                        QItemSelectionModel.SelectionFlag.ClearAndSelect
                        | QItemSelectionModel.SelectionFlag.Rows,
                    )
                    self.tabla.scrollTo(indice)
                return

    def _filtrar(self, texto: str) -> None:
        self.proxy.set_texto(texto)
        self._actualizar_contador()

    def _actualizar_contador(self) -> None:
        total = self.modelo.rowCount()
        visibles = self.proxy.rowCount()
        palabra = "registro" if total == 1 else "registros"
        if visibles == total:
            self.contador.setText(f"{total} {palabra}")
        else:
            self.contador.setText(f"{visibles} de {total} {palabra}")

    def _actualizar_botones(self, *_args: Any) -> None:
        if not self._editable:
            return
        hay = self.seleccionado() is not None
        self.btn_editar.setEnabled(hay)
        self.btn_borrar.setEnabled(hay)

    def _nuevo(self) -> None:
        if self.nuevo():
            self.datos_cambiados.emit()

    def _editar(self) -> None:
        obj = self.seleccionado()
        if obj is not None and self.editar(obj):
            self.datos_cambiados.emit()

    def _borrar(self) -> None:
        obj = self.seleccionado()
        if obj is None:
            return
        try:
            cambio = self.borrar(obj)
        except ErrorDatos as exc:
            QMessageBox.warning(self, "No se pudo borrar", str(exc))
            return
        if cambio:
            self.datos_cambiados.emit()

    def confirmar(self, titulo: str, texto: str) -> bool:
        r = QMessageBox.question(
            self, titulo, texto,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return r == QMessageBox.StandardButton.Yes


class Cancelado(Exception):
    """El usuario respondió «No» a una confirmación dentro de ``guardar()``: no se
    guarda nada, no se muestra error y el formulario sigue abierto."""


class DialogoFormulario(QDialog):
    """Diálogo con formulario. ``guardar()`` lanza ``ErrorDatos`` si algo no es válido;
    en ese caso se muestra el mensaje y el diálogo sigue abierto."""

    def __init__(self, titulo: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(440)
        self.formulario = QFormLayout()
        self.formulario.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.formulario.setHorizontalSpacing(14)
        self.formulario.setVerticalSpacing(10)

        self.botones = QDialogButtonBox()
        self.btn_guardar = boton("Guardar", primario=True)
        self.btn_guardar.setDefault(True)
        self.botones.addButton(self.btn_guardar, QDialogButtonBox.ButtonRole.AcceptRole)
        self.botones.addButton(boton("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.botones.accepted.connect(self._intentar_guardar)
        self.botones.rejected.connect(self.reject)

        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 14)
        caja.setSpacing(14)
        caja.addLayout(self.formulario)
        caja.addWidget(self.botones)

    def guardar(self) -> None:
        raise NotImplementedError

    def _intentar_guardar(self) -> bool:
        try:
            self.guardar()
        except ErrorDatos as exc:
            QMessageBox.warning(self, "Revise los datos", str(exc))
            return False
        except Cancelado:
            return False
        self.accept()
        return True


def leer_codigo(campo: QLineEdit) -> str:
    """Código escrito en el campo, normalizado (texto en mayúsculas)."""
    texto = campo.text().strip()
    if not texto:
        raise ErrorDatos("Escriba el código del producto.")
    try:
        return normalizar_codigo(texto)
    except ValueError:
        raise ErrorDatos(MENSAJE_CODIGO) from None
