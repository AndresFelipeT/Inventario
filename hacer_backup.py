"""Copia de seguridad del proyecto en backup/backup.zip.

    .venv\\Scripts\\python hacer_backup.py

La copia más reciente siempre se llama ``backup.zip``. Antes de crearla, la
anterior se renombra a ``backup_AAAA-MM-DD_HHMM.zip`` con la fecha en que se hizo.
No se copian .venv, build ni el programa de dist (se pueden volver a generar),
pero sí los datos y config.toml que haya dentro de dist.
"""

from __future__ import annotations

import datetime as dt
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
CARPETA = RAIZ / "backup"
ACTUAL = CARPETA / "backup.zip"
EXCLUIR = {".venv", ".pytest_cache", "__pycache__", "backup", "build", "dist"}


def _datos_en_dist(partes: tuple[str, ...]) -> bool:
    """Los datos y config.toml de la app construida (dist/...) SÍ se copian."""
    return partes[0] == "dist" and ("data" in partes or partes[-1] == "config.toml")


def _archivos() -> list[Path]:
    archivos = []
    for p in sorted(RAIZ.rglob("*")):
        if not p.is_file() or p.name == "desktop.ini":
            continue
        partes = p.relative_to(RAIZ).parts
        if not set(partes) & EXCLUIR or _datos_en_dist(partes):
            archivos.append(p)
    return archivos


def _renombrar_anterior() -> Path | None:
    if not ACTUAL.exists():
        return None
    fecha = dt.datetime.fromtimestamp(ACTUAL.stat().st_mtime)
    destino = CARPETA / f"backup_{fecha:%Y-%m-%d_%H%M}.zip"
    n = 2
    while destino.exists():
        destino = CARPETA / f"backup_{fecha:%Y-%m-%d_%H%M}_{n}.zip"
        n += 1
    ACTUAL.rename(destino)
    return destino


def main() -> int:
    CARPETA.mkdir(exist_ok=True)
    anterior = _renombrar_anterior()
    archivos = _archivos()
    with zipfile.ZipFile(ACTUAL, "w", zipfile.ZIP_DEFLATED) as z:
        for p in archivos:
            z.write(p, p.relative_to(RAIZ).as_posix())
    with zipfile.ZipFile(ACTUAL) as z:
        dañado = z.testzip()
    if dañado:
        print(f"ERROR: el archivo {dañado} quedó dañado en la copia.")
        return 1
    if anterior:
        print(f"Copia anterior renombrada a: {anterior.name}")
    print(f"Copia nueva: {ACTUAL} ({len(archivos)} archivos, "
          f"{ACTUAL.stat().st_size // 1024} KB, verificada)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
