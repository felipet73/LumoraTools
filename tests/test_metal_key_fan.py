"""Load-path regression cases. These are synthetic, not design approvals."""

import unittest
import numpy as np
import test_metal_joint_cage as fixture
from analytical_addon import metal_key_fan as fan, metal_anchor_transfer as tr
from analytical_addon import metal_breakout, metal_cap_design, metal_pedestal_stm as region
from analytical_addon.metal_pedestal import shift


class Transfer(unittest.TestCase):
    def test_mixed_actions_and_pure_torsion(self):
        rng = np.random.default_rng(123)
        F = np.concatenate((rng.normal(size=(128, 6)), np.eye(6), -np.eye(6), np.zeros((1, 6))))
        F *= np.array([1.7e6, 1e6, 3e6, 2e8, 3e8, 5e8])
        for side, r, z, seat, H in ((800, 1007.5, 569.5, 510, 1200), (600, 870, 480, 400, 1100)):
            key = dict(side=side, height=side * 0.8)
            geometry = dict(radius=r, seat=seat, z=z)
            links = dict(fan=geometry)
            stm = dict(a=560, socket=500, z=z, fan=dict(**geometry, centers=[75, 180, 280]))
            b = dict(
                key=key,
                thickness=250,
                grout=30,
                cage=dict(depth=H),
                transfer=dict(links=links, pedestalSTM=stm),
            )
            q = fan.equilibrium(F, key, links, 280 + z, H + 500 - z, 560)
            self.assertLess(q["error"].max(), 1e-5)
            self.assertEqual(q["nodes"].shape, (len(F), 28, 3))
            self.assertTrue(np.all(q["w"] >= 0))
            self.assertLessEqual(abs(q["e"]).max(), side / 8 + 1e-9)
            self.assertGreater(q["w"][-2].min(), 0)
            pts, loads = fan.cap_boundary(b, F)
            self.assertEqual(pts.shape, (16, 3))
            np.testing.assert_allclose(loads.sum(1), -F[:, :3], atol=1e-5, rtol=0)
            pts[:, 2] = 0
            moments = np.column_stack((shift(F, 280 + H + 500)[:, 1:], F[:, 5]))
            np.testing.assert_allclose(np.cross(pts, loads).sum(1), -moments, atol=1e-4, rtol=0)
            stm["fan"]["centers"] = [1]
            with self.assertRaises(ValueError):
                fan.cap_boundary(b, F)
            with self.assertRaises(ValueError):
                fan.equilibrium(F, key, dict(fan=dict(geometry, seat=r)), z, H, 560)

    def test_local_overload_is_visible_and_never_waived(self):
        sample = fixture.JointCage
        sample.setUpClass()
        for fc in (28, 55):
            opts = dict(sample.opts, pedestal=2400, pedestalLimit=2400, jointCage="FAN", fc=fc)
            b, hp = tr.search(sample.column, sample.F, sample.labels, opts, 4400, sample.base)
            b = dict(b, foundation=dict(hairpins=hp))
            s = region.design(b, list(zip(sample.labels, sample.F)), opts, "MASS", 2000)
            t = b["transfer"]
            self.assertLessEqual(b["cage"]["side"], 2400)
            self.assertEqual(s["cases"], 64)
            self.assertEqual(s["fan"]["levels"] * 2, t["links"]["sleeve"]["count"])
            self.assertTrue(s["fan"]["angle"] >= 25)
            self.assertLess(s["residual"], 1e-4)
            self.assertEqual(s["fan"]["strutKN"] > s["fan"]["capacityKN"], fc == 28)
            self.assertEqual("Bielas de apertura de la llave" in s["issues"], fc == 28)
            p = metal_breakout.review(b, hp, sample.F, t["_tensions"], sample.labels, opts)
            self.assertGreater(p["faceOnly"], 1)
            if fc == 28:
                with self.assertRaisesRegex(ValueError, "Transferencia local pendiente"):
                    metal_cap_design.optimize(
                        {}, [dict(b, name="A", transfer=dict(t, pedestalSTM=s))], {}, opts, "MARGIN"
                    )
            self.assertTrue(region.design(b, list(zip(sample.labels, sample.F)), opts, "MASS", 300)["issues"])
