"""Exportación del resumen a CSV o Excel (sin Qt).

Con ``incluir_costos=False`` (la base aún no tiene costos) se omiten las columnas
COSTO_UNITARIO y VALOR_INVENTARIO y el total de valor, igual que en pantalla.
"""

from __future__ import annotations

import csv
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from inventario.servicios import FilaResumen, totales_resumen


@dataclass(frozen=True)
class _Columna:
    titulo: str
    valor: Callable[[FilaResumen], Any]
    ancho: int
    formato: str | None = None  # formato numérico de Excel
    de_costo: bool = False      # se omite si no hay costos


COLUMNAS = [
    _Columna("CODIGO", lambda f: f.codigo, 10),
    _Columna("PRODUCTO", lambda f: f.producto, 32),
    _Columna("ENTRADAS_TOTALES", lambda f: f.entradas_totales, 18, "#,##0.##"),
    _Columna("SALIDAS_TOTALES", lambda f: f.salidas_totales, 18, "#,##0.##"),
    _Columna("DISPONIBLE", lambda f: f.disponible, 14, "#,##0.##"),
    _Columna("COSTO_UNITARIO", lambda f: f.costo_unitario, 16, "$#,##0.00", de_costo=True),
    _Columna("VALOR_INVENTARIO", lambda f: f.valor_inventario, 18, "$#,##0", de_costo=True),
    _Columna("BODEGA", lambda f: f.bodega, 14),
]
ENCABEZADOS = [c.titulo for c in COLUMNAS]


def _columnas(incluir_costos: bool) -> list[_Columna]:
    return [c for c in COLUMNAS if incluir_costos or not c.de_costo]


def exportar_csv(
    filas: Sequence[FilaResumen], ruta: str | Path, *, incluir_costos: bool = True
) -> None:
    """CSV con separador ``;`` y BOM UTF-8 para que Excel lo abra con tildes."""
    columnas = _columnas(incluir_costos)
    with open(ruta, "w", newline="", encoding="utf-8-sig") as archivo:
        escritor = csv.writer(archivo, delimiter=";")
        escritor.writerow([c.titulo for c in columnas])
        escritor.writerows([c.valor(f) for c in columnas] for f in filas)


def exportar_excel(
    filas: Sequence[FilaResumen], ruta: str | Path, *, incluir_costos: bool = True
) -> None:
    """Libro .xlsx con la tabla ``tResumen`` y los totales debajo."""
    # Importado aquí: openpyxl tarda en cargar y solo se usa al exportar.
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    columnas = _columnas(incluir_costos)
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = "Resumen"
    hoja.append([c.titulo for c in columnas])
    for f in filas:
        hoja.append([c.valor(f) for c in columnas])

    ultima = len(filas) + 1
    letra_final = get_column_letter(len(columnas))
    if filas:
        tabla = Table(displayName="tResumen", ref=f"A1:{letra_final}{ultima}")
        tabla.tableStyleInfo = TableStyleInfo(name="TableStyleMedium7", showRowStripes=True)
        hoja.add_table(tabla)
    else:
        for celda in hoja[1]:
            celda.font = Font(bold=True)
            celda.fill = PatternFill("solid", fgColor="DCE8BE")

    for i, columna in enumerate(columnas, start=1):
        letra = get_column_letter(i)
        hoja.column_dimensions[letra].width = columna.ancho
        if columna.formato:
            for (celda,) in hoja[f"{letra}2:{letra}{max(ultima, 2)}"]:
                celda.number_format = columna.formato

    t = totales_resumen(filas)
    totales = [("Total Unidades", t.total_unidades, "#,##0")]
    if incluir_costos:
        totales.append(("Valor Total Inventario", t.valor_total, "$#,##0"))
    totales.append(("Productos Negativos", t.productos_negativos, "0"))
    fila_tot = ultima + 2
    for desplazamiento, (etiqueta, valor, formato) in enumerate(totales):
        hoja.cell(fila_tot + desplazamiento, 1, etiqueta).font = Font(bold=True)
        celda = hoja.cell(fila_tot + desplazamiento, 2, valor)
        celda.number_format = formato
    libro.save(ruta)
