import importlib
import unittest

from test_road_project import project

life = importlib.import_module(project.__package__ + ".road_endurance")
contact = importlib.import_module(project.__package__ + ".road_contact")


class BridgeLifeTests(unittest.TestCase):
    def test_constant_growth_and_missing_bars(self):
        s = dict(
            trucks=100,
            growth=0,
            cycles=365000,
            slope=3,
            stress=125,
            review=dict(factor=1, events=1, limit=100),
        )

        def run(area=1000):
            return life.endurance(s, 730000, 50, 0, 0.5, area)

        self.assertEqual((run()["damage"], run()["years"], run()["rangeRatio"]), (2, 10, 1.25))
        s["growth"] = 0.05
        self.assertAlmostEqual(run()["years"], 8 + (10 - sum(1.05**i for i in range(8))) / 1.05**8)
        s["review"]["events"] = 2
        self.assertEqual(run()["damage"], 4)
        s["review"]["factor"] = 0.5
        self.assertEqual(run()["damage"], 0.5)
        self.assertGreater(run(0)["damage"], 1)
        self.assertEqual(life.endurance(s, 730000, 0, 0, 0.5, 1000)["years"], 120)
        with self.assertRaises(ValueError):
            life.validate(s, lambda *_: None)

    def test_one_lane_single_truck_no_tandem_or_lane_load(self):
        a = dict(
            slab=0.2,
            web=0.45,
            fc=35,
            cracked=0.45,
            girders=2,
            lanes=1,
            front=100,
            rear=50,
            firstGap=6,
            rearGap=6,
            tandem=10,
            tandemGap=1.2,
            lane=0,
            impact=0,
            liveFactor=1,
            deadFactor=1,
        )
        p = dict(track=1.5, edge=0.75)
        c = dict(
            wheelL=0.25,
            wheelW=0.22,
            dualGap=0.06,
            padL=0.3,
            padW=0.32,
            bedK=2500000,
            samples=2,
            passes=2,
            sweeps=2,
            tol=0.05,
        )
        s = dict(
            continuous=1,
            radius=0,
            skew=0,
            panels=3,
            slope=3,
            contact=c,
            years=50,
            trucks=100,
            growth=0,
            cycles=2e6,
            stress=150,
            review=dict(factor=1, events=1, limit=120, gap=9.144, dynamic=0.15),
        )
        report = contact.adaptive(s, a, p, 3, 0.8, 100, [-4, 0, 4])
        report.update(traffic=1825000, punching=[0.4] * 3)
        bars = dict(moment=6, mr=10, shear=1, vr=5, axial=0, pn=1, ratio=0.6, area=1000, ok=True)
        model = dict(
            slab=bars,
            web=0.45,
            slabDepth=0.2,
            beams=[dict(steel=bars)] * 2,
            dead=100,
            actions=[dict(steel=bars, header=None)] * 3,
            ok=True,
        )

        def test(data):
            return life.verify(s, data, p, 3, 0.8, model, report, [dict(ratio=1.2)] * 3)

        first = test(a)
        second = test(dict(a, tandem=500, lanes=2, lane=30, impact=0.5, rearGap=8))
        self.assertEqual(first, second)
        self.assertEqual(first["peak"], 1.2)
        self.assertFalse(first["within"])
        self.assertEqual(first["steps"][-1]["cases"] * 5, report["cases"] * 3)
        self.assertLess(first["steps"][-1]["balance"], 1e-5)
        self.assertNotEqual(first["steps"], test(dict(a, rear=100))["steps"])
        self.assertNotIn("_fatigue", s)
        self.assertEqual(a["rearGap"], 6)
        s["review"]["transfer"] = 1
        c.update(order=2, cut=0.6, local=10)
        for s["continuous"] in [0, 1]:
            report = contact.adaptive(s, a, p, 3, 0.8, 100, [-4, 0, 4])
            report.update(traffic=1825000, punching=[0.4] * 3)
            s["review"].update(ends=3, transverse=1, faceEnd=5 if s["continuous"] else 4)
            audit = test(a)
            compare = audit["transfer"]
            end = audit["ends"]
            face = end["transverse"]
            self.assertEqual(
                [z["divisions"] for z in face["steps"]], [3, 4, 5] if s["continuous"] else [2, 3, 4]
            )
            self.assertFalse(face["limited"])
            s["review"].update(wheel=1, faceEnd=6)
            nested = test(a)["ends"]["transverse"]["steps"]
            s["review"].pop("wheel")
            self.assertEqual([x["divisions"] for x in nested], [4, 5, 6])
            for k in ("peaks", "pressure"):
                import numpy as np

                np.testing.assert_allclose(
                    nested[0][k],
                    next(x for x in face["steps"] if x["divisions"] == 4)[k],
                    rtol=1e-7,
                    atol=1e-7,
                )
            self.assertTrue(all(x["balance"] < 1e-5 and x["cases"] == nested[0]["cases"] for x in nested))
            self.assertLess(nested[1]["nodes"], nested[2]["nodes"])
            for item in face["steps"]:
                self.assertLess(item["balance"], 1e-5)
                self.assertEqual(item["cases"], end["steps"][-1]["cases"])
                self.assertEqual(len(item["pressure"]), 6 if s["continuous"] else 8)
                for x, y, l, h, lo, hi, delta in item["pressure"]:
                    self.assertAlmostEqual(abs(y), 0.75)
                    self.assertLessEqual(lo, l + 1e-6)
                    self.assertLessEqual(h, hi + 1e-6)
                    self.assertGreaterEqual(delta + 1e-6, h - l)
                    self.assertLessEqual(delta, hi - lo + 1e-6)
            self.assertAlmostEqual(end["section"]["offset"], 0.4)
            self.assertAlmostEqual(end["section"]["ei"] / end["section"]["ea"], 0.03)
            self.assertEqual(len(end["steps"]), 3)
            self.assertEqual(len(end["steps"][-1]["peaks"]), 3 if s["continuous"] else 6)
            self.assertGreater(end["steps"][-1]["nodes"], end["steps"][0]["nodes"])
            for z in end["steps"]:
                self.assertLess(z["balance"], 1e-5)
                self.assertEqual(z["cases"], audit["steps"][-1]["cases"])
                for flex, twist, stress, damage in z["peaks"]:
                    self.assertAlmostEqual(
                        life.endurance(s, 1825000, flex + twist, 0, 0.2, 1000)["damage"], damage
                    )
            self.assertEqual([len(compare[k]) for k in ("prior", "cuts", "vehicle")], [20] * 3)
            self.assertLess(report["balance"], 1e-5)
            for row, raw in zip(compare["cuts"], report["contact"]["local"]["final"]["cuts"]["rows"]):
                self.assertEqual(row[:5], [*raw[:3], raw[6], raw[14]])
                self.assertAlmostEqual(row[8], life.endurance(s, 1825000, row[7], 0, 0.2, 1000)["damage"])


class IndependentBridgeTests(unittest.TestCase):
    def test_pressure_integration_and_traffic_families(self):
        from scripts.bridge_opensees import loads
        import numpy as np

        d = dict(
            width=4,
            depth=0.8,
            web=0.3,
            slab=0.2,
            structure=dict(
                front=35,
                rear=145,
                tandem=110,
                tandemGap=1.2,
                firstGap=4.3,
                rearGap=4.3,
                lane=9.3,
                lanes=1,
                impact=0.33,
                finish=2,
                girders=2,
            ),
            shell=dict(
                skew=12,
                contact=dict(wheelL=0.25, wheelW=0.22, dualGap=0.06),
                review=dict(dynamic=0.15, gap=9.144),
            ),
            spatial=dict(edge=0.65, track=1.8),
        )
        xs = np.linspace(-16, 16, 17)
        ys = np.linspace(-2, 2, 9)
        fatigue = loads(d, xs, ys, [1, 3, 5, 7], [0], True)
        self.assertEqual(fatigue.shape, (153, 22))
        self.assertTrue(np.allclose(fatigue[:, 1:4], 0))
        np.testing.assert_allclose(fatigue[:, 4:].sum(axis=0), 325 * 1.15)
        design = loads(d, xs, ys, [1, 3, 5, 7], [0], False)
        self.assertEqual(design.shape, (153, 34))
        np.testing.assert_allclose(design[:, 1:4].sum(axis=0), 32 * 9.3)
        np.testing.assert_allclose(design[:, 4:10].sum(axis=0), 325 * 1.33)
        np.testing.assert_allclose(design[:, 10:14].sum(axis=0), 220 * 1.33)

    def test_pad_transfer_preserves_work_of_translation_and_roll(self):
        import numpy as np
        from scripts.bridge_opensees import pad_rule, replace_pads

        sec = importlib.import_module(project.__package__ + ".road_sections")
        for w in (0.22, 0.6):
            b = 0.4
            # Two touching elements, one pad bridging the interface.
            boxes = [
                ([0.0, 1.0], [j, j + 0.5], list(range(i * 9, i * 9 + 9)), np.eye(9))
                for i, j in enumerate([-0.5, 0])
            ]
            pts = list(sec.face_springs(boxes, 0.5, 0, 0.3, w, b))
            y = np.tile([-0.5, -0.25, 0.0], 3).tolist() + np.tile([0.0, 0.25, 0.5], 3).tolist()
            dy = np.array([N @ [y[id // 5] for id in ids] for ids, N, _ in pts])
            A = np.array([a for _, _, a in pts])
            self.assertAlmostEqual(sum(A), 0.3 * w)
            self.assertAlmostEqual(A @ dy, 0)
            self.assertAlmostEqual(A @ dy**2, 0.3 * w**3 / 12)
            cfg = dict(padL=0.3, padW=w, bedK=300.0)
            N = pad_rule(cfg, b)
            np.testing.assert_allclose(N.sum(axis=1), 1.0)
            self.assertAlmostEqual(np.mean((N @ np.tile([-b / 4, b / 4], 3)) ** 2), w * w / 12)
            k = 300 * 0.3 * w
            H = np.eye(6) / (2 + k / 6)
            f = np.eye(6)
            fixed, R = replace_pads(H, np.arange(6), cfg, b, [f])
            truth = np.linalg.inv(np.eye(6) * 2 + k * N.T @ N / len(N))
            np.testing.assert_allclose(H @ fixed[0], truth, atol=1e-12)
            np.testing.assert_allclose(R, k * N @ truth / len(N), atol=1e-12)

    def test_gauss_cut_interpolation_preserves_bilinear_fields(self):
        from scripts.bridge_opensees import cut_weights
        import numpy as np

        d = dict(
            width=4,
            web=0.55,
            structure=dict(girders=2),
            shell=dict(radius=0, skew=0, contact=dict(cut=0.7)),
        )
        xs, ys = [-4, -2.5, -0.1, 1.3, 4], [-2, -1.1, 0.6, 2]
        boxes, W, B = cut_weights(d, [-4, 0, 4], xs, ys)

        def func(x, y):
            return x * y + 3 * x - y

        g = 1 / np.sqrt(3)
        v = [
            func((x + z + i * (z - x)) / 2, (y + w + j * (w - y)) / 2)
            for x, z in zip(xs, xs[1:])
            for y, w in zip(ys, ys[1:])
            for i, j in ((-g, -g), (g, -g), (g, g), (-g, g))
        ]
        np.testing.assert_allclose(W @ v, [func((l + r) / 2, y) for l, r, y in boxes], atol=1e-12)
        np.testing.assert_allclose(B.sum(axis=1), 1)

    def test_opensees_gauss_refresh_on_reversed_symmetric_deck(self):
        from importlib.util import find_spec

        if not find_spec("openseespy"):
            self.skipTest("Requires a local OpenSeesPy installation")
        from scripts.bridge_opensees import independent
        import numpy as np

        d = dict(
            width=3,
            span=8,
            offsets=[0],
            samples=4,
            stations=[],
            areas=[1400, 2400, 2400],
            slab=0.2,
            web=0.45,
            depth=0.8,
            structure=dict(
                fc=35,
                cracked=0.45,
                girders=2,
                lanes=1,
                firstGap=4.3,
                rearGap=4.3,
                front=35,
                rear=145,
                tandem=110,
                tandemGap=1.2,
                finish=2,
                lane=9.3,
                impact=0.33,
                deadFactor=1.25,
                liveFactor=1.75,
            ),
            spatial=dict(track=1.5, edge=0.75),
            shell=dict(
                skew=0,
                radius=0,
                slope=3,
                cycles=2e6,
                stress=150,
                years=50,
                trucks=100,
                growth=0.01,
                contact=dict(
                    cut=0.6,
                    bedK=2500000,
                    padL=0.3,
                    padW=0.32,
                    wheelL=0.25,
                    wheelW=0.22,
                    dualGap=0.06,
                    order=2,
                ),
                review=dict(gap=9.144, dynamic=0.15, events=1, factor=1, transfer=1),
            ),
        )
        for continuous in (0, 1):
            d["shell"]["continuous"] = continuous
            result = independent(d, 4, 2)
            cuts = np.array(result["cuts"])[:, 3:]
            self.assertGreater(cuts[:, 5].max(), 0)
            self.assertEqual(result["cases"], [270, 162] if continuous else [300, 180])
            self.assertLess(result["balance"], 1e-5)
            np.testing.assert_allclose(cuts, cuts[::-1], atol=1e-8)

        if find_spec("scipy"):
            d["shell"].update(panels=3)
            d["shell"]["review"].update(ends=3)
            for mode in (0, 1):
                d["shell"]["continuous"] = mode
                live = independent(d, 2, 2, faces=bool(mode))
                self.assertLess(live["balance"], 1e-5)
                self.assertEqual(len(live["endPeaks"]), 3 if mode else 6)
                self.assertAlmostEqual(live["range"][0], sum(live["endPeaks"][0]), 6)
                np.testing.assert_allclose(live["endPeaks"][1], live["endPeaks"][-1], rtol=1e-5)

            d["shell"]["review"]["transverse"] = 1
            for mode in (0, 1):
                d["shell"]["continuous"] = mode
                live = independent(d, 2, 2)
                self.assertEqual(len(live["pressure"]), 6 if mode else 8)
                np.testing.assert_allclose(
                    np.array(live["pressure"])[:, 2:], np.array(live["pressure"])[::-1, 2:], rtol=1e-6
                )

    def test_common_face_quadrature(self):
        import numpy as np
        from scripts.bridge_opensees import interface_rows, end_grid

        mod = importlib.import_module(project.__package__ + ".road_ends")
        d = dict(
            width=4,
            web=0.4,
            structure=dict(girders=2),
            shell=dict(panels=3, review=dict(ends=3, transverse=1), contact=dict(padL=0.3)),
        )
        for k in range(2, 9):
            x, y, centers = end_grid(d, [-2, 2], k)
            y9 = mod.face_grid([-2, -1, 1, 2], 0.4, k)
            np.testing.assert_allclose(y[::2], y9)
            np.testing.assert_allclose(y[1::2], np.convolve(y9, [0.5, 0.5], mode="valid"))
            for center in centers:
                avg, slope = interface_rows(y, center, 0.4)
                w = 1 + 3 * (y - center) + 7 * (y - center) ** 2
                self.assertAlmostEqual(avg @ w, 1 + 7 * 0.4**2 / 12)
                self.assertAlmostEqual(slope @ w, 3)

    def test_projected_section_and_footprint(self):
        import numpy as np
        from scripts.bridge_opensees import beam_terms, foot_rows

        end = importlib.import_module(project.__package__ + ".road_ends")
        for depth, slab, width in [(0.8, 0.2, 0.45), (0.6, 0.25, 0.6), (1.8, 0.35, 0.4)]:
            d = dict(depth=depth, slab=slab, web=width, structure=dict(fc=32, cracked=0.42))
            actual = beam_terms(d)
            reference = end.section(32, 0.42, depth, slab, width)
            for key in reference:
                self.assertAlmostEqual(actual[key], reference[key], 7)
            y = np.array([-1.0, -0.2, 0.1, 0.14, 0.5, 1.0])
            mean, roll = foot_rows(y, 0.1, width)
            self.assertAlmostEqual(mean @ (4 + 2 * y), 4.2)
            self.assertAlmostEqual(roll @ (4 + 2 * y), 2.0)
            self.assertAlmostEqual(roll.sum(), 0.0)

    def test_external_refinement_requires_two_stable_increments_and_keeps_limits(self):
        from unittest.mock import patch
        from scripts import bridge_opensees as solver
        from contextlib import redirect_stdout
        from io import StringIO

        d = {"shell": {"contact": {"tol": 0.05}}}

        def grid(value):
            cells = [{}, {"value": 2}]
            return dict(
                loss=False,
                details=[dict(damage=value)],
                cuts=[[0, 1, 0, 1, 1, 1, 1, 1, 1]],
                strengthCells=cells,
                fatigueCells=cells,
            )

        with patch.object(
            solver, "independent", side_effect=[grid(0.3), grid(0.2), grid(0.2), grid(0.2)]
        ) as run, redirect_stdout(StringIO()):
            self.assertEqual(solver.refine_cuts(d, 10, 6, True)[-1], 10)
            self.assertEqual([k.args[-1] for k in run.call_args_list], [4, 6, 8, 10])
        with patch.object(
            solver, "independent", side_effect=[grid(0.3), grid(0.2), solver.GridLimit()]
        ), redirect_stdout(StringIO()):
            self.assertEqual(solver.refine_cuts(d, 10, 8, True)[-1], 8)
        with patch.object(solver, "independent", side_effect=solver.GridLimit()), self.assertRaises(
            solver.GridLimit
        ):
            solver.refine_cuts(d, 10, 8, True)
