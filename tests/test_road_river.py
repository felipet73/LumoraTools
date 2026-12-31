import importlib
import unittest
from types import SimpleNamespace

import numpy as np
from test_road_project import project

river = importlib.import_module(project.__package__ + ".road_river")
solver = importlib.import_module(project.__package__ + ".road_inertia")
mesh = importlib.import_module(project.__package__ + ".road_runoff_mesh")


class RiverTests(unittest.TestCase):
    def setUp(self):
        self.r = dict(
            along=5,
            across=6,
            span=6.0,
            piers=0.0,
            beam=0.4,
            tail=0,
            bridge=True,
            width=6.0,
            bend=0,
            depth=0,
            channelN=0.035,
            bankN=0.06,
        )
        self.bed = np.zeros((10, 12))
        self.rough = self.bed + 0.035

    def run_reach(self, flow=6.0, deck=2.0):
        source = [[0, 0, 0, 0, flow * (1 - abs((i + 0.5) / 12 - 1))] for i in range(24)]
        return solver.solve(self.bed, self.rough, 1.0, deck, self.r, source, 3.0)

    def test_dry_and_unobstructed(self):
        dry = self.run_reach(0)
        self.assertFalse(dry["reached"])
        self.assertFalse(dry["wet"])
        self.r["bridge"] = False
        data = self.run_reach()
        self.assertEqual(data["overtopped"], 0)
        self.assertGreater(data["outflow"], 0)
        self.assertAlmostEqual(data["inflow"], 216)
        self.assertAlmostEqual(data["inflow"], data["outflow"] + data["storage"])
        # Symmetry across the channel tests both lateral flux directions.
        cells = {(i, j): d for i, j, z, d in data["wet"]}
        for (i, j), d in cells.items():
            self.assertAlmostEqual(d, cells[i, 11 - j])
        self.assertTrue(all(a[5] >= 0 and a[6] >= 0 for a in data["series"]))

    def test_backwater_and_finite_bypass(self):
        base = self.run_reach()
        self.r["piers"] = 4
        restricted = self.run_reach()
        self.assertGreater(restricted["stage"], base["stage"])
        self.r["tail"] = 0.5
        flood = self.run_reach(12.0, 0.8)
        self.assertGreater(flood["overtopped"], 0)
        self.assertAlmostEqual(flood["inflow"], flood["outflow"] + flood["storage"])
        with self.assertRaises(ValueError):
            self.run_reach(2.0, 0.2)

    def test_oriented_grid_on_survey_and_missing_cells(self):
        grid = SimpleNamespace(
            z={(i, j): 0.1 * i + 0.2 * j for i in range(20) for j in range(20)}, step=1, x=0, y=0
        )
        z, n = river.terrain(grid, [10, 10, 3], [0, 1], self.r)
        self.assertAlmostEqual(z[1, 0] - z[0, 0], 0.2)
        self.assertAlmostEqual(z[0, 1] - z[0, 0], -0.1)
        self.assertAlmostEqual(n[4, 6], 0.035)
        self.assertAlmostEqual(n[4, 0], 0.06)
        with self.assertRaises(ValueError):
            river.terrain(grid, [0, 0, 3], [0, 1], self.r)

    def test_design_envelope_and_local_closure(self):
        events = [
            dict(period=10, design=True, blockage=20, peak=1),
            dict(period=50, design=True, blockage=60, pk=8, peak=2),
            dict(period=50, design=False, blockage=100, pk=9, peak=2),
        ]
        w = dict(
            hydro=dict(
                idf=[dict(period=p, minutes=t, rain=i) for p, i in [(10, 90), (50, 180)] for t in [5, 20]]
            ),
            network=dict(minutes=1, reserve=1, river=dict(cases=events, receivers=[8, 9], roadMinutes=10)),
            blockage=10,
            crossings=[dict(pk=k, duration=10, runoff=1, gutter=False, reverse=False) for k in [8, 9]],
        )
        self.assertEqual(river.design_rain(w, 10, 40), 180)
        self.assertEqual(river.design_rain(w, 10, 210), 210)
        self.assertEqual([river.blockage(w, x) for x in w["crossings"]], [60, 20])
        works = dict(
            network=dict(road=1, channels=[dict(start=0, end=1, side=0, capacity=2, local=1)]),
            culverts=[
                dict(pk=k, outfall=dict(rated=1, downpipe=None), hydrology=dict(area=2)) for k in [8, 9]
            ],
        )
        inlets, series = river.hydrographs(w, works, events[2], 180)
        self.assertEqual(inlets[1]["capacity"], 0)
        self.assertAlmostEqual(inlets[1]["spill"], 30)
        self.assertAlmostEqual(inlets[0]["spill"], 0)
        for total, passed, lost, received, external in series:
            self.assertAlmostEqual(total, passed + lost + received)

    def test_selected_mesh_in_local_frame(self):
        r = dict(
            self.r,
            step=2,
            center=[4, 5, 10],
            axis=[0, 1],
            selected=1,
            cases=[{}, dict(period=25, wet=[[5, 6, 1, 0.25]])],
        )
        deck, water = mesh.river(r)
        self.assertAlmostEqual(deck[-1]["soffit"], 9.6)
        self.assertEqual(water[1][0][0], (4, 5, 1.25))
        self.assertEqual(water[1][0][2], (2, 7, 1.25))
        self.assertEqual(water[-1]["period"], 25)


bridge = importlib.import_module(project.__package__ + ".road_bridge")


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.s = dict(
            sizes=2,
            increment=6,
            maxPiers=2,
            diameter=1,
            maxBay=9,
            deckRate=13500,
            pierCost=26000,
            pool=20,
            d50=12,
            load=0.2,
            porosity=0.38,
            reach=18,
            erodible=0.1,
            degradation=0.2,
            scourLimit=2.35,
        )
        self.r = dict(
            pk=0,
            span=10,
            across=12,
            along=5,
            width=10,
            beam=0.5,
            free=0.6,
            tail=0,
            bridge=True,
            search=self.s,
            piers=1,
            cases=[dict(design=True), dict(design=False)],
        )

    def test_position_projection_and_station_conflicts(self):
        options = list(bridge.layouts(self.r, 2.5, [20]))
        self.assertEqual(len(options), 4)
        self.assertEqual(len(list(bridge.layouts(self.r, 2.5, [7]))), 2)
        for row in options:
            widths = [bridge.aperture(row, (j - 11.5) * 2.5, 2.5) * 2.5 for j in range(24)]
            self.assertAlmostEqual(sum(widths), row["span"] - len(row["offsets"]))
            np.testing.assert_allclose(widths, widths[::-1], atol=1e-12)
        self.assertAlmostEqual(options[-1]["bay"], 14 / 3)
        self.assertEqual(options[-1]["cost"], 268000)

    def test_ranking_design_envelope_not_emergency(self):
        def event(scour):
            return dict(
                sediment=dict(scour=scour, deposit=0),
                stage=1,
                edge=False,
                reached=True,
                overtopped=0,
                spill=0,
            )

        options = list(bridge.layouts(self.r, 2.5, []))
        rows = [
            bridge.score(row, self.r, [event(q), event(20)], 3)
            for row, q in zip(options, [2.4, 2.8, 2.4, 2.25])
        ]
        self.assertTrue(rows[3]["ok"])
        self.assertEqual(min(rows, key=lambda row: bridge.rank(row, 2.35)), rows[3])
        self.assertFalse(bridge.score(options[0], self.r, [event(1), event(0)], 2)["ok"])

    def test_multiple_inlets_donation_and_full_closure(self):
        bed = np.zeros((10, 24))
        inlets = [
            dict(pk=k, blockage=100 if k == 3 else 0, capacity=200, spill=0, supply=[0, 1]) for k in (1, 2, 3)
        ]
        pipes = [dict(diameter=2, count=1, path=[[0, 0, 0.1], [0, 0, 0]], bury=3)] * 3
        x = bridge.Exchange(self.r, bed, 1, pipes, inlets, {k: dict(head=2) for k in (1, 2, 3)})
        h = bed.copy()
        h[0, x.at] = 1
        x.advance(h, 0, 100)
        self.assertGreater(x.reverse, 0)
        self.assertAlmostEqual(x.reverse + h.sum(), 1)
        self.assertAlmostEqual(inlets[0]["held"], inlets[1]["held"])
        self.assertEqual(inlets[2]["held"], 0)
        h.fill(0)
        x.advance(h, 1, 2)
        self.assertGreater(x.forward, 0)
        self.assertEqual(inlets[2]["forward"], 0)
        self.assertAlmostEqual(h.sum(), x.forward)

    def test_scour_solid_and_water_balances(self):
        bed = np.zeros((10, 24))
        layout = next(bridge.layouts(self.r, 1, []))
        flows = [[0.1, 0, 0, 0.1, 10] for _ in range(24)]
        pipe = dict(diameter=1, count=1, path=[[0, 0, 0], [0, 0, -0.2]], bury=1)
        inlet = dict(pk=1, blockage=20, capacity=1, spill=0, supply=[0.1] * 24)
        x = bridge.Exchange(self.r, bed, 1, [pipe], [inlet], {1: dict(head=0.4)})
        res = solver.solve(bed, bed + 0.035, 1, 3, self.r, flows, 3, layout, x)
        m = res["sediment"]
        self.assertGreater(m["local"], 0)
        self.assertLessEqual(m["local"], 3)
        self.assertLessEqual(m["erosion"], 0.1000001)
        self.assertAlmostEqual(m["incoming"] - m["exported"], m["bedChange"] * 9 * 18 * 0.62)
        self.assertAlmostEqual(m["scour"], 0.2 + m["local"] + m["erosion"])
        self.assertGreater(inlet["reverse"], 0)
        self.assertAlmostEqual(
            72 * 10.1, sum(v[5] for v in res["series"]) + inlet["held"] + inlet["spill"] + res["storage"]
        )
        for j, s in enumerate(res["series"]):
            self.assertAlmostEqual(s[3] * 3, s[9] - s[10])
            self.assertAlmostEqual((s[0] - sum(s[1:4])) * 3, s[8] - (res["series"][j - 1][8] if j else 0))


foundation = importlib.import_module(project.__package__ + ".road_foundation")


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.f = {
            "width": 9,
            "lineLoad": 230,
            "horizontal": 0.08,
            "retained": 3,
            "gamma": 19,
            "phi": 30,
            "surcharge": 12,
            "water": 1,
            "stress": 3,
            "bury": 0.5,
            "abutScour": 1.6,
            "skin": 45,
            "tip": 1500,
            "lateral": 180,
            "efficiency": 0.8,
            "bearingDepth": 12,
            "minLength": 6,
            "maxLength": 30,
            "minD": 0.6,
            "maxD": 1.2,
            "density": 2650,
            "absorption": 1,
            "filter": 2.5,
            "maxRock": 1.5,
            "velocityFactor": 1,
            "minApron": 3,
            "concreteRate": 480,
            "pileRate": 320,
            "rockRate": 68,
            "filterRate": 8,
        }
        self.row = dict(span=16, diameter=1, offsets=[-2.8, 2.8], scour=2, cost=268000)

    def test_material_limits_and_velocity(self):
        f = dict(self.f, density=2600, absorption=2, filter=2)
        p = foundation.protection(f, self.row, 3, 1)
        self.assertTrue(p["materialOK"])
        self.assertEqual(p["area"], 16 * (9 + 6))
        self.assertAlmostEqual(p["rock"], p["area"] * p["thickness"])
        for delta in [dict(filter=1.99), dict(density=2599), dict(absorption=2.001)]:
            self.assertFalse(foundation.protection({**f, **delta}, self.row, 3, 1)["materialOK"])
        fast = foundation.protection(f, self.row, 8, 2)
        self.assertFalse(fast["available"])
        self.assertGreater(fast["stone"], p["stone"])

    def test_approach_strips_account_for_blocked_flow_on_one_bank_only(self):
        h = np.ones((10, 12))
        q = np.zeros((11, 12))
        q[2, :3] = 1
        peaks = [0.0, 0.0]
        foundation.approach(h, q, 1, 5, 6, 7, peaks)
        self.assertAlmostEqual(peaks[0], 1 + 2.27 * 2.5**0.43 * (1 / 9.81**0.5) ** 0.61)
        self.assertEqual(peaks[1], 0)
        q.fill(0)
        foundation.approach(h, q, 1, 5, 6, 7, peaks)
        self.assertGreater(peaks[0], 1)

    def test_no_tip_credit_above_bearing_stratum_and_no_capacity_from_scoured_zone(self):
        p = foundation.protection(self.f, self.row, 2, 1)

        def design(f, scour):
            return foundation.support(f, self.row, -1, -8, 0, 0, scour, 650, p)

        base = design(self.f, 2)
        deeper = design(self.f, 5)
        self.assertAlmostEqual(deeper["top"], -5.5)
        self.assertGreater(deeper["moment"], base["moment"])
        self.assertAlmostEqual(deeper["toe"], deeper["top"] - deeper["capDepth"] - deeper["length"])
        bad = design(dict(self.f, bearingDepth=48, maxLength=8), 2)
        self.assertFalse(bad["competent"])
        self.assertGreater(bad["ratio"], 1)
        self.assertAlmostEqual(
            bad["capacity"], self.f["efficiency"] * np.pi * bad["diameter"] * bad["length"] * self.f["skin"]
        )

    def test_no_piers_and_cost_mass_balance(self):
        r = dict(
            foundation=self.f,
            search=dict(degradation=0.2),
            cases=[dict(design=True), dict(design=False)],
            beam=0.5,
            along=5,
            across=12,
        )
        ev = dict(speed=2, maxDepth=1, abutment=[2, 3], sediment=dict(erosion=0.05))
        row = dict(self.row, offsets=[])
        foundation.size(r, row, [ev, dict(ev, speed=25)], np.zeros((10, 24)), 1, 1)
        sub = row["foundation"]
        self.assertEqual([s["scour"] for s in sub["supports"]], [2.25, 3.25])
        self.assertAlmostEqual(sum(s["reaction"] for s in sub["supports"]), 16 * 230)
        self.assertAlmostEqual(row["cost"], 268000 + sub["cost"])
        self.assertEqual(sub["armor"]["velocity"], 2)
        self.assertEqual(sub["metres"], sum(s["count"] * s["length"] for s in sub["supports"]))

    def test_structural_balances_soil_and_cages(self):
        design = importlib.import_module(project.__package__ + ".road_structure")
        steel = importlib.import_module(project.__package__ + ".road_bridge_steel")
        a = {
            "slab": 0.2,
            "girders": 6,
            "web": 0.45,
            "head": 0.95,
            "finish": 2,
            "fc": 35,
            "fy": 420,
            "cover": 40,
            "lanes": 2,
            "front": 35,
            "rear": 145,
            "firstGap": 4.3,
            "rearGap": 4.3,
            "tandem": 110,
            "tandemGap": 1.2,
            "lane": 9.3,
            "impact": 0.33,
            "share": 0.25,
            "deadFactor": 1.25,
            "liveFactor": 1.75,
            "sa": 0.25,
            "corner": 0.55,
            "cracked": 0.45,
            "kh": 18000,
            "kv": 160000,
            "bearing": 60000,
            "drift": 60,
            "differential": 20,
            "stripWidth": 1.8,
        }
        r = dict(
            foundation=self.f,
            structure=a,
            search=dict(degradation=0.2, diameter=1, sizes=1, increment=1),
            span=16,
            cases=[dict(design=True)],
            beam=0.8,
            along=5,
            across=12,
        )
        ev = dict(speed=2, maxDepth=1, abutment=[2, 3], sediment=dict(erosion=0.05))

        def run(**changes):
            row = dict(self.row)
            foundation.size(dict(r, structure={**a, **changes}), row, [ev], np.zeros((10, 24)), 3, 1)
            return row

        row = run()
        x = row["structure"]
        q = x["quake"]
        self.assertAlmostEqual(sum(p["force"] for p in q["nodes"]), q["base"])
        self.assertAlmostEqual(sum(p["dead"] for p in x["actions"]), 16 * x["dead"])
        self.assertTrue(x["settled"])
        for p, l, v in zip(q["nodes"], x["actions"], row["foundation"]["supports"]):
            self.assertLessEqual(p["force"], l["used"] + 1e-6)
            self.assertAlmostEqual(l["dead"] + l["headWeight"] + l["live"], v["reaction"])
            self.assertEqual(l["header"] is None, bool(v["side"]))
        self.assertGreater(run(kh=1000)["structure"]["quake"]["period"], q["period"])
        self.assertFalse(run(drift=1)["structure"]["ok"])
        self.assertGreater(
            run(rear=400)["structure"]["beams"][0]["steel"]["moment"], x["beams"][0]["steel"]["moment"]
        )
        shapes = list(steel.reinforcement(row, 3, 0.8, lambda x, y, z: (x, y, z)))
        self.assertEqual(len(set(v[0] for v in shapes)), len(shapes))
        self.assertEqual(sum(label.startswith("Armado · ") for label, *_ in shapes), 25)
        for label, (verts, faces), edges, info in shapes:
            self.assertTrue(verts and (faces or edges))
            self.assertTrue(all(verts[i] != verts[j] for i, j in edges))
        design.validate(r, lambda *_: None)
        with self.assertRaises(ValueError):
            design.validate(dict(r, beam=0.21), lambda *_: None)

    def test_moving_load_kinks_and_partial_vehicle(self):
        design = importlib.import_module(project.__package__ + ".road_structure")
        self.assertAlmostEqual(design.train_moment(10, [(0, 100)]), 250)
        self.assertAlmostEqual(design.train_moment(5, [(0, 100), (8, 90)]), 125)
        self.assertAlmostEqual(design.train_reaction(5, 5, [(0, 100), (1, 100)]), 180)
        self.assertAlmostEqual(design.train_reaction(0, 3, [(0, 90), (5, 100)]), 100)

    def test_shell_contact_and_refinement(self):
        sh = importlib.import_module(project.__package__ + ".road_contact")
        a = dict(
            fc=35,
            cracked=0.45,
            slab=0.2,
            web=0.45,
            girders=2,
            lanes=1,
            firstGap=6,
            rearGap=6,
            front=100,
            rear=50,
            tandem=10,
            tandemGap=1.2,
            lane=0,
            impact=0,
            deadFactor=1,
            liveFactor=1,
        )
        p = dict(track=1.5, edge=0.75)
        c = {
            "wheelL": 0.25,
            "wheelW": 0.22,
            "dualGap": 0.06,
            "padL": 0.3,
            "padW": 0.32,
            "bedK": 2500000,
            "samples": 4,
            "passes": 3,
            "tol": 0.05,
        }
        s = dict(continuous=1, radius=0, skew=0, panels=4, slope=3, contact=c)

        axis = [-1, 0, 1]
        f = sh.footprint(axis, axis, 0.1, 0.02, c, 0.3)
        self.assertAlmostEqual(sum(f.values()), 1)
        self.assertAlmostEqual(sum(axis[i // 5 // 3] * v for i, v in f.items()), 0.094)
        self.assertAlmostEqual(sum(axis[i // 5 % 3] * v for i, v in f.items()), 0.02)
        self.assertAlmostEqual(sum(sh.footprint(axis, axis, 1.0, 0.0, c, 0).values()), 0.5)
        for simple in (True, False):
            tires = list(sh.tires(c, 0.0, 1.5, simple))
            self.assertEqual(len(tires), 2 if simple else 4)
            self.assertEqual(sum(v for _, v in tires), 1.0)
        r = sh.adaptive(s, a, p, 3, 0.8, 20, [-4.0, 0.0, 4.0])
        self.assertEqual((r["cases"], r["nodes"]), (270, 184))
        self.assertAlmostEqual(sum(x["dead"] for x in r["bearings"]), 160, places=6)
        self.assertEqual(len(r["contact"]["pads"]), 6)
        self.assertFalse(r["contact"]["converged"])
        self.assertEqual(r["contact"]["reason"], 1)
        self.assertEqual([x["nodes"] for x in r["contact"]["levels"]], [36, 65, 102, 184])
        c.update(passes=6)
        s.update(continuous=0, skew=15)
        r = sh.adaptive(s, a, p, 3, 0.8, 20, [-4.0, 0.0, 4.0])
        self.assertEqual((r["cases"], r["nodes"]), (300, 546))
        self.assertLess(r["balance"], 1e-6)
        self.assertEqual(len(r["contact"]["pads"]), 8)
        self.assertEqual(r["contact"]["reason"], 2)
        # Keep all comparisons at identical vehicle locations. A stiff pad can
        # lose part of its surface even when its minimum mean pressure is positive.
        c.update(samples=2, passes=2, sweeps=2, bedK=25000000)
        s.update(skew=12, radius=75, continuous=1)
        partial = sh.adaptive(s, a, p, 3, 0.8, 20, [-4, 0, 4])
        m = partial["contact"]
        d = m["nonlinear"]
        self.assertAlmostEqual(partial["plate"], 2.05448262, places=6)
        self.assertAlmostEqual(max(d["loss"]), 0.125)
        self.assertEqual([z["cases"] for z in d["steps"]], [150, 270, 510])
        self.assertLess(partial["balance"], 1e-6)
        self.assertFalse(m["compression"])
        self.assertTrue(all(pad[3] > 0 for pad in m["pads"]))
        self.assertFalse(m["converged"])
        self.assertGreater(d["steps"][-1]["iterations"], 0)
        m["nonlinear"]["loss"].clear()
        detached = sh.adaptive(s, a, p, 3, 0.8, 3, [-4, 0, 4])
        self.assertAlmostEqual(max(detached["contact"]["nonlinear"]["loss"]), 1)
        self.assertLess(detached["balance"], 1e-6)
        self.assertEqual(len(sh.adaptive(s, a, p, 3, 0.8, 20, [-4, 0, 4])["contact"]["nonlinear"]["loss"]), 6)
        # A null excitation is stationary from the first mesh, still needs two checks.
        c.update(local=17)
        graded = sh.adaptive(s, a, p, 3, 0.8, 20, [-4, 0, 4])
        mesh = graded["contact"]["local"]
        self.assertEqual((graded["nodes"], graded["elements"], mesh["final"]["masters"]), (84, 60, 67))
        self.assertEqual([len(v) for v in mesh["splits"]], [5, 7])
        self.assertLess(mesh["final"]["equilibrium"], 1e-7)
        self.assertLess(graded["balance"], 1e-7)
        self.assertAlmostEqual(graded["plate"], 1.70903293, places=6)
        self.assertAlmostEqual(mesh["final"]["joints"][0][0], 0.54358658, places=6)
        self.assertAlmostEqual(mesh["final"]["joints"][3][1], 0.49692607, places=6)
        self.assertAlmostEqual(max(graded["contact"]["nonlinear"]["loss"]), 0.125)
        self.assertFalse(graded["contact"]["converged"])
        split = sh.adaptive(dict(s, continuous=0), a, p, 3, 0.8, 20, [-4, 0, 4])
        self.assertEqual(split["nodes"], 90)
        self.assertAlmostEqual(split["plate"], 1.79148344, places=6)
        self.assertAlmostEqual(sum(x["dead"] for x in split["bearings"]), 160, places=6)
        self.assertNotIn("cuts", mesh["final"])
        c["cut"] = 0.6
        for continuous, nodes, plate in [(1, 83, 1.32475251), (0, 90, 1.50916092)]:
            physical = sh.adaptive(dict(s, continuous=continuous), a, p, 3, 0.8, 20, [-4, 0, 4])
            detail = physical["contact"]["local"]
            cuts = detail["final"]["cuts"]
            self.assertEqual(
                (physical["nodes"], len(cuts["rows"]), cuts["width"], cuts["length"]), (nodes, 20, 0.45, 0.6)
            )
            self.assertAlmostEqual(physical["plate"], plate, places=6)
            self.assertLess(detail["final"]["equilibrium"], 1e-7)
            self.assertLess(physical["balance"], 1e-7)
            self.assertAlmostEqual(sum(x["dead"] for x in physical["bearings"]), 160, places=6)
            gauges = np.array(cuts["rows"])
            for step in detail["history"]:
                np.testing.assert_allclose(np.array(step["cuts"]["rows"])[:, :3], gauges[:, :3])
            self.assertEqual((gauges[9, 1], gauges[10, 0], gauges[-1, 1]), (0, 0, 4))
            u = gauges[:, 2] / 75
            np.testing.assert_allclose(
                (gauges[:, 1] - gauges[:, 0]) * np.hypot(1 - u, u * np.tan(np.radians(12))), 0.6
            )
            if continuous:
                np.testing.assert_allclose(
                    gauges[0, 3:],
                    [
                        0,
                        1.0251331,
                        25.446976,
                        0.14306214,
                        32.2743354,
                        0.15750247,
                        0.13444181,
                        0.28442483,
                        20.5074387,
                        0.48025861,
                    ],
                    atol=1e-6,
                )
        c["order"] = 2
        for continuous, nodes, plate in [(1, 285, 2.11363937), (0, 298, 2.41655761)]:
            physical = sh.adaptive(dict(s, continuous=continuous), a, p, 3, 0.8, 20, [-4, 0, 4])
            detail = physical["contact"]["local"]
            cuts = detail["final"]["cuts"]
            self.assertEqual(
                (physical["nodes"], np.shape(cuts["rows"]), np.shape(cuts["gauss"])),
                (nodes, (20, 16), (2, 6)),
            )
            self.assertAlmostEqual(physical["plate"], plate, places=6)
            self.assertLess(detail["final"]["equilibrium"], 1e-7)
            self.assertLess(physical["balance"], 1e-7)
            self.assertAlmostEqual(sum(x["dead"] for x in physical["bearings"]), 160, places=6)
            for step in detail["history"]:
                np.testing.assert_allclose(np.array(step["cuts"]["rows"])[:, :3], gauges[:, :3])
            if continuous:
                np.testing.assert_allclose(
                    cuts["gauss"][0], [3, 0.05, 0.70158089, 0.67764809, 0.67104675, 0.83712094], atol=1e-6
                )
                np.testing.assert_allclose(
                    cuts["rows"][0][13:], [0.23332956, 0.04708111, 0.07153854], atol=1e-6
                )
        c["focus"] = 2
        for continuity, nodes, cases in [(1, 513, 1110), (0, 646, 1140)]:
            solution = sh.adaptive(dict(s, continuous=continuity), a, p, 3, 0.8, 20, [-4, 0, 4])
            self.assertEqual((solution["nodes"], solution["cases"]), (nodes, cases))
            report = solution["contact"]
            detail = report["local"]
            directed = detail["target"]
            self.assertEqual(directed["base"], 2)
            self.assertEqual(len(directed["picks"]), 3)
            self.assertEqual(directed["picks"][0], directed["hot"][0])
            self.assertTrue(all(i >= 10 for group in directed["hot"] for i in group))
            self.assertLess(detail["final"]["equilibrium"], 1e-7)
            self.assertFalse(report["converged"])
            steps = report["nonlinear"]["steps"]
            self.assertEqual([step["samples"] for step in steps], [2, 4, 8, 12, 18])
            for initial, final in zip(steps[-2]["stations"], steps[-1]["stations"]):
                self.assertEqual(len(set(final)), 19)
                self.assertTrue(set(initial).issubset(final))
            steel = importlib.import_module(project.__package__ + ".road_bridge_steel")
            guides = list(
                steel.contact_guides(
                    dict(shell=solution, structure=dict(slabDepth=0.2)), 0, 0.8, lambda x, y, z: (x, y, z), s
                )
            )
            self.assertEqual(sum(tag.startswith("MEF · Eje móvil") for tag, *_ in guides), 20)
        del c["focus"]
        del c["order"]
        a.update(front=0, rear=0, tandem=0)
        self.assertTrue(sh.adaptive(s, a, p, 3, 0.8, 0, [-2, 2])["contact"]["converged"])
        del c["cut"]
        self.assertTrue(sh.adaptive(s, a, p, 3, 0.8, 0, [-2, 2])["contact"]["converged"])
        del c["local"]
        r = sh.adaptive(s, a, p, 3, 0.8, 0, [-2.0, 2.0])
        self.assertEqual(len(r["contact"]["levels"]), 3)
        self.assertTrue(r["contact"]["converged"])
        self.assertEqual(r["contact"]["nonlinear"]["coupled"], [0.0, 0.0])

    def test_sparse_deck_reuses_factor_and_projects_hanging_loads(self):
        sh = importlib.import_module(project.__package__ + ".road_contact")
        rng = np.random.default_rng(99)
        A = rng.normal(size=(175, 175))
        A = A.T @ A + np.eye(175)
        K = sh.local.Sparse(175, [0, 1])
        K.add(list(range(175)), A)
        for n in (5, 2):
            F = rng.normal(size=(175, n))
            U = K.solve(F)
            np.testing.assert_allclose(U[:2], 0)
            np.testing.assert_allclose(A[2:] @ U, F[2:], atol=1e-10)
        cells = [(0, 0, 64), (64, 0, 32), (64, 32, 32), (96, 0, 32), (96, 32, 32)]
        mesh = sh.local.Mesh(cells, [-1, 0, 1], [-1, 1], dict(skew=0, radius=0))
        self.assertEqual(mesh.count, len(mesh.xy) + 1)
        f = mesh.wheel(0.04, 0.02, dict(wheelL=0.25, wheelW=0.22), 0, sh.footprint)
        self.assertAlmostEqual(sum(f.values()), 1.0)
        np.testing.assert_allclose(sum(v * mesh.xy[k // 5] for k, v in f.items()), [0.04, 0.02], atol=1e-11)

        for x in [-1, 0, 0.22, 1]:
            weights = sh.local.section.trace(mesh.boxes, x, 0.2, 0.9, 1)
            self.assertAlmostEqual(sum(weights.values()), 1.0)
            np.testing.assert_allclose(sum(v * mesh.xy[i] for i, v in weights.items()), [x, 0.2], atol=1e-11)

        mesh = sh.local.Mesh(cells, [-1, 0, 1], [-1, 1], dict(skew=0, radius=0, contact={"order": 2}))
        self.assertEqual(mesh.count, len(mesh.xy) + 2)
        f = mesh.wheel(0.04, 0.02, dict(wheelL=0.25, wheelW=0.22), 0.3, sh.footprint)
        self.assertAlmostEqual(sum(f.values()), 1.0)
        np.testing.assert_allclose(sum(v * mesh.xy[k // 5] for k, v in f.items()), [0.034, 0.02], atol=1e-11)
        self.assertAlmostEqual(
            sum(v * mesh.xy[k // 5][0] ** 2 for k, v in f.items()),
            0.034**2 + (0.25**2 + 0.3**2 * 0.22**2) / 12,
        )
        weights = sh.local.section.trace(mesh.boxes, 0.2, 0.2, 0.9, 1)
        self.assertAlmostEqual(sum(v * mesh.xy[i][1] ** 2 for i, v in weights.items()), 0.2**2 + 0.9**2 / 12)

    def test_quadratic_patch_rigid_modes_twist_and_clipped_gauss_integral(self):
        q = importlib.import_module(project.__package__ + ".road_quadratic")
        xy = np.array([(i, j / 2) for i in range(3) for j in range(3)])
        patch = q.region((0, 2), (0, 1), 0, 0.5, 0.5, 1, 0, 0.5)
        k, r = q.panel(xy, 30000, 0.2, [patch])
        rigid = np.array([[1 - y, x, 3 + x - 2 * y, 1, -2] for x, y in xy]).ravel()
        np.testing.assert_allclose(k @ rigid, 0, atol=1e-8)
        np.testing.assert_allclose(k, k.T, atol=1e-9)
        self.assertEqual(np.linalg.matrix_rank(k), 39)
        twist = np.array([[0, 0, x * y, y, x] for x, y in xy]).ravel()
        np.testing.assert_allclose(r[2::6] @ twist, 30000 * 0.008 / 12 / 1.2)
        extension = np.array([[x * x, 0, 0, 0, 0] for x, y in xy]).ravel()
        self.assertAlmostEqual(r[57] @ extension, 30000 * 0.2 * 0.5 / 0.96)
        with self.assertRaises(ValueError):
            q.panel(xy[::-1].copy() * [1, -1], 30000, 0.2, [])

    def test_directed_axles_keep_stations_and_cuts_receive_first_pass(self):
        q = importlib.import_module(project.__package__ + ".road_target")
        lines = [[0, 1, 2, 3], [3, 4, 5, 6]]
        self.assertEqual(q.insert(lines, [[2], [0]], {0}, 1, True, 1), [[0, 1, 1.5, 2, 3], [3, 3.5, 4, 5, 6]])
        cells = [(0, 0, 64), (64, 0, 64)]
        cuts = dict(width=1, rows=[[0, 1, 0.5], [1, 2, 0.5]])
        refined, picks = q.refine(cells, [0, 1, 2], [0, 1], cuts, {0: 0.9, 1: 0.1}, 1, {0})
        self.assertEqual(picks, [1])
        self.assertIn(cells[0], refined)
        self.assertNotIn(cells[1], refined)

    def test_nested_patch_keeps_gauge_geometry_and_shared_leaf_loads(self):
        sh = importlib.import_module(project.__package__ + ".road_contact")
        t = sh.target
        xs, ys = [0, 1, 2], [0, 1]
        cells = [(0, 0, 64), (64, 0, 64)]
        cuts = dict(width=0.45, rows=[[0, 0.6, 0.5], [0.35, 0.95, 0.5]])
        new, active = t.patch(cells, xs, ys, cuts, [1, 0])
        self.assertEqual(active, [0, 1])
        self.assertEqual(len(new), 5)
        self.assertEqual(new[-1], cells[1])
        for _ in range(5):
            new, active = t.patch(new, xs, ys, cuts, [0])
            self.assertEqual(active, [0])
            self.assertEqual(sum(d*d for _, _, d in new), 2 * 64**2)
        self.assertEqual(t.patch(new, xs, ys, cuts, [0]), (None, []))
        self.assertEqual(min(d for _, _, d in new), 1)
        spec = dict(skew=0, radius=0, contact=dict(order=2, submodel=1))
        patch = sh.local.Mesh(new, xs, ys, spec)
        self.assertLess(len(patch.xy), patch.count)
        load = patch.wheel(0.16, 0.5, dict(wheelL=0.23, wheelW=0.26), 0, sh.footprint)
        self.assertAlmostEqual(sum(load.values()), 1)
        np.testing.assert_allclose(
            sum(v * patch.xy[i // 5] for i, v in load.items()), [0.16, 0.5], atol=1e-10
        )

    def test_submodel_equilibrium_reuses_factors_across_batches(self):
        sh = importlib.import_module(project.__package__ + ".road_contact")
        K = sh.local.Sparse(10, [])
        K.elements = []
        # Stiff web in parallel with two soft bearing springs.
        k = np.eye(10)
        k[2, 2] = k[7, 7] = 1e10
        k[2, 7] = k[7, 2] = -1e10
        K.add(list(range(10)), k)
        for i in (2, 7):
            K.add([i], np.array([[2.0]]))
        F = np.zeros((10, 515))
        F[7] = np.linspace(2, 40, F.shape[1])
        total = F[7].copy()
        U = K.solve_loads(F)
        np.testing.assert_allclose(2 * (U[2] + U[7]), total, rtol=1e-10)
        self.assertTrue(K.ready)

    def test_quadratic_span_guards_are_independent(self):
        sh = importlib.import_module(project.__package__ + ".road_contact")
        before = [[100.0]] * 46 + [[1.0]] * 10
        for field, group in enumerate((0, 2, 12, 12, 12, 12, 0, 2, 12, 12)):
            after = before.copy()
            after[46 + field] = [0.8]
            result = sh.changes(before, after)
            self.assertAlmostEqual(result[group], 0.2)
            self.assertAlmostEqual(sum(result), 0.2)

    def test_fixed_cut_integrates_signed_cases_and_detects_independent_changes(self):
        sh = importlib.import_module(project.__package__ + ".road_contact")
        sec = sh.local.section
        # Partial segment overlaps integrate the same linear moment after subdivision.
        for stops in [[0, 2], [0, 0.6, 0.7, 1.4, 2]]:
            total = 0
            for x, z in zip(stops, stops[1:]):
                w, t = sec.moment_weight(x, z, 0.5, 1.25)
                total += w * (2 + 3 * (x + t * (z - x)))
            self.assertAlmostEqual(total, 2 + 3 * 0.875)
        for index, group in [(16, 2), (21, 2), (22, 12), (23, 0), (24, 0), (25, 12)]:
            before = [[1.0]] * 26
            after = before.copy()
            after[index] = [0.5]
            self.assertEqual(sh.changes(before, after)[group], 0.5)

    def test_shell_patch_and_continuity(self):
        sh = importlib.import_module(project.__package__ + ".road_shell")
        xy = np.array([[0.0, 0.0], [3.0, 0.0], [3.5, 2.0], [0.5, 2.0]])
        k, b = sh.panel(xy, 30000, 0.2)
        rigid = np.array([[1 - y, x, 3 + x - 2 * y, 1, -2] for x, y in xy]).ravel()
        np.testing.assert_allclose(k @ rigid, 0, atol=1e-9)
        np.testing.assert_allclose(k, k.T, atol=1e-10)
        patch = np.array([[x, -0.2 * y, 0, 0, 0] for x, y in xy]).ravel()
        np.testing.assert_allclose(b @ patch, [0, 0, 0, 6000, 0, 0], atol=1e-9)
        a = dict(
            fc=35,
            cracked=0.45,
            slab=0.2,
            web=0.45,
            girders=2,
            lanes=1,
            firstGap=6,
            rearGap=6,
            front=100,
            rear=50,
            tandem=10,
            tandemGap=1.2,
            lane=0,
            impact=0,
            deadFactor=1,
            liveFactor=1,
        )
        p = dict(track=1.5, edge=0.75)
        spec = {
            "continuous": 1,
            "radius": 75,
            "skew": 12,
            "panels": 4,
            "pierSteps": 1,
            "pierStep": 0.1,
            "slabStep": 0.02,
            "seatStep": 0.1,
            "trucks": 100,
            "years": 50,
            "growth": 0.01,
            "stress": 150,
            "cycles": 2000000,
            "slope": 3,
        }

        def solve(**kwargs):
            return sh.solve({**spec, **kwargs}, a, p, 3, 0.8, 20, [-4.0, 0.0, 4.0])

        y = solve()
        self.assertLess(y["balance"], 1e-7)
        self.assertAlmostEqual(sum(x["dead"] for x in y["bearings"]), 160)
        self.assertEqual(y["elements"], 24)
        self.assertGreater(y["bearings"][1]["dead"], solve(continuous=0)["bearings"][1]["dead"])
        self.assertGreater(y["girders"][0]["negative"], solve(continuous=0)["girders"][0]["negative"])
        self.assertNotAlmostEqual(y["plate"], solve(skew=0, radius=0)["plate"])
        steel = dict(count=5, area=3000)
        sh.fatigue(spec, a, 0.8, y, [dict(steel=steel)] * 2, steel)
        peak = y["damage"]
        self.assertGreater(peak, 0)
        sh.fatigue(dict(spec, trucks=200), a, 0.8, y, [dict(steel=steel)] * 2, steel)
        self.assertAlmostEqual(peak * 2, y["damage"])
        bridge = importlib.import_module(project.__package__ + ".road_bridge")
        search = dict(diameter=1, sizes=1, increment=1, maxPiers=1, maxBay=9, deckRate=100, pierCost=200)
        rows = list(bridge.layouts(dict(search=search, shell=spec, pk=0, span=8, across=10), 1, []))
        self.assertEqual(len(rows), 3)
        self.assertAlmostEqual(rows[-1]["cost"], 1042)
        self.assertLess(rows[-1]["bay"], rows[1]["bay"])

    def test_grillage_closed_form_symmetric_axle_and_eccentricity(self):
        g = importlib.import_module(project.__package__ + ".road_grillage")
        a = {
            "slab": 0.2,
            "girders": 2,
            "web": 0.45,
            "head": 0.95,
            "finish": 2,
            "fc": 35,
            "fy": 420,
            "cover": 40,
            "lanes": 1,
            "front": 100,
            "rear": 50,
            "firstGap": 6,
            "rearGap": 6,
            "tandem": 10,
            "tandemGap": 1.2,
            "lane": 0,
            "impact": 0,
            "share": 0.25,
            "deadFactor": 1,
            "liveFactor": 1,
            "sa": 0.25,
            "corner": 0.55,
            "cracked": 0.45,
            "kh": 18000,
            "kv": 160000,
            "bearing": 60000,
            "drift": 60,
            "differential": 20,
            "stripWidth": 1.8,
        }
        p = {
            "panels": 6,
            "tolerance": 0.12,
            "track": 1.5,
            "edge": 0.75,
            "eccentric": 0.05,
            "damping": 0.05,
            "target": 0.9,
            "modes": 12,
            "steps": 4,
            "increment": 0.05,
        }
        x = g.solve(a, p, 3, 0.8, 0, 4, 8)
        self.assertAlmostEqual(x["moment"], 50, places=7)
        self.assertAlmostEqual(x["torque"], 0, places=7)
        ei = 4700 * np.sqrt(a["fc"]) * 1000 * a["cracked"] * a["web"] * 0.6**3 / 12
        self.assertAlmostEqual(x["deflection"], 1000 * 50 * 4**3 / (48 * ei), places=7)
        p["edge"] = 0.2
        y = g.solve(a, p, 3, 0.8, 0, 4, 8)
        self.assertGreater(y["torque"], 1)
        for shift in (0.95, 1.5, 2.05):
            wheel, _ = g.transverse(a, p, 3, shift)
            self.assertAlmostEqual(sum(wheel[::3]), 1)
            self.assertAlmostEqual(0.75 * wheel[0] + 2.25 * wheel[3] + sum(wheel[2::3]), shift)

    def test_spatial_modal_mass_and_resize(self):
        m = importlib.import_module(project.__package__ + ".road_modal")
        self.assertAlmostEqual(m.combine(np.array([2.0, 2.0]), 0.05, np.array([[4.0], [-1.0]]))[0], 3.0)
        g = importlib.import_module(project.__package__ + ".road_grillage")
        a = {
            "slab": 0.2,
            "girders": 6,
            "web": 0.35,
            "head": 0.75,
            "finish": 2,
            "fc": 35,
            "fy": 420,
            "cover": 40,
            "lanes": 2,
            "front": 35,
            "rear": 145,
            "firstGap": 4.3,
            "rearGap": 4.3,
            "tandem": 110,
            "tandemGap": 1.2,
            "lane": 9.3,
            "impact": 0.33,
            "share": 0.25,
            "deadFactor": 1.25,
            "liveFactor": 1.75,
            "sa": 0.25,
            "corner": 0.55,
            "cracked": 0.45,
            "kh": 18000,
            "kv": 160000,
            "bearing": 60000,
            "drift": 60,
            "differential": 20,
            "stripWidth": 1.8,
        }
        p = {
            "panels": 4,
            "tolerance": 0.12,
            "track": 1.8,
            "edge": 0.65,
            "eccentric": 0.05,
            "damping": 0.05,
            "target": 0.9,
            "modes": 12,
            "steps": 4,
            "increment": 0.05,
        }
        r = dict(
            foundation=self.f,
            structure=a,
            spatial=p,
            search=dict(degradation=0.2),
            cases=[dict(design=True)],
            beam=0.8,
            along=5,
            across=12,
        )
        g.validate(r, lambda *_: None)
        with self.assertRaises(ValueError):
            g.validate(dict(r, spatial={**p, "edge": 3}), lambda *_: None)
        ev = dict(speed=2, maxDepth=1, abutment=[2, 3], sediment=dict(erosion=0.05))

        def run(**changes):
            row = dict(self.row)
            foundation.size(dict(r, spatial={**p, **changes}), row, [ev], np.zeros((10, 24)), 3, 1)
            return row

        y = run()
        v = y["spatial"]
        q = v["spectrum"]
        self.assertAlmostEqual(q["massX"], 1)
        self.assertAlmostEqual(q["massY"], 1)
        self.assertGreater(q["baseX"], 0)
        self.assertGreater(q["baseY"], 0)
        self.assertGreater(len(v["history"]), 1)
        self.assertEqual(v["history"][v["selected"]]["web"], y["structure"]["web"])
        self.assertAlmostEqual(y["cost"], self.row["cost"] + y["foundation"]["cost"] + v["extra"])
        self.assertEqual(a["web"], 0.35)
        for node, action in zip(q["nodes"], y["structure"]["actions"]):
            self.assertLessEqual(node["force"], action["used"] + 1e-6)
        r["shell"] = {
            "continuous": 1,
            "radius": 75,
            "skew": 12,
            "panels": 4,
            "pierSteps": 1,
            "pierStep": 0.1,
            "slabStep": 0.02,
            "seatStep": 0.1,
            "trucks": 50000,
            "years": 50,
            "growth": 0.01,
            "stress": 20,
            "cycles": 2000000,
            "slope": 3,
        }
        tight = run(steps=2)
        self.assertFalse(tight["shell"]["ok"])
        self.assertFalse(tight["structure"]["ok"])
        self.assertGreater(tight["spatial"]["history"][1]["slab"], a["slab"])
        self.assertEqual(a["web"], 0.35)
        # The computed report only contains responses. The geometry comes from the proposal inputs.
        bodies = importlib.import_module(project.__package__ + ".road_bodies")
        report = dict(
            bridge=True,
            along=5,
            across=12,
            span=16,
            beam=0.8,
            step=1,
            center=[0, 0, 3],
            axis=[1, 0],
            bed=[0.0] * 240,
            cases=[dict(wet=[])],
            selected=0,
            search=dict(winner=0, rows=[tight]),
        )
        net = dict(channels=[], height=0.5, bottom=1, river=report, flood=dict(origin=(0, 0), wet=[]))
        works = dict(culverts=[], treatments=[], network=net)
        parts = {name: shape for name, shape, _, _ in bodies.geometry({}, works, None, shell=r["shell"])}
        self.assertEqual(len([k for k in parts if k.startswith("MEF · Lámina")]), 3)
        deck = parts["Sección de puente 2D"][0]
        self.assertEqual(len(deck), 52)
        self.assertGreater(abs(deck[0][1] - deck[1][1]), 0.5)
        self.assertGreater(abs(deck[24][0] - (deck[0][0] + deck[-4][0]) / 2), 0.1)
        self.assertNotIn("shell", report)
        # Exercise the entire drawing generator, including the girders after each Q9 mesh.
        solver = importlib.import_module(project.__package__ + ".road_shell")
        spec = dict(
            r["shell"],
            panels=2,
            contact=dict(
                order=2,
                cut=0.6,
                local=5,
                samples=2,
                passes=2,
                sweeps=2,
                tol=0.05,
                wheelL=0.25,
                wheelW=0.22,
                dualGap=0.06,
                padL=0.3,
                padW=0.32,
                bedK=2500000,
            ),
        )
        deckInputs = dict(a, web=tight["structure"]["web"], slab=tight["structure"]["slabDepth"])
        half = tight["span"] / 2
        tight["shell"].update(
            solver.solve(
                spec,
                deckInputs,
                p,
                tight["foundation"]["width"],
                0.8,
                tight["structure"]["dead"],
                [-half, *tight["offsets"], half],
            )
        )
        # Supply a continuous end study and exhaust the generator. The girder bar
        # axes are drawn after the shell metadata has been read for each span.
        detail = dict(stress=20, damage=0.08, years=100)
        peaks = [[1, 2, 20, d] for d in (0.08, 0.07, 0.06)]
        tight["shell"]["review"] = dict(
            strength=[dict(ratio=0.7, flexure=0.7, shear=0.2)] * 4,
            supports=[dict(stem=0.5)] * 4,
            peak=0.7,
            stable=True,
            within=True,
            steps=[dict(cases=20, details=[detail] * 4)],
            ends=dict(
                section=dict(ea=3000000, ei=100000, gj=50000, offset=0.4),
                steps=[dict(change=0.01, nodes=800, peaks=peaks)],
                stable=False,
                limited=True,
            ),
        )
        drawing = list(bodies.geometry({}, works, None, shell=spec))
        panels = [
            (shape, edges, props) for tag, shape, edges, props in drawing if tag.startswith("MEF · Lámina")
        ]
        self.assertEqual(len(panels), 3)
        for (vertices, _), edges, props in panels:
            self.assertEqual(props["shellOrder"], 2)
            self.assertEqual(props["beamEI_kNm2"], 100000)
            self.assertEqual(props["centroidOffset_m"], 0.4)
            self.assertEqual((props["leftEndDamage"], props["rightEndDamage"]), (0.07, 0.06))
            self.assertTrue(props["endLimit"])
            self.assertGreater(props["peakTwistKNmPerM"], 0)
            self.assertEqual(len(vertices), len({v for edge in edges for v in edge}))
        self.assertEqual(
            sum(tag.startswith("MEF · Corte") and props["gaussPoints"] == 9 for tag, _, _, props in drawing),
            90,
        )
        del r["shell"]
        z = run(modes=1)
        self.assertFalse(z["spatial"]["massOK"])
        self.assertFalse(z["structure"]["ok"])
        self.assertFalse(run(steps=0, tolerance=0.005)["spatial"]["meshOK"])
