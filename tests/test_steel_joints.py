"""Joint detailing on a spectral frame in both directions."""

import unittest
from copy import deepcopy
from collections import Counter
import numpy as np
from test_steel_continuity import variant, f
from analytical_addon import steel_joints as j, frame_ifc


class JointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m, cls.initial = variant(4, 0.5, 4, 20)
        before = deepcopy(cls.initial)
        _, cls.new, cls.stats = f.resize.finish(
            j.search(cls.m, cls.initial, 9000, True, None, {}, dict(mechanical=True))
        )
        assert before == cls.initial
        cls.report = j.checks.audit(cls.m, cls.new)

    def test_both_axes_three_levels(self):
        rows = [r for r in self.report["rows"] if r.get("anchorKind")]
        self.assertEqual(len(rows), 48)
        self.assertEqual(len({r["support"] for r in rows}), 12)
        self.assertTrue(all(r["state"] == "OK" for r in rows))
        self.assertEqual(self.report["summary"]["outside"], 0)
        self.assertEqual(self.report["summary"]["splices"], 0)
        self.assertEqual(self.report["summary"]["spectralOutside"], 0)
        self.assertEqual(self.report["summary"]["biaxialOutside"], 0)
        self.assertEqual(len(self.stats["changed"]), 24)
        tally = Counter()
        for run in self.report["continuity"]:
            tally.update(run["joint"])
            self.assertLessEqual(run["longest"], run["stock"])
            self.assertTrue(any("tipo 2" in r["item"] and r["state"] == "REVISAR" for r in run["issues"]))
            self.assertTrue(any("cabeza" in r["item"] and r["state"] == "REVISAR" for r in run["issues"]))
        self.assertEqual(tally, Counter(rows=48, beamHeads=120, hooks=24, topHeads=48, couplers=48))

    def test_keep_laps_unless_requested(self):
        _, new, stats = f.resize.finish(j.search(self.m, self.initial, 9000, True, None, {}, {}))
        self.assertEqual(stats["after"]["splices"], 48)
        self.assertEqual(stats["after"]["outside"], 0)
        self.assertFalse(
            any(label == "Acoplador" for c in new.values() for label, *_ in c.get("devices", ()))
        )
        for run in stats["history"][0]["continuity"]:
            self.assertEqual(run["joint"]["rows"], 12)
            self.assertEqual(run["joint"]["clashes"], 0)

    def test_hoop_axis_and_diameters(self):
        for c in self.new.values():
            if c["kind"] != "Viga":
                continue
            rings = [
                np.asarray(pts)[:, 2] for label, _, pts in j.steel.paths(c, (1, 0)) if label == "Estribo"
            ]
            self.assertAlmostEqual(min(rings[0]), min(rings[1]))
            self.assertAlmostEqual(max(rings[0]), max(rings[1]))
            self.assertTrue(j.stack.closure(c))
            self.assertEqual([b[:3] for b in self.initial[c["name"]]["bars"]], [b[:3] for b in c["bars"]])

    def test_clearance_rechecked_and_missing_support(self):
        changed = deepcopy(self.new)
        changed["V0"]["options"]["joint"]["clear"] = 80
        rows = []
        j.review(self.m["parts"], changed, rows)
        self.assertTrue(any(r["state"] == "FUERA" and r.get("anchorKind") for r in rows))
        del changed["C00"]
        with self.assertRaises(ValueError):
            j.stack.validate(self.m["parts"], changed)

    def test_coupler_cut_and_insufficient_product(self):
        pieces = Counter()
        for c in self.new.values():
            for _, _, line in c.get("pieces", ()):
                a, b = j.global_line(c, line)[[0, -1]]
                pieces.update(tuple(np.round(x, 3)) for x in (a, b))
        for c in self.new.values():
            for label, outer, line, db in c.get("devices", ()):
                if label != "Acoplador":
                    continue
                self.assertEqual(outer, 38)
                self.assertEqual(db, 20)
                mid = j.global_line(c, line).mean(axis=0)
                self.assertEqual(pieces[tuple(np.round(mid, 3))], 2)
        c = self.new["C00"]
        for settings in (dict(capacity=150), dict(sleeve_d=20), dict(sleeve_l=10), dict(sleeve_d=100)):
            with self.assertRaises(ValueError):
                j.sleeve_data(20, c, settings)
        self.assertEqual(j.sleeve_data(20, c, dict(capacity=200, ref="example"))["capacity"], 200)

    def test_selection_and_locks(self):
        for selection, locks in [({"C00"}, {}), ({"C00", "C00_2", "C00_3"}, {"C00_2": "bloqueada"})]:
            _, new, stats = f.resize.finish(
                j.search(self.m, self.initial, 9000, True, selection, locks, {})
            )
            self.assertFalse(stats["changed"])
            self.assertTrue(stats["unresolved"])
            self.assertEqual(self.initial, new)

    def test_ifc_and_schedule(self):
        import ifcopenshell
        from ifcopenshell.util.element import get_psets

        file = ifcopenshell.file.from_string(frame_ifc.snapshot(self.m, self.new).decode())
        hardware = file.by_type("IfcMechanicalFastener")
        self.assertEqual(len(hardware), 216)
        bars = file.by_type("IfcReinforcingBar")
        self.assertEqual(
            len({x.GlobalId for x in bars + hardware}),
            sum(j.stack.detail.count(c) for c in self.new.values()),
        )
        self.assertAlmostEqual(
            sum(b.BarLength for b in bars),
            sum(r[4] for c in self.new.values() for r in j.steel.schedule(c)),
            delta=0.005,
        )
        for h in hardware:
            self.assertEqual(len(h.Decomposes), 1)
            self.assertGreater(h.NominalLength, 0)
            self.assertGreater(
                get_psets(h)["Lumora_Dispositivo"]["DiametroExteriorMM"], 1000 * h.NominalDiameter
            )
        for col in file.by_type("IfcColumn"):
            self.assertIn("AcopladoresDesdeBaseMM", get_psets(col)["Lumora_Continuidad"])
