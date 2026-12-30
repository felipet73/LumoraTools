"""Spatial CQC, concrete checks and drift correction on complete solved models."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

from test_frame_spectrum import building, SITE
import test_steel_resize as frames
from analytical_addon import (
    frame_design as design,
    frame_stability as stability,
    frame_drift as drift,
    frame_exchange,
    steel_capacity,
    steel_checks,
    steel_resize as resize,
    steel_topology,
    wall_checks,
    wall_design,
)


def tower():
    data = dict(
        parts=building(),
        tolerance=0.01,
        assume=True,
        ignored=[],
        basis=[1, 0],
        site=dict(SITE, rx=6, ry=6, systemy="RC"),
        beam=0.5,
        column=0.8,
        rigid=False,
        spectralDesign=True,
        modalTarget=95,
    )
    return resize.solve(data, "lumora-frame/1")


class Design(unittest.TestCase):
    def test_moment_covariance_at_any_station(self):
        rng = np.random.default_rng(7)
        forces = rng.normal(size=(4, 6, 4))
        rho = np.full((4, 4), 0.26) + np.eye(4) * 0.74
        data = dict(coeff=design.coefficients(forces, rho).tolist())
        for x in [0, 0.125, 1.6, 4.5]:
            at = forces.copy()
            at[:, 4] += x * forces[:, 2]
            at[:, 5] -= x * forces[:, 1]
            v = np.einsum("ijk,kl,ijl->ij", at, rho, at)
            expected = np.sqrt(np.maximum(v[0], v[1]) + np.maximum(v[2], v[3]))
            np.testing.assert_allclose(design.amplitude(data, x), expected, atol=1e-12)
        # A moment which changes sign has zero demand at the inflection point.
        forces[:, 4] = -2 * forces[:, 2]
        data = dict(coeff=design.coefficients(forces, rho).tolist())
        self.assertAlmostEqual(design.amplitude(data, 2)[4], 0, places=6)

    def setUp(self):
        f = frames.IterativeSearch()
        f.setUp()
        self.model = resize.solve(dict(f.model["input"], spectralDesign=True), "frame")
        self.cages = f.cages

    def test_static_immutable_and_spectral_bounds_in_concrete_design(self):
        m = self.model
        original = deepcopy(m)
        copy = stability.design_model(m, stability.stories(m))
        b = copy["bars"][0]
        x = b["length"] / 3
        f = steel_capacity.section(b, x)
        cases = copy["result"]["cases"]
        for group in ("5", "7"):
            rows = [f @ v for k, v in cases.items() if k.startswith(group + " CQC")]
            self.assertEqual(len(rows), 8)
            center = f[:, :5] @ cases[group + " EX+"][:5]
            e = design.amplitude(b["spectral"], x)
            np.testing.assert_allclose(np.min(rows, axis=0), center - e, atol=1e-9)
            np.testing.assert_allclose(np.max(rows, axis=0), center + e, atol=1e-9)
        report = steel_checks.audit(m, self.cages)
        self.assertTrue(any("CQC" in r["detail"] and "Caras" in r["detail"] for r in report["rows"]))
        self.assertTrue(any("interior Inferior" in r["item"] for r in report["rows"]))
        self.assertTrue(any("CQC" in r["detail"] and "biaxial" in r["item"] for r in report["rows"]))
        self.assertEqual(m, original)
        self.assertTrue(all(len(v) == 9 for v in m["result"]["cases"].values()))
        self.assertEqual(len(dict(frame_exchange.nec_csv(m))["envolventes.csv"]), 1 + 3 * len(m["bars"]))
        updated, new, stats = resize.size(m, self.cages, rounds=1)
        self.assertLess(stats["after"]["outside"], stats["before"]["outside"])
        self.assertEqual(stats["after"], steel_checks.audit(updated, new)["summary"])
        self.assertEqual(m, original)

    def test_solid_wall_recomputed_and_modal_jump(self):
        m = self.model
        w = next(row for row in steel_topology.catalog(m, {"C00"}) if row["brief"]["kind"] == "wall")
        u, c, _, names = steel_topology.evaluate(m, self.cages, w)
        solved, rebuilt, report, _ = wall_design.design(u, c, 150)
        self.assertGreater(solved["result"]["nec"]["design"]["walls"], 0)
        self.assertIn(names[0], rebuilt)
        copy = stability.design_model(solved, stability.stories(solved))
        host = next(p for p in copy["parts"] if p["name"] == names[0])
        q = wall_checks.demands(copy, host)
        self.assertTrue(any("CQC" in label for label in q["loads"]))
        bar = next(b for b in copy["bars"] if b["name"] == names[0])
        bar["spectral"]["jump"] = [3e4, 4e4]
        amended = wall_checks.demands(copy, host)
        self.assertGreaterEqual(amended["transfers"][0]["force"], 50000 - 1e-6)
        self.assertIn("CQC", amended["transfers"][0]["case"])

    def test_incomplete_model_does_not_approve_gravity_only(self):
        with patch.object(design, "recover", side_effect=ValueError("estabilidad pendiente")):
            m = resize.solve(self.model["input"], "frame")
        self.assertIn("combined", m["result"]["nec"])
        self.assertTrue(steel_checks.audit(m, self.cages)["summary"]["spectralPending"])
        with self.assertRaises(ValueError):
            resize.size(m, self.cages)
        with self.assertRaises(ValueError):
            resize.finish(drift.correct(m, self.cages))


class Drift(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = tower()

    def test_full_reanalysis_with_no_rebar_and_bounded_growth(self):
        m = self.m
        original = deepcopy(m)
        updated, _, stats = resize.finish(drift.correct(m, {}, rounds=3, max_growth=150))
        self.assertGreater(stats["before"]["maxSpectralDrift"], 0.02)
        self.assertLessEqual(stats["after"]["maxSpectralDrift"], 0.02)
        self.assertEqual(stats["after"]["spectralOutside"], 0)
        self.assertGreater(stats["after"]["missing"], 0)
        self.assertNotEqual(m["result"]["modal"]["periods"], updated["result"]["modal"]["periods"])
        self.assertNotEqual(m["result"]["totals"], updated["result"]["totals"])
        self.assertNotEqual(m["result"]["memberSpectrum"], updated["result"]["memberSpectrum"])
        rebuilt = resize.solve(updated["input"], m["format"])
        self.assertEqual(stats["after"], steel_checks.audit(rebuilt, {})["summary"])
        self.assertEqual(m, original)

    def test_fixed_host_selection_and_limit_do_not_hide_failures(self):
        for kwargs in [dict(max_growth=0), dict(selection={"C0-0"}, fixed={"C0-0": "IFC"})]:
            updated, _, stats = resize.finish(drift.correct(self.m, {}, **kwargs))
            self.assertEqual(stats["attempts"], 0)
            self.assertEqual(stats["changed"], [])
            self.assertTrue(stats["unresolved"])
            self.assertGreater(stats["after"]["spectralOutside"], 0)
            self.assertIs(updated, self.m)
