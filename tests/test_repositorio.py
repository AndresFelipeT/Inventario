"""CRUD del repositorio, exportación y formatos de tabla."""

from __future__ import annotations

import csv
import datetime as dt

import openpyxl
import pytest

from inventario import exportar
from inventario import repositorio as repo
from inventario.repositorio import ErrorDatos, Movimiento, Producto
from inventario.servicios import formato_cantidad, formato_costo

HOY = dt.date(2026, 11, 25)


# --- Productos ----------------------------------------------------------------------


def test_crear_y_listar_productos(conn):
    repo.crear_producto(conn, Producto(2, "  Tuercas ", 5, "  Sur "))
    repo.crear_producto(conn, Producto(1, "Tornillos", 0, ""))
    assert repo.listar_productos(conn) == [
        Producto("1", "Tornillos", 0, "Sin bodega"),  # bodega vacía → «Sin bodega»
        Producto("2", "Tuercas", 5, "Sur"),
    ]


@pytest.mark.parametrize(
    ("producto", "mensaje"),
    [
        (Producto("A B", "A"), "sin espacios"),
        (Producto("X*", "A"), "solo puede tener letras"),
        (Producto("", "A"), "Escriba el código"),
        (Producto(1, "   "), "obligatorio"),
    ],
)
def test_crear_producto_invalido(conn, producto, mensaje):
    with pytest.raises(ErrorDatos, match=mensaje):
        repo.crear_producto(conn, producto)


def test_crear_producto_duplicado(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    with pytest.raises(ErrorDatos, match="El producto 1 ya está en la bodega «Sin bodega»"):
        repo.crear_producto(conn, Producto(1, "B"))


def test_actualizar_producto(conn):
    repo.crear_producto(conn, Producto(1, "A", 1, "Norte"))
    repo.actualizar_producto(conn, 1, Producto(1, "A nuevo", 7, "Norte"))
    assert repo.obtener_producto(conn, 1) == Producto("1", "A nuevo", 7, "Norte")


def test_cambiar_codigo_arrastra_costo_y_movimientos(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    repo.guardar_costo(conn, 1, 10)
    repo.crear_movimiento(conn, Movimiento(HOY, 1, entrada=4))
    repo.actualizar_producto(conn, 1, Producto(50, "A"))
    assert repo.obtener_producto(conn, 1) is None
    assert repo.obtener_costo(conn, 50) == 10
    assert [m.codigo for m in repo.listar_movimientos(conn)] == ["50"]


def test_cambiar_codigo_a_uno_existente(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    repo.crear_producto(conn, Producto(2, "B"))
    with pytest.raises(ErrorDatos, match="Ya existe"):
        repo.actualizar_producto(conn, 1, Producto(2, "A"))


def test_actualizar_producto_inexistente(conn):
    with pytest.raises(ErrorDatos, match="No existe"):
        repo.actualizar_producto(conn, 9, Producto(9, "X"))


def test_borrar_producto_con_movimientos_mensaje_claro(conn):
    repo.crear_producto(conn, Producto(1, "Tornillos"))
    repo.crear_movimiento(conn, Movimiento(HOY, 1, entrada=1))
    repo.crear_movimiento(conn, Movimiento(HOY, 1, salida=1))
    with pytest.raises(ErrorDatos) as exc:
        repo.borrar_producto(conn, 1)
    assert "«Tornillos»" in str(exc.value)
    assert "2 movimientos registrados" in str(exc.value)
    assert repo.obtener_producto(conn, 1) is not None


def test_borrar_producto_sin_movimientos_borra_costo(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    repo.guardar_costo(conn, 1, 3)
    repo.borrar_producto(conn, 1)
    assert repo.listar_productos(conn) == [] and repo.obtener_costo(conn, 1) is None


# --- Costos ---------------------------------------------------------------------------


def test_producto_con_costo(conn):
    repo.crear_producto(conn, Producto(1, "A", bodega="Norte", costo=2.5))
    repo.crear_producto(conn, Producto(2, "B"))  # sin costo
    assert [(p.codigo, p.costo) for p in repo.listar_productos(conn)] == [("1", 2.5), ("2", None)]
    # El costo sigue en su propia tabla, como tCostos.
    assert [tuple(f) for f in conn.execute("SELECT codigo, costo FROM costos")] == [("1", 2.5)]

    repo.actualizar_producto(conn, 2, Producto(2, "B", costo=0))
    assert repo.obtener_producto(conn, 2).costo == 0
    repo.actualizar_producto(conn, 1, Producto(1, "A", costo=3))
    assert repo.obtener_producto(conn, 1).costo == 3
    # costo=None no toca el costo guardado.
    repo.actualizar_producto(conn, 1, Producto(1, "A renombrado"))
    assert repo.obtener_producto(conn, 1).costo == 3
    assert repo.leer_resumen(conn)[0].costo_unitario == 3


def test_producto_con_costo_negativo_no_guarda_nada(conn):
    with pytest.raises(ErrorDatos, match="negativo"):
        repo.crear_producto(conn, Producto(1, "A", costo=-1))
    assert repo.listar_productos(conn) == []


def test_cambiar_codigo_y_costo_a_la_vez(conn):
    repo.crear_producto(conn, Producto(1, "A", costo=5))
    repo.actualizar_producto(conn, 1, Producto(9, "A", costo=7))
    assert repo.obtener_costo(conn, 1) is None and repo.obtener_costo(conn, 9) == 7


def test_guardar_y_borrar_costo(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    repo.guardar_costo(conn, 1, 4)
    assert repo.obtener_costo(conn, 1) == 4
    repo.borrar_costo(conn, 1)
    assert repo.obtener_costo(conn, 1) is None


def test_costo_invalido(conn):
    with pytest.raises(ErrorDatos, match="No existe"):
        repo.guardar_costo(conn, 1, 5)
    repo.crear_producto(conn, Producto(1, "A"))
    with pytest.raises(ErrorDatos, match="negativo"):
        repo.guardar_costo(conn, 1, -1)


# --- Movimientos ------------------------------------------------------------------------


def test_movimientos_crud(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    viejo = repo.crear_movimiento(conn, Movimiento(dt.date(2026, 1, 1), 1, entrada=5))
    nuevo = repo.crear_movimiento(
        conn, Movimiento(HOY, 1, salida=2, observaciones="  venta  ")
    )
    lista = repo.listar_movimientos(conn)
    assert [m.id for m in lista] == [nuevo, viejo]  # más reciente primero
    assert lista[0].producto == "A" and lista[0].observaciones == "venta"

    repo.actualizar_movimiento(conn, Movimiento(HOY, 1, entrada=9, id=viejo))
    assert next(m for m in repo.listar_movimientos(conn) if m.id == viejo).entrada == 9

    repo.borrar_movimiento(conn, nuevo)
    assert repo.contar_movimientos(conn) == 1


@pytest.mark.parametrize(
    ("mov", "mensaje"),
    [
        (Movimiento(HOY, 1), "mayor que 0"),
        (Movimiento(HOY, 1, entrada=-1, salida=3), "negativas"),
        (Movimiento(HOY, 99, entrada=1), "No existe un producto con el código 99"),
    ],
)
def test_movimiento_invalido(conn, mov, mensaje):
    repo.crear_producto(conn, Producto(1, "A"))
    with pytest.raises(ErrorDatos, match=mensaje):
        repo.crear_movimiento(conn, mov)


def test_actualizar_movimiento_inexistente(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    with pytest.raises(ErrorDatos, match="ya no existe"):
        repo.actualizar_movimiento(conn, Movimiento(HOY, 1, entrada=1, id=123))


# --- Exportación ---------------------------------------------------------------------------


@pytest.fixture
def filas(conn, agregar):
    agregar(1, "Tornillo ñandú", saldo=10, bodega="Norte", costo=2.5)
    agregar(2, "B", saldo=0, movs=[(0, 4)])
    return repo.leer_resumen(conn)


def test_exportar_csv(filas, tmp_path):
    ruta = tmp_path / "r.csv"
    exportar.exportar_csv(filas, ruta)
    assert ruta.read_bytes().startswith(b"\xef\xbb\xbf")  # BOM para Excel
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        lineas = list(csv.reader(f, delimiter=";"))
    assert lineas[0] == exportar.ENCABEZADOS
    assert lineas[1][:2] == ["1", "Tornillo ñandú"]
    assert lineas[2][4] == "-4.0"


def test_exportar_excel(filas, tmp_path):
    ruta = tmp_path / "r.xlsx"
    exportar.exportar_excel(filas, ruta)
    hoja = openpyxl.load_workbook(ruta).active
    assert "tResumen" in hoja.tables
    assert [c.value for c in hoja[1]] == exportar.ENCABEZADOS
    assert hoja["G2"].value == 25
    assert hoja["A5"].value == "Total Unidades" and hoja["B5"].value == 6
    assert hoja["B7"].value == 1  # productos negativos


def test_exportar_excel_vacio(tmp_path):
    ruta = tmp_path / "v.xlsx"
    exportar.exportar_excel([], ruta)
    assert openpyxl.load_workbook(ruta).active["A1"].value == "CODIGO"


# --- Formatos de tabla ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(1234, "1,234"), (12.5, "12.5"), (1234.567, "1,234.57"), (-0.25, "-0.25"),
     (3.0, "3"), (2.005, "2.01"), (None, "-")],
)
def test_formato_cantidad(valor, esperado):
    assert formato_cantidad(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(2.5, "$2.50"), (12500, "$12,500.00"), (-3, "-$3.00"), (0, "$0.00"), (None, "-")],
)
def test_formato_costo(valor, esperado):
    assert formato_costo(valor) == esperado


def test_formatos_aceptan_numeros_de_numpy():
    # Por robustez: los formatos aceptan también números de numpy.
    np = pytest.importorskip("numpy")  # numpy no es dependencia de la app

    assert formato_cantidad(np.float64(1500.0)) == "1,500"
    assert formato_costo(np.float64(2.5)) == "$2.50"


# --- Un producto en varias bodegas ---------------------------------------------------


@pytest.fixture
def en_dos(conn):
    repo.crear_producto(conn, Producto(1, "Tornillo", 10, "Norte", costo=5))
    repo.crear_producto(conn, Producto(1, "Tornillo", 3, "Sur"))
    return conn


def test_mismo_codigo_en_varias_bodegas(en_dos):
    assert [(p.bodega, p.saldo_inicial, p.costo) for p in repo.listar_productos(en_dos)] == [
        ("Norte", 10, 5), ("Sur", 3, 5),  # el costo es del producto: igual en ambas
    ]
    assert repo.bodegas_de(en_dos, 1) == ["Norte", "Sur"]
    assert repo.obtener_producto(en_dos, 1, "Sur").saldo_inicial == 3


def test_agregar_a_otra_bodega_actualiza_nombre_y_costo(en_dos):
    repo.crear_producto(en_dos, Producto(1, "Tornillo 1/4", 0, "Este", costo=7))
    assert {p.producto for p in repo.listar_productos(en_dos)} == {"Tornillo 1/4"}
    assert repo.obtener_costo(en_dos, 1) == 7


def test_movimiento_necesita_bodega_si_hay_varias(en_dos):
    with pytest.raises(ErrorDatos, match="varias bodegas .*Norte, Sur"):
        repo.crear_movimiento(en_dos, Movimiento(HOY, 1, entrada=1))
    with pytest.raises(ErrorDatos, match="no está en la bodega «Este»"):
        repo.crear_movimiento(en_dos, Movimiento(HOY, 1, entrada=1, bodega="Este"))
    repo.crear_movimiento(en_dos, Movimiento(HOY, 1, salida=4, bodega="Sur"))
    sur = repo.leer_resumen(en_dos, "Sur")[0]
    norte = repo.leer_resumen(en_dos, "Norte")[0]
    assert (sur.disponible, norte.disponible) == (-1, 10)
    assert repo.listar_movimientos(en_dos)[0].bodega == "Sur"


def test_movimiento_sin_bodega_usa_la_unica(conn):
    repo.crear_producto(conn, Producto(1, "A", 0, "Norte"))
    repo.crear_movimiento(conn, Movimiento(HOY, 1, entrada=2))
    assert repo.listar_movimientos(conn)[0].bodega == "Norte"


def test_borrar_de_una_bodega_conserva_las_demas(en_dos):
    repo.borrar_producto(en_dos, 1, "Sur")
    assert repo.bodegas_de(en_dos, 1) == ["Norte"]
    assert repo.obtener_costo(en_dos, 1) == 5  # el producto sigue: su costo también
    repo.borrar_producto(en_dos, 1, "Norte")  # última bodega: fuera producto y costo
    assert repo.nombre_producto(en_dos, 1) is None
    assert repo.obtener_costo(en_dos, 1) is None


def test_borrar_rechazado_solo_por_movimientos_de_esa_bodega(en_dos):
    repo.crear_movimiento(en_dos, Movimiento(HOY, 1, entrada=1, bodega="Norte"))
    with pytest.raises(ErrorDatos, match="de la bodega «Norte»: tiene 1 movimiento"):
        repo.borrar_producto(en_dos, 1, "Norte")
    repo.borrar_producto(en_dos, 1, "Sur")  # Sur no tiene movimientos: se puede


def test_borrar_sin_bodega_con_varias_pide_indicarla(en_dos):
    with pytest.raises(ErrorDatos, match="indique en cuál"):
        repo.borrar_producto(en_dos, 1)


def test_cambiar_bodega_mueve_sus_movimientos(en_dos):
    repo.crear_movimiento(en_dos, Movimiento(HOY, 1, entrada=1, bodega="Sur"))
    repo.actualizar_producto(en_dos, 1, Producto(1, "Tornillo", 3, "Este"), "Sur")
    assert repo.bodegas_de(en_dos, 1) == ["Este", "Norte"]
    assert repo.listar_movimientos(en_dos)[0].bodega == "Este"
    with pytest.raises(ErrorDatos, match="ya está en la bodega «Norte»"):
        repo.actualizar_producto(en_dos, 1, Producto(1, "Tornillo", 3, "Norte"), "Este")


def test_cambiar_codigo_cambia_todas_sus_bodegas(en_dos):
    repo.crear_movimiento(en_dos, Movimiento(HOY, 1, entrada=1, bodega="Sur"))
    repo.actualizar_producto(en_dos, 1, Producto(9, "Tornillo", 10, "Norte"), "Norte")
    assert repo.bodegas_de(en_dos, 9) == ["Norte", "Sur"]
    assert repo.obtener_costo(en_dos, 9) == 5
    assert (repo.listar_movimientos(en_dos)[0].codigo,
            repo.listar_movimientos(en_dos)[0].bodega) == ("9", "Sur")


def test_exportar_sin_costos_omite_columnas(filas, tmp_path):
    ruta = tmp_path / "r.csv"
    exportar.exportar_csv(filas, ruta, incluir_costos=False)
    encabezado = ruta.read_text(encoding="utf-8-sig").splitlines()[0].split(";")
    assert encabezado == ["CODIGO", "PRODUCTO", "ENTRADAS_TOTALES", "SALIDAS_TOTALES",
                          "DISPONIBLE", "BODEGA"]
    xlsx = tmp_path / "r.xlsx"
    exportar.exportar_excel(filas, xlsx, incluir_costos=False)
    hoja = openpyxl.load_workbook(xlsx).active
    assert [c.value for c in hoja[1]] == encabezado
    etiquetas = [hoja.cell(f, 1).value for f in range(1, hoja.max_row + 1)]
    assert "Valor Total Inventario" not in etiquetas and "Total Unidades" in etiquetas


def test_hay_costos(conn):
    repo.crear_producto(conn, Producto(1, "A"))
    assert not repo.hay_costos(conn)
    repo.guardar_costo(conn, 1, 0)  # un costo de 0 escrito a propósito sí cuenta
    assert repo.hay_costos(conn)
