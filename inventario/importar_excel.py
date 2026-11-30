"""Carga del inventario inicial (saldos y/o costos) desde un libro de Excel.

Formato del libro:
- **Cada hoja es una bodega**; el nombre de la hoja es el nombre de la bodega.
- En cada hoja, una fila de encabezados (no hace falta que sea la primera) con las
  columnas ``Codigo`` y ``Nombre producto``, más ``Sistema`` (= saldo inicial),
  ``Costo`` (= costo unitario) o ambas. Así sirve el mismo formato para cargar el
  inventario inicial, los costos, o los dos a la vez.
- Se ignoran las filas vacías y la fila de totales («Total general»).
- Un mismo código puede aparecer en varias hojas: es el mismo producto en varias
  bodegas.

Dos pasos, para poder mostrar un resumen antes de guardar:

1. ``leer_libro(ruta)`` lee y valida las filas (no escribe nada).
2. ``importar(conn, datos)`` guarda en una sola transacción.

Uso por línea de comandos::

    python -m inventario.importar_excel "ruta/libro.xlsx" [--simular]
        [--db ruta/inventario.db]

Reglas al guardar:
- El producto (código + nombre) se crea, o se actualiza su nombre si ya existía.
- Con ``Sistema``: el saldo inicial de cada producto en cada bodega se crea o se
  reemplaza.
- Con ``Costo``: el costo del producto (uno por producto, igual en todas sus
  bodegas) se crea o se reemplaza. Una celda de costo vacía no cambia el costo.
- Sin ``Sistema`` (solo costos): no se cambia ningún saldo; si el producto aún no
  está en esa bodega, se agrega con saldo 0 (así el orden de los dos libros da igual).
- Importar dos veces el mismo libro no duplica nada. No se tocan los movimientos,
  ni los productos/bodegas que no aparezcan en el libro.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import unicodedata
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# openpyxl se importa dentro de las funciones: tarda segundos en cargar y solo
# hace falta al importar, así la aplicación arranca más rápido.

from inventario import config, db
from inventario.servicios import normalizar_codigo

# Encabezados aceptados (normalizados: sin tildes, mayúsculas, espacios simples).
# A propósito NO se aceptan «PRODUCTO» ni «SALDO»: son las columnas del libro viejo
# (CODIGO | PRODUCTO | SALDO | BODEGA) y su hoja de productos se tomaría por una bodega.
COLUMNA_CODIGO = ("CODIGO",)
COLUMNA_NOMBRE = ("NOMBRE PRODUCTO", "NOMBRE DEL PRODUCTO")
COLUMNA_SALDO = ("SISTEMA",)
COLUMNA_COSTO = ("COSTO",)
COLUMNAS_TEXTO = "«Codigo», «Nombre producto» y «Sistema» o «Costo»"
FILAS_BUSCAR_ENCABEZADO = 30


class ErrorImportacion(Exception):
    """El libro no se puede importar (no existe, no se abre o no tiene el formato)."""


@dataclass(frozen=True)
class SaldoExcel:
    """Un producto en una bodega (una fila de una hoja).

    ``saldo_inicial=None``: la hoja no tiene columna Sistema (no cambiar el saldo).
    ``costo=None``: la hoja no tiene columna Costo o la celda está vacía.
    """

    codigo: str
    producto: str
    bodega: str
    saldo_inicial: float | None
    costo: float | None = None


@dataclass
class DatosExcel:
    """Contenido válido del libro, más las filas descartadas con su motivo."""

    saldos: list[SaldoExcel] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)

    @property
    def productos(self) -> list[str]:
        """Códigos distintos, en el orden en que aparecen."""
        return list(dict.fromkeys(s.codigo for s in self.saldos))

    @property
    def con_saldo(self) -> list[SaldoExcel]:
        """Filas que traen saldo inicial (hojas con columna Sistema)."""
        return [s for s in self.saldos if s.saldo_inicial is not None]

    @property
    def costos(self) -> dict[str, float]:
        """``{código: costo}``; si un código trae varios, el primero."""
        costos: dict[str, float] = {}
        for s in self.saldos:
            if s.costo is not None and s.codigo not in costos:
                costos[s.codigo] = s.costo
        return costos

    @property
    def bodegas(self) -> dict[str, int]:
        """``{bodega: nº de productos}`` en el orden de las hojas."""
        cuenta: dict[str, int] = {}
        for s in self.saldos:
            cuenta[s.bodega] = cuenta.get(s.bodega, 0) + 1
        return cuenta


@dataclass
class ResultadoImportacion:
    productos: int = 0
    saldos: int = 0
    costos: int = 0
    agregados_en_cero: int = 0
    bodegas: dict[str, int] = field(default_factory=dict)
    advertencias: list[str] = field(default_factory=list)

    def texto(self) -> str:
        detalle = ", ".join(f"{b} ({n})" for b, n in self.bodegas.items())
        lineas = [
            f"Productos importados: {self.productos}",
            f"Saldos iniciales cargados: {self.saldos}",
            f"Costos cargados: {self.costos}",
            f"Bodegas: {detalle or '-'}",
        ]
        if self.agregados_en_cero:
            lineas.append(
                "Agregados a una bodega con saldo 0 (el libro no traía Sistema): "
                f"{self.agregados_en_cero}"
            )
        lineas.append("Los movimientos no se modificaron.")
        if self.advertencias:
            lineas.append(f"Advertencias ({len(self.advertencias)}):")
            lineas.extend(f"  - {a}" for a in self.advertencias)
        return "\n".join(lineas)


# --- Lectura del libro -------------------------------------------------------------


def _normalizar(texto: Any) -> str:
    """'Código ' → 'CODIGO' (sin tildes, mayúsculas, espacios simples)."""
    if texto is None:
        return ""
    sin_tildes = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.upper().split())


def _texto(valor: Any) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def _vacio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _numero(valor: Any, *, defecto: float | None = None) -> float:
    if _vacio(valor):
        if defecto is None:
            raise ValueError("vacío")
        return defecto
    if isinstance(valor, bool):
        raise ValueError(f"no es un número: {valor!r}")
    if isinstance(valor, (int, float)):
        return float(valor)
    try:
        return float(str(valor).strip())
    except ValueError:
        raise ValueError(f"no es un número: {valor!r}") from None


def _codigo(valor: Any) -> str:
    """Código como texto en mayúsculas (Excel entrega 10000 o «ab-12» → «AB-12»)."""
    if _vacio(valor):
        raise ValueError("sin código")
    return normalizar_codigo(valor)


def _buscar_columna(encabezados: list[str], nombres: tuple[str, ...]) -> int | None:
    for nombre in nombres:
        if nombre in encabezados:
            return encabezados.index(nombre)
    return None


@dataclass(frozen=True)
class _Columnas:
    fila: int            # índice de la fila de encabezados
    codigo: str
    nombre: int
    saldo: int | None    # None: la hoja no trae Sistema
    costo: int | None    # None: la hoja no trae Costo


def _encabezados(filas: list[tuple]) -> _Columnas | None:
    """Fila de encabezados con Codigo, Nombre producto y Sistema y/o Costo."""
    for i, fila in enumerate(filas[:FILAS_BUSCAR_ENCABEZADO]):
        encabezados = [_normalizar(v) for v in fila]
        codigo = _buscar_columna(encabezados, COLUMNA_CODIGO)
        nombre = _buscar_columna(encabezados, COLUMNA_NOMBRE)
        saldo = _buscar_columna(encabezados, COLUMNA_SALDO)
        costo = _buscar_columna(encabezados, COLUMNA_COSTO)
        if codigo is not None and nombre is not None and (saldo, costo) != (None, None):
            return _Columnas(i, codigo, nombre, saldo, costo)
    return None


def leer_libro(ruta: str | Path) -> DatosExcel:
    """Lee todas las hojas (cada una es una bodega). No escribe en la base."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorImportacion(f"No se encontró el archivo: {ruta}")
    import openpyxl

    datos = DatosExcel()
    hojas_validas = 0
    with warnings.catch_warnings():
        # openpyxl avisa de extensiones que no soporta (validación de datos). En modo
        # solo lectura las hojas se leen al recorrerlas, así que el filtro cubre todo.
        warnings.simplefilter("ignore", UserWarning)
        try:
            libro = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        except Exception as exc:  # openpyxl lanza tipos variados
            raise ErrorImportacion(f"No se pudo abrir el libro: {exc}") from exc
        try:
            for hoja in libro.worksheets:
                if _leer_hoja(hoja, datos):
                    hojas_validas += 1
        finally:
            libro.close()
    if not hojas_validas:
        raise ErrorImportacion(f"Ninguna hoja tiene las columnas {COLUMNAS_TEXTO}.")
    _revisar_nombres(datos)
    _revisar_costos(datos)
    return datos


def _leer_hoja(hoja: Any, datos: DatosExcel) -> bool:
    """Agrega los saldos de una hoja. ``False`` si la hoja no tiene el formato."""
    bodega = hoja.title.strip()
    filas = list(hoja.iter_rows(values_only=True))
    col = _encabezados(filas)
    if col is None:
        if any(not _vacio(v) for fila in filas for v in fila):
            datos.advertencias.append(
                f"Hoja «{bodega}»: no tiene las columnas {COLUMNAS_TEXTO}; se omitió."
            )
        return False
    inicio, col_codigo, col_nombre = col.fila, col.codigo, col.nombre

    vistos: dict[str, int] = {}  # código → posición en datos.saldos
    for i, fila in enumerate(filas[inicio + 1:], start=inicio + 2):
        if all(_vacio(v) for v in fila):
            continue
        valor = lambda col: fila[col] if col < len(fila) else None  # noqa: E731
        primera = _normalizar(valor(col_codigo)) or _normalizar(valor(col_nombre))
        if primera.startswith("TOTAL"):  # «Total general»: no es un producto
            continue
        lugar = f"Hoja «{bodega}» fila {i}"
        try:
            codigo = _codigo(valor(col_codigo))
            producto = _texto(valor(col_nombre))
            if producto is None:
                raise ValueError("producto sin nombre")
            saldo = None if col.saldo is None else _numero(valor(col.saldo), defecto=0)
            costo = None
            if col.costo is not None and not _vacio(valor(col.costo)):
                try:
                    costo = _numero(valor(col.costo))
                except ValueError:
                    raise ValueError(f"costo no numérico: {valor(col.costo)!r}") from None
                if costo < 0:
                    raise ValueError(f"costo negativo: {valor(col.costo)!r}")
        except ValueError as exc:
            datos.advertencias.append(f"{lugar}: {exc}; fila omitida.")
            continue
        item = SaldoExcel(codigo, producto, bodega, saldo, costo)
        if codigo in vistos:
            datos.advertencias.append(
                f"{lugar}: código {codigo} repetido en la hoja; se usa esta fila."
            )
            datos.saldos[vistos[codigo]] = item
        else:
            vistos[codigo] = len(datos.saldos)
            datos.saldos.append(item)
    return True


def _revisar_nombres(datos: DatosExcel) -> None:
    """Un código con nombres distintos según la hoja: se usa el primero."""
    primero: dict[str, SaldoExcel] = {}
    for i, s in enumerate(datos.saldos):
        if s.codigo not in primero:
            primero[s.codigo] = s
            continue
        p = primero[s.codigo]
        if s.producto != p.producto:
            datos.advertencias.append(
                f"Código {s.codigo}: se llama «{p.producto}» en «{p.bodega}» y "
                f"«{s.producto}» en «{s.bodega}»; se usa «{p.producto}»."
            )
            datos.saldos[i] = SaldoExcel(s.codigo, p.producto, s.bodega, s.saldo_inicial,
                                         s.costo)


def _revisar_costos(datos: DatosExcel) -> None:
    """El costo es uno por producto: si un código trae costos distintos, el primero."""
    primero: dict[str, SaldoExcel] = {}
    for s in datos.saldos:
        if s.costo is None:
            continue
        p = primero.setdefault(s.codigo, s)
        if s.costo != p.costo:
            datos.advertencias.append(
                f"Código {s.codigo}: cuesta {p.costo:g} en «{p.bodega}» y {s.costo:g} en "
                f"«{s.bodega}»; se usa {p.costo:g} (el costo es uno por producto)."
            )


# --- Qué sobrescribiría (para confirmar antes de importar) ----------------------------


@dataclass
class Cambios:
    """Datos que ya existen en la base y que la importación reemplazaría."""

    saldos: list[tuple[str, str, float, float]] = field(default_factory=list)
    #        (código, bodega, saldo actual, saldo del libro)
    nombres: list[tuple[str, str, str]] = field(default_factory=list)
    #        (código, nombre actual, nombre del libro)
    costos: list[tuple[str, float, float]] = field(default_factory=list)
    #        (código, costo actual, costo del libro)
    movimientos: int = 0  # movimientos en REGISTRO (siguen contando)

    @property
    def sobrescribe(self) -> bool:
        return bool(self.saldos or self.nombres or self.costos)

    def texto(self) -> str:
        """Mensaje para confirmar; vacío si no se sobrescribe nada."""
        if not self.sobrescribe:
            return ""
        lineas = ["La importación va a reemplazar datos que ya existen:"]
        if self.saldos:
            lineas.append(f"  • {_cuantos(len(self.saldos), 'saldo inicial', 'saldos iniciales')}:")
            lineas.extend(
                f"      {c} en {b}: {a:,.10g} → {n:,.10g}" for c, b, a, n in self.saldos[:5]
            )
        if self.nombres:
            lineas.append(f"  • {_cuantos(len(self.nombres), 'nombre de producto', 'nombres de producto')}:")
            lineas.extend(f"      {c}: «{a}» → «{n}»" for c, a, n in self.nombres[:3])
        if self.costos:
            lineas.append(f"  • {_cuantos(len(self.costos), 'costo', 'costos')}:")
            lineas.extend(f"      {c}: {a:,.10g} → {n:,.10g}" for c, a, n in self.costos[:3])
        if self.saldos and self.movimientos:
            lineas += [
                "",
                f"⚠ Hay {_cuantos(self.movimientos, 'movimiento', 'movimientos')} en REGISTRO "
                "y seguirán sumándose a "
                "los nuevos saldos iniciales. Si el libro es un conteo nuevo (que ya "
                "incluye esos movimientos), se contarían dos veces: en ese caso, cierre "
                "antes el mes en «Inventario Mes».",
            ]
        lineas += ["", "¿Importar de todas formas?"]
        return "\n".join(lineas)


def _cuantos(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def cambios(conn: sqlite3.Connection, datos: DatosExcel) -> Cambios:
    """Compara el libro con la base, sin escribir nada."""
    c = Cambios()
    saldos = {(f["codigo"], f["bodega"]): f["saldo_inicial"]
              for f in conn.execute("SELECT codigo, bodega, saldo_inicial FROM existencias")}
    for s in datos.con_saldo:
        actual = saldos.get((s.codigo, s.bodega))
        if actual is not None and actual != s.saldo_inicial:
            c.saldos.append((s.codigo, s.bodega, actual, s.saldo_inicial))
    nombres = {f["codigo"]: f["producto"]
               for f in conn.execute("SELECT codigo, producto FROM productos")}
    for codigo, nombre in {s.codigo: s.producto for s in reversed(datos.saldos)}.items():
        if codigo in nombres and nombres[codigo] != nombre:
            c.nombres.append((codigo, nombres[codigo], nombre))
    costos = {f["codigo"]: f["costo"]
              for f in conn.execute("SELECT codigo, costo FROM costos")}
    for codigo, costo in datos.costos.items():
        if codigo in costos and costos[codigo] != costo:
            c.costos.append((codigo, costos[codigo], costo))
    c.nombres.sort()
    c.costos.sort()
    c.movimientos = conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0]
    return c


# --- Escritura en la base ----------------------------------------------------------


def importar(conn: sqlite3.Connection, datos: DatosExcel) -> ResultadoImportacion:
    """Guarda ``datos`` en una sola transacción (si algo falla, no se guarda nada)."""
    res = ResultadoImportacion(advertencias=list(datos.advertencias))
    nombres = {s.codigo: s.producto for s in reversed(datos.saldos)}  # el primero gana
    with conn:
        conn.executemany(
            "INSERT INTO productos (codigo, producto) VALUES (?, ?) "
            "ON CONFLICT (codigo) DO UPDATE SET producto = excluded.producto",
            sorted(nombres.items()),
        )
        conn.executemany(
            "INSERT INTO existencias (codigo, bodega, saldo_inicial) VALUES (?, ?, ?) "
            "ON CONFLICT (codigo, bodega) DO UPDATE SET saldo_inicial = excluded.saldo_inicial",
            [(s.codigo, s.bodega, s.saldo_inicial) for s in datos.con_saldo],
        )
        # Filas sin Sistema (libro de costos): el saldo no se toca; si el producto
        # aún no está en esa bodega, se agrega con 0.
        for s in datos.saldos:
            if s.saldo_inicial is None:
                cur = conn.execute(
                    "INSERT INTO existencias (codigo, bodega, saldo_inicial) VALUES (?, ?, 0) "
                    "ON CONFLICT (codigo, bodega) DO NOTHING",
                    (s.codigo, s.bodega),
                )
                res.agregados_en_cero += cur.rowcount
        conn.executemany(
            "INSERT INTO costos (codigo, costo) VALUES (?, ?) "
            "ON CONFLICT (codigo) DO UPDATE SET costo = excluded.costo",
            sorted(datos.costos.items()),
        )
    res.productos = len(nombres)
    res.saldos = len(datos.con_saldo)
    res.costos = len(datos.costos)
    res.bodegas = datos.bodegas
    return res


# --- Línea de comandos --------------------------------------------------------------


def _vista_previa(datos: DatosExcel) -> str:
    detalle = ", ".join(f"{b} ({n})" for b, n in datos.bodegas.items())
    lineas = [
        f"Productos encontrados: {len(datos.productos)}",
        f"Saldos iniciales (producto en bodega): {len(datos.con_saldo)}",
        f"Costos: {len(datos.costos)}",
        f"Bodegas: {detalle or '-'}",
    ]
    if datos.advertencias:
        lineas.append(f"Advertencias ({len(datos.advertencias)}):")
        lineas.extend(f"  - {a}" for a in datos.advertencias)
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m inventario.importar_excel",
        description="Importa saldos iniciales y/o costos (una hoja por bodega) desde Excel.",
    )
    parser.add_argument("ruta", type=Path, help="archivo .xlsx o .xlsm")
    parser.add_argument("--db", type=Path, default=config.DB_PATH, help="base SQLite")
    parser.add_argument(
        "--simular", action="store_true",
        help="solo muestra lo que se importaría, sin guardar",
    )
    parser.add_argument(
        "--si", action="store_true",
        help="no preguntar antes de reemplazar datos que ya existen",
    )
    args = parser.parse_args(argv)

    try:
        datos = leer_libro(args.ruta)
    except ErrorImportacion as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.simular:
        print(_vista_previa(datos))
        return 0

    conn = db.conectar(args.db)
    try:
        db.crear_esquema(conn)
        aviso = cambios(conn, datos).texto()
        if aviso and not args.si:
            print(aviso)
            if input("Escriba «si» para continuar: ").strip().lower() not in ("si", "sí"):
                print("Importación cancelada: no se guardó nada.")
                return 1
        resultado = importar(conn, datos)
    finally:
        conn.close()
    print(resultado.texto())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
