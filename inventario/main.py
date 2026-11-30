"""Arranque de la aplicación: ``python -m inventario.main``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from inventario import config, db
from inventario.ui import estilo
from inventario.ui.estilo import HOJA_ESTILOS
from inventario.ui.ventana_principal import VentanaPrincipal


def aplicar_paleta_clara(app: QApplication) -> None:
    """Paleta clara fija en tonos verdes.

    Sin esto, con Windows en modo oscuro, Fusion pinta en negro los campos que no
    tienen estilo propio (números, fechas, calendario) y el texto no se ve.
    """
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    p = QPalette()
    blanco = QColor("white")
    texto = QColor(estilo.TEXTO)
    for grupo in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        p.setColor(grupo, QPalette.ColorRole.Window, QColor(estilo.FONDO))
        p.setColor(grupo, QPalette.ColorRole.WindowText, texto)
        p.setColor(grupo, QPalette.ColorRole.Base, blanco)
        p.setColor(grupo, QPalette.ColorRole.AlternateBase, QColor(estilo.VERDE_PALIDO))
        p.setColor(grupo, QPalette.ColorRole.Text, texto)
        p.setColor(grupo, QPalette.ColorRole.PlaceholderText, QColor(estilo.TEXTO_SUAVE))
        p.setColor(grupo, QPalette.ColorRole.Button, blanco)
        p.setColor(grupo, QPalette.ColorRole.ButtonText, texto)
        p.setColor(grupo, QPalette.ColorRole.Highlight, QColor(estilo.VERDE))
        p.setColor(grupo, QPalette.ColorRole.HighlightedText, blanco)
        p.setColor(grupo, QPalette.ColorRole.ToolTipBase, blanco)
        p.setColor(grupo, QPalette.ColorRole.ToolTipText, texto)
        p.setColor(grupo, QPalette.ColorRole.Light, blanco)
        p.setColor(grupo, QPalette.ColorRole.Midlight, QColor(estilo.VERDE_PALIDO))
        p.setColor(grupo, QPalette.ColorRole.Mid, QColor(estilo.BORDE))
        p.setColor(grupo, QPalette.ColorRole.Dark, QColor(estilo.VERDE_CLARO))
    gris = QColor("#9CA58C")
    deshabilitado = QPalette.ColorGroup.Disabled
    p.setColor(deshabilitado, QPalette.ColorRole.Window, QColor(estilo.FONDO))
    p.setColor(deshabilitado, QPalette.ColorRole.Base, QColor("#F3F5EE"))
    p.setColor(deshabilitado, QPalette.ColorRole.Button, QColor("#F3F5EE"))
    for rol in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                QPalette.ColorRole.ButtonText):
        p.setColor(deshabilitado, rol, gris)
    app.setPalette(p)


def crear_aplicacion(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Inventario")
    app.setStyle("Fusion")
    aplicar_paleta_clara(app)
    # Español de México: nombres en español, punto decimal y coma de miles,
    # igual que el formato #,##0 de las tablas.
    QLocale.setDefault(QLocale(QLocale.Language.Spanish, QLocale.Country.Mexico))
    app.setStyleSheet(HOJA_ESTILOS)
    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m inventario.main")
    parser.add_argument("--db", type=Path, default=config.DB_PATH,
                        help="archivo de base de datos (por defecto data/inventario.db)")
    args, _resto = parser.parse_known_args(argv)

    app = crear_aplicacion(sys.argv[:1])
    try:
        conn = db.conectar(args.db)
        db.crear_esquema(conn)
    except Exception as exc:  # p. ej. carpeta sin permisos o base dañada
        QMessageBox.critical(
            None, "Inventario",
            f"No se pudo abrir la base de datos:\n{args.db}\n\n{exc}",
        )
        return 1
    try:
        ventana = VentanaPrincipal(conn, args.db)
        ventana.show()
        return app.exec()
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
