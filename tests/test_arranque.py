"""Arranque y Dashboard rápidos: sin matplotlib, y openpyxl solo cuando hace falta."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time

import pytest

from inventario import config

SCRIPT = textwrap.dedent("""
    import sys
    from inventario import db
    from inventario.main import crear_aplicacion
    from inventario.ui.ventana_principal import VentanaPrincipal

    app = crear_aplicacion([])
    conn = db.conectar(":memory:")
    db.crear_esquema(conn)
    v = VentanaPrincipal(conn, ":memory:")
    v.show()
    app.processEvents()
    print("al_arrancar", "matplotlib" in sys.modules, "openpyxl" in sys.modules)
    v.ir_a(3)  # DASHBOARD: la gráfica es de Qt, no necesita matplotlib
    app.processEvents()
    print("en_dashboard", "matplotlib" in sys.modules)
""")


def test_arranque_sin_librerias_lentas():
    entorno = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    salida = subprocess.run(
        [sys.executable, "-c", SCRIPT], cwd=config.RAIZ_PROYECTO, env=entorno,
        capture_output=True, text=True, timeout=300, check=True,
    ).stdout.split("\n")
    assert "al_arrancar False False" in salida
    assert "en_dashboard False" in salida


def _ventana_con_productos(n: int):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from inventario import db
    from inventario import repositorio as repo
    from inventario.main import crear_aplicacion
    from inventario.repositorio import Producto
    from inventario.ui.ventana_principal import VentanaPrincipal

    crear_aplicacion([])
    conn = db.conectar(":memory:")
    db.crear_esquema(conn)
    for i in range(n):
        repo.crear_producto(conn, Producto(1000 + i, f"Producto {i}", i, "Norte", 10))
    v = VentanaPrincipal(conn, ":memory:")
    v.show()
    return v, conn


def test_logo_desde_archivo_junto_al_programa(tmp_path, monkeypatch):
    from PySide6.QtGui import QColor, QImage

    from inventario import config

    imagen = QImage(120, 60, QImage.Format.Format_RGB32)
    imagen.fill(QColor("green"))
    imagen.save(str(tmp_path / "logo.png"))
    monkeypatch.setattr(config, "RAIZ_PROYECTO", tmp_path)
    assert config.buscar_logo() == tmp_path / "logo.png"
    v, _ = _ventana_con_productos(0)
    assert v.logo.objectName() == "logo" and not v.logo.pixmap().isNull()
    v.close()


def test_sin_logo_muestra_donde_ponerlo(tmp_path, monkeypatch):
    from inventario import config

    monkeypatch.setattr(config, "RAIZ_PROYECTO", tmp_path)  # carpeta sin logo
    assert config.buscar_logo() is None
    v, _ = _ventana_con_productos(0)
    assert v.logo.objectName() == "logoFalta"
    assert v.logo.text() == "Incluye el logo aquí"
    assert str(tmp_path) in v.logo.toolTip()
    v.close()


def test_logo_no_se_puede_leer_muestra_el_aviso(tmp_path, monkeypatch):
    from inventario import config

    (tmp_path / "logo.jpg").write_text("no es una imagen")
    monkeypatch.setattr(config, "RAIZ_PROYECTO", tmp_path)
    v, _ = _ventana_con_productos(0)
    assert v.logo.objectName() == "logoFalta"
    v.close()


def test_el_logo_no_esta_dentro_del_programa():
    from inventario import config

    recursos = config.RAIZ_PROYECTO / "inventario" / "ui" / "recursos"
    assert not [p for p in recursos.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")]


def test_precarga_en_segundo_plano():
    script = SCRIPT.split('print("al_arrancar"')[0] + textwrap.dedent("""
        import time
        from inventario.ui.ventana_principal import ESPERA_PRECARGA_MS
        fin = time.time() + 120
        while time.time() < fin and not {"openpyxl"} <= set(sys.modules):
            app.processEvents()
            time.sleep(0.05)
        print("precargado", {"openpyxl"} <= set(sys.modules))
    """)
    entorno = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    salida = subprocess.run(
        [sys.executable, "-c", script], cwd=config.RAIZ_PROYECTO, env=entorno,
        capture_output=True, text=True, timeout=300, check=True,
    ).stdout
    assert "precargado True" in salida


def test_grafica_rapida_con_muchos_productos():
    from inventario import repositorio as repo

    v, conn = _ventana_con_productos(2000)
    v.ir_a(3)
    inicio = time.perf_counter()
    v.dashboard.grafica.dibujar(repo.leer_resumen(conn))
    v.dashboard.grafica.repaint()  # pinta lo visible
    v.grab()
    assert time.perf_counter() - inicio < 2  # con matplotlib eran decenas de segundos
    assert v.dashboard.grafica.total == 2000
    assert len(v.dashboard.grafica.barras) == 20  # solo los extremos
    v.close()


@pytest.mark.parametrize("rango, paso", [
    (2600, 500), (2750, 500), (12.5, 2.5), (70, 20), (1, 0.2), (1_000_000, 200_000),
])
def test_paso_redondo(rango, paso):
    from inventario.ui.grafica import paso_redondo

    assert paso_redondo(rango) == pytest.approx(paso)


def test_escala_ajustada_a_los_datos():
    from inventario.servicios import FilaResumen
    from inventario.ui.grafica import GraficaDisponible

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from inventario.main import crear_aplicacion

    crear_aplicacion([])
    g = GraficaDisponible()

    def fila(c, d):
        return FilaResumen(c, f"P{c}", 0, 0, d, 0, 0, "")

    g.dibujar([fila(1, 2600), fila(2, -150)])
    bajo, alto, paso = g._escala
    assert -150 > bajo > -250 and 2600 < alto < 2800 and paso == 500
    g.dibujar([fila(1, 100)])
    assert g._escala[0] == 0  # sin negativos, el eje empieza justo en 0
