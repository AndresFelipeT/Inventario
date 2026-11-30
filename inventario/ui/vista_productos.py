"""Sección PRODUCTO (antes hojas Productos y Costos: tProductos + tCostos).

Cada fila es un producto en una bodega: un mismo código puede aparecer en varias
bodegas, cada una con su saldo inicial. El nombre y el costo son comunes a todas
las bodegas del producto (el costo se sigue guardando en ``costos``).

Mientras ningún producto tenga costo, la columna COSTO y el campo del formulario
están ocultos (el formulario ofrece «Agregar costo unitario»). En cuanto hay un
costo, por importación o a mano, aparecen.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from inventario import repositorio as repo
from inventario.repositorio import Producto
from inventario.servicios import (
    CARACTERES_CODIGO,
    LARGO_MAXIMO_CODIGO,
    formato_cantidad,
    formato_costo,
)
from inventario.ui.comunes import (
    Cancelado,
    DialogoFormulario,
    VistaTabla,
    campo_numero,
    leer_codigo,
)
from inventario.ui.modelos_tabla import Columna, DERECHA, columna_codigo

COLUMNA_COSTO = 2

COLUMNAS = [
    columna_codigo(lambda p: p.codigo),
    Columna("PRODUCTO", lambda p: p.producto),
    # Vacío si el producto aún no tiene costo (en el Resumen cuenta como 0).
    Columna("COSTO", lambda p: p.costo if p.costo is not None else -1,
            lambda p: formato_costo(p.costo) if p.costo is not None else "", DERECHA),
    Columna("SALDO INICIAL", lambda p: p.saldo_inicial,
            lambda p: formato_cantidad(p.saldo_inicial), DERECHA),
    Columna("BODEGA", lambda p: p.bodega or ""),
]


def campo_codigo() -> QLineEdit:
    """Código: letras, números y - . / _ (sin espacios); las letras pasan a MAYÚSCULAS."""
    campo = QLineEdit()
    campo.setValidator(QRegularExpressionValidator(QRegularExpression(
        f"[a-zñ{CARACTERES_CODIGO}]{{0,{LARGO_MAXIMO_CODIGO}}}")))
    # (minúsculas primero: el «-» debe quedar al final del grupo, si no indica un rango)
    campo.setMaxLength(LARGO_MAXIMO_CODIGO)
    campo.setPlaceholderText("p. ej. 10001 o PT-001")
    campo.setMaximumWidth(200)
    campo.textEdited.connect(lambda texto: _a_mayusculas(campo, texto))
    return campo


def _a_mayusculas(campo: QLineEdit, texto: str) -> None:
    if texto != texto.upper():
        posicion = campo.cursorPosition()
        campo.setText(texto.upper())
        campo.setCursorPosition(posicion)


class DialogoProducto(DialogoFormulario):
    def __init__(
        self, conn: Any, producto: Producto | None, parent: QWidget | None = None
    ) -> None:
        super().__init__("Editar producto" if producto else "Nuevo producto", parent)
        self.conn = conn
        self.original = producto

        self.codigo = campo_codigo()
        self.nombre = QLineEdit()
        self.nombre.setMaxLength(200)
        self.costo = campo_numero(minimo=0, prefijo="$ ")
        self.saldo = campo_numero()
        self.bodega = QComboBox()
        self.bodega.setEditable(True)
        self.bodega.addItems([""] + repo.listar_bodegas(conn))
        self.bodega.lineEdit().setPlaceholderText("Escriba o elija una bodega (vacía: «Sin bodega»)")
        self.nota = QLabel()
        self.nota.setObjectName("nota")
        self.nota.setWordWrap(True)

        # Costo oculto mientras la base no tenga costos: un enlace lo muestra.
        self.agregar_costo = QPushButton("+ Agregar costo unitario")
        self.agregar_costo.setFlat(True)
        self.agregar_costo.setObjectName("enlace")
        self.agregar_costo.clicked.connect(lambda: self._mostrar_costo(True, enfocar=True))
        self._costo_tocado = False
        self.costo.valueChanged.connect(self._marcar_costo)

        self.formulario.addRow("Código:", self.codigo)
        self.formulario.addRow("Producto:", self.nombre)
        self.formulario.addRow("Costo unitario:", self.costo)
        self.formulario.addRow("", self.agregar_costo)
        self.formulario.addRow("Bodega:", self.bodega)
        self.formulario.addRow("Saldo inicial:", self.saldo)
        self.formulario.addRow("", self.nota)
        self.setMinimumWidth(480)

        tiene_costo = producto is not None and producto.costo is not None
        self._mostrar_costo(repo.hay_costos(conn) or tiene_costo)

        if producto:
            self.codigo.setText(str(producto.codigo))
            self.nombre.setText(producto.producto)
            self.costo.setValue(producto.costo or 0)
            self._costo_tocado = tiene_costo
            self.saldo.setValue(producto.saldo_inicial)
            self.bodega.setCurrentText(producto.bodega or "")
            otras = [b for b in repo.bodegas_de(conn, producto.codigo) if b != producto.bodega]
            if otras:
                self.nota.setText(
                    f"Este producto también está en: {', '.join(otras)}. El código, el "
                    "nombre y el costo se cambian en todas sus bodegas; el saldo inicial "
                    "y la bodega, solo en esta."
                )
            self.nombre.setFocus()
        else:
            self.codigo.textChanged.connect(self._codigo_cambiado)
            self.codigo.setFocus()

    def _codigo_cambiado(self, texto: str) -> None:
        """Si el código ya existe, se agregará a otra bodega: se trae su nombre y costo."""
        existente = repo.obtener_producto(self.conn, texto) if texto.strip() else None
        if existente is None:
            self.nota.setText("")
            return
        self.nombre.setText(existente.producto)
        if existente.costo is not None:
            self.costo.setValue(existente.costo)
            self._mostrar_costo(True)
        bodegas = repo.bodegas_de(self.conn, existente.codigo)
        self.nota.setText(
            f"El código {existente.codigo} ya existe (en {', '.join(bodegas)}): se agregará "
            "a otra bodega. El nombre y el costo son comunes a todas sus bodegas."
        )

    def _confirmar_cambio_de_nombre(self, p: Producto) -> None:
        """«Nuevo» con un código que ya existe con otro nombre: el nombre es común a
        todas sus bodegas, así que guardar lo cambiaría en todas. Se pregunta antes;
        con «No» no se guarda nada (``Cancelado``)."""
        actual = repo.nombre_producto(self.conn, p.codigo)
        nuevo = (p.producto or "").strip()
        if actual is None or not nuevo or nuevo == actual:
            return
        if repo.obtener_producto(self.conn, p.codigo, p.bodega) is not None:
            return  # ya está en esa bodega: crear_producto dará el error de siempre
        bodegas = ", ".join(repo.bodegas_de(self.conn, p.codigo))
        texto = (
            f"El código {p.codigo} ya existe como «{actual}» (en {bodegas}).\n\n"
            f"Si continúa, su nombre cambiará a «{nuevo}» en todas sus bodegas.\n\n"
            "¿Cambiar el nombre?\n\n"
            "(Si es otro producto, use un código distinto.)"
        )
        if not self._preguntar("Cambiar el nombre del producto", texto):
            raise Cancelado

    def _preguntar(self, titulo: str, texto: str) -> bool:
        r = QMessageBox.question(
            self, titulo, texto,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return r == QMessageBox.StandardButton.Yes

    def _mostrar_costo(self, visible: bool, *, enfocar: bool = False) -> None:
        self.costo_visible = visible
        self.formulario.setRowVisible(self.costo, visible)
        self.formulario.setRowVisible(self.agregar_costo, not visible)
        if enfocar:
            self.costo.setFocus()

    def _marcar_costo(self, _valor: float) -> None:
        self._costo_tocado = True

    def producto(self) -> Producto:
        # ``costo=None`` = no tocar el costo. Solo se guarda si el campo está a la
        # vista y tiene un costo (escrito, traído del producto o ya existente);
        # así un formulario sin costo no deja un «$0» que haría aparecer los costos.
        con_costo = self.costo_visible and self._costo_tocado
        return Producto(
            codigo=leer_codigo(self.codigo),
            producto=self.nombre.text(),
            saldo_inicial=self.saldo.value(),
            bodega=self.bodega.currentText(),
            costo=self.costo.value() if con_costo else None,
        )

    def guardar(self) -> None:
        p = self.producto()
        if self.original is None:
            self._confirmar_cambio_de_nombre(p)
            repo.crear_producto(self.conn, p)
        else:
            repo.actualizar_producto(
                self.conn, self.original.codigo, p, self.original.bodega
            )


class VistaProductos(VistaTabla):
    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(conn, "Productos", COLUMNAS, anchos_minimos=(90, 280, 120, 120, 120),
                         parent=parent)

    def clave(self, obj: Producto) -> Any:
        return (obj.codigo, obj.bodega)

    def cargar(self) -> list[Producto]:
        self.tabla.setColumnHidden(COLUMNA_COSTO, not repo.hay_costos(self.conn))
        return repo.listar_productos(self.conn)

    def _clave_guardada(self, d: DialogoProducto) -> tuple[int, str]:
        p = d.producto()
        return (p.codigo, repo.limpiar_bodega(p.bodega))

    def nuevo(self) -> bool:
        d = DialogoProducto(self.conn, None, self)
        if d.exec():
            self.refrescar(seleccionar=self._clave_guardada(d))
            return True
        return False

    def editar(self, obj: Producto) -> bool:
        d = DialogoProducto(self.conn, obj, self)
        if d.exec():
            self.refrescar(seleccionar=self._clave_guardada(d))
            return True
        return False

    def borrar(self, obj: Producto) -> bool:
        if repo.contar_movimientos(self.conn, obj.codigo, obj.bodega):
            # repo.borrar_producto lanza ErrorDatos con el mensaje explicativo.
            repo.borrar_producto(self.conn, obj.codigo, obj.bodega)
        texto = (f"¿Quitar «{obj.producto}» (código {obj.codigo}) de la bodega "
                 f"«{obj.bodega}»?")
        otras = [b for b in repo.bodegas_de(self.conn, obj.codigo) if b != obj.bodega]
        if otras:
            texto += f"\nSeguirá en: {', '.join(otras)}."
        elif repo.obtener_costo(self.conn, obj.codigo) is not None:
            texto += "\nEs su única bodega: también se borrará su costo."
        if not self.confirmar("Borrar producto", texto):
            return False
        repo.borrar_producto(self.conn, obj.codigo, obj.bodega)
        self.refrescar()
        return True
