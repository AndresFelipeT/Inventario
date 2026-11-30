"""Modelo de tabla genérico y filtro de búsqueda reutilizables."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor

from inventario.servicios import clave_codigo
from inventario.ui import estilo

IZQUIERDA = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
DERECHA = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

ROL_ORDEN = Qt.ItemDataRole.UserRole          # dato crudo: para buscar
ROL_CLAVE = Qt.ItemDataRole.UserRole + 1      # clave de orden (por defecto, el dato)
Indice = QModelIndex | QPersistentModelIndex


@dataclass(frozen=True)
class Columna:
    """Cómo mostrar un campo de las filas.

    ``valor`` da el dato crudo (para buscar y, si no hay ``orden``, para ordenar);
    ``texto`` lo formatea; ``rojo`` indica si la celda va en rojo (p. ej. disponible
    negativo); ``orden`` da otra clave para ordenar (p. ej. códigos en orden natural).
    """

    titulo: str
    valor: Callable[[Any], Any]
    texto: Callable[[Any], str] | None = None
    alineacion: Qt.AlignmentFlag = IZQUIERDA
    rojo: Callable[[Any], bool] | None = None
    orden: Callable[[Any], Any] | None = None


class ModeloTabla(QAbstractTableModel):
    def __init__(self, columnas: Sequence[Columna], parent: Any = None) -> None:
        super().__init__(parent)
        self._columnas = list(columnas)
        self._filas: list[Any] = []

    def set_filas(self, filas: Sequence[Any]) -> None:
        self.beginResetModel()
        self._filas = list(filas)
        self.endResetModel()

    def fila(self, i: int) -> Any:
        return self._filas[i]

    def filas(self) -> list[Any]:
        return list(self._filas)

    def rowCount(self, parent: Indice = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._filas)

    def columnCount(self, parent: Indice = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._columnas)

    def data(self, index: Indice, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        col = self._columnas[index.column()]
        obj = self._filas[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            if col.texto is not None:
                return col.texto(obj)
            v = col.valor(obj)
            return "" if v is None else str(v)
        if role == ROL_ORDEN:
            v = col.valor(obj)
            return "" if v is None else v
        if role == ROL_CLAVE:
            v = col.orden(obj) if col.orden is not None else col.valor(obj)
            return "" if v is None else v
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(col.alineacion.value)
        if role == Qt.ItemDataRole.ForegroundRole and col.rojo and col.rojo(obj):
            return QColor(estilo.ROJO)
        return None

    def headerData(
        self, section: int, orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self._columnas[section].titulo
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return int(self._columnas[section].alineacion.value)
        return None


def columna_codigo(codigo: Callable[[Any], str]) -> Columna:
    """Columna CÓDIGO: texto (puede tener letras), en orden natural (9 antes que 10)."""
    return Columna("CÓDIGO", codigo, orden=lambda obj: clave_codigo(codigo(obj)))


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes: buscar «tornillo» encuentra «TORNILLÓ»."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sin_tildes.casefold()


class ProxyBusqueda(QSortFilterProxyModel):
    """Filtra por texto en las columnas indicadas (código y nombre) y ordena por valor."""

    def __init__(self, columnas_busqueda: Sequence[int], parent: Any = None) -> None:
        super().__init__(parent)
        self._columnas_busqueda = list(columnas_busqueda)
        self._texto = ""
        self.setSortRole(ROL_CLAVE)
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def set_texto(self, texto: str) -> None:
        self.beginFilterChange()
        self._texto = normalizar(texto.strip())
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, fila: int, padre: Indice) -> bool:
        if not self._texto:
            return True
        modelo = self.sourceModel()
        for col in self._columnas_busqueda:
            valor = modelo.data(modelo.index(fila, col, padre), ROL_ORDEN)
            if self._texto in normalizar(str(valor)):
                return True
        return False
