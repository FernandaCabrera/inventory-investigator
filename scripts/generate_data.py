"""Generate the fictional dataset for Inventory Investigator.

A food distribution warehouse opens with stock on 30 Sep 2026, runs until 28 Nov,
then does a wall-to-wall stock count on Monday 30 Nov 2026 at 06:00.

Most of the time the system and the shelf agree. Twenty differences were
planted on purpose, each with a known root cause, and each cause leaves its
own footprint in the transaction history so an agent can work it out.
The answers are in data/eval_cases.csv.

Everything is made up: suppliers, products, people, prices.
Standard library only, fixed seed: the same run always gives the same files.

Run:  python scripts/generate_data.py            (writes ./data)
      python scripts/generate_data.py --out DIR  (writes somewhere else)
"""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

SEED = 620
START = date(2026, 10, 1)
END = date(2026, 11, 28)  # last operating day (Saturday)
COUNT_START = datetime(2026, 11, 30, 6, 0)  # Monday, before any activity
CURRENCY = "CAD"

SUPPLIERS = {
    "SUP-01": "Golden Valley Foods",
    "SUP-02": "Prairie Mills",
    "SUP-03": "Sunridge Oils",
    "SUP-04": "Orchard Lane Preserves",
    "SUP-05": "ClearSpring Beverages",
    "SUP-06": "Highland Roasters",
    "SUP-07": "Crunchtime Snacks",
    "SUP-08": "Green Pastures Dairy",
    "SUP-09": "Sunny Hen Farms",
    "SUP-10": "Polar Harvest Frozen",
}

# sku, description, category, temperature, units per case, cases per pallet, unit cost, supplier
SKUS = [
    ("SKU-1001", "Diced tomatoes 400g can", "Dry grocery", "AMBIENT", 24, 80, 1.10, "SUP-01"),
    ("SKU-1002", "Tomato paste 400g can", "Dry grocery", "AMBIENT", 24, 80, 1.25, "SUP-01"),
    ("SKU-1003", "Chickpeas 400g can", "Dry grocery", "AMBIENT", 24, 80, 0.95, "SUP-01"),
    ("SKU-1004", "Black beans 400g can", "Dry grocery", "AMBIENT", 24, 80, 0.95, "SUP-01"),
    ("SKU-1010", "Spaghetti 500g", "Dry grocery", "AMBIENT", 20, 60, 1.40, "SUP-02"),
    ("SKU-1011", "Penne 500g", "Dry grocery", "AMBIENT", 20, 60, 1.40, "SUP-02"),
    ("SKU-1012", "Basmati rice 5kg", "Dry grocery", "AMBIENT", 4, 50, 11.50, "SUP-02"),
    ("SKU-1013", "Rolled oats 1kg", "Dry grocery", "AMBIENT", 12, 60, 2.80, "SUP-02"),
    ("SKU-1020", "Olive oil 1L", "Dry grocery", "AMBIENT", 12, 50, 9.90, "SUP-03"),
    ("SKU-1021", "Canola oil 2L", "Dry grocery", "AMBIENT", 6, 70, 6.40, "SUP-03"),
    ("SKU-1030", "Plain flour 2kg", "Dry grocery", "AMBIENT", 10, 60, 2.30, "SUP-02"),
    ("SKU-1031", "White sugar 2kg", "Dry grocery", "AMBIENT", 10, 60, 2.10, "SUP-02"),
    ("SKU-1040", "Peanut butter 375g jar", "Dry grocery", "AMBIENT", 12, 70, 3.60, "SUP-04"),
    ("SKU-1041", "Strawberry jam 500g jar", "Dry grocery", "AMBIENT", 12, 70, 3.20, "SUP-04"),
    ("SKU-2001", "Sparkling water 1.5L", "Beverages", "AMBIENT", 6, 100, 0.90, "SUP-05"),
    ("SKU-2002", "Still water 600ml", "Beverages", "AMBIENT", 24, 75, 0.45, "SUP-05"),
    ("SKU-2003", "Orange juice 1L", "Beverages", "AMBIENT", 12, 60, 2.40, "SUP-05"),
    ("SKU-2004", "Apple juice 1L", "Beverages", "AMBIENT", 12, 60, 2.20, "SUP-05"),
    ("SKU-2010", "Cola 375ml can", "Beverages", "AMBIENT", 24, 90, 0.70, "SUP-05"),
    ("SKU-2011", "Energy drink 250ml can", "Beverages", "AMBIENT", 24, 90, 1.60, "SUP-05"),
    ("SKU-2020", "Ground coffee 500g", "Beverages", "AMBIENT", 12, 60, 8.50, "SUP-06"),
    ("SKU-2021", "Black tea 100 bags", "Beverages", "AMBIENT", 12, 60, 4.20, "SUP-06"),
    ("SKU-3001", "Potato chips 150g", "Snacks", "AMBIENT", 12, 60, 1.80, "SUP-07"),
    ("SKU-3002", "Corn chips 200g", "Snacks", "AMBIENT", 12, 60, 2.00, "SUP-07"),
    ("SKU-3003", "Chocolate bar 50g", "Snacks", "AMBIENT", 48, 60, 0.85, "SUP-07"),
    ("SKU-3004", "Muesli bar 6-pack", "Snacks", "AMBIENT", 18, 60, 2.70, "SUP-07"),
    ("SKU-3005", "Salted peanuts 400g", "Snacks", "AMBIENT", 12, 60, 3.10, "SUP-07"),
    ("SKU-4001", "Whole milk 1L", "Chilled dairy", "CHILLED", 12, 60, 1.30, "SUP-08"),
    ("SKU-4002", "Lite milk 1L", "Chilled dairy", "CHILLED", 12, 60, 1.30, "SUP-08"),
    ("SKU-4003", "Greek yogurt 1kg", "Chilled dairy", "CHILLED", 6, 80, 4.90, "SUP-08"),
    ("SKU-4004", "Cheddar block 500g", "Chilled dairy", "CHILLED", 12, 60, 5.60, "SUP-08"),
    ("SKU-4005", "Butter 250g", "Chilled dairy", "CHILLED", 40, 40, 2.40, "SUP-08"),
    ("SKU-4006", "Free-range eggs, dozen", "Chilled dairy", "CHILLED", 15, 60, 5.20, "SUP-09"),
    ("SKU-4007", "Brie wheel 1kg", "Chilled dairy", "CHILLED", 6, 40, 14.00, "SUP-08"),
    ("SKU-5001", "Frozen peas 1kg", "Frozen", "FROZEN", 10, 60, 2.60, "SUP-10"),
    ("SKU-5002", "Frozen mixed vegetables 1kg", "Frozen", "FROZEN", 10, 60, 2.90, "SUP-10"),
    ("SKU-5003", "Vanilla ice cream 2L", "Frozen", "FROZEN", 6, 60, 4.40, "SUP-10"),
    ("SKU-5004", "Frozen chicken breast 2kg", "Frozen", "FROZEN", 6, 50, 12.80, "SUP-10"),
    ("SKU-5005", "Fish fillets 1kg", "Frozen", "FROZEN", 8, 50, 10.50, "SUP-10"),
    ("SKU-5006", "Frozen pizza 400g", "Frozen", "FROZEN", 12, 50, 3.90, "SUP-10"),
]
SKU = {
    s[0]: dict(sku=s[0], description=s[1], category=s[2], temperature=s[3], case_qty=s[4],
               cases_per_pallet=s[5], unit_cost=s[6], supplier_id=s[7])
    for s in SKUS
}

ZONES = {"AMBIENT": ("D", 6, 10), "CHILLED": ("C", 2, 10), "FROZEN": ("F", 2, 10)}  # letter, aisles, bays

RECEIVERS = ["d.rossi", "k.ngata"]
FORKLIFT = ["j.chen", "r.wilson", "a.silva"]
PICKERS = ["m.patel", "s.okafor", "p.vega", "l.nguyen", "b.harris"]
SHIPPING = ["e.kowalski"]
CLERK, SUPERVISOR = "l.martin", "t.brown"
COUNTERS = ["c.lopez", "n.kaur"]
RF = {u: f"RF-{i + 1:02d}" for i, u in enumerate(RECEIVERS + FORKLIFT + PICKERS + SHIPPING)}
DESK_RCV, DESK_INV = "DESKTOP-RCV", "DESKTOP-INV"

ROOT_CAUSES = [
    ("UNSCANNED_CONSUMPTION", "Unscanned consumption",
     "Product was picked or used (canteen, samples, production) without scanning it out.",
     "Odd unit quantities, not whole cases; SHORT_PICK reports at the pick face; no adjustment or order explains it."),
    ("MISLABELED_PALLET", "Mislabelled pallet",
     "The pallet label says one SKU but the product inside is another.",
     "Mirror pair: one SKU short and another SKU over by the same units; the counter finds the second SKU on an LPN the system has as the first; the receipt matched the PO and was scanned."),
    ("LOST_PALLET", "Lost pallet",
     "A pallet exists in the system but has no real location: never put away, or dropped mid-move.",
     "LPN still at a receiving dock or a forklift transit location days later; no PUTAWAY or drop; PO received exactly once; the count finds nothing there."),
    ("UNCONFIRMED_DISPATCH", "Unconfirmed dispatch",
     "The order was picked and left on the truck, but nobody confirmed the shipment.",
     "PICK to an outbound dock with no SHIP_CONFIRM for that order; stock still sitting at the dock in the system; other orders are confirmed the same day."),
    ("UOM_ERROR", "Unit of measure error",
     "Cases entered as units, or units entered as cases.",
     "Receipt unit differs from the PO line unit; the difference equals quantity x (units per case - 1)."),
    ("DUPLICATE_ADJUSTMENT", "Duplicate manual adjustment",
     "The same stock adjustment was posted twice.",
     "Two ADJUST rows with the same SKU, quantity, reason and reference, minutes apart."),
    ("DUPLICATE_RECEIPT", "Duplicate receipt",
     "The same delivery was received twice, creating a phantom pallet.",
     "PO line received at twice the ordered quantity; same delivery note twice; the second receipt keyed on a desktop and never scanned by RF."),
    ("WRONG_SKU_RECEIPT", "Receipt on the wrong SKU",
     "Goods were received against a SKU that is not the one delivered.",
     "Receipt SKU is not the SKU on the PO line; mirror pair with the SKU that was actually delivered; usually keyed on a desktop."),
    ("UNRECORDED_DAMAGE", "Unrecorded damage or shrink",
     "Product was damaged, spoiled or thrown away and nobody wrote it off.",
     "INCIDENT report with no matching ADJUST; loss in whole cases at a reserve location."),
    ("COUNT_ERROR", "Physical count error",
     "The system was right; the counter made a mistake.",
     "All transactions reconcile; a recount matches the system, or the location holds a sealed full pallet untouched since putaway."),
]

ACTIONS = {
    "UNSCANNED_CONSUMPTION": "Post a negative adjustment (reason UNRECORDED_CONSUMPTION) after supervisor approval; require scanning at the point of use.",
    "MISLABELED_PALLET": "Relabel the LPN and post a paired transfer between the two SKUs (net units zero); tell the supplier.",
    "LOST_PALLET": "Search the docks, transit lanes and overflow before adjusting; write off only with approval if not found.",
    "UNCONFIRMED_DISPATCH": "Confirm the shipment for the order (no stock adjustment); check proof of delivery and invoice the customer.",
    "UOM_ERROR": "Reverse the receipt and repost it in the PO unit of measure; no write-off.",
    "DUPLICATE_ADJUSTMENT": "Reverse the duplicate adjustment.",
    "DUPLICATE_RECEIPT": "Reverse the duplicate receipt and cancel the phantom LPN; warn accounts payable so the supplier is not paid twice.",
    "WRONG_SKU_RECEIPT": "Reverse the receipt on the wrong SKU and repost it on the SKU of the PO line.",
    "UNRECORDED_DAMAGE": "Post a damage write-off referencing the incident, with approval.",
    "COUNT_ERROR": "No adjustment. Recount; the system quantity is correct.",
}

MOVE_FIELDS = ["movement_id", "timestamp", "movement_type", "sku", "qty_units", "from_location",
               "to_location", "lpn", "reference", "delivery_note", "uom_entered", "qty_entered",
               "reason_code", "user", "device", "notes"]


def operating_days() -> list[date]:
    days, d = [], START
    while d <= END:
        if d.weekday() != 6:  # closed on Sundays
            days.append(d)
        d += timedelta(days=1)
    return days


class Warehouse:
    def __init__(self) -> None:
        self.rng = random.Random(SEED)
        self.moves: list[dict] = []
        self.bal: dict = defaultdict(int)    # (location, sku) -> system units
        self.delta: dict = defaultdict(int)  # (location, sku) -> physical minus system
        self.count_err: dict = defaultdict(int)  # (location, sku) -> counted minus physical
        self.pallets: dict[str, dict] = {}
        self.excluded: set[str] = set()      # LPNs used by planted cases; normal work leaves them alone
        self.po_lines: list[dict] = []
        self.open_po: dict = defaultdict(list)
        self.sku_on_order: set[str] = set()
        self.recounts: list[tuple] = []
        self.cases: dict[str, dict] = {}
        self.n = defaultdict(int)
        self.clock = datetime.combine(START, time(6, 0))
        self.locations: list[dict] = []
        self.free: dict[str, list[str]] = {}
        self.pickface: dict[str, str] = {}
        self.loc_type: dict[str, str] = {}
        self._build_locations()

    # ---------- setup ----------
    def _build_locations(self) -> None:
        for temp, (z, aisles, bays) in ZONES.items():
            self.free[temp] = []
            skus = [s for s in SKU.values() if s["temperature"] == temp]
            pf = iter(skus)
            for a in range(1, aisles + 1):
                for b in range(1, bays + 1):
                    for lvl in range(0, 4):
                        loc = f"{z}-{a:02d}-{b:02d}-{lvl}"
                        assigned = ""
                        if lvl == 0:
                            s = next(pf, None)
                            if s is None:
                                continue
                            assigned = s["sku"]
                            self.pickface[assigned] = loc
                            ltype = "PICKFACE"
                        else:
                            ltype = "RESERVE"
                            self.free[temp].append(loc)
                        self._add_loc(loc, z, ltype, temp, a, b, lvl, assigned)
        for loc, ltype in [("RCV-01", "DOCK_IN"), ("RCV-02", "DOCK_IN"), ("SHP-01", "DOCK_OUT"),
                           ("SHP-02", "DOCK_OUT"), ("TRANSIT-FL03", "TRANSIT"), ("TRANSIT-FL07", "TRANSIT"),
                           ("DMG-01", "DAMAGE")]:
            self._add_loc(loc, "DOCK" if ltype.startswith("DOCK") else ltype, ltype, "AMBIENT", "", "", "", "",
                          virtual="Y" if ltype == "TRANSIT" else "N")

    def _add_loc(self, loc, zone, ltype, temp, aisle, bay, level, sku, virtual="N") -> None:
        self.loc_type[loc] = ltype
        self.locations.append(dict(location_id=loc, zone=zone, location_type=ltype, temperature=temp,
                                   aisle=aisle, bay=bay, level=level, pickface_sku=sku, is_virtual=virtual))

    # ---------- primitives ----------
    def next_id(self, prefix: str, start: int) -> str:
        self.n[prefix] += 1
        return f"{prefix}-{start + self.n[prefix]}"

    def tick(self, lo: int = 1, hi: int = 4) -> datetime:
        self.clock += timedelta(minutes=self.rng.randint(lo, hi), seconds=self.rng.randint(0, 59))
        return self.clock

    def add(self, mtype, sku, qty, frm, to, user, device=None, **kw) -> dict:
        m = {f: "" for f in MOVE_FIELDS}
        m.update(timestamp=self.tick(), movement_type=mtype, sku=sku, qty_units=qty, from_location=frm,
                 to_location=to, user=user, device=device or RF.get(user, DESK_INV), _seq=len(self.moves))
        m.update(kw)
        if frm and qty:
            self.bal[(frm, sku)] -= qty
            assert self.bal[(frm, sku)] >= 0, (mtype, sku, frm)
        if to and qty:
            self.bal[(to, sku)] += qty
        self.moves.append(m)
        return m

    def phys(self, loc, sku) -> int:
        return self.bal[(loc, sku)] + self.delta[(loc, sku)]

    def avail(self, loc, sku) -> int:
        return min(self.bal[(loc, sku)], self.phys(loc, sku))

    def take_free(self, sku: str) -> str:
        pool = self.free[SKU[sku]["temperature"]]
        loc = self.rng.choice(pool)
        pool.remove(loc)
        return loc

    def release(self, loc: str) -> None:
        if self.loc_type.get(loc) == "RESERVE":
            temp = next(t for t, (z, _, _) in ZONES.items() if loc.startswith(z + "-"))
            self.free[temp].append(loc)

    def scan(self, p: dict, m: dict) -> None:
        if m["device"].startswith("RF"):
            p.update(last_scan_at=m["timestamp"], last_scan_location=m["to_location"] or m["from_location"],
                     last_scan_user=m["user"])

    # ---------- warehouse processes ----------
    def new_po(self, d: date, lines: list[tuple], supplier: str, lead: int = 3) -> list[dict]:
        po = self.next_id("PO", 24000)
        rows = []
        for i, (sku, uom, qty) in enumerate(lines, start=1):
            row = dict(po_id=po, line_no=i, supplier_id=supplier, sku=sku, uom=uom, qty_ordered=qty,
                       order_date=d - timedelta(days=lead), expected_date=d)
            self.po_lines.append(row)
            rows.append(row)
        return rows

    def receive(self, line: dict, dn: str, qty_units: int, uom: str, qty_entered: int, user: str,
                device: str | None = None, dock: str = "RCV-01", posted_sku: str | None = None):
        sku = posted_sku or line["sku"]
        lpn = self.next_id("P", 300000)
        m = self.add("RECEIPT", sku, qty_units, "", dock, user, device, lpn=lpn,
                     reference=f"{line['po_id']}/{line['line_no']}", delivery_note=dn,
                     uom_entered=uom, qty_entered=qty_entered)
        p = dict(lpn=lpn, sku=sku, qty_units=qty_units, location_id=dock, status="RECEIVED",
                 received_at=m["timestamp"], po_reference=m["reference"], delivery_note=dn,
                 last_scan_at="", last_scan_location="", last_scan_user="")
        self.scan(p, m)
        self.pallets[lpn] = p
        return lpn, m

    def putaway(self, lpn: str, user: str | None = None, device: str | None = None, loc: str | None = None):
        p = self.pallets[lpn]
        loc = loc or self.take_free(p["sku"])
        m = self.add("PUTAWAY", p["sku"], p["qty_units"], p["location_id"], loc,
                     user or self.rng.choice(FORKLIFT), device, lpn=lpn)
        p.update(location_id=loc, status="STORED")
        self.scan(p, m)
        return m

    def stored(self, sku: str) -> list[dict]:
        return sorted((p for p in self.pallets.values()
                       if p["sku"] == sku and p["status"] == "STORED" and p["lpn"] not in self.excluded),
                      key=lambda p: p["received_at"])

    def replen(self, sku: str) -> bool:
        pallets = self.stored(sku)
        if not pallets:
            return False
        p, pf = pallets[0], self.pickface[sku]
        m = self.add("REPLEN", sku, p["qty_units"], p["location_id"], pf, self.rng.choice(FORKLIFT), lpn=p["lpn"])
        self.release(p["location_id"])
        p.update(location_id=pf, status="REPLENISHED")
        self.scan(p, m)
        return True

    def pick(self, sku: str, units: int, so: str, user: str, dock: str):
        pf = self.pickface[sku]
        for _ in range(3):
            if self.avail(pf, sku) >= units:
                break
            if not self.replen(sku):
                return None
        if self.avail(pf, sku) < units:
            return None
        case = SKU[sku]["case_qty"]
        return self.add("PICK", sku, units, pf, dock, user, reference=so, uom_entered="CS",
                        qty_entered=units // case)

    def confirm(self, picks: list[dict]) -> None:
        user = self.rng.choice(SHIPPING)
        for m in picks:
            self.add("SHIP_CONFIRM", m["sku"], m["qty_units"], m["to_location"], "", user,
                     reference=m["reference"])

    def incident(self, sku: str, loc: str, user: str, note: str) -> dict:
        return self.add("INCIDENT", sku, 0, "", loc, user, reference=self.next_id("INC", 3000), notes=note)

    def adjust(self, sku: str, loc: str, qty: int, reason: str, ref: str, user: str, note: str = "") -> dict:
        frm, to = (loc, "") if qty < 0 else ("", loc)
        return self.add("ADJUST", sku, abs(qty), frm, to, user, DESK_INV, reason_code=reason,
                        reference=ref, notes=note, qty_entered=qty, uom_entered="EA")

    def short_pick(self, sku: str, note: str, user: str | None = None) -> dict:
        return self.add("SHORT_PICK", sku, 0, self.pickface[sku], "", user or self.rng.choice(PICKERS),
                        notes=note)

    def consume(self, sku: str, units: int) -> None:
        """Someone takes product from the pick face and never scans it. No movement is written."""
        pf = self.pickface[sku]
        while self.avail(pf, sku) < units + 2 * SKU[sku]["case_qty"]:
            assert self.replen(sku), sku
        self.delta[(pf, sku)] -= units

    # ---------- daily routine ----------
    def run(self, hooks: dict) -> None:
        days = operating_days()
        for s in SKU.values():  # opening stock: 3 pallets per SKU
            self.sku_on_order.add(s["sku"])
        by_sup = defaultdict(list)
        for s in SKU.values():
            by_sup[s["supplier_id"]].append((s["sku"], "CS", 3 * s["cases_per_pallet"]))
        opening = START - timedelta(days=1)  # opening stock arrives the day before go-live, no picking
        for sup, lines in by_sup.items():
            self.open_po[opening].append(self.new_po(opening, lines, sup, lead=7))
        self.clock = datetime.combine(opening, time(6, 0))
        self.receive_due(opening)

        for i, d in enumerate(days):
            self.clock = datetime.combine(d, time(6, self.rng.randint(0, 15)))
            for hook in hooks.get(d, []):
                hook(self, d)
            self.receive_due(d)
            orders = self.picking()
            self.noise(d)
            self.clock = max(self.clock, datetime.combine(d, time(17, 0)))
            for picks in orders:
                self.confirm(picks)
            self.plan_purchases(d, days, i)

    def receive_due(self, d: date) -> None:
        for lines in self.open_po.pop(d, []):
            dn = self.next_id("DN", 70000)
            dock = self.rng.choice(["RCV-01", "RCV-02"])
            user = self.rng.choice(RECEIVERS)
            desktop = self.rng.random() < 0.12  # some normal receipts are keyed on the desktop
            lpns = []
            for line in lines:
                s = SKU[line["sku"]]
                for _ in range(line["qty_ordered"] // s["cases_per_pallet"]):
                    lpn, _ = self.receive(line, dn, s["cases_per_pallet"] * s["case_qty"], "CS",
                                          s["cases_per_pallet"], user, DESK_RCV if desktop else None, dock)
                    lpns.append(lpn)
                self.sku_on_order.discard(line["sku"])
            self.tick(5, 20)
            for lpn in lpns:
                self.putaway(lpn)

    def picking(self) -> list[list[dict]]:
        lines = []
        for s in SKU.values():
            for _ in range(self.rng.choice([0, 1, 1, 2, 2, 3])):
                cases = self.rng.randint(1, max(1, s["cases_per_pallet"] // 12))
                lines.append((s["sku"], cases * s["case_qty"]))
        self.rng.shuffle(lines)
        orders = []
        while lines:
            k = self.rng.randint(1, 6)
            chunk, lines = lines[:k], lines[k:]
            so = self.next_id("SO", 510000)
            user, dock = self.rng.choice(PICKERS), self.rng.choice(["SHP-01", "SHP-02"])
            picks = [m for sku, units in chunk if (m := self.pick(sku, units, so, user, dock))]
            if picks:
                orders.append(picks)
        return orders

    def noise(self, d: date) -> None:
        normal = [s for s in SKU if s not in CASE_SKUS]
        if self.rng.random() < 0.35:  # relocate a pallet
            pool = [p for s in normal for p in self.stored(s)]
            if pool:
                p = self.rng.choice(pool)
                frm, to = p["location_id"], self.take_free(p["sku"])
                m = self.add("MOVE", p["sku"], p["qty_units"], frm, to, self.rng.choice(FORKLIFT), lpn=p["lpn"])
                self.release(frm)
                p["location_id"] = to
                self.scan(p, m)
        if self.rng.random() < 0.15:  # damage that IS written off: incident + adjustment
            sku = self.rng.choice(normal)
            case, pf = SKU[sku]["case_qty"], self.pickface[sku]
            n = self.rng.randint(1, 3)
            if self.avail(pf, sku) >= n * case:
                inc = self.incident(sku, pf, self.rng.choice(PICKERS),
                                    f"{n} case(s) damaged during picking (crushed/leaking). Moved to bin for disposal.")
                self.tick(10, 40)
                self.adjust(sku, pf, -n * case, "DAMAGE", inc["reference"], SUPERVISOR,
                            f"Write-off for {inc['reference']}")
        if self.rng.random() < 0.07:  # short pick that turned out fine
            sku = self.rng.choice(normal)
            self.short_pick(sku, "Picker reported shelf short. Supervisor found the cases behind the next pallet; "
                                 "no difference.")

    def plan_purchases(self, d: date, days: list[date], i: int) -> None:
        if i + 2 >= len(days):
            return
        by_sup = defaultdict(list)
        for s in SKU.values():
            if s["sku"] in self.sku_on_order:
                continue
            if len(self.stored(s["sku"])) < 2:
                by_sup[s["supplier_id"]].append((s["sku"], "CS", 2 * s["cases_per_pallet"]))
                self.sku_on_order.add(s["sku"])
        eta = days[i + 2]
        for sup, lines in sorted(by_sup.items()):
            self.open_po[eta].append(self.new_po(eta, lines, sup, lead=(eta - d).days))

    # ---------- planted cases ----------
    def case(self, cid: str, sku: str, cause: str, difficulty: str, secondary: str = "",
             mirror: str = "") -> dict:
        c = self.cases.setdefault(cid, dict(case_id=cid, sku=sku, root_cause=cause, secondary_cause=secondary,
                                            mirror_case_id=mirror, difficulty=difficulty, planted=0,
                                            evidence=[], refs=[]))
        return c

    def dedicated(self, sku: str, d: date, *, uom="CS", po_qty=None, qty_units=None, qty_entered=None,
                  entered_uom=None, user=None, device=None, dock="RCV-01", posted_sku=None, store=True):
        """A single-line PO received for a planted case. Its pallet is kept out of normal picking."""
        s = SKU[sku]
        po_qty = po_qty if po_qty is not None else s["cases_per_pallet"]
        line = self.new_po(d, [(sku, uom, po_qty)], s["supplier_id"])[0]
        dn = self.next_id("DN", 70000)
        qty_units = qty_units if qty_units is not None else s["cases_per_pallet"] * s["case_qty"]
        lpn, rec = self.receive(line, dn, qty_units, entered_uom or uom,
                                qty_entered if qty_entered is not None else po_qty,
                                user or self.rng.choice(RECEIVERS), device, dock, posted_sku)
        self.excluded.add(lpn)
        put = None
        if store:
            self.tick(5, 25)
            put = self.putaway(lpn)
        return line, dn, lpn, rec, put


CASE_SKUS = {"SKU-2011", "SKU-3003", "SKU-1001", "SKU-1002", "SKU-2002", "SKU-1021", "SKU-4004", "SKU-2010",
             "SKU-3001", "SKU-4007", "SKU-1040", "SKU-5001", "SKU-1010", "SKU-4003", "SKU-4001", "SKU-4002",
             "SKU-4006", "SKU-5003", "SKU-2020", "SKU-3005"}


def plant_cases() -> dict:
    """Each hook runs at the start of an operating day. Returns {date: [hooks]}."""
    hooks: dict = defaultdict(list)
    ctx: dict = {}

    def on(day: int):
        def wrap(fn):
            hooks[date(2026, 11, day)].append(fn)
            return fn
        return wrap

    # CASE-01 Unscanned consumption: energy drinks taken from the pick face, never scanned.
    for day, units in [(12, 7), (17, 5), (21, 9)]:
        @on(day)
        def _(w, d, units=units):
            c = w.case("CASE-01", "SKU-2011", "UNSCANNED_CONSUMPTION", "medium")
            w.consume("SKU-2011", units)
            c["planted"] -= units

    @on(19)
    def _(w, d):
        c = w.case("CASE-01", "SKU-2011", "UNSCANNED_CONSUMPTION", "medium")
        m = w.short_pick("SKU-2011", "Picker reported fewer loose cans on the shelf than the RF screen showed.")
        c["refs"].append(m)
        c["evidence"].append(lambda: f"SHORT_PICK {m['movement_id']} at the pick face; no adjustment, order or "
                                     "incident explains it")

    @on(25)
    def _(w, d):
        c = w.case("CASE-01", "SKU-2011", "UNSCANNED_CONSUMPTION", "medium")
        m = w.short_pick("SKU-2011", "Shelf short again at the energy drink pick face. Opened cases on the shelf.")
        c["refs"].append(m)
        c["evidence"].append(lambda: f"second SHORT_PICK {m['movement_id']}; variance of 21 cans is not a whole "
                                     "case (24)")

    # CASE-02 Unscanned consumption: chocolate bars.
    for day, units in [(10, 12), (16, 11), (23, 14)]:
        @on(day)
        def _(w, d, units=units):
            c = w.case("CASE-02", "SKU-3003", "UNSCANNED_CONSUMPTION", "medium")
            w.consume("SKU-3003", units)
            c["planted"] -= units

    @on(24)
    def _(w, d):
        c = w.case("CASE-02", "SKU-3003", "UNSCANNED_CONSUMPTION", "medium")
        m = w.short_pick("SKU-3003", "Picker reported loose bars missing from opened cases at the pick face.")
        c["refs"].append(m)
        c["evidence"].append(lambda: f"SHORT_PICK {m['movement_id']}; variance of 37 bars is not a multiple of "
                                     "48 per case; no adjustment or incident")

    # CASE-03/04 Mislabelled pallet: label says diced tomatoes, pallet holds tomato paste.
    @on(16)
    def _(w, d):
        a = w.case("CASE-03", "SKU-1001", "MISLABELED_PALLET", "medium", mirror="CASE-04")
        b = w.case("CASE-04", "SKU-1002", "MISLABELED_PALLET", "hard", mirror="CASE-03")
        line, dn, lpn, rec, put = w.dedicated("SKU-1001", d)
        loc, units = put["to_location"], rec["qty_units"]
        w.delta[(loc, "SKU-1001")] -= units
        w.delta[(loc, "SKU-1002")] += units
        a["planted"] -= units
        b["planted"] += units
        for c in (a, b):
            c["refs"] += [rec, lpn]
        a["evidence"].append(lambda: f"receipt {rec['movement_id']} of {lpn} matches PO line {rec['reference']} "
                                     f"(SKU-1001) and was RF-scanned; at {loc} the counter found SKU-1002 on {lpn} "
                                     "and no SKU-1001; mirror of CASE-04 (+1,920 units, same supplier)")
        b["evidence"].append(lambda: f"overage equals CASE-03 shortage (1,920 units); the extra SKU-1002 sits on "
                                     f"{lpn} at {loc}, which the system holds as SKU-1001 (receipt "
                                     f"{rec['movement_id']}); no SKU-1002 receipt explains it")

    # CASE-05 Lost pallet at the dock (+ secondary: a few unscanned bottles).
    for day, units in [(13, 4), (20, 5)]:
        @on(day)
        def _(w, d, units=units):
            c = w.case("CASE-05", "SKU-2002", "LOST_PALLET", "hard", secondary="UNSCANNED_CONSUMPTION")
            w.consume("SKU-2002", units)
            c["planted"] -= units

    @on(19)
    def _(w, d):
        c = w.case("CASE-05", "SKU-2002", "LOST_PALLET", "hard", secondary="UNSCANNED_CONSUMPTION")
        line, dn, lpn, rec, _ = w.dedicated("SKU-2002", d, dock="RCV-02", store=False)
        w.delta[("RCV-02", "SKU-2002")] -= rec["qty_units"]
        c["planted"] -= rec["qty_units"]
        c["refs"] += [rec, lpn]
        c["evidence"].append(lambda: f"{lpn} received by RF at RCV-02 ({rec['movement_id']}) and never put away; "
                                     f"PO line {rec['reference']} received once, not twice; count found nothing at "
                                     "RCV-02. Remaining 9 units (not a whole case) point to small unscanned use")

    # CASE-06 Lost pallet: forklift picked it up and never dropped it.
    @on(11)
    def _(w, d):
        line, dn, lpn, rec, put = w.dedicated("SKU-1021", d)
        ctx["c06"] = (lpn, put)

    @on(18)
    def _(w, d):
        c = w.case("CASE-06", "SKU-1021", "LOST_PALLET", "medium")
        lpn, put = ctx["c06"]
        p = w.pallets[lpn]
        m = w.add("MOVE", "SKU-1021", p["qty_units"], p["location_id"], "TRANSIT-FL07", "r.wilson", lpn=lpn,
                  notes="Move task started")
        w.release(p["location_id"])
        p.update(location_id="TRANSIT-FL07", status="IN_TRANSIT")
        w.scan(p, m)
        w.delta[("TRANSIT-FL07", "SKU-1021")] -= p["qty_units"]
        c["planted"] -= p["qty_units"]
        c["refs"] += [m, lpn]
        c["evidence"].append(lambda: f"MOVE {m['movement_id']} took {lpn} onto forklift TRANSIT-FL07 and no drop "
                                     "was ever scanned; the pallet has no real location")

    # CASE-07 Unconfirmed dispatch: cheddar picked to SHP-01, truck left, no confirmation.
    @on(24)
    def _(w, d):
        c = w.case("CASE-07", "SKU-4004", "UNCONFIRMED_DISPATCH", "easy")
        so = w.next_id("SO", 510000)
        m = w.pick("SKU-4004", 120, so, "p.vega", "SHP-01")
        assert m
        w.delta[("SHP-01", "SKU-4004")] -= 120
        c["planted"] -= 120
        c["refs"].append(m)
        c["evidence"].append(lambda: f"order {so} picked to SHP-01 ({m['movement_id']}, 10 cases) with no "
                                     "SHIP_CONFIRM; every other order was confirmed the same day")

    # CASE-08 Unconfirmed dispatch (+ secondary: a damage adjustment posted twice).
    @on(14)
    def _(w, d):
        c = w.case("CASE-08", "SKU-2010", "UNCONFIRMED_DISPATCH", "hard", secondary="DUPLICATE_ADJUSTMENT")
        pf = w.pickface["SKU-2010"]
        while w.avail(pf, "SKU-2010") < 200:
            assert w.replen("SKU-2010")
        inc = w.incident("SKU-2010", pf, "s.okafor", "12 cans crushed by a pallet jack at the pick face. Disposed.")
        w.tick(10, 30)
        a1 = w.adjust("SKU-2010", pf, -12, "DAMAGE", inc["reference"], SUPERVISOR, f"Write-off for {inc['reference']}")
        w.tick(2, 4)
        a2 = w.adjust("SKU-2010", pf, -12, "DAMAGE", inc["reference"], CLERK, f"Write-off for {inc['reference']}")
        w.delta[(pf, "SKU-2010")] += 12  # 12 really left the shelf, the system took off 24
        c["planted"] += 12
        c["refs"] += [a1, a2]
        c["evidence"].append(lambda: f"secondary: {a1['movement_id']} and {a2['movement_id']} both write off 12 "
                                     f"for {inc['reference']} (t.brown, then l.martin)")

    @on(26)
    def _(w, d):
        c = w.case("CASE-08", "SKU-2010", "UNCONFIRMED_DISPATCH", "hard", secondary="DUPLICATE_ADJUSTMENT")
        so = w.next_id("SO", 510000)
        m = w.pick("SKU-2010", 192, so, "b.harris", "SHP-02")
        assert m
        w.delta[("SHP-02", "SKU-2010")] -= 192
        c["planted"] -= 192
        c["refs"].append(m)
        c["evidence"].insert(0, lambda: f"order {so} picked to SHP-02 ({m['movement_id']}, 8 cases = 192) never "
                                        "confirmed; net variance -180 = -192 + 12")

    # CASE-09 UoM error: 60 cases of chips keyed as 60 units.
    @on(12)
    def _(w, d):
        c = w.case("CASE-09", "SKU-3001", "UOM_ERROR", "easy")
        line, dn, lpn, rec, put = w.dedicated("SKU-3001", d, uom="CS", po_qty=60, qty_units=60, qty_entered=60,
                                              entered_uom="EA", user="k.ngata")
        w.delta[(put["to_location"], "SKU-3001")] += 660
        c["planted"] += 660
        c["refs"] += [rec, lpn]
        c["evidence"].append(lambda: f"receipt {rec['movement_id']} entered 60 EA against PO line "
                                     f"{rec['reference']} ordered in CS; 60 cases x 12 = 720 units, 660 missing "
                                     "from the system")

    # CASE-10 UoM error: 36 single brie wheels keyed as 36 cases (+ secondary: 2 wheels dropped, not written off).
    @on(18)
    def _(w, d):
        c = w.case("CASE-10", "SKU-4007", "UOM_ERROR", "hard", secondary="UNRECORDED_DAMAGE")
        line, dn, lpn, rec, put = w.dedicated("SKU-4007", d, uom="EA", po_qty=36, qty_units=216, qty_entered=36,
                                              entered_uom="CS", user="d.rossi")
        w.delta[(put["to_location"], "SKU-4007")] -= 180
        c["planted"] -= 180
        ctx["c10"] = put["to_location"]
        c["refs"] += [rec, lpn]
        c["evidence"].append(lambda: f"receipt {rec['movement_id']} entered 36 CS against PO line "
                                     f"{rec['reference']} ordered as 36 EA (216 units in system, 36 delivered)")

    @on(23)
    def _(w, d):
        c = w.case("CASE-10", "SKU-4007", "UOM_ERROR", "hard", secondary="UNRECORDED_DAMAGE")
        loc = ctx["c10"]
        inc = w.incident("SKU-4007", loc, "a.silva", "2 brie wheels dropped while moving the pallet. Thrown away.")
        w.delta[(loc, "SKU-4007")] -= 2
        c["planted"] -= 2
        c["refs"].append(inc)
        c["evidence"].append(lambda: f"secondary: incident {inc['reference']} ({inc['movement_id']}) reports 2 "
                                     "wheels thrown away with no write-off; -182 = -180 - 2")

    # CASE-11 Duplicate adjustment: broken jars written off twice. Decoy: same size as CASE-19, opposite sign.
    @on(20)
    def _(w, d):
        c = w.case("CASE-11", "SKU-1040", "DUPLICATE_ADJUSTMENT", "easy")
        pf = w.pickface["SKU-1040"]
        while w.avail(pf, "SKU-1040") < 120:
            assert w.replen("SKU-1040")
        inc = w.incident("SKU-1040", pf, "l.nguyen", "4 cases of jars broken at the pick face. Disposed.")
        w.tick(15, 40)
        a1 = w.adjust("SKU-1040", pf, -48, "DAMAGE", inc["reference"], SUPERVISOR, f"Write-off for {inc['reference']}")
        w.tick(3, 5)
        a2 = w.adjust("SKU-1040", pf, -48, "DAMAGE", inc["reference"], CLERK, f"Write-off for {inc['reference']}")
        w.delta[(pf, "SKU-1040")] += 48
        c["planted"] += 48
        c["refs"] += [a1, a2]
        c["evidence"].append(lambda: f"{a1['movement_id']} and {a2['movement_id']} both write off 48 for "
                                     f"{inc['reference']}; same size as CASE-19 with opposite sign, but a "
                                     "different supplier, location and story: not a mirror")

    # CASE-12 Duplicate adjustment: found stock added twice.
    @on(17)
    def _(w, d):
        c = w.case("CASE-12", "SKU-5001", "DUPLICATE_ADJUSTMENT", "medium")
        pf = w.pickface["SKU-5001"]
        w.delta[(pf, "SKU-5001")] += 50  # 5 cases that were physically there but not in the system
        a1 = w.adjust("SKU-5001", pf, 50, "FOUND", "ADJ-8841", SUPERVISOR, "5 cases found behind the racking")
        w.tick(2, 4)
        a2 = w.adjust("SKU-5001", pf, 50, "FOUND", "ADJ-8841", SUPERVISOR, "5 cases found behind the racking")
        w.delta[(pf, "SKU-5001")] -= 100
        c["planted"] -= 50
        c["refs"] += [a1, a2]
        c["evidence"].append(lambda: f"{a1['movement_id']} and {a2['movement_id']} both add +50 FOUND with "
                                     "reference ADJ-8841, two minutes apart; only 5 cases were found")

    # CASE-13 Duplicate receipt at the dock: same delivery received by RF and again on the desktop.
    @on(13)
    def _(w, d):
        c = w.case("CASE-13", "SKU-1010", "DUPLICATE_RECEIPT", "medium")
        line, dn, lpn, rec, _ = w.dedicated("SKU-1010", d, user="d.rossi", store=False)
        w.tick(3, 5)
        lpn2, rec2 = w.receive(line, dn, rec["qty_units"], "CS", line["qty_ordered"], "k.ngata", DESK_RCV)
        w.excluded.add(lpn2)
        w.tick(5, 15)
        w.putaway(lpn)
        w.delta[("RCV-01", "SKU-1010")] -= rec2["qty_units"]
        c["planted"] -= rec2["qty_units"]
        c["refs"] += [rec, rec2, lpn2]
        c["evidence"].append(lambda: f"PO line {rec['reference']} (1 pallet, {dn}) received twice: "
                                     f"{rec['movement_id']} by RF, then {rec2['movement_id']} on DESKTOP-RCV; "
                                     f"phantom {lpn2} never scanned, still at RCV-01")

    # CASE-14 Duplicate receipt, next day, with a desktop 'putaway' of the phantom pallet.
    @on(19)
    def _(w, d):
        line, dn, lpn, rec, put = w.dedicated("SKU-4003", d, user="k.ngata")
        ctx["c14"] = (line, dn, rec)

    @on(20)
    def _(w, d):
        c = w.case("CASE-14", "SKU-4003", "DUPLICATE_RECEIPT", "hard")
        line, dn, rec = ctx["c14"]
        lpn2, rec2 = w.receive(line, dn, rec["qty_units"], "CS", line["qty_ordered"], "d.rossi", DESK_RCV)
        w.excluded.add(lpn2)
        w.tick(5, 10)
        put2 = w.putaway(lpn2, user="d.rossi", device=DESK_RCV)
        w.delta[(put2["to_location"], "SKU-4003")] -= rec2["qty_units"]
        c["planted"] -= rec2["qty_units"]
        c["refs"] += [rec, rec2, put2, lpn2]
        c["evidence"].append(lambda: f"delivery {dn} received on {rec['timestamp']:%d %b} by RF "
                                     f"({rec['movement_id']}) and again next day on DESKTOP-RCV "
                                     f"({rec2['movement_id']}); PO line {rec['reference']} now 200% received; "
                                     f"phantom {lpn2} 'put away' from the desktop ({put2['movement_id']}), "
                                     "never RF-scanned, location found empty")

    # CASE-15/16 Receipt on the wrong SKU: lite milk delivered, whole milk keyed.
    @on(17)
    def _(w, d):
        a = w.case("CASE-15", "SKU-4001", "WRONG_SKU_RECEIPT", "medium", mirror="CASE-16")
        b = w.case("CASE-16", "SKU-4002", "WRONG_SKU_RECEIPT", "medium", mirror="CASE-15")
        line, dn, lpn, rec, put = w.dedicated("SKU-4002", d, user="d.rossi", device=DESK_RCV,
                                              posted_sku="SKU-4001")
        loc, units = put["to_location"], rec["qty_units"]
        w.delta[(loc, "SKU-4001")] -= units
        w.delta[(loc, "SKU-4002")] += units
        a["planted"] -= units
        b["planted"] += units
        for c in (a, b):
            c["refs"] += [rec, lpn]
        a["evidence"].append(lambda: f"receipt {rec['movement_id']} posted SKU-4001 against PO line "
                                     f"{rec['reference']}, which is for SKU-4002, keyed on DESKTOP-RCV; mirror of "
                                     "CASE-16 (+720)")
        b["evidence"].append(lambda: f"PO line {rec['reference']} for SKU-4002 shows no receipt of SKU-4002; the "
                                     f"counter found SKU-4002 on {lpn} at {loc}; mirror of CASE-15 (-720)")

    # CASE-17 Unrecorded damage: forklift pierced an egg pallet.
    @on(12)
    def _(w, d):
        ctx["c17"] = w.dedicated("SKU-4006", d)

    @on(21)
    def _(w, d):
        c = w.case("CASE-17", "SKU-4006", "UNRECORDED_DAMAGE", "easy")
        line, dn, lpn, rec, put = ctx["c17"]
        loc = put["to_location"]
        inc = w.incident("SKU-4006", loc, "j.chen", "Forklift tines went through the pallet. 6 cases of eggs broken, "
                                                     "disposed.")
        w.delta[(loc, "SKU-4006")] -= 90
        c["planted"] -= 90
        c["refs"] += [inc, lpn]
        c["evidence"].append(lambda: f"incident {inc['reference']} ({inc['movement_id']}) at {loc}: 6 cases "
                                     "(90 dozen) disposed; no ADJUST references it")

    # CASE-18 Unrecorded damage: freezer door left open.
    @on(10)
    def _(w, d):
        ctx["c18"] = w.dedicated("SKU-5003", d)

    @on(25)
    def _(w, d):
        c = w.case("CASE-18", "SKU-5003", "UNRECORDED_DAMAGE", "medium")
        line, dn, lpn, rec, put = ctx["c18"]
        loc = put["to_location"]
        inc = w.incident("SKU-5003", loc, "a.silva", "Freezer door left open overnight, temperature alarm at 02:10. "
                                                     "10 cases soft, thrown away.")
        w.delta[(loc, "SKU-5003")] -= 60
        c["planted"] -= 60
        c["refs"] += [inc, lpn]
        c["evidence"].append(lambda: f"incident {inc['reference']} ({inc['movement_id']}): 10 cases (60 tubs) "
                                     "thrown away; no write-off posted")

    # CASE-19 Count error: sealed full coffee pallet, counter missed 4 cases.
    @on(20)
    def _(w, d):
        c = w.case("CASE-19", "SKU-2020", "COUNT_ERROR", "hard")
        line, dn, lpn, rec, put = w.dedicated("SKU-2020", d)
        w.count_err[(put["to_location"], "SKU-2020")] -= 48
        c["planted"] -= 48
        c["refs"] += [rec, put, lpn]
        c["evidence"].append(lambda: f"{lpn} at {put['to_location']} is a full pallet (60 cases) received and "
                                     f"RF put away ({put['movement_id']}) with no movement since; counted 4 cases "
                                     "short. Same size as CASE-11 with opposite sign: not a mirror")

    # CASE-20 Count error: peanuts counted twice at the pick face; recount matches the system.
    @on(27)
    def _(w, d):
        c = w.case("CASE-20", "SKU-3005", "COUNT_ERROR", "easy")
        pf = w.pickface["SKU-3005"]
        while w.avail(pf, "SKU-3005") < 150:
            assert w.replen("SKU-3005")
        w.count_err[(pf, "SKU-3005")] += 72
        w.recounts.append((pf, "SKU-3005"))
        c["planted"] += 72
        c["refs"].append(pf)
        c["evidence"].append(lambda: f"RECOUNT at {pf} by a second counter matches the system; no receipt, "
                                     "adjustment or found stock explains +72")

    return hooks


# ---------- output ----------
def count(w: Warehouse) -> list[dict]:
    keys = sorted({k for k, v in w.bal.items() if v} | {k for k in w.delta if w.phys(*k)})
    zone_counter = {"D": "c.lopez", "C": "n.kaur", "F": "n.kaur"}
    rows, n = [], 0
    clock = COUNT_START
    for loc, sku in keys:
        n += 1
        clock += timedelta(minutes=1, seconds=(n * 37) % 60)
        system = w.bal[(loc, sku)]
        counted = w.phys(loc, sku) + w.count_err[(loc, sku)]
        lpns = [p["lpn"] for p in w.pallets.values()
                if p["location_id"] == loc and p["status"] in ("RECEIVED", "STORED", "IN_TRANSIT")]
        note = ""
        others = [k for k in keys if k[0] == loc and k[1] != sku and w.phys(*k) and not w.bal[k]]
        if system and not counted and others:
            note = f"Pallet here holds a different product ({others[0][1]}), not this SKU"
        elif system and not counted:
            note = "Nothing found at this location"
        elif counted and not system:
            note = f"Product found that the system does not show here; label read: {', '.join(lpns)}"
        rows.append(dict(count_id=f"CC-{n:04d}", count_type="CYCLE", counted_at=clock, location_id=loc, sku=sku,
                         lpn=";".join(lpns), system_qty=system, counted_qty=counted, variance_units=counted - system,
                         counted_by=zone_counter.get(loc[0], "c.lopez"), counter_note=note))
    for loc, sku in w.recounts:
        n += 1
        system = w.bal[(loc, sku)]
        rows.append(dict(count_id=f"CC-{n:04d}", count_type="RECOUNT", counted_at=datetime(2026, 11, 30, 11, 5),
                         location_id=loc, sku=sku, lpn="", system_qty=system, counted_qty=w.phys(loc, sku),
                         variance_units=w.phys(loc, sku) - system, counted_by="n.kaur", counter_note="Blind recount"))
    return rows


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        wr.writeheader()
        for r in rows:
            wr.writerow({k: (v.strftime("%Y-%m-%d %H:%M:%S") if isinstance(v, datetime) else v)
                         for k, v in r.items()})


def generate(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    w = Warehouse()
    w.run(plant_cases())

    w.moves.sort(key=lambda m: (m["timestamp"], m["_seq"]))
    for i, m in enumerate(w.moves, start=1):
        m["movement_id"] = f"MV-{i:06d}"

    counts = count(w)
    by_sku = defaultdict(lambda: [0, 0])
    for r in counts:
        if r["count_type"] == "CYCLE":
            by_sku[r["sku"]][0] += r["system_qty"]
            by_sku[r["sku"]][1] += r["counted_qty"]

    cases = []
    for cid in sorted(w.cases):
        c = w.cases[cid]
        system, counted = by_sku[c["sku"]]
        assert counted - system == c["planted"], (cid, counted - system, c["planted"])
        s = SKU[c["sku"]]
        cases.append(dict(
            case_id=cid, sku=c["sku"], description=s["description"], system_qty=system, counted_qty=counted,
            variance_units=counted - system, variance_value=round((counted - system) * s["unit_cost"], 2),
            root_cause=c["root_cause"], secondary_cause=c["secondary_cause"], mirror_case_id=c["mirror_case_id"],
            difficulty=c["difficulty"], evidence="; ".join(f() for f in c["evidence"]),
            evidence_refs=";".join(r if isinstance(r, str) else r["movement_id"] for r in c["refs"]),
            recommended_action=ACTIONS[c["root_cause"]]))
    assert len(cases) == 20
    for sku, (system, counted) in by_sku.items():  # only planted SKUs may differ
        assert (counted != system) == (sku in CASE_SKUS), sku

    write_csv(out / "skus.csv", [dict(s, supplier_name=SUPPLIERS[s["supplier_id"]]) for s in SKU.values()],
              ["sku", "description", "category", "temperature", "case_qty", "cases_per_pallet", "unit_cost",
               "supplier_id", "supplier_name"])
    write_csv(out / "locations.csv", w.locations,
              ["location_id", "zone", "location_type", "temperature", "aisle", "bay", "level", "pickface_sku",
               "is_virtual"])
    write_csv(out / "pallets.csv", sorted(w.pallets.values(), key=lambda p: p["lpn"]),
              ["lpn", "sku", "qty_units", "location_id", "status", "received_at", "po_reference", "delivery_note",
               "last_scan_at", "last_scan_location", "last_scan_user"])
    write_csv(out / "purchase_order_lines.csv", sorted(w.po_lines, key=lambda r: (r["po_id"], r["line_no"])),
              ["po_id", "line_no", "supplier_id", "sku", "uom", "qty_ordered", "order_date", "expected_date"])
    write_csv(out / "movements.csv", w.moves, MOVE_FIELDS)
    write_csv(out / "cycle_counts.csv", counts,
              ["count_id", "count_type", "counted_at", "location_id", "sku", "lpn", "system_qty", "counted_qty",
               "variance_units", "counted_by", "counter_note"])
    write_csv(out / "root_causes.csv",
              [dict(code=a, name=b, description=c, typical_evidence=e) for a, b, c, e in ROOT_CAUSES],
              ["code", "name", "description", "typical_evidence"])
    write_csv(out / "eval_cases.csv", cases,
              ["case_id", "sku", "description", "system_qty", "counted_qty", "variance_units", "variance_value",
               "root_cause", "secondary_cause", "mirror_case_id", "difficulty", "evidence", "evidence_refs",
               "recommended_action"])
    print(f"{len(w.moves)} movements, {len(w.pallets)} pallets, {len(counts)} count lines, {len(cases)} cases -> {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data")
    generate(ap.parse_args().out)


if __name__ == "__main__":
    main()
