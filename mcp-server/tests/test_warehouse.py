"""The checks behind the tools: every planted cause is found, nothing else is flagged, proposals never post."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from inventory_mcp.warehouse import Warehouse

DATA = Path(__file__).resolve().parents[2] / "data"
with (DATA / "eval_cases.csv").open(encoding="utf-8") as f:
    CASES = list(csv.DictReader(f))

wh = Warehouse(DATA)


def test_answer_key_is_not_loaded():
    assert not any("eval" in name for name in vars(wh))
    assert "eval_cases" not in str(wh.__dict__.keys())


def test_variances_match_the_answer_key():
    v = wh.get_count_variances()
    assert v["skus_with_variance"] == len(CASES) == 20
    got = {s["sku"]: s["variance_units"] for s in v["variances"]}
    assert got == {c["sku"]: int(c["variance_units"]) for c in CASES}
    values = [abs(s["variance_value"]) for s in v["variances"]]
    assert values == sorted(values, reverse=True)


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_screening_finds_the_planted_cause(case):
    r = wh.screen_root_causes(case["sku"])
    causes = [c["cause"] for c in r["candidates"] if c["explained_units"]]
    assert causes[0] == case["root_cause"]
    assert causes[1:] == ([case["secondary_cause"]] if case["secondary_cause"] else [])
    assert r["unexplained_units"] == 0
    refs = {ref for c in r["candidates"] for ref in c["refs"]}
    assert set(case["evidence_refs"].split(";")) <= refs


def test_no_candidates_for_skus_without_variance():
    for sku in wh.skus:
        if wh.variance_summary(sku)["variance_units"] == 0:
            assert wh.screen_root_causes(sku)["candidates"] == [], sku


def test_mirrors_strong_for_real_pairs_and_coincidence_for_the_decoy():
    by_sku = {c["sku"]: c for c in CASES}
    for case in CASES:
        mirrors = {m["sku"]: m["strength"] for m in wh.find_mirror_variances(case["sku"])["candidates"]}
        strong = {s for s, st in mirrors.items() if st == "strong"}
        expected = {by_sku_c["sku"] for by_sku_c in CASES if by_sku_c["case_id"] == case["mirror_case_id"]}
        assert strong == expected, case["case_id"]
    assert wh.find_mirror_variances("SKU-1040")["candidates"][0]["strength"] == "coincidence"  # CASE-11 vs CASE-19
    assert by_sku["SKU-1040"]["mirror_case_id"] == ""


def test_exception_finders():
    assert {p["lpn"] for p in wh.find_unlocated_pallets()} == {"P-300206", "P-300214", "P-300238"}
    assert {p["movement_id"] for p in wh.find_unconfirmed_picks()} == {"MV-006164", "MV-006458"}
    a = wh.find_adjustment_anomalies()
    assert {d["duplicate"]["movement_id"] for d in a["duplicate_adjustments"]} == {"MV-005141", "MV-005395", "MV-005779"}
    assert {i["reference"]: i["estimated_units_lost"] for i in a["incidents_without_write_off"]} == \
        {"INC-3008": 90, "INC-3009": 2, "INC-3010": 60}


def test_po_receipts_flags():
    flags = lambda line: {f["flag"] for f in wh.get_po_receipts(po_line=line)["lines"][0]["flags"]}
    assert flags("PO-24059/1") == {"OVER_RECEIVED", "SAME_DELIVERY_NOTE_RECEIVED_TWICE"}
    assert flags("PO-24055/1") == {"UOM_MISMATCH"}
    assert flags("PO-24067/1") == {"SKU_MISMATCH"}
    assert flags("PO-24001/1") == set()
    # the wrong-SKU receipt shows up when asking about either SKU
    assert "PO-24067/1" in {l["po_line"] for l in wh.get_po_receipts(sku="SKU-4001")["lines"]}


def test_pallet_and_location():
    p = wh.get_pallet("p-300214")
    assert p["ever_scanned_by_rf"] is False and p["has_putaway"] is False and p["location_type"] == "DOCK_IN"
    assert wh.get_pallet("P-300241")["is_full_pallet"] is True
    loc = wh.get_location("D-04-04-2")
    assert {c["sku"] for c in loc["count_rows"]} == {"SKU-1001", "SKU-1002"}
    with pytest.raises(KeyError):
        wh.get_pallet("P-999999")


def test_history_hides_routine_picks():
    h = wh.get_sku_history("SKU-4004")
    types = {m["movement_type"] for m in h["movements"]}
    assert "SHIP_CONFIRM" not in types
    assert [m["movement_id"] for m in h["movements"] if m["movement_type"] == "PICK"] == ["MV-006164"]
    assert h["routine_rows_hidden"] > 0
    full = wh.get_sku_history("SKU-4004", include_routine=True, limit=10_000)
    assert full["rows_matching"] == h["rows_matching"] + h["routine_rows_hidden"]


# ---------------------------------------------------------------- proposals
def test_valid_proposal_waits_for_approval():
    p = wh.propose_adjustment(
        "SKU-5001", "DUPLICATE_ADJUSTMENT", "Adjustment ADJ-8841 (+50 found) was posted twice two minutes apart.",
        ["MV-005394", "MV-005395"], [{"location_id": "F-01-01-0", "qty_units": -50}])
    assert p["status"] == "PENDING_APPROVAL" and p["posted"] is False and p["requires_human_approval"]
    assert p["approver_role"] == "Warehouse supervisor" and p["errors"] == [] and p["warnings"] == []
    assert p["proposal_id"].startswith("PROP-")


def test_paired_transfer_and_approval_level():
    p = wh.propose_adjustment(
        "SKU-1001", "MISLABELED_PALLET", "Pallet P-300223 was received as diced tomatoes but holds tomato paste.",
        ["MV-005284", "P-300223", "CC-0101"],
        [{"location_id": "D-04-04-2", "lpn": "P-300223", "qty_units": -1920},
         {"sku": "SKU-1002", "location_id": "D-04-04-2", "lpn": "P-300223", "qty_units": 1920}])
    assert p["status"] == "PENDING_APPROVAL" and p["net_units"] == 0 and p["warnings"] == []
    assert p["approver_role"] == "Operations manager and finance controller"  # 2,112 + 2,400 CAD gross


@pytest.mark.parametrize("kwargs, error", [
    ({"evidence_refs": ["MV-999999"]}, "evidence not found"),
    ({"root_cause": "THEFT"}, "not one of"),
    ({"lines": [{"location_id": "F-01-01-0", "qty_units": 50}]}, "wrong way"),
    ({"lines": [{"location_id": "F-01-01-0", "qty_units": -500}]}, "more than the variance"),
    ({"lines": [{"location_id": "NOWHERE", "qty_units": -50}]}, "location NOWHERE not found"),
    ({"root_cause": "COUNT_ERROR"}, "needs no stock adjustment"),
    ({"lines": []}, "add at least one"),
])
def test_bad_proposals_are_rejected(kwargs, error):
    args = {"sku": "SKU-5001", "root_cause": "DUPLICATE_ADJUSTMENT",
            "explanation": "The found adjustment was keyed twice by mistake.",
            "evidence_refs": ["MV-005394", "MV-005395"], "lines": [{"location_id": "F-01-01-0", "qty_units": -50}]}
    args.update(kwargs)
    p = wh.propose_adjustment(**args)
    assert p["status"] == "REJECTED" and p["posted"] is False
    assert any(error in e for e in p["errors"]), p["errors"]


def test_count_error_needs_recount_not_adjustment():
    p = wh.propose_adjustment("SKU-3005", "COUNT_ERROR", "Blind recount CC-0164 matches the system; first count was wrong.",
                              ["CC-0089", "CC-0164"])
    assert p["status"] == "PENDING_APPROVAL" and p["lines"] == [] and "Recount" in p["standard_action"]


def test_data_files_are_not_modified():
    before = {f.name: f.read_bytes() for f in DATA.glob("*.csv")}
    wh.propose_adjustment("SKU-5001", "DUPLICATE_ADJUSTMENT", "Posted twice, reverse the second one.",
                          ["MV-005395"], [{"location_id": "F-01-01-0", "qty_units": -50}])
    assert before == {f.name: f.read_bytes() for f in DATA.glob("*.csv")}
