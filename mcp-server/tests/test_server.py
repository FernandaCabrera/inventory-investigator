"""Smoke test: the MCP server lists its tools and answers calls over Streamable HTTP."""

import json

from starlette.testclient import TestClient

from inventory_mcp.server import build_app

HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json",
           "mcp-protocol-version": "2025-06-18"}
TOOLS = {"list_root_causes", "get_count_variances", "get_sku_overview", "get_sku_history", "get_pallet",
         "get_location", "get_po_receipts", "find_unlocated_pallets", "find_unconfirmed_picks",
         "find_adjustment_anomalies", "find_mirror_variances", "screen_root_causes", "propose_adjustment"}


def rpc(client, method, params, id_=1, headers=HEADERS):
    r = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params})
    assert r.status_code == 200, r.text
    return r.json()


def call(client, name, arguments, id_=3):
    res = rpc(client, "tools/call", {"name": name, "arguments": arguments}, id_)["result"]
    assert not res.get("isError"), res
    return json.loads(res["content"][0]["text"])


def test_tools_over_http(monkeypatch):
    monkeypatch.delenv("INV_API_KEY", raising=False)
    with TestClient(build_app(), base_url="http://127.0.0.1:8000") as c:
        rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "test", "version": "0"}})
        tools = rpc(c, "tools/list", {}, 2)["result"]["tools"]
        assert {t["name"] for t in tools} == TOOLS
        screen = call(c, "screen_root_causes", {"sku": "SKU-1021"})
        assert screen["candidates"][0]["cause"] == "LOST_PALLET"
        missing = call(c, "get_pallet", {"lpn": "P-000000"}, 4)
        assert "not found" in missing["error"]
        prop = call(c, "propose_adjustment", {
            "sku": "SKU-4004", "root_cause": "UNCONFIRMED_DISPATCH",
            "explanation": "Order SO-510796 was picked to SHP-01 and never confirmed.", "evidence_refs": ["MV-006164"]}, 5)
        assert prop["status"] == "PENDING_APPROVAL" and prop["posted"] is False


def test_api_key_required(monkeypatch):
    monkeypatch.setenv("INV_API_KEY", "secret")
    with TestClient(build_app(), base_url="http://127.0.0.1:8000") as c:
        assert c.get("/health").status_code == 200
        assert c.post("/mcp", headers=HEADERS, json={}).status_code == 401
        ok = rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "test", "version": "0"}},
                 headers=HEADERS | {"x-api-key": "secret"})
        assert ok["result"]["serverInfo"]["name"] == "inventory-investigator"


def test_api_key_tolerates_spaces_and_logs_rejections(monkeypatch, caplog):
    monkeypatch.setenv("INV_API_KEY", "secret\n")
    with TestClient(build_app(), base_url="http://127.0.0.1:8000") as c:
        init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}
        rpc(c, "initialize", init, headers=HEADERS | {"x-api-key": " secret "})
        r = c.post("/mcp", headers=HEADERS | {"x-api-key": "wrong"}, json={})
        assert r.status_code == 401
        assert c.post("/mcp", headers=HEADERS, json={}).status_code == 401
    text = caplog.text
    assert "5 characters, the server key has 6" in text and "no x-api-key header" in text
    assert "secret" not in text.replace("server key", "")
