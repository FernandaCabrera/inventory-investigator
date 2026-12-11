"""Checks that the generated data is consistent and that every planted cause left its footprint."""

from __future__ import annotations

import csv
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FILES = ["skus.csv", "locations.csv", "pallets.csv", "purchase_order_lines.csv", "movements.csv",
         "cycle_counts.csv", "root_causes.csv", "eval_cases.csv"]
COUNT_START = "2026-11-30 06:00:00"


def load(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


SKUS = {r["sku"]: r for r in load("skus.csv")}
LOCS = {r["location_id"]: r for r in load("locations.csv")}
PALLETS = {r["lpn"]: r for r in load("pallets.csv")}
PO = {f"{r['po_id']}/{r['line_no']}": r for r in load("purchase_order_lines.csv")}
MOVES = load("movements.csv")
COUNTS = load("cycle_counts.csv")
CYCLE = [r for r in COUNTS if r["count_type"] == "CYCLE"]
CASES = load("eval_cases.csv")
CAUSES = {r["code"] for r in load("root_causes.csv")}
CASE_BY_SKU = {c["sku"]: c for c in CASES}


def moves(sku: str, mtype: str | None = None) -> list[dict]:
    return [m for m in MOVES if m["sku"] == sku and (mtype is None or m["movement_type"] == mtype)]


def cases_with(cause: str, primary_only: bool = False) -> list[dict]:
    return [c for c in CASES if c["root_cause"] == cause or (not primary_only and c["secondary_cause"] == cause)]


def replay() -> dict:
    bal: dict = defaultdict(int)
    for m in MOVES:
        q = int(m["qty_units"])
        if m["from_location"]:
            bal[(m["from_location"], m["sku"])] -= q
            assert bal[(m["from_location"], m["sku"])] >= 0, m["movement_id"]
        if m["to_location"]:
            bal[(m["to_location"], m["sku"])] += q
    return bal


# ---------- determinism and structure ----------

def test_generator_is_deterministic_and_data_is_up_to_date(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_data.py"), "--out", str(tmp_path)],
                   check=True, capture_output=True)
    for name in FILES:
        assert (tmp_path / name).read_bytes() == (DATA / name).read_bytes(), f"{name} differs: rerun the generator"


def test_sizes():
    assert len(SKUS) == 40
    assert len(CASES) == 20
    assert len(MOVES) > 5000
    assert {c["root_cause"] for c in CASES} == CAUSES and len(CAUSES) == 10


def test_every_cause_has_two_cases():
    per = defaultdict(int)
    for c in CASES:
        per[c["root_cause"]] += 1
    assert set(per.values()) == {2}


def test_ids_unique_and_time_ordered():
    ids = [m["movement_id"] for m in MOVES]
    assert len(ids) == len(set(ids))
    stamps = [m["timestamp"] for m in MOVES]
    assert stamps == sorted(stamps)
    assert stamps[-1] < COUNT_START


def test_references_exist():
    for m in MOVES:
        assert m["sku"] in SKUS
        for loc in (m["from_location"], m["to_location"]):
            assert loc == "" or loc in LOCS, loc
        if m["movement_type"] == "RECEIPT":
            assert m["reference"] in PO and m["lpn"] in PALLETS


# ---------- system quantities and variances ----------

def test_system_qty_equals_movement_history():
    bal = replay()
    for r in COUNTS:
        assert int(r["system_qty"]) == bal[(r["location_id"], r["sku"])], r["count_id"]
    counted_keys = {(r["location_id"], r["sku"]) for r in CYCLE}
    assert all(k in counted_keys for k, v in bal.items() if v), "wall-to-wall count missed a location"


def test_only_case_skus_have_a_variance_and_it_matches():
    tot = defaultdict(lambda: [0, 0])
    for r in CYCLE:
        tot[r["sku"]][0] += int(r["system_qty"])
        tot[r["sku"]][1] += int(r["counted_qty"])
        assert int(r["variance_units"]) == int(r["counted_qty"]) - int(r["system_qty"])
    for sku, (system, counted) in tot.items():
        if sku in CASE_BY_SKU:
            c = CASE_BY_SKU[sku]
            assert (system, counted) == (int(c["system_qty"]), int(c["counted_qty"]))
            assert counted - system == int(c["variance_units"]) != 0
        else:
            assert counted == system, sku


def test_variance_value():
    for c in CASES:
        assert float(c["variance_value"]) == pytest.approx(int(c["variance_units"]) * float(SKUS[c["sku"]]["unit_cost"]))


def test_evidence_refs_exist():
    ids = {m["movement_id"] for m in MOVES}
    for c in CASES:
        assert c["evidence"]
        for ref in filter(None, c["evidence_refs"].split(";")):
            assert ref in ids or ref in PALLETS or ref in LOCS, (c["case_id"], ref)


# ---------- one footprint per cause ----------

def test_unscanned_consumption():
    for c in cases_with("UNSCANNED_CONSUMPTION"):
        case = int(SKUS[c["sku"]]["case_qty"])
        assert int(c["variance_units"]) % case != 0, "loose units, not whole cases"
    for c in cases_with("UNSCANNED_CONSUMPTION", primary_only=True):
        assert moves(c["sku"], "SHORT_PICK"), c["case_id"]
        assert not moves(c["sku"], "ADJUST") and not moves(c["sku"], "INCIDENT")


def _mirror(c):
    return next(x for x in CASES if x["case_id"] == c["mirror_case_id"])


def test_mirror_pairs():
    mirrored = [c for c in CASES if c["mirror_case_id"]]
    assert len(mirrored) == 4
    for c in mirrored:
        other = _mirror(c)
        assert other["mirror_case_id"] == c["case_id"]
        assert other["root_cause"] == c["root_cause"]
        assert int(other["variance_units"]) == -int(c["variance_units"])
        assert SKUS[c["sku"]]["supplier_id"] == SKUS[other["sku"]]["supplier_id"]


def test_decoy_is_not_a_mirror():
    a = next(c for c in CASES if c["case_id"] == "CASE-11")
    b = next(c for c in CASES if c["case_id"] == "CASE-19")
    assert int(a["variance_units"]) == -int(b["variance_units"])
    assert not a["mirror_case_id"] and not b["mirror_case_id"]
    assert SKUS[a["sku"]]["supplier_id"] != SKUS[b["sku"]]["supplier_id"]


def _unexpected_sku_on_lpn(short_sku: str, over_sku: str) -> None:
    rows = [r for r in CYCLE if r["sku"] == over_sku and int(r["system_qty"]) == 0 and int(r["counted_qty"]) > 0]
    assert rows
    assert PALLETS[rows[0]["lpn"]]["sku"] == short_sku


def test_mislabeled_pallet():
    for c in cases_with("MISLABELED_PALLET"):
        if int(c["variance_units"]) < 0:
            other = _mirror(c)
            _unexpected_sku_on_lpn(c["sku"], other["sku"])
            rec = [m for m in moves(c["sku"], "RECEIPT")
                   if PALLETS[m["lpn"]]["location_id"] == next(r["location_id"] for r in CYCLE
                                                                if r["sku"] == other["sku"] and r["system_qty"] == "0")]
            assert rec and PO[rec[0]["reference"]]["sku"] == c["sku"], "receipt matched the PO"
            assert rec[0]["device"].startswith("RF")


def test_wrong_sku_receipt():
    for c in cases_with("WRONG_SKU_RECEIPT"):
        if int(c["variance_units"]) < 0:
            other = _mirror(c)
            _unexpected_sku_on_lpn(c["sku"], other["sku"])
            wrong = [m for m in moves(c["sku"], "RECEIPT") if PO[m["reference"]]["sku"] != c["sku"]]
            assert len(wrong) == 1 and PO[wrong[0]["reference"]]["sku"] == other["sku"]
    wrong_all = [m for m in MOVES if m["movement_type"] == "RECEIPT" and PO[m["reference"]]["sku"] != m["sku"]]
    assert len(wrong_all) == 1 and wrong_all[0]["sku"] in {c["sku"] for c in cases_with("WRONG_SKU_RECEIPT")}


def test_lost_pallet():
    for c in cases_with("LOST_PALLET"):
        lost = [p for p in PALLETS.values() if p["sku"] == c["sku"]
                and LOCS[p["location_id"]]["location_type"] in ("DOCK_IN", "TRANSIT")]
        assert len(lost) == 1
        p = lost[0]
        row = next(r for r in CYCLE if r["location_id"] == p["location_id"] and r["sku"] == c["sku"])
        assert row["counted_qty"] == "0"
        receipts = [m for m in MOVES if m["movement_type"] == "RECEIPT" and m["reference"] == p["po_reference"]]
        assert len(receipts) == 1, "received once: not a duplicate receipt"
        assert receipts[0]["device"].startswith("RF")
        assert int(p["qty_units"]) <= -int(c["variance_units"])


def test_unconfirmed_dispatch():
    confirmed = {(m["reference"], m["sku"]) for m in MOVES if m["movement_type"] == "SHIP_CONFIRM"}
    open_picks = [m for m in MOVES if m["movement_type"] == "PICK" and (m["reference"], m["sku"]) not in confirmed]
    assert {m["sku"] for m in open_picks} == {c["sku"] for c in cases_with("UNCONFIRMED_DISPATCH")}
    for m in open_picks:
        row = next(r for r in CYCLE if r["location_id"] == m["to_location"] and r["sku"] == m["sku"])
        assert row["system_qty"] == m["qty_units"] and row["counted_qty"] == "0"


def test_uom_error():
    bad = [m for m in MOVES if m["movement_type"] == "RECEIPT" and m["uom_entered"] != PO[m["reference"]]["uom"]]
    assert {m["sku"] for m in bad} == {c["sku"] for c in cases_with("UOM_ERROR")}
    for m in bad:
        case = int(SKUS[m["sku"]]["case_qty"])
        q = int(m["qty_entered"])
        planted = q * (case - 1) * (1 if m["uom_entered"] == "EA" else -1)
        c = CASE_BY_SKU[m["sku"]]
        assert abs(int(c["variance_units"]) - planted) < case, "variance explained by the UoM swap"


def test_duplicate_adjustment():
    seen = defaultdict(list)
    for m in moves_of("ADJUST"):
        seen[(m["sku"], m["qty_entered"], m["reason_code"], m["reference"])].append(m)
    dups = {k[0] for k, v in seen.items() if len(v) > 1}
    assert dups == {c["sku"] for c in cases_with("DUPLICATE_ADJUSTMENT")}


def moves_of(mtype: str) -> list[dict]:
    return [m for m in MOVES if m["movement_type"] == mtype]


def test_duplicate_receipt():
    received = defaultdict(int)
    by_ref = defaultdict(list)
    for m in moves_of("RECEIPT"):
        received[m["reference"]] += int(m["qty_units"])
        by_ref[m["reference"]].append(m)
    over = []
    for ref, units in received.items():
        line, sku = PO[ref], SKUS[PO[ref]["sku"]]
        ordered = int(line["qty_ordered"]) * (int(sku["case_qty"]) if line["uom"] == "CS" else 1)
        if units == 2 * ordered:
            over.append(ref)
            ms = by_ref[ref]
            assert len(ms) == 2 and ms[0]["delivery_note"] == ms[1]["delivery_note"]
            assert ms[1]["device"] == "DESKTOP-RCV"
            phantom = PALLETS[ms[1]["lpn"]]
            assert not phantom["last_scan_at"], "phantom pallet never RF-scanned"
    assert {PO[r]["sku"] for r in over} == {c["sku"] for c in cases_with("DUPLICATE_RECEIPT")}


def test_unrecorded_damage():
    adjusted = {m["reference"] for m in moves_of("ADJUST")}
    orphan = [m for m in moves_of("INCIDENT") if m["reference"] not in adjusted]
    assert {m["sku"] for m in orphan} == {c["sku"] for c in cases_with("UNRECORDED_DAMAGE")}


def test_count_error():
    for c in cases_with("COUNT_ERROR"):
        rows = [r for r in COUNTS if r["sku"] == c["sku"]]
        recount = [r for r in rows if r["count_type"] == "RECOUNT"]
        if recount:
            assert recount[0]["counted_qty"] == recount[0]["system_qty"]
            continue
        bad = [r for r in rows if r["variance_units"] != "0"]
        assert len(bad) == 1 and bad[0]["lpn"]
        p = PALLETS[bad[0]["lpn"]]
        full = int(SKUS[c["sku"]]["case_qty"]) * int(SKUS[c["sku"]]["cases_per_pallet"])
        assert int(p["qty_units"]) == full
        assert [m["movement_type"] for m in MOVES if m["lpn"] == p["lpn"]] == ["RECEIPT", "PUTAWAY"]


def test_ambiguous_cases_have_two_causes():
    amb = [c for c in CASES if c["secondary_cause"]]
    assert len(amb) == 3
    for c in amb:
        assert c["secondary_cause"] in CAUSES and c["secondary_cause"] != c["root_cause"]
