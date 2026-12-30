"""Physical continuity and joint tests, in building axes."""

import json
import unittest
import test_steel_resize as f
from analytical_addon import steel_continuity as sc
from copy import deepcopy


def fixture(N=3, d=16, ht=3, deep=0.65):
    a = f.IterativeSearch()
    a.setUp()
    data = deepcopy(a.model["input"])
    old = data["parts"]
    parts = []
    for i in range(N):
        for p in deepcopy(old):
            if p["kind"] == "IfcFooting":
                if i:
                    continue
                p["lo"][2] = -deep
            else:
                if p["kind"] == "IfcColumn":
                    p["hi"][2] = ht
                else:
                    for k in ("hi", "lo"):
                        p[k][2] += ht - 3
                for k in ("hi", "lo"):
                    p[k][2] += i * ht
            if i:
                p["name"] += "_" + str(i + 1)
            parts.append(p)
    m = f.resize.solve(dict(data, parts=parts, spectralDesign=True), "frame")
    cages = {}
    for p in m["parts"]:
        o = a.cages[p["name"].split("_")[0]]["options"]
        if p["kind"] == "IfcColumn":
            o = dict(o, vertical_d=d, pitch=90, start_pitch=90, end_pitch=90)
        cages[p["name"]] = f.steel.layout(p, o)
    return m, cages


def variant(span, width, bars, dia, high=3):
    m, c = fixture(ht=high)
    data = deepcopy(m["input"])
    for p in data["parts"]:
        for face in ("lo", "hi"):
            if p[face][0] > 3:
                p[face][0] += span - 6
            k = p["kind"]
            delta = width / 2 - 0.2
            sign = 1 if face == "hi" else -1
            if k == "IfcColumn":
                for j in (0, 1):
                    p[face][j] += sign * delta
            if k == "IfcBeam":
                axis = 0 if p["name"].startswith("B") else 1
                p[face][axis] -= sign * delta
    m = f.resize.solve(data, "frame")
    for p in m["parts"]:
        n = p["name"]
        o = c[n]["options"]
        if p["kind"] == "IfcColumn":
            o = dict(o, vertical_d=dia, faces=bars, side=bars - 2)
        if p["kind"] == "IfcBeam":
            o = dict(o, anchor_start=int(width * 1000 - 60), anchor_end=int(width * 1000 - 60))
        c[n] = f.steel.layout(p, o)
    return m, c


class ContinuityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.cages = variant(4, 0.5, 4, 20)
        _, cls.after, cls.stats = f.resize.finish(sc.search(cls.model, cls.cages, 9000, True, None, {}))
        cls.group = next(sc.stacks(cls.model["parts"]))

    def test_physical_coverage_and_quantity(self):
        self.assertEqual(self.stats["before"]["outside"], 0)
        self.assertEqual(self.stats["after"]["outside"], 0)
        self.assertLess(self.stats["after"]["pending"], self.stats["before"]["pending"])
        self.assertEqual(self.stats["after"]["starters"], 48)
        self.assertEqual(self.stats["after"]["splices"], 48)
        for p in self.group:
            n = p["name"]
            self.assertNotIn("pieces", self.cages[n])
            c = self.after[n]
            self.assertEqual(c, f.steel.layout(p, json.loads(json.dumps(c["options"]))))
            paths = list(f.steel.paths(c, (0.6, 0.8)))
            self.assertEqual(sc.detail.count(c), len(paths))
            self.assertAlmostEqual(
                sum(row[4] for row in f.steel.schedule(c)),
                sum(sc.centrelength(line) for _, _, line in paths),
                places=6,
            )
            self.assertTrue(all(sc.centrelength(line) <= 9.000001 for _, _, line in paths))
        plan = self.after["C00"]["options"]["stack"]
        self.assertEqual([(n, k, l) for n, k, _, l in plan["cuts"]], [("C00_2", 0, 990), ("C00_3", 1, 990)])
        self.assertGreater(plan["cuts"][1][2] - sum(plan["cuts"][0][2:]), 30 * 20)
        for z in (0, 3, 6):
            # No cuts at the interfaces, exactly twelve physical longitudinal lines.
            lines = [
                (c["origin"][2] + pts[0][2] / 1000, c["origin"][2] + pts[-1][2] / 1000)
                for c in [self.after[n] for n in plan["names"]]
                for _, d, pts in c["pieces"]
            ]
            self.assertEqual(sum(a < z < b for a, b in lines), 12)

    def test_no_extra_steel_for_uncut_lengths(self):
        joined = sc.candidate(self.model["parts"], self.group, self.cages, 12000, True)
        self.assertEqual([len(joined[p["name"]]["pieces"]) for p in self.group], [12, 0, 0])
        self.assertEqual(sum(c["splices"] for c in joined.values()), 0)
        self.assertEqual(
            sc.candidate(self.model["parts"], self.group, self.after, 9000, True),
            {p["name"]: self.after[p["name"]] for p in self.group},
        )
        with self.assertRaisesRegex(ValueError, "mitad central"):
            sc.candidate(self.model["parts"], self.group, self.cages, 6000, True)

    def test_alternate_6m_bar_groups(self):
        m, c = fixture()
        g = next(sc.stacks(m["parts"]))
        joined = sc.candidate(m["parts"], g, c, 6000, True)
        self.assertEqual(sum(a["splices"] for a in joined.values()), 12)
        self.assertTrue(
            all(sc.centrelength(line) <= 6000.00001 for a in joined.values() for _, _, line in a["pieces"])
        )

    def test_geometric_guards_and_selection(self):
        broken = deepcopy(self.group)
        broken[1]["lo"][2] += 0.005
        with self.assertRaisesRegex(ValueError, "hueco"):
            sc.connected(broken, self.cages)
        broken[1]["lo"][2] -= 0.005
        broken[1]["hi"][0] += 0.05
        with self.assertRaisesRegex(ValueError, "transición"):
            sc.connected(broken, self.cages)
        missing = dict(self.cages)
        del missing["C00_2"]
        with self.assertRaisesRegex(ValueError, "falta jaula"):
            sc.connected(self.group, missing)
        outdated = dict(self.after, C00_2=self.cages["C00_2"])
        with self.assertRaisesRegex(ValueError, "cadena"):
            sc.validate(self.model["parts"], outdated)
        _, new, t = f.resize.finish(sc.search(self.model, self.cages, 9000, True, {"C00"}, {}))
        self.assertEqual(new, self.cages)
        self.assertIn("completa", t["unresolved"][0]["reason"])
        _, _, t = f.resize.finish(
            sc.search(
                self.model, self.cages, 9000, True, {p["name"] for p in self.group}, {"C00_3": "bloqueada"}
            )
        )
        self.assertFalse(t["changed"])
        self.assertIn("bloqueada", t["unresolved"][0]["reason"])

    def test_inadequate_confinement_and_unresolved_hooks(self):
        c = self.after["C00"]
        self.assertTrue(sc.closure(c))
        damaged = deepcopy(c)
        damaged["ring"][0] = damaged["ring"][1]
        self.assertFalse(sc.closure(damaged))
        damaged = deepcopy(self.after["C00_2"])
        damaged["stations"][0] += 25
        review = f.checks.Review("C00")
        sc.seam(review, c, damaged, 28)
        self.assertTrue(any(r["state"] == "FUERA" for r in review.rows))
        study = self.stats["history"][0]["continuity"][0]
        self.assertTrue(any("Interferencia" in r["detail"] for r in study["issues"]))
        self.assertTrue(any(r["item"] == "Anclaje superior" for r in study["issues"]))

    def test_ifc_counts_unique_physical_bars(self):
        import ifcopenshell
        from ifcopenshell.util.element import get_psets
        from analytical_addon import frame_ifc

        snapshot = ifcopenshell.file.from_string(frame_ifc.snapshot(self.model, self.after).decode())
        bars = snapshot.by_type("IfcReinforcingBar")
        self.assertEqual(len(bars), sum(sc.detail.count(c) for c in self.after.values()))
        self.assertEqual(len(bars), len({b.GlobalId for b in bars}))
        self.assertAlmostEqual(
            sum(b.BarLength for b in bars),
            sum(r[4] for c in self.after.values() for r in f.steel.schedule(c)),
            delta=0.005,
        )
        cols = snapshot.by_type("IfcColumn")
        self.assertEqual(len(cols), 12)
        for col in cols:
            props = get_psets(col)
            self.assertEqual(props["Lumora_Continuidad"]["BarrasEnSeccion"], 12)
            self.assertEqual(props["Lumora_Armado"]["Barras"], len(self.after[col.Name]["pieces"]))
        bad = dict(self.after, C00=self.cages["C00"])
        with self.assertRaisesRegex(ValueError, "cadena"):
            frame_ifc.snapshot(self.model, bad)

    def test_elevated_axial_and_shallow_footing(self):
        rows = []
        loads = {"C00": {(0, "i"): (3, {"test": (3500, 0, 0)})}}
        sc.audit(self.model["parts"], self.after, rows, loads)
        self.assertTrue(
            any(
                r["host"] == "C00" and r["item"] == "Confinamiento especial" and r["state"] == "REVISAR"
                for r in rows
            )
        )
        model, cages = fixture(deep=0.35)
        group = next(sc.stacks(model["parts"]))
        new = sc.candidate(model["parts"], group, cages, 12000, True)
        self.assertFalse(new["C00"]["options"]["starters"])
        self.assertEqual(new["C00"]["splices"], 0)


if __name__ == "__main__":
    unittest.main()
