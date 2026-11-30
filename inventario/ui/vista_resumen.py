"""Sección RESUMEN (antes tResumen): solo lectura, totales y exportación.

Una fila por producto y bodega (lista completa, sin combinar).
Sin costos en la base, se ocultan COSTO UNITARIO, VALOR INVENTARIO y su total
(y tampoco se exportan).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from inventario import exportar
from inventario import repositorio as repo
from inventario.servicios import (
    FilaResumen,
    formato_cantidad,
    formato_costo,
    formato_entero,
    formato_moneda,
    totales_resumen,
)
from inventario.ui.comunes import VistaTabla, boton
from inventario.ui.modelos_tabla import Columna, DERECHA, columna_codigo

COLUMNAS_COSTO = (5, 6)  # COSTO UNITARIO y VALOR INVENTARIO

COLUMNAS = [
    columna_codigo(lambda f: f.codigo),
    Columna("PRODUCTO", lambda f: f.producto),
    Columna("ENTRADAS\nTOTALES", lambda f: f.entradas_totales,
            lambda f: formato_cantidad(f.entradas_totales), DERECHA),
    Columna("SALIDAS\nTOTALES", lambda f: f.salidas_totales,
            lambda f: formato_cantidad(f.salidas_totales), DERECHA),
    Columna("DISPONIBLE", lambda f: f.disponible,
            lambda f: formato_cantidad(f.disponible), DERECHA,
            rojo=lambda f: f.disponible < 0),
    Columna("COSTO\nUNITARIO", lambda f: f.costo_unitario,
            lambda f: formato_costo(f.costo_unitario), DERECHA),
    Columna("VALOR\nINVENTARIO", lambda f: f.valor_inventario,
            lambda f: formato_moneda(f.valor_inventario), DERECHA,
            rojo=lambda f: f.valor_inventario < 0),
    Columna("BODEGA", lambda f: f.bodega),
]


class Total(QFrame):
    def __init__(self, etiqueta: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("total", True)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(14, 8, 14, 8)
        caja.setSpacing(2)
        texto = QLabel(etiqueta.upper())
        texto.setObjectName("totalEtiqueta")
        self.valor = QLabel("0")
        self.valor.setObjectName("totalValor")
        caja.addWidget(texto)
        caja.addWidget(self.valor)

    def mostrar(self, texto: str, *, negativo: bool = False) -> None:
        self.valor.setText(texto)
        self.valor.setProperty("negativo", negativo)
        self.valor.style().unpolish(self.valor)
        self.valor.style().polish(self.valor)


class VistaResumen(VistaTabla):
    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(conn, "Resumen", COLUMNAS, editable=False,
                         anchos_minimos=(80, 200, 90, 90, 90, 100, 110, 90),
                         parent=parent)
        self.btn_exportar = boton("Exportar…", primario=True)
        self.btn_exportar.clicked.connect(self.exportar)
        self.barra.addWidget(self.btn_exportar)

        self.total_unidades = Total("Total unidades")
        self.total_valor = Total("Valor total inventario")
        self.total_negativos = Total("Productos negativos")
        fila = QHBoxLayout()
        fila.setSpacing(12)
        for t in (self.total_unidades, self.total_valor, self.total_negativos):
            fila.addWidget(t)
        fila.addStretch(1)
        self.cuerpo.insertLayout(2, fila)

    def clave(self, obj: FilaResumen) -> Any:
        return (obj.codigo, obj.bodega)

    def cargar(self) -> list[FilaResumen]:
        self.con_costos = repo.hay_costos(self.conn)
        for columna in COLUMNAS_COSTO:
            self.tabla.setColumnHidden(columna, not self.con_costos)
        self.total_valor.setVisible(self.con_costos)
        filas = repo.leer_resumen(self.conn)
        t = totales_resumen(filas)
        self.total_unidades.mostrar(formato_entero(t.total_unidades),
                                    negativo=t.total_unidades < 0)
        self.total_valor.mostrar(formato_moneda(t.valor_total), negativo=t.valor_total < 0)
        self.total_negativos.mostrar(str(t.productos_negativos),
                                     negativo=t.productos_negativos > 0)
        return filas

    def exportar(self) -> None:
        filas = self.modelo.filas()
        ruta, filtro = QFileDialog.getSaveFileName(
            self, "Exportar resumen", str(Path.home() / "Resumen_Inventario.xlsx"),
            "Libro de Excel (*.xlsx);;CSV separado por punto y coma (*.csv)",
        )
        if not ruta:
            return
        destino = Path(ruta)
        es_csv = destino.suffix.lower() == ".csv" or (
            not destino.suffix and filtro.startswith("CSV")
        )
        if not destino.suffix:
            destino = destino.with_suffix(".csv" if es_csv else ".xlsx")
        try:
            if es_csv:
                exportar.exportar_csv(filas, destino, incluir_costos=self.con_costos)
            else:
                exportar.exportar_excel(filas, destino, incluir_costos=self.con_costos)
        except OSError as exc:
            QMessageBox.critical(
                self, "No se pudo exportar",
                f"No se pudo guardar el archivo:\n{destino}\n\n{exc}\n\n"
                "Si está abierto en Excel, ciérrelo e inténtelo de nuevo.",
            )
            return
        QMessageBox.information(self, "Resumen exportado",
                                f"Se exportaron {len(filas)} filas (producto y bodega) a:\n{destino}")
