# App Inventario (PySide6 + SQLite)

Aplicación de escritorio **independiente** que reemplaza un libro de Excel de inventario (el libro original y los del usuario NO van en el repositorio ni se nombran en el código ni en la documentación: a pedido del usuario).
Idioma de la UI, nombres de dominio y mensajes: **español**. Código: Python 3.11+, tipado, PEP 8.

## Stack
- UI: **PySide6** (QMainWindow + QTabWidget o barra lateral de navegación).
- Datos: **SQLite** (`sqlite3` de la stdlib, sin ORM), archivo `data/inventario.db`.
- Gráficas: dibujadas con **Qt** (`QPainter`, `ui/grafica.py`). Antes era matplotlib; se cambió a pedido del usuario porque con cientos de productos tardaba segundos en dibujar. La versión Qt solo pinta las filas visibles.
- Importación del Excel: **openpyxl**.
- Tests: **pytest**.

## Estructura sugerida
```
inventario/
  main.py              # arranque de la app
  db.py                # conexión, creación de esquema, migraciones simples
  repositorio.py       # CRUD de productos, costos, movimientos
  servicios.py         # resumen, KPIs, avisos (lógica pura, sin Qt)
  importar_excel.py    # carga inicial desde Excel
  ui/
    ventana_principal.py
    vista_productos.py  vista_registro.py
    vista_resumen.py    vista_dashboard.py
    modelos_tabla.py    # QAbstractTableModel reutilizables
tests/
  test_servicios.py    # replica las fórmulas del Excel
```
Regla: `servicios.py` no importa Qt; la UI solo llama a `repositorio` y `servicios`.

## Modelo de datos (esquema v4, `PRAGMA user_version = 4`)
Un mismo código puede estar en **varias bodegas** (a pedido del usuario: el inventario inicial trae una hoja por bodega y un código puede repetirse en varias).
| SQLite | Columnas |
|---|---|
| `productos` | `codigo` **TEXT** PK, `producto` TEXT NOT NULL — catálogo: nombre común a todas las bodegas |
| `existencias` | `codigo` → productos, `bodega` TEXT NOT NULL, `saldo_inicial` REAL DEFAULT 0; PK (`codigo`, `bodega`) — «un producto en una bodega» |
| `costos` | `codigo` TEXT PK → productos, `costo` REAL NOT NULL — **un costo por producto**, igual en todas sus bodegas |
| `movimientos` | `id` PK, `fecha` DATE NOT NULL, `codigo`, `bodega`, `entrada` REAL DEFAULT 0, `salida` REAL DEFAULT 0, `observaciones` TEXT; FK (`codigo`, `bodega`) → existencias |
| **vista** `v_resumen` | una fila por producto **y bodega**; calculada, nunca se almacena |

Restricciones: `entrada >= 0`, `salida >= 0`, al menos una > 0. Un movimiento solo puede ir a una bodega donde el producto existe (FK compuesta, `PRAGMA foreign_keys=ON`). No permitir quitar un producto de una bodega con movimientos en ella (mensaje claro); al quitarlo de su última bodega se borra el producto y su costo. Sin bodega → «Sin bodega» (`config.BODEGA_SIN`).
**Códigos** (v4, a pedido del usuario): texto con letras, números y `- . / _`, sin espacios, hasta 30 caracteres, guardado en **MAYÚSCULAS** («ab12» = «AB12»); los ceros a la izquierda cuentan («007» ≠ «7»). Todo pasa por `servicios.normalizar_codigo` (Excel entrega 10000 → «10000»). Se ordenan en **orden natural** con `servicios.clave_codigo` (9 antes que 10, A2 antes que A10): por eso las listas se ordenan en Python, no con `ORDER BY codigo`, y las tablas usan `modelos_tabla.columna_codigo` (orden aparte de la búsqueda). La migración v3→v4 convierte los códigos numéricos a texto en todas las tablas (también en el historial de cierres) y mantiene el contador de ids de movimientos por encima de los archivados.
Migración v1→v2 (`db.py`): cada producto queda en su bodega (o «Sin bodega»), sin perder costos ni movimientos; las FK se desactivan durante la migración y se comprueban con `foreign_key_check`.

## Reglas de negocio (equivalencia exacta con el Excel)
Por cada producto (`ActualizarResumen` / fórmulas de `tResumen`):
- `ENTRADAS_TOTALES = SUM(movimientos.entrada)` por código (0 si no hay).
- `SALIDAS_TOTALES  = SUM(movimientos.salida)` por código.
- `DISPONIBLE = ENTRADAS_TOTALES - SALIDAS_TOTALES + saldo_inicial`.
- `COSTO_UNITARIO = costos.costo` (0 si no existe).
- `VALOR_INVENTARIO = DISPONIBLE * COSTO_UNITARIO`.
- `BODEGA = existencias.bodega`. Entradas/salidas se suman por (código, bodega).

En Excel el resumen se recalculaba con eventos `Worksheet_Change`; aquí basta con consultar `v_resumen` y refrescar las vistas tras cada alta/edición/borrado.

## Dashboard (hojas Dashboard + SKU oculta, módulo VBA `Módulo3`)
Filtro **por bodega**: combo con "Todas" + bodegas únicas de `existencias` (conservar la selección al refrescar). Todos los KPIs, la gráfica y los avisos respetan el filtro.
Con "Todas", tarjetas y gráfica usan **una fila por producto** con sus bodegas sumadas (`servicios.combinar_por_producto`); CANTIDAD REFERENCIAS cuenta productos distintos. Los **avisos se revisan siempre bodega por bodega** (también con "Todas"), y su tabla lleva columna BODEGA.

Tarjetas (10):
1. TOTAL UNIDADES = Σ DISPONIBLE — formato `#,##0`
2. VALOR TOTAL INVENTARIO = Σ VALOR_INVENTARIO — formato `$#,##0`
3. CANTIDAD REFERENCIAS = nº de productos
4. REFERENCIAS CON STOCK = nº con DISPONIBLE > 0 + "x% del total"
5. REFERENCIAS EN 0 = nº con DISPONIBLE = 0 + "%"
6. REFERENCIAS NEGATIVO = nº con DISPONIBLE < 0 + "%"
7. PRODUCTO MÁS STOCK = primer producto con DISPONIBLE máximo
8. PRODUCTO MENOS STOCK = primer producto con DISPONIBLE mínimo
9. STOCK MÁXIMO / 10. STOCK MÍNIMO (0 si no hay referencias)
Porcentajes: 0 cuando no hay referencias (equivale a `IFERROR(...,0)`). Sin datos → mostrar "-".

Gráfica: barras de **DISPONIBLE por PRODUCTO** (antes tabla dinámica en Resumen!O3 con filtro BODEGA). Barras negativas en rojo. Con más de 20 productos muestra solo los 10 con más stock y los 10 con menos (a pedido del usuario), con un título por grupo y una nota que remite a RESUMEN para la lista completa.

Botón **ACTUALIZAR**: refresca todo y muestra avisos. Cambiar la bodega refresca **sin** avisos.

Avisos (`MostrarAvisos`):
- Stock bajo: `0 <= DISPONIBLE <= 500` → diálogo de advertencia.
- Stock negativo: `DISPONIBLE < 0` → diálogo crítico.
- Columnas: CÓDIGO | PRODUCTO | BODEGA | CANTIDAD. Usar un diálogo con tabla (no hay el límite de ~1000 caracteres del MsgBox).
- Umbral 500 configurable (constante o `config.toml`).

**Costo oculto hasta que exista** (a pedido del usuario: por ahora el costo no importa). Mientras la tabla `costos` esté vacía (`repo.hay_costos`): sin columna COSTO en PRODUCTO, sin COSTO UNITARIO / VALOR INVENTARIO ni su total en RESUMEN y en la exportación, sin tarjeta VALOR TOTAL INVENTARIO (TOTAL UNIDADES ocupa dos columnas), y el formulario de producto muestra «+ Agregar costo unitario» en vez del campo. Un formulario nunca guarda un costo que el usuario no escribió (no dejar «$0» que haga aparecer los costos). En cuanto hay un costo (importado o a mano) todo aparece al refrescar.

Estética: tarjetas tipo dashboard en **tonos verdes** derivados del logo de la empresa (lima `#A4C638` como acento, verdes oliva; paleta en `ui/estilo.py`); logo arriba a la derecha de la cabecera: **no va dentro del programa ni en el repositorio** (a pedido del usuario); se lee de `logo.png`/`logo.jpg`/`logo.jpeg` junto al .exe o en la raíz del proyecto (`config.buscar_logo`), y si no hay, se muestra el recuadro «Incluye el logo aquí»; el original está en `Imagenes/` (excluido por `.gitignore`, igual que `data/`, `backup/`, `dist/` y los Excel; no nombrar la empresa en el código ni en la documentación); título "Administración del Inventario". El dashboard es solo lectura.

## Navegación (antes `Módulo2.CrearMenuNavegacion`)
Pestaña pequeña **Importar** arriba a la izquierda (diálogo de importación desde Excel).
Secciones: PRODUCTO, REGISTRO, RESUMEN, DASHBOARD, INVENTARIO MES (Ctrl+1…5); resaltar la activa. (COSTOS se fusionó en PRODUCTO a pedido del usuario: columna COSTO entre PRODUCTO y SALDO INICIAL; en la base el costo sigue en la tabla `costos`.)
- Productos (con costo) / Registro: tablas editables con alta, edición y borrado; búsqueda por código o nombre. PRODUCTO muestra una fila por producto y bodega; al crear con un código existente se trae su nombre y costo y se agrega a otra bodega; si en «Nuevo» se cambia el nombre, se pide confirmar antes (el nombre cambia en todas sus bodegas; «No» no guarda nada). Código, nombre y costo se editan para todas las bodegas; saldo y bodega solo para esa fila.
- Registro: al escribir el código, autocompletar el nombre del producto (equivale al XLOOKUP de `tRegistro[PRODUCTO]`) y llenar el combo **Bodega** con sus bodegas (si tiene una, queda elegida; si tiene varias, hay que elegir); fecha por defecto = hoy.
- Resumen: tabla de solo lectura de `v_resumen` (una fila por producto y bodega) + totales (Total Unidades, Valor Total Inventario, Productos Negativos = filas negativas); exportar a Excel/CSV.

## Inventario Mes (cierre de mes, esquema v3; `ui/vista_mes.py`, funciones en `repositorio.py`)
Decisiones del usuario: cierre **manual** con el botón «Cerrar mes…» (se elige el mes, se muestra un resumen y se confirma); al cerrar, el **disponible pasa a ser el saldo inicial** del mes nuevo y los movimientos del mes salen de REGISTRO al historial; la foto es **por producto y bodega**; se puede **deshacer el último cierre**.
- Tablas: `cierres` (`mes` 'AAAA-MM' único), `cierre_existencias` (foto: código, nombre, bodega, saldo inicial, entradas, salidas, disponible, costo; costo NULL → «-»), `cierre_movimientos` (con el id original). Sin FK a productos: el historial sobrevive a borrados/renombres.
- Se archivan los movimientos con fecha ≤ fin del mes; los posteriores se quedan en REGISTRO. Solo se cierra un mes posterior al último cerrado. No se pueden crear ni cambiar movimientos con fecha en un mes cerrado.
- Deshacer: vuelven los movimientos (mismos ids) y los saldos iniciales de antes del cierre (se pierden cambios de saldo hechos después; se avisa); se recrean productos/bodegas borrados; lo registrado después se conserva.
- En la sección: combo de meses cerrados, filtro de bodega, búsqueda, tabla de la foto (PRECIO y VALOR con «-» si no hay costo) y, al hacer clic en una fila, sus movimientos del mes.

## Importación inicial (una hoja por bodega; reemplazó al formato del libro viejo)
`python -m inventario.importar_excel "ruta/libro.xlsx" [--simular] [--db ruta] [--si]`
Libros de ejemplo (productos inventados, sí van en el repositorio): `ejemplos/ejemplo_saldos.xlsx` y `ejemplos/ejemplo_costos.xlsx`, generados por `demo.crear_ejemplos` (`python -m inventario.demo --ejemplos`); un test comprueba que coinciden con el código.
- **Cada hoja es una bodega** (nombre de la hoja = bodega). En cada hoja, una fila de encabezados (se busca; no tiene que ser la primera) con `Codigo`, `Nombre producto` y además `Sistema` (= saldo inicial), `Costo` (= costo unitario) o ambas en cualquier orden: el usuario tiene un libro de saldos y otro de costos con el mismo formato. Solo esos nombres (sin importar tildes/mayúsculas): a propósito no se aceptan `PRODUCTO`/`SALDO`, para que un libro con el formato viejo no se tome por bodegas.
- `Costo`: uno por producto (si un código trae costos distintos en varias hojas, se usa el primero con aviso); celda vacía = no cambiar el costo; no numérico o negativo = fila omitida con aviso. Libro sin `Sistema`: no cambia saldos; si el producto no está en esa bodega se agrega con saldo 0 (el orden de los dos libros da igual).
- Se ignoran filas vacías y la fila «Total general». Se importa todo (ya no hay opción para omitir la fila 10000/Dummy).
- Avisos (fila omitida): código no válido (espacios u otros caracteres, número con decimales), sin nombre, Sistema no numérico (vacío = 0), código repetido en la misma hoja (gana la última), hoja sin las columnas. Mismo código con nombres distintos en dos hojas: se usa el primero, con aviso.
- **Confirmación antes de reemplazar** (`importar_excel.cambios`): si el libro cambiaría saldos, nombres o costos que ya existen, se muestra qué cambia (y, si hay movimientos, que seguirán sumándose: un conteo nuevo se contaría dos veces; conviene cerrar antes el mes) y se pide confirmar. Productos nuevos o valores iguales no preguntan. En la línea de comandos se pide escribir «si» (o `--si`).
- Idempotente: upsert de `productos` (nombre), de `existencias` (saldo por código y bodega, solo con `Sistema`) y de `costos` (solo con `Costo`). **No toca movimientos**, ni productos/bodegas que no estén en el libro.

## Tests obligatorios (`tests/test_servicios.py`)
Base en memoria con casos que cubran: producto sin movimientos (DISPONIBLE = saldo inicial), producto sin costo (valor 0), stock negativo, filtro por bodega vs "Todas", empates en máximo/mínimo (gana el primero), avisos en los límites 0, 500 y -1, y un producto en varias bodegas (combinado en "Todas", avisos por bodega).

## Comandos
```
pip install PySide6 openpyxl pytest
python -m inventario.main
pytest -q
python construir_exe.py   # dist/Inventario/Inventario.exe (PyInstaller, modo carpeta)
python hacer_backup.py    # backup/backup.zip (la anterior se renombra con su fecha)
```
Como .exe, `config.RAIZ_PROYECTO` es la carpeta del ejecutable: `data/inventario.db` y `config.toml` van junto al .exe.
Arranque rápido: openpyxl se importa solo al usarse (y se precarga en segundo plano tras abrir la ventana); no añadir imports de openpyxl a nivel de módulo en lo que se carga al arrancar, ni volver a usar matplotlib (lo vigila `tests/test_arranque.py`).
Nunca borrar ni sobrescribir un `.db` o una carpeta `data/` sin mostrar su contenido al usuario y tener su confirmación.
