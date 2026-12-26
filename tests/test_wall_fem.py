"""Analytical patch, independent cantilever benchmark and condensed building response."""

import json
import unittest
from copy import deepcopy
import numpy as np

import test_wall_design as examples
from analytical_addon import wall_membrane as q4, wall_fem as fem, wall_openings, wall_design, reinforcement


class Membrane(unittest.TestCase):
    def test_patch_constant_strain_and_rigid_body_modes(self):
        x, z = np.array([[0, 0], [2, 0], [2, 0.6], [0, 0.6]]).T
        E = 20e6
        k, B = q4.element(2, 0.6, 0.20, E)
        d = np.column_stack((0.002 * x - 0.003 * z + 1, 0.004 * x - 0.001 * z - 2)).ravel()
        expected = E * np.array([(0.002 - 0.2 * 0.001) / 0.96, (-0.001 + 0.2 * 0.002) / 0.96, 0.001 / 2.4])
        np.testing.assert_allclose(B @ d, np.tile(expected, (4, 1)), atol=1e-6)
        np.testing.assert_allclose(k, k.T, atol=1e-7)
        self.assertEqual(np.linalg.matrix_rank(k), 5)
        np.testing.assert_allclose(k @ np.column_stack((-z, x)).ravel(), 0, atol=1e-7)
        self.assertAlmostEqual(
            d @ k @ d, 0.20 * 2 * 0.6 * np.dot(expected, [0.002, -0.001, 0.001]), places=6
        )

    def test_cantilever_with_doors_against_opensees_quad(self):
        # OpenSees PlaneStress quad, ElasticIsotropic, all base nodes fixed,
        # 100 kN divided equally among top nodes. Mean displacement in mm.
        for step, reference in ((0.35, 2.4378528975986513), (0.175, 2.6037771708753144)):
            nodes, cells, _, _ = q4.mesh(2, [0, 3, 6], [[0.6, 1.4, 0, 2.1], [0.6, 1.4, 3, 5.1]], step)
            n = 2 * len(nodes)
            K = np.zeros((n, n))
            for c in cells:
                dx, dz = nodes[c[2]] - nodes[c[0]]
                idx = np.column_stack((2 * c, 2 * c + 1)).ravel()
                K[np.ix_(idx, idx)] += q4.element(dx, dz, 0.3, 4700000 * np.sqrt(28))[0]
            top = 2 * np.flatnonzero(nodes[:, 1] == 6)
            free = np.repeat(nodes[:, 1] > 0, 2)
            F = np.zeros(n)
            F[top] = 100 / len(top)
            u = np.zeros(n)
            u[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])
            self.assertAlmostEqual(1000 * u[top].mean(), reference, places=8)

    def test_physical_through_opening_and_blind_recess(self):
        pts = []
        cells = []

        def face(a, b, c, d):
            k = len(pts)
            pts.extend((a, b, c, d))
            cells.extend([[k, k + 1, k + 2], [k, k + 2, k + 3]])

        for y in (0, 0.3):
            for a, b, c, d in [(0, 0.6, 0, 3), (1.4, 2, 0, 3), (0.6, 1.4, 2.1, 3)]:
                face((a, y, c), (b, y, c), (b, y, d), (a, y, d))
        for x, h in ((0, 3), (2, 3), (0.6, 2.1), (1.4, 2.1)):
            face((x, 0, 0), (x, 0.3, 0), (x, 0.3, h), (x, 0, h))
        for z, a, b in [(3, 0, 2), (0, 0, 0.6), (0, 1.4, 2), (2.1, 0.6, 1.4)]:
            face((a, 0, z), (b, 0, z), (b, 0.3, z), (a, 0.3, z))
        self.assertEqual(wall_openings.detect(np.asarray(pts)[:, [1, 0, 2]], cells), [[0.6, 1.4, 0.0, 2.1]])
        with self.assertRaises(ValueError):
            wall_openings.detect(pts, cells[:-1])
        face((0.6, 0.15, 0), (1.4, 0.15, 0), (1.4, 0.15, 2.1), (0.6, 0.15, 2.1))
        with self.assertRaises(ValueError):
            wall_openings.detect(pts, cells)

    def test_invalid_geometry_and_mesh_limits(self):
        for holes in (
            [[0, 1, 1, 2]],
            [[1, 2, 0, 3.2]],
            [[1, 2, 1, 2], [1.2, 2.3, 0.5, 1.5]],
            [[0.001, 1, 1, 2]],
            [[1, 2, 1, 3]],
        ):
            with self.assertRaises(ValueError):
                q4.mesh(3, [0, 3, 6], holes, 0.3)
        with self.assertRaises(ValueError):
            q4.mesh(25, [0, 20], [], 0.05)


class Building(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        examples.Walls.setUpClass()
        cls.model = examples.Walls.solved
        cls.name = examples.Walls.names[0]
        cls.holes = {cls.name: [[0.6, 1.4, 0, 2.1]]}

    def test_refinement_resultants_and_dead_weight(self):
        m = deepcopy(self.model)
        study = fem.study(m, self.holes, refine=True, bearing=150)
        self.assertEqual(m, self.model)
        self.assertLess(max(map(abs, study["balance"])), 1e-7)
        self.assertAlmostEqual(m["result"]["totals"][0] - study["totals"][0], 0.8 * 2.1 * 0.3 * 24)
        self.assertLess(study["summary"]["difference"], 0.05)
        p = study["panels"][0]
        self.assertEqual(len(p["couplings"]), 1)
        self.assertGreater(min(e["M"] for e in p["couplings"][0]["ends"]), 0)
        self.assertTrue(any(c["left"] == 1.4 for c in p["cuts"]))
        self.assertTrue(any(r["item"] == "Cortante conjunto de machones" for r in study["rows"]))
        self.assertGreater(p["transfers"][0]["force"], 0)
        self.assertAlmostEqual(p["transfers"][0]["force"], p["base"]["shear"], places=6)
        self.assertTrue(p["base"]["pressure"]["service"] > 0)
        json.dumps(study, allow_nan=False)

    def test_springs_and_dintel_stiffness_change_load_path(self):
        fixed = fem.study(self.model, self.holes)["panels"][0]
        soft = fem.study(self.model, self.holes, joint=1e5, soil=20000, bearing=1)
        self.assertGreater(soft["summary"]["outside"], 0)
        p = soft["panels"][0]
        transfer = p["transfers"][0]
        self.assertAlmostEqual(transfer["slipMm"], transfer["force"] / 100)
        self.assertLess(transfer["force"], fixed["transfers"][0]["force"])
        self.assertLess(max(map(abs, soft["balance"])), 1e-7)
        reduced = fem.study(self.model, self.holes, coupling=0.3)["panels"][0]
        self.assertLess(reduced["couplings"][0]["Vu"], fixed["couplings"][0]["Vu"])

    def test_support_required_and_impossible_settings(self):
        with self.assertRaisesRegex(ValueError, "zapata"):
            fem.study(examples.Walls.m, soil=1000)
        for kw in (
            dict(step=0),
            dict(soil=-1),
            dict(modulus=float("nan")),
            dict(joint=float("inf")),
            dict(unknown=1),
        ):
            with self.assertRaises(ValueError):
                fem.study(self.model, **kw)
        with self.assertRaises(ValueError):
            fem.study(self.model, {"Otro": []})

    def test_net_wall_excludes_solid_reinforcement(self):
        m = deepcopy(self.model)
        p = next(v for v in m["parts"] if v["name"] == self.name)
        p.update(openings=self.holes[self.name])
        self.assertEqual(fem.study(m)["summary"]["openings"], 1)
        with self.assertRaisesRegex(ValueError, "aberturas"):
            wall_design.design(m, {}, 0)
        with self.assertRaisesRegex(ValueError, "macizo"):
            reinforcement.layout(p, {})
