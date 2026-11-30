# Inventario — Administración del Inventario

Usando Python y ayuda de Claude Code se creo esta aplicación que ayuda con el manejo de inventario.

Aplicación de escritorio para Windows que administra el inventario en varias bodegas. Reemplaza un libro de Excel por una aplicación más rápida y segura, con una base de datos local.

Hecha con **Python**, **PySide6** (Qt) y **SQLite**.

## Funciones

- **Productos por bodega.** Un producto (código + nombre) puede estar en varias bodegas, cada una con su propio saldo inicial. Los códigos pueden tener letras y números (p. ej. `10001`, `PT-001`).
- **Movimientos (REGISTRO).** Entradas y salidas por fecha y bodega. Al escribir el código, el nombre del producto aparece solo.
- **Resumen (RESUMEN).** Existencias al día por producto y bodega (saldo inicial + entradas − salidas), con totales y exportación a Excel o CSV.
- **Dashboard.** Diez tarjetas con indicadores, una gráfica de existencias (los 10 con más y los 10 con menos stock cuando hay muchos productos) y un filtro por bodega.
- **Avisos de stock.** Stock bajo (de 0 a 500 unidades, configurable) y stock negativo, revisados siempre bodega por bodega.
- **Cierre de mes (INVENTARIO MES).** Guarda una foto de las existencias de cada producto y los movimientos del mes; después, lo disponible al cierre pasa a ser el saldo inicial del mes siguiente. Al hacer clic en un producto de un mes cerrado se ven sus movimientos. El último cierre se puede deshacer.
- **Importación desde Excel.** Carga saldos iniciales y/o costos unitarios desde un libro con una hoja por bodega. Antes de reemplazar datos que ya existen, pide confirmación.
- **Costos opcionales.** El costo y el valor del inventario no se muestran hasta que algún producto tenga costo.

## Requisitos

- Windows 10 u 11
- Python 3.11 o superior (solo para ejecutar desde el código o construir el `.exe`)

## Primeros pasos

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

La primera vez, la aplicación crea una base de datos vacía en `data\inventario.db`.

### Probar con datos de demostración

```
.venv\Scripts\python demo.py
```

Crea una base de demostración aparte (`data\demo.db`) y dos libros de Excel de ejemplo, y abre la aplicación con ellos. Nunca toca `data\inventario.db`. [DEMO.md](DEMO.md) es una lista de pruebas paso a paso (en inglés), con los números exactos que deberían verse.

## Logo de la empresa

El logo **no va dentro del programa**. Para mostrarlo arriba a la derecha, ponga un archivo `logo.png` o `logo.jpg` junto a `Inventario.exe` (o en la carpeta del proyecto, si ejecuta desde el código) y vuelva a abrir la aplicación. Si no hay logo, en su lugar aparece un recuadro que dice «Incluye el logo aquí».

## Importar desde Excel

Use la pestaña **Importar**, arriba a la izquierda. El formato del libro:

- **Cada hoja es una bodega**; el nombre de la hoja es el nombre de la bodega.
- Cada hoja tiene una fila de encabezados (no tiene que ser la primera) con **Codigo** y **Nombre producto**, y además:
  - **Sistema**: el saldo inicial,
  - **Costo**: el costo unitario,
  - o las dos, en cualquier orden.
- Las filas vacías y la fila «Total general» se ignoran.
- Las filas con errores se omiten y se listan como avisos antes de guardar nada.

La importación muestra primero un resumen. Importar dos veces el mismo libro no duplica nada. Los movimientos nunca se modifican al importar.

**Libros de ejemplo** (productos inventados) en la carpeta [`ejemplos`](ejemplos):

- [`ejemplo_saldos.xlsx`](ejemplos/ejemplo_saldos.xlsx): saldos iniciales (columna **Sistema**), con dos bodegas y un mismo producto en las dos.
- [`ejemplo_costos.xlsx`](ejemplos/ejemplo_costos.xlsx): costos unitarios (columna **Costo**), con el mismo formato.

Se pueden volver a generar con `.venv\Scripts\python -m inventario.demo --ejemplos`.

Importación por línea de comandos:

```
.venv\Scripts\python -m inventario.importar_excel ejemplos\ejemplo_saldos.xlsx --simular
```

`--simular` muestra qué se importaría sin guardar. `--db` elige otro archivo de base de datos, y `--si` evita la confirmación antes de reemplazar datos.

## Construir el .exe

```
.venv\Scripts\python construir_exe.py
```

Genera la carpeta `dist\Inventario\` con `Inventario.exe` dentro. Para instalarlo en un equipo, copie esa carpeta entera y abra `Inventario.exe`; ahí no hace falta Python.

La aplicación guarda sus datos junto al `.exe`, en `data\inventario.db`. Volver a construir nunca toca esa carpeta, ni `config.toml`, ni el logo.

> Guarde la carpeta `Inventario` en un disco local (p. ej. `C:\Users\<usuario>\Documents\Inventario`), no en una carpeta sincronizada en la nube. Google Drive y OneDrive pueden dañar la base de datos si la sincronizan mientras la aplicación escribe, y no permiten que dos equipos la compartan de forma segura.

## Configuración

`config.toml`, junto al `.exe` o en la carpeta del proyecto:

```toml
umbral_stock_bajo = 500   # productos con esta cantidad o menos generan un aviso de stock bajo
```

## Copias de seguridad

```
.venv\Scripts\python hacer_backup.py
```

Crea `backup\backup.zip` con el proyecto y sus datos, y renombra la copia anterior con su fecha. Para respaldar solo el inventario, copie `data\inventario.db` con la aplicación cerrada.

## Pruebas

```
.venv\Scripts\python -m pytest -q
```

Las pruebas cubren las fórmulas de existencias (iguales a las del libro de Excel original), la base de datos y sus actualizaciones automáticas, la importación desde Excel, el cierre de mes y las pantallas principales. Las pruebas de pantallas no abren ventanas.

## Estructura del proyecto

```
main.py                 Arranque (python main.py)
demo.py                 Arranque de la demostración (ver DEMO.md)
construir_exe.py        Construye dist\Inventario\Inventario.exe
hacer_backup.py         Crea backup\backup.zip
config.toml             Configuración (umbral de stock bajo)
inventario\
  main.py               Inicio de la aplicación
  config.py             Rutas, configuración y búsqueda del logo
  db.py                 Conexión a SQLite, esquema y actualizaciones automáticas
  repositorio.py        Acceso a datos: productos, costos, movimientos, cierres de mes
  servicios.py          Reglas de negocio: resumen, indicadores, avisos, formatos (sin Qt)
  importar_excel.py     Importación desde Excel
  exportar.py           Exportación a Excel / CSV
  demo.py               Datos de demostración
  ui\                   Pantallas (PySide6)
tests\                  Pruebas (pytest)
```
