"""Mesh convergence gates, physical strip checks and revision-safe exchange."""

import csv
from copy import deepcopy
from io import BytesIO, StringIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from test_frame import part, geo, exchange, SITE
from test_frame_surfaces import surfaces
from analytical_addon import frame_refine as ref


def window(**opts):
    # Gravity-only fixture with deliberately explicit absolute controls.
    wall = part(
        "Ventana",
        geo.WALL,
        2,
        0,
        1,
        4,
        0.2,
        2,
        support="FIXED",
        shell=2,
        openings=[[1.5, 2.5, 0.5, 1.5]],
        shellCover=30,
    )
    return dict(
        parts=[wall],
        site=None,
        assume=True,
        tolerance=0.005,
        rigid=False,
        beam=1,
        column=1,
        basis=[1, 0],
        refinement=dict(dict(steps=5, percent=5, limit=500, force=2, mm=0.01), **opts),
    )


class Refinement(unittest.TestCase):
    def test_stable_window_and_design_trace(self):
        m = ref.solve(ref.generate(window()))
        study = m["result"]["refinement"]
        self.assertEqual(study["pending"], 0)
        self.assertEqual(study["stable"], ["Ventana"])
        self.assertGreaterEqual(len(study["history"]), 3)
        for s in study["history"][-2:]:
            self.assertLessEqual(max(s["error"], s["translation"]), 0.05)
        for z in study["zones"]:
            self.assertGreaterEqual(z["passes"], 2)
            self.assertEqual(len(z["history"]) + 1, len(study["history"]))
            if z["kind"] != "edge":
                continue
            self.assertEqual(len(z["groups"]), 2)
            if z["side"] == "Dintel":
                self.assertIn("18.10.7", z["detail"])
            for g in z["groups"]:
                self.assertEqual(g["axis"], "V" if "Jamba" in z["label"] else "U")
                self.assertGreaterEqual(g["diameter"], 16)
                self.assertGreaterEqual(g["provided"], g["required"])
                self.assertGreaterEqual(g["required"], g["replacement"])
                self.assertGreaterEqual(g["ld"], 300)
                self.assertIn(g["case"], m["result"]["cases"])
        self.assertIn("refZone", exchange.export(m, "html").decode())
        self.assertEqual(json.loads(exchange.export(m, "json"))["result"]["refinement"], study)
        with ZipFile(BytesIO(exchange.export(m, "zip"))) as z:
            for file in ("refuerzo-local.csv", "convergencia.csv"):
                rows = list(csv.reader(StringIO(z.read(file).decode("utf-8-sig"))))
                self.assertTrue(
                    all(len(r) == len(rows[0]) and r[0] == exchange.revision(m) for r in rows[1:])
                )

    def test_one_stable_pass_never_releases_steel(self):
        data = window(steps=2, percent=10)
        with (
            patch.object(ref, "_global", side_effect=[0.11, 0.01]),
            patch.object(ref, "_difference", side_effect=lambda *_: {"error": 0.01}),
            patch.object(ref.steel, "local") as proposal,
        ):
            m = ref.solve(ref.generate(data))
            self.assertTrue(all(z["passes"] == 1 for z in m["result"]["refinement"]["zones"]))
            self.assertEqual(m["result"]["surfaceSteel"], [])
            proposal.assert_not_called()

    def test_cap_preserves_last_solution_and_topology_changes_revision(self):
        m = ref.generate(window(limit=50))
        rev = exchange.revision(m)
        solved = ref.solve(m)
        s = solved["result"]["refinement"]
        self.assertIn("50 nudos", s["reason"])
        self.assertEqual(s["history"][-1]["nodes"], len(solved["nodes"]))
        self.assertFalse(solved["result"]["surfaceSteel"])
        self.assertTrue(all(z["groups"] == [] for z in s["zones"]))
        changed = deepcopy(solved)
        changed["shells"][0]["id"] = "other"
        self.assertNotEqual(exchange.revision(solved), exchange.revision(changed))
        self.assertEqual(rev, exchange.revision(m))

    def test_conforming_refinement_both_wall_axes_and_net_areas(self):
        for axis in (0, 1):
            data = window(steps=2, limit=200, percent=1)
            data.update(parts=surfaces(axis)["input"]["parts"], site=SITE)
            base = ref.generate(data)
            m = ref.solve(base)
            s = m["result"]["refinement"]
            self.assertEqual(len(s["history"]), 2)
            self.assertTrue({n["id"] for n in base["nodes"]} <= {n["id"] for n in m["nodes"]})
            np.testing.assert_allclose(base["result"]["totals"], m["result"]["totals"], atol=1e-7)
            self.assertTrue(s["pending"])
            self.assertTrue(any("entrante" in z["label"] for z in s["zones"]))
            self.assertTrue(any(z["kind"] == "support" for z in s["zones"]))
            self.assertFalse(any(z["side"] == "Antepecho" for z in s["zones"]))
            for z in s["zones"]:
                patch_points = np.array(list(ref.patch(m, z))).reshape(-1, 3, 3)
                area = sum(np.linalg.norm(np.cross(y - x, w - x)) / 2 for x, y, w in patch_points)
                self.assertAlmostEqual(area, z["area"])

    def test_signed_peaks_and_case_identity_even_if_mean_unchanged(self):
        a = np.zeros((3, len(ref.FIELDS), 2))
        a[1, 2, :] = [-10, -20]
        b = a.copy()
        b[1, 2, :] = [-20, -10]
        metric = ref._difference(a, b, ["A", "B"], 0.05, dict(force=0.5, moment=0.05))
        self.assertEqual(metric["metric"], "Mínimo")
        self.assertEqual(metric["field"], "Nuv")
        self.assertAlmostEqual(metric["error"], 0.5)
        m = ref.generate(window())
        ref.frame_solver.solve(m)
        m["shells"][0]["resultants"][0][0] = np.nan
        with self.assertRaisesRegex(ValueError, "no finitos"):
            list(ref._sample(m, ref.regions(m)))

    def test_unaltered_grid_or_shifted_load_is_not_convergence(self):
        with patch.object(ref, "_split", return_value={}):
            m = ref.solve(ref.generate(window()))
        self.assertIn("Sin nuevas", m["result"]["refinement"]["reason"])
        self.assertFalse(m["result"]["surfaceSteel"])
        changed = deepcopy(m)
        changed["result"]["totals"][0] += 1
        with self.assertRaisesRegex(ValueError, "carga"):
            ref._global(m, changed, 0.05, dict(mm=0.001))
