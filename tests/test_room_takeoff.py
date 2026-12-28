import importlib.util
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("room_takeoff",Path(__file__).resolve().parents[1]/"blender/lumora_blender/room_takeoff.py")
t=importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)


class Distribution(unittest.TestCase):
    def setUp(self):
        self.rooms=[dict(id=k,unit=u) for k,u in zip("abcd","AABC")]
        self.finish=[dict(id=k,floor=n) for k,n in zip("abcd",[10,20,20,10])]
        self.source=dict(id="1D9iPeEI18nQVN$DBZ2v_3",name="Muro",kind="wall",quantity=10.001,
                         cost=100.01,uom="m²",rooms=list("aabcd"),basis="area")

    def report(self,**changes):
        return t.calculate(self.rooms,dict(finishes=self.finish,shared=[dict(self.source,**changes)]))["allocations"]

    def test_single_source(self):
        for kind in ("wall","slab","mep"):
            result=self.report(kind=kind)
            self.assertEqual([r["cost"] for r in result],[50,33.34,16.67])
            self.assertEqual(sum(t.scaled(r["quantity"]) for r in result),10001)
            self.assertEqual(sum(t.scaled(r["cost"],100) for r in result),10001)
        self.assertEqual([r["cost"] for r in self.report(basis="equal")],[33.34,33.34,33.33])
        self.assertEqual(self.report(rooms=list("dcba")),self.report())

    def test_pending(self):
        self.assertEqual(self.report(rooms=[])[0]["unit"],"")
        self.assertIsNone(self.report(cost=None)[0]["cost"])
        self.rooms[1]["unit"]=""
        self.assertEqual(next(x["cost"] for x in self.report() if not x["unit"]),33.34)
        self.finish.pop()
        self.assertEqual(self.report(),[dict(id=self.source["id"],quantity=10.001,cost=100.01,unit="")])

    def test_invalid(self):
        for patch in [dict(rooms=["unknown"]),dict(cost=-1),dict(cost=.001),dict(quantity=.0001)]:
            with self.assertRaises(ValueError):
                self.report(**patch)
        with self.assertRaises(ValueError):
            t.calculate(self.rooms,dict(finishes=self.finish,shared=[self.source]*2))
        with self.assertRaises(ValueError):
            t.calculate(self.rooms,dict(finishes=self.finish*2,shared=[]))
