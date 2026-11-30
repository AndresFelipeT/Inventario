"""Sección REGISTRO (antes hoja Registro / tRegistro): entradas y salidas.

Cada movimiento es de un producto en una bodega donde ese producto existe.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from PySide6.QtCore import QDate, QStringListModel, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QDateEdit,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QWidget,
)

from inventario import repositorio as repo
from inventario.repositorio import ErrorDatos, Movimiento
from inventario.servicios import formato_cantidad, normalizar_codigo
from inventario.ui import estilo
from inventario.ui.comunes import (
    DialogoFormulario,
    VistaTabla,
    boton,
    campo_numero,
    leer_codigo,
)
from inventario.ui.modelos_tabla import Columna, DERECHA, columna_codigo
from inventario.ui.vista_productos import campo_codigo

SEPARADOR = " — "

COLUMNAS = [
    Columna("FECHA", lambda m: m.fecha.isoformat(), lambda m: m.fecha.strftime("%d/%m/%Y")),
    columna_codigo(lambda m: m.codigo),
    Columna("PRODUCTO", lambda m: m.producto),
    Columna("BODEGA", lambda m: m.bodega),
    Columna("ENTRADA", lambda m: m.entrada, lambda m: formato_cantidad(m.entrada) if m.entrada else "",
            DERECHA),
    Columna("SALIDA", lambda m: m.salida, lambda m: formato_cantidad(m.salida) if m.salida else "",
            DERECHA),
    Columna("OBSERVACIONES", lambda m: m.observaciones or ""),
]


class DialogoMovimiento(DialogoFormulario):
    def __init__(
        self, conn: Any, movimiento: Movimiento | None, parent: QWidget | None = None
    ) -> None:
        super().__init__("Editar movimiento" if movimiento else "Nuevo movimiento", parent)
        self.conn = conn
        self.original = movimiento
        self.guardados = 0
        self.ultimo_id: int | None = None
        self._nombres = repo.listar_nombres(conn)

        self.fecha = QDateEdit(QDate.currentDate())
        self.fecha.setCalendarPopup(True)
        self.fecha.setDisplayFormat("dd/MM/yyyy")
        self.fecha.setMaximumWidth(160)

        self.codigo = campo_codigo()
        self.codigo.setValidator(None)  # el autocompletado escribe "código — nombre"
        self.codigo.setPlaceholderText("Código o parte del nombre")
        self.codigo.setMaximumWidth(260)
        opciones = [f"{c}{SEPARADOR}{n}" for c, n in self._nombres.items()]
        completar = QCompleter(QStringListModel(opciones, self), self)
        completar.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completar.setFilterMode(Qt.MatchFlag.MatchContains)
        completar.activated.connect(self._elegido)
        self.codigo.setCompleter(completar)
        self.codigo.textChanged.connect(self._buscar_producto)

        self.nombre = QLabel()
        self.nombre.setMinimumWidth(200)

        # Bodegas donde está el producto elegido (se llena al escribir el código).
        self.bodega = QComboBox()
        self.bodega.setMinimumWidth(200)
        self.bodega.setEnabled(False)
        self.bodega.setPlaceholderText("Elija la bodega")

        self.entrada = campo_numero(minimo=0)
        self.salida = campo_numero(minimo=0)
        self.observaciones = QLineEdit()
        self.observaciones.setMaxLength(500)

        self.aviso = QLabel()
        self.aviso.setObjectName("nota")

        fila_codigo = QHBoxLayout()
        fila_codigo.addWidget(self.codigo)
        fila_codigo.addWidget(self.nombre, 1)

        self.formulario.addRow("Fecha:", self.fecha)
        self.formulario.addRow("Código:", fila_codigo)
        self.formulario.addRow("Bodega:", self.bodega)
        self.formulario.addRow("Entrada:", self.entrada)
        self.formulario.addRow("Salida:", self.salida)
        self.formulario.addRow("Observaciones:", self.observaciones)
        self.formulario.addRow("", self.aviso)
        self.setMinimumWidth(560)

        if movimiento:
            self.fecha.setDate(QDate(movimiento.fecha.year, movimiento.fecha.month,
                                     movimiento.fecha.day))
            self.codigo.setText(str(movimiento.codigo))
            self._buscar_producto(self.codigo.text())
            self.bodega.setCurrentText(movimiento.bodega)
            self.entrada.setValue(movimiento.entrada)
            self.salida.setValue(movimiento.salida)
            self.observaciones.setText(movimiento.observaciones or "")
        else:
            self.btn_otro = boton("Guardar y nuevo")
            self.botones.addButton(self.btn_otro, QDialogButtonBox.ButtonRole.ActionRole)
            self.btn_otro.clicked.connect(self._guardar_y_nuevo)
        self._buscar_producto(self.codigo.text())
        self.codigo.setFocus()

    def _elegido(self, texto: str) -> None:
        # Tras elegir "123 — Tornillos" en la lista, dejar solo el código.
        codigo = texto.split(SEPARADOR, 1)[0]
        QTimer.singleShot(0, lambda: self.codigo.setText(codigo))

    def _codigo_texto(self) -> str:
        return self.codigo.text().split(SEPARADOR, 1)[0].strip()

    def _buscar_producto(self, _texto: str) -> None:
        """Equivale al XLOOKUP de tRegistro[PRODUCTO]."""
        texto = self._codigo_texto()
        codigo = self._codigo_valido(texto)
        self._mostrar_bodegas(codigo)
        if not texto:
            self.nombre.setText("")
            return
        if codigo is None:
            self.nombre.setText("Elija un producto de la lista")
            self.nombre.setStyleSheet(f"color: {estilo.TEXTO_SUAVE};")
            return
        nombre = self._nombres.get(codigo)
        if nombre:
            self.nombre.setText(nombre)
            self.nombre.setStyleSheet(f"color: {estilo.VERDE_OSCURO}; font-weight: 600;")
        else:
            self.nombre.setText("Código no encontrado")
            self.nombre.setStyleSheet(f"color: {estilo.ROJO};")

    @staticmethod
    def _codigo_valido(texto: str) -> str | None:
        try:
            return normalizar_codigo(texto)
        except ValueError:
            return None

    def _mostrar_bodegas(self, codigo: str | None) -> None:
        """Llena el combo con las bodegas del producto; si hay una, queda elegida."""
        bodegas = repo.bodegas_de(self.conn, codigo) if codigo else []
        anterior = self.bodega.currentText()
        self.bodega.clear()
        self.bodega.addItems(bodegas)
        if anterior in bodegas:
            self.bodega.setCurrentText(anterior)
        elif len(bodegas) == 1:
            self.bodega.setCurrentIndex(0)  # una sola bodega: elegida sola
        else:
            self.bodega.setCurrentIndex(-1)  # varias: obliga a elegir (texto de ayuda)
        self.bodega.setEnabled(bool(bodegas))
        self.bodega.setToolTip(
            "Elija la bodega del movimiento" if len(bodegas) > 1 else ""
        )

    def movimiento(self) -> Movimiento:
        texto = self._codigo_texto()
        codigo = self._codigo_valido(texto)
        if codigo is None:
            raise ErrorDatos("Escriba un código válido o elija un producto de la lista.")
        self.codigo.setText(codigo)
        q = self.fecha.date()
        return Movimiento(
            fecha=dt.date(q.year(), q.month(), q.day()),
            codigo=leer_codigo(self.codigo),
            entrada=self.entrada.value(),
            salida=self.salida.value(),
            observaciones=self.observaciones.text(),
            id=self.original.id if self.original else None,
            bodega=self.bodega.currentText(),
        )

    def guardar(self) -> None:
        m = self.movimiento()
        if self.original is None:
            self.ultimo_id = repo.crear_movimiento(self.conn, m)
        else:
            repo.actualizar_movimiento(self.conn, m)
            self.ultimo_id = m.id
        self.guardados += 1

    def _guardar_y_nuevo(self) -> None:
        try:
            self.guardar()
        except ErrorDatos as exc:
            QMessageBox.warning(self, "Revise los datos", str(exc))
            return
        # Se conserva la fecha para registrar varios movimientos del mismo día.
        self.codigo.clear()
        self.entrada.setValue(0)
        self.salida.setValue(0)
        self.observaciones.clear()
        palabra = "movimiento guardado" if self.guardados == 1 else "movimientos guardados"
        self.aviso.setText(f"✓ {self.guardados} {palabra}")
        self.codigo.setFocus()


class VistaRegistro(VistaTabla):
    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(conn, "Registro", COLUMNAS, columnas_busqueda=(1, 2),
                         anchos_minimos=(100, 90, 200, 110, 90, 90, 200), columna_elastica=2,
                         parent=parent)
        self.tabla.sortByColumn(0, Qt.SortOrder.DescendingOrder)

    def clave(self, obj: Movimiento) -> Any:
        return obj.id

    def cargar(self) -> list[Movimiento]:
        return repo.listar_movimientos(self.conn)

    def _abrir(self, obj: Movimiento | None) -> bool:
        d = DialogoMovimiento(self.conn, obj, self)
        d.exec()
        if d.guardados:
            self.refrescar(seleccionar=d.ultimo_id)
            return True
        return False

    def nuevo(self) -> bool:
        if not repo.listar_productos(self.conn):
            QMessageBox.information(
                self, "Nuevo movimiento",
                "Primero cree al menos un producto en la sección PRODUCTO.",
            )
            return False
        return self._abrir(None)

    def editar(self, obj: Movimiento) -> bool:
        return self._abrir(obj)

    def borrar(self, obj: Movimiento) -> bool:
        detalle = (f"entrada {formato_cantidad(obj.entrada)}" if obj.entrada
                   else f"salida {formato_cantidad(obj.salida)}")
        if not self.confirmar(
            "Borrar movimiento",
            f"¿Borrar el movimiento del {obj.fecha:%d/%m/%Y} de «{obj.producto}» "
            f"en «{obj.bodega}» ({detalle})?",
        ):
            return False
        repo.borrar_movimiento(self.conn, obj.id)
        self.refrescar()
        return True
