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
