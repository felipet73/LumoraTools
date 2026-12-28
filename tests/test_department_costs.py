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
