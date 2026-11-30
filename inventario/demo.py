"""Datos de demostración para probar la aplicación a mano (ver DEMO.md).

    python -m inventario.demo              # crea data/demo.db y abre la app con ella
    python -m inventario.demo --solo-crear # solo crea los archivos

Crea tres archivos en ``data/`` y NUNCA toca ``data/inventario.db``:
- ``demo.db``: base con productos pensados para cubrir cada caso (negativos, ceros,
  límites de los avisos 0 / 500 / 501 / -1, empate en el máximo, sin costo,
  «Sin bodega», decimales, nombres largos, productos en varias bodegas...).
- ``demo_importar.xlsx``: libro con el formato de inventario inicial (una hoja
  por bodega) para probar «Importar»: encabezado que no está en la fila 1, fila de
  totales, filas con errores, repetidos, un código en dos hojas, una hoja sin datos...
- ``demo_costos.xlsx``: el mismo formato con la columna «Costo» en vez de «Sistema».
Cada vez que se ejecuta, los archivos se vuelven a crear desde cero.
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import openpyxl

from inventario import config, db
from inventario import repositorio as repo
from inventario.repositorio import Movimiento, Producto

CARPETA = config.RAIZ_PROYECTO / "data"
DB_DEMO = CARPETA / "demo.db"
LIBRO_DEMO = CARPETA / "demo_importar.xlsx"
LIBRO_COSTOS = CARPETA / "demo_costos.xlsx"
# Libros de ejemplo del formato de importación (sí van en el repositorio).
CARPETA_EJEMPLOS = config.RAIZ_PROYECTO / "ejemplos"

# (bodega, código, nombre, saldo inicial, costo) — productos inventados.
PRODUCTOS_EJEMPLO: list[tuple[str, object, str, float, float]] = [
    ("Bodega Norte", 1001, "Tornillo hexagonal 1/4", 1200, 350),
    ("Bodega Norte", 1002, "Tuerca de seguridad 1/4", 300, 120.5),
    ("Bodega Norte", "PT-001", "Pintura anticorrosiva galón", 25, 58000),
    ("Bodega Sur", 1001, "Tornillo hexagonal 1/4", 300, 350),
    ("Bodega Sur", 2001, "Cinta aislante negra", 80, 4200),
]

# (código, producto, saldo inicial, bodega, costo) — el comentario es el caso que cubre.
PRODUCTOS: list[tuple[int, str, float, str | None, float | None]] = [
    (1001, "Tornillo hexagonal 1/4", 1000, "Norte", 350),        # máximo de Norte; tiene movimientos
    (1002, "Tuerca de seguridad 1/4", 300, "Norte", 120.5),      # negativo (-150): mínimo general
    (1003, "Arandela plana 1/4", 0, "Sur", 80),                  # 0 sin movimientos → aviso bajo (límite 0)
    (1004, 'Clavo de acero 2"', 50, "Sur", 80),                  # negativo (-70)
    (1005, "Broca para concreto 3/8", 800, "Centro", 12500),
    (1006, "Cinta aislante negra", 20, None, 4200),              # sin bodega → «Sin bodega»
    (1007, "Pintura anticorrosiva galón blanco mate satinado", 2000, "Centro", 58000),
    #                                                              ↑ nombre largo; empata el máximo (2600) y gana por código
    (1008, "Lija de agua 220", 450, "Norte", 900),               # stock bajo
    (1009, "Silicona transparente", 0, "Sur", None),             # SIN costo; 0 por movimientos (+10 −10)
    (1010, "Cable eléctrico No. 12 (metro)", 2600, "Centro", 2100),  # empata el máximo, pierde (código mayor)
    (1011, "Guantes de carnaza", 500, "Norte", 9800),            # exactamente 500 → SÍ aviso (límite)
    (1012, 'Brocha 2"', 501, "Sur", 6500),                       # 501 → NO aviso (límite)
    (1013, "Pegante PVC 1/4 galón", 0, "Centro", 35000.75),      # decimales (12.5) y costo con centavos
    (1014, 'Tubo PVC 1/2"', 100, "Norte", 3200),                 # -1 → aviso negativo (límite)
    (1015, "Martillo de uña 16 oz", 900, "Este", 25000),         # bodega sin avisos; se puede borrar
    # Productos de relleno: con ellos «Todas» pasa de 20 y la gráfica muestra solo los
    # 10 con más y los 10 con menos stock; cada bodega por separado se ve completa.
    # No cambian los casos de arriba (empate en 2600, mínimo -150, Este sin avisos...).
    (1016, 'Tornillo drywall 6 x 1"', 650, "Norte", 90),
    (1017, "Chazo plástico 1/4", 800, "Norte", 60),
    (1018, 'Puntilla con cabeza 1"', 1100, "Norte", 45),
    (1019, "Remache pop 1/8", 720, "Norte", 70),
    (1020, 'Abrazadera metálica 1/2"', 330, "Norte", 850),
    (1021, 'Bisagra de cobre 3"', 95, "Norte", 3500),
    (1022, "Candado de seguridad 40 mm", -30, "Norte", 28000),
    (1023, 'Cinta de teflón 1/2"', 120, "Sur", 1200),
    (1024, "Lija de madera 80", 260, "Sur", 950),
    (1025, "Masilla para madera", 450, "Sur", 9500),
    (1026, "Pegante de contacto 1/4", 75, "Sur", 18000),
    (1027, 'Disco de corte 4 1/2"', -12, "Sur", 4800),
    (1028, 'Espátula metálica 3"', 380, "Sur", 7200),
    (1029, "Cemento blanco (kg)", 1500, "Centro", 1800),
    (1030, "Yeso (kg)", 1850, "Centro", 900),
    (1031, "Arena fina (bulto)", 2200, "Centro", 6500),
    (1032, "Varilla corrugada 3/8", 980, "Centro", 21000),
    (1033, "Alambre negro (kg)", 640, "Centro", 8200),
    (1034, "Ladrillo tolete", 2450, "Centro", 850),
    (1035, "Impermeabilizante (cuñete)", 35, "Centro", 95000),
    # El mismo producto en una segunda bodega (mismo nombre y costo). Con «Todas»
    # el Dashboard los suma; los avisos se revisan en cada bodega por separado.
    (1001, "Tornillo hexagonal 1/4", 300, "Sur", 350),           # Norte 1,200 + Sur 300 = 1,500
    (1012, 'Brocha 2"', 700, "Norte", 6500),                     # Sur 501 + Norte 700 = 1,201
    (1014, 'Tubo PVC 1/2"', 250, "Centro", 3200),                # Norte -1 + Centro 250 = 249:
    #   en «Todas» ya no es negativo, pero el aviso de Norte (-1) sigue saliendo.
]

# (día de noviembre 2026, código, bodega, entrada, salida, observaciones)
MOVIMIENTOS: list[tuple[int, int, str, float, float, str | None]] = [
    (3, 1001, "Norte", 500, 0, "Compra proveedor Ferrecentro"),
    (10, 1001, "Norte", 0, 300, "Venta mostrador"),
    (5, 1002, "Norte", 0, 450, "Despacho obra calle 80"),
    (12, 1004, "Sur", 0, 120, None),
    (7, 1005, "Centro", 200, 0, "Compra"),
    (14, 1007, "Centro", 600, 0, "Ingreso de bodega principal"),
    (18, 1009, "Sur", 10, 0, None),
    (19, 1009, "Sur", 0, 10, "Devolución al proveedor"),
    (20, 1013, "Centro", 12.5, 0, "Pedido parcial"),
    (21, 1014, "Norte", 0, 101, "Error de conteo: revisar"),
]


def crear_base_demo(ruta: Path = DB_DEMO) -> None:
    """Crea la base de demostración desde cero."""
    if Path(ruta).resolve() == config.DB_PATH.resolve():
        raise ValueError("La demo no puede escribir en la base real (data/inventario.db).")
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.unlink(missing_ok=True)
    conn = db.conectar(ruta)
    try:
        db.crear_esquema(conn)
        for codigo, nombre, saldo, bodega, costo in PRODUCTOS:
            repo.crear_producto(conn, Producto(codigo, nombre, saldo, bodega, costo))
        for dia, codigo, bodega, entrada, salida, obs in MOVIMIENTOS:
            repo.crear_movimiento(
                conn, Movimiento(dt.date(2026, 11, dia), codigo, entrada, salida, obs,
                                 bodega=bodega)
            )
    finally:
        conn.close()


def _hoja(libro: openpyxl.Workbook, bodega: str, filas: list[list],
          ultima_columna: str = "Sistema") -> None:
    """Hoja con el formato de importación: título, fila vacía, encabezados."""
    ws = libro.create_sheet(bodega)
    ws["A1"] = f"Inventario — {bodega}"
    ws.append([])
    ws.append(["Codigo", "Nombre producto", ultima_columna])
    for fila in filas:
        ws.append(fila)
    for letra, ancho in (("A", 12), ("B", 34), ("C", 12)):
        ws.column_dimensions[letra].width = ancho


def crear_libro_demo(ruta: Path = LIBRO_DEMO) -> None:
    """Libro de inventario inicial (una hoja por bodega) con casos buenos y malos."""
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    _hoja(libro, "Norte", [
        [1001, "Tornillo hexagonal 1/4", 1100],             # ya existe: nuevo saldo en Norte
        [2001, "Flexómetro 5 m", 15],
        [2002, 'Nivel de burbuja 24"', None],               # Sistema vacío → 0
        ["A 12", "Código con espacio", 1],                  # aviso: código no válido
        [2003, None, 5],                                    # aviso: sin nombre
        [2001, "Flexómetro 5 metros", 18],                  # aviso: repetido, gana esta
        [None, None, None],                                 # vacía → se ignora
        ["Total general", None, 2124],                      # totales → se ignora
    ])
    _hoja(libro, "Este", [
        [2001, "Flexometro", 6],                            # mismo código en otra bodega;
        #                                                     aviso: nombre distinto
        [2004, "Martillo de goma", "veinte"],               # aviso: Sistema no numérico
        [2005, 'Llave inglesa 10"', 12],
        ["Total general", None, 18],
    ])
    notas = libro.create_sheet("Notas")                     # aviso: hoja sin las columnas
    notas["A1"] = "Conteo físico realizado el 20/11/2026"
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)


def crear_libro_costos_demo(ruta: Path = LIBRO_COSTOS) -> None:
    """Mismo formato pero con «Costo» en vez de «Sistema»: solo carga costos."""
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    _hoja(libro, "Norte", [
        [1001, "Tornillo hexagonal 1/4", 380],              # 350 → 380 (también en Sur)
        ["Total general", None, None],
    ], "Costo")
    _hoja(libro, "Sur", [
        [1009, "Silicona transparente", 5200],              # no tenía costo
        [1003, "Arandela plana 1/4", None],                 # vacío: el costo no cambia
        [1004, 'Clavo de acero 2"', "N/A"],                 # aviso: costo no numérico
    ], "Costo")
    _hoja(libro, "Este", [
        [1015, "Martillo de uña 16 oz", 26000],             # 25,000 → 26,000
        [3001, 'Taladro percutor 1/2"', 185000],            # nuevo: se agrega a Este con 0
        [1001, "Tornillo hexagonal 1/4", 390],              # aviso: otro costo; se usa 380.
        #                                                     También se agrega a Este con 0.
    ], "Costo")
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)


def crear_ejemplos(carpeta: Path = CARPETA_EJEMPLOS) -> tuple[Path, Path]:
    """Dos libros limpios que muestran el formato de «Importar» (para el README):
    ``ejemplo_saldos.xlsx`` (columna Sistema) y ``ejemplo_costos.xlsx`` (Costo).
    Cada hoja es una bodega; un mismo código puede estar en varias."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    rutas = (carpeta / "ejemplo_saldos.xlsx", carpeta / "ejemplo_costos.xlsx")
    for ruta, columna, indice in ((rutas[0], "Sistema", 3), (rutas[1], "Costo", 4)):
        libro = openpyxl.Workbook()
        libro.remove(libro.active)
        for bodega in dict.fromkeys(p[0] for p in PRODUCTOS_EJEMPLO):
            filas = [[p[1], p[2], p[indice]] for p in PRODUCTOS_EJEMPLO if p[0] == bodega]
            if columna == "Sistema":
                filas += [[None, None, None], ["Total general", None, sum(f[2] for f in filas)]]
            _hoja(libro, bodega, filas, columna)
        libro.save(ruta)
    return rutas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m inventario.demo",
                                     description="Crea datos de demostración.")
    parser.add_argument("--solo-crear", action="store_true",
                        help="crea los archivos sin abrir la aplicación")
    parser.add_argument("--ejemplos", action="store_true",
                        help="solo crea los libros de ejemplo de importación en ejemplos/")
    args = parser.parse_args(argv)
    if args.ejemplos:
        for ruta in crear_ejemplos():
            print(f"Libro de ejemplo: {ruta}")
        return 0

    crear_base_demo()
    crear_libro_demo()
    crear_libro_costos_demo()
    print(f"Base de demostración:  {DB_DEMO}")
    print(f"Libro para «Importar»: {LIBRO_DEMO}")
    print(f"Libro de costos:       {LIBRO_COSTOS}")
    print("Su base real (data/inventario.db) no se modificó. Guía de pruebas: DEMO.md")
    if args.solo_crear:
        return 0
    from inventario.main import main as abrir_app  # importa Qt solo si hace falta

    return abrir_app(["--db", str(DB_DEMO)])


if __name__ == "__main__":
    raise SystemExit(main())
