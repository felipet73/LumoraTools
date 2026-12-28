"""Independent section properties and manufactured HEX8 stress fields."""

import unittest
from itertools import product

import numpy as np

from test_frame import fe, SITE
from test_frame_bearing import building
from analytical_addon import (
    frame_joint as joint,
    frame_equilibrated as eq,
    frame_hex as he,
    frame_patch,
    frame_refine,
    frame_solid,
    frame_transfer,
)


def slab():
    return dict(name="Losa", kind="IfcSlab", shell=2, lo=[-2, -2, 0.3], hi=[2, 2, 0.5], size=[4, 4, 0.2])


def beam(d):
    p = dict(axis=d, kind="IfcBeam", lo=[-0.15, -0.15, 0], hi=[0.15, 0.15, 0.5], name="Viga")
    p["lo"][d], p["hi"][d] = -2, 2
    return p


class Joint(unittest.TestCase):
    def test_t_section_slab_owned_once(self):
        for d in (0, 1):
            web = joint.web(beam(d), [slab()], np.array([0, 0, 0.5]))
            self.assertAlmostEqual(web["area"], 0.09)
            self.assertAlmostEqual(web["shared"], 0.06)
            np.testing.assert_allclose(web["offset"], [0, 0, -0.35])
            np.testing.assert_allclose(web["tensor"], np.eye(2) * 0.3**4 / 12, atol=1e-14)
            self.assertGreater(web["J"], 0)

    def test_partial_flange_parallel_axes_mirrored_product_and_rigid_rotation(self):
        for d in (0, 1):
            floor = slab()
            floor["lo"][1 - d] = 0
            floor["size"][1 - d] = 2
            web = joint.web(beam(d), [floor], np.array([0, 0, 0.5]))
            self.assertAlmostEqual(web["area"], 0.12)
            self.assertAlmostEqual(web["offset"][1 - d], -0.01875)
            self.assertAlmostEqual(web["offset"][2], 0.2125 - 0.5)
            self.assertAlmostEqual(web["tensor"][0, 1], (1 - 2 * d) * 0.09 * 0.03 / 0.12 * 0.075 * 0.25)
            bar = dict(axis=d, fc=28, length=1)
            K = joint.stiffness(bar, 0.65, web)
            np.testing.assert_allclose(K, K.T, atol=1e-8)
            angle = np.array([0.1, 0.3, -0.2])
            u = np.r_[np.zeros(3), angle, np.cross(angle, np.eye(3)[d]), angle]
            np.testing.assert_allclose(K @ u, 0, atol=1e-8)
            for direction in (0, 1):
                u = np.zeros(12)
                u[d] = 1
                self.assertAlmostEqual(u @ K @ u, 4.7e6 * np.sqrt(28) * web["area"], places=6)
                # End rotations of equal magnitude and opposite sign give
                # uniform curvature and zero transverse shear.
                q = np.array([0.4, 0.6]) * (-1) ** direction
                u[:] = 0
                rot = fe.AXES[d].T @ np.r_[0, q / 2]
                for i, sign in ((0, -1), (6, 1)):
                    u[i : i + 3] = -np.cross(sign * rot, web["offset"])
                    u[i + 3 : i + 6] = sign * rot
                self.assertAlmostEqual(
                    u @ K @ u, 4.7e6 * np.sqrt(28) * 0.65 * q @ web["tensor"] @ q, places=6
                )

    def test_openings_and_invalid_material(self):
        s = slab()
        s["voids"] = [[1.0, 3.0, 1.0, 3.0]]
        self.assertIsNone(joint.web(beam(0), [s], np.zeros(3)))
        s["voids"] = [[1.0, 3.0, 2.0, 3.0]]
        self.assertAlmostEqual(joint.web(beam(0), [s], np.zeros(3))["shared"], 0.03)
        with self.assertRaisesRegex(ValueError, "resistencia"):
            joint.web(beam(0), [dict(s, fc=35)], np.zeros(3))
        s = slab()
        s["lo"][2] = 0
        with self.assertRaisesRegex(ValueError, "contenida"):
            joint.web(beam(0), [s], np.zeros(3))

    def test_loaded_three_cuts_and_eccentric_ribs(self):
        data = building()
        m = fe.solve(frame_refine.generate(data), SITE, design=False)
        m["input"] = data
        z = next(z for z in frame_refine.regions(m) if z["label"].endswith("(0, 0)"))
        z.update(cutTest=True, transition=True, joint=True, coupledMargins=[1, 1.25, 1.5])
        b = frame_patch.Boundary(m)
        rows = [frame_solid.step(m, b, z, a, 2, 16000)[-1] for a in z["coupledMargins"]]
        for r in rows:
            self.assertGreater(sum(p["sharedM3"] for p in r["joints"]), 0)
            self.assertLess(r["equilibrated"]["residualKN"], 1e-7)
            self.assertLess(r["equilibrated"]["fitKN"], 1e-8)
            self.assertGreater(r["interface"]["jump"], 0)
            self.assertGreater(r["equilibrated"]["correctionKN"], 0)
            self.assertEqual(r["coupling"]["outer"], rows[0]["coupling"]["outer"])
            np.testing.assert_allclose(r["loads"], rows[0]["loads"], atol=1e-7)


def patch():
    points = np.array(list(product(range(4), range(4), range(3))), float) - [1.5, 1.5, 1.0]
    cells = np.array(
        [
            np.ravel_multi_index((he.BITS + origin).T, (4, 4, 3))
            for origin in product(range(3), range(3), range(2))
        ]
    )
    grid = dict(
        points=points,
        cells=cells,
        sizes=np.ones((len(cells), 3)),
        fc=np.full(len(cells), 28.0),
        gravity=np.zeros((len(cells), 5)),
        host=dict(kind="IfcSlab", name="P", lo=[0, 0, 0]),
        target=np.arange(18) == 9,
        masks={"P": np.arange(18) % 2 == 1},
    )
    return grid, list(frame_transfer.faces(grid, {}))


def field(grid, normal, shear, slope):
    E = 4.7e6 * np.sqrt(28)
    x, y, z = grid["points"].T
    stress = normal + slope * x
    u = np.zeros((len(x), 3, 9))
    u[:, 0, 0] = (
        -0.2 * normal * x + slope * (-0.2 * x * x + 0.2 * y * y - z * z) / 2 + 2.4 * shear * z
    ) / E
    u[:, 1, 0] = -0.2 * stress * y / E
    u[:, 2, 0] = stress * z / E
    return u


class Equilibrated(unittest.TestCase):
    def recover(self, N, V, slope):
        grid, pairs = patch()
        u = field(grid, N, V, slope)
        r, f = eq.recover(
            grid,
            pairs,
            u,
            [he.brick((1.0, 1.0, 1.0), 28.0)[1]] * 18,
            {"D": np.eye(9)[0]},
            np.zeros_like(u),
        )
        np.testing.assert_allclose(f[0, :, 0], [V, 0, N], atol=1e-9)
        np.testing.assert_allclose(r["meanKPa"], [V, 0, N], atol=1e-9)
        np.testing.assert_allclose(r["momentKNm"], [0, -slope / 12, 0], atol=1e-9)
        self.assertLess(r["residualKN"], 1e-8)
        self.assertLess(r["correctionKN"], 1e-8)
        return r

    def test_constant_shear_and_compression_with_halo(self):
        r = self.recover(-90, 27, 0)
        self.assertEqual(r["nodes"], 4)
        self.assertAlmostEqual(r["peakKPa"], -90)

    def test_linear_stress_profile_and_consistent_moment(self):
        r = self.recover(10, 0, 120)
        self.assertAlmostEqual(r["peakKPa"], 70)
        self.assertEqual(r["component"], "ZZ")

    def test_out_of_balance_nodal_load_is_rejected(self):
        grid, pairs = patch()
        u = field(grid, 10, 0, 0)
        loads = np.zeros_like(u)
        loads[pairs[0][2][0], 0, 0] = 0.1
        with self.assertRaisesRegex(ValueError, "Desequilibrio"):
            eq.recover(
                grid, pairs, u, [he.brick((1.0, 1.0, 1.0), 28.0)[1]] * 18, {"D": np.eye(9)[0]}, loads
            )

    def test_force_fit_is_weighted_and_preserves_virtual_work(self):
        ids = np.array([[0, 1, 2, 3], [1, 4, 3, 5]])
        target = np.arange(18, dtype=float).reshape(6, 3, 1)
        forces, err = eq.project(ids, np.array([1.0, 3.0]), np.zeros((2, 4, 3, 1)), target)
        self.assertLess(err, 1e-12)
        np.testing.assert_allclose(forces[1, 0], 3 * forces[0, 1])
        q = np.cos(target)
        self.assertAlmostEqual(float((forces * q[ids]).sum()), float((target * q).sum()))
