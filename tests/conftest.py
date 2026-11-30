from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

import pytest

from inventario import config, db


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = db.conectar(":memory:")
    db.crear_esquema(c)
    yield c
    c.close()


@pytest.fixture
def agregar(conn: sqlite3.Connection) -> Callable[..., None]:
    """Crea un producto en una bodega, con costo y movimientos opcionales.

    Sin bodega va a «Sin bodega». Llamarlo otra vez con el mismo código y otra
    bodega agrega el producto a esa bodega. ``movs`` es una lista de
    ``(entrada, salida)`` con fecha fija, en esa bodega.
    """

    def _agregar(
        codigo: int,
        producto: str,
        saldo: float = 0,
        bodega: str | None = None,
        costo: float | None = None,
        movs: list[tuple[float, float]] | None = None,
    ) -> None:
        bodega = (bodega or "").strip() or config.BODEGA_SIN
        with conn:
            conn.execute(
                "INSERT INTO productos (codigo, producto) VALUES (?, ?) "
                "ON CONFLICT (codigo) DO NOTHING",
                (codigo, producto),
            )
            conn.execute(
                "INSERT INTO existencias (codigo, bodega, saldo_inicial) VALUES (?, ?, ?)",
                (codigo, bodega, saldo),
            )
            if costo is not None:
                conn.execute(
                    "INSERT INTO costos (codigo, costo) VALUES (?, ?) "
                    "ON CONFLICT (codigo) DO UPDATE SET costo = excluded.costo",
                    (codigo, costo),
                )
            for entrada, salida in movs or []:
                conn.execute(
                    "INSERT INTO movimientos (fecha, codigo, bodega, entrada, salida) "
                    "VALUES ('2026-11-24', ?, ?, ?, ?)",
                    (codigo, bodega, entrada, salida),
                )

    return _agregar
