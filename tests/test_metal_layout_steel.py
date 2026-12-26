"""Physical cages, equilibrium and deliberately unbuildable examples."""

import json
import unittest
from math import pi
import numpy as np
from test_metal_layout import irregular, sample, frame, PILES, BRACED, O
from analytical_addon import metal_layout as layout, metal_layout_steel as steel, metal_layout_clash as clash


def build(bars, o):
    return layout.calculate(bars, o, irregular(bars, o), reinforce=True)


class SteelLayout(unittest.TestCase):
    def test_eccentric_reference_section(self):
        f = np.array([[4000.0, -1900.0, 32000.0, 1000.0, 2000.0, 3000.0]])
        v = steel.forces(f, [200, -105], 420)
        np.testing.assert_allclose(
            v[0],
            [
                1000 + 105 * 32000 + 420 * 1900,
                2000 + 420 * 4000 + 200 * 32000,
                3000 + 200 * 1900 - 105 * 4000,
            ],
        )

    def test_envelope_uses_simultaneous_tensions(self):
        # Two independent axial loads, occurring at different times.
        nodes = np.array([[0, 0, 0], [200, 0, 0], [0, 300, 0], [0, 0, 400]], float)
        p = np.zeros((2, 4, 3))
        p[0, 0, 0], p[0, 1, 0] = -31500, 31500
        p[1, 0, 1], p[1, 2, 1] = -63000, 63000
        g = layout.field(nodes, p, 3, ["X", "Y"], 420, 28)
        np.testing.assert_allclose(g["transferMM2"], [100, 200, 0], atol=1e-9)
        self.assertEqual(g["case"], "Y")

    def test_three_project_types_geometry_and_quantities(self):
        for bars, o in (
            (sample()[:1], O),
            (sample()[:3], PILES),
            ([sample()[j] for j in (0, 1, 2, 3, 6)], O),
        ):
            with self.subTest(elements=len(bars)):
                result = build(bars, o)
                json.dumps(result, allow_nan=False)
                design = result["steel"]
                stats = design["summary"]
                self.assertEqual(stats["bars"], len(design["bars"]))
                self.assertEqual(stats["bars"], len({b["id"] for b in design["bars"]}))
                self.assertEqual(stats["bars"], sum(row["count"] for row in design["schedule"]))
                self.assertAlmostEqual(
                    stats["kg"], sum(pi * b["db"] ** 2 / 4 * b["lengthMM"] * 7.85e-6 for b in design["bars"])
                )
                self.assertEqual(stats["clashes"], 0, design["conflicts"][:3])
                self.assertIn(design["status"], ("PENDIENTE", "REVISAR"))
                self.assertTrue(design["pending"])
                self.assertEqual(len(design["route"]["heads"]), len(result["piles"]))
                self.assertGreater(design["route"]["moved"], 0)
                for m in design["mats"]:
                    self.assertGreaterEqual(m["area"], m["required"])
                    for face in m["faces"]:
                        self.assertLessEqual(face["maxPitch"], 200.001)
                        self.assertGreaterEqual(face["minPitch"], m["db"] + max(m["db"], 27) - 0.001)
                for host, spec in design["supports"].items():
                    s = result["layout"]["supports"][host]
                    items = [b for b in design["bars"] if b["owner"] == host]
                    main = [b for b in items if b["kind"] == "LONG"]
                    mean = np.mean([b["points"][0][:2] for b in main], axis=0)
                    np.testing.assert_allclose(
                        mean, np.add(result["ref"][host]["xy"], s["offset"]), atol=1e-8
                    )
                    self.assertEqual(len(main), spec["count"])
                    self.assertTrue(0.01 <= spec["rho"] <= 0.06)
                    self.assertEqual(len([b for b in items if b["kind"] == "LINK"]), spec["levels"])
                    self.assertEqual(
                        {b["anchor"] for b in items if "anchor" in b}, set(range(1, len(s["anchors"]) + 1))
                    )
                    self.assertEqual(
                        {b["key"] for b in items if "key" in b}, set(range(1, len(s["keys"]) + 1))
                    )

    def test_no_silent_upgrade_on_clear_geometry(self):
        r = build(sample()[:1], O)
        design = r["steel"]
        self.assertEqual(design["summary"]["clashes"], 0)
        self.assertGreater(design["summary"]["failed"], 0)
        self.assertEqual(design["status"], "REVISAR")
        self.assertIsNone(r["metrics"]["pilePeak"])
        self.assertTrue(any("AISC" in item["basis"] and item["ratio"] > 1 for item in design["controls"]))

    def test_braced_frame_keeps_all_conflicts_and_failures(self):
        r = build(frame(), BRACED)
        d = r["steel"]
        self.assertGreater(d["summary"]["clashes"], 0)
        self.assertGreater(d["summary"]["failed"], 0)
        self.assertEqual(d["summary"]["clashes"], len({(c["a"], c["b"]) for c in d["conflicts"]}))
        self.assertEqual(d["summary"]["affected"], sum(b["conflict"] for b in d["bars"]))
        self.assertEqual(d["summary"]["failed"], sum(c["ratio"] > 1 for c in d["controls"]))
        self.assertTrue(any("perímetro" in v for v in d["issues"]))
        self.assertTrue(any("7.5" in c["case"] for c in d["controls"]))
        self.assertFalse(any("7.5" in c["case"] and c["owner"] == "Encepado" for c in d["controls"]))
        self.assertEqual(d["status"], "REVISAR")

    def test_straight_development_and_pile_limits(self):
        self.assertEqual(steel.development(16, 420, 28, 80), 462)
        self.assertGreater(steel.development(16, 420, 28, 80, True), steel.development(16, 420, 28, 80))
        b = sample()[:1]
        g = irregular(b, O)
        g["cap"][4] = 300
        r = layout.calculate(b, O, g, reinforce=True)
        self.assertTrue(any("Desarrollo" in d["name"] and d["ratio"] > 1 for d in r["steel"]["controls"]))

    def test_box_distance_and_roundoff_at_tangent(self):
        a = np.array([[3.0, 4.0, -2.0], [3.0, 4.0, 2.0], [-1.0, 0.0, 0.0]])
        b = np.array([[3.0, 4.0, 2.0], [3.0, 4.0, 3.0], [4.0, 0.0, 0.0]])
        distances = clash.box_distance(a, b, [-1, -1, -1], [1, 1, 1])
        np.testing.assert_allclose(distances, np.sqrt([13, 14, 0]))

    def test_chords_crossings_and_distinct_reservations(self):
        bars = []
        steel.add(bars, "MX", "Cap", 20, [[-300, 0, 0], [300, 0, 0]])
        steel.add(bars, "MY", "Cap", 20, [[0, -300, 20], [0, 300, 20]])
        self.assertFalse(clash.audit(bars, [], []))
        bars[-1]["points"] = [[0, -300, 19], [0, 300, 19]]
        hits = clash.audit(bars, [], [])
        self.assertEqual(hits, [dict(a="R00001", b="R00002", reason="Cruce")])
        pockets = [("Llave", np.array([60, -10, -20]), np.array([90, 10, 20]))]
        bolts = [
            dict(id="Perno", kind="BOLT", db=18, points=[[-75, 0, z], [-75, 0, z + 50]]) for z in (-50, 0)
        ]
        self.assertEqual({r["b"] for r in clash.audit(bars[:1], bolts, pockets)}, {"Llave", "Perno"})
        self.assertEqual(len(clash.audit(bars[:1], bolts, pockets)), 2)
        bars = []
        for x in (0, 50):
            steel.add(bars, "LONG", "1", 20, [[x, 0, -500], [x, 0, 200]])
        self.assertEqual(clash.audit(bars, [], [])[0]["reason"], "Separación")

    def test_routing_preserves_count_and_resolves_obstacle(self):
        x, n = steel.mesh_stations(8, 16, 1320, 75, [(80, 25)])
        self.assertEqual(len(x), 8)
        self.assertGreater(n, 0)
        self.assertGreaterEqual(np.min(abs(x - 80)), 20.5)
        self.assertGreaterEqual(min(np.diff(x)), 43)
        self.assertLessEqual(max(np.diff(x)), 200)
