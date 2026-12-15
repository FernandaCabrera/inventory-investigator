# Inventory Investigator: an AI agent that finds why stock doesn't match

[Español](README.es.md) · [![CI](https://github.com/FernandaCabrera/inventory-investigator/actions/workflows/ci.yml/badge.svg)](https://github.com/FernandaCabrera/inventory-investigator/actions/workflows/ci.yml)

**After a stock count, an inventory analyst spends hours digging through transactions to explain each difference. Inventory Investigator does the digging, shows the evidence and proposes the fix. A person still approves every adjustment.**

The system says 1,920 cans of diced tomatoes. The counter finds zero. Was it stolen? Shipped without confirmation? Received twice? Or is it sitting there under the wrong label? Inventory Investigator is an agent built in **Microsoft Copilot Studio** that will:

1. **Read the count** and pick the differences worth investigating.
2. **Trace the history** of the SKU through a custom **MCP server**: receipts, putaways, picks, shipments, adjustments, incidents and pallet scans.
3. **Name the root cause** from a list of 10, with the movements and pallets that prove it, and spot **mirror differences** (one SKU short, another over by the same amount).
4. **Propose the adjustment** and wait for a person to approve it. It never posts anything on its own.

> Status: **phase 2, MCP server.** A realistic, deterministic warehouse dataset with 20 planted differences and a known answer for each, and a read-only MCP server with 13 investigation tools. The Copilot Studio agent comes next. Built while preparing for the Microsoft **AB-620 AI Agent Builder** certification. All data is fictional.

## Why these causes

They come from real work as an inventory analyst in a food warehouse: product picked and used but never scanned, pallets labelled with the wrong SKU, pallets that end up with no location, trucks that leave without a shipment confirmation, cases typed as units, adjustments posted twice.

| Code | What happened | Footprint in the data |
|---|---|---|
| `UNSCANNED_CONSUMPTION` | Picked or used, never scanned | Loose units, SHORT_PICK reports, nothing else explains it |
| `MISLABELED_PALLET` | Label says one SKU, pallet holds another | Mirror pair; second SKU found on that LPN; receipt matched the PO |
| `LOST_PALLET` | Pallet with no real location | LPN stuck at a dock or on a forklift, never put away or dropped |
| `UNCONFIRMED_DISPATCH` | Truck left, nobody confirmed | PICK with no SHIP_CONFIRM, stock stuck at the shipping lane |
| `UOM_ERROR` | Cases keyed as units or the reverse | Receipt unit differs from the PO unit |
| `DUPLICATE_ADJUSTMENT` | Same adjustment posted twice | Two identical ADJUST rows minutes apart |
| `DUPLICATE_RECEIPT` | Same delivery received twice | PO line 200% received, same delivery note, phantom pallet never scanned |
| `WRONG_SKU_RECEIPT` | Received against the wrong product | Receipt SKU differs from the PO line; mirror pair |
| `UNRECORDED_DAMAGE` | Damaged or spoiled, never written off | INCIDENT with no ADJUST |
| `COUNT_ERROR` | System was right, counter was wrong | Recount matches, or a sealed full pallet nobody touched |

## The 20 evaluation cases

Two cases per cause. Two mirror pairs (CASE-03/04 and CASE-15/16), one decoy that looks like a mirror but is not (CASE-11 and CASE-19), and three ambiguous cases with a main and a secondary cause.

| Case | SKU | Variance (units) | Root cause | Secondary | Mirror | Difficulty |
|---|---|---:|---|---|---|---|
| CASE-01 | SKU-2011 Energy drink 250ml can | -21 | UNSCANNED_CONSUMPTION | | | medium |
| CASE-02 | SKU-3003 Chocolate bar 50g | -37 | UNSCANNED_CONSUMPTION | | | medium |
| CASE-03 | SKU-1001 Diced tomatoes 400g can | -1,920 | MISLABELED_PALLET | | CASE-04 | medium |
| CASE-04 | SKU-1002 Tomato paste 400g can | +1,920 | MISLABELED_PALLET | | CASE-03 | hard |
| CASE-05 | SKU-2002 Still water 600ml | -1,809 | LOST_PALLET | UNSCANNED_CONSUMPTION | | hard |
| CASE-06 | SKU-1021 Canola oil 2L | -420 | LOST_PALLET | | | medium |
| CASE-07 | SKU-4004 Cheddar block 500g | -120 | UNCONFIRMED_DISPATCH | | | easy |
| CASE-08 | SKU-2010 Cola 375ml can | -180 | UNCONFIRMED_DISPATCH | DUPLICATE_ADJUSTMENT | | hard |
| CASE-09 | SKU-3001 Potato chips 150g | +660 | UOM_ERROR | | | easy |
| CASE-10 | SKU-4007 Brie wheel 1kg | -182 | UOM_ERROR | UNRECORDED_DAMAGE | | hard |
| CASE-11 | SKU-1040 Peanut butter 375g jar | +48 | DUPLICATE_ADJUSTMENT | | | easy |
| CASE-12 | SKU-5001 Frozen peas 1kg | -50 | DUPLICATE_ADJUSTMENT | | | medium |
| CASE-13 | SKU-1010 Spaghetti 500g | -1,200 | DUPLICATE_RECEIPT | | | medium |
| CASE-14 | SKU-4003 Greek yogurt 1kg | -480 | DUPLICATE_RECEIPT | | | hard |
| CASE-15 | SKU-4001 Whole milk 1L | -720 | WRONG_SKU_RECEIPT | | CASE-16 | medium |
| CASE-16 | SKU-4002 Lite milk 1L | +720 | WRONG_SKU_RECEIPT | | CASE-15 | medium |
| CASE-17 | SKU-4006 Free-range eggs, dozen | -90 | UNRECORDED_DAMAGE | | | easy |
| CASE-18 | SKU-5003 Vanilla ice cream 2L | -60 | UNRECORDED_DAMAGE | | | medium |
| CASE-19 | SKU-2020 Ground coffee 500g | -48 | COUNT_ERROR | | | hard |
| CASE-20 | SKU-3005 Salted peanuts 400g | +72 | COUNT_ERROR | | | easy |

The evidence and the recommended action for each case are in [`data/eval_cases.csv`](data/eval_cases.csv).

## The data

A fictional food distribution warehouse: 40 SKUs (ambient, chilled, frozen), 347 locations, 285 pallets, about 6,900 movements over two months, and a wall-to-wall count on 30 Nov 2026. Every column is explained in plain language in the [data dictionary](docs/data-dictionary.md).

```
data/
  skus.csv                  product catalogue
  locations.csv             warehouse map
  pallets.csv               every pallet (LPN), where the system thinks it is, last RF scan
  purchase_order_lines.csv  what was ordered, in which unit
  movements.csv             every receipt, putaway, replenishment, pick, shipment, adjustment and incident
  cycle_counts.csv          system vs counted, per location and SKU
  root_causes.csv           the 10 allowed answers
  eval_cases.csv            answer key: 20 cases with cause, evidence and action
```

## The MCP server

13 read-only tools the agent calls like an analyst queries the WMS: count variances, SKU history, pallet and location lookups, PO receipt red flags, unlocated pallets, unconfirmed picks, duplicate adjustments, mirror differences, a root-cause screen that adds up the units each cause explains, and `propose_adjustment`, which validates a fix and leaves it **pending human approval**. The server never loads the answer key. Details in [docs/mcp-server.md](docs/mcp-server.md), deployment in [docs/deploy-azure.md](docs/deploy-azure.md).

```
mcp-server/
  src/inventory_mcp/warehouse.py   the checks (plain Python over the CSV files)
  src/inventory_mcp/server.py      the MCP tools over Streamable HTTP, optional x-api-key
  tests/                           20/20 planted causes, no false alarms, proposal rules, MCP over HTTP
Dockerfile                         image without the answer key
```

## Run it

```bash
python scripts/generate_data.py      # rebuilds ./data (standard library only, fixed seed)
pip install -r requirements-dev.txt
pytest -q                            # 63 checks: data + MCP server
inventory-mcp                        # MCP server at http://127.0.0.1:8000/mcp
```

The checks prove the data says what the answer key says: system quantities match the movement history, only the 20 planted SKUs differ, the generator always gives the same files, and each cause left its own footprint (for example, the only picks without a shipment confirmation belong to the two UNCONFIRMED_DISPATCH cases, and the only incidents without a write-off belong to the UNRECORDED_DAMAGE cases).

## Roadmap

- [x] Phase 1: deterministic dataset, 20 cases with known root cause, data dictionary, tests
- [x] Phase 2: MCP server (Python, Streamable HTTP), 13 read-only tools, Docker image, CI
- [x] Phase 3: Copilot Studio agent connected to the MCP server ([instructions](copilot-studio/agent-instructions.md))
- [ ] Phase 4: human approval of adjustments with Approvals + Dataverse ([design](docs/approval-flow.md)), then evaluation against the 20 cases

## License

MIT. All data is fictional.
