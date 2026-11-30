"""Diálogo de la pestaña «Importar»: elegir libro, revisar lo encontrado y confirmar."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from inventario import importar_excel as imp
from inventario.ui.comunes import boton, titulo_seccion

FILTRO_EXCEL = "Libros de Excel (*.xlsx *.xlsm)"


def elegir_libro(parent: QWidget, carpeta: str | Path = "") -> Path | None:
    ruta, _ = QFileDialog.getOpenFileName(
        parent, "Importar desde Excel", str(carpeta), FILTRO_EXCEL
    )
    return Path(ruta) if ruta else None


class DialogoImportar(QDialog):
    """Lee el libro sin guardar, muestra un resumen y guarda al confirmar."""

    def __init__(self, conn: Any, ruta: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.conn = conn
        self.ruta = ruta
        self.datos: imp.DatosExcel | None = None
        self.resultado: imp.ResultadoImportacion | None = None
        self.setWindowTitle("Importar desde Excel")
        self.setMinimumWidth(560)

        self.archivo = QLineEdit(str(ruta))
        self.archivo.setReadOnly(True)
        cambiar = boton("Cambiar…")
        cambiar.clicked.connect(self._cambiar_archivo)
        fila_archivo = QHBoxLayout()
        fila_archivo.addWidget(self.archivo, 1)
        fila_archivo.addWidget(cambiar)

        self.n_productos = QLabel()
        self.n_saldos = QLabel()
        self.n_costos = QLabel()
        self.n_bodegas = QLabel()
        self.n_bodegas.setWordWrap(True)
        rejilla = QGridLayout()
        rejilla.setHorizontalSpacing(24)
        for fila, (texto, valor) in enumerate([
            ("Productos:", self.n_productos),
            ("Saldos iniciales (Sistema):", self.n_saldos),
            ("Costos (Costo):", self.n_costos),
            ("Bodegas (hojas):", self.n_bodegas),
        ]):
            rejilla.addWidget(QLabel(texto), fila, 0)
            valor.setStyleSheet("font-weight: 600;")
            rejilla.addWidget(valor, fila, 1)
        rejilla.setColumnStretch(1, 1)

        self.nota = QLabel(
            "Cada hoja del libro es una bodega. Con la columna Sistema se cargan los "
            "saldos iniciales; con Costo, el costo de cada producto (igual en todas sus "
            "bodegas). Lo que ya exista se actualiza. Un costo vacío no cambia el costo "
            "actual. Si el libro no trae Sistema, los saldos no cambian. Los movimientos "
            "nunca se tocan."
        )
        self.nota.setObjectName("nota")
        self.nota.setWordWrap(True)

        self.titulo_advertencias = QLabel()
        self.advertencias = QPlainTextEdit()
        self.advertencias.setReadOnly(True)
        self.advertencias.setMaximumHeight(140)

        self.btn_importar = boton("Importar", primario=True)
        self.btn_importar.setDefault(True)
        botones = QDialogButtonBox()
        botones.addButton(self.btn_importar, QDialogButtonBox.ButtonRole.AcceptRole)
        botones.addButton(boton("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        botones.accepted.connect(self._importar)
        botones.rejected.connect(self.reject)

        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 14)
        caja.setSpacing(10)
        caja.addWidget(titulo_seccion("Importar desde Excel"))
        caja.addLayout(fila_archivo)
        caja.addWidget(QLabel("Se encontró en el libro:"))
        caja.addLayout(rejilla)
        caja.addWidget(self.nota)
        caja.addWidget(self.titulo_advertencias)
        caja.addWidget(self.advertencias)
        caja.addWidget(botones)

        self._leer()

    def _cambiar_archivo(self) -> None:
        nueva = elegir_libro(self, self.ruta.parent)
        if nueva:
            self.ruta = nueva
            self.archivo.setText(str(nueva))
            self._leer()

    def _leer(self) -> None:
        try:
            self.datos = imp.leer_libro(self.ruta)
        except imp.ErrorImportacion as exc:
            self.datos = None
            QMessageBox.warning(self, "No se pudo leer el libro", str(exc))
        d = self.datos
        self.n_productos.setText(str(len(d.productos)) if d else "-")
        self.n_saldos.setText(str(len(d.con_saldo)) if d else "-")
        self.n_costos.setText(str(len(d.costos)) if d else "-")
        self.n_bodegas.setText(
            ", ".join(f"{b} ({n})" for b, n in d.bodegas.items()) if d and d.saldos else "-"
        )

        avisos = d.advertencias if d else []
        self.titulo_advertencias.setVisible(bool(avisos))
        self.advertencias.setVisible(bool(avisos))
        if avisos:
            self.titulo_advertencias.setText(
                f"Filas que no se importarán o avisos ({len(avisos)}):"
            )
            self.advertencias.setPlainText("\n".join(avisos))

        self.btn_importar.setEnabled(bool(d and d.saldos))
        self.adjustSize()

    def _importar(self) -> None:
        if self.datos is None:
            return
        aviso = imp.cambios(self.conn, self.datos).texto()
        if aviso and not self._confirmar(aviso):
            return
        try:
            self.resultado = imp.importar(self.conn, self.datos)
        except Exception as exc:  # la transacción ya se deshizo
            QMessageBox.critical(
                self, "Error al importar", f"No se guardó nada.\n\n{exc}"
            )
            return
        QMessageBox.information(self, "Importación terminada", self.resultado.texto())
        self.accept()

    def _confirmar(self, texto: str) -> bool:
        """Antes de reemplazar datos que ya existen (saldos, nombres o costos)."""
        r = QMessageBox.warning(
            self, "Reemplazar datos existentes", texto,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return r == QMessageBox.StandardButton.Yes
