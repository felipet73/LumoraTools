import importlib.util
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("department_costs",Path(__file__).resolve().parents[1]/"blender/lumora_blender/department_costs.py")
costs=importlib.util.module_from_spec(spec)
spec.loader.exec_module(costs)


class RoomCostTests(unittest.TestCase):
    def setUp(self):
        row=dict(sourceId="1D9iPeEI18nQVN$DBZ2v_3",concept="shared",measurementId="m",lineId="l",
                 unit="A",budgetCents=10001,materialCents=5000,stockCents=5500,otherCents=4000)
        self.doc=dict(format=costs.FORMAT,budgetId="b",modelId="f",rows=[row,dict(row,unit="B",otherCents=None)])

    def test_preserves_unknown(self):
        a,b=costs.summarize(self.doc)
        self.assertEqual(a["delta"],-501)
        self.assertIsNone(b["actual"])
        self.assertEqual(b["stock"],5500)

    def test_invalid(self):
        for edit in ({"unit":"A"},{"measurementId":"other"},{"budgetCents":-1},{"concept":"walls"}):
            doc={**self.doc,"rows":[self.doc["rows"][0],dict(self.doc["rows"][1],**edit)]}
            with self.assertRaises(ValueError):
                costs.summarize(doc)

    def test_components_are_not_additive_to_other_and_rooms_reconcile(self):
        row = self.doc["rows"][0]
        row.update(laborCents=2800, equipmentCents=1300, expenseCents=-100, line="Muro")
        part = dict(row, roomId="2D9iPeEI18nQVN$DBZ2v_3", room="Sala")
        row["rooms"] = [part]
        for by in ("department", "line", "room", "detail"):
            a, b = costs.summarize(self.doc, by)
            self.assertEqual((9500, 2800, 1300, -100), (a["actual"], a["labor"], a["equipment"], a["expense"]))
            self.assertIsNone(b["actual"])
        for field in ("expenseCents", "otherCents", "budgetCents"):
            part[field] += 1
            with self.assertRaises(ValueError):
                costs.summarize(self.doc)
            part[field] -= 1
        row["rooms"].append(part)
        with self.assertRaises(ValueError):
            costs.summarize(self.doc)

    def test_daily_minutes_reconcile_without_charging_again(self):
        row = self.doc["rows"][0]
        row.update(laborMinutes=425, equipmentMinutes=147)
        share = dict(row, roomId="2D9iPeEI18nQVN$DBZ2v_3", room="Sala")
        row["rooms"] = [share]
        for view in ("department", "room", "line", "detail"):
            a, b = costs.summarize(self.doc, view)
            self.assertEqual((425, 147, 9500), (a["laborMinutes"], a["equipmentMinutes"], a["actual"]))
            self.assertIsNone(b["laborMinutes"])
        share["equipmentMinutes"] += 1
        with self.assertRaises(ValueError):
            costs.summarize(self.doc)
        share["equipmentMinutes"] = row["equipmentMinutes"] = -1
        with self.assertRaises(ValueError):
            costs.summarize(self.doc)
