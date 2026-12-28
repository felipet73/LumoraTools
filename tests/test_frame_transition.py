"""End offsets, local junctions and reporting of shell/solid convergence."""

import unittest
from copy import deepcopy

import numpy as np

from test_frame import fe, SITE
from test_frame_bearing import building
from test_frame_coupling import case
from analytical_addon import (
    frame_patch,
    frame_refine as ref,
    frame_solid,
    frame_transition as ft,
    frame_coupling as cp,
)


class Transition(unittest.TestCase):
    def test_crossing_floor_includes_full_beam_even_for_tangent_cut(self):
        wall = dict(kind="IfcWall", size=[2, 0.3, 6])
        floor = dict(kind="IfcBeam", lo=[0, -0.15, 2.5], hi=[10, 0.15, 3])
        outside = dict(kind="IfcBeam", lo=[0, 4, 1], hi=[10, 5, 3])
        z = dict(bounds=[4, 5, 3.3, 4.5], coupledMargins=[1, 1.375, 1.75])
        for margin in z["coupledMargins"]:
            lo, hi = np.array([4.0, -0.9, 3.3]) - 0.3 * margin, np.array([5.0, 0.9, 4.5]) + 0.3 * margin
            ft.protect([wall, floor, outside], wall, z, lo, hi)
            self.assertAlmostEqual(lo[2], 2.2)
            self.assertAlmostEqual(hi[2], 4.5 + 0.3 * margin)

    def test_centroid_offset_and_energy_of_beam_in_two_directions(self):
        data = building()
        m = fe.solve(ref.generate(data), SITE, design=False)
        m["input"] = data
        b = frame_patch.Boundary(m)
        members = {p["axis"]: p for p in m["parts"] if p["kind"] == "IfcBeam"}
        self.assertEqual(set(members), {0, 1})
        for axis, p in members.items():
            size = np.eye(3)[axis] * 0.15
            centre = (np.asarray(p["lo"]) + p["hi"]) / 2
            mid = centre + np.array([0.0, 0.0, 0.2])
            np.testing.assert_allclose(ft.section_offset(p, mid), [0, 0, -0.2])

            def element(x, mode=True):
                return cp._element(m, b, p, [axis], size, x, mode)

            K, f = element(mid)
            k0, f0 = element(centre)
            angle = np.array([0.003, 0.001, -0.005])
            translation = np.array([0.001, -0.002, 0.003])
            rigid = np.hstack(
                [np.r_[translation + np.cross(angle, x), angle] for x in (mid - size / 2, mid + size / 2)]
            )
            np.testing.assert_allclose(K @ rigid, 0, atol=1e-7)
            q = np.arange(12, dtype=float).reshape(2, 6) / 100
            mapped = q.copy()
            mapped[:, :3] += np.cross(mapped[:, 3:], [0.0, 0.0, -0.2])
            self.assertAlmostEqual(
                q.ravel() @ K @ q.ravel(), mapped.ravel() @ k0 @ mapped.ravel(), places=6
            )
            np.testing.assert_allclose(q.ravel() @ f, mapped.ravel() @ f0)
            self.assertLess(k0[2, 2], element(centre, False)[0][2, 2])

    def test_wall_layers_both_axes_equal_volume_and_balance(self):
        for axis in (0, 1):
            m, z = case(axis)
            b = frame_patch.Boundary(m)
            old = frame_solid.step(m, b, z, 1, 2, 12000)[-1]
            z["transition"] = True
            *_, row = frame_solid.step(m, b, z, 1, 2, 12000)
            self.assertNotIn("layersMm", old)
            self.assertEqual(len(row["layersMm"]), 2)
            self.assertTrue(all(0 < x < 20 for x in row["layersMm"]))
            self.assertAlmostEqual(row["volume"], old["volume"], places=8)
            np.testing.assert_allclose(row["loads"], old["loads"], atol=1e-7)
            self.assertLess(row["coupling"]["workKNm"], 1e-6)
            self.assertLess(row["coupling"]["forceKN"], 1e-6)
            self.assertLess(row["coupling"]["momentKNm"], 1e-6)

    def test_three_column_cuts_conserve_load_and_physical_face(self):
        data = building()
        m = fe.solve(ref.generate(data), SITE, design=False)
        m["input"] = data
        b = frame_patch.Boundary(m)
        z = next(z for z in ref.regions(m) if z["label"].endswith("(0, 0)"))
        z.update(transition=True, cutTest=True, coupledMargins=[1, 1.25, 1.5])
        rows = [frame_solid.step(m, b, z, a, 2, 10000)[-1] for a in z["coupledMargins"]]
        self.assertEqual(len(set(tuple(r["hi"]) for r in rows)), 3)
        for r in rows:
            self.assertAlmostEqual(r["interface"]["area"], rows[0]["interface"]["area"])
            np.testing.assert_allclose(r["loads"], rows[0]["loads"], atol=1e-7)
            self.assertLess(r["balance"], 1e-6)
            self.assertLess(r["coupling"]["gapMm"], 1e-9)

    def test_no_partial_or_incomparable_baseline_and_no_change_in_approval(self):
        def side(j):
            return dict(
                history=[dict(divisions=6, interface=dict(jump=j), jumpControl=dict(error=j / 100))]
            )

        detail = dict(
            side(8), passes=0, sensitivity=[{}] * 6, worstCut=dict(error=0.23), cuts=[side(15), side(7)]
        )
        old = dict(
            solid=dict(divisions=6, radiusMm=60, coupled=True),
            zones=[dict(name="x", kind="support", bounds=[1, 2, 4, 5], solid=detail)],
        )
        new = deepcopy(old)
        new["solid"]["transition"] = True
        new["zones"][0]["transition"] = True
        d = new["zones"][0]["solid"]
        d["cuts"][0] = side(5)
        ft.compare(old, new)
        self.assertEqual(d["transition"]["previous"]["jumpKN"], 15)
        self.assertEqual(d["transition"]["current"]["jumpKN"], 8)
        self.assertEqual(d["passes"], 0)
        self.assertNotIn("transition", detail)
        old["solid"]["radiusMm"] = 40
        ft.compare(old, new)
        self.assertNotIn("previous", d["transition"])
        d["cuts"].pop()
        self.assertIsNone(ft.indicators(d, 6))

    def test_only_crossing_bars_blend_towards_gross_elastic_section(self):
        inner = np.array([[-1, -1, -1], [1, 1, 1]])
        outer = 2 * inner
        for axis in range(3):
            for sign in (-1, 1):
                x = sign * np.eye(3)[axis]
                for ratio, expect in ((1.0, 1.0), (1.5, 0.75), (2.0, 0.5)):
                    self.assertAlmostEqual(ft.bending_factor(0.5, axis, ratio * x, inner, outer), expect)
                parallel = 1.5 * x + 1.1 * np.eye(3)[(axis + 1) % 3]
                self.assertEqual(ft.bending_factor(0.5, axis, parallel, inner, outer), 0.5)
                self.assertAlmostEqual(ft.bending_factor(1.0, axis, 1.25 * x, inner, outer), 1.0)
