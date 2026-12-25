"""Independent stepped-column checks for the welded base trial."""

import unittest
import numpy as np

from test_metal_space import O, sample
from analytical_addon import metal_space as space, metal_jacket as j, metal_member as steel


class Jacket(unittest.TestCase):
    section = (580, 320, 20, 26)

    def test_compatibility_and_total_gravity(self):
        L = 3200
        p = steel.properties(self.section)
        jacket = j.geometry(self.section, L, dict(jacketHeight=900, jacketSide=55))
        k, w = j.condense(p, L, steel.G * p["J"], jacket)
        np.testing.assert_allclose(k, k.T, rtol=1e-11, atol=1e-6)
        mass = 0.528 * 0.055 * 0.9 * 2 * 7850
        self.assertAlmostEqual(jacket["kg"], mass)
        self.assertAlmostEqual(-sum(w), (p["kgm"] * 3.2 + mass) * 9.80665)
        # Independent axial flexibility and integral M(x)^2/EI for a unit tip load.
        inv = np.linalg.inv(k[6:, 6:])
        self.assertAlmostEqual(inv[0, 0] * steel.E, 900 / (p["A"] + 2 * 55 * 528) + 2300 / p["A"])
        for axis, i, delta in ((1, "Iy", "iy"), (2, "Ix", "ix")):
            self.assertAlmostEqual(
                inv[axis, axis] * 3 * steel.E, (L**3 - 2300**3) / (p[i] + jacket[delta]) + 2300**3 / p[i]
            )
        self.assertAlmostEqual(inv[3, 3] * steel.G * p["J"], L)

    def test_only_at_base_and_when_enabled(self):
        bars = sample()
        nodes, _ = space.topology(bars)
        k0, f0, entries, w0 = space.assemble(bars, nodes, O)
        self.assertFalse(any(e["jacket"] for e in entries))
        k, f, entries, w = space.assemble(
            bars, nodes, dict(O, foundation=True, resizeAnchors=True, jacket=True)
        )
        details = [e["jacket"] for e in entries if e["jacket"]]
        self.assertEqual(len(details), 4)
        self.assertGreater(k[0, 0], k0[0, 0])
        self.assertAlmostEqual((w - w0)[:, 0].sum() * 1000, sum(a["kg"] for a in details) * 9.80665)
        self.assertAlmostEqual((f0 - f)[2::6, 0].sum(), sum(a["kg"] for a in details) * 9.80665)

    def test_longitudinal_flow_signs_and_axis(self):
        p = steel.properties(self.section)
        jacket = j.geometry(self.section, 3200, O)
        forces = np.array([[200, 300, -1000, 30000, 40000, 1000], [0, 0, 0, 0, 0, 1e6]], dtype=float)
        col = dict(section=self.section, cap=p, web=0)
        ratio, limit = j.seams(forces, col, jacket)
        other, _ = j.seams(-forces[:, [1, 0, 2, 4, 3, 5]], dict(col, web=1), jacket)
        np.testing.assert_allclose(ratio, other)
        self.assertAlmostEqual(
            limit * ratio[1],
            1e6 / (2 * (580 - 26) * (320 - jacket["side"]))
            + jacket["kg"]
            * 9.80665
            * 1.4
            / (p["A"] + jacket["area"])
            * jacket["area"]
            / 4
            / jacket["height"],
        )

    def test_reject_overlapping_closure(self):
        for section, L in [((420, 90, 12, 18), 3200), (self.section, 1100)]:
            with self.assertRaises(ValueError):
                j.geometry(section, L, O)
