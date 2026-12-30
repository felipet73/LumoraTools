"""Mass convergence, modal superposition and base shear checks for spatial frames."""

import math
import unittest
from unittest.mock import patch

import numpy as np

from test_frame import geo, part, fe, SITE, exchange
from analytical_addon import frame_spectrum as sp


def building(levels=8):
    parts = []
    h = 3 * levels
    for x in (0, 6, 12):
        for y in (0, 4):
            parts.extend(
                [
                    part(f"C{x}-{y}", geo.COLUMN, x, y, h / 2, 0.45, 0.45, h),
                    part(f"Z{x}-{y}", geo.FOOTING, x, y, -0.25, 2, 2, 0.5),
                ]
            )
    for j in range(1, levels + 1):
        z = 3 * j
        parts.append(part(f"L{z}", geo.SLAB, 6, 2, z - 0.1, 12, 4, 0.2, live=2, dead=1.5))
        for x in (0, 6, 12):
            parts.append(part(f"V{x}-{z}", geo.BEAM, x, 2, z - 0.25, 0.3, 3.55, 0.5))
        for y in (0, 4):
            parts.append(part(f"B{y}-{z}", geo.BEAM, 6, y, z - 0.25, 11.55, 0.3, 0.5))
    return parts


def solve(levels=8, target=95, rigid=False, site=SITE):
    parts = building(levels)
    m = geo.generate(parts)
    m.update(
        input=dict(parts=parts, site=site, modalTarget=target, rigid=rigid),
        format="lumora-frame/1",
        basis=[1, 0],
    )
    return fe.solve(m, site, 0.5, 0.8, rigid, design=False)


class Spectrum(unittest.TestCase):
    def test_sparse_dense_and_mass_orthogonality(self):
        for rigid in (True, False):
            result = solve(rigid=rigid)["result"]
            m = result["modal"]
            self.assertEqual(m["method"], "Krylov disperso")
            self.assertGreater(len(m["periods"]), 6)
            self.assertGreaterEqual(min(m["coverage"]), 95)
            self.assertLessEqual(m["residual"], sp.RESIDUAL)
            self.assertLess(m["subspace"], len(m["spec"]["dofs"]))
            phi = np.array(m["shapes"])
            np.testing.assert_allclose((phi * m["spec"]["masses"]) @ phi.T, np.eye(len(phi)), atol=1e-9)
            with patch.object(fe, "SPARSE_MASS_NODES", 300):
                direct = solve(rigid=rigid)["result"]
            self.assertNotIn("sparse", direct)
            for key in ("periods", "coverage"):
                np.testing.assert_allclose(m[key], direct["modal"][key], rtol=1e-7)
            for axis in ("x", "y"):
                for method in ("CQC", "SRSS"):
                    a = result["spectrum"]["directions"][axis][method]
                    b = direct["spectrum"]["directions"][axis][method]
                    for key in a:
                        np.testing.assert_allclose(a[key], b[key], rtol=1e-6, atol=1e-9)

    def test_expands_on_both_axes_and_preserves_static_exchange(self):
        low = solve(target=90)["result"]["modal"]
        high = solve(target=97)["result"]["modal"]
        self.assertGreater(len(high["periods"]), len(low["periods"]))
        self.assertTrue(high["reached"])
        self.assertLess(min(np.sum(high["percentages"][:-1], axis=0)), 97)
        large = solve(levels=30)
        self.assertTrue(large["result"]["modal"]["reached"])
        data = exchange.exchange_data(large)
        self.assertNotIn("modal", data)
        self.assertIn("192", data["modalNotice"])
        self.assertIn("spectrum", large["result"])
        self.assertTrue(data["bars"])

    def test_partial_convergence_and_unavailable_spectrum(self):
        partial = solve(target=89)
        self.assertNotIn("spectrum", partial["result"])
        self.assertTrue(any("objetivo" in w for w in partial["warnings"]))
        with patch.object(sp, "sparse_modes", side_effect=MemoryError("prueba")):
            partial = solve()["result"]
            self.assertIsNotNone(partial["seismic"])
            self.assertIn("spectrumPending", partial)
            self.assertNotIn("spectrum", partial)
        model = solve(site=dict(SITE, specific=True, sax=1, say=1))
        custom = model["result"]
        self.assertTrue(custom["modal"]["reached"])
        self.assertIn("espectro completo", custom["spectrumPending"])
        self.assertNotIn("spectrum", custom)
        self.assertNotIn("espectro.csv", dict(exchange.spectral_csv(model)))

    def test_no_credit_for_unconverged_modes_or_cutting_a_cluster(self):
        spec = fe.modal_spec([dict(ids=range(4), dead=40, storageWeight=0, shares=[0.25] * 4)])
        residual = np.zeros(8)
        residual[6] = 1e-4
        m = sp.select(spec, np.arange(8, 0, -1), np.eye(8), 95, residual, "test")
        self.assertFalse(m["reached"])
        self.assertEqual(len(m["periods"]), 6)
        with self.assertRaisesRegex(ValueError, "insuficiente"):
            sp.response(m, [], 0, {}, SITE)

        # All eight are repeated. Even exact convergence in a small projection is insufficient.
        def apply(loads):
            return loads

        truncated = sp.sparse_modes(spec, 24, apply, 90, max_basis=6)
        self.assertFalse(truncated["reached"])
        self.assertTrue(sp.sparse_modes(spec, 24, apply, 90)["reached"])

    def test_correlation_and_signed_peaks(self):
        rho = sp.correlation([1.0, 1.0, 0.1])
        np.testing.assert_allclose(rho, rho.T)
        np.testing.assert_allclose(rho.diagonal(), 1)
        self.assertLess(rho[0, 2], 0.01)
        signed = np.array([[3.0, -3.0, 0.0], [3.0, 3.0, 0.0]])
        np.testing.assert_allclose(sp.combine(signed, rho), [0.0, 6.0], atol=1e-7)
        np.testing.assert_allclose(sp.combine(signed, np.eye(3)), [math.sqrt(18)] * 2)

    def test_analytic_uncoupled_floor_reduction_and_minimum(self):
        modal = dict(
            spec=dict(dofs=[[0, 0], [0, 1]], masses=[4.0, 4.0]),
            periods=[0.5, 0.025],
            shapes=[[0.5, 0.0], [0.0, 0.5]],
            reached=True,
        )
        ref = dict(directions=dict(x=dict(base=100.0), y=dict(base=100.0)))
        floors = [dict(ids=[0], z=4.0)]
        for irregular, ratio in ((False, 0.8), (True, 0.85)):
            s = sp.response(modal, floors, 1.0, ref, dict(SITE, irregular=irregular))
            curve = sp.loads.spectrum(SITE["zone"], SITE["soil"], SITE["region"], 0.025)
            self.assertAlmostEqual(
                s["Sa"][1], curve["Z"] * curve["Fa"] * (1 + (curve["eta"] - 1) * 0.025 / curve["T0"])
            )
            for i, axis in enumerate("xy"):
                d = s["directions"][axis]
                self.assertEqual(d["CQC"], d["SRSS"])
                c = d["CQC"]
                self.assertAlmostEqual(c["elasticBase"], 4 * sp.GRAVITY * s["Sa"][i])
                self.assertAlmostEqual(c["base"], ratio * 100)
                self.assertAlmostEqual(c["moments"][0], 3 * c["base"])
                delta = c["base"] / 4 * (modal["periods"][i] / (2 * math.pi)) ** 2
                self.assertAlmostEqual(c["displacements"][0], delta)
                self.assertAlmostEqual(c["drifts"][0], 0.75 * SITE["r" + axis] * delta / 3)
