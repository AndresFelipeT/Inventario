"""Lógica de negocio pura: resumen, KPIs, avisos y formatos.

No importa Qt ni ejecuta SQL; trabaja sobre listas de ``FilaResumen``
(que ``repositorio.leer_resumen`` obtiene de la vista ``v_resumen``).
El orden de las filas importa: en los empates de máximo/mínimo gana la primera,
y el repositorio las entrega ordenadas por código.

Cada fila de ``v_resumen`` es un producto en una bodega. Con el filtro «Todas», el
Dashboard las combina por producto (``combinar_por_producto``); los avisos, en
cambio, se revisan siempre bodega por bodega.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from inventario.config import BODEGA_TODAS, UMBRAL_STOCK_BAJO

SIN_DATOS = "-"

# --- Códigos de producto -------------------------------------------------------------
# Texto: letras, números y - . / _ (sin espacios), hasta 30 caracteres, en MAYÚSCULAS
# («ab12» y «AB12» son el mismo código). Los ceros a la izquierda cuentan («007» ≠ «7»).
LARGO_MAXIMO_CODIGO = 30
CARACTERES_CODIGO = "A-Z0-9Ñ._/-"
_PATRON_CODIGO = re.compile(f"[{CARACTERES_CODIGO}]{{1,{LARGO_MAXIMO_CODIGO}}}")
MENSAJE_CODIGO = (
    "El código solo puede tener letras, números y - . / _ (sin espacios, "
    f"máximo {LARGO_MAXIMO_CODIGO} caracteres)."
)


def normalizar_codigo(valor: object) -> str:
    """Código de producto en su forma guardada; ``ValueError`` si no es válido.

    Acepta texto o números (Excel entrega 10000 o 10000.0 para «10000»).
    """
    if isinstance(valor, bool) or valor is None:
        raise ValueError("sin código")
    if isinstance(valor, int):
        texto = str(valor)
    elif isinstance(valor, float):
        if not valor.is_integer():
            raise ValueError(f"código no válido: {valor!r}")
        texto = str(int(valor))
    else:
        texto = str(valor).strip().upper()
    if not texto:
        raise ValueError("sin código")
    if not _PATRON_CODIGO.fullmatch(texto):
        raise ValueError(
            f"código no válido: {valor!r} (solo letras, números y - . / _, sin espacios, "
            f"máximo {LARGO_MAXIMO_CODIGO})"
        )
    return texto


def clave_codigo(codigo: object) -> str:
    """Clave de orden «natural»: «9» antes que «10» y «A2» antes que «A10».

    Rellena con ceros cada tramo de dígitos; el código original al final desempata
    («007» y «7» quedan juntos pero distintos).
    """
    codigo = str(codigo)
    return re.sub(r"\d+", lambda m: m.group().zfill(LARGO_MAXIMO_CODIGO), codigo) + "\0" + codigo



@dataclass(frozen=True)
class FilaResumen:
    codigo: str
    producto: str
    entradas_totales: float
    salidas_totales: float
    disponible: float
    costo_unitario: float
    valor_inventario: float
    bodega: str

    @classmethod
    def desde_fila(cls, fila: Mapping[str, Any]) -> FilaResumen:
        return cls(
            codigo=str(fila["codigo"]),
            producto=str(fila["producto"]),
            entradas_totales=float(fila["entradas_totales"]),
            salidas_totales=float(fila["salidas_totales"]),
            disponible=float(fila["disponible"]),
            costo_unitario=float(fila["costo_unitario"]),
            valor_inventario=float(fila["valor_inventario"]),
            bodega=str(fila["bodega"]),
        )


@dataclass(frozen=True)
class KPIs:
    """Los 10 valores de las tarjetas del Dashboard."""

    total_unidades: float
    valor_total: float
    cantidad_referencias: int
    refs_con_stock: int
    pct_con_stock: float
    refs_en_cero: int
    pct_en_cero: float
    refs_negativas: int
    pct_negativas: float
    producto_mas_stock: str | None
    producto_menos_stock: str | None
    stock_maximo: float
    stock_minimo: float


@dataclass(frozen=True)
class Aviso:
    codigo: str
    producto: str
    cantidad: float
    bodega: str = ""


@dataclass(frozen=True)
class TotalesResumen:
    total_unidades: float
    valor_total: float
    productos_negativos: int


def filtrar_por_bodega(
    filas: Iterable[FilaResumen], bodega: str | None
) -> list[FilaResumen]:
    """``None`` o "Todas" devuelve todo; si no, solo las filas de esa bodega."""
    if bodega is None or bodega == BODEGA_TODAS:
        return list(filas)
    return [f for f in filas if f.bodega == bodega]


def combinar_por_producto(filas: Iterable[FilaResumen]) -> list[FilaResumen]:
    """Una fila por producto sumando sus bodegas (ordenadas por código).

    Entradas, salidas, disponible y valor se suman; el costo es el mismo en todas
    las bodegas; ``bodega`` lista las bodegas separadas por coma.
    """
    grupos: dict[str, list[FilaResumen]] = {}
    for f in filas:
        grupos.setdefault(f.codigo, []).append(f)
    combinadas = []
    for codigo in sorted(grupos, key=clave_codigo):
        g = grupos[codigo]
        if len(g) == 1:
            combinadas.append(g[0])
            continue
        combinadas.append(FilaResumen(
            codigo=codigo,
            producto=g[0].producto,
            entradas_totales=sum(f.entradas_totales for f in g),
            salidas_totales=sum(f.salidas_totales for f in g),
            disponible=sum(f.disponible for f in g),
            costo_unitario=g[0].costo_unitario,
            valor_inventario=sum(f.valor_inventario for f in g),
            bodega=", ".join(sorted(f.bodega for f in g)),
        ))
    return combinadas


def _pct(parte: int, total: int) -> float:
    # Equivale a IFERROR(parte/total, 0).
    return parte / total if total else 0.0


def calcular_kpis(filas: Sequence[FilaResumen]) -> KPIs:
    n = len(filas)
    con_stock = sum(1 for f in filas if f.disponible > 0)
    en_cero = sum(1 for f in filas if f.disponible == 0)
    negativas = sum(1 for f in filas if f.disponible < 0)
    # max()/min() devuelven el primer elemento en caso de empate.
    mas = max(filas, key=lambda f: f.disponible) if filas else None
    menos = min(filas, key=lambda f: f.disponible) if filas else None
    return KPIs(
        total_unidades=sum(f.disponible for f in filas),
        valor_total=sum(f.valor_inventario for f in filas),
        cantidad_referencias=n,
        refs_con_stock=con_stock,
        pct_con_stock=_pct(con_stock, n),
        refs_en_cero=en_cero,
        pct_en_cero=_pct(en_cero, n),
        refs_negativas=negativas,
        pct_negativas=_pct(negativas, n),
        producto_mas_stock=mas.producto if mas else None,
        producto_menos_stock=menos.producto if menos else None,
        stock_maximo=mas.disponible if mas else 0,
        stock_minimo=menos.disponible if menos else 0,
    )


def generar_avisos(
    filas: Iterable[FilaResumen], umbral: float = UMBRAL_STOCK_BAJO
) -> tuple[list[Aviso], list[Aviso]]:
    """Devuelve ``(stock_bajo, stock_negativo)``.

    Stock bajo: ``0 <= disponible <= umbral``. Negativo: ``disponible < 0``.
    """
    bajos: list[Aviso] = []
    negativos: list[Aviso] = []
    for f in filas:
        aviso = Aviso(f.codigo, f.producto, f.disponible, f.bodega)
        if f.disponible < 0:
            negativos.append(aviso)
        elif f.disponible <= umbral:
            bajos.append(aviso)
    return bajos, negativos


def totales_resumen(filas: Iterable[FilaResumen]) -> TotalesResumen:
    filas = list(filas)
    return TotalesResumen(
        total_unidades=sum(f.disponible for f in filas),
        valor_total=sum(f.valor_inventario for f in filas),
        productos_negativos=sum(1 for f in filas if f.disponible < 0),
    )


# --- Formatos de presentación -------------------------------------------------


def _redondear(valor: float) -> int:
    """Redondeo como Excel: los medios se alejan de cero (2.5 → 3, -2.5 → -3)."""
    return int(Decimal(repr(float(valor))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def formato_entero(valor: float | None) -> str:
    """Formato Excel ``#,##0``."""
    if valor is None:
        return SIN_DATOS
    return f"{_redondear(valor):,}"


def formato_moneda(valor: float | None) -> str:
    """Formato Excel ``$#,##0`` (negativos como ``-$1,234``)."""
    if valor is None:
        return SIN_DATOS
    redondeado = _redondear(valor)
    signo = "-" if redondeado < 0 else ""
    return f"{signo}${abs(redondeado):,}"


def formato_pct(fraccion: float | None) -> str:
    """Fracción a porcentaje entero: ``0.256`` → ``"26%"``."""
    if fraccion is None:
        return SIN_DATOS
    return f"{_redondear(fraccion * 100)}%"


def formato_texto(valor: str | None) -> str:
    return SIN_DATOS if valor is None or valor == "" else valor


def _redondear_dec(valor: float, decimales: int) -> Decimal:
    paso = Decimal(1).scaleb(-decimales)
    return Decimal(repr(float(valor))).quantize(paso, rounding=ROUND_HALF_UP)


def formato_cantidad(valor: float | None, max_decimales: int = 2) -> str:
    """Miles con coma; decimales solo si hacen falta: ``1234`` → ``"1,234"``,
    ``12.5`` → ``"12.5"``."""
    if valor is None:
        return SIN_DATOS
    d = _redondear_dec(valor, max_decimales)
    if d == d.to_integral_value():
        return f"{int(d):,}"
    texto = f"{d:,.{max_decimales}f}".rstrip("0")
    return texto


def formato_costo(valor: float | None) -> str:
    """Costo unitario con centavos: ``2.5`` → ``"$2.50"``, ``-3`` → ``"-$3.00"``."""
    if valor is None:
        return SIN_DATOS
    d = _redondear_dec(valor, 2)
    signo = "-" if d < 0 else ""
    return f"{signo}${abs(d):,.2f}"


def ordenar_para_grafica(filas: Iterable[FilaResumen]) -> list[FilaResumen]:
    """Barras de la gráfica: de mayor a menor DISPONIBLE; empates por código."""
    return sorted(filas, key=lambda f: (-f.disponible, clave_codigo(f.codigo)))
