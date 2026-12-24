"""Reference sections, negative cases, detailing and checks on a solved frame."""

import math
import sys
import unittest
from importlib import import_module
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from test_frame import SITE, bay, geo, fe, part

steel = import_module("analytical_addon.reinforcement")
checks = import_module("analytical_addon.steel_checks")
detail = import_module("analytical_addon.steel_detail")
capacity = import_module("analytical_addon.steel_capacity")


class Pieces(unittest.TestCase):
    def setUp(self):
        self.by_name = {p["name"]: p for p in bay()}

    def test_contact_splice_has_two_tips_and_retains_the_hooks(self):
        spec = dict(
            hooked=1,
            physical=1,
            lap=825,
            lap_at=1200,
            lap_next=3300,
            anchor_start=340,
            anchor_end=340,
            top=3,
            top_d=16,
        )
        c = steel.layout(self.by_name["B0"], spec)
        before = steel.layout(self.by_name["B0"], dict(spec, physical=0))
        lines = list(detail.longitudinal(c))
        self.assertEqual(len(lines), 12)
        self.assertEqual(c["splices"], 6)
        for i, (_, _, path) in enumerate(detail.longitudinal(before)):
            _, d, left = lines[2 * i]
            name, _, right = lines[2 * i + 1]
            self.assertEqual(left[0], path[0])
            self.assertEqual(right[-1], path[-1])
            self.assertEqual(left[-1][2] - right[0][2], 825)
            self.assertAlmostEqual(math.dist(left[-1][:2], right[0][:2]), d)
            self.assertEqual(right[0][2], 3300 if name.endswith("B") else 1200)
            for a, b in zip(right[1:9], right[2:10]):
                self.assertLessEqual(math.dist(a[:2], b[:2]) * 6, b[2] - a[2] + 1e-6)
        one = steel.layout(self.by_name["B0"], dict(spec, lap_next=0))
        self.assertEqual(one["splices"], 3)
        for key, val in (("lap_next", 1500), ("lap_at", 10), ("lap_next", 4750), ("lap", 0)):
            with self.assertRaises(ValueError):
                steel.layout(self.by_name["B0"], dict(spec, **{key: val}))

    def test_starters_cross_ties_and_rotated_quantities(self):
        opt = dict(hooked=1, starters=1, embed=385, cross=1, vertical_d=20, tie=12, pitch=100)
        col = self.by_name["C00"]
        c = steel.layout(col, opt)
        paths = list(steel.paths(c, [0.6, 0.8]))
        self.assertEqual(len(paths), detail.count(c))
        self.assertEqual(sum(n for _, _, n, *_ in steel.schedule(c)), len(paths))
        self.assertAlmostEqual(
            sum(total for *_, total, kg in steel.schedule(c)),
            sum(steel.centrelength(line) for _, _, line in paths),
        )
        for name, d, line in paths[:8]:
            self.assertEqual(name, "Arranque continuo")
            self.assertAlmostEqual(line[0][2], -0.375)
            self.assertAlmostEqual(math.dist(line[0], line[1]), 0.24)
        for axis in "XY":
            ties = [path for name, _, path in paths if name == "Amarre " + axis]
            self.assertEqual(len(ties), len(c["stations"]))
            self.assertNotEqual(ties[0][0][:2], ties[1][0][:2])
        with self.assertRaises(ValueError):
            steel.layout(col, dict(opt, inward=1))
        wide = steel.layout(part("C", geo.COLUMN, 0, 0, 1.5, 0.9, 0.9, 3), dict(opt, inward=1))
        for _, _, pts in detail.longitudinal(wide):
            self.assertLess(math.dist(pts[0][:2], (450, 450)), math.dist(pts[1][:2], (450, 450)))
        for change in (dict(faces=2, side=0), dict(hooked=0), dict(embed=30), dict(pitch=60)):
            with self.assertRaises(ValueError):
                steel.layout(col, dict(opt, **change))

    def test_footing_and_actual_spliced_percentage(self):
        def findings(name, opts):
            cage = steel.layout(self.by_name[name], opts)
            doc = checks.audit({"parts": list(self.by_name.values())}, {name: cage})
            return {r["item"]: r["state"] for r in doc["rows"] if r["host"] == name}

        self.assertEqual(findings("C00", dict(starters=1, embed=460))["Arranques · fondo"], "FUERA")
        self.by_name.pop("Z00")
        self.assertEqual(findings("C00", dict(starters=1))["Arranques · apoyo"], "REVISAR")
        self.assertEqual(
            findings("B0", dict(physical=1, lap=800, lap_at=1500))["Acero traslapado"], "FUERA"
        )


class Capacity(unittest.TestCase):
    def setUp(self):
        self.m = geo.generate(bay())
        self.m["input"] = dict(site=dict(SITE, systemy="RC"))
        fe.solve(self.m, self.m["input"]["site"])
        self.cages = {p["name"]: steel.layout(p, dict(hooked=1)) for p in self.m["parts"]}

    def test_equilibrium_and_ductility(self):
        # Single layer at yield. Independent rectangular block reference.
        for probable, fy in ((False, 420), (True, 525)):
            a = 1000 * fy / (0.85 * 28 * 300)
            expected = 1000 * fy * (440 - a / 2) / 1e6
            self.assertAlmostEqual(
                capacity.strength(300, 500, ((440, 1000),), 28, probable=probable), expected
            )
        self.assertIsNone(capacity.strength(300, 500, ((440, 1000),), 28, axial=-500))
        self.assertIsNone(capacity.strength(300, 500, ((440, 1000),), 28, axial=3000, reduced=True))
        self.assertAlmostEqual(capacity.omega(3, 0.75), 1.15 + 0.13 * (3 / 1.8 - 1))
        self.assertEqual(capacity.omega(3, 1), 1)
        self.assertAlmostEqual(capacity.omega(1, 0.5), 1.15)

    def test_joint_confinement_opposite_faces_and_eccentricity(self):
        c = part("C", geo.COLUMN, 0, 0, 1.5, 0.4, 0.4, 3)
        bx = part("B", geo.BEAM, 0, 0, 2.75, 4, 0.3, 0.5)
        by = part("V", geo.BEAM, 0, 0, 2.75, 0.3, 4, 0.5)
        arms = [(0, "i", bx), (1, "i", by), (0, "j", bx), (1, "j", by)]
        for size, gamma in [(1, 1), (2, 1), (3, 1.25), (4, 1.7)]:
            self.assertEqual(capacity.joint_area(c, arms[:size], 0), (160000, size, gamma))
        self.assertEqual(capacity.joint_area(c, arms[::2], 0)[-1], 1.25)
        bx["lo"][1] += 0.1
        bx["hi"][1] += 0.1
        aj, n, gamma = capacity.joint_area(c, arms, 0)
        self.assertAlmostEqual(aj, 80000)
        self.assertEqual((n, gamma), (2, 1.25))

    def test_signed_actions_and_both_senses(self):
        for b in self.m["bars"]:
            np.testing.assert_allclose(capacity.section(b, b["length"]), b["actions"][6:], atol=1e-7)
        doc = checks.audit(self.m, self.cages)
        self.assertEqual(doc["summary"]["jointCases"], 16)
        self.assertEqual(doc["summary"]["joints"], 4)
        for j in doc["joints"]:
            self.assertEqual(j["gamma"], 1.0)
            self.assertAlmostEqual(j["phiVn"], 0.85 * math.sqrt(28) * 160)
            self.assertGreaterEqual(j["VjBound"], j["Vj"])
            self.assertAlmostEqual(j["VjBound"], j["Tpr"] + j["Vcol"])
            self.assertAlmostEqual(j["ratio"], j["Mnc"] / j["Mnb"])
            self.assertEqual(j["sign"], self.m["result"]["cases"][j["case"]][5 + "XY".index(j["axis"])])
        left = [j for j in doc["joints"] if j["host"] == "C00" and j["axis"] == "X"]
        self.assertNotEqual(left[0]["Mnb"], left[1]["Mnb"])
        self.assertTrue(any("V columna" in row["item"] for row in doc["rows"]))

    def test_lap_does_not_inflate_capacity_and_slab_changes_demand(self):
        original = self.cages["B0"]
        rebar = capacity.beam_strength(original, 28)
        p = next(p for p in self.m["parts"] if p["name"] == "B0")
        lap = steel.layout(p, dict(hooked=1, physical=1, lap=800, lap_at=1400))
        self.assertEqual(rebar, capacity.beam_strength(lap, 28))
        self.cages["B0"] = steel.layout(p, dict(hooked=1, as_flange_top=1800))
        rows = checks.audit(self.m, self.cages)["rows"]
        self.assertTrue(any("cortante" in r["item"] and r["state"] == "FUERA" for r in rows))
        self.assertTrue(any("jerarquía" in r["item"] and r["state"] == "FUERA" for r in rows))

    def test_missing_steel_and_seismic_analysis_are_not_passes(self):
        del self.cages["B0"]
        audit = checks.audit(self.m, self.cages)
        self.assertEqual(audit["summary"]["jointCases"], 12)
        self.assertFalse(any("B0" in j["beams"] for j in audit["joints"]))
        self.m["result"]["seismic"] = None
        audit = checks.audit(self.m, self.cages)
        self.assertEqual(audit["joints"], [])
        self.assertGreater(audit["summary"]["capacityPending"], 0)
