"""Physical regression tests of the one-way shell-to-brick submodels."""

import csv
from copy import deepcopy
from io import BytesIO, StringIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from test_frame import exchange, fe, SITE
from test_frame_bearing import building
from test_frame_refine import window
from test_frame_surfaces import surfaces
from analytical_addon import frame_hex, frame_patch, frame_refine as ref, frame_solid


class BrickTests(unittest.TestCase):
    def test_rigid_modes_constant_strain_energy_and_bending(self):
        size = (0.3, 0.5, 0.2)
        xyz = (frame_hex.BITS - 0.5) * size
        fc = 28
        E = 4.7e6 * np.sqrt(fc)
        k, recover = frame_hex.brick(size, fc)
        np.testing.assert_allclose(k, k.T, atol=1e-8)
        self.assertEqual(6, sum(np.linalg.eigvalsh(k) < 1e-6))
        rigid = (np.cross([0.12, 0.3, -0.5], xyz) + [0.1, 0.2, 0.3]).ravel()
        np.testing.assert_allclose(recover @ rigid, 0, atol=1e-7)
        u = (xyz * [1, -0.2, -0.2] * 0.001).ravel()
        np.testing.assert_allclose((recover @ u)[:, 0], E * 0.001)
        np.testing.assert_allclose((recover @ u)[:, 1:], 0, atol=1e-8)
        self.assertAlmostEqual(float(u @ k @ u), E * 1e-6 * np.prod(size))
        # Curvature about Y, free lateral contraction.
        x, y, z = xyz.T
        u = np.c_[-x * z, 0.2 * y * z, x * x / 2 + 0.1 * (z * z - y * y)].ravel()
        sigma = recover @ u
        np.testing.assert_allclose(sigma[:, 0], -E * frame_hex.GAUSS[:, 2] * size[2] / 2)
        np.testing.assert_allclose(sigma[:, 1:], 0, atol=1e-7)

    def test_through_depth_moments_and_normal_orientation(self):
        for u, v, w in [(0, 1, 2), (0, 2, 1), (1, 2, 0)]:
            size = (0.3, 0.4, 0.5)
            m = dict(
                points=frame_hex.BITS * size,
                cells=np.arange(8)[None, :],
                target=[True],
                sizes=np.array([size]),
            )
            r = np.zeros((8, 6, 24))
            r[:, u, 0] = 3 + frame_hex.GAUSS[:, w] * size[w] / 2
            r[:, {(0, 1): 3, (1, 2): 4, (0, 2): 5}[tuple(sorted((u, w)))], 0] = 2
            _, actions = frame_hex.sections(m, np.ones((8, 3, 1)), [r], (u, v, w), size[w] / 2, size[w])
            sign = -1 if w == 1 else 1
            np.testing.assert_allclose(
                actions[0, :, 0],
                [3 * size[w], 0, 0, -sign * size[w] ** 3 / 12, 0, 0, 2 * sign * size[w], 0],
                atol=1e-12,
            )

    def test_imposed_affine_field_recovered_interior(self):
        xyz = np.array(list(np.ndindex(3, 3, 3))) * 0.1
        cells = np.array(
            [np.ravel_multi_index((p + frame_hex.BITS).T, (3, 3, 3)) for p in frame_hex.BITS]
        )
        fixed = np.delete(np.arange(27), 13)
        exact = np.stack([xyz * 0.003, (np.cross(xyz, [0.05, -0.003, 0.02]) + 0.1)], axis=2)
        result, _, stats = frame_hex.solve(
            xyz, cells, np.full((8, 3), 0.1), [28] * 8, np.zeros_like(exact), fixed, exact[fixed]
        )
        np.testing.assert_allclose(result, exact, atol=1e-13)
        self.assertLess(stats["balance"], 1e-7)
        with self.assertRaises(ValueError):
            frame_hex.solve(xyz, cells, np.full((8, 3), 0.1), [28] * 8, np.zeros_like(exact), [], [])


class SolidStudy(unittest.TestCase):
    def test_both_wall_planes_hole_free_edges_and_force_transfer(self):
        for k in (0, 1):
            m = surfaces(k, False, 4)
            z = next(z for z in ref.regions(m) if "entrante" in z["label"])
            b = frame_patch.Boundary(m)
            grid, _, boxes, _, _, stats = frame_solid.step(m, b, z, 1, 2, 6000)
            self.assertEqual(grid["axes"], (k, 2, 1 - k))
            self.assertAlmostEqual(float(np.prod(boxes[:, 2:], axis=1).sum()), z["area"])
            self.assertAlmostEqual(stats["loads"][2][0], -stats["volume"] * 24)
            self.assertLess(stats["balance"], 1e-6)
            # An open corner belongs to the physical free surface.
            locked, _ = b.impose(grid)
            corner = np.isclose(grid["points"][:, k], 2.5) & np.isclose(grid["points"][:, 2], 2)
            self.assertTrue(corner.any())
            self.assertFalse(corner[locked].any())

    def test_monolithic_corner_uses_shared_nodes_and_conserves_wind(self):
        data = building()
        m = fe.solve(ref.generate(data), SITE, design=False)
        z = next(z for z in ref.regions(m) if z["label"].endswith("(0, 0)"))
        b = frame_patch.Boundary(m)
        grid, _, _, _, _, stats = frame_solid.step(m, b, z, 1, 2, 5000)
        self.assertEqual(stats["nodes"], len(np.unique(grid["points"], axis=0)))
        self.assertGreater(sum(x.sum() for x in grid["masks"].values()), len(grid["cells"]))
        self.assertAlmostEqual(stats["loads"][0][7], 2)
        self.assertAlmostEqual(stats["loads"][1][8], -5)
        self.assertLess(stats["residual"], 1e-6)
        m["parts"][0]["fc"] = 35
        with self.assertRaisesRegex(ValueError, "resistencia"):
            frame_patch.mesh(m, z, 1, 2, 5000)

    def test_mesh_limit_keeps_other_results_and_does_not_release_host(self):
        data = window(local=True, bearings=True, limit=120, steps=2, percent=0.1)
        m = ref.solve(ref.generate(data))
        prior = deepcopy(m["result"]["refinement"])
        self.assertGreater(prior["pending"], 0)
        candidate = ref.solve(m, solid=dict(divisions=4, margin=1))
        study = candidate["result"]["refinement"]
        self.assertEqual(prior, m["result"]["refinement"])
        self.assertEqual(study["solid"]["pending"], prior["pending"])
        self.assertFalse(study["stable"])
        self.assertFalse(candidate["result"]["surfaceSteel"])
        self.assertTrue(all(not z["groups"] for z in study["zones"]))
        self.assertTrue(any(z.get("solid", {}).get("reason") for z in study["zones"]))
        with ZipFile(BytesIO(exchange.export(candidate, "zip"))) as archive:
            rows = list(csv.reader(StringIO(archive.read("solidos.csv").decode("utf-8-sig"))))
            self.assertGreater(len(rows), 1)
            self.assertTrue(all(len(r) == len(rows[0]) for r in rows))
            self.assertIn(b"solidSteps", archive.read("memoria.html"))

    def test_continuation_keeps_cases_and_blocks_design_on_unstable_solid(self):
        data = building()
        data["refinement"].update(steps=4, percent=5)
        # Stop after two shell refinements to exercise continuation.
        actual = ref.generate
        index = 0

        def stop(*args, **kw):
            nonlocal index
            index += 1
            if index == 4:
                raise ValueError("pausa")
            return actual(*args, **kw)

        coarse = ref.generate(data)
        with patch.object(ref, "generate", side_effect=stop):
            m = ref.solve(coarse)
        saved = json.loads(exchange.export(m, "json"))
        study = m["result"]["refinement"]
        self.assertGreater(study["pending"], 0)
        self.assertEqual(len(study["history"]), 3)
        r = ref.solve(saved, solid=dict(divisions=4, margin=1))
        s = r["result"]["refinement"]
        self.assertGreater(len(s["history"]), 3)
        self.assertLess(s["history"][3]["translation"], 0.1)
        self.assertNotEqual(exchange.revision(r), exchange.revision(m))
        self.assertGreaterEqual(s["solid"]["count"], study["pending"])
        self.assertGreater(s["solid"]["pending"], 0)
        self.assertEqual(s["stable"], [])
        for z in s["zones"]:
            if z.get("solid", {}).get("history"):
                edges, peak = frame_solid.outline(r, z, s["solid"])
                self.assertTrue(edges)
                self.assertIn(len(peak), (0, 24))
                break
        else:
            self.fail("no local mesh")
        self.assertEqual(exchange.revision(m), exchange.revision(saved))
        self.assertEqual(exchange.revision(r), json.loads(exchange.export(r, "json"))["revision"])

    def test_rigid_transfer_converges_but_one_step_is_not_enough(self):
        m = surfaces(0, False, 4)
        m["result"]["refinement"] = dict(percent=5, force=0.5, moment=0.05, mm=0.001)
        z = next(z for z in ref.regions(m) if "entrante" in z["label"])
        for node in m["nodes"]:
            # Rigid motion on the shell plane including the rotational arm.
            omega = np.array([0.0001, -0.0003, 0.0002])
            u = np.r_[np.cross(omega, node["xyz"]) + 0.001, omega]
            node["displacements"] = np.tile(u[:, None], (1, 9))
            node["earthquake"] = [0, 0]
        for c in m["shells"]:
            c["loads"] = [0] * 5
        b = frame_patch.Boundary(m)
        result = frame_solid.compare(m, z, 1, (2, 3, 4), 5000, b)
        self.assertEqual(result["reason"], "")
        self.assertEqual(result["passes"], 2)
        self.assertLess(result["history"][-1]["control"]["error"], 1e-6)
        one = frame_solid.compare(m, z, 1, (2, 3), 5000, b)
        self.assertEqual(one["passes"], 1)

    def test_failure_after_two_passes_does_not_certify_or_erase_prior_steps(self):
        m = surfaces(0, False, 4)
        m["result"]["refinement"] = dict(percent=5, force=0.5, moment=0.05, mm=0.001)
        z = next(z for z in ref.regions(m) if "entrante" in z["label"])
        for node in m["nodes"]:
            node["displacements"] = np.zeros((6, 9))
            node["earthquake"] = [0, 0]
        for c in m["shells"]:
            c["loads"] = [0] * 5
        b = frame_patch.Boundary(m)
        r = frame_solid.compare(m, z, 1, (2, 3, 4, 8), 3000, b)
        self.assertEqual(len(r["history"]), 3)
        self.assertTrue(r["reason"])
        self.assertEqual(r["passes"], 0)
        self.assertEqual(r["history"][-1]["divisions"], 4)
