# Inventory Investigator: un agente de IA que descubre por qué el stock no cuadra

[English](README.md) · [![CI](https://github.com/FernandaCabrera/inventory-investigator/actions/workflows/ci.yml/badge.svg)](https://github.com/FernandaCabrera/inventory-investigator/actions/workflows/ci.yml)

**Después de un inventario, una analista pasa horas revisando transacciones para explicar cada diferencia. Inventory Investigator hace esa búsqueda, muestra la evidencia y propone el ajuste. Una persona sigue aprobando cada ajuste.**

El sistema dice 1.920 latas de tomate picado. El contador encuentra cero. ¿Se las robaron? ¿Se despacharon sin confirmar? ¿Se recepcionaron dos veces? ¿O están ahí mismo con la etiqueta equivocada? Inventory Investigator es un agente hecho en **Microsoft Copilot Studio** que va a:

1. **Leer el conteo** y elegir las diferencias que vale la pena investigar.
2. **Revisar la historia** del SKU con un **servidor MCP** propio: recepciones, ubicaciones, picks, despachos, ajustes, incidentes y escaneos de pallets.
3. **Nombrar la causa raíz** entre 10 posibles, con los movimientos y pallets que la prueban, y detectar **diferencias espejo** (un SKU falta y otro sobra en la misma cantidad).
4. **Proponer el ajuste** y esperar a que una persona lo apruebe. Nunca contabiliza nada solo.

> Estado: **fase 2, servidor MCP.** Un set de datos de bodega realista y determinista, con 20 diferencias plantadas y la respuesta conocida de cada una, y un servidor MCP de solo lectura con 13 herramientas de investigación. El agente en Copilot Studio viene después. Hecho mientras preparo la certificación Microsoft **AB-620 AI Agent Builder**. Todos los datos son ficticios.

## Por qué estas causas

Salen de trabajo real como analista de inventario en una bodega de alimentos: producto pickeado y consumido sin escanear, pallets etiquetados con otro SKU, pallets que quedan sin ubicación, camiones que salen sin confirmar el despacho, cajas digitadas como unidades y ajustes hechos dos veces.

| Código | Qué pasó | Huella en los datos |
|---|---|---|
| `UNSCANNED_CONSUMPTION` | Se sacó o consumió sin escanear | Unidades sueltas, avisos SHORT_PICK, nada más lo explica |
| `MISLABELED_PALLET` | La etiqueta dice un SKU y el pallet trae otro | Par espejo; el otro SKU aparece en ese LPN; la recepción calzaba con la OC |
| `LOST_PALLET` | Pallet sin ubicación real | LPN pegado en el andén o en una grúa, nunca ubicado ni bajado |
| `UNCONFIRMED_DISPATCH` | El camión salió y nadie confirmó | PICK sin SHIP_CONFIRM, stock pegado en el andén de despacho |
| `UOM_ERROR` | Cajas digitadas como unidades o al revés | Unidad de la recepción distinta a la de la OC |
| `DUPLICATE_ADJUSTMENT` | Mismo ajuste hecho dos veces | Dos ADJUST idénticos con minutos de diferencia |
| `DUPLICATE_RECEIPT` | Misma entrega recepcionada dos veces | Línea de OC al 200%, misma guía, pallet fantasma nunca escaneado |
| `WRONG_SKU_RECEIPT` | Recepcionado con el producto equivocado | SKU de la recepción distinto al de la OC; par espejo |
| `UNRECORDED_DAMAGE` | Dañado o vencido sin dar de baja | INCIDENT sin ADJUST |
| `COUNT_ERROR` | El sistema tenía razón, el contador no | El reconteo calza, o pallet completo sellado que nadie tocó |

## Los 20 casos de evaluación

Dos casos por causa. Dos pares espejo (CASE-03/04 y CASE-15/16), un señuelo que parece espejo pero no lo es (CASE-11 y CASE-19) y tres casos ambiguos con causa principal y secundaria. La tabla completa está en el [README en inglés](README.md#the-20-evaluation-cases) y la evidencia de cada caso en [`data/eval_cases.csv`](data/eval_cases.csv).

## Los datos

Una bodega de distribución de alimentos ficticia: 40 SKU (ambiente, refrigerado, congelado), 347 ubicaciones, 285 pallets, unos 6.900 movimientos en dos meses y un conteo completo el 30 nov 2026. Cada columna está explicada en lenguaje simple en el [diccionario de datos](docs/data-dictionary.es.md).

## El servidor MCP

13 herramientas de solo lectura que el agente usa como una analista consulta el WMS: diferencias del conteo, historia del SKU, consulta de pallets y ubicaciones, alertas de recepción contra la OC, pallets sin ubicar, picks sin confirmar, ajustes duplicados, diferencias espejo, una revisión de causas que suma cuántas unidades explica cada una, y `propose_adjustment`, que valida la corrección y la deja **esperando aprobación de una persona**. El servidor nunca carga la pauta. Detalle en [docs/mcp-server.es.md](docs/mcp-server.es.md) y despliegue en [docs/deploy-azure.md](docs/deploy-azure.md).

## Cómo correrlo

```bash
python scripts/generate_data.py      # regenera ./data (solo biblioteca estándar, semilla fija)
pip install -r requirements-dev.txt
pytest -q                            # 63 pruebas: datos + servidor MCP
inventory-mcp                        # servidor MCP en http://127.0.0.1:8000/mcp
```

Las pruebas demuestran que los datos dicen lo mismo que la pauta: el stock del sistema calza con la historia de movimientos, solo los 20 SKU plantados tienen diferencia, el generador siempre entrega los mismos archivos y cada causa dejó su propia huella.

## Próximos pasos

- [x] Fase 1: datos deterministas, 20 casos con causa conocida, diccionario de datos, pruebas
- [x] Fase 2: servidor MCP (Python, Streamable HTTP), 13 herramientas de solo lectura, imagen Docker, CI
- [x] Fase 3: agente en Copilot Studio conectado al servidor MCP ([instrucciones](copilot-studio/agent-instructions.md))
- [ ] Fase 4: aprobación humana de ajustes con Approvals + Dataverse ([guía paso a paso](docs/approval-flow.es.md)), y luego evaluación contra los 20 casos

## Licencia

MIT. Todos los datos son ficticios.
