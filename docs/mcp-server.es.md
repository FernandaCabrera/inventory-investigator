# El servidor MCP

[English](mcp-server.md)

El agente nunca lee los CSV directamente. Le pregunta a este servidor, como una analista le pregunta al WMS: "muéstrame este pallet", "¿qué picks nunca se confirmaron?", "¿hay otro SKU descuadrado por la misma cantidad?". El servidor está hecho en Python, habla **MCP por Streamable HTTP** y es lo que Copilot Studio conecta como herramienta.

Dos reglas viven en el servidor, no en el prompt:

1. **Solo lectura.** Ninguna herramienta cambia los datos. `propose_adjustment` revisa una propuesta y la devuelve como `PENDING_APPROVAL`; una persona la aprueba en la fase 4.
2. **No puede ver la pauta.** `eval_cases.csv` nunca se carga y queda fuera de la imagen del contenedor, así el agente se evalúa con causas que encontró solo.

## Las 13 herramientas

| Herramienta | Pregunta que responde |
|---|---|
| `list_root_causes` | ¿Cuáles son las 10 causas permitidas y cuál es la corrección estándar de cada una? |
| `get_count_variances` | ¿Qué SKU tienen diferencia después del conteo, de mayor a menor valor? |
| `get_sku_overview` | Un SKU: unidades por caja, pallet completo, ubicación de picking y cada fila del conteo con las notas del contador |
| `get_sku_history` | Todos los movimientos de un SKU. Oculta los picks rutinarios que se despacharon y confirmaron, para que resalte lo raro |
| `get_pallet` | Un LPN: qué cree el sistema que tiene y dónde, si alguna vez se escaneó con RF, si se ubicó, cuántas horas lleva sin moverse |
| `get_location` | Una ubicación: pallets que el sistema tiene ahí, qué encontró el contador, últimos movimientos |
| `get_po_receipts` | Pedido vs recibido por línea de OC y alertas de recepción: `OVER_RECEIVED`, `SAME_DELIVERY_NOTE_RECEIVED_TWICE`, `UOM_MISMATCH`, `SKU_MISMATCH` |
| `find_unlocated_pallets` | Pallets pegados en el andén de recepción o en una grúa por más de 24 horas |
| `find_unconfirmed_picks` | Picks que llegaron al andén de despacho y nunca tuvieron `SHIP_CONFIRM` |
| `find_adjustment_anomalies` | Ajustes hechos dos veces e incidentes sin baja (con las unidades que dice la nota) |
| `find_mirror_variances` | Otros SKU descuadrados por la misma cantidad al revés, y si de verdad comparten pallet o ubicación (`strong`) o solo el número (`coincidence`) |
| `screen_root_causes` | Corre todas las revisiones para un SKU y suma cuántas unidades explica cada causa candidata, con los IDs de evidencia y lo que queda sin explicar |
| `propose_adjustment` | Valida un ajuste propuesto y lo deja esperando aprobación. Nunca lo contabiliza |

### Cómo funciona `screen_root_causes`

Es la lista de chequeo que una analista con experiencia revisa antes de opinar. Cada revisión que se cumple agrega una **señal** con las unidades que explica y los IDs que la prueban (la tabla completa está en la [versión en inglés](mcp-server.md#how-screen_root_causes-works)). Las mismas unidades nunca se cuentan dos veces: un pallet fantasma es una recepción duplicada, no además un pallet perdido. Las candidatas se ordenan por unidades explicadas, así la causa principal sale primero y la secundaria después.

En los 20 casos plantados, esta base determinista acierta la causa principal, la secundaria, explica todas las unidades y cita todos los IDs de evidencia de la pauta. Eso se prueba en `mcp-server/tests/test_warehouse.py`. Además **no** levanta ninguna candidata en los 20 SKU sin diferencia.

El trabajo del agente en la fase 3 es lo que las reglas no hacen: decidir qué pista importa, contar la historia en palabras simples, darse cuenta de que CASE-11 y CASE-19 tienen el mismo tamaño por coincidencia, redactar la propuesta y decir cuando la evidencia no alcanza.

### Qué rechaza `propose_adjustment`

- un código de causa que no sea uno de los 10
- IDs de evidencia que no existen en los datos (el agente no puede inventar un movimiento)
- líneas que van al revés o ajustan más que la diferencia
- SKU, ubicaciones o pallets desconocidos, o cantidad 0
- cualquier línea de stock para `COUNT_ERROR` o `UNCONFIRMED_DISPATCH`: esas se corrigen con un reconteo o confirmando el despacho, no ajustando stock

Avisa cuando la corrección de un pallet mal etiquetado o de un SKU equivocado no es una transferencia pareada que suma cero, o cuando parte de la diferencia queda sin explicar.

Quién aprueba depende del valor bruto de las líneas: hasta CAD 250 el supervisor de bodega, hasta CAD 2.500 el jefe de inventario, sobre eso el gerente de operaciones y el controller de finanzas.

## Correrlo en tu computador

```bash
pip install -e "./mcp-server[dev]"
inventory-mcp                       # http://127.0.0.1:8000/mcp  y  /health
INV_API_KEY=cambiame inventory-mcp  # ahora cada llamada necesita el header  x-api-key: cambiame
```

`INV_DATA_DIR` cambia la carpeta de los CSV y `HOST`/`PORT` dónde escucha. Para contenedor y Azure, ver la [versión en inglés](mcp-server.md#container-and-deployment) y [deploy-azure.md](deploy-azure.md).
