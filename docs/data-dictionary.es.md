# Diccionario de datos

[English](data-dictionary.md)

Los datos describen una **bodega de distribución de alimentos** ficticia (abarrotes, bebidas, snacks, lácteos refrigerados y congelados). Abre con stock el **30 sep 2026**, trabaja de lunes a sábado hasta el **28 nov 2026** y hace un **conteo completo (wall-to-wall) el lunes 30 nov 2026 a las 06:00**, antes de cualquier movimiento de ese día.

Todo lo genera `scripts/generate_data.py` con una semilla fija, así que siempre sale igual. Nombres, proveedores y precios son inventados. Las cantidades van siempre en **unidades** (`qty_units`) salvo que la columna diga otra cosa.

| Archivo | Piénsalo como | Filas |
|---|---|---|
| `skus.csv` | El catálogo de productos | 40 |
| `locations.csv` | El mapa de la bodega | 347 |
| `pallets.csv` | El carnet de identidad de cada pallet (LPN) | 285 |
| `purchase_order_lines.csv` | Lo que le pedimos a los proveedores | 127 |
| `movements.csv` | El diario de vida: cada escaneo y cada transacción digitada | ~6.900 |
| `cycle_counts.csv` | Lo que vieron los contadores en la estantería | 164 |
| `root_causes.csv` | Las 10 explicaciones posibles | 10 |
| `eval_cases.csv` | La pauta de respuestas de 20 diferencias | 20 |

## skus.csv: el catálogo

| Columna | Significado |
|---|---|
| `sku` | Código del producto, por ejemplo `SKU-1001` |
| `description` | Nombre del producto |
| `category` | Dry grocery, Beverages, Snacks, Chilled dairy, Frozen |
| `temperature` | AMBIENT, CHILLED o FROZEN. Define dónde se guarda |
| `case_qty` | Unidades por caja (una lata es una unidad, la caja de 24 latas es un case) |
| `cases_per_pallet` | Cajas en un pallet completo tal como lo manda el proveedor |
| `unit_cost` | Costo de una unidad en CAD |
| `supplier_id`, `supplier_name` | Quién lo provee |

## locations.csv: el mapa

Las ubicaciones se leen como una dirección: `D-03-07-2` = zona **D**, pasillo **03**, módulo **07**, nivel **2**.

| Columna | Significado |
|---|---|
| `location_type` | `PICKFACE` (nivel 0, la repisa de donde sacan los pickeadores; una por SKU), `RESERVE` (rack niveles 1-3, un pallet cada una), `DOCK_IN` (andenes de recepción RCV-01/02), `DOCK_OUT` (andenes de despacho SHP-01/02), `TRANSIT` (una grúa horquilla, virtual), `DAMAGE` (jaula de dañados) |
| `zone` | D = seco/ambiente, C = refrigerado, F = congelado, DOCK, TRANSIT, DAMAGE |
| `aisle`, `bay`, `level` | Partes de la dirección (vacías en andenes y lugares virtuales) |
| `pickface_sku` | En un pickface, el SKU que vive ahí |
| `is_virtual` | `Y` si no es una repisa real (grúas) |

## pallets.csv: los carnets de pallet

Cada pallet recibe una etiqueta con un LPN (la "patente" del pallet) al recepcionarlo.

| Columna | Significado |
|---|---|
| `lpn` | ID del pallet, por ejemplo `P-300221` |
| `sku`, `qty_units` | Lo que el **sistema** cree que trae el pallet |
| `location_id` | Dónde el **sistema** cree que está ahora |
| `status` | `RECEIVED` (sigue en el andén), `STORED` (en rack), `IN_TRANSIT` (arriba de una grúa), `REPLENISHED` (se vació en el pickface) |
| `received_at`, `po_reference`, `delivery_note` | Cuándo llegó, contra qué línea de OC y qué guía de despacho |
| `last_scan_at`, `last_scan_location`, `last_scan_user` | Última vez que alguien escaneó su etiqueta con pistola RF. Vacío = nunca se escaneó con RF |

## purchase_order_lines.csv: lo que pedimos

| Columna | Significado |
|---|---|
| `po_id`, `line_no` | Número de OC y línea. Los movimientos la nombran como `PO-24063/1` |
| `supplier_id`, `sku` | Quién y qué |
| `uom`, `qty_ordered` | Unidad del pedido: `CS` (cajas) o `EA` (unidades) y cuántas |
| `order_date`, `expected_date` | Cuándo se pidió y cuándo debía llegar |

## movements.csv: el diario de vida

Una fila por transacción, en orden de tiempo. Cada fila mueve `qty_units` desde `from_location` hacia `to_location`. Si `from_location` está vacío, el stock entra a la bodega; si `to_location` está vacío, sale.

| `movement_type` | Qué pasó | ¿Cambia el stock? |
|---|---|---|
| `RECEIPT` | Recepción de un pallet en el andén contra una línea de OC | Sí, entra en RCV |
| `PUTAWAY` | El pallet va del andén a un rack | Lo mueve |
| `REPLEN` | Un pallet completo se vacía en el pickface | Lo mueve |
| `MOVE` | Pallet movido entre lugares (incluso a una grúa) | Lo mueve |
| `PICK` | Unidades sacadas del pickface al andén de despacho para un pedido | Lo mueve |
| `SHIP_CONFIRM` | Se confirma el despacho; el stock sale del andén | Sí, sale |
| `ADJUST` | Ajuste manual (`reason_code` DAMAGE, FOUND...) | Sí |
| `INCIDENT` | Alguien reportó un problema (daño, derrame, temperatura). Solo una nota, `qty_units` = 0 | No |
| `SHORT_PICK` | El pickeador reportó que la repisa tenía menos de lo que decía la pistola. Solo una nota | No |

| Columna | Significado |
|---|---|
| `movement_id`, `timestamp` | ID y fecha-hora |
| `sku`, `qty_units` | Producto y unidades movidas (siempre positivas) |
| `from_location`, `to_location` | Desde dónde y hacia dónde |
| `lpn` | Pallet involucrado, si hay |
| `reference` | Línea de OC en recepciones, pedido (`SO-...`) en picks y despachos, incidente (`INC-...`) o ticket (`ADJ-...`) en ajustes |
| `delivery_note` | Guía de despacho del proveedor en recepciones |
| `uom_entered`, `qty_entered` | Lo que la persona digitó: unidad (`CS`/`EA`) y número. En `ADJUST`, la cantidad con signo |
| `reason_code` | Motivo del ajuste |
| `user`, `device` | Quién y con qué: `RF-xx` es pistola de escaneo, `DESKTOP-...` es digitado en computador sin escanear |
| `notes` | Texto libre |

## cycle_counts.csv: lo que vieron los contadores

Una fila por ubicación y SKU que el sistema o el contador tenían el 30 nov.

| Columna | Significado |
|---|---|
| `count_type` | `CYCLE` = conteo principal; `RECOUNT` = segundo conteo del mismo lugar, más tarde |
| `location_id`, `sku`, `lpn` | Qué se contó y la(s) etiqueta(s) de pallet en ese lugar |
| `system_qty` | Lo que decía el sistema |
| `counted_qty` | Lo que encontró el contador |
| `variance_units` | `counted_qty - system_qty`. Negativo = falta, positivo = sobra |
| `counted_by`, `counter_note` | Quién contó y qué anotó |

Para la diferencia total de un SKU se suman sus filas `CYCLE`.

## root_causes.csv: las 10 explicaciones

| Código | En simple | Huella principal |
|---|---|---|
| `UNSCANNED_CONSUMPTION` | Alguien sacó producto y no lo escaneó | Unidades sueltas, avisos SHORT_PICK, nada más lo explica |
| `MISLABELED_PALLET` | La etiqueta dice un producto y el pallet trae otro | Par espejo; el otro SKU aparece en ese LPN; la recepción calzaba con la OC |
| `LOST_PALLET` | El pallet no tiene ubicación real | LPN pegado en el andén o en una grúa, sin putaway ni bajada |
| `UNCONFIRMED_DISPATCH` | El camión salió pero nadie confirmó | PICK sin SHIP_CONFIRM, stock pegado en SHP |
| `UOM_ERROR` | Cajas digitadas como unidades o al revés | Unidad de la recepción distinta a la de la OC |
| `DUPLICATE_ADJUSTMENT` | El mismo ajuste se hizo dos veces | Dos ADJUST idénticos con minutos de diferencia |
| `DUPLICATE_RECEIPT` | La misma entrega se recepcionó dos veces | Línea de OC al 200%, misma guía, la segunda digitada en computador |
| `WRONG_SKU_RECEIPT` | Se recepcionó con el producto equivocado | SKU de la recepción distinto al de la OC; par espejo |
| `UNRECORDED_DAMAGE` | Se dañó o venció y nadie lo dio de baja | INCIDENT sin ADJUST |
| `COUNT_ERROR` | El sistema tenía razón, el contador se equivocó | El reconteo calza, o pallet completo sellado que nadie tocó |

## eval_cases.csv: la pauta

No es para el agente: contra esto se corrigen sus respuestas.

| Columna | Significado |
|---|---|
| `case_id`, `sku`, `description` | La diferencia a investigar |
| `system_qty`, `counted_qty`, `variance_units`, `variance_value` | Totales del SKU según el conteo `CYCLE`; valor en CAD |
| `root_cause` | Causa principal (uno de los 10 códigos) |
| `secondary_cause` | Una segunda causa, más chica, en los casos ambiguos |
| `mirror_case_id` | La otra mitad de un par espejo (un SKU falta y otro sobra en las mismas unidades) |
| `difficulty` | easy, medium, hard |
| `evidence` | Los hechos en los datos que prueban la causa |
| `evidence_refs` | IDs de movimientos, pallets o ubicaciones detrás de esa evidencia |
| `recommended_action` | Qué haría un buen analista. Nada se ajusta sin aprobación de una persona |
