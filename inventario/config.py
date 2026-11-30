"""Configuración general de la aplicación.

Algunos valores se pueden cambiar sin tocar el código en ``config.toml``
(en la carpeta del proyecto). Si el archivo no existe o tiene un error, se usan
los valores por defecto.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path
from typing import Any


def _raiz() -> Path:
    """Carpeta de los datos y de config.toml.

    Como .exe (PyInstaller) el código se descomprime en una carpeta temporal que se
    borra al cerrar, así que los datos van junto al ejecutable.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


RAIZ_PROYECTO: Path = _raiz()
DB_PATH: Path = RAIZ_PROYECTO / "data" / "inventario.db"
ARCHIVO_CONFIG: Path = RAIZ_PROYECTO / "config.toml"

UMBRAL_POR_DEFECTO: float = 500

# Logo de la empresa: NO va dentro del programa (ni en el repositorio). Se busca un
# archivo «logo.png», «logo.jpg» o «logo.jpeg» junto al .exe (o en la carpeta del
# proyecto al ejecutar desde el código). Si no hay, la cabecera muestra un aviso.
NOMBRES_LOGO: tuple[str, ...] = ("logo.png", "logo.jpg", "logo.jpeg")


def buscar_logo(carpeta: Path | None = None) -> Path | None:
    """Ruta del logo, o ``None`` si no hay ninguno."""
    carpeta = RAIZ_PROYECTO if carpeta is None else carpeta
    for nombre in NOMBRES_LOGO:
        ruta = carpeta / nombre
        if ruta.is_file():
            return ruta
    return None

# Opción del filtro de bodega que muestra todos los productos.
BODEGA_TODAS: str = "Todas"

# Bodega de los productos a los que no se les indicó ninguna.
BODEGA_SIN: str = "Sin bodega"


def leer_config(ruta: Path = ARCHIVO_CONFIG) -> dict[str, Any]:
    try:
        with open(ruta, "rb") as archivo:
            return tomllib.load(archivo)
    except (FileNotFoundError, tomllib.TOMLDecodeError):
        return {}


def leer_umbral(ruta: Path = ARCHIVO_CONFIG) -> float:
    """``umbral_stock_bajo`` de config.toml; 500 si falta o no es un número >= 0."""
    valor = leer_config(ruta).get("umbral_stock_bajo", UMBRAL_POR_DEFECTO)
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0:
        return UMBRAL_POR_DEFECTO
    return float(valor)


# Avisos de stock bajo: 0 <= DISPONIBLE <= UMBRAL_STOCK_BAJO.
UMBRAL_STOCK_BAJO: float = leer_umbral()
