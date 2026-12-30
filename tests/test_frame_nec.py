"""Eccentric modes, stability, component envelopes and external flexibility."""

import unittest
from unittest.mock import patch

import numpy as np

from test_frame import SITE, bay, exchange, fe, geo
from test_frame_spectrum import solve
from test_frame_differences import packet
from analytical_addon import frame_nec as nec, frame_stability


def one_storey():
    parts = bay()
    model = geo.generate(parts)
    model.update(format="lumora-frame/1", input=dict(parts=parts), basis=[1.0, 0.0])
    return fe.solve(model, SITE, rigid=True)


class Eccentric(unittest.TestCase):
    def test_physical_mass_shift_work_and_inverse(self):
        layout = nec.Layout(one_storey())
        e = np.array([0.2])
        r = np.random.default_rng(123)
        a, b = r.standard_normal((2, len(layout.mass), 3))
        shifted = layout.transform(a, 0, e)
        np.testing.assert_allclose(layout.transform(shifted, 0, e, inverse=True), a, atol=1e-12)
        np.testing.assert_allclose(b.T @ shifted, layout.transform(b, 0, e, transpose=True).T @ a)
        spin = layout.xy - layout.centers[0]
        spin = (spin[:, ::-1] * [-1, 1]).reshape(-1, 1)
        np.testing.assert_allclose(layout.transform(spin, 0, e)[::2], spin[::2] - 0.2)
        v = np.zeros_like(spin)
        v[::2] = layout.mass[::2, None]
        shear, _, torque = layout.cuts(layout.transform(v, 0, e, transpose=True))
        self.assertAlmostEqual(torque[0, 0], -shear[0, 0, 0] * 0.2)
        layout_model = one_storey()
        layout_model["input"]["parts"][-1]["hi"][1] = 4.3
        over = nec.Layout(layout_model)
        self.assertTrue(over.overhang)
        self.assertAlmostEqual(over.groups[0]["width"][0], 4.3)

    def test_stability_limits(self):
        for q, f in ((0.099, 1.0), (0.10, 1 / 0.9), (0.2, 1 / 0.8), (0.3, 1 / 0.7), (0.301, None)):
            self.assertEqual(nec.stability(100, q, 100), (q, f))
        self.assertEqual(nec.stability(10, 0.01, 0), (None, None))
        self.assertEqual(nec.torsion([0.012, 0.008], [1, 5])[1], 1.0)
        ratio, ax = nec.torsion([0.014, 0.006], [0.008, 0.002])
        self.assertAlmostEqual(ratio, 1.4)
        self.assertAlmostEqual(ax, (0.008 / 0.006) ** 2)

    def test_mirror_cases_and_gravity(self):
        model = one_storey()
        cases = model["result"]["nec"]["cases"]
        for axis, span in zip("XY", (4.0, 6.0)):
            a, b = [cases[axis + sign]["rows"][0] for sign in "+-"]
            self.assertAlmostEqual(a["e"], 0.05 * span * a["Ax"])
            self.assertAlmostEqual(a["e"], -b["e"])
            self.assertAlmostEqual(a["P"], model["result"]["floors"][0]["dead"] + 2 * 24)
            for method in nec.METHODS:
                self.assertAlmostEqual(a[method]["low"], b[method]["high"], places=8)
                self.assertGreater(a[method]["torque"], 0)
                self.assertAlmostEqual(a[method]["torque"], b[method]["torque"], places=6)

    def test_sign_envelope_before_orthogonal_and_edge_maximum(self):
        layout = nec.Layout(one_storey())
        peaks = {}
        # Artificial maxima at opposite vertices must not become a fictitious 5.
        for key in nec.SIGNS:
            drift = np.zeros(len(layout.mass))
            if key == "X+":
                drift[0] = 3.0
            if key == "Y-":
                drift[-2] = 4.0
            peaks[key] = dict(
                CQC=dict(
                    drift=drift,
                    torque=np.array([3.0 if key[0] == "X" else 4.0]),
                    shear=np.ones((1, 2)),
                    moment=np.ones((1, 2)),
                )
            )
        for orthogonal in (False, True):
            r = nec.combine(layout, peaks, "CQC", orthogonal)[0]
            self.assertAlmostEqual(r["x"]["drift"], 4.0)
            self.assertAlmostEqual(r["torque"], 5.0 if orthogonal else 4.0)

    def test_irregularity_and_sparse_recovery(self):
        model = solve()
        result = model["result"]
        self.assertEqual(result["nec"]["minimum"], 0.85)
        self.assertGreater(max(r["Ax"] for c in result["nec"]["cases"].values() for r in c["rows"]), 1)
        with patch.object(fe, "SPARSE_MASS_NODES", 300):
            dense = solve()["result"]
        for key, c in result["nec"]["cases"].items():
            self.assertGreaterEqual(min(c["coverage"]), 95)
            expected = dense["nec"]["cases"][key]
            np.testing.assert_allclose(c["periods"], expected["periods"], rtol=1e-7)
            for r, ref in zip(c["rows"], expected["rows"]):
                for method in nec.METHODS:
                    for metric, value in r[method].items():
                        np.testing.assert_allclose(value, ref[method][metric], rtol=1e-6, atol=1e-8)

    def test_drift_limit_is_distinct_from_solver_agreement(self):
        model = solve(site=dict(SITE, rx=6, ry=6, systemy="RC"))
        warnings = model["result"]["nec"]["warnings"]
        self.assertTrue(any("piso 3, eje Y" in w and "tabla 7" in w for w in warnings))
        rows = dict(exchange.nec_csv(model))["direcciones.csv"]
        self.assertTrue(any(r[-1] == "Deriva superior al 2 %" for r in rows))
        self.assertTrue(all(r[-2] > 2 for r in rows[1:] if r[-1] == "Deriva superior al 2 %"))

    def test_instability_keeps_first_order_and_invalidates_envelope(self):
        with patch.object(frame_stability, "gravity_above", return_value=np.full((1, 5), 1e9)):
            result = one_storey()["result"]
        self.assertIn("spectrum", result)
        case = result["nec"]["cases"]["Y+"]["rows"][0]["CQC"]
        self.assertGreater(case["firstShear"], 0)
        self.assertIsNone(case["factor"])
        self.assertIsNone(case["high"])
        self.assertIsNone(result["nec"]["combined"]["CQC"]["srss"][0]["x"]["shear"])

    def test_pairwise_external_flexibilities(self):
        m = one_storey()
        modal = m["result"]["modal"]
        # All three positive modes are retained for this rigid one-storey
        # benchmark. Rebuild its flexibility to exercise the CSI packet path.
        phi = np.asarray(modal["shapes"])
        C = (phi.T * (np.asarray(modal["periods"]) / (2 * np.pi)) ** 2) @ phi
        for source, ratio in (("OpenSees", 1.0), ("ETABS", 1.21)):
            data = dict(packet(m, source), modal=modal["spec"], flexibility=(C * ratio).tolist())
            m["comparison"] = exchange.review(m, data)
        a, b, c = m["comparison"]["seismic"]
        self.assertEqual(len([g for g in a["groups"] if g["case"].startswith("NEC ")]), 12)

        def group(pair):
            return next(g for g in pair["groups"] if g["case"] == "NEC CQC · X+")

        self.assertGreater(group(a)["outside"], 0)
        self.assertEqual(group(b)["outside"], 0)
        self.assertGreater(group(c)["outside"], 0)
        missing = exchange.review(m, packet(m, "ETABS"))
        self.assertGreater(group(missing["seismic"][0])["missing"], 0)
        self.assertEqual(len(missing["reports"]), 2)
