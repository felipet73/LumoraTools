"""Local radii, signed traction transfer and cut independence."""

import csv
from io import StringIO
import unittest
from unittest.mock import patch
import numpy as np
from test_frame import fe, exchange, SITE
from test_frame_bearing import building
from test_frame_surfaces import surfaces
from analytical_addon import (
    frame_fillet as fillet,
    frame_hex,
    frame_solid as solid,
    frame_transfer,
    frame_patch,
    frame_refine as ref,
)


class RoundedCorners(unittest.TestCase):
    def test_non_affine_patch_energy_and_rigid_modes(self):
        points = frame_hex.BITS * [0.16, 0.23, 0.21]
        points[[0, 1], :2] += [0.04, 0.03]
        K, stress, jac = fillet.mapped(tuple(points.ravel()), 28)
        self.assertEqual(sum(np.linalg.eigvalsh(K) < 1e-7), 6)
        self.assertGreater(jac.min(), 0)
        exact = 4.7e6 * np.sqrt(28) * 0.001
        u = (points * [0.001, -0.0002, -0.0002]).ravel()
        np.testing.assert_allclose((stress @ u)[:, 0], exact)
        np.testing.assert_allclose((stress @ u)[:, 1:], 0, atol=1e-8)
        self.assertAlmostEqual(u @ K @ u, exact * 0.001 * jac.sum())
        np.testing.assert_allclose(stress @ np.cross(points, [0.3, 0.2, 0.7]).ravel(), 0, atol=1e-7)
        with self.assertRaisesRegex(ValueError, "Jacobiano"):
            fillet.mapped(tuple(points[::-1].ravel()), 28)

    def test_radius_tangent_inverse_and_area(self):
        corner = np.array([2.0, 4.0])
        r = 0.06
        for s in [[1, 1], [1, -1], [-1, 1], [-1, -1]]:
            sign = np.array(s)
            arc = [(corner, sign)]
            xy = corner + sign * r * np.c_[fillet.D, np.zeros(len(fillet.D))]
            phys = fillet.transform(xy, arc, r)
            np.testing.assert_allclose(np.linalg.norm(phys - corner - r * sign, axis=1), r)
            np.testing.assert_allclose(phys[-1], xy[-1])
            np.testing.assert_allclose(fillet.transform(phys, arc, r, True), xy, atol=1e-12)
        poly = np.array([[[0, 0], [1, 0], [1, 1], [0, 1]]], dtype=float)
        self.assertAlmostEqual(fillet.overlap(poly, [0.2, 0.6, 0.5, 1.5])[0], 0.2)

    def test_volume_and_consistent_loads_on_both_planes(self):
        for axis in (0, 1):
            m = surfaces(axis, False, 4)
            z = next(z for z in ref.regions(m) if "entrante" in z["label"])
            z.update(cutTest=True, radiusMm=60)
            boundary = frame_patch.Boundary(m)
            cases = []
            for level in (2, 3):
                mesh, _, _, _, _, row = solid.step(m, boundary, z, 1, level, 5000)
                self.assertEqual(row["arcs"], 1)
                self.assertAlmostEqual(row["area"], z["area"] + fillet.GAIN * 0.06**2)
                self.assertAlmostEqual(row["added"], fillet.GAIN * 0.06**2 * 0.2)
                self.assertAlmostEqual(row["loads"][2][0], -24 * row["volume"])
                self.assertAlmostEqual(row["interface"]["area"], 0.08)
                self.assertLess(row["balance"], 1e-6)
                cases.append(row["loads"])
            np.testing.assert_allclose(*cases, atol=1e-9)
            with self.assertRaises(ValueError):
                frame_patch.mesh(m, z, 1, 2, 5000, radius=0.51)

    def test_transmission_preserves_wrench_and_unique_contact(self):
        m = fe.solve(ref.generate(building()), SITE, design=False)
        z = next(z for z in ref.regions(m) if z["label"].endswith("(0, 0)"))
        b = frame_patch.Boundary(m)
        row = solid.step(m, b, z, 1, 2, 5000)[-1]
        grid, *_, after = solid.step(m, b, dict(z, cutTest=True), 1, 2, 5000)
        self.assertGreater(after["spread"], 0)
        np.testing.assert_allclose(after["loads"], row["loads"], atol=1e-9)
        ids = [tuple(n) for _, _, n in frame_transfer.faces(grid, z)]
        self.assertTrue(ids)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("C00", after["interface"]["members"])

    def test_unknown_geometry_and_failed_cut_do_not_release(self):
        m = surfaces(0, False, 4)
        m["result"]["refinement"] = dict(percent=5, force=0.5, moment=0.05, mm=0.001)
        z = next(z for z in ref.regions(m) if "entrante" in z["label"])
        z.update(radiusMm=0, cutTest=True, transferKN=0.5)
        # Exercise the full gate at zero demand independently of any floor.
        for node in m["nodes"]:
            node.update(displacements=np.zeros((6, 9)), earthquake=[0, 0])
        for c in m["shells"]:
            c["loads"] = [0] * 5
        b = frame_patch.Boundary(m)
        args = (m, z, [1, 1.25, 1.5], range(2, 5), 6500, b, None)
        x = solid.sweep(*args, "")
        self.assertEqual(len(x["sensitivity"]), 6)
        self.assertEqual(x["meshPasses"], 2)
        self.assertEqual(x["passes"], 0)
        self.assertIn("Hipótesis", x["reason"])
        m["result"]["refinement"].update(zones=[z], solid=dict(source="=plano", divisions=4))
        z["solid"] = x
        with patch.object(exchange, "revision", return_value="revision"):
            for fn in (exchange.cuts_csv, exchange.sensitivity_csv):
                stream = StringIO()
                csv.writer(stream).writerows(fn(m))
                rows = list(csv.reader(StringIO(stream.getvalue())))
                self.assertGreater(len(rows), 2)
                self.assertTrue(all(len(row) == len(rows[0]) for row in rows))
                self.assertNotIn("=plano", rows[1])
        clean = solid.sweep(*args, "Detalle")
        self.assertGreaterEqual(clean["passes"], 2)
        original = solid.step

        def stop(m, b, z, a, *rest):
            if a == 1.5:
                raise ValueError("Interrumpido")
            return original(m, b, z, a, *rest)

        with patch.object(solid, "step", side_effect=stop):
            failed = solid.sweep(*args, "Detalle")
        self.assertEqual(failed["passes"], 0)
        self.assertIn("Interrumpido", failed["reason"])
        self.assertLess(len(failed["sensitivity"]), 6)

    def test_even_one_sign_change_above_floor_governs(self):
        a = np.array([[[10.0], [2.0], [0.0]]])
        e = frame_transfer.difference(a, -a, ["EX"], 0.05, 0.5)
        self.assertEqual(e["field"], "FX")
        self.assertAlmostEqual(e["error"], 2.0)
        with self.assertRaises(ValueError):
            frame_transfer.difference(a, None, ["EX"], 0.05, 0.5)

    def test_real_void_gains_gauge_and_keeps_unrounded_reference(self):
        m = surfaces(0, False, 4)
        m["result"]["refinement"] = dict(percent=5, force=0.5, moment=0.05, mm=0.001)
        z = next(z for z in ref.regions(m) if "entrante" in z["label"])
        z.update(radiusMm=60, cutTest=True, transferKN=0.5)
        d = solid.sweep(m, z, [1, 1.25, 1.5], range(2, 5), 6500, frame_patch.Boundary(m), None, "")
        self.assertEqual(len(d["sensitivity"]), 6, d["reason"])
        self.assertIsNotNone(d["radiusEffect"]["gauge"])
        self.assertGreater(d["history"][-1]["area"], d["sharp"]["history"][-1]["area"])
        self.assertNotIn("Cambió", d["reason"])
        z["solid"] = d
        cfg = {"margin": 1, "limit": 6500}
        self.assertTrue(solid.interface_geometry(m, z, cfg))
        self.assertTrue(solid.outline(m, z, cfg)[0])
        self.assertFalse(d["passes"])
        for key in ("MID", "FAR", "SHARP"):
            selected, config = solid.variant(z, cfg, key)
            self.assertEqual(
                len(solid.recreate(m, selected, config)["points"]),
                selected["solid"]["history"][-1]["nodes"],
            )
        self.assertEqual(z["radiusMm"], 60)
        small = frame_patch.mesh(m, z, 1, 2, 5000, radius=0.02, surfaces=True)
        self.assertGreater(small["added"], 0)
