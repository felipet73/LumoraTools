"""Independent checks of the shell / beam / solid transition."""

import unittest
from unittest.mock import patch

import numpy as np

from test_frame import fe, SITE
from test_frame_bearing import building
from test_frame_surfaces import surfaces
from analytical_addon import frame_coupling as cp, frame_patch, frame_refine as ref, frame_solid


def case(axis):
    m = surfaces(axis, False, 4)
    z = next(z for z in ref.regions(m) if "entrante" in z["label"])
    z.update(radiusMm=60, cutTest=True, transferKN=0.5, coupledMargins=[1, 1.25, 1.5])
    return m, z


class Coupling(unittest.TestCase):
    def test_compatible_motion_and_dual_force(self):
        r = np.array([0.2, -0.1, 0.4])
        q = np.array([0.1, 0.2, 0.3, -0.4, 0.5, 0.6])
        f = np.array([-3.0, 0.1, 8.0])
        a = cp.trace(r)
        np.testing.assert_allclose(a @ q, q[:3] + np.cross(q[3:], r))
        np.testing.assert_allclose(a.T @ f, np.r_[f, np.cross(r, f)])
        self.assertAlmostEqual(f @ (a @ q), q @ (a.T @ f))

    def test_audit_fails_for_unbalanced_nodal_couple_or_gap(self):
        x = np.array([[0.4, 0, 0.3]])
        y = np.array([[0.0, 0, 0], [1.0, 0, 0]])
        ties = {0: [(0, 0.6), (1, 0.4)]}
        q = np.zeros((2, 6, 1))
        U = np.zeros((1, 3, 1))
        R = np.zeros_like(U)
        B = np.zeros_like(q)
        B[0, 4] = 1
        B[1, 4] = -1
        with self.assertRaisesRegex(ValueError, "compatibilidad"):
            cp.audit(x, y, ties, U, q, R, B)
        B[:] = 0
        U[0, 2] = 1e-5
        with self.assertRaisesRegex(ValueError, "compatibilidad"):
            cp.audit(x, y, ties, U, q, R, B)

    def test_nonmatching_wall_perimeters_and_resultants(self):
        for axis in (0, 1):
            m, z = case(axis)
            b = frame_patch.Boundary(m)
            reference = None
            for margin in z["coupledMargins"]:
                grid, U, *_, stats = frame_solid.step(m, b, z, margin, 2, 6500)
                c = stats["coupling"]
                self.assertGreater(c["slaves"], c["masters"])
                self.assertLess(c["forceKN"], 1e-6)
                self.assertLess(c["momentKNm"], 1e-6)
                self.assertLess(c["workKNm"], 1e-6)
                self.assertLess(c["gapMm"], 1e-9)
                self.assertGreater(c["correctionMm"], 1e-6)
                self.assertLess(stats["balance"], 1e-6)
                if reference:
                    np.testing.assert_allclose(reference["loads"], stats["loads"], atol=1e-8)
                    self.assertEqual(reference["coupling"]["outer"], c["outer"])
                reference = stats
            self.assertTrue(all(cp.wire(m, grid, z)))

    def test_rigid_motion_reproduced_across_entire_mixed_patch(self):
        m, z = case(0)
        for c in m["shells"]:
            c["loads"] = [0.0] * 5
        for p in m["parts"]:
            p.update(wx=0, wy=0, fixed=0)
        b = frame_patch.Boundary(m)
        b.quake[:] = 0
        translation = np.array([0.01, -0.02, 0.03])
        rotation = np.array([-0.001, 0.002, 0.003])
        b.motion[:, :3] = (translation + np.cross(rotation, b.xyz))[:, :, None]
        b.motion[:, 3:] = rotation[:, None]
        g, U, _, field, _, row = frame_solid.step(m, b, z, 1, 2, 6500)
        expected = translation + np.cross(rotation, g["points"])
        np.testing.assert_allclose(U[:, :, 0], expected, atol=1e-11, rtol=0)
        self.assertLess(np.max(abs(field)), 1e-6)
        self.assertLess(row["coupling"]["correctionMm"], 1e-8)

    def test_slab_column_and_beams_return_work_to_band(self):
        data = building()
        m = fe.solve(ref.generate(data), SITE, design=False)
        m["input"] = data
        z = next(z for z in ref.regions(m) if z["label"].endswith("(0, 0)"))
        z.update(cutTest=True, coupledMargins=[1, 1.25, 1.5])
        b = frame_patch.Boundary(m)
        rows = [frame_solid.step(m, b, z, a, 2, 6500)[-1] for a in z["coupledMargins"]]
        for r in rows:
            self.assertGreater(r["coupling"]["bars"], 0)
            self.assertGreater(r["coupling"]["shells"], 0)
            np.testing.assert_allclose(rows[0]["loads"], r["loads"], atol=1e-8)
        b.bars[next(k for k, v in b.bars.items() if v)][0]["released"] = True
        with self.assertRaises(ValueError):
            frame_solid.step(m, b, z, 1, 2, 6500)

    def test_bad_coupling_never_reverts_to_prescribed_cut(self):
        m, z = case(1)
        m["result"]["refinement"] = dict(
            percent=5, force=0.5, moment=0.05, mm=0.001, limit=6500, zones=[z], stable=[z["name"]]
        )
        z["checkSolid"] = True
        with patch.object(cp, "audit", side_effect=ValueError("Interfaz incompleta")):
            frame_solid.verify(
                m, dict(margin=1, divisions=4, coupled=True, cutSpan=0.5, source="Detalle"), None
            )
        self.assertFalse(z["solid"]["passes"])
        self.assertIn("Interfaz incompleta", z["solid"]["reason"])
        self.assertEqual(m["result"]["refinement"]["stable"], [])
