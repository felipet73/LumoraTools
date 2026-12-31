"""Regression for the portable sparse backend and local edge partitions."""

import unittest
from unittest.mock import patch
from copy import deepcopy
import numpy as np

from test_frame import bay, geo, fe, SITE
from test_frame_surfaces import surfaces
from test_frame_refine import window
from analytical_addon import frame_refine as ref, frame_sparse as sparse


class Sparse(unittest.TestCase):
    def test_dense_equivalence(self):
        parts = bay()
        parts[-1]["membrane"] = True
        parts[4].update(released=[4, 11], eccentricity=[0.1, -0.2])
        for p in (parts, surfaces()["input"]["parts"], surfaces(1)["input"]["parts"]):
            for rigid in (False, True):
                model = geo.generate(p)
                local = deepcopy(model)
                local["input"] = dict(refinement=dict(local=True))
                with patch.object(fe, "SPARSE_MASS_NODES", 300):
                    fe.solve(model, SITE, 0.5, 0.8, rigid, design=False)
                fe.solve(local, SITE, 0.5, 0.8, rigid, design=False)
                self.assertNotIn("sparse", model["result"])
                self.assertLess(local["result"]["sparse"]["residual"], 1e-7)
                for key, value in (
                    ("nodes", "displacements"),
                    ("nodes", "reactions"),
                    ("bars", "actions"),
                    ("shells", "resultants"),
                ):
                    for a, b in zip(model.get(key, []), local.get(key, []), strict=True):
                        if value in a:
                            np.testing.assert_allclose(a[value], b[value], atol=2e-7, rtol=1e-7)
                if model["result"]["modal"]:
                    np.testing.assert_allclose(
                        model["result"]["modal"]["periods"], local["result"]["modal"]["periods"], rtol=1e-7
                    )

    def test_no_dense_global_array_above_800(self):
        d = window(local=True, limit=2400, steps=4)
        d.update(parts=surfaces()["input"]["parts"], site=SITE)
        m = ref.generate(d)
        zones = ref.regions(m)
        for _ in range(12):
            if len(m["nodes"]) > 800:
                break
            m = ref.generate(d, ref._split(m, zones, {}, d["tolerance"]))
        n = len(m["nodes"])
        self.assertGreater(n, 800)
        zeros = np.zeros

        def guard(shape, *a, **kw):
            if isinstance(shape, tuple) and min(shape, default=0) >= 6 * n:
                raise AssertionError("dense global stiffness")
            return zeros(shape, *a, **kw)

        with patch.object(np, "zeros", side_effect=guard):
            fe.solve(m, SITE, design=False)
        self.assertLess(m["result"]["sparse"]["front"], 6 * n)
        self.assertLess(max(m["result"]["balance"]), 1e-6)
        self.assertAlmostEqual(m["result"]["totals"][1], 38.0)
        self.assertEqual(len(m["result"]["floors"]), 1)

    def test_shared_edges_without_hanging_joints(self):
        d = window(local=True, limit=2000)
        d["parts"] = surfaces(1)["input"]["parts"]
        m = ref.generate(d)
        zone = next(z for z in ref.regions(m) if z["name"] == "M" and z["side"] == "Jamba derecha")
        fine = ref.generate(d, ref._split(m, [zone], {}, d["tolerance"]))
        old = {c["id"] for c in m["shells"]}
        self.assertTrue(old & {c["id"] for c in fine["shells"]})
        self.assertGreater(len(fine["shells"]), len(old))
        points = np.array([n["xyz"] for n in fine["nodes"]])
        for c in fine["shells"]:
            a, b = points[c["nodes"][::2]]
            inside = set(np.flatnonzero(np.all((points >= a) & (points <= b), axis=1)))
            self.assertEqual(inside, set(c["nodes"]))

    def test_singular_and_nonpositive_pivots(self):
        for value in (0.0, -1.0, 1.0):
            k = sparse.Assembly(1)
            block = np.eye(6)
            block[0, 0] = value
            if value == 1:
                block[0, 1] = block[1, 0] = 1
            sparse.add(k, np.arange(6), block)
            with self.assertRaisesRegex(ValueError, "inestable"):
                k.solve(np.ones((6, 1)), [dict(xyz=[0, 0, 0])], np.arange(6), [])

    def test_means_alone_do_not_release_bars(self):
        def check(old, *_):
            return dict(error=0.01 if len(old) == 1 else 0.12)

        with (
            patch.object(ref, "_global", return_value=0.001),
            patch.object(ref, "_difference", side_effect=check),
            patch.object(ref.steel, "local") as design,
        ):
            result = ref.solve(ref.generate(window(local=True, steps=2)))["result"]
        s = result["refinement"]
        self.assertEqual(s["meanPending"], 0)
        self.assertEqual(s["pending"], len(s["zones"]))
        self.assertFalse(result["surfaceSteel"])
        design.assert_not_called()

    def test_extreme_identifies_the_physical_cell(self):
        model = ref.solve(ref.generate(window(local=True, steps=3, percent=0.5)))
        study = model["result"]["refinement"]
        traced = 0
        for z, (_, cells, actions) in zip(study["zones"], ref._sample(model, study["zones"]), strict=True):
            e = z["history"][-1]
            if e["metric"] == "Media":
                self.assertNotIn("criticalCell", z)
                continue
            i = [j for j, c in cells].index(z["criticalCell"])
            values = ref._fields(actions, cells[0][1]["t"])
            self.assertAlmostEqual(
                values[i, ref.FIELDS.index(e["field"]), list(ref._factors(model)).index(e["case"])],
                e["after"],
            )
            traced += 1
        self.assertGreater(traced, 0)

    def test_sparse_budget_and_recovery(self):
        m = ref.solve(ref.generate(window(local=True, limit=60)))
        s = m["result"]["refinement"]
        self.assertTrue(s["pending"])
        self.assertIn("60 nudos", s["reason"])
        self.assertGreater(len(s["history"]), 1)
        self.assertEqual(s["history"][-1]["nodes"], len(m["nodes"]))
        self.assertFalse(m["result"]["surfaceSteel"])
