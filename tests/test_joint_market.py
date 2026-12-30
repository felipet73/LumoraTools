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
            today=TODAY, need=TERMS["need"], rows=[dict(part=part.copy(), gap=60, bids=self.bids)]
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
        self.assertEqual((p["missing"], p["units"], p["cents"], p["picks"]), (5, 0, 0, []))
        self.assertEqual(p["rows"][0]["cents"], 15250)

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
