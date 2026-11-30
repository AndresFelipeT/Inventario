"""La demo produce exactamente los valores que DEMO.md dice que se verán.

Los valores esperados se calcularon a mano a partir de los datos de la demo.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from inventario import config, db, demo  # noqa: E402
from inventario import importar_excel as imp  # noqa: E402
from inventario import repositorio as repo  # noqa: E402
from inventario.main import crear_aplicacion  # noqa: E402
from inventario.ui.ventana_principal import VentanaPrincipal  # noqa: E402

# bodega: (unidades, valor, refs, con stock, % con stock, en 0, % en 0, negativo, % neg,
#          más stock, máximo, menos stock, mínimo, avisos bajos, avisos negativos)
# «Todas» combina cada producto (sus bodegas sumadas); los avisos son siempre
# (código, bodega), revisados bodega por bodega.
ESPERADO = {
    "Todas": ("25,406", "$264,765,434", "35", "29", "83% del total", "2", "6%", "4", "11%",
              "Pintura anticorrosiva galón blanco mate satinado", "2,600",
              "Tuerca de seguridad 1/4", "-150",
              [(1001, "Sur"), (1003, "Sur"), (1006, "Sin bodega"), (1008, "Norte"),
               (1009, "Sur"), (1011, "Norte"), (1013, "Centro"), (1014, "Centro"),
               (1020, "Norte"), (1021, "Norte"), (1023, "Sur"), (1024, "Sur"),
               (1025, "Sur"), (1026, "Sur"), (1028, "Sur"), (1035, "Centro")],
              [(1002, "Norte"), (1004, "Sur"), (1014, "Norte"), (1022, "Norte"),
               (1027, "Sur")]),
    "Norte": ("6,364", "$10,233,125", "13", "10", "77% del total", "0", "0%", "3", "23%",
              "Tornillo hexagonal 1/4", "1,200", "Tuerca de seguridad 1/4", "-150",
              [(1008, "Norte"), (1011, "Norte"), (1020, "Norte"), (1021, "Norte")],
              [(1002, "Norte"), (1014, "Norte"), (1022, "Norte")]),
    "Sur": ("2,004", "$12,050,300", "11", "7", "64% del total", "2", "18%", "2", "18%",
            'Brocha 2"', "501", 'Clavo de acero 2"', "-70",
            [(1001, "Sur"), (1003, "Sur"), (1009, "Sur"), (1023, "Sur"), (1024, "Sur"),
             (1025, "Sur"), (1026, "Sur"), (1028, "Sur")],
            [(1004, "Sur"), (1027, "Sur")]),
    "Centro": ("16,118", "$219,898,009", "12", "12", "100% del total", "0", "0%", "0", "0%",
               "Pintura anticorrosiva galón blanco mate satinado", "2,600",
               "Pegante PVC 1/4 galón", "12.5",
               [(1013, "Centro"), (1014, "Centro"), (1035, "Centro")], []),
    "Este": ("900", "$22,500,000", "1", "1", "100% del total", "0", "0%", "0", "0%",
             "Martillo de uña 16 oz", "900", "Martillo de uña 16 oz", "900",
             [], []),
    "Sin bodega": ("20", "$84,000", "1", "1", "100% del total", "0", "0%", "0", "0%",
                   "Cinta aislante negra", "20", "Cinta aislante negra", "20",
                   [(1006, "Sin bodega")], []),
}


@pytest.fixture
def base_demo(tmp_path):
    ruta = tmp_path / "demo.db"
    demo.crear_base_demo(ruta)
    conn = db.conectar(ruta)
    yield conn
    conn.close()


@pytest.fixture
def ventana(base_demo, monkeypatch):
    monkeypatch.setattr(config, "UMBRAL_STOCK_BAJO", 500)
    crear_aplicacion([])
    v = VentanaPrincipal(base_demo, ":memory:")
    v.dialogos = []
    v.dashboard._abrir = v.dialogos.append
    yield v
    v.close()


@pytest.mark.parametrize("bodega", list(ESPERADO))
def test_tarjetas_y_avisos_por_bodega(ventana, bodega):
    d = ventana.dashboard
    d.bodega.setCurrentText(bodega)
    (unidades, valor, refs, con, pct_con, cero, pct_cero, neg, pct_neg,
     mas, maximo, menos, minimo, bajos, negativos) = ESPERADO[bodega]
    assert d.t_unidades.valor.text() == unidades
    assert d.t_valor.valor.text() == valor
    assert d.t_referencias.valor.text() == refs
    assert (d.t_con_stock.valor.text(), d.t_con_stock.detalle.text()) == (con, pct_con)
    assert (d.t_cero.valor.text(), d.t_cero.detalle.text()) == (cero, pct_cero)
    assert (d.t_negativas.valor.text(), d.t_negativas.detalle.text()) == (neg, pct_neg)
    assert (d.t_mas.texto_completo, d.t_maximo.valor.text()) == (mas, maximo)
    assert (d.t_menos.texto_completo, d.t_minimo.valor.text()) == (menos, minimo)

    avisos_bajos, avisos_negativos = d.mostrar_avisos()
    # Los códigos de ESPERADO están escritos como números; la app los guarda como texto.
    assert [(a.codigo, a.bodega) for a in avisos_bajos] == [(str(c), b) for c, b in bajos]
    assert [(a.codigo, a.bodega) for a in avisos_negativos] == [
        (str(c), b) for c, b in negativos]


def test_bodegas_del_combo(ventana):
    combo = ventana.dashboard.bodega
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Todas", "Centro", "Este", "Norte", "Sin bodega", "Sur"
    ]


def test_resumen_y_registro(ventana):
    assert ventana.resumen.total_unidades.valor.text() == "25,406"
    assert ventana.resumen.total_valor.valor.text() == "$264,765,434"
    # RESUMEN cuenta filas producto-bodega: Tubo PVC (-1 en Norte) sí cuenta.
    assert ventana.resumen.total_negativos.valor.text() == "5"
    assert ventana.registro.proxy.rowCount() == 10
    assert ventana.productos.proxy.rowCount() == 38  # 35 productos, 3 en dos bodegas
    assert ventana.resumen.proxy.rowCount() == 38


def test_casos_de_borrado(base_demo):
    with pytest.raises(repo.ErrorDatos, match="indique en cuál"):
        repo.borrar_producto(base_demo, 1001)  # está en Norte y Sur
    with pytest.raises(repo.ErrorDatos, match="«Norte»: tiene 2 movimientos registrados"):
        repo.borrar_producto(base_demo, 1001, "Norte")
    repo.borrar_producto(base_demo, 1001, "Sur")  # Sur no tiene movimientos: se puede
    assert repo.bodegas_de(base_demo, 1001) == ["Norte"]
    repo.borrar_producto(base_demo, 1015)  # sin movimientos: se puede


def test_demo_no_toca_la_base_real():
    with pytest.raises(ValueError, match="base real"):
        demo.crear_base_demo(config.DB_PATH)


def test_libro_demo_lectura(tmp_path):
    ruta = tmp_path / "demo.xlsx"
    demo.crear_libro_demo(ruta)
    datos = imp.leer_libro(ruta)
    assert [(s.codigo, s.producto, s.bodega, s.saldo_inicial) for s in datos.saldos] == [
        ("1001", "Tornillo hexagonal 1/4", "Norte", 1100),
        ("2001", "Flexómetro 5 metros", "Norte", 18),        # el repetido gana
        ("2002", 'Nivel de burbuja 24"', "Norte", 0),        # Sistema vacío → 0
        ("2001", "Flexómetro 5 metros", "Este", 6),          # nombre del primero
        ("2005", 'Llave inglesa 10"', "Este", 12),
    ]
    assert datos.productos == ["1001", "2001", "2002", "2005"]
    assert datos.bodegas == {"Norte": 3, "Este": 2}
    texto = "\n".join(datos.advertencias)
    for esperado in ("código no válido: 'A 12'", "producto sin nombre",
                     "código 2001 repetido en la hoja", "no es un número: 'veinte'",
                     "se llama «Flexómetro 5 metros» en «Norte» y «Flexometro» en «Este»",
                     "Hoja «Notas»: no tiene las columnas"):
        assert esperado in texto
    assert len(datos.advertencias) == 6


def test_libro_demo_importar_sobre_la_demo(base_demo, tmp_path):
    ruta = tmp_path / "demo.xlsx"
    demo.crear_libro_demo(ruta)
    res = imp.importar(base_demo, imp.leer_libro(ruta))
    assert (res.productos, res.saldos) == (4, 5)
    assert repo.bodegas_de(base_demo, 2001) == ["Este", "Norte"]
    tornillo = repo.obtener_producto(base_demo, 1001, "Norte")
    assert tornillo.saldo_inicial == 1100 and tornillo.costo == 350  # costo intacto
    assert repo.obtener_producto(base_demo, 1001, "Sur").saldo_inicial == 300  # Sur intacta
    assert repo.contar_movimientos(base_demo) == 10  # movimientos intactos


def test_nombre_largo_en_tarjeta_cabe_en_dos_lineas(ventana):
    # Mostrada (fuera de pantalla), para que se aplique la fuente de la hoja de estilos.
    ventana.show()
    ventana.ir_a(3)
    tarjeta = ventana.dashboard.t_mas
    nombre = "Pintura anticorrosiva galón blanco mate satinado"
    tarjeta.resize(170, 104)  # estrecha: no cabe en dos líneas
    texto = tarjeta.valor.text()
    assert texto.count("\n") == 1 and texto.endswith("…")
    assert tarjeta.valor.toolTip() == nombre
    tarjeta.resize(900, 104)  # ancha: el nombre completo, sin ayuda emergente
    assert tarjeta.valor.text() == nombre and tarjeta.valor.toolTip() == ""


@pytest.mark.parametrize("bodega, recortada, barras", [
    ("Todas", True, 20), ("Norte", False, 13), ("Sur", False, 11), ("Centro", False, 12),
])
def test_grafica_recorta_solo_con_mas_de_20(ventana, bodega, recortada, barras):
    d = ventana.dashboard
    d.bodega.setCurrentText(bodega)
    assert d.grafica.recortada is recortada and len(d.grafica.barras) == barras
    if recortada:  # los negativos quedan entre «los 10 con menos»
        assert [b.fila.codigo for b in d.grafica.barras[-3:]] == ["1022", "1004", "1002"]  # -30, -70, -150
        assert "De 35 productos" in d.nota_grafica.text()


def test_libro_costos_demo(base_demo, tmp_path):
    ruta = tmp_path / "costos.xlsx"
    demo.crear_libro_costos_demo(ruta)
    datos = imp.leer_libro(ruta)
    assert datos.costos == {"1001": 380, "1009": 5200, "1015": 26000, "3001": 185000}
    assert datos.con_saldo == []
    assert len(datos.advertencias) == 2  # «N/A» y 1001 con otro costo en Este
    res = imp.importar(base_demo, datos)
    assert (res.productos, res.saldos, res.costos, res.agregados_en_cero) == (5, 0, 4, 2)
    assert repo.obtener_costo(base_demo, 1001) == 380  # en todas sus bodegas
    assert repo.obtener_costo(base_demo, 1003) == 80   # celda vacía: sin cambio
    assert repo.obtener_costo(base_demo, 1004) == 80   # fila con aviso: sin cambio
    assert repo.obtener_producto(base_demo, 1001, "Norte").saldo_inicial == 1000  # intacto
    assert repo.bodegas_de(base_demo, 1001) == ["Este", "Norte", "Sur"]
    assert repo.obtener_producto(base_demo, 3001, "Este").saldo_inicial == 0
