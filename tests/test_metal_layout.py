"""Reference equilibria and independent, synthetic projects. N and mm."""

from copy import deepcopy
import json
import unittest
import numpy as np
from test_metal_space import O, sample
from test_metal_lateral import frame, OPTIONS as BRACED
from test_metal_collective import OPTIONS as PILES
from analytical_addon import metal_layout as m


def irregular(bars, o):
    g = m.template(bars, o)
    s = next(iter(g["supports"].values()))
    s.update(
        size=[1200, 1100], offset=[145, -85], keys=[[-135, 15, 120, 115, 180], [136, -28, 147, 110, 205]]
    )
    s["anchors"][0][0] += 16
    s["anchors"].append([24, 230])
    g["cap"][:2] = [35, -72]
    g["piles"][0][0] += 85
    g["piles"][1][1] -= 230
    g["piles"].append([75, -50])
    return g


class Layout(unittest.TestCase):
    def test_projects(self):
        # Mast, single portal, L plan, braced industrial frame.
        for bars, o, n in (
            (sample()[:1], O, 1),
            (sample()[:3], PILES, 2),
            ([sample()[i] for i in [0, 1, 2, 3, 6]], O, 3),
            (frame(), BRACED, 4),
        ):
            with self.subTest(supports=n):
                layout = irregular(bars, o)
                before = deepcopy(layout)
                r = m.calculate(bars, o, layout)
                self.assertEqual(before, layout)
                json.dumps(r, allow_nan=False)
                a = r["metrics"]
                self.assertEqual(
                    [a[k] for k in ("supports", "rectangular", "eccentric", "anchors", "keys", "piles")],
                    [n, 1, 1, 4 * n + 1, n + 1, 5],
                )
                self.assertLess(a["residualKN"], 1e-6)
                self.assertGreater(r["service"], 0)
                self.assertEqual(a["pilePeak"] is not None, o is PILES)
                self.assertNotIn("7.5", r["graph"]["case"])
                for member in [*r["supports"].values(), r]:
                    graph = member["graph"]
                    p = np.array(graph["loads"])
                    xyz = np.array(graph["nodes"])
                    np.testing.assert_allclose(np.cross(xyz, p).sum(0), 0, atol=1e-6)
                    np.testing.assert_allclose(p.sum(0), 0, atol=1e-6)
                if n == 4:
                    self.assertGreater(r["supports"]["1"]["cases"], r["cases"])
                    self.assertTrue(a["uplift"])
                    self.assertTrue(any("levantamiento" in v for v in r["warnings"]))

    def test_eccentric_triangle_and_translated_datum(self):
        points = np.array([[10.0, 25.0], [28.0, 37.0], [13.0, 41.0]])
        f = np.array([[38.0, -65.0, 660.0, 22860.0, -12360.0, 174.0]])
        # Axial forces constructed from first moments, including the sign of My.
        f[0, 3:5] = [points[:, 1] @ [135, 315, 210], -points[:, 0] @ [135, 315, 210]]
        v = m.wrench(f, points, 0)
        np.testing.assert_allclose(v[0, :, 2], [135, 315, 210])
        delta = [841, -282, 0]
        f[:, 3:] += np.cross(delta, f[:, :3])
        np.testing.assert_allclose(v, m.wrench(f, points + delta[:2], 0), atol=1.0e-8)

    def test_keys_and_rods_equilibrate_torque_at_offset_column(self):
        keys = np.array([[155, 31, 145, 150, 210], [-140, 15, 101, 80, 100], [0, -140, 84, 64, 140]])
        bolts = np.array([[-200, -210], [300, 301], [24, -252], [-324, 210]])
        F = np.array([[53000, -18000, 0, 0, 0, 9100000], [-53000, 18000, 0, 0, 0, -9100000]])
        for n in (1, 2, 3):
            V, S = m.key_actions(F, keys[:n], bolts)
            np.testing.assert_allclose(V.sum(1) + S.sum(1), F[:, :2])
            np.testing.assert_allclose(V[0], -V[1])
            torque = lambda xy, v: v[:, :, 1] @ xy[:, 0] - v[:, :, 0] @ xy[:, 1]
            np.testing.assert_allclose(torque(keys[:n], V) + torque(bolts, S), F[:, 5])
            self.assertEqual(bool(S.any()), n == 1)

    def test_validation(self):
        bars = sample()
        for field, val in (
            ("offset", [500, 0]),
            ("size", [1200, 2700]),
            ("keys", []),
            ("keys", [[0, 0, 110, 120, 160], [100, 0, 90, 100, 125]]),
            ("keys", [[280, 190, 60, 60, 100]]),
            ("anchors", [[300, 200], [300, 0], [300, -200]]),
            ("anchors", [[300, 200], [280, 200], [300, -200]]),
            ("offset", [np.nan, 0]),
        ):
            g = irregular(bars, O)
            g["supports"]["1"][field] = val
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.calculate(bars, O, g)
        for piles in (
            [[0, 0], [0, 1300], [0, -1700]],
            [[0, 0], [1000, 0], [100, 10]],
            [[10000, 0], [0, 0], [50, 2100]],
        ):
            g = irregular(bars, O)
            g["piles"] = piles
            with self.assertRaises(ValueError):
                m.calculate(bars, O, g)
        with self.assertRaisesRegex(ValueError, "coincidir"):
            m.calculate(bars, O, irregular(bars[:3], O))

    def test_permutation_invariance(self):
        b = sample()
        l = irregular(b, O)
        r = m.calculate(b, O, l)
        for s in l["supports"].values():
            s["anchors"].reverse()
            s["keys"].reverse()
        l["piles"].reverse()
        alt = m.calculate(b, O, l)
        self.assertAlmostEqual(alt["metrics"]["peak"], r["metrics"]["peak"])
        for pair, other in zip(alt["piles"], reversed(r["piles"])):
            for key in pair:
                self.assertAlmostEqual(pair[key]["value"], other[key]["value"])

    def test_limit_counts_on_distinct_groups(self):
        b = sample()[:1]
        g = m.template(b, O)
        g.update(
            piles=[[x * 1250 - 5500, y * 1250 - 4200] for x in range(10) for y in range(8)],
            cap=[0, 0, 15000, 14000, 1400],
        )
        s = g["supports"]["1"]
        s.update(
            plate=[1750, 1600],
            size=[2000, 1950],
            keys=[[x, y, 120, 170, 195] for x in (-510, -180, 160, 480) for y in (-200, 215)],
            anchors=[[i * 185 - 660, j] for i in range(8) for j in (-700, -510, 460, 680)],
        )
        r = m.calculate(b, O, g, reinforce=True)
        self.assertEqual(len(r["steel"]["route"]["heads"]), 80)
        self.assertEqual({v["key"] for v in r["steel"]["bars"] if "key" in v}, set(range(1, 9)))
        self.assertEqual({v["anchor"] for v in r["steel"]["bars"] if "anchor" in v}, set(range(1, 33)))
        self.assertEqual([r["metrics"][k] for k in ("keys", "anchors", "piles")], [8, 32, 80])
        self.assertLess(r["metrics"]["residualKN"], 1e-6)
        g["piles"].append([0, 0])
        with self.assertRaisesRegex(ValueError, "80"):
            m.calculate(b, O, g)

    def test_soil_data_cannot_be_assumed_or_carried_from_another_project(self):
        b = sample()[:3]
        g = irregular(b, PILES)
        for field in ("pileEfficiency", "pileVs", "blockC", "pileTs"):
            result = m.calculate(b, dict(PILES, **{field: 0}), g)
            self.assertIsNone(result["metrics"]["pilePeak"])
            self.assertTrue(any("sin verificación" in v for v in result["warnings"]))
        result = m.calculate(b, dict(PILES, pileC=0.001), g)
        self.assertGreater(result["metrics"]["pilePeak"], 1)

    def test_torsion_and_first_moments_of_irregular_group(self):
        points = np.array([[360, -220], [-380, -210], [-240, 430], [120, 320], [75, 130]], float)
        F = np.array([[21500.0, -32110.0, 483000.0, 21500.0, 175000.0, 13700000.0]])
        v = m.wrench(F, points, 1950)[0]
        np.testing.assert_allclose(v.sum(0), F[0, :3], atol=1e-7)
        np.testing.assert_allclose(
            np.cross(np.column_stack((points, np.full(len(points), -1950))), v).sum(0), F[0, 3:], atol=1e-6
        )
