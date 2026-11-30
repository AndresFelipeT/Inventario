"""Ventana principal: pestaña Importar, navegación entre secciones y refresco."""

from __future__ import annotations

import importlib
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from inventario import config
from inventario.ui.dialogo_importar import DialogoImportar, elegir_libro
from inventario.ui.vista_productos import VistaProductos
from inventario.ui.vista_dashboard import VistaDashboard
from inventario.ui.vista_mes import VistaInventarioMes
from inventario.ui.vista_registro import VistaRegistro
from inventario.ui.vista_resumen import VistaResumen

TITULO = "Administración del Inventario"
ALTO_LOGO = 44  # píxeles lógicos

# Milisegundos tras abrir la ventana antes de precargar las librerías lentas.
ESPERA_PRECARGA_MS = 1500


def precargar_librerias() -> None:
    """Carga openpyxl (Excel) en segundo plano.

    No se importa al arrancar porque tarda varios segundos; así la ventana abre
    enseguida y, cuando el usuario llega a Importar/Exportar, ya está lista.
    Solo importa módulos (no crea widgets), por eso puede ir en un hilo.
    """
    def cargar() -> None:
        try:
            for modulo in ("openpyxl",):
                importlib.import_module(modulo)
        except Exception:  # si falla, se cargarán al usarse, como antes
            pass

    threading.Thread(target=cargar, name="precarga", daemon=True).start()


class VentanaPrincipal(QMainWindow):
    SECCIONES = ("PRODUCTO", "REGISTRO", "RESUMEN", "DASHBOARD", "INVENTARIO MES")

    def __init__(self, conn: Any, ruta_db: Path | str = config.DB_PATH) -> None:
        super().__init__()
        self.conn = conn
        # Si no es la base normal (p. ej. la demo), se indica en el título.
        es_otra = str(ruta_db) != ":memory:" and Path(ruta_db).resolve() != config.DB_PATH
        self.setWindowTitle(f"{TITULO} — {Path(ruta_db).name}" if es_otra else TITULO)
        self.resize(1200, 760)
        self.setMinimumSize(900, 560)

        self.productos = VistaProductos(conn)
        self.registro = VistaRegistro(conn)
        self.resumen = VistaResumen(conn)
        self.dashboard = VistaDashboard(conn)
        self.dashboard.actualizar_pedido.connect(self.actualizar_con_avisos)
        self.inventario_mes = VistaInventarioMes(conn)
        self.vistas: list[Any] = [
            self.productos, self.registro, self.resumen, self.dashboard, self.inventario_mes,
        ]

        self.pila = QStackedWidget()
        for v in self.vistas:
            self.pila.addWidget(v)
            if hasattr(v, "datos_cambiados"):
                v.datos_cambiados.connect(self.refrescar_todo)

        central = QWidget()
        caja = QVBoxLayout(central)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(0)
        caja.addWidget(self._cabecera())
        caja.addWidget(self._barra_navegacion())
        caja.addWidget(self.pila, 1)
        self.setCentralWidget(central)

        self.statusBar().showMessage(f"Base de datos: {ruta_db}")
        self.refrescar_todo()
        self.ir_a(0)
        QTimer.singleShot(ESPERA_PRECARGA_MS, precargar_librerias)

    def _cabecera(self) -> QFrame:
        cabecera = QFrame()
        cabecera.setObjectName("cabecera")
        fila = QHBoxLayout(cabecera)
        fila.setContentsMargins(12, 8, 20, 8)
        fila.setSpacing(16)

        self.btn_importar = QToolButton()
        self.btn_importar.setObjectName("tabImportar")
        self.btn_importar.setText("Importar")
        self.btn_importar.setToolTip("Importar productos, costos y movimientos desde Excel")
        self.btn_importar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_importar.clicked.connect(self.importar)

        titulo = QLabel(TITULO)
        titulo.setObjectName("titulo")

        fila.addWidget(self.btn_importar, 0, Qt.AlignmentFlag.AlignVCenter)
        fila.addWidget(titulo)
        fila.addStretch(1)
        self.logo = self._logo()
        fila.addWidget(self.logo, 0, Qt.AlignmentFlag.AlignVCenter)
        return cabecera

    def _logo(self) -> QLabel:
        """Logo de la empresa arriba a la derecha (sobre una placa blanca).

        El logo no va dentro del programa: es un archivo «logo.png»/«logo.jpg» junto
        al .exe. Si no está (o no se puede leer), se muestra un recuadro que lo indica.
        """
        ruta = config.buscar_logo()
        imagen = QPixmap(str(ruta)) if ruta is not None else QPixmap()
        if imagen.isNull():
            aviso = QLabel("Incluye el logo aquí")
            aviso.setObjectName("logoFalta")
            aviso.setFixedHeight(ALTO_LOGO)
            aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
            aviso.setToolTip(
                "Para mostrar el logo de la empresa, ponga un archivo «logo.png» o "
                f"«logo.jpg» en:\n{config.RAIZ_PROYECTO}\ny vuelva a abrir la aplicación."
            )
            return aviso
        # Escalado a la resolución real de la pantalla para que se vea nítido.
        escala = self.devicePixelRatioF()
        imagen = imagen.scaledToHeight(
            round(ALTO_LOGO * escala), Qt.TransformationMode.SmoothTransformation
        )
        imagen.setDevicePixelRatio(escala)
        logo = QLabel()
        logo.setObjectName("logo")
        logo.setPixmap(imagen)
        return logo

    def _barra_navegacion(self) -> QFrame:
        barra = QFrame()
        barra.setObjectName("barraNav")
        fila = QHBoxLayout(barra)
        fila.setContentsMargins(12, 0, 12, 0)
        fila.setSpacing(2)
        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)
        for i, nombre in enumerate(self.SECCIONES):
            b = QPushButton(nombre)
            b.setProperty("nav", True)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"{nombre.capitalize()} (Ctrl+{i + 1})")
            self.grupo.addButton(b, i)
            fila.addWidget(b)
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, lambda i=i: self.ir_a(i))
        fila.addStretch(1)
        self.grupo.idClicked.connect(self.ir_a)
        return barra

    def ir_a(self, indice: int) -> None:
        self.grupo.button(indice).setChecked(True)
        self.pila.setCurrentIndex(indice)

    def refrescar_todo(self) -> None:
        for v in self.vistas:
            v.refrescar()

    def actualizar_con_avisos(self) -> None:
        """Botón ACTUALIZAR del Dashboard: refresca todo y muestra los avisos."""
        self.refrescar_todo()
        bajos, negativos = self.dashboard.mostrar_avisos()
        if not bajos and not negativos:
            self.statusBar().showMessage("Inventario actualizado. Sin avisos de stock.", 6000)

    def importar(self) -> None:
        ruta = elegir_libro(self, config.RAIZ_PROYECTO)
        if ruta is None:
            return
        dialogo = DialogoImportar(self.conn, ruta, self)
        if dialogo.exec():
            self.refrescar_todo()
