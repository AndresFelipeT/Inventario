"""Sección INVENTARIO MES: cierres de mes y su historial.

- «Cerrar mes…» guarda la foto del inventario (código, producto, bodega, cantidades
  y precio; «-» si no hay precio) y los movimientos del mes. Después el disponible
  pasa a ser el saldo inicial y REGISTRO queda listo para el mes nuevo.
- Se elige un mes cerrado para verlo; al hacer clic en un producto se ven sus
  movimientos de ese mes.
- «Deshacer último cierre» deja todo como estaba antes del cierre más reciente.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from inventario import config
from inventario import repositorio as repo
from inventario.repositorio import ErrorDatos, FilaCierre
from inventario.servicios import (
    formato_cantidad,
    formato_costo,
    formato_entero,
    formato_moneda,
)
from inventario.ui import estilo
from inventario.ui.comunes import VistaTabla, boton, preparar_tabla, titulo_seccion
from inventario.ui.modelos_tabla import Columna, DERECHA, ModeloTabla, columna_codigo

SIN_PRECIO = "-"


def _cantidad(campo: str, titulo: str, rojo: bool = False) -> Columna:
    return Columna(titulo, lambda f: getattr(f, campo),
                   lambda f: formato_cantidad(getattr(f, campo)), DERECHA,
                   rojo=(lambda f: getattr(f, campo) < 0) if rojo else None)


COLUMNAS = [
    columna_codigo(lambda f: f.codigo),
    Columna("PRODUCTO", lambda f: f.producto),
    Columna("BODEGA", lambda f: f.bodega),
    _cantidad("saldo_inicial", "SALDO\nINICIAL"),
    _cantidad("entradas", "ENTRADAS"),
    _cantidad("salidas", "SALIDAS"),
    _cantidad("disponible", "DISPONIBLE", rojo=True),
    Columna("PRECIO", lambda f: f.costo if f.costo is not None else float("-inf"),
            lambda f: formato_costo(f.costo) if f.costo is not None else SIN_PRECIO, DERECHA),
    Columna("VALOR", lambda f: f.valor if f.valor is not None else float("-inf"),
            lambda f: formato_moneda(f.valor) if f.valor is not None else SIN_PRECIO, DERECHA,
            rojo=lambda f: f.valor is not None and f.valor < 0),
]

COLUMNAS_MOVIMIENTOS = [
    Columna("FECHA", lambda m: m.fecha.isoformat(), lambda m: m.fecha.strftime("%d/%m/%Y")),
    Columna("ENTRADA", lambda m: m.entrada,
            lambda m: formato_cantidad(m.entrada) if m.entrada else "", DERECHA),
    Columna("SALIDA", lambda m: m.salida,
            lambda m: formato_cantidad(m.salida) if m.salida else "", DERECHA),
    Columna("OBSERVACIONES", lambda m: m.observaciones or ""),
]


# --- Diálogo «Cerrar mes» -------------------------------------------------------------


class DialogoCerrarMes(QDialog):
    """Elegir el mes, ver qué se hará y confirmar."""

    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.conn = conn
        self.cierre: repo.Cierre | None = None
        self.setWindowTitle("Cerrar mes")
        self.setMinimumWidth(520)

        self.mes = QComboBox()
        self.mes.addItems([m.capitalize() for m in repo.MESES])
        self.anio = QSpinBox()
        self.anio.setRange(2000, 2100)
        sugerido = self._mes_sugerido()
        self.mes.setCurrentIndex(int(sugerido[5:]) - 1)
        self.anio.setValue(int(sugerido[:4]))
        self.mes.currentIndexChanged.connect(self._actualizar)
        self.anio.valueChanged.connect(self._actualizar)

        fila_mes = QHBoxLayout()
        fila_mes.addWidget(QLabel("Mes a cerrar:"))
        fila_mes.addWidget(self.mes)
        fila_mes.addWidget(self.anio)
        fila_mes.addStretch(1)

        self.detalle = QLabel()
        self.detalle.setWordWrap(True)
        self.detalle.setTextFormat(Qt.TextFormat.RichText)

        self.btn_cerrar = boton("Cerrar mes", primario=True)
        botones = QDialogButtonBox()
        botones.addButton(self.btn_cerrar, QDialogButtonBox.ButtonRole.AcceptRole)
        botones.addButton(boton("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        botones.accepted.connect(self._cerrar)
        botones.rejected.connect(self.reject)

        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 14)
        caja.setSpacing(12)
        caja.addWidget(titulo_seccion("Cerrar mes"))
        caja.addLayout(fila_mes)
        caja.addWidget(self.detalle)
        caja.addWidget(botones)
        self._actualizar()

    def _mes_sugerido(self) -> str:
        """El mes actual; si ya está cerrado, el siguiente al último cerrado."""
        actual = repo.mes_de(dt.date.today())
        ultimo = repo.ultimo_cierre(self.conn)
        if ultimo is None or actual > ultimo.mes:
            return actual
        anio, numero = int(ultimo.mes[:4]), int(ultimo.mes[5:])
        return f"{anio + numero // 12:04d}-{numero % 12 + 1:02d}"

    def mes_elegido(self) -> str:
        return f"{self.anio.value():04d}-{self.mes.currentIndex() + 1:02d}"

    def _actualizar(self) -> None:
        mes = self.mes_elegido()
        try:
            r = repo.resumen_cierre(self.conn, mes)
        except ErrorDatos as exc:
            self.detalle.setText(f"<span style='color:{estilo.ROJO}'>{exc}</span>")
            self.btn_cerrar.setEnabled(False)
            return
        fin = repo.fin_de_mes(mes)
        texto = (
            f"Se guardará el inventario de <b>{repo.nombre_mes(mes)}</b>: "
            f"{r.filas} productos por bodega, con sus cantidades y precio.<br><br>"
            f"• Pasan al historial <b>{r.movimientos}</b> movimientos con fecha hasta el "
            f"{fin:%d/%m/%Y}; REGISTRO queda listo para el mes nuevo.<br>"
            "• El disponible de cada producto pasa a ser su <b>saldo inicial</b>.<br>"
        )
        if r.posteriores:
            texto += (f"• {r.posteriores} movimientos con fecha posterior se quedan en "
                      "REGISTRO (son del mes nuevo).<br>")
        texto += ("<br>Después no se podrán registrar movimientos con fecha de "
                  f"{repo.nombre_mes(mes)} o anterior (salvo deshaciendo el cierre).")
        self.detalle.setText(texto)
        self.btn_cerrar.setEnabled(True)

    def _cerrar(self) -> None:
        try:
            self.cierre = repo.cerrar_mes(self.conn, self.mes_elegido())
        except ErrorDatos as exc:
            QMessageBox.warning(self, "No se pudo cerrar el mes", str(exc))
            return
        self.accept()


# --- Vista ----------------------------------------------------------------------------


class VistaInventarioMes(VistaTabla):
    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(conn, "Inventario Mes", COLUMNAS, editable=False,
                         anchos_minimos=(80, 220, 100, 90, 90, 90, 100, 100, 120),
                         parent=parent)
        self.mes = QComboBox()
        self.mes.setMinimumWidth(170)
        self.mes.currentIndexChanged.connect(lambda _i: self._mes_cambiado())
        self.bodega = QComboBox()
        self.bodega.setMinimumWidth(140)
        self.bodega.currentIndexChanged.connect(lambda _i: self._refrescar_tabla())
        self.btn_cerrar = boton("Cerrar mes…", primario=True)
        self.btn_cerrar.setToolTip("Guarda el inventario del mes y deja todo listo para el siguiente")
        self.btn_cerrar.clicked.connect(self.cerrar_mes)
        self.btn_deshacer = boton("Deshacer último cierre")
        self.btn_deshacer.clicked.connect(self.deshacer)

        # Barra: [título] [búsqueda] ... Mes [▾] Bodega [▾] [Deshacer] [Cerrar mes…]
        self.etiqueta_mes = QLabel("Mes:")
        self.etiqueta_bodega = QLabel("Bodega:")
        for widget in (self.etiqueta_mes, self.mes, self.etiqueta_bodega, self.bodega,
                       self.btn_deshacer, self.btn_cerrar):
            self.barra.addWidget(widget)

        self.vacio = QLabel(
            "Aún no hay meses cerrados. Al terminar el mes, use «Cerrar mes…»: se guardará "
            "aquí el inventario de ese mes y REGISTRO quedará listo para el siguiente."
        )
        self.vacio.setObjectName("nota")
        self.vacio.setWordWrap(True)
        self.vacio.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.totales = QLabel()
        self.totales.setObjectName("nota")

        # Movimientos del producto elegido.
        self.titulo_movimientos = QLabel()
        self.titulo_movimientos.setObjectName("tituloGrafica")
        self.modelo_movimientos = ModeloTabla(COLUMNAS_MOVIMIENTOS, self)
        self.tabla_movimientos = QTableView()
        preparar_tabla(self.tabla_movimientos)
        self.tabla_movimientos.setModel(self.modelo_movimientos)
        self.tabla_movimientos.setMaximumHeight(200)
        self.tabla_movimientos.horizontalHeader().setStretchLastSection(True)

        indice = self.cuerpo.indexOf(self.tabla)
        self.cuerpo.insertWidget(indice, self.vacio, 1)
        self.cuerpo.addWidget(self.totales)
        self.cuerpo.addWidget(self.titulo_movimientos)
        self.cuerpo.addWidget(self.tabla_movimientos)

        self.tabla.selectionModel().selectionChanged.connect(
            lambda *_a: self._mostrar_movimientos())

    def clave(self, obj: FilaCierre) -> Any:
        return (obj.codigo, obj.bodega)

    # --- datos ----------------------------------------------------------------------
    def mes_actual(self) -> str | None:
        return self.mes.currentData()

    def _cargar_meses(self) -> None:
        """Rellena el combo de meses conservando el elegido (si sigue existiendo)."""
        anterior = self.mes_actual()
        cierres = repo.listar_cierres(self.conn)
        self.mes.blockSignals(True)
        self.mes.clear()
        for c in cierres:
            self.mes.addItem(repo.nombre_mes(c.mes), c.mes)
        i = self.mes.findData(anterior)
        self.mes.setCurrentIndex(i if i >= 0 else (0 if cierres else -1))
        self.mes.blockSignals(False)
        self._cargar_bodegas()
        hay = bool(cierres)
        self.vacio.setVisible(not hay)
        for w in (self.tabla, self.totales, self.titulo_movimientos, self.tabla_movimientos,
                  self.mes, self.bodega, self.busqueda, self.contador,
                  self.etiqueta_mes, self.etiqueta_bodega):
            w.setVisible(hay)
        self.btn_deshacer.setEnabled(hay)
        if hay:
            self.btn_deshacer.setToolTip(
                f"Deshace el cierre de {repo.nombre_mes(cierres[0].mes)}")

    def _cargar_bodegas(self) -> None:
        anterior = self.bodega.currentText()
        mes = self.mes_actual()
        bodegas = sorted({f.bodega for f in repo.existencias_cierre(self.conn, mes)}) if mes else []
        self.bodega.blockSignals(True)
        self.bodega.clear()
        self.bodega.addItems([config.BODEGA_TODAS] + bodegas)
        self.bodega.setCurrentText(anterior if anterior in bodegas else config.BODEGA_TODAS)
        self.bodega.blockSignals(False)

    def _mes_cambiado(self) -> None:
        self._cargar_bodegas()
        self._refrescar_tabla()

    def refrescar(self, seleccionar: Any = None) -> None:
        """Refresco completo (tras cambios en la base): meses, bodegas y tabla."""
        self._cargar_meses()
        self._refrescar_tabla(seleccionar)

    def _refrescar_tabla(self, seleccionar: Any = None) -> None:
        super().refrescar(seleccionar)
        self._mostrar_movimientos()

    def cargar(self) -> list[FilaCierre]:
        mes = self.mes_actual()
        if mes is None:
            self.totales.setText("")
            return []
        filas = repo.existencias_cierre(self.conn, mes)
        bodega = self.bodega.currentText()
        if bodega and bodega != config.BODEGA_TODAS:
            filas = [f for f in filas if f.bodega == bodega]
        unidades = sum(f.disponible for f in filas)
        valores = [f.valor for f in filas if f.valor is not None]
        texto = f"Total unidades al cierre: {formato_entero(unidades)}"
        if valores:
            texto += f"   ·   Valor total: {formato_moneda(sum(valores))}"
        self.totales.setText(texto)
        return filas

    def _mostrar_movimientos(self) -> None:
        fila = self.seleccionado()
        mes = self.mes_actual()
        if fila is None or mes is None:
            self.titulo_movimientos.setText(
                "Haga clic en un producto para ver sus movimientos del mes.")
            self.modelo_movimientos.set_filas([])
            return
        movimientos = repo.movimientos_cierre(self.conn, mes, fila.codigo, fila.bodega)
        cuantos = "sin movimientos" if not movimientos else (
            "1 movimiento" if len(movimientos) == 1 else f"{len(movimientos)} movimientos")
        self.titulo_movimientos.setText(
            f"Movimientos de «{fila.producto}» ({fila.codigo}) en {fila.bodega} — "
            f"{repo.nombre_mes(mes)}: {cuantos}")
        self.modelo_movimientos.set_filas(movimientos)
        self.tabla_movimientos.resizeColumnsToContents()

    # --- acciones -------------------------------------------------------------------
    def cerrar_mes(self) -> bool:
        d = DialogoCerrarMes(self.conn, self)
        if not d.exec() or d.cierre is None:
            return False
        self.refrescar()
        self.mes.setCurrentIndex(self.mes.findData(d.cierre.mes))
        self.datos_cambiados.emit()
        QMessageBox.information(
            self, "Mes cerrado",
            f"{repo.nombre_mes(d.cierre.mes)} quedó cerrado: {d.cierre.filas} productos por "
            f"bodega y {d.cierre.movimientos} movimientos guardados. REGISTRO está listo "
            "para el mes nuevo.",
        )
        return True

    def deshacer(self) -> bool:
        ultimo = repo.ultimo_cierre(self.conn)
        if ultimo is None:
            return False
        texto = (
            f"¿Deshacer el cierre de {repo.nombre_mes(ultimo.mes)}?\n\n"
            f"• Sus {ultimo.movimientos} movimientos vuelven a REGISTRO.\n"
            "• Los saldos iniciales vuelven a como estaban antes del cierre: los cambios "
            "hechos a esos saldos después del cierre se perderán.\n"
            "• Lo registrado después del cierre se conserva."
        )
        if not self.confirmar("Deshacer último cierre", texto):
            return False
        repo.deshacer_ultimo_cierre(self.conn)
        self.datos_cambiados.emit()
        self.refrescar()
        return True
