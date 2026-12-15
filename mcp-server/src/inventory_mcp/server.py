"""Inventory Investigator MCP server: exposes the warehouse data to Copilot Studio over Streamable HTTP.

Run locally:   python -m inventory_mcp.server            (http://127.0.0.1:8000/mcp)
Env vars:      INV_API_KEY   if set, requests must send header  x-api-key: <value>
               INV_DATA_DIR  folder with the CSV files (defaults to ../data)
               HOST / PORT   bind address (use HOST=0.0.0.0 in a container)

Every tool is read-only. propose_adjustment checks a proposal and returns it PENDING_APPROVAL:
nothing is ever posted to stock by this server.
"""

from __future__ import annotations

import hmac
import logging
import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .warehouse import Warehouse

log = logging.getLogger("inventory_mcp")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

wh = Warehouse()

mcp = MCPServer(
    name="inventory-investigator",
    title="Inventory Investigator warehouse data",
    instructions=(
        "Tools for an inventory analyst agent investigating differences between a wall-to-wall count and the "
        "system. Start with get_count_variances, then for each SKU call screen_root_causes and confirm its leads "
        "with get_sku_history, get_pallet, get_po_receipts or find_mirror_variances. Cite movement, pallet and "
        "count IDs for every claim. Only use cause codes from list_root_causes. Adjustments are never posted: "
        "propose_adjustment returns a proposal that a person must approve."
    ),
    version="0.1.0",
)


def _safe(fn, *args, **kwargs) -> Any:
    try:
        return fn(*args, **kwargs)
    except (KeyError, ValueError) as e:
        return {"error": str(e).strip("'\"")}


@mcp.tool(description="List the 10 allowed root-cause codes with their typical evidence and standard action.")
def list_root_causes() -> list[dict[str, Any]]:
    return wh.list_root_causes()


@mcp.tool(description=(
    "Count results of 30 Nov 2026 summarised per SKU: system vs counted units, variance in units and CAD, "
    "whether it is a whole number of cases. Largest value first. Use min_abs_value to skip small ones."
))
def get_count_variances(min_abs_value: float = 0.0, limit: int = 50) -> dict[str, Any]:
    return wh.get_count_variances(min_abs_value, limit)


@mcp.tool(description=(
    "One SKU: catalogue data (case size, full pallet, pick face, supplier), every count row by location "
    "including recounts and counter notes, and movement totals by type."
))
def get_sku_overview(sku: str) -> dict[str, Any]:
    return _safe(wh.get_sku_overview, sku)


@mcp.tool(description=(
    "Movement history of a SKU: receipts, putaways, replenishments, moves, picks, confirmations, adjustments, "
    "incidents and short-pick reports. Routine picks that were shipped and confirmed are hidden unless "
    "include_routine is true or movement_types is given. Filter by location_id and dates (YYYY-MM-DD)."
))
def get_sku_history(sku: str, movement_types: list[str] | None = None, location_id: str | None = None,
                    date_from: str | None = None, date_to: str | None = None,
                    include_routine: bool = False, limit: int = 100) -> dict[str, Any]:
    return _safe(wh.get_sku_history, sku, movement_types, location_id, date_from, date_to, include_routine, limit)


@mcp.tool(description=(
    "One pallet (LPN, e.g. P-300223): what the system thinks it holds and where, whether it was ever scanned "
    "by RF, whether it was put away, hours since its last movement, all its movements and any count row or "
    "counter note that mentions it."
))
def get_pallet(lpn: str) -> dict[str, Any]:
    return _safe(wh.get_pallet, lpn)


@mcp.tool(description=(
    "One location (e.g. D-04-04-2, RCV-01, SHP-02, TRANSIT-FL07): type, pallets the system has there, "
    "count rows and its latest movements."
))
def get_location(location_id: str) -> dict[str, Any]:
    return _safe(wh.get_location, location_id)


@mcp.tool(description=(
    "Purchase order lines for a SKU (or one line such as PO-24059/1): ordered vs received units, every receipt "
    "with the unit keyed and the device, and red flags: OVER_RECEIVED, SAME_DELIVERY_NOTE_RECEIVED_TWICE, "
    "UOM_MISMATCH, SKU_MISMATCH."
))
def get_po_receipts(sku: str | None = None, po_line: str | None = None) -> dict[str, Any]:
    return _safe(wh.get_po_receipts, sku, po_line)


@mcp.tool(description=(
    "Pallets the system still holds at a receiving dock or on a forklift more than 24 hours after their last "
    "movement, with what the count found at that place."
))
def find_unlocated_pallets() -> list[dict[str, Any]]:
    return wh.find_unlocated_pallets()


@mcp.tool(description="Picks moved to a shipping lane that never got a SHIP_CONFIRM. Optional sku filter.")
def find_unconfirmed_picks(sku: str | None = None) -> Any:
    return _safe(wh.find_unconfirmed_picks, sku)


@mcp.tool(description=(
    "Adjustments posted twice (same SKU, reference and quantity within 60 minutes) and incident reports "
    "that never got a write-off, with the units the note mentions. Optional sku filter."
))
def find_adjustment_anomalies(sku: str | None = None) -> dict[str, Any]:
    return _safe(wh.find_adjustment_anomalies, sku)


@mcp.tool(description=(
    "Other SKUs off by the same units in the opposite direction, and what links them (same pallet label, "
    "location, supplier, counter note). strength: strong, possible or coincidence."
))
def find_mirror_variances(sku: str) -> dict[str, Any]:
    return _safe(wh.find_mirror_variances, sku)


@mcp.tool(description=(
    "Run every check for one SKU and return candidate root causes with the units each one explains, the "
    "signals and evidence IDs behind it, the unexplained remainder and mirror candidates. Leads to verify, "
    "not a verdict."
))
def screen_root_causes(sku: str) -> dict[str, Any]:
    return _safe(wh.screen_root_causes, sku)


@mcp.tool(description=(
    "Check a proposed stock adjustment and return it with status PENDING_APPROVAL (or REJECTED with errors). "
    "Nothing is posted: a person must approve it. lines: [{\"sku\": \"SKU-1001\", \"location_id\": \"D-04-04-2\", "
    "\"qty_units\": -1920, \"lpn\": \"P-300223\", \"reason_code\": \"RELABEL\"}]; negative removes stock. "
    "COUNT_ERROR and UNCONFIRMED_DISPATCH take no lines. evidence_refs must be IDs that exist in the data."
))
def propose_adjustment(sku: str, root_cause: str, explanation: str, evidence_refs: list[str],
                       lines: list[dict[str, Any]] | None = None,
                       secondary_cause: str | None = None) -> dict[str, Any]:
    return _safe(wh.propose_adjustment, sku, root_cause, explanation, evidence_refs, lines, secondary_cause)


class ApiKeyMiddleware(BaseHTTPMiddleware):
    """Requires header x-api-key on every path except /health.

    Spaces or line breaks around the key (a common copy-paste slip) are ignored on both sides.
    A rejected call is logged with what arrived, never the key itself, so
    `az containerapp logs show` tells a missing header from a wrong key.
    """

    def __init__(self, app, api_key: str):
        super().__init__(app)
        self.api_key = api_key.strip()

    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/health":
            return await call_next(request)
        sent = request.headers.get("x-api-key")
        if sent is None or not hmac.compare_digest(sent.strip().encode(), self.api_key.encode()):
            if sent is None:
                why = "no x-api-key header (headers received: " + ", ".join(sorted(request.headers.keys())) + ")"
            else:
                why = f"x-api-key has {len(sent.strip())} characters, the server key has {len(self.api_key)}: wrong key"
            log.warning("401 %s %s: %s", request.method, request.url.path, why)
            return JSONResponse({"error": "unauthorized", "detail": "missing or wrong x-api-key header"},
                                status_code=401)
        return await call_next(request)


def build_app():
    host = os.environ.get("HOST", "127.0.0.1")
    app = mcp.streamable_http_app(stateless_http=True, json_response=True, host=host)

    async def health(_request):
        return JSONResponse({"status": "ok"})

    app.add_route("/health", health)
    key = os.environ.get("INV_API_KEY", "").strip()
    if key:
        app.add_middleware(ApiKeyMiddleware, api_key=key)
        log.info("API key required on /mcp (header x-api-key, %d characters)", len(key))
    else:
        log.warning("INV_API_KEY is not set: /mcp is open to anyone")
    return app


def main() -> None:
    import uvicorn

    uvicorn.run(build_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
