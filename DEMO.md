# Demo: manual test checklist

Run it with:

```
.venv\Scripts\python demo.py
```

This rebuilds `data/demo.db`, `data/demo_importar.xlsx` and `data/demo_costos.xlsx` from scratch, then opens the app on the demo
database. The window title ends in **"— demo.db"**. Your real `data/inventario.db` is never touched.
Run it again whenever you want to start over.

Every Dashboard number below is checked automatically by `tests/test_demo.py`, so if the app shows
something different, it's a real problem.

**How warehouses work now:** the same product code can be in several warehouses, each with its own starting balance. Name and cost are shared by all its warehouses. Each movement belongs to one warehouse. On the Dashboard, "Todas" adds up each product's warehouses into one row, but the stock alerts always check every warehouse separately.

## The demo products

| Code | Product | Warehouse | Available | Cost | What it tests |
|---|---|---|---|---|---|
| 1001 | Tornillo hexagonal 1/4 | Norte | 1,200 | $350.00 | has 2 movements in Norte → can't be removed from Norte |
| 1002 | Tuerca de seguridad 1/4 | Norte | **-150** | $120.50 | negative; lowest stock overall |
| 1003 | Arandela plana 1/4 | Sur | 0 | $80.00 | 0 with no movements → low-stock alert (edge 0) |
| 1004 | Clavo de acero 2" | Sur | **-70** | $80.00 | negative |
| 1005 | Broca para concreto 3/8 | Centro | 1,000 | $12,500.00 | |
| 1006 | Cinta aislante negra | Sin bodega | 20 | $4,200.00 | created without a warehouse → goes to "Sin bodega" |
| 1007 | Pintura anticorrosiva galón blanco mate satinado | Centro | 2,600 | $58,000.00 | long name; **ties** for highest stock and wins (lower code) |
| 1008 | Lija de agua 220 | Norte | 450 | $900.00 | low stock |
| 1009 | Silicona transparente | Sur | 0 | *(blank)* | **no cost**; 0 reached through movements (+10 −10) |
| 1010 | Cable eléctrico No. 12 (metro) | Centro | 2,600 | $2,100.00 | ties for highest stock and loses |
| 1011 | Guantes de carnaza | Norte | 500 | $9,800.00 | exactly 500 → **does** alert |
| 1012 | Brocha 2" | Sur | 501 | $6,500.00 | 501 → does **not** alert |
| 1013 | Pegante PVC 1/4 galón | Centro | 12.5 | $35,000.75 | decimals in quantity and cost |
| 1014 | Tubo PVC 1/2" | Norte | **-1** | $3,200.00 | -1 → negative alert |
| 1015 | Martillo de uña 16 oz | Este | 900 | $25,000.00 | warehouse with one product and no alerts; can be deleted |

**Products in two warehouses** (same name and cost in both):

| Code | Product | Warehouses | Combined under "Todas" | What it tests |
|---|---|---|---|---|
| 1001 | Tornillo hexagonal 1/4 | Norte 1,200 + **Sur 300** | 1,500 | Sur 300 raises a low-stock alert even though the total is 1,500 |
| 1012 | Brocha 2" | Sur 501 + **Norte 700** | 1,201 | |
| 1014 | Tubo PVC 1/2" | Norte -1 + **Centro 250** | 249 | not negative under "Todas", but the Norte -1 alert still appears |

There are also **20 filler products (1016–1035)**: 7 in Norte, 6 in Sur and 7 in Centro, all with no movements. They make "Todas" go past 20 products, so the chart shows only the top 10 and bottom 10 there, while each warehouse on its own still shows its full list. Among them:

| Code | Product | Warehouse | Available | What it adds |
|---|---|---|---|---|
| 1022 | Candado de seguridad 40 mm | Norte | **-30** | another negative |
| 1027 | Disco de corte 4 1/2" | Sur | **-12** | another negative |
| 1020, 1021 | Abrazadera, Bisagra | Norte | 330, 95 | low stock |
| 1023–1026, 1028 | Teflón, Lija 80, Masilla, Pegante de contacto, Espátula | Sur | 75–450 | low stock |
| 1035 | Impermeabilizante (cuñete) | Centro | 35 | low stock |
| 1034 | Ladrillo tolete | Centro | 2,450 | close to the 2,600 tie but below it |

## 1. PRODUCTO
- [ ] 38 rows: one per product and warehouse (35 products, 3 of them in two warehouses). The COSTO column sits between PRODUCTO and SALDO INICIAL, and Silicona (1009) has a blank cost.
- [ ] Search `pvc` → 3 rows (Pegante, and Tubo in Centro and in Norte). Search `galon` (no accent) → 2 rows (1007 and 1013). Search `1012` → Brocha twice (Norte and Sur).
- [ ] Click a column header to sort, and click it again to reverse the order.
- [ ] **Nuevo**, type code `1001` → the name and the $350.00 cost fill in, and a note says "El código 1001 ya existe (en Norte, Sur): se agregará a otra bodega…". Choose Bodega `Norte` and save → "El producto 1001 ya está en la bodega «Norte»". Choose `Este` instead → a third Tornillo row appears.
- [ ] **Nuevo**, type code `1001`, change the name to `Tornillo nuevo` and choose Bodega `Este` → before saving it asks "El código 1001 ya existe como «Tornillo hexagonal 1/4» (en Norte, Sur)… ¿Cambiar el nombre?". **No** saves nothing and keeps the form open; **Sí** adds it to Este and renames 1001 in every warehouse.
- [ ] **Nuevo** with an empty name → "El nombre del producto es obligatorio".
- [ ] **Codes with letters:** in **Nuevo**, type `pt-001` → it appears as **PT-001** as you type. Spaces and characters like `*` or `,` can't be typed. Save it in Bodega Norte; it sorts after the numeric codes, and searching `pt-0` finds it. In REGISTRO, typing `pt-001` finds it too.
- [ ] Codes sort naturally: `9` before `10`, `A2` before `A10`. `007` and `7` would be two different products.
- [ ] **Nuevo** `2050 / Destornillador / cost 7,500 / Bodega Este` → it appears with $7,500.00. In the form, the Bodega list offers the existing warehouses.
- [ ] **Editar** 1001 in Sur: a note says it's also in Norte, and that code, name and cost change in all its warehouses. Change the cost to 400 → both Tornillo rows show $400.00.
- [ ] **Editar** 1009 (double-click works too): give it a cost of 15,000 → RESUMEN now shows that cost.
- [ ] **Borrar** 1001 in Norte → refused: "No se puede borrar … de la bodega «Norte»: tiene 2 movimientos registrados…".
- [ ] **Borrar** 1001 in Sur → asks "¿Quitar … de la bodega «Sur»?" and says "Seguirá en: Norte". After confirming, Tornillo is still there in Norte.
- [ ] **Borrar** 1015 → asks for confirmation and says "Es su única bodega: también se borrará su costo". Once deleted, warehouse "Este" disappears from the Dashboard filter.
- [ ] Every number and date field is white with readable text, including with Windows in dark mode.

## 2. REGISTRO
- [ ] 10 movements, newest first (21/11/2026 · Tubo PVC 1/2" · Norte · salida 101). There's a BODEGA column after PRODUCTO.
- [ ] **Nuevo** opens with today's date. Type `1008` → "Lija de agua 220" appears in green and Bodega is set to **Norte** on its own (its only warehouse). Type `9999` → "Código no encontrado" in red and Bodega stays empty.
- [ ] Type `1012` (in Norte and Sur) → the Bodega box says "Elija la bodega". Saving without choosing → "El producto 1012 está en varias bodegas (Norte, Sur): indique en cuál."
- [ ] Type `pvc` in Código → a list appears. Choosing an item leaves just the code in the box.
- [ ] Save with Entrada and Salida both 0 → "Indique una entrada o una salida mayor que 0".
- [ ] **Guardar y nuevo** twice → the form shows "✓ 2 movimientos guardados" and keeps the date.
- [ ] A new movement changes the totals in RESUMEN and on the Dashboard straight away, only for the warehouse it was saved in.

## 3. RESUMEN
- [ ] 38 rows, one per product and warehouse (not combined).
- [ ] Totals: **TOTAL UNIDADES 25,406**, **VALOR TOTAL INVENTARIO $264,765,434**, **PRODUCTOS NEGATIVOS 5** (it counts product-warehouse rows, so Tubo PVC's -1 in Norte counts).
- [ ] Tuerca (-150), Clavo (-70), Candado (-30), Disco (-12) and Tubo PVC in Norte (-1) show in red, along with their negative values.
- [ ] Pegante PVC: disponible 12.5, cost $35,000.75, value $437,509.
- [ ] **Exportar…** → save as `.xlsx` and as `.csv`, then open both in Excel: accents look right, there's a BODEGA column, and the totals sit under the table.
- [ ] Exporting over a file that's open in Excel gives a clear message instead of crashing.

## 4. DASHBOARD: cards for each warehouse

| Bodega | Units | Value | Refs | With stock | At 0 | Negative | Highest stock | Max | Lowest stock | Min |
|---|---|---|---|---|---|---|---|---|---|---|
| Todas | 25,406 | $264,765,434 | 35 | 29 · 83% | 2 · 6% | 4 · 11% | Pintura anticorrosiva… | 2,600 | Tuerca de seguridad 1/4 | -150 |
| Norte | 6,364 | $10,233,125 | 13 | 10 · 77% | 0 · 0% | 3 · 23% | Tornillo hexagonal 1/4 | 1,200 | Tuerca de seguridad 1/4 | -150 |
| Sur | 2,004 | $12,050,300 | 11 | 7 · 64% | 2 · 18% | 2 · 18% | Brocha 2" | 501 | Clavo de acero 2" | -70 |
| Centro | 16,118 | $219,898,009 | 12 | 12 · 100% | 0 · 0% | 0 · 0% | Pintura anticorrosiva… | 2,600 | Pegante PVC 1/4 galón | 12.5 |
| Este | 900 | $22,500,000 | 1 | 1 · 100% | 0 · 0% | 0 · 0% | Martillo de uña 16 oz | 900 | Martillo de uña 16 oz | 900 |
| Sin bodega | 20 | $84,000 | 1 | 1 · 100% | 0 · 0% | 0 · 0% | Cinta aislante negra | 20 | Cinta aislante negra | 20 |

These assume the demo as built, before the edits in steps 1–2. Rerun `demo.py` to get back to these numbers.

- [ ] The filter offers Todas, Centro, Este, Norte, Sin bodega and Sur.
- [ ] "Todas" counts **35** references (products), not 38 rows: the three products in two warehouses count once, with their warehouses added up. Tubo PVC is 249 there, so "Todas" has **4** negatives, not 5.
- [ ] "Todas" units are 25,405.5, which rounds up to **25,406**, the way Excel does. (Centro, 16,117.5 → **16,118**, too.)
- [ ] Tie: Pintura (1007) and Cable (1010) both have 2,600, and the card shows **Pintura**, the lower code.
- [ ] The long Pintura name fits in two lines. On a narrow window it ends in "…", and hovering shows the full name.
- [ ] Chart under "Todas" (35 products): two groups with green headings, "Los 10 con más stock" and "Los 10 con menos stock". The note above says "De 35 productos, se muestran los 10 con más stock y los 10 con menos (lista completa en RESUMEN)".
- [ ] The bottom group ends with the 4 negatives in red, to the left of the 0 line, with their value next to it: Disco (-12), Candado (-30), Clavo (-70), Tuerca (-150). Hovering a bar shows code, product, quantity and warehouses (e.g. Tornillo: "Norte, Sur").
- [ ] Chart under Norte (13), Sur (11) or Centro (12): the full list, no headings.
- [ ] Changing the warehouse updates cards and chart **without** showing any alerts.
- [ ] With the filter on "Sur", add a movement in REGISTRO and come back: the filter is still "Sur".

## 5. Alerts (ACTUALIZAR or F5)

Alerts always check each warehouse separately, and the table has a BODEGA column.

| Bodega | "Stock bajo" (warning) | "Stock negativo" (critical) |
|---|---|---|
| Todas | 16: 1001 Sur, 1003, 1006 Sin bodega, 1008, 1009, 1011, 1013, 1014 Centro, 1020, 1021, 1023, 1024, 1025, 1026, 1028, 1035 | 5: 1002, 1004, 1014 Norte, 1022, 1027 |
| Norte | 4: 1008, 1011, 1020, 1021 | 3: 1002, 1014, 1022 |
| Sur | 8: 1001, 1003, 1009, 1023, 1024, 1025, 1026, 1028 | 2: 1004, 1027 |
| Centro | 3: 1013, 1014, 1035 | *(no dialog)* |
| Este | *(no dialog)* | *(no dialog)*: the status bar says "Sin avisos de stock" |
| Sin bodega | 1: 1006 | *(no dialog)* |

- [ ] Under "Todas", Tornillo appears as **1001 · Sur · 300** in "Stock bajo" even though its combined total is 1,500. Tubo PVC appears twice: Centro 250 under low stock and Norte -1 under negative. The message says "(revisado bodega por bodega)".
- [ ] The edges: Guantes (500) **is** listed, Brocha in Sur (501) **is not**, Arandela (0) is under low stock, and Tubo PVC in Norte (-1) is under negative.
- [ ] Each dialog shows a table with CÓDIGO | PRODUCTO | BODEGA | CANTIDAD and says which warehouse it covers.
- [ ] Change `umbral_stock_bajo` in `config.toml` to `1000` and restart: Tornillo in Norte (1,200) still doesn't alert, but Broca (1,000) and Martillo (900) now do. Set it back to 500 afterwards.

## 6. Importar (top-left tab)

The import reads workbooks where each sheet is a warehouse (the sheet name is the warehouse), with the columns **Codigo**, **Nombre producto**, and **Sistema** (the starting balance), **Costo** (the unit cost), or both. Sistema sets each warehouse's starting balance; Costo sets the product's cost, which is the same in all its warehouses. Movements are never touched.

Using `data/demo_importar.xlsx`:
- [ ] Preview: **Productos 4**, **Saldos iniciales 5**, **Costos 0**, **Bodegas: Norte (3), Este (2)**. There's no Dummy or "Reemplazar" option any more.
- [ ] 6 warnings, listed by sheet and row:
  - Norte: a code with a space (`A 12`), which isn't a valid code
  - Norte: a product with no name
  - Norte: code 2001 repeated in the sheet (the later row wins)
  - Este: a Sistema of "veinte"
  - The "Notas" sheet doesn't have the columns, so it's skipped
  - Code 2001 is called "Flexómetro 5 metros" in Norte and "Flexometro" in Este (the first name is used)
- [ ] The blank rows and the "Total general" rows don't produce warnings.
- [ ] **Importar** → "Productos importados: 4", "Saldos iniciales cargados: 5", "Costos cargados: 0", "Los movimientos no se modificaron."
  - PRODUCTO now shows Flexómetro 5 metros (2001) in Norte (18) and Este (6), Nivel de burbuja (2002, Norte, 0) and Llave inglesa (2005, Este, 12).
  - Tornillo 1001 in Norte now has a starting balance of 1,100, keeps its $350.00 cost and its 2 movements, and Tornillo in Sur still has 300.
- [ ] Importing the same file again asks nothing and changes nothing: there are still no duplicates.
- [ ] **Confirmation before overwriting:** in Excel, change Tornillo's Sistema in Norte from 1100 to 900, save, and import again. Before saving anything, a warning says "La importación va a reemplazar datos que ya existen", lists "1001 en Norte: 1,100 → 900", and warns that the 10 movements in REGISTRO will keep adding on top. **No** cancels and saves nothing; **Sí** imports.
- [ ] Choosing `ejemplos\ejemplo_saldos.xlsx` → Productos 4, Saldos iniciales 5, Costos 0, Bodegas: Bodega Norte (3), Bodega Sur (2), and no warnings. `ejemplos\ejemplo_costos.xlsx` → Saldos iniciales 0, Costos 4.
- [ ] Choosing a workbook in the old format (columns CODIGO, PRODUCTO, SALDO, BODEGA) → "Ninguna hoja tiene las columnas «Codigo», «Nombre producto» y «Sistema» o «Costo»", and the Importar button stays greyed out.

**Costs file** (`data/demo_costos.xlsx`: same format, with **Costo** instead of Sistema). Start from a fresh demo:
- [ ] Preview: **Productos 5**, **Saldos iniciales 0**, **Costos 4**, **Bodegas: Norte (1), Sur (2), Este (3)**, with 2 warnings:
  - Sur: Clavo has a cost of "N/A" (row skipped)
  - Code 1001 costs 380 in Norte and 390 in Este; 380 is used, because the cost is one per product
- [ ] **Importar** → "Costos cargados: 4" and "Agregados a una bodega con saldo 0 (el libro no traía Sistema): 2".
  - Tornillo 1001 costs **$380.00** in all its warehouses, and its Norte and Sur balances haven't changed.
  - Silicona (1009), which had no cost, now shows $5,200.00. Martillo (1015) goes from $25,000.00 to $26,000.00.
  - Arandela (1003) had an empty cost cell, so it keeps $80.00. Clavo (1004), the "N/A" row, also keeps $80.00.
  - New rows with balance 0: Taladro percutor (3001) in Este, and Tornillo in Este.
- [ ] Importing the costs file first and then a Sistema file (or the other way round) ends in the same result.

## 7. INVENTARIO MES (closing the month)

Closing a month saves a snapshot of every product in every warehouse, moves that month's movements out of REGISTRO into the history, and makes each product's DISPONIBLE its new SALDO INICIAL, so the next month starts from where this one ended. Start from a fresh demo (`demo.py`).
- [ ] Before any close: "Aún no hay meses cerrados…" and only the **Cerrar mes…** button is active.
- [ ] **Cerrar mes…** suggests the current month. Choose **Noviembre 2026**: it says 38 products by warehouse, and that **10** movements up to 30/11/2026 will go to the history. Confirm.
- [ ] The tab shows **Noviembre 2026**: 38 rows with SALDO INICIAL, ENTRADAS, SALIDAS, DISPONIBLE, PRECIO and VALOR. Silicona (1009) has no price, so PRECIO and VALOR show **-**. The line under the table says "Total unidades al cierre: 25,406 · Valor total: $264,765,434".
- [ ] Tornillo 1001 in Norte: 1,000 · 500 · 300 · **1,200**. Click it → below appear its 2 movements (03/11 entrada 500 "Compra proveedor Ferrecentro", 10/11 salida 300 "Venta mostrador"). Tornillo in Sur → "sin movimientos".
- [ ] The Bodega filter narrows the list; the search box works too.
- [ ] REGISTRO is now **empty**. In PRODUCTO, Tornillo in Norte now has SALDO INICIAL **1,200** (and Tuerca -150). RESUMEN and the Dashboard show the **same** DISPONIBLE as before closing.
- [ ] In REGISTRO, a new movement dated in November → "Noviembre 2026 ya está cerrado…". Dated in December → saved normally.
- [ ] **Cerrar mes…** again: it suggests Diciembre 2026, and choosing Noviembre shows in red that it's already closed (the button is greyed out).
- [ ] **Deshacer último cierre** → asks for confirmation explaining what happens. After it, the 10 movements are back in REGISTRO, Tornillo Norte's starting balance is 1,000 again, and the tab shows "Aún no hay meses cerrados". A December movement added after the close is still there.

## 8. General
- [ ] **Cost stays hidden until there is one.** The demo has costs, so you see them everywhere. With your real database, which has none: PRODUCTO has no COSTO column, RESUMEN has no COSTO UNITARIO / VALOR INVENTARIO columns or value total (and exports leave them out), and the Dashboard has no VALOR TOTAL INVENTARIO card (TOTAL UNIDADES spans two columns). The product form shows "+ Agregar costo unitario" instead of the field. Saving products without touching the cost keeps it hidden. Adding a cost (that link, or importing a Costo column) makes it all appear.
- [ ] Ctrl+1…5 switch sections, and the active section is highlighted.
- [ ] Closing and reopening with `.venv\Scripts\python main.py` opens your **real** database, empty and untouched by the demo.
