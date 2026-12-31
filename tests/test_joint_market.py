"""Synthetic quotes only. Stock is neither a warehouse reservation nor a purchase."""

from base64 import b64encode
from datetime import date
from hashlib import sha256
import unittest
import uuid

from test_joint_design import PROJECT, CONTEXT, RULES, lib, documents
from analytical_addon import joint_market as market, joint_design as design

TODAY = "2026-12-30"
TERMS = dict(order="2027-01-02", need="2027-01-10", priority="cost")


def quotes():
    rows = []
    for i, doc in enumerate(documents()[:3]):
        for name, price, count, days in (
            ("A", "2.35", 30, 6),
            ("B", "3.50", 150, 2),
            ("C", "0.10", 800, 9),
        ):
            rows.append(
                dict(
                    doc["record"],
                    proveedor=name,
                    oferta=f"DEMO-{name}{i}",
                    precioUSD=price,
                    disponibles=count,
                    plazoDias=days,
                    desde="2025-01-01",
                    hasta="2099-01-01",
                )
            )
    return rows


def packet(rows, idx=10):
    raw = (
        ";".join(market.COLUMNS)
        + "\n"
        + "\n".join(";".join(str(r[k]) for k in market.COLUMNS) for r in rows)
        + "\n"
    ).encode()
    return dict(
        kind="market",
        source=dict(
            shelf="work",
            id=str(uuid.UUID(int=idx)),
            name="Biblioteca.csv",
            version=3,
            folderId="documents",
            digest=sha256(raw).hexdigest(),
        ),
        content=b64encode(raw).decode(),
    )


def book(rows=None):
    return dict(
        lib.parse(PROJECT, CONTEXT, [packet(rows or quotes()), *documents()[3:]], RULES),
        terms=market.terms(TERMS, date.fromisoformat(TODAY)),
        chosen={},
        asOf=TODAY,
    )


def rank(data):
    parts = [
        dict(host="Viga", device=lib.device("cabeza", 14, 32, 12, 72)),
        dict(host="Viga2", device=lib.device("cabeza", 14, 32, 14, 48)),
        dict(host="Columna", device=lib.device("cabeza", 20, 45, 15, 48)),
        dict(host="Columna", device=lib.device("acoplador", 20, 38, 80, 48, 630)),
    ]
    groups = lib.evaluate(data, parts, today=TODAY)
    options = {}
    choices = next(design.ranked(groups, RULES, TODAY, data, options))
    return market.summary(data["terms"], [options[code] for code, _ in choices.values()])


class Library(unittest.TestCase):
    def test_allocation_by_price_or_speed_ignores_late_supply(self):
        data = book()
        plan = rank(data)
        self.assertEqual(plan["quantity"], 216)
        self.assertEqual(plan["cents"], 90 * 235 + 126 * 350)
        self.assertEqual(plan["arrival"], "2027-01-08")
        line = next(r for r in plan["lines"] if r["bar"] == 14)
        self.assertEqual(line["available"], 180)
        self.assertEqual({o["vendor"]: o["units"] for o in line["offers"]}, {"A": 30, "B": 90, "C": 0})
        data["terms"]["priority"] = "speed"
        fast = rank(data)
        self.assertEqual(fast["arrival"], "2027-01-04")
        self.assertEqual(fast["cents"], 216 * 350)

    def test_product_selection_and_shortage(self):
        data = book()
        other = dict(data["catalog"][0], referencia="Alternativa", largoMM=15)
        data["catalog"].append(other)
        data["market"].append(
            dict(data["market"][0], referencia="Alternativa", largoMM=15, available=120, cents=230)
        )
        self.assertNotIn("Alternativa", {x["item"] for x in rank(data)["lines"]})
        data["test"].append(dict(data["test"][0], referencia="Alternativa"))
        self.assertIn("Alternativa", {x["item"] for x in rank(data)["lines"]})
        data["test"][-1]["validoHasta"] = "2027-01-09"
        self.assertNotIn("Alternativa", {x["item"] for x in rank(data)["lines"]})
        data["market"][1]["end"] = "2027-01-01"
        with self.assertRaisesRegex(design.Unavailable, "faltan 90"):
            rank(data)

    def test_context_reuse_needs_new_evidence_and_reread(self):
        shared = packet(quotes())
        other = lib.parse(str(uuid.UUID(int=177)), CONTEXT, [shared], RULES)
        self.assertFalse(other["test"])
        with self.assertRaises(design.Unavailable):
            rank(dict(other, terms=TERMS))
        self.assertEqual(len(lib.parse(PROJECT, CONTEXT, [shared, *documents()], RULES)["catalog"]), 3)
        shared["source"]["digest"] = "0" * 64
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, [shared], RULES)

    def test_reject_conflicting_dimensions_or_duplicate_stock(self):
        for changes in (
            dict(proveedor=" a ", oferta="Otro"),
            dict(largoMM=19),
            dict(precioUSD="0.001"),
            dict(disponibles="30.4"),
            dict(plazoDias="-5"),
        ):
            rows = quotes()
            rows[1].update(changes)
            with self.assertRaises(ValueError):
                book(rows)
        for changes in (dict(priority="other"), dict(order="2025-01-01"), dict(need="2027-01-01")):
            with self.assertRaises(ValueError):
                market.terms(dict(TERMS, **changes), date.fromisoformat(TODAY))

    def test_only_fresh_reconciled_devices_leave_the_scene(self):
        data = book()
        plan = rank(data)
        groups = []
        for line in plan["lines"]:
            p = next(p for p in data["catalog"] if p["referencia"] == line["item"])
            groups.append(
                dict(
                    state="OK",
                    selected=line["id"],
                    count=line["quantity"],
                    options=[dict(product=p, id=line["id"])],
                )
            )
        review = dict(supply=plan, groups=groups)
        self.assertEqual(sum(l["quantity"] for l in market.requirements(review)["lines"]), 216)
        self.assertIsNone(market.requirements(dict(review, stale=True)))
        groups[0]["count"] += 1
        self.assertIsNone(market.requirements(review))
        groups[0]["count"] -= 1
        groups[0]["state"] = "REVISAR"
        self.assertIsNone(market.requirements(review))


class ActualQuotes(unittest.TestCase):
    def setUp(self):
        from analytical_addon import joint_quotes

        self.optimize = joint_quotes.optimize
        part = dict(item="Prueba", lot="XYZ", quantity=80)
        self.demand = dict(need=TERMS["need"], lines=[part])
        self.bids = [
            dict(
                quoteId=str(uuid.uuid4()),
                supplierId=str(uuid.uuid4()),
                version=2,
                days=days,
                capacity=cap,
                minimum=1,
                taxBp=0,
                freight=0,
                orderMin=0,
                tiers=[],
                cents=cents,
                until=until,
            )
            for days, cap, cents, until in [
                (5, 40, 250, "2027-01-03"),
                (2, 60, 350, "2027-01-05"),
                (9, 60, 100, "2027-01-05"),
                (0, 80, 30, TODAY),
            ]
        ]
        self.book = dict(
            pricing=2,
            today=TODAY,
            need=TERMS["need"],
            rows=[dict(part=part.copy(), gap=60, bids=self.bids)],
        )

    def plan(self, p="cost", d=TERMS["order"]):
        return self.optimize(self.demand, self.book, p, d)

    def test_only_net_whole_on_time(self):
        cost = self.plan()
        self.assertEqual([x["units"] for x in cost["picks"]], [40, 20])
        self.assertEqual(cost["cents"], 17000)
        self.assertEqual(self.plan("speed")["cents"], 21000)
        self.assertEqual(self.plan(d="2027-01-04")["cents"], 21000)
        self.assertEqual({x["reason"] for x in cost["rows"][0]["offers"]}, {None, "late", "expired"})
        self.bids.reverse()
        self.assertEqual(cost, self.plan())
        self.book["rows"][0]["gap"] = 0
        self.assertEqual(self.plan()["picks"], [])

    def test_insufficient(self):
        self.bids[1]["capacity"] = 15
        p = self.plan()
        self.assertEqual((p["missing"], p["units"], p["cents"], p["picks"]), (60, 0, 0, []))
        self.assertEqual(p["rows"][0]["cents"], 0)

    def test_mismatch_and_double_count(self):
        with self.assertRaises(ValueError):
            self.plan(d="2025-01-01")
        self.bids.append(self.bids[0])
        with self.assertRaises(ValueError):
            self.plan()
        self.bids.pop()
        self.book["rows"][0]["part"]["lot"] = "OTHER"
        with self.assertRaises(ValueError):
            self.plan()

    def test_landed_cost_and_volume_breaks(self):
        a, b = self.bids[:2]
        a.update(minimum=30, freight=750, taxBp=1500, tiers=[{"from": 40, "bp": 1000}])
        b.update(freight=500, taxBp=1500, tiers=[{"from": 20, "bp": 500}])
        p = self.plan()
        self.assertEqual(
            [p[k] for k in ("base", "discount", "vat", "shipping", "cents")],
            [17000, 1350, 2348, 1250, 19248],
        )
        self.assertEqual([o["units"] for o in p["picks"]], [40, 20])
        a["freight"] = 6000
        self.assertEqual(self.plan()["picks"], [dict(quoteId=b["quoteId"], version=2, units=60)])
        a["freight"] = 0
        b["tiers"].append({"from": 50, "bp": 3500})
        self.assertEqual(self.plan()["picks"][0]["units"], 60)
        b["tiers"][1]["bp"] = 100
        with self.assertRaises(ValueError):
            self.plan()

    def test_minimums_and_repricing(self):
        a, b = self.bids[:2]
        a.update(minimum=38)
        b.update(minimum=25, capacity=50)
        self.assertEqual(self.plan()["picks"], [])
        a.update(minimum=35)
        self.assertEqual([x["units"] for x in self.plan()["picks"]], [35, 25])
        a.pop("taxBp")
        self.assertEqual(self.plan()["picks"], [])
        self.assertIn("unknown", [x["reason"] for x in self.plan()["rows"][0]["offers"]])

    def test_joint_delivery_changes_best_supplier(self):
        a, b = self.bids[:2]
        a.update(cents=100, capacity=60, freight=1800, orderMin=10000)
        b.update(cents=120)
        second = dict(self.demand["lines"][0], item="coupler")
        self.demand["lines"].append(second)
        self.book["rows"].append(
            dict(
                part=second,
                gap=60,
                bids=[dict(a, quoteId=str(uuid.uuid4()), freight=1600), dict(b, quoteId=str(uuid.uuid4()))],
            )
        )
        p = self.plan()
        self.assertEqual((p["shipping"], p["cents"], p["units"]), (1800, 13800, 120))
        self.assertEqual(sum(x["cents"] for x in p["rows"]), p["cents"])
        self.book["rows"][1]["bids"][0]["days"] = 4
        self.assertEqual(self.plan()["cents"], 14400)

    def test_compare_to_exhaustive_splits(self):
        import random

        rng = random.Random(265)
        self.book["rows"][0]["gap"] = 10
        self.bids.pop()
        for _ in range(40):
            for x in self.bids:
                x.update(
                    cents=rng.randint(1, 990),
                    capacity=rng.randint(5, 10),
                    days=rng.randint(0, 6),
                    taxBp=rng.choice([0, 500, 1500]),
                    tiers=[{"from": 5, "bp": rng.randint(1, 3000)}],
                    minimum=rng.randint(1, 4),
                    freight=rng.randint(0, 550),
                    orderMin=rng.randint(0, 650),
                )
            costs = []
            for a in range(11):
                for b in range(11 - a):
                    parts = []
                    for n, x in zip((a, b, 10 - a - b), self.bids):
                        if not n:
                            continue
                        if n < x["minimum"] or n > x["capacity"]:
                            break
                        total = n * x["cents"]
                        if n >= 5:
                            total -= (total * x["tiers"][0]["bp"] + 5000) // 10000
                        if total < x["orderMin"]:
                            break
                        parts.append(total + (total * x["taxBp"] + 5000) // 10000 + x["freight"])
                    else:
                        costs.append(sum(parts))
            self.assertEqual(self.plan()["cents"], min(costs, default=0))

    def test_timed_delivery_capacity_and_consolidation(self):
        self.book.update(pricing=3, advance=0)
        row = self.book["rows"][0]
        row["windows"] = [dict(date="2027-01-04", units=20), dict(date="2027-01-10", units=40)]
        a, b = self.bids[:2]
        a.update(staged=True, freight=500, days=1, capacity=60, tiers=[{"from": 50, "bp": 1000}])
        b.update(staged=True, freight=900)
        first = self.plan()
        self.assertEqual(
            [(p["arrival"], p["units"]) for p in first["picks"]], [("2027-01-04", 20), ("2027-01-10", 40)]
        )
        self.assertEqual(first["cents"], 16000)
        self.book["advance"] = 6
        joined = self.plan()
        self.assertEqual((joined["cents"], joined["shipping"], joined["discount"]), (14000, 500, 1500))
        self.assertEqual(joined["baseline"], dict(cents=16000, shipping=1000, deliveries=2, bounded=False))
        self.assertEqual(joined["picks"][0]["arrival"], "2027-01-04")
        a.update(capacity=40, tiers=[])
        self.book["advance"] = 0
        self.assertEqual(self.plan()["units"], 60)
        self.assertEqual(sum(x["units"] for x in self.plan()["picks"] if x["quoteId"] == a["quoteId"]), 40)
        b.update(days=4)
        a.update(days=3)
        self.assertEqual(self.plan()["picks"], [])

    def test_calendar_joins_different_leads_and_respects_consent(self):
        a, b = self.bids[:2]
        a.update(staged=True, days=1, capacity=60, freight=1600)
        row = self.book["rows"][0]
        row["bids"] = [a]
        row["windows"] = [dict(date="2027-01-06", units=60)]
        other = dict(row["part"], item="coupler")
        self.demand["lines"].append(other)
        later = dict(a, quoteId=str(uuid.uuid4()), days=4, freight=1200)
        self.book["rows"].append(
            dict(part=other, gap=60, bids=[later], windows=[dict(date="2027-01-10", units=60)])
        )
        self.book.update(pricing=3, advance=4)
        p = self.plan()
        self.assertEqual((p["shipping"], p["units"]), (1600, 120))
        self.assertEqual({x["arrival"] for x in p["picks"]}, {"2027-01-06"})
        later["staged"] = False
        later["days"] = 5
        self.assertEqual(self.plan()["shipping"], 2800)

        # A fixed load on the fifth can carry the other reference early.
        later["days"] = 3
        self.book["advance"] = 5
        joined = self.plan()
        self.assertEqual((joined["shipping"], joined["units"]), (1600, 120))
        self.assertIsNone(joined["baseline"])
        self.assertEqual({p["arrival"] for p in joined["picks"]}, {"2027-01-05"})

    def test_warehouse_pricing_and_reductions_mid_week(self):
        row = self.book["rows"][0]
        a = dict(self.bids[0], staged=True, days=1, capacity=60, freight=500)
        row.update(bids=[a], windows=[dict(date="2027-01-04", units=20), dict(date="2027-01-10", units=40)])
        limits = [dict(date=TODAY, free=40)]
        self.book.update(pricing=4, advance=6, storage=dict(daily=125, limits=limits))
        p = self.plan()
        self.assertEqual(
            (p["purchaseCents"], p["unitDays"], p["storageCents"], p["cents"]), (15500, 240, 300, 15800)
        )
        self.assertEqual(p["baseline"]["cents"], 16000)
        self.book["storage"]["daily"] = 300
        self.assertEqual(self.plan()["storageCents"], 0)
        self.book["storage"]["daily"] = 0
        limits.extend([dict(date="2027-01-07", free=39), dict(date="2027-01-09", free=40)])
        p = self.plan()
        self.assertEqual([x["units"] for x in p["picks"]], [20, 40])
        self.assertTrue(p["spaceLimited"])
        a.update(staged=False, days=2)
        self.assertEqual(self.plan()["missing"], 60)
        limits[1]["free"] = 40
        self.assertEqual(self.plan()["missing"], 0)

    def test_warehouse_shared_across_lots_and_released_on_use(self):
        self.book.update(pricing=4, advance=7, storage=dict(daily=25, limits=[dict(date=TODAY, free=60)]))
        row = self.book["rows"][0]
        a = dict(self.bids[0], days=1, capacity=60, freight=0)
        row.update(bids=[a], windows=[dict(date="2027-01-06", units=60)])
        other = dict(row["part"], item="other")
        self.demand["lines"].append(other)
        later = dict(a, quoteId=str(uuid.uuid4()), days=3)
        self.book["rows"].append(
            dict(part=other, gap=60, bids=[later], windows=[dict(date="2027-01-08", units=60)])
        )
        self.assertEqual(self.plan()["missing"], 60)
        later["days"] = 4
        p = self.plan()
        self.assertEqual((p["missing"], p["unitDays"], p["storageCents"]), (0, 300, 75))
        self.book["storage"]["limits"][0]["free"] = 0
        self.assertEqual(self.plan()["missing"], 120)
        a["staged"] = later["staged"] = True
        self.assertEqual((self.plan()["missing"], self.plan()["unitDays"]), (0, 0))
