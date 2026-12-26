"""Independent checks for the trial reinforced load path in N and mm."""

import json
from math import pi
import unittest

import numpy as np

from test_metal_space import O, sample_col
from analytical_addon import metal_anchor_transfer as tr, metal_foundation as fd, metal_pedestal as ps

OPTIONS = dict(
    O,
    anchorMode="AUTO",
    foundation=True,
    resizeAnchors=True,
    maxAnchors=16,
    pedestal=2400,
    pedestalLimit=2400,
    depth=1200,
    depthLimit=1200,
    allowable=220,
    soilMu=0.5,
    footMaxH=2000,
)
# Rounded local 7.5 component bounds, signed independently. No service credit for them.
LIMITS = (1862200, 1254306, 2700861, 160454260, 237810914, 189190015)
ACTIONS = [
    (str(n), [x, y, z, mx, my, tor])
    for n, (x, y, z, mx, my, tor) in enumerate(
        [
            (LIMITS[0], LIMITS[1], -LIMITS[2], -LIMITS[3], LIMITS[4], LIMITS[5]),
            (-LIMITS[0], -LIMITS[1], -LIMITS[2], LIMITS[3], -LIMITS[4], -LIMITS[5]),
            (LIMITS[0], LIMITS[1], 3057988, -LIMITS[3], LIMITS[4], LIMITS[5]),
        ]
    )
]
COL = dict(sample_col(), section=(580, 320, 20, 26), web=0)


def trial(actions=ACTIONS, failed=False, **kwargs):
    return fd.resize(
        COL,
        actions,
        dict(OPTIONS, **kwargs),
        [("S", [0, 0, 1e5, 0, 0, 0], 3)],
        [1.2] * len(actions),
        4400,
        failed,
    )


class Transfer(unittest.TestCase):
    def test_concurrent_ratio_and_pullout(self):
        t = np.array([[40, 5], [1, 2], [5, 3]])
        i, u, v = tr.interaction(t, np.array([0, 0, 0.6]), np.array([0, 90, 52]), 50, 100)
        self.assertEqual(i, 2)
        self.assertAlmostEqual(u, 0.6)
        self.assertAlmostEqual(v, 0.52)
        self.assertLess(u + v, 0.8 + 0.9)

    def test_half_face_torque_and_sign(self):
        F = np.array([[0, 0, 0, 0, 0, 8e6], [0, 0, 0, 0, 0, -8e6], [5000, -2500, 0, 0, 0, 0]])
        (key, checks), D = tr.lug(F, OPTIONS, 800)
        np.testing.assert_allclose(D, [40000, 40000, 7500])
        np.testing.assert_allclose(checks["Llave · apoyo local"], D / key["bearing"])
        self.assertAlmostEqual(D[0] * key["side"] / 4, 8e6)
        self.assertGreater(checks["Llave · flexión y corte"][0], 0)

    def test_ties_cannot_borrow_area_from_cage(self):
        key = dict(height=640, pocket=850)
        self.assertFalse(list(tr.links(key, 50, 420, 420)))
        for v in tr.links(key, 50, 420, 640):
            db = v["diameter"]
            self.assertGreaterEqual(v["pitch"] - db, max(25, db))
            self.assertAlmostEqual(
                v["capacity"], 0.75 * 420 * 2 * pi * db**2 / 4 * v["rows"] * len(v["spans"])
            )
            self.assertLessEqual(v["spans"][-1] / 2 + db / 2 + max(25, db), 640)
            self.assertAlmostEqual((v["rows"] - 1) * v["pitch"] + 2 * v["first"], 640)

    def test_two_developed_bends_per_rod_and_no_clashing_projection(self):
        cage = dict(span=2232, cover=50, fy=420, diameter=32, side=2400, depth=1200)
        centers = ps.layout(5, 5, 760, 760)
        h = tr.paired(cage, centers, 760, 129, 880, 28, 32)
        self.assertEqual(len(h["pins"]), 32)
        for j, xy in enumerate(centers):
            a, b = h["pins"][2 * j : 2 * j + 2]
            self.assertEqual(a["anchor"], j + 1)
            self.assertEqual(a["anchor"], b["anchor"])
            np.testing.assert_allclose(np.mean([a["center"], b["center"]], axis=0), xy)
            self.assertLessEqual(np.linalg.norm(a["legs"][0] - xy), 440)
        self.assertGreaterEqual(h["upper"], h["hook"])
        self.assertGreaterEqual(h["end"] - 880, h["ld"])
        self.assertEqual(h["embed"], h["end"] - 1200)
        self.assertIsNone(tr.paired(cage, centers, 760, 129, 500, 28, 32))
        self.assertIsNone(tr.paired(cage, ps.layout(5, 5, 500, 500), 500, 129, 880, 28, 32))

    def test_automatic_transfer_keeps_unreinforced_failure_and_adds_dead_load(self):
        b = trial()
        a = b["transfer"]
        h = b["foundation"]["hairpins"]
        self.assertGreater(a["passing"], 0)
        self.assertAlmostEqual(a["ratio"], a["t"] + a["v"])
        self.assertAlmostEqual(a["v"], a["lateral"] / a["lateralCapacity"])
        self.assertLessEqual(a["ratio"], a["peak"])
        self.assertLessEqual(a["peak"], 1)
        self.assertLessEqual(h["embed"] + 180, 2000)
        self.assertAlmostEqual(h["peak"], b["tension"] / (2 * h["capacity"]))
        self.assertAlmostEqual(max(p["tension"] for p in h["pins"]) * 2, b["tension"])
        self.assertAlmostEqual(a["unreinforced"], b["checks"]["Hormigón · T + V"])
        self.assertGreater(b["checks"]["Cono de tracción"], 1)
        self.assertGreater(b["checks"]["Llave · rotura de borde"], 1)
        self.assertGreater(b["peak"], 1)
        self.assertIn("validar", b["foundation"]["error"])
        self.assertGreater(a["dead"], 0)
        p = b["foundation"]["pad"]
        self.assertAlmostEqual(p["weight"], 24e3 * (2.4**2 * 1.2 + p["volume"]) + a["dead"])
        self.assertEqual(b["kg"], min(r["kg"] for r in a["options"] if r["peak"] <= 1))
        json.dumps(b, allow_nan=False)

    def test_limits_fallback_and_capacity_failure(self):
        for kwargs in [
            dict(maxAnchors=4),
            dict(maxBasePlate=100),
            dict(maxKeySide=400),
            dict(footMaxH=500),
            dict(failed=True),
            dict(resizeAnchors=False),
        ]:
            b = trial(**kwargs)
            self.assertNotIn("transfer", b)
            self.assertGreater(b["peak"], 1)
            if "failed" not in kwargs and "resizeAnchors" not in kwargs:
                self.assertIn("resizeNote", b["foundation"])

    def test_validation_and_no_replacement_of_passing_base(self):
        for kwargs in [
            dict(anchorMode="RODS"),
            dict(maxRodIn=2.75),
            dict(maxKeySide=float("nan")),
            dict(resizeAnchors=1),
        ]:
            with self.assertRaises(ValueError):
                fd.validate(dict(OPTIONS, **kwargs))
        b = trial([("G", [0, 0, 140000, 0, 0, 0])])
        self.assertNotIn("transfer", b)
        self.assertLessEqual(b["peak"], 1)


class Closures(unittest.TestCase):
    def test_couplers_and_limits(self):
        key = dict(pocket=880, height=640, bearing=1e8)
        opts = dict(optimizeClosures=True, sleeveOD=1.4, sleeveLength=6)
        layouts = list(tr.links(key, 50, 420, 900, opts))
        self.assertTrue(any(len(x["spans"]) == 3 for x in layouts))
        for link in layouts:
            sleeve = link["sleeve"]
            self.assertGreater(sleeve["kg"], 0)
            self.assertEqual(sleeve["count"], len(link["spans"]) * link["rows"])
            self.assertGreaterEqual(sleeve["clearance"], max(25, link["diameter"]))
        self.assertFalse(list(tr.links(key, 50, 420, 900, dict(opts, sleeveLength=100))))
        t = np.array([[0.0, 4000], [5000, 0.0]])
        checks = tr.closure_checks(
            t,
            np.zeros(2),
            np.array([100000.0, 5000.0]),
            dict(capacity=1e6),
            layouts[0],
            key,
            50,
            dict(area=500, hef=800, grout=50, thickness=200),
            dict(cyclicRange=4, stretchLength=300, linkResistance=1),
        )
        self.assertAlmostEqual(checks["Rango por perno"], 1.25)
        self.assertAlmostEqual(checks["Longitud libre"], 4 / 3)
        self.assertGreater(checks["Cierre · T + V"], 1)
