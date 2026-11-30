"""Gráfica del Dashboard: DISPONIBLE por PRODUCTO en barras horizontales.

Dibujada directamente con Qt (QPainter), sin matplotlib: solo pinta las filas que
están a la vista, así que es instantánea aunque haya miles de productos.
(Antes era la tabla dinámica de Resumen!O3.)

Diseño:
- Ordenada de mayor a menor disponible (empates por código).
- Con más de 20 productos muestra solo los 10 con más stock y los 10 con menos
  (ahí están los negativos), cada grupo con su título.
- Barras verdes; las negativas en rojo claro, a la izquierda de la línea del 0 y
  con su valor escrito junto al 0 (así no dependen solo del color).
- Eje con números redondos arriba, rejilla vertical suave.
- Al pasar el ratón por una fila: código, producto, cantidad y bodega.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from inventario.servicios import FilaResumen, formato_cantidad, ordenar_para_grafica
from inventario.ui import estilo

# Colores. El par verde/rojo se validó para daltonismo (CVD ΔE 11.4). El rojo claro
# tiene poco contraste con el blanco, por eso las negativas llevan su valor escrito.
COLOR_BARRA = estilo.VERDE          # #4E7A16
COLOR_NEGATIVO = "#E57373"
COLOR_REJILLA = "#E6EDD8"
COLOR_CERO = estilo.TEXTO_SUAVE

ALTO_FILA = 26             # píxeles por producto
GROSOR_BARRA = 16          # alto de cada barra dentro de su fila
RADIO = 3                  # esquinas redondeadas en el extremo del dato
MARGEN_SUP = 26            # espacio para los números del eje
MARGEN_INF = 10
MARGEN_DER = 18
ANCHO_NOMBRES_MAX = 260    # columna de nombres: como mucho esto (se corta con «…»)
SEPARACION = 10            # entre nombres y barras
MARCAS_OBJETIVO = 6        # cuántos números aproximados en el eje
POR_GRUPO = 10             # con muchos productos: los 10 con más y los 10 con menos


@dataclass(frozen=True)
class Barra:
    """Lo que se dibuja por producto (sin coordenadas: dependen del tamaño)."""

    fila: FilaResumen
    color: str
    etiqueta: str | None  # valor escrito junto al 0 (solo en las negativas)


def paso_redondo(rango: float, marcas: int = MARCAS_OBJETIVO) -> float:
    """Paso «redondo» (1, 2, 2.5 o 5 × 10^n) para unas ``marcas`` divisiones del eje."""
    bruto = (rango or 1) / marcas
    potencia = 10 ** math.floor(math.log10(bruto))
    for factor in (1, 2, 2.5, 5):
        if factor * potencia >= bruto:
            return factor * potencia
    return 10 * potencia


class GraficaDisponible(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filas: list[FilaResumen] = []      # las que se muestran
        self.barras: list[Barra] = []
        self.total = 0                           # productos recibidos (todos)
        # Lo que ocupa cada renglón: una barra o el título de un grupo.
        self.renglones: list[Barra | str] = []
        self.setMouseTracking(True)
        self.setAutoFillBackground(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._fuente_nombres = QFont(self.font())
        self._fuente_nombres.setPointSizeF(9)
        self._fuente_eje = QFont(self.font())
        self._fuente_eje.setPointSizeF(8.5)
        self._escala = (0.0, 1.0, 1.0)
        self.dibujar([])

    # --- datos ----------------------------------------------------------------------
    def dibujar(self, filas: Sequence[FilaResumen]) -> None:
        """Guarda los datos y pide repintar (barato: el pintado es solo lo visible)."""
        todas = ordenar_para_grafica(filas)
        self.total = len(todas)
        # Con muchos productos, solo los extremos: los de más stock y los de menos
        # (donde están los negativos). Así la gráfica no se hace interminable.
        self.recortada = self.total > 2 * POR_GRUPO
        self.filas = (todas[:POR_GRUPO] + todas[-POR_GRUPO:]) if self.recortada else todas
        self.barras = [
            Barra(f, COLOR_NEGATIVO if f.disponible < 0 else COLOR_BARRA,
                  formato_cantidad(f.disponible) if f.disponible < 0 else None)
            for f in self.filas
        ]
        if self.recortada:
            self.renglones = [f"Los {POR_GRUPO} con más stock", *self.barras[:POR_GRUPO],
                              f"Los {POR_GRUPO} con menos stock", *self.barras[POR_GRUPO:]]
        else:
            self.renglones = list(self.barras)
        n = len(self.renglones)
        self.setFixedHeight(max(150, MARGEN_SUP + n * ALTO_FILA + MARGEN_INF))
        self._escala = self._calcular_escala()
        self.update()

    def _calcular_escala(self) -> tuple[float, float, float]:
        """(límite izquierdo, límite derecho, paso de las marcas) del eje.

        Los límites se ajustan a los datos con un pequeño margen (el 0 siempre
        incluido); los números redondos del eje caen dentro de ellos.
        """
        if not self.filas:
            return 0.0, 1.0, 1.0
        valores = [f.disponible for f in self.filas]
        minimo, maximo = min(min(valores), 0.0), max(max(valores), 0.0)
        rango = (maximo - minimo) or 1.0
        bajo = minimo - rango * 0.02 if minimo < 0 else 0.0
        alto = maximo + rango * 0.03
        if maximo <= 0:
            # Solo negativos (o todo en 0): sitio a la derecha del 0 para etiquetas.
            alto = rango * 0.15
        return bajo, alto, paso_redondo(alto - bajo)

    # --- geometría ------------------------------------------------------------------
    def _ancho_nombres(self, medidas: QFontMetrics) -> int:
        """Ancho de la columna de nombres, medido con las métricas del pintor.

        (Con otras métricas el ancho no coincide con el texto pintado y los nombres
        se cortan de más o se salen por la izquierda.)
        """
        mas_largo = max((medidas.horizontalAdvance(f.producto) for f in self.filas), default=0)
        return min(ANCHO_NOMBRES_MAX, mas_largo + 2, max(80, self.width() // 3))

    def _area(self, ancho_nombres: int) -> QRectF:
        izquierda = ancho_nombres + SEPARACION
        return QRectF(izquierda, MARGEN_SUP,
                      max(10, self.width() - izquierda - MARGEN_DER),
                      len(self.renglones) * ALTO_FILA)

    def _x(self, valor: float, area: QRectF) -> float:
        bajo, alto, _ = self._escala
        return area.left() + (valor - bajo) / (alto - bajo) * area.width()

    def _barra_en(self, y: float) -> Barra | None:
        i = math.floor((y - MARGEN_SUP) / ALTO_FILA)
        if 0 <= i < len(self.renglones) and isinstance(self.renglones[i], Barra):
            return self.renglones[i]
        return None

    # --- pintado --------------------------------------------------------------------
    def paintEvent(self, evento: Any) -> None:  # noqa: N802 (nombre de Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(evento.rect(), QColor("white"))
        if not self.filas:
            return
        p.setFont(self._fuente_nombres)
        medidas = p.fontMetrics()
        ancho_nombres = self._ancho_nombres(medidas)
        area = self._area(ancho_nombres)
        bajo, alto, paso = self._escala
        x0 = self._x(0, area)
        visible = evento.rect()

        # Rejilla y números del eje (arriba).
        p.setFont(self._fuente_eje)
        medidas_eje = p.fontMetrics()  # las de la fuente con la que se pinta
        for k in range(math.ceil(bajo / paso - 1e-9), math.floor(alto / paso + 1e-9) + 1):
            marca = k * paso  # múltiplo exacto (sin acumular errores de redondeo)
            x = self._x(marca, area)
            p.setPen(QPen(QColor(COLOR_REJILLA), 1))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            texto = formato_cantidad(marca)
            ancho = medidas_eje.horizontalAdvance(texto)
            p.setPen(QColor(estilo.TEXTO_SUAVE))
            p.drawText(QPointF(x - ancho / 2, MARGEN_SUP - 8), texto)

        # Solo las filas que se ven (el resto queda fuera de la pantalla).
        primera = max(0, math.floor((visible.top() - MARGEN_SUP) / ALTO_FILA))
        ultima = min(len(self.renglones) - 1,
                     math.floor((visible.bottom() - MARGEN_SUP) / ALTO_FILA))
        titulos: list[tuple[float, str]] = []
        for i in range(primera, ultima + 1):
            barra = self.renglones[i]
            centro = MARGEN_SUP + i * ALTO_FILA + ALTO_FILA / 2
            if isinstance(barra, str):  # título de grupo: se pinta al final, encima
                titulos.append((centro, barra))
                continue

            # Nombre, alineado a la derecha y cortado con «…» si no cabe.
            p.setFont(self._fuente_nombres)
            p.setPen(QColor(estilo.TEXTO))
            nombre = medidas.elidedText(barra.fila.producto, Qt.TextElideMode.ElideRight,
                                        ancho_nombres)
            p.drawText(QRectF(0, centro - ALTO_FILA / 2, ancho_nombres, ALTO_FILA),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, nombre)

            # Barra desde el 0, con el extremo del dato redondeado.
            x = self._x(barra.fila.disponible, area)
            if abs(x - x0) >= 0.5:
                p.fillPath(_barra(x0, x, centro), QColor(barra.color))

            if barra.etiqueta:
                p.setFont(self._fuente_eje)
                p.setPen(QColor(estilo.TEXTO))
                p.drawText(QRectF(x0 + 5, centro - ALTO_FILA / 2, 200, ALTO_FILA),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           barra.etiqueta)

        # Línea del 0, por encima de las barras.
        if bajo < 0:
            p.setPen(QPen(QColor(COLOR_CERO), 1))
            p.drawLine(QPointF(x0, area.top()), QPointF(x0, area.bottom()))

        # Títulos de grupo: una franja de lado a lado, sobre rejilla y línea del 0.
        fuente_titulo = QFont(self._fuente_eje)
        fuente_titulo.setBold(True)
        p.setFont(fuente_titulo)
        for centro, titulo in titulos:
            franja = QRectF(0, centro - ALTO_FILA / 2 + 3, self.width(), ALTO_FILA - 6)
            p.fillRect(franja, QColor(estilo.VERDE_PALIDO))
            p.setPen(QColor(estilo.VERDE_OSCURO))
            p.drawText(franja.adjusted(8, 0, 0, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, titulo)
        p.end()

    # --- ayuda emergente ------------------------------------------------------------
    def mouseMoveEvent(self, evento: Any) -> None:  # noqa: N802 (nombre de Qt)
        # Toda la fila sirve de objetivo, no solo la barra (más fácil de apuntar).
        barra = self._barra_en(evento.position().y())
        if barra is None:
            QToolTip.hideText()
            return
        f = barra.fila
        QToolTip.showText(
            evento.globalPosition().toPoint(),
            f"{f.codigo} — {f.producto}\n"
            f"Disponible: {formato_cantidad(f.disponible)}\n"
            f"Bodega: {f.bodega or 'sin bodega'}",
            self,
        )

    def leaveEvent(self, evento: Any) -> None:  # noqa: N802 (nombre de Qt)
        QToolTip.hideText()
        super().leaveEvent(evento)


def _barra(x0: float, x: float, centro: float) -> QPainterPath:
    """Rectángulo del 0 a ``x``: esquinas redondeadas solo en el extremo del dato."""
    izquierda, derecha = min(x0, x), max(x0, x)
    arriba = centro - GROSOR_BARRA / 2
    radio = min(RADIO, (derecha - izquierda) / 2)
    camino = QPainterPath()
    camino.addRoundedRect(QRectF(izquierda, arriba, derecha - izquierda, GROSOR_BARRA),
                          radio, radio)
    # Esquinas rectas del lado del 0 (la barra «sale» de la línea base).
    if x >= x0:
        recto = QRectF(izquierda, arriba, radio, GROSOR_BARRA)
    else:
        recto = QRectF(derecha - radio, arriba, radio, GROSOR_BARRA)
    camino.addRect(recto)
    camino.setFillRule(Qt.FillRule.WindingFill)
    return camino.simplified()  # une ambas formas en una sola
