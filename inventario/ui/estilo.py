"""Colores y hoja de estilos (tonos verdes del logo de la empresa)."""

from __future__ import annotations

from pathlib import Path

FLECHA_ABAJO = (Path(__file__).parent / "recursos" / "flecha_abajo.svg").as_posix()


# Paleta derivada del logo de la empresa: el verde lima de la hoja (LIMA) y el negro del
# texto. Los verdes son de la misma familia (oliva, amarillentos), más oscuros para
# que el texto blanco se lea bien sobre ellos (contraste >= 4.5:1).
LIMA = "#A4C638"            # verde exacto del logo: solo acentos (líneas, pestaña activa)
VERDE_OSCURO = "#2D4212"    # cabecera y títulos (blanco encima: 11:1)
VERDE = "#4E7A16"           # barra de navegación, botones, barras de la gráfica (5.1:1)
VERDE_MEDIO = "#5F8F1E"     # hover sobre VERDE
VERDE_CLARO = "#C9DF8F"
VERDE_PALIDO = "#F1F7E2"
FONDO = "#F7F9F2"
TEXTO = "#1F2A12"           # casi negro, como el texto del logo
TEXTO_SUAVE = "#5E6B4E"
ROJO = "#C62828"
BORDE = "#DCE7C6"

HOJA_ESTILOS = f"""
QWidget {{
    font-family: "Segoe UI";
    font-size: 10pt;
    color: {TEXTO};
}}
QMainWindow, QDialog {{
    background: {FONDO};
}}

/* Cabecera: pestaña Importar + título */
QFrame#cabecera {{
    background: {VERDE_OSCURO};
    border-bottom: 3px solid {LIMA};
}}
QLabel#logo {{
    background: white;
    border-radius: 6px;
    padding: 3px 6px;
}}
/* Sin archivo de logo: un recuadro que indica dónde ponerlo */
QLabel#logoFalta {{
    color: rgba(255, 255, 255, 0.8);
    border: 1px dashed rgba(255, 255, 255, 0.55);
    border-radius: 6px;
    padding: 4px 12px;
    font-size: 9pt;
}}
QLabel#titulo {{
    color: white;
    font-size: 15pt;
    font-weight: 600;
}}
QToolButton#tabImportar {{
    color: white;
    background: rgba(255, 255, 255, 0.12);
    border: 1px solid rgba(255, 255, 255, 0.45);
    border-radius: 4px;
    padding: 3px 10px;
    font-size: 9pt;
}}
QToolButton#tabImportar:hover {{
    background: rgba(255, 255, 255, 0.25);
}}
QToolButton#tabImportar:pressed {{
    background: white;
    color: {VERDE_OSCURO};
}}

/* Barra de navegación */
QFrame#barraNav {{
    background: {VERDE};
}}
QPushButton[nav="true"] {{
    color: white;
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 9px 20px;
    font-weight: 600;
}}
QPushButton[nav="true"]:hover {{
    background: {VERDE_MEDIO};
}}
QPushButton[nav="true"]:checked {{
    background: {FONDO};
    color: {VERDE_OSCURO};
    border-top: 3px solid {LIMA};
    padding-top: 6px;
}}

/* Enlace dentro de un formulario («+ Agregar costo unitario») */
QPushButton#enlace {{
    color: {VERDE};
    background: transparent;
    border: none;
    padding: 2px 0;
    text-align: left;
    text-decoration: underline;
}}
QPushButton#enlace:hover {{
    color: {VERDE_OSCURO};
}}

/* Títulos de sección */
QLabel#tituloSeccion {{
    font-size: 13pt;
    font-weight: 600;
    color: {VERDE_OSCURO};
}}
QLabel#nota {{
    color: {TEXTO_SUAVE};
}}

/* Botones */
QPushButton {{
    background: white;
    border: 1px solid {VERDE_CLARO};
    border-radius: 4px;
    padding: 5px 14px;
}}
QPushButton:hover {{
    background: {VERDE_PALIDO};
}}
QPushButton:disabled {{
    color: #9CA58C;
    border-color: #E1E8D3;
}}
QPushButton[primario="true"] {{
    background: {VERDE};
    border-color: {VERDE};
    color: white;
    font-weight: 600;
}}
QPushButton[primario="true"]:hover {{
    background: {VERDE_OSCURO};
}}
QPushButton[primario="true"]:disabled {{
    background: #BFCF9F;
    border-color: #BFCF9F;
}}
QPushButton[peligro="true"]:hover {{
    background: #FDECEA;
    border-color: {ROJO};
    color: {ROJO};
}}

/* Campos */
/* Los campos numéricos y de fecha usan el dibujo nativo de Fusion: si se les da
   estilo aquí, Qt deja de dibujar sus flechas. */
QLineEdit, QComboBox, QPlainTextEdit {{
    background: white;
    border: 1px solid {BORDE};
    border-radius: 4px;
    padding: 4px 6px;
}}
QLineEdit:focus, QComboBox:focus {{
    border: 1px solid {VERDE};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{FLECHA_ABAJO}");
    width: 10px;
    height: 6px;
}}
QComboBox QAbstractItemView {{
    background: white;
    border: 1px solid {BORDE};
    selection-background-color: {VERDE_CLARO};
    selection-color: {TEXTO};
}}
QAbstractSpinBox QLineEdit {{
    border: none;
    padding: 0;
    background: transparent;
}}
QAbstractSpinBox {{
    min-height: 24px;
}}

/* Tablas */
QTableView {{
    background: white;
    alternate-background-color: #F8FAF2;
    border: 1px solid {BORDE};
    gridline-color: #E6EDD8;
    selection-background-color: {VERDE_CLARO};
    selection-color: {TEXTO};
}}
QHeaderView::section {{
    background: {VERDE_PALIDO};
    color: {VERDE_OSCURO};
    font-weight: 600;
    border: none;
    border-right: 1px solid {BORDE};
    border-bottom: 2px solid {VERDE_CLARO};
    padding: 6px 20px 6px 8px;  /* a la derecha, sitio para la flecha de orden */
}}

/* Totales del Resumen */
QFrame[total="true"] {{
    background: white;
    border: 1px solid {BORDE};
    border-left: 4px solid {VERDE};
    border-radius: 4px;
}}
QLabel#totalEtiqueta {{
    color: {TEXTO_SUAVE};
    font-size: 9pt;
    font-weight: 600;
    border: none;
}}
QLabel#totalValor {{
    color: {VERDE_OSCURO};
    font-size: 14pt;
    font-weight: 700;
    border: none;
}}
QLabel#totalValor[negativo="true"] {{
    color: {ROJO};
}}

/* Tarjetas del Dashboard */
QFrame[tarjeta="true"] {{
    background: {VERDE_PALIDO};
    border: 1px solid {BORDE};
    border-left: 5px solid {VERDE};
    border-radius: 6px;
}}
QFrame[tarjeta="true"][destacada="true"] {{
    background: {VERDE_OSCURO};
    border: 1px solid {VERDE_OSCURO};
    border-left: 5px solid {VERDE_CLARO};
}}
QLabel#tarjetaTitulo {{
    color: {VERDE};
    font-size: 8.5pt;
    font-weight: 700;
    border: none;
    background: transparent;
}}
QLabel#tarjetaValor {{
    color: {VERDE_OSCURO};
    font-size: 19pt;
    font-weight: 700;
    border: none;
    background: transparent;
}}
QLabel#tarjetaValor[texto="true"] {{
    font-size: 12.5pt;
}}
QLabel#tarjetaValor[negativo="true"] {{
    color: {ROJO};
}}
QLabel#tarjetaDetalle {{
    color: {TEXTO_SUAVE};
    font-size: 9pt;
    border: none;
    background: transparent;
}}
QFrame[destacada="true"] QLabel#tarjetaTitulo {{
    color: {VERDE_CLARO};
}}
QFrame[destacada="true"] QLabel#tarjetaValor {{
    color: white;
}}
QFrame[destacada="true"] QLabel#tarjetaDetalle {{
    color: #DCE8BE;
}}
QFrame#marcoGrafica {{
    background: white;
    border: 1px solid {BORDE};
    border-radius: 6px;
}}
QLabel#tituloGrafica {{
    font-size: 11pt;
    font-weight: 600;
    color: {VERDE_OSCURO};
    border: none;
}}

QStatusBar {{
    color: {TEXTO_SUAVE};
}}
"""
