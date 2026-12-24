"""Reference values and negative cases for the limited NEC/ACI detailing checks."""

import sys
import unittest
from importlib import import_module
from math import pi, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_frame import bay, geo, part

steel = import_module("analytical_addon.reinforcement")
checks = import_module("analytical_addon.steel_checks")


class Detailing(unittest.TestCase):
    def setUp(self):
        self.parts = bay()
        self.by_name = {p["name"]: p for p in self.parts}

    def review(self, name, **options):
        cages = {n: steel.layout(p, options if name == n else {}) for n, p in self.by_name.items()}
        result = checks.audit({"parts": self.parts}, cages)
        return {row["item"]: row for row in result["rows"] if row["host"] == name}

    def test_development_and_class_b(self):
        self.assertAlmostEqual(checks.development(16, 28, 60), 420 * 16 * 0.8 / (1.1 * sqrt(28) * 2.5))
        self.assertAlmostEqual(checks.development(16, 28, 60, True), 1.3 * checks.development(16, 28, 60))
        self.assertAlmostEqual(checks.hook_length(20, 25), 420 * 20 / 27)
        self.assertEqual(checks.hook_length(8, 55), 150)
        rows = self.review("B0", lap=300, lap_at=100, lap_next=880, lap_percent=55)
        for key in ("Traslape B a tracción", "Tramo 1 · ubicación", "Alternancia", "Acero traslapado"):
            self.assertEqual(rows[key]["state"], "FUERA", key)
        rows = self.review("B0", lap=900, lap_at=1100, lap_next=2700, lap_percent=50, pitch=85)
        for key in (
            "Traslape B a tracción",
            "Tramo 1 · ubicación",
            "Alternancia",
            "Acero traslapado",
            "Tramo 2 · paso",
        ):
            self.assertEqual(rows[key]["state"], "OK", key)
        self.assertEqual(rows["Traslapes declarados"]["state"], "REVISAR")

    def test_column_lap_must_fit_clear_middle_half(self):
        for at, expected in [(625, "OK"), (624, "FUERA"), (1000, "FUERA")]:
            rows = self.review("C00", lap=900, lap_at=at)
            self.assertEqual(rows["Tramo 1 · ubicación"]["state"], expected)

    def test_anchor_short_excess_and_unidentified(self):
        r = self.review("B0", anchor_start=155, anchor_end=392)
        self.assertEqual(r["ldh · inicio superior"]["state"], "FUERA")
        self.assertEqual(r["Núcleo · fin superior"]["state"], "FUERA")
        self.assertEqual(r["Cola 90° · inicio superior"]["state"], "OK")
        self.assertEqual(r["Radio exterior · inicio superior"]["state"], "OK")
        self.by_name["B0"]["lo"][0] += 0.01
        r = self.review("B0", anchor_start=350)
        self.assertEqual(r["Anclaje inicio"]["state"], "REVISAR")
        self.assertNotIn("ldh · inicio superior", r)

    def test_hoops_check_diameter_returns_and_legacy(self):
        rows = self.review("C00", hooked=1, tie=14, tail=75)
        self.assertEqual(rows["Gancho · cola 140°"]["state"], "FUERA")
        rows = self.review("C00", hooked=1, tie=14)
        self.assertEqual(rows["Gancho · cola 140°"]["state"], "OK")
        self.assertEqual(rows["Diámetro interior"]["state"], "OK")
        rows = self.review("C00", tie=8)
        self.assertEqual(rows["Cierre sísmico"]["state"], "FUERA")
        self.assertEqual(rows["Diámetro estribo"]["state"], "FUERA")

    def test_internal_joint_and_transverse_area(self):
        self.by_name["C00"]["hi"][2] = 6
        self.parts.append(part("B6", geo.BEAM, 3, 0, 5.75, 5.6, 0.3, 0.5))
        self.by_name["B6"] = self.parts[-1]
        rows = self.review("C00", hooked=1, tie=12)
        self.assertEqual(rows["Nudo 1 · paso"]["state"], "FUERA")
        self.assertEqual(rows["Ash base · nudo 1"]["state"], "FUERA")
        r = self.review("C00", hooked=1, tie=14, pitch=70, start_pitch=70, end_pitch=70)
        for k in ("Nudo 1 · paso", "Nudo 2 · paso", "Ash base · nudo 1", "Ash base · nudo 2"):
            self.assertEqual(r[k]["state"], "OK", k)
        self.assertEqual(r["Nudos y arranques"]["state"], "REVISAR")

    def test_uniform_mats_are_bidirectional_and_cover_is_physical(self):
        c = steel.layout(self.by_name["L"], dict(mesh_x=10, mesh_y=12, as_top_x=1100))
        self.assertEqual(len(c["grids"]), 4)
        self.assertGreaterEqual(c["grids"]["X superior"]["provided"], 1100)
        self.assertAlmostEqual(c["grids"]["Y superior"]["z"], 159)
        self.assertAlmostEqual(c["grids"]["X inferior"]["z"], 30)
        paths = list(steel.paths(c, [0, 1]))
        self.assertEqual(sum(r[2] for r in steel.schedule(c)), len(paths))
        for name, d, (a, b) in paths:
            self.assertAlmostEqual(a[2], b[2])
            self.assertAlmostEqual(
                a[0] if name.startswith("X") else a[1], b[0] if name.startswith("X") else b[1]
            )
        self.assertAlmostEqual(paths[0][2][0][1], 0.025)
        self.assertAlmostEqual(paths[0][2][1][1], 5.975)
        with self.assertRaises(ValueError):
            steel.layout(self.by_name["L"], dict(slab_cover=90))
        with self.assertRaises(ValueError):
            steel.layout(self.by_name["L"], dict(slab_upper=0, as_top_x=500))

    def test_footing_minimum_spacing_and_anchorage(self):
        c = steel.layout(self.by_name["Z00"], {})
        self.assertEqual(len(c["grids"]), 2)
        for g in c["grids"].values():
            self.assertGreaterEqual(g["provided"], 900)
            self.assertAlmostEqual(g["provided"], min(g["count"] * 36 * pi / 2, 36000 * pi / g["pitch"]))
        r = self.review("Z00", tighten=0, foot_cover=45)
        self.assertEqual(r["Recubrimiento"]["state"], "FUERA")
        self.assertEqual(r["X inferior · As"]["state"], "FUERA")
        self.assertEqual(r["X inferior · anclaje"]["state"], "OK")
        self.assertEqual(r["Zapata"]["state"], "REVISAR")
        self.by_name["C00"]["hi"][0] = 0.88
        self.assertEqual(self.review("Z00")["X inferior · anclaje"]["state"], "FUERA")

    def test_schedule_matches_physical_steel_even_with_declared_laps(self):
        p = self.by_name["B0"]
        opt = dict(anchor_start=325, anchor_end=327, hooked=1)
        c = steel.layout(p, opt)
        totals = {}
        for group, d, pts in steel.paths(c, [0.6, 0.8]):
            totals[group] = totals.get(group, 0) + steel.centrelength(pts)
        for group, _, _, _, m, _ in steel.schedule(c):
            self.assertAlmostEqual(m, totals[group])
        self.assertEqual(list(steel.schedule(c)), list(steel.schedule(steel.layout(p, dict(opt, lap=750)))))
        self.assertGreater(totals["Superior"], 2 * c["length"] / 1000)
        self.assertEqual(checks.audit({"parts": self.parts}, {})["summary"]["missing"], len(self.parts))
