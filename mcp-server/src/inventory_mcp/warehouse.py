"""Read-only view of the warehouse data plus the deterministic checks an analyst would run.

Everything here reads the CSV files in data/ and never changes them. The answer key
(eval_cases.csv) is deliberately NOT loaded: the agent must find the causes itself.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

COUNT_START = datetime(2026, 11, 30, 6, 0, 0)
STALE_HOURS = 24          # a pallet at a dock or on a forklift longer than this has no real location
DUPLICATE_WINDOW_MIN = 60  # two identical adjustments closer than this are treated as a double posting

# Who must approve a proposed adjustment, by absolute value in CAD (first match wins).
APPROVAL_LEVELS = [
    (250.0, "Warehouse supervisor"),
    (2500.0, "Inventory manager"),
    (float("inf"), "Operations manager and finance controller"),
]

# What the agent should propose for each cause. None = no stock adjustment, fix the record instead.
ACTIONS = {
    "UNSCANNED_CONSUMPTION": "Negative adjustment (reason UNRECORDED_CONSUMPTION) at the pick face; require scanning at point of use.",
    "MISLABELED_PALLET": "Relabel the LPN and post a paired transfer between the two SKUs (net units zero); tell the supplier.",
    "LOST_PALLET": "Search the dock and forklift route first; if not found, negative adjustment (reason LOST) for the pallet.",
    "UNCONFIRMED_DISPATCH": "Confirm the shipment against the order and carrier proof of delivery; no stock adjustment.",
    "UOM_ERROR": "Correct the receipt quantity to the PO unit of measure; adjust by the difference.",
    "DUPLICATE_ADJUSTMENT": "Reverse the duplicate adjustment.",
    "DUPLICATE_RECEIPT": "Reverse the duplicate receipt and delete the phantom LPN.",
    "WRONG_SKU_RECEIPT": "Correct the receipt to the PO line SKU: paired transfer between the two SKUs (net units zero); relabel the LPN.",
    "UNRECORDED_DAMAGE": "Post the missing write-off (reason DAMAGE) referencing the incident.",
    "COUNT_ERROR": "Do not adjust stock. Recount (blind, second counter) and correct the count record.",
}
NO_ADJUSTMENT = {"COUNT_ERROR", "UNCONFIRMED_DISPATCH"}


def _ts(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def _int(value: str) -> int:
    return int(value) if value not in ("", None) else 0


def default_data_dir() -> Path:
    if env := os.environ.get("INV_DATA_DIR"):
        return Path(env)
    # mcp-server/src/inventory_mcp/warehouse.py -> repo root /data
    return Path(__file__).resolve().parents[3] / "data"


class Warehouse:
    def __init__(self, data_dir: Path | str | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        load = self._load
        self.skus = {r["sku"]: r for r in load("skus.csv")}
        self.locations = {r["location_id"]: r for r in load("locations.csv")}
        self.pallets = {r["lpn"]: r for r in load("pallets.csv")}
        self.po_lines = {f"{r['po_id']}/{r['line_no']}": r for r in load("purchase_order_lines.csv")}
        self.movements = load("movements.csv")
        self.counts = load("cycle_counts.csv")
        self.root_causes = load("root_causes.csv")
        self.cause_codes = {r["code"] for r in self.root_causes}

        self.mv_by_id = {m["movement_id"]: m for m in self.movements}
        self.mv_by_sku: dict[str, list[dict]] = defaultdict(list)
        self.mv_by_lpn: dict[str, list[dict]] = defaultdict(list)
        self.receipts_by_line: dict[str, list[dict]] = defaultdict(list)
        confirmed: dict[tuple[str, str], int] = defaultdict(int)
        for m in self.movements:
            self.mv_by_sku[m["sku"]].append(m)
            if m["lpn"]:
                self.mv_by_lpn[m["lpn"]].append(m)
            if m["movement_type"] == "RECEIPT":
                self.receipts_by_line[m["reference"]].append(m)
            if m["movement_type"] == "SHIP_CONFIRM":
                confirmed[(m["reference"], m["sku"])] += 1
        self._confirmed = confirmed
        self.count_ids = {c["count_id"] for c in self.counts}
        self.incident_ids = {m["reference"] for m in self.movements if m["movement_type"] == "INCIDENT"}

    def _load(self, name: str) -> list[dict]:
        with (self.data_dir / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    # ------------------------------------------------------------------ helpers
    def _sku(self, sku: str) -> dict:
        key = sku.strip().upper()
        if key not in self.skus:
            raise KeyError(f"SKU {sku} not found")
        return self.skus[key]

    def _case_qty(self, sku: str) -> int:
        return int(self.skus[sku]["case_qty"])

    def _unit_cost(self, sku: str) -> float:
        return float(self.skus[sku]["unit_cost"])

    def _cycle(self, sku: str) -> list[dict]:
        return [c for c in self.counts if c["sku"] == sku and c["count_type"] == "CYCLE"]

    @staticmethod
    def _mv_view(m: dict) -> dict:
        keep = ["movement_id", "timestamp", "movement_type", "sku", "qty_units", "from_location", "to_location",
                "lpn", "reference", "delivery_note", "uom_entered", "qty_entered", "reason_code", "user",
                "device", "notes"]
        out = {k: m[k] for k in keep if m.get(k) not in ("", None)}
        out["qty_units"] = _int(m["qty_units"])
        if "qty_entered" in out:
            out["qty_entered"] = _int(out["qty_entered"])
        out["scanned_by_rf"] = m["device"].startswith("RF")
        return out

    def _ordered_units(self, line: dict) -> int:
        qty = int(line["qty_ordered"])
        return qty * self._case_qty(line["sku"]) if line["uom"] == "CS" else qty

    def _is_unconfirmed(self, pick: dict) -> bool:
        return self._confirmed.get((pick["reference"], pick["sku"]), 0) == 0

    def _value(self, sku: str, units: int) -> float:
        return round(units * self._unit_cost(sku), 2)

    # ------------------------------------------------------------------ catalogue
    def list_root_causes(self) -> list[dict]:
        return [{**r, "standard_action": ACTIONS[r["code"]]} for r in self.root_causes]

    # ------------------------------------------------------------------ count
    def variance_summary(self, sku: str) -> dict:
        info = self._sku(sku)
        sku = info["sku"]
        rows = self._cycle(sku)
        system = sum(_int(r["system_qty"]) for r in rows)
        counted = sum(_int(r["counted_qty"]) for r in rows)
        var = counted - system
        case_qty = self._case_qty(sku)
        return {
            "sku": sku, "description": info["description"], "supplier_id": info["supplier_id"],
            "supplier_name": info["supplier_name"], "case_qty": case_qty, "unit_cost": self._unit_cost(sku),
            "system_qty": system, "counted_qty": counted, "variance_units": var,
            "variance_value": self._value(sku, var),
            "variance_in_whole_cases": var % case_qty == 0,
            "variance_cases": round(var / case_qty, 2),
        }

    def get_count_variances(self, min_abs_value: float = 0.0, limit: int = 50) -> dict:
        """SKUs whose CYCLE count differs from the system, largest value first."""
        out = []
        for sku in self.skus:
            s = self.variance_summary(sku)
            if s["variance_units"] != 0 and abs(s["variance_value"]) >= min_abs_value:
                s["locations_with_variance"] = sorted({c["location_id"] for c in self._cycle(sku)
                                                       if _int(c["variance_units"]) != 0})
                out.append(s)
        out.sort(key=lambda s: -abs(s["variance_value"]))
        return {
            "count_date": COUNT_START.strftime("%Y-%m-%d %H:%M"),
            "skus_counted": len(self.skus),
            "skus_with_variance": len(out),
            "net_value": round(sum(s["variance_value"] for s in out), 2),
            "absolute_value": round(sum(abs(s["variance_value"]) for s in out), 2),
            "variances": out[:limit],
        }

    def get_sku_overview(self, sku: str) -> dict:
        """Catalogue data, the count result per location (including recounts) and movement totals."""
        s = self.variance_summary(sku)
        sku = s["sku"]
        rows = [c for c in self.counts if c["sku"] == sku]
        totals: dict[str, dict] = {}
        for m in self.mv_by_sku[sku]:
            t = totals.setdefault(m["movement_type"], {"rows": 0, "units": 0})
            t["rows"] += 1
            t["units"] += _int(m["qty_units"])
        info = self.skus[sku]
        return {
            **s,
            "category": info["category"], "temperature": info["temperature"],
            "cases_per_pallet": int(info["cases_per_pallet"]),
            "full_pallet_units": int(info["cases_per_pallet"]) * s["case_qty"],
            "pick_face": next((l["location_id"] for l in self.locations.values() if l["pickface_sku"] == sku), None),
            "count_rows": [{**r, "system_qty": _int(r["system_qty"]), "counted_qty": _int(r["counted_qty"]),
                            "variance_units": _int(r["variance_units"]),
                            "location_type": self.locations.get(r["location_id"], {}).get("location_type")}
                           for r in rows],
            "movement_totals": totals,
        }

    # ------------------------------------------------------------------ history
    def get_sku_history(self, sku: str, movement_types: list[str] | None = None, location_id: str | None = None,
                        date_from: str | None = None, date_to: str | None = None,
                        include_routine: bool = False, limit: int = 100) -> dict:
        """Movements of a SKU. By default hides routine picks that were shipped and confirmed."""
        sku = self._sku(sku)["sku"]
        types = {t.upper() for t in movement_types} if movement_types else None
        loc = location_id.upper() if location_id else None
        picks = [m for m in self.mv_by_sku[sku] if m["movement_type"] == "PICK"]
        hidden = 0
        rows = []
        for m in self.mv_by_sku[sku]:
            if types and m["movement_type"] not in types:
                continue
            if loc and loc not in (m["from_location"], m["to_location"]):
                continue
            if date_from and m["timestamp"][:10] < date_from:
                continue
            if date_to and m["timestamp"][:10] > date_to:
                continue
            routine = (m["movement_type"] == "SHIP_CONFIRM"
                       or (m["movement_type"] == "PICK" and not self._is_unconfirmed(m)))
            if routine and not include_routine and not types:
                hidden += 1
                continue
            rows.append(self._mv_view(m))
        return {
            "sku": sku,
            "picks": {"orders": len(picks), "units": sum(_int(p["qty_units"]) for p in picks),
                      "unconfirmed": sum(1 for p in picks if self._is_unconfirmed(p))},
            "routine_rows_hidden": hidden,
            "rows_returned": min(len(rows), limit),
            "rows_matching": len(rows),
            "movements": rows[:limit],
        }

    def get_pallet(self, lpn: str) -> dict:
        key = lpn.strip().upper()
        if key not in self.pallets:
            raise KeyError(f"Pallet {lpn} not found")
        p = self.pallets[key]
        moves = self.mv_by_lpn[key]
        loc = self.locations.get(p["location_id"], {})
        last_move = moves[-1] if moves else None
        rf_scans = [m for m in moves if m["device"].startswith("RF")]
        info = self.skus[p["sku"]]
        full = int(info["cases_per_pallet"]) * int(info["case_qty"])
        hours = (COUNT_START - _ts(last_move["timestamp"])).total_seconds() / 3600 if last_move else None
        return {
            **{k: v for k, v in p.items() if v != ""},
            "qty_units": int(p["qty_units"]),
            "location_type": loc.get("location_type"),
            "location_is_virtual": loc.get("is_virtual") == "Y",
            "full_pallet_units": full,
            "is_full_pallet": int(p["qty_units"]) == full,
            "ever_scanned_by_rf": bool(rf_scans),
            "has_putaway": any(m["movement_type"] == "PUTAWAY" for m in moves),
            "hours_since_last_movement_at_count": round(hours, 1) if hours is not None else None,
            "movements": [self._mv_view(m) for m in moves],
            "count_rows": [c for c in self.counts if c["lpn"] == key or key in c["counter_note"]],
        }

    def get_location(self, location_id: str, movement_limit: int = 30) -> dict:
        key = location_id.strip().upper()
        if key not in self.locations:
            raise KeyError(f"Location {location_id} not found")
        moves = [m for m in self.movements if key in (m["from_location"], m["to_location"])]
        return {
            **self.locations[key],
            "pallets_in_system": [{"lpn": p["lpn"], "sku": p["sku"], "qty_units": int(p["qty_units"]),
                                   "status": p["status"]} for p in self.pallets.values() if p["location_id"] == key],
            "count_rows": [c for c in self.counts if c["location_id"] == key],
            "movements_total": len(moves),
            "last_movements": [self._mv_view(m) for m in moves[-movement_limit:]],
        }

    # ------------------------------------------------------------------ receipts
    def get_po_receipts(self, sku: str | None = None, po_line: str | None = None) -> dict:
        """PO lines with what was received against them and the receiving red flags."""
        if not sku and not po_line:
            raise ValueError("Pass a sku or a po_line such as PO-24059/1")
        if po_line:
            key = po_line.strip().upper().replace(" ", "")
            if key not in self.po_lines:
                raise KeyError(f"PO line {po_line} not found (format PO-24059/1)")
            keys = [key]
        else:
            sku = self._sku(sku)["sku"]
            keys = sorted({k for k, l in self.po_lines.items() if l["sku"] == sku}
                          | {m["reference"] for m in self.mv_by_sku[sku] if m["movement_type"] == "RECEIPT"})
        lines = [self._po_line_view(k) for k in keys]
        flagged = [l for l in lines if l["flags"]]
        return {"po_lines": len(lines), "flagged_lines": len(flagged), "lines": flagged + [l for l in lines if not l["flags"]]}

    def _po_line_view(self, key: str) -> dict:
        line = self.po_lines[key]
        receipts = self.receipts_by_line.get(key, [])
        ordered = self._ordered_units(line)
        received = sum(_int(r["qty_units"]) for r in receipts)
        flags = []
        if received > ordered:
            flags.append({"flag": "OVER_RECEIVED", "detail": f"{received} units received for {ordered} ordered "
                                                             f"({round(100 * received / ordered)}%)"})
            dn_seen: dict[str, int] = defaultdict(int)
            for r in receipts:
                dn_seen[r["delivery_note"]] += 1
            for dn, n in dn_seen.items():
                if n > 1:
                    flags.append({"flag": "SAME_DELIVERY_NOTE_RECEIVED_TWICE", "detail": f"{dn} on {n} receipts",
                                  "refs": [r["movement_id"] for r in receipts if r["delivery_note"] == dn]})
        for r in receipts:
            if r["uom_entered"] and r["uom_entered"] != line["uom"]:
                flags.append({"flag": "UOM_MISMATCH", "refs": [r["movement_id"], r["lpn"]],
                              "detail": f"PO line in {line['uom']}, receipt keyed {r['qty_entered']} {r['uom_entered']}"
                                        f" = {r['qty_units']} units"})
            if r["sku"] != line["sku"]:
                flags.append({"flag": "SKU_MISMATCH", "refs": [r["movement_id"], r["lpn"]],
                              "detail": f"PO line is for {line['sku']} but the receipt posted {r['sku']}"})
        return {
            "po_line": key, "supplier_id": line["supplier_id"], "sku": line["sku"], "uom": line["uom"],
            "qty_ordered": int(line["qty_ordered"]), "ordered_units": ordered, "received_units": received,
            "pct_received": round(100 * received / ordered) if ordered else None,
            "expected_date": line["expected_date"],
            "receipts": [self._mv_view(r) | {"lpn_ever_scanned_by_rf": any(
                m["device"].startswith("RF") for m in self.mv_by_lpn[r["lpn"]])} for r in receipts],
            "flags": flags,
        }

    # ------------------------------------------------------------------ exception finders
    def find_unlocated_pallets(self) -> list[dict]:
        """Pallets the system holds at a receiving dock or on a forklift long after their last movement."""
        out = []
        for p in self.pallets.values():
            loc = self.locations.get(p["location_id"], {})
            if loc.get("location_type") not in ("DOCK_IN", "TRANSIT"):
                continue
            view = self.get_pallet(p["lpn"])
            if (view["hours_since_last_movement_at_count"] or 0) < STALE_HOURS:
                continue
            out.append({k: view.get(k) for k in ("lpn", "sku", "qty_units", "location_id", "location_type", "status",
                                                 "received_at", "po_reference", "delivery_note", "last_scan_at",
                                                 "ever_scanned_by_rf", "has_putaway",
                                                 "hours_since_last_movement_at_count", "count_rows")})
        return out

    def find_unconfirmed_picks(self, sku: str | None = None) -> list[dict]:
        """Picks moved to a shipping lane that never got a SHIP_CONFIRM."""
        rows = self.mv_by_sku[self._sku(sku)["sku"]] if sku else self.movements
        out = []
        for m in rows:
            if m["movement_type"] == "PICK" and self._is_unconfirmed(m):
                day = m["timestamp"][:10]
                same_day = [p for p in self.movements if p["movement_type"] == "PICK" and p["timestamp"][:10] == day]
                out.append({**self._mv_view(m),
                            "other_picks_same_day": len(same_day) - 1,
                            "other_picks_same_day_unconfirmed": sum(1 for p in same_day
                                                                    if p is not m and self._is_unconfirmed(p)),
                            "count_at_lane": [c for c in self.counts if c["location_id"] == m["to_location"]
                                              and c["sku"] == m["sku"]]})
        return out

    def find_adjustment_anomalies(self, sku: str | None = None) -> dict:
        """Adjustments posted twice, and incidents that never got a write-off."""
        target = self._sku(sku)["sku"] if sku else None
        adjusts = [m for m in self.movements if m["movement_type"] == "ADJUST" and (not target or m["sku"] == target)]
        duplicates = []
        for i, a in enumerate(adjusts):
            for b in adjusts[i + 1:]:
                if (a["sku"], a["reference"], a["qty_entered"], a["reason_code"]) != \
                        (b["sku"], b["reference"], b["qty_entered"], b["reason_code"]):
                    continue
                minutes = (_ts(b["timestamp"]) - _ts(a["timestamp"])).total_seconds() / 60
                if minutes <= DUPLICATE_WINDOW_MIN:
                    duplicates.append({"sku": a["sku"], "reference": a["reference"], "reason_code": a["reason_code"],
                                       "qty_entered_each": _int(a["qty_entered"]), "minutes_apart": round(minutes, 1),
                                       "first": self._mv_view(a), "duplicate": self._mv_view(b)})
        referenced = {m["reference"] for m in self.movements if m["movement_type"] == "ADJUST"}
        incidents = []
        for m in self.movements:
            if m["movement_type"] == "INCIDENT" and m["reference"] not in referenced and (not target or m["sku"] == target):
                est = self._units_in_note(m["sku"], m["notes"])
                incidents.append({**self._mv_view(m), "estimated_units_lost": est})
        return {"duplicate_adjustments": duplicates, "incidents_without_write_off": incidents}

    def _units_in_note(self, sku: str, note: str) -> int | None:
        """Best-effort reading of '6 cases' / '2 brie wheels' in an incident note."""
        if m := re.search(r"(\d+)\s+case", note, re.I):
            return int(m.group(1)) * self._case_qty(sku)
        if m := re.search(r"(\d+)\s+[a-z]", note, re.I):
            return int(m.group(1))
        return None

    def find_mirror_variances(self, sku: str) -> dict:
        """Other SKUs off by the same units in the opposite direction, with what links them."""
        me = self.variance_summary(sku)
        sku = me["sku"]
        if me["variance_units"] == 0:
            return {"sku": sku, "variance_units": 0, "candidates": []}
        my_rows = self._cycle(sku)
        my_lpns = {c["lpn"] for c in my_rows if c["lpn"]}
        my_locs = {c["location_id"] for c in my_rows if _int(c["variance_units"]) != 0}
        out = []
        for other in self.skus:
            if other == sku:
                continue
            o = self.variance_summary(other)
            if o["variance_units"] != -me["variance_units"]:
                continue
            o_rows = self._cycle(other)
            links = []
            if o["supplier_id"] == me["supplier_id"]:
                links.append(f"same supplier {o['supplier_id']}")
            shared_lpn = my_lpns & {c["lpn"] for c in o_rows if c["lpn"]}
            if shared_lpn:
                links.append(f"same pallet label {', '.join(sorted(shared_lpn))}")
            shared_loc = my_locs & {c["location_id"] for c in o_rows if _int(c["variance_units"]) != 0}
            if shared_loc:
                links.append(f"same location {', '.join(sorted(shared_loc))}")
            if any(sku in c["counter_note"] for c in o_rows) or any(other in c["counter_note"] for c in my_rows):
                links.append("counter note names the other SKU")
            strength = "strong" if (shared_lpn or shared_loc) else ("possible" if links else "coincidence")
            out.append({"sku": other, "description": o["description"], "variance_units": o["variance_units"],
                        "supplier_id": o["supplier_id"], "links": links, "strength": strength})
        return {"sku": sku, "variance_units": me["variance_units"], "candidates": out,
                "note": "A real mirror shares a pallet, a location or a receipt. Same size alone is a coincidence."}

    # ------------------------------------------------------------------ screening
    def screen_root_causes(self, sku: str) -> dict:
        """Run every check for one SKU and add up how many units each candidate cause explains."""
        s = self.variance_summary(sku)
        sku = s["sku"]
        variance = s["variance_units"]
        cands: dict[str, dict] = {}
        claimed: set[str] = set()

        def add(cause: str, units: int, signal: str, refs: list[str], key: str | None = None) -> None:
            c = cands.setdefault(cause, {"cause": cause, "explained_units": 0, "signals": [], "refs": []})
            if key and key in claimed:
                units = 0
            elif key:
                claimed.add(key)
            c["explained_units"] += units
            c["signals"].append({"signal": signal, "units": units, "refs": refs})
            c["refs"] = sorted(set(c["refs"]) | set(r for r in refs if r))

        cycle = self._cycle(sku)

        # 1. counter found a different product on a pallet label
        for c in cycle:
            note, lpn, cv = c["counter_note"], c["lpn"], _int(c["variance_units"])
            if lpn and lpn in self.pallets and ("different product" in note or "label read" in note):
                receipt = next((m for m in self.mv_by_lpn[lpn] if m["movement_type"] == "RECEIPT"), None)
                if not receipt:
                    continue
                line = self.po_lines.get(receipt["reference"])
                cause = "WRONG_SKU_RECEIPT" if line and line["sku"] != receipt["sku"] else "MISLABELED_PALLET"
                add(cause, cv, f"count {c['count_id']} at {c['location_id']}: {note}; receipt "
                               f"{receipt['movement_id']} posted {receipt['sku']} against {receipt['reference']}"
                               f" (PO line SKU {line['sku'] if line else '?'})",
                    [c["count_id"], receipt["movement_id"], lpn], key=f"count:{c['count_id']}")
                claimed.add(f"lpn-mismatch:{lpn}")  # the receipt check below must not count these units again

        # 2. receiving: duplicates, unit of measure, wrong SKU
        for key in sorted({m["reference"] for m in self.mv_by_sku[sku] if m["movement_type"] == "RECEIPT"}
                          | {k for k, l in self.po_lines.items() if l["sku"] == sku}):
            line = self._po_line_view(key)
            flags = {f["flag"] for f in line["flags"]}
            for r in line["receipts"]:
                if r["sku"] != sku and line["sku"] != sku:
                    continue
                if "OVER_RECEIVED" in flags and "SAME_DELIVERY_NOTE_RECEIVED_TWICE" in flags \
                        and not r["lpn_ever_scanned_by_rf"] and r["sku"] == sku:
                    add("DUPLICATE_RECEIPT", -r["qty_units"],
                        f"{key} received {line['pct_received']}% with the same delivery note; phantom pallet "
                        f"{r['lpn']} keyed on {r.get('device')} and never scanned by RF",
                        [x["movement_id"] for x in line["receipts"]] + [r["lpn"]]
                        + [m["movement_id"] for m in self.mv_by_lpn[r["lpn"]]], key=f"lpn:{r['lpn']}")
                if r.get("uom_entered") and r["uom_entered"] != line["uom"] and r["sku"] == sku:
                    case_qty = self._case_qty(sku)
                    true_units = r["qty_entered"] * case_qty if line["uom"] == "CS" else r["qty_entered"]
                    add("UOM_ERROR", true_units - r["qty_units"],
                        f"{key} ordered in {line['uom']}, receipt {r['movement_id']} keyed {r['qty_entered']} "
                        f"{r['uom_entered']} = {r['qty_units']} units; the delivery was {true_units} units",
                        [r["movement_id"], r["lpn"]], key=f"uom:{r['movement_id']}")
                if r["sku"] != line["sku"]:
                    units = -r["qty_units"] if r["sku"] == sku else r["qty_units"]
                    add("WRONG_SKU_RECEIPT", units,
                        f"receipt {r['movement_id']} posted {r['sku']} against {key}, which is for {line['sku']}",
                        [r["movement_id"], r["lpn"], key], key=f"lpn-mismatch:{r['lpn']}")

        # 3. pallets with no real location
        for p in self.find_unlocated_pallets():
            if p["sku"] != sku or f"lpn:{p['lpn']}" in claimed:
                continue
            found = sum(_int(c["counted_qty"]) for c in p["count_rows"] if c["sku"] == sku and c["location_id"] == p["location_id"])
            if found == 0 and p["ever_scanned_by_rf"]:
                add("LOST_PALLET", -p["qty_units"],
                    f"pallet {p['lpn']} still at {p['location_id']} ({p['location_type']}) "
                    f"{p['hours_since_last_movement_at_count']} h after its last movement, never put away or dropped; "
                    f"count found nothing there",
                    [p["lpn"]] + [m["movement_id"] for m in self.mv_by_lpn[p["lpn"]]], key=f"lpn:{p['lpn']}")

        # 4. picks never confirmed
        for p in self.find_unconfirmed_picks(sku):
            add("UNCONFIRMED_DISPATCH", -p["qty_units"],
                f"pick {p['movement_id']} for {p['reference']} moved {p['qty_units']} units to {p['to_location']} "
                f"with no SHIP_CONFIRM; {p['other_picks_same_day']} other picks that day",
                [p["movement_id"]], key=f"pick:{p['movement_id']}")

        # 5. adjustments
        anomalies = self.find_adjustment_anomalies(sku)
        for d in anomalies["duplicate_adjustments"]:
            add("DUPLICATE_ADJUSTMENT", -d["qty_entered_each"],
                f"{d['first']['movement_id']} and {d['duplicate']['movement_id']} both post {d['qty_entered_each']:+d} "
                f"for {d['reference']}, {d['minutes_apart']} min apart",
                [d["first"]["movement_id"], d["duplicate"]["movement_id"]], key=f"adj:{d['duplicate']['movement_id']}")
        for inc in anomalies["incidents_without_write_off"]:
            est = inc["estimated_units_lost"] or 0
            add("UNRECORDED_DAMAGE", -est,
                f"incident {inc['reference']} ({inc['movement_id']}) at {inc['to_location']}: \"{inc['notes']}\"; "
                f"no ADJUST references it",
                [inc["movement_id"], inc["reference"]]
                + [c["lpn"] for c in cycle if c["location_id"] == inc["to_location"] and c["lpn"]],
                key=f"inc:{inc['reference']}")

        # 6. count errors: recount agrees with the system, or a sealed pallet nobody touched
        recounts = [c for c in self.counts if c["sku"] == sku and c["count_type"] == "RECOUNT"]
        incident_locs = {m["to_location"] for m in self.mv_by_sku[sku] if m["movement_type"] == "INCIDENT"}
        for c in cycle:
            cv = _int(c["variance_units"])
            if cv == 0 or f"count:{c['count_id']}" in claimed:
                continue
            rc = next((r for r in recounts if r["location_id"] == c["location_id"]), None)
            if rc and _int(rc["variance_units"]) == 0:
                add("COUNT_ERROR", cv, f"recount {rc['count_id']} at {c['location_id']} by {rc['counted_by']} matches "
                                       f"the system ({rc['system_qty']}); first count {c['count_id']} was off by {cv:+d}",
                    [c["count_id"], rc["count_id"], c["location_id"]], key=f"count:{c['count_id']}")
                continue
            lpn = c["lpn"]
            if lpn in self.pallets and c["location_id"] not in incident_locs and not c["counter_note"]:
                pv = self.get_pallet(lpn)
                after_putaway = [m for m in pv["movements"] if m["movement_type"] not in ("RECEIPT", "PUTAWAY")]
                if (pv["is_full_pallet"] and pv["status"] == "STORED" and pv["ever_scanned_by_rf"]
                        and pv["location_type"] == "RESERVE" and not after_putaway and cv % self._case_qty(sku) == 0):
                    add("COUNT_ERROR", cv,
                        f"{lpn} at {c['location_id']} is a full sealed pallet, RF put away and never touched since; "
                        f"count {c['count_id']} says {cv:+d}. Recount before adjusting",
                        [c["count_id"], lpn] + [m["movement_id"] for m in pv["movements"]], key=f"count:{c['count_id']}")

        # 7. what is left over: small unscanned use at the pick face
        explained = sum(c["explained_units"] for c in cands.values())
        residual = variance - explained
        if residual < 0:
            face = next((l["location_id"] for l in self.locations.values() if l["pickface_sku"] == sku), None)
            shorts = [m for m in self.mv_by_sku[sku] if m["movement_type"] == "SHORT_PICK"
                      and "no difference" not in m["notes"].lower()]
            face_short = sum(_int(c["variance_units"]) for c in cycle if c["location_id"] == face) < 0
            if face_short and (shorts or residual % self._case_qty(sku) != 0):
                add("UNSCANNED_CONSUMPTION", residual,
                    f"{residual} units missing at pick face {face} that nothing else explains"
                    + (f"; SHORT_PICK reports {', '.join(m['movement_id'] for m in shorts)}" if shorts else "")
                    + ("; not a whole number of cases" if residual % self._case_qty(sku) else ""),
                    [m["movement_id"] for m in shorts] + [face])
                residual = 0

        ranked = sorted(cands.values(), key=lambda c: -abs(c["explained_units"]))
        ranked = [c for c in ranked if c["explained_units"] != 0] + [c for c in ranked if c["explained_units"] == 0]
        for c in ranked:
            c["share_of_variance"] = round(c["explained_units"] / variance, 2) if variance else None
            c["standard_action"] = ACTIONS[c["cause"]]
        return {
            **s,
            "explained_units": variance - residual,
            "unexplained_units": residual,
            "candidates": ranked,
            "mirror_candidates": self.find_mirror_variances(sku)["candidates"] if variance else [],
            "note": ("Candidates are leads, not verdicts. Confirm each one with the movement history before "
                     "naming a cause; the largest explained share is usually the main cause."),
        }

    # ------------------------------------------------------------------ proposal (never posts)
    def _ref_exists(self, ref: str) -> bool:
        r = ref.strip().upper()
        return (r in self.mv_by_id or r in self.pallets or r in self.locations or r in self.count_ids
                or r in self.po_lines or r in self.incident_ids
                or any(m["reference"] == r for m in self.movements if m["reference"].startswith(("SO-", "ADJ-"))))

    def propose_adjustment(self, sku: str, root_cause: str, explanation: str, evidence_refs: list[str],
                           lines: list[dict] | None = None, secondary_cause: str | None = None) -> dict:
        """Check a proposed adjustment and return it PENDING_APPROVAL. Nothing is written anywhere."""
        s = self.variance_summary(sku)
        sku = s["sku"]
        errors, warnings = [], []
        cause = root_cause.strip().upper()
        if cause not in self.cause_codes:
            errors.append(f"root_cause {root_cause} is not one of {sorted(self.cause_codes)}")
        if secondary_cause and secondary_cause.strip().upper() not in self.cause_codes:
            errors.append(f"secondary_cause {secondary_cause} is not a valid code")
        if not evidence_refs:
            errors.append("evidence_refs is empty: cite the movement, pallet, count or PO line IDs behind the cause")
        missing = [r for r in evidence_refs if not self._ref_exists(r)]
        if missing:
            errors.append(f"evidence not found in the data: {missing}")
        if not explanation or len(explanation.strip()) < 20:
            errors.append("explanation is too short: say in plain words what happened")

        clean = []
        for i, ln in enumerate(lines or [], 1):
            loc = str(ln.get("location_id", "")).strip().upper()
            try:
                qty = int(ln.get("qty_units"))
            except (TypeError, ValueError):
                errors.append(f"line {i}: qty_units must be a whole number (negative removes stock)")
                continue
            line_sku = str(ln.get("sku") or sku).strip().upper()
            if line_sku not in self.skus:
                errors.append(f"line {i}: SKU {line_sku} not found")
                continue
            if loc not in self.locations:
                errors.append(f"line {i}: location {loc or '(empty)'} not found")
            if qty == 0:
                errors.append(f"line {i}: qty_units is 0")
            lpn = str(ln.get("lpn") or "").strip().upper()
            if lpn and lpn not in self.pallets:
                errors.append(f"line {i}: pallet {lpn} not found")
            clean.append({"sku": line_sku, "location_id": loc, "lpn": lpn or None, "qty_units": qty,
                          "value": self._value(line_sku, qty),
                          "reason_code": str(ln.get("reason_code") or cause).upper()})

        if cause in NO_ADJUSTMENT and clean:
            errors.append(f"{cause} needs no stock adjustment: {ACTIONS[cause]}")
        if cause not in NO_ADJUSTMENT and cause in self.cause_codes and not clean:
            errors.append("add at least one adjustment line (sku, location_id, qty_units)")

        own_net = sum(l["qty_units"] for l in clean if l["sku"] == sku)
        if clean and cause not in NO_ADJUSTMENT:
            target = s["variance_units"]  # system + adjustment = counted, so the adjustment equals the variance
            if own_net and (own_net > 0) != (target > 0):
                errors.append(f"lines for {sku} go the wrong way: the count found {target:+d} units against the "
                              f"system, so the adjustment must be {target:+d}, not {own_net:+d}")
            elif abs(own_net) > abs(target):
                errors.append(f"lines for {sku} adjust {own_net:+d}, more than the variance ({target:+d} needed)")
            elif own_net != target:
                warnings.append(f"lines for {sku} adjust {own_net:+d} of the {target:+d} needed; "
                                f"{target - own_net:+d} stays unexplained")
            other = {l["sku"] for l in clean if l["sku"] != sku}
            if cause in ("MISLABELED_PALLET", "WRONG_SKU_RECEIPT"):
                if not other:
                    warnings.append("mislabel and wrong-SKU fixes are a paired transfer: add the line for the other SKU")
                elif sum(l["qty_units"] for l in clean) != 0:
                    warnings.append("a paired transfer should net to zero units across both SKUs")

        gross_value = round(sum(abs(l["value"]) for l in clean), 2)
        approver = next(name for limit, name in APPROVAL_LEVELS if gross_value <= limit)
        status = "REJECTED" if errors else "PENDING_APPROVAL"
        body = {"sku": sku, "cause": cause, "lines": clean, "refs": sorted(r.upper() for r in evidence_refs)}
        pid = "PROP-" + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:8].upper()
        return {
            "proposal_id": pid,
            "status": status,
            "posted": False,
            "requires_human_approval": True,
            "approver_role": approver if not errors else None,
            "sku": sku, "description": s["description"],
            "count_variance_units": s["variance_units"], "count_variance_value": s["variance_value"],
            "root_cause": cause, "secondary_cause": secondary_cause.upper() if secondary_cause else None,
            "explanation": explanation, "evidence_refs": evidence_refs,
            "lines": clean, "net_units": sum(l["qty_units"] for l in clean),
            "net_value": round(sum(l["value"] for l in clean), 2), "gross_value": gross_value,
            "standard_action": ACTIONS.get(cause),
            "errors": errors, "warnings": warnings,
            "message": ("Not valid, fix the errors and call again." if errors else
                        f"Proposal ready. Nothing has been posted: it waits for the {approver.lower()} to approve it."),
        }
