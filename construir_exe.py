"""Crea la carpeta dist/Inventario con Inventario.exe (PyInstaller, modo carpeta).

    .venv\\Scripts\\python construir_exe.py

Modo carpeta en vez de un solo .exe: no tiene que descomprimirse en cada arranque,
así que abre mucho más rápido. Para llevarla a otro equipo, copie (o comprima) la
carpeta ``Inventario`` entera y abra ``Inventario.exe`` dentro de ella.

Al ejecutarse, el .exe crea ``data/inventario.db`` junto a sí mismo (vacía la
primera vez) y lee ``config.toml`` si está a su lado.

Cómo construye:
1. PyInstaller trabaja en una carpeta del disco local (la temporal de Windows). El
   proyecto está en Google Drive (G:), y escribir allí miles de archivos seguidos
   falla a veces («no se encuentra la ruta» justo después de crear una carpeta).
2. Si salió bien, en ``dist/Inventario`` se reemplazan SOLO los archivos del
   programa (``Inventario.exe`` y ``_internal``), copiándolos con reintentos.
   ``data/`` (la base) y ``config.toml`` nunca se mueven ni se tocan.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

import PyInstaller.__main__

RAIZ = Path(__file__).resolve().parent
DESTINO = RAIZ / "dist" / "Inventario"
LOCAL = Path(tempfile.gettempdir()) / "inventario_construir"
PROGRAMA = ("Inventario.exe", "_internal")  # lo único que se reemplaza en DESTINO
INTENTOS = 6


def construir() -> Path:
    """Construye en el disco local y devuelve la carpeta resultante."""
    PyInstaller.__main__.run([
        str(RAIZ / "main.py"),
        "--name", "Inventario",
        "--onedir",
        "--windowed",  # sin ventana de consola
        "--noconfirm",
        "--clean",
        "--distpath", str(LOCAL / "dist"),
        "--workpath", str(LOCAL / "build"),
        "--specpath", str(LOCAL / "build"),
        "--add-data", f"{RAIZ / 'inventario' / 'ui' / 'recursos'};inventario/ui/recursos",
        # Módulos que no se usan y solo agrandan la carpeta.
        "--exclude-module", "tkinter",
        # La gráfica ya no usa matplotlib: que no se cuele aunque esté instalado.
        "--exclude-module", "matplotlib",
        "--exclude-module", "numpy",
        "--exclude-module", "PIL",
        "--exclude-module", "PyQt5",
        "--exclude-module", "PyQt6",
        "--exclude-module", "pytest",
        "--exclude-module", "IPython",
    ])
    resultado = LOCAL / "dist" / "Inventario"
    if not (resultado / "Inventario.exe").is_file():
        raise RuntimeError("PyInstaller no generó Inventario.exe")
    return resultado


def _con_reintentos(accion, descripcion: str) -> None:
    """Google Drive a veces falla un instante: se reintenta con esperas crecientes."""
    for intento in range(1, INTENTOS + 1):
        try:
            accion()
            return
        except OSError:
            if intento == INTENTOS:
                print(f"No se pudo {descripcion} tras {INTENTOS} intentos.")
                raise
            time.sleep(0.5 * intento)


def _quitar_programa_anterior() -> None:
    for nombre in PROGRAMA:
        ruta = DESTINO / nombre
        if ruta.is_dir():
            _con_reintentos(lambda r=ruta: shutil.rmtree(r), f"borrar {ruta}")
        elif ruta.exists():
            _con_reintentos(ruta.unlink, f"borrar {ruta}")


def _copiar(origen: Path) -> int:
    """Copia el programa nuevo a DESTINO (sin tocar data/ ni config.toml)."""
    copiados = 0
    for nombre in PROGRAMA:
        fuente = origen / nombre
        if fuente.is_file():
            _con_reintentos(lambda f=fuente: shutil.copy2(f, DESTINO / f.name),
                            f"copiar {fuente.name}")
            copiados += 1
            continue
        for archivo in sorted(fuente.rglob("*")):
            destino = DESTINO / archivo.relative_to(origen)
            if archivo.is_dir():
                _con_reintentos(lambda d=destino: d.mkdir(parents=True, exist_ok=True),
                                f"crear {destino}")
            else:
                _con_reintentos(lambda d=destino: d.parent.mkdir(parents=True, exist_ok=True),
                                f"crear {destino.parent}")
                _con_reintentos(lambda a=archivo, d=destino: shutil.copy2(a, d),
                                f"copiar {archivo.name}")
                copiados += 1
    return copiados


def main() -> int:
    origen = construir()  # si falla, DESTINO queda exactamente como estaba
    DESTINO.mkdir(parents=True, exist_ok=True)
    _quitar_programa_anterior()
    copiados = _copiar(origen)
    config_toml = DESTINO / "config.toml"
    if not config_toml.exists():  # el umbral de avisos queda editable junto al .exe
        shutil.copy2(RAIZ / "config.toml", config_toml)
    viejo = RAIZ / "dist" / "Inventario.exe"  # versión anterior de un solo archivo
    if viejo.exists():
        viejo.unlink()
    print(f"\nListo: {DESTINO / 'Inventario.exe'} ({copiados} archivos copiados)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
