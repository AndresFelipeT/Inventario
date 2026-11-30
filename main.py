"""Lanzador: equivale a `python -m inventario.main`."""

from inventario.main import main

if __name__ == "__main__":
    raise SystemExit(main())
