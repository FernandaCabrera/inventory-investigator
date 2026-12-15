# The MCP server

[Español](mcp-server.es.md)

The agent never reads the CSV files directly. It asks this server, the way an analyst would ask the WMS: "show me this pallet", "which picks were never confirmed?", "is anything else off by the same amount?". The server is Python, speaks **MCP over Streamable HTTP**, and is what Copilot Studio connects to as a tool.

Two rules are built into the server, not left to the prompt:

1. **It is read-only.** No tool changes the data. `propose_adjustment` checks a proposal and returns it as `PENDING_APPROVAL`; a person approves it in phase 4.
2. **It cannot see the answer key.** `eval_cases.csv` is never loaded and is left out of the container image, so the agent is graded on causes it found itself.

## The 13 tools

| Tool | Question it answers |
|---|---|
| `list_root_causes` | What are the 10 allowed causes, and what is the standard fix for each? |
| `get_count_variances` | Which SKUs differ after the count, largest value first? |
| `get_sku_overview` | For one SKU: case size, full pallet, pick face, and every count row with the counter's notes |
| `get_sku_history` | Every movement of a SKU. Routine picks that were shipped and confirmed are hidden so the unusual rows stand out |
| `get_pallet` | One LPN: what the system thinks is on it and where, was it ever scanned by RF, was it put away, how long since it last moved |
| `get_location` | One place: pallets the system has there, what the counter found, last movements |
| `get_po_receipts` | Ordered vs received per PO line, and receiving red flags: `OVER_RECEIVED`, `SAME_DELIVERY_NOTE_RECEIVED_TWICE`, `UOM_MISMATCH`, `SKU_MISMATCH` |
| `find_unlocated_pallets` | Pallets stuck at a receiving dock or on a forklift more than 24 hours |
| `find_unconfirmed_picks` | Picks that reached a shipping lane and never got a `SHIP_CONFIRM` |
| `find_adjustment_anomalies` | Adjustments posted twice, and incidents with no write-off (with the units the note mentions) |
| `find_mirror_variances` | Other SKUs off by the same units in the opposite direction, and whether they really share a pallet or a location (`strong`) or only the number (`coincidence`) |
| `screen_root_causes` | Runs all the checks for one SKU and adds up how many units each candidate cause explains, with the evidence IDs and what is left unexplained |
| `propose_adjustment` | Validates a proposed adjustment and returns it for approval. Never posts |

### How `screen_root_causes` works

Think of it as the checklist an experienced analyst runs before forming an opinion. Each check that fires adds a **signal** with the units it explains and the IDs that prove it:

| Check | Cause it points to | Units it explains |
|---|---|---|
| Counter found another product on a pallet label; the receipt matched the PO | `MISLABELED_PALLET` | that count row's difference |
| Same, but the receipt posted a SKU different from the PO line | `WRONG_SKU_RECEIPT` | that count row's difference |
| PO line over-received, same delivery note twice, pallet never scanned by RF | `DUPLICATE_RECEIPT` | minus the phantom pallet |
| Receipt keyed in a unit different from the PO line | `UOM_ERROR` | real units minus recorded units |
| Pallet at a dock or forklift for more than 24 h, RF scanned once, counter found nothing | `LOST_PALLET` | minus the pallet |
| Pick with no `SHIP_CONFIRM` | `UNCONFIRMED_DISPATCH` | minus the picked units |
| Two identical adjustments within 60 minutes | `DUPLICATE_ADJUSTMENT` | the duplicate, reversed |
| Incident with no write-off | `UNRECORDED_DAMAGE` | minus the units in the note |
| Recount matches the system, or a full sealed pallet nobody touched since putaway | `COUNT_ERROR` | that count row's difference |
| What is still missing at the pick face, with SHORT_PICK notes or not a whole case | `UNSCANNED_CONSUMPTION` | the remainder |

The same units are never counted twice (a phantom pallet is a duplicate receipt, not also a lost pallet). Candidates are ranked by the units they explain, so the main cause comes first and a small secondary cause second.

On the 20 planted cases this deterministic baseline names the right main cause, the right secondary cause, explains every unit and cites every evidence ID in the answer key. That is checked in `mcp-server/tests/test_warehouse.py`. It also raises **no** candidate for the 20 SKUs that have no difference.

The agent's job in phase 3 is what rules cannot do: decide which leads matter, explain the story in plain words, spot that CASE-11 and CASE-19 are the same size by coincidence, write the proposal, and say when the evidence is not enough.

### What `propose_adjustment` refuses

- a cause code that is not one of the 10
- evidence IDs that do not exist in the data (the agent cannot invent a movement)
- lines that go the wrong way or adjust more than the difference
- unknown SKUs, locations or pallets, or a quantity of 0
- any stock line for `COUNT_ERROR` or `UNCONFIRMED_DISPATCH`: those are fixed by a recount or by confirming the shipment, not by adjusting stock

It warns when a mislabel or wrong-SKU fix is not a paired transfer that nets to zero, or when part of the difference stays unexplained.

Who approves depends on the gross value of the lines: up to CAD 250 the warehouse supervisor, up to CAD 2,500 the inventory manager, above that the operations manager and the finance controller.

## Run it locally

```bash
pip install -e "./mcp-server[dev]"
inventory-mcp                       # http://127.0.0.1:8000/mcp  and  /health
INV_API_KEY=change-me inventory-mcp # now every call needs the header  x-api-key: change-me
```

| Variable | What it does |
|---|---|
| `INV_API_KEY` | If set, every request except `/health` must send `x-api-key` with this value |
| `INV_DATA_DIR` | Folder with the CSV files (default: `data/` in the repo) |
| `HOST`, `PORT` | Where it listens (use `HOST=0.0.0.0` in a container) |

Try it from another terminal:

```bash
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"screen_root_causes","arguments":{"sku":"SKU-1021"}}}'
```

## Container and deployment

```bash
docker build -t inventory-investigator-mcp .
docker run -p 8000:8000 -e INV_API_KEY=change-me inventory-investigator-mcp
```

CI runs the tests and builds the image on every pull request. On `main` it publishes `ghcr.io/fernandacabrera/inventory-investigator-mcp:latest`. Deploying it to Azure Container Apps is in [deploy-azure.md](deploy-azure.md).
