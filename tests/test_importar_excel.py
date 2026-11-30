"""Importación del inventario inicial: una hoja por bodega (Codigo | Nombre producto | Sistema)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl
import pytest

from inventario import db
from inventario import repositorio as repo
from inventario.importar_excel import (
    ErrorImportacion,
    importar,
    leer_libro,
    main,
)
from inventario.repositorio import Movimiento, Producto

ENCABEZADOS = ["Codigo", "Nombre producto", "Sistema"]


def crear_libro(
    ruta: Path, hojas: dict[str, list[list]], *, fila_encabezado: int = 2,
    encabezados: list[str] = ENCABEZADOS, total: bool = True,
) -> Path:
    """Libro con el formato real: filas en blanco arriba, encabezados y «Total general»."""
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        ws = libro.create_sheet(nombre)
        for _ in range(fila_encabezado - 1):
            ws.append([None, None, None])
        ws.append(encabezados)
        for f in filas:
            ws.append(f)
        if total:
            ws.append([None, None, None])
            ws.append(["Total general", None, sum(
                f[2] for f in filas if isinstance(f[2], (int, float)))])
    libro.save(ruta)
    return ruta


# --- Lectura ---------------------------------------------------------------------------


def test_cada_hoja_es_una_bodega(tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {
        "PT": [[10000, "Prueba", 4025], [20, "Otro", 5]],
        "MP": [[10000, "Prueba", 2100]],
    })
    datos = leer_libro(ruta)
    assert [(s.codigo, s.bodega, s.saldo_inicial) for s in datos.saldos] == [
        ("10000", "PT", 4025), ("20", "PT", 5), ("10000", "MP", 2100),
    ]
    assert datos.productos == ["10000", "20"]
    assert datos.bodegas == {"PT": 2, "MP": 1}
    assert datos.advertencias == []  # filas vacías y «Total general» no son avisos


def test_encabezado_en_cualquier_fila_y_columnas_en_cualquier_orden(tmp_path):
    ruta = crear_libro(
        tmp_path / "l.xlsx", {"Norte": [[5, 1, "X"]]}, fila_encabezado=6,
        encabezados=["SISTEMA", "Código", "Nombre Producto"],
    )
    # Columnas: Sistema=5, Codigo=1, Nombre="X".
    assert [(s.codigo, s.producto, s.saldo_inicial) for s in leer_libro(ruta).saldos] == [
        ("1", "X", 5)
    ]


def test_nombre_de_bodega_sin_espacios_extremos(tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {" PT ": [[1, "A", 1]]})
    assert leer_libro(ruta).saldos[0].bodega == "PT"


def test_sistema_vacio_es_cero(tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", None]]}, total=False)
    assert leer_libro(ruta).saldos[0].saldo_inicial == 0


def test_10000_prueba_se_importa(tmp_path):
    # Ya no hay fila de ejemplo que omitir: se toma todo lo que trae el libro.
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[10000, "Dummy", 10]]})
    assert leer_libro(ruta).productos == ["10000"]


def test_filas_invalidas_generan_advertencias(tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [
        ["a b", "Con espacio", 1],   # fila 3
        [2, None, 1],                # fila 4: sin nombre
        [3, "Saldo malo", "mucho"],  # fila 5
        [4.5, "Decimal", 1],         # fila 6: código no entero
        [5, "Bien", 2],
        [5, "Bien repetido", 3],     # fila 8: repetido, gana esta
    ]})
    datos = leer_libro(ruta)
    assert [(s.codigo, s.producto, s.saldo_inicial) for s in datos.saldos] == [
        ("5", "Bien repetido", 3)
    ]
    texto = "\n".join(datos.advertencias)
    assert "Hoja «PT» fila 3: código no válido: 'a b'" in texto
    assert "fila 4: producto sin nombre" in texto
    assert "fila 5: no es un número: 'mucho'" in texto
    assert "fila 6: código no válido" in texto
    assert "fila 8: código 5 repetido en la hoja" in texto
    assert len(datos.advertencias) == 5


def test_nombre_distinto_en_otra_hoja_usa_el_primero(tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {
        "PT": [[1, "Azúcar", 1]], "MP": [[1, "Azucar refinada", 2]],
    })
    datos = leer_libro(ruta)
    assert {s.producto for s in datos.saldos} == {"Azúcar"}
    assert "se llama «Azúcar» en «PT» y «Azucar refinada» en «MP»" in datos.advertencias[0]


def test_hoja_sin_columnas_es_advertencia(tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 1]]})
    libro = openpyxl.load_workbook(ruta)
    libro.create_sheet("Notas")["A1"] = "Conteo del 20/11"
    libro.create_sheet("Vacía")  # vacía del todo: ni se menciona
    libro.save(ruta)
    datos = leer_libro(ruta)
    assert datos.bodegas == {"PT": 1}
    assert datos.advertencias == [
        "Hoja «Notas»: no tiene las columnas «Codigo», «Nombre producto» y «Sistema» o "
        "«Costo»; se omitió."
    ]


def test_ninguna_hoja_con_formato_es_error(tmp_path):
    ruta = tmp_path / "otro.xlsx"
    libro = openpyxl.Workbook()
    libro.active.append(["CODIGO", "PRODUCTO", "SALDO", "BODEGA"][:2])
    libro.save(ruta)
    with pytest.raises(ErrorImportacion, match="Ninguna hoja tiene las columnas"):
        leer_libro(ruta)


def test_archivo_inexistente_o_invalido(tmp_path):
    with pytest.raises(ErrorImportacion, match="No se encontró"):
        leer_libro(tmp_path / "no.xlsx")
    malo = tmp_path / "malo.xlsx"
    malo.write_text("no es un excel")
    with pytest.raises(ErrorImportacion, match="No se pudo abrir"):
        leer_libro(malo)


# --- Guardado --------------------------------------------------------------------------


def test_importar_crea_productos_y_saldos_por_bodega(conn, tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {
        "PT": [[10000, "Prueba", 4025]], "MP": [[10000, "Prueba", 2100]],
    })
    res = importar(conn, leer_libro(ruta))
    assert (res.productos, res.saldos, res.bodegas) == (1, 2, {"PT": 1, "MP": 1})
    assert [(f.codigo, f.bodega, f.disponible) for f in repo.leer_resumen(conn)] == [
        ("10000", "MP", 2100), ("10000", "PT", 4025),
    ]
    assert "Costos cargados: 0" in res.texto()  # el libro no trae Costo
    assert "Los movimientos no se modificaron." in res.texto()


def test_importar_dos_veces_no_duplica_y_actualiza_saldo(conn, tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 5]]})
    importar(conn, leer_libro(ruta))
    ruta = crear_libro(tmp_path / "l2.xlsx", {"PT": [[1, "A nuevo", 8]]})
    importar(conn, leer_libro(ruta))
    assert repo.listar_productos(conn) == [Producto("1", "A nuevo", 8, "PT")]


def test_importar_no_toca_costos_movimientos_ni_otras_bodegas(conn, tmp_path):
    repo.crear_producto(conn, Producto(1, "A", 10, "PT", costo=3))
    repo.crear_producto(conn, Producto(1, "A", 7, "Norte"))
    repo.crear_producto(conn, Producto(2, "B", 1, "Sur"))
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 1), 1, salida=2, bodega="PT"))
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 50]]})
    importar(conn, leer_libro(ruta))
    assert repo.obtener_costo(conn, 1) == 3
    assert repo.contar_movimientos(conn) == 1
    assert [(p.codigo, p.bodega, p.saldo_inicial) for p in repo.listar_productos(conn)] == [
        ("1", "Norte", 7), ("1", "PT", 50), ("2", "Sur", 1),
    ]
    pt = repo.leer_resumen(conn, "PT")[0]
    assert pt.disponible == 48  # nuevo saldo inicial 50 − salida 2 que ya existía


def test_importacion_es_atomica(conn, tmp_path, monkeypatch):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 5], [2, "B", 6]]})
    datos = leer_libro(ruta)
    datos.saldos.append(type(datos.saldos[0])(3, "C", "   ", 1))  # bodega en blanco: CHECK
    with pytest.raises(Exception):
        importar(conn, datos)
    assert repo.listar_productos(conn) == []


# --- Línea de comandos -----------------------------------------------------------------


def test_cli_simular_no_escribe(tmp_path, capsys):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 5]]})
    base = tmp_path / "x.db"
    assert main([str(ruta), "--simular", "--db", str(base)]) == 0
    assert "Productos encontrados: 1" in capsys.readouterr().out
    assert not base.exists()


def test_cli_importa(tmp_path, capsys):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 5]], "MP": [[1, "A", 2]]})
    base = tmp_path / "x.db"
    assert main([str(ruta), "--db", str(base)]) == 0
    assert "Saldos iniciales cargados: 2" in capsys.readouterr().out
    conn = db.conectar(base)
    assert repo.bodegas_de(conn, 1) == ["MP", "PT"]
    conn.close()


def test_el_libro_viejo_no_se_toma_por_bodegas(tmp_path):
    # Columnas del formato viejo (CODIGO, PRODUCTO, SALDO): no deben confundirse con el nuevo.
    ruta = tmp_path / "viejo.xlsx"
    libro = openpyxl.Workbook()
    ws = libro.active
    ws.title = "Productos"
    ws.append(["CODIGO", "PRODUCTO", "SALDO", "BODEGA"])
    ws.append([10000, "Dummy", 10, "Sur"])
    libro.save(ruta)
    with pytest.raises(ErrorImportacion, match="Ninguna hoja tiene las columnas"):
        leer_libro(ruta)



# --- Columna Costo (libro de costos, o junto a Sistema) ----------------------------------

COSTOS = ["Codigo", "Nombre producto", "Costo"]
AMBAS = ["Codigo", "Nombre producto", "Sistema", "Costo"]


def test_libro_solo_con_costo(conn, tmp_path):
    repo.crear_producto(conn, Producto(1, "A", 40, "PT", costo=2))
    ruta = crear_libro(tmp_path / "c.xlsx", {
        "PT": [[1, "A", 3.5], [2, "B nuevo", 7]],
        "MP": [[1, "A", 3.5]],
    }, encabezados=COSTOS)
    datos = leer_libro(ruta)
    assert datos.costos == {"1": 3.5, "2": 7}
    assert datos.con_saldo == []  # sin Sistema: ningún saldo
    res = importar(conn, datos)
    assert (res.saldos, res.costos, res.agregados_en_cero) == (0, 2, 2)
    assert "Agregados a una bodega con saldo 0" in res.texto()
    assert repo.obtener_costo(conn, 1) == 3.5 and repo.obtener_costo(conn, 2) == 7
    # El saldo de PT no cambia; 1 en MP y 2 en PT se agregan con 0.
    assert [(p.codigo, p.bodega, p.saldo_inicial) for p in repo.listar_productos(conn)] == [
        ("1", "MP", 0), ("1", "PT", 40), ("2", "PT", 0),
    ]


def test_costo_junto_a_sistema(conn, tmp_path):
    ruta = crear_libro(tmp_path / "a.xlsx", {"PT": [[1, "A", 10, 2.25]]},
                       encabezados=AMBAS, total=False)
    res = importar(conn, leer_libro(ruta))
    assert (res.saldos, res.costos) == (1, 1)
    assert repo.listar_productos(conn) == [Producto("1", "A", 10, "PT", 2.25)]


def test_costo_antes_de_sistema(conn, tmp_path):
    ruta = crear_libro(tmp_path / "a.xlsx", {"PT": [[1, "A", 2.25, 10]]},
                       encabezados=["Codigo", "Nombre producto", "Costo", "Sistema"],
                       total=False)
    assert repo.listar_productos(conn) == []
    importar(conn, leer_libro(ruta))
    assert repo.listar_productos(conn) == [Producto("1", "A", 10, "PT", 2.25)]


def test_el_orden_de_los_dos_libros_da_igual(tmp_path):
    saldos = crear_libro(tmp_path / "s.xlsx", {"PT": [[1, "A", 10]], "MP": [[1, "A", 4]]})
    costos = crear_libro(tmp_path / "c.xlsx", {"PT": [[1, "A", 3]], "MP": [[1, "A", 3]]},
                         encabezados=COSTOS)
    finales = []
    for orden in ((saldos, costos), (costos, saldos)):
        conn = db.conectar(":memory:")
        db.crear_esquema(conn)
        for ruta in orden:
            importar(conn, leer_libro(ruta))
        finales.append(repo.listar_productos(conn))
        conn.close()
    assert finales[0] == finales[1] == [Producto("1", "A", 4, "MP", 3),
                                       Producto("1", "A", 10, "PT", 3)]


def test_costo_vacio_no_cambia_el_costo(conn, tmp_path):
    repo.crear_producto(conn, Producto(1, "A", 0, "PT", costo=9))
    ruta = crear_libro(tmp_path / "a.xlsx", {"PT": [[1, "A", 5, None]]},
                       encabezados=AMBAS, total=False)
    datos = leer_libro(ruta)
    assert datos.costos == {} and datos.advertencias == []
    importar(conn, datos)
    assert repo.obtener_costo(conn, 1) == 9
    assert repo.obtener_producto(conn, 1).saldo_inicial == 5


def test_costos_invalidos_son_advertencias(tmp_path):
    ruta = crear_libro(tmp_path / "a.xlsx", {"PT": [
        [1, "A", "caro"],  # fila 3
        [2, "B", -5],      # fila 4
        [3, "C", 1.5],
    ]}, encabezados=COSTOS, total=False)
    datos = leer_libro(ruta)
    assert datos.costos == {"3": 1.5}
    texto = "\n".join(datos.advertencias)
    assert "Hoja «PT» fila 3: costo no numérico: 'caro'; fila omitida." in texto
    assert "Hoja «PT» fila 4: costo negativo: -5; fila omitida." in texto


def test_costos_distintos_entre_hojas_usa_el_primero(tmp_path):
    ruta = crear_libro(tmp_path / "a.xlsx", {"PT": [[1, "A", 3]], "MP": [[1, "A", 4]]},
                       encabezados=COSTOS, total=False)
    datos = leer_libro(ruta)
    assert datos.costos == {"1": 3}
    assert datos.advertencias == [
        "Código 1: cuesta 3 en «PT» y 4 en «MP»; se usa 3 (el costo es uno por producto)."
    ]


def test_hoja_sin_sistema_ni_costo_se_omite(tmp_path):
    ruta = crear_libro(tmp_path / "a.xlsx", {"PT": [[1, "A", 3]]})
    libro = openpyxl.load_workbook(ruta)
    ws = libro.create_sheet("MP")
    ws.append(["Codigo", "Nombre producto", "Cantidad"])
    ws.append([1, "A", 2])
    libro.save(ruta)
    datos = leer_libro(ruta)
    assert datos.bodegas == {"PT": 1}
    assert "Hoja «MP»: no tiene las columnas" in datos.advertencias[0]


# --- Confirmación antes de reemplazar datos existentes -------------------------------

from inventario.importar_excel import cambios  # noqa: E402


def test_cambios_primera_importacion_no_sobrescribe(conn, tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 5]]})
    assert not cambios(conn, leer_libro(ruta)).sobrescribe


def test_cambios_reimportar_igual_no_sobrescribe(conn, tmp_path):
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A", 5]]})
    importar(conn, leer_libro(ruta))
    assert not cambios(conn, leer_libro(ruta)).sobrescribe  # mismos valores


def test_cambios_detecta_saldos_nombres_y_costos(conn, tmp_path):
    repo.crear_producto(conn, Producto(1, "A", 5, "PT", costo=2))
    repo.crear_producto(conn, Producto(2, "B", 1, "PT"))
    repo.crear_movimiento(conn, Movimiento(dt.date(2026, 11, 1), 1, entrada=3, bodega="PT"))
    ruta = crear_libro(tmp_path / "l.xlsx", {"PT": [[1, "A nuevo", 8, 2.5], [2, "B", 1, None],
                                                    [3, "C", 4, 1]]},
                       encabezados=["Codigo", "Nombre producto", "Sistema", "Costo"],
                       total=False)
    c = cambios(conn, leer_libro(ruta))
    assert c.saldos == [("1", "PT", 5, 8)]       # 2 igual, 3 nuevo: no cuentan
    assert c.nombres == [("1", "A", "A nuevo")]
    assert c.costos == [("1", 2, 2.5)]           # 3 es nuevo: no cuenta
    texto = c.texto()
    assert "1 saldo inicial:" in texto and "1 en PT: 5 → 8" in texto
    assert "«A» → «A nuevo»" in texto
    assert "Hay 1 movimiento en REGISTRO" in texto and "se contarían dos veces" in texto


def test_cli_pide_confirmacion(tmp_path, capsys, monkeypatch):
    base = tmp_path / "x.db"
    main([str(crear_libro(tmp_path / "a.xlsx", {"PT": [[1, "A", 5]]})), "--db", str(base)])
    otro = crear_libro(tmp_path / "b.xlsx", {"PT": [[1, "A", 9]]})
    monkeypatch.setattr("builtins.input", lambda _t: "no")
    assert main([str(otro), "--db", str(base)]) == 1
    assert "Importación cancelada" in capsys.readouterr().out
    conn = db.conectar(base)
    assert repo.obtener_producto(conn, 1).saldo_inicial == 5
    conn.close()
    assert main([str(otro), "--db", str(base), "--si"]) == 0
    conn = db.conectar(base)
    assert repo.obtener_producto(conn, 1).saldo_inicial == 9
    conn.close()


# --- Libros de ejemplo (carpeta ejemplos/, para el README) -----------------------------


def test_libros_de_ejemplo_se_importan_sin_avisos(conn, tmp_path):
    from inventario import demo

    saldos, costos = demo.crear_ejemplos(tmp_path)
    datos = leer_libro(saldos)
    assert datos.advertencias == []
    assert datos.bodegas == {"Bodega Norte": 3, "Bodega Sur": 2}
    assert datos.productos == ["1001", "1002", "PT-001", "2001"]
    importar(conn, datos)
    datos_costos = leer_libro(costos)
    assert datos_costos.advertencias == [] and datos_costos.con_saldo == []
    assert len(datos_costos.costos) == 4
    importar(conn, datos_costos)
    assert repo.obtener_costo(conn, "PT-001") == 58000
    assert repo.bodegas_de(conn, "1001") == ["Bodega Norte", "Bodega Sur"]


def test_ejemplos_del_repositorio_estan_al_dia(tmp_path):
    """Los archivos de ejemplos/ deben coincidir con lo que genera el código."""
    from inventario import config, demo

    carpeta = config.RAIZ_PROYECTO / "ejemplos"
    if not carpeta.exists():
        pytest.skip("aún no se generaron los ejemplos")
    for nuevo, guardado in zip(demo.crear_ejemplos(tmp_path),
                               (carpeta / "ejemplo_saldos.xlsx", carpeta / "ejemplo_costos.xlsx")):
        a, b = leer_libro(nuevo), leer_libro(guardado)
        assert (a.saldos, a.advertencias) == (b.saldos, b.advertencias), guardado.name
