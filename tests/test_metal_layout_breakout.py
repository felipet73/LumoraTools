"""Synthetic studies only. No transfer of geotechnical or seismic approval."""

import json
from copy import deepcopy
import unittest
import numpy as np

from test_metal_layout import irregular, BRACED
from test_metal_lateral import demo
from analytical_addon import (
    metal_layout as solver,
    metal_layout_breakout as detail,
    metal_layout_search as search,
    metal_layout_clash as clash,
)


class ReinforcedTransfer(unittest.TestCase):
    def test_concurrent_transfer_and_separate_capacity_envelopes(self):
        r = self.result
        a = r["seismic"]
        self.assertGreater(a["mechanisms"], 0)
        self.assertGreater(a["cases"], a["mechanisms"])
        self.assertEqual(a["case"], r["graph"]["case"])
        self.assertGreater(a["design"]["minimumKN"], 0)
        self.assertIsNone(a["design"]["ratio"])
        self.assertTrue(a["design"]["missing"])
        self.assertEqual(a["service"]["peakKN"], 0)
        N = np.array(a["capPileKN"])
        for t in a["supports"].values():
            self.assertEqual(t["tests"], 64)
            self.assertLess(t["residualKN"], 1e-5)
            self.assertEqual(len(t["incrementalReactionsKN"]), len(N))
            N += np.add(t["headPileKN"], t["jointPileKN"])
        np.testing.assert_allclose(N, np.array(a["reactionsKN"])[:, 2], atol=1e-6)
        self.assertLess(a["residualKN"], 1e-5)
        self.assertEqual(len(a["pileHeads"]), len(N))
        self.assertGreater(a["peak"], 1)
        proof = a["proof"]
        self.assertEqual(proof["nodes"]["pending"], 69)
        self.assertEqual(proof["cyclicPending"], 4)
        self.assertTrue(proof["geotech"]["issues"])
        self.assertFalse(proof["attached"])
        for name, item in proof["supports"].items():
            self.assertAlmostEqual(item["cycle"]["peakKN"], r["supports"][name]["transfer"]["rodKN"])
            self.assertEqual(len(item["nodes"]), 16)
        self.assertTrue(any(v.get("inner") for v in a["starters"].values()))

    def test_fit_requires_full_recalculation_and_preserves_site(self):
        r = self.result
        for bad in (
            [{"fit": "BOTH", "pileT": 999}],
            [{"fit": "X"}] * 2,
            [{"fit": "Z"}],
            [{"fit": []}],
            {},
        ):
            self.assertRaises(
                ValueError, search.optimize, self.bars, self.o, self.layout, r, fit=True, steps=bad
            )
        self.assertRaises(ValueError, search.optimize, self.bars, self.o, self.layout, self.initial, fit=True)
        before = deepcopy(self.layout)
        batch = search.optimize(self.bars, self.o, self.layout, r, fit=True, steps=[{"fit": "BOTH"}])
        both = next(v for v in batch["options"] if v["fit"] == "BOTH")
        self.assertEqual(both["source"], "IA")
        self.assertEqual(before, self.layout)
        self.assertEqual(dict(both["layout"], cap=before["cap"]), before)
        self.assertEqual(both["summary"]["punchFailed"], 0)
        self.assertGreater(both["summary"]["minLiftKN"], 0)
        self.assertEqual(both["summary"]["clashes"], 0)
        self.assertFalse(both["previewOnly"])
        for choice in batch["options"]:
            if choice["summary"]["punchFailed"]:
                self.assertTrue(choice["previewOnly"])

    @classmethod
    def setUpClass(cls):
        cls.bars = demo()
        cls.o = dict(BRACED, momentWeb=False, anchorMode="AUTO")
        g = irregular(cls.bars, cls.o)
        g["supports"]["1"].update(size=[1550, 1100], offset=[140, -85])
        first = solver.calculate(cls.bars, cls.o, g)
        g.update(
            pileDiameter=1050,
            piles=search.move_piles(g["piles"], first["ref"], cls.o["pileD"], "ALIGN", 0),
        )
        search.transfer_candidate(g, first, cls.o, "PERIMETER", 12, "BALANCED")
        cls.before = deepcopy(g)
        cls.initial = solver.calculate(cls.bars, cls.o, g, reinforce=True)
        cls.step = dict(
            move="KEEP",
            shiftPct=0,
            diameterPct=100,
            transfer=dict(route="CAP", pattern="PERIMETER", count=12, goal="BALANCED"),
        )
        cls.batch = search.optimize(
            cls.bars, cls.o, g, cls.initial, steps=[cls.step], hardware=True, routes=True
        )
        cls.option = next(x for x in cls.batch["options"] if x["source"] == "IA")
        cls.layout = cls.option["layout"]
        cls.result = solver.calculate(cls.bars, cls.o, cls.layout, reinforce=True)

    def test_only_authorized_routes_and_dimensions(self):
        check = search.validate_steps
        self.assertRaises(ValueError, check, [self.step], True)
        self.assertRaises(ValueError, check, [self.step], False, True)
        for invalid in (dict(route="APPROVE"), dict(head=115), dict(penetration=450), dict(route=True)):
            self.assertRaises(
                ValueError,
                check,
                [dict(self.step, transfer={**self.step["transfer"], **invalid})],
                True,
                True,
            )
        for invalid in (
            dict(head=0),
            dict(mode="CAGE"),
            dict(penetration=True),
            dict(penetration=1400),
            dict(fc=80),
        ):
            layout = dict(self.layout, breakout={**self.layout["breakout"], **invalid})
            self.assertRaises(ValueError, solver.validate, layout, self.initial["ref"], self.o)
        self.assertRaises(
            ValueError, solver.validate, dict(self.layout, pairedPins=False), self.initial["ref"], self.o
        )

    def test_direct_transfer_preserves_six_resultants(self):
        # Non-centred anchor group, signed reactions, torsion and uplift.
        bolts = np.array([[200, -170], [300, 240], [-110, 25]])
        load = np.array([[[12, 34, 500], [20, 10, 0], [-7, -3, 400]]], float)
        F = np.array([[300, -600, -1200, 6000, 1300, 950]], float)
        H = self.layout["depth"] + 225
        J, xyz, head = detail.split(F, bolts, load, self.layout, 225)
        np.testing.assert_allclose(-J[:, :3] + head.sum(1), -F[:, :3])
        np.testing.assert_allclose(-J[:, 3:] + np.cross(xyz - [0, 0, H], head).sum(1), -F[:, 3:])
        r = self.result
        self.assertLess(r["metrics"]["residualKN"], 1e-5)
        for row in r["supports"].values():
            self.assertEqual(row["checks"][detail.CAP_CONE], row["transfer"]["capReference"])
            self.assertGreater(row["transfer"]["capReference"]["ratio"], 1)
        self.assertIsNone(detail.overlapping(self.layout, r["ref"]))
        self.assertIsNotNone(detail.overlapping(self.layout, {name: dict(xy=[0, 0]) for name in r["ref"]}))
        z = (self.layout["cap"][4] - self.layout["breakout"]["penetration"]) / 1000
        self.assertEqual(sum(abs(pt[2] - z) < 1e-6 for pt in r["graph"]["nodes"]), r["metrics"]["anchors"])
        # Only changing the load path may not change the pile reactions.
        old = dict(self.layout)
        del old["breakout"]
        direct = solver.calculate(self.bars, self.o, old)
        self.assertEqual(direct["piles"], r["piles"])
        self.assertNotEqual(direct["graph"]["transferMM2"], r["graph"]["transferMM2"])

    def test_replay_and_detail(self):
        r = self.result
        json.dumps([r, self.batch], allow_nan=False)
        self.assertEqual(self.initial["layout"], self.before)
        self.assertEqual(search.summarize(r), self.option["summary"])
        self.assertEqual({s["transfer"]["route"] for s in self.batch["options"]}, set(detail.ROUTES))
        self.assertEqual(self.option["summary"]["clashes"], 0)
        self.assertTrue(self.option["previewOnly"])
        self.assertGreater(self.option["summary"]["punchFailed"], 0)
        self.assertTrue(any(a["previewOnly"] for a in self.batch["options"]))
        self.assertEqual(self.option["summary"]["concretePending"], 4)
        self.assertEqual(r["steel"]["status"], "REVISAR")
        self.assertIsNone(r["metrics"]["pilePeak"])
        self.assertTrue(r["metrics"]["uplift"])
        self.assertGreaterEqual(r["steel"]["summary"]["failed"], 8)
        self.assertTrue(
            all("Hormigón · interacción y borde" in row["checks"] for row in r["supports"].values())
        )
        self.assertEqual(len(r["steel"]["breakout"]), 4)
        for name, d in r["steel"]["breakout"].items():
            self.assertGreater(d["active"], 0)
            self.assertGreater(d["joint"], 0)
            self.assertGreater(d["shear"], 0)
            self.assertGreater(d["head"], 0)
            self.assertEqual(d["exceeded"], 0)
            local = [b for b in r["steel"]["bars"] if b["owner"] == name]
            self.assertEqual(len([b for b in local if b.get("capTie")]), d["tieLevels"])
            self.assertEqual(sum(b["kind"] == "PIN" for b in local), 24)
            for b in local:
                if b["kind"] == "PIN":
                    self.assertGreaterEqual(
                        -b["points"][0][2] - self.layout["breakout"]["penetration"] - self.layout["diameter"],
                        b["developmentMM"] - 1e-6,
                    )
        bolts, _ = clash.obstacles(r)
        self.assertEqual(bolts[1]["db"], self.layout["breakout"]["head"])
        self.assertEqual(bolts[0]["points"][0][2], -self.layout["breakout"]["penetration"])
        self.assertGreater(sum(b.get("capTie", False) for b in r["steel"]["bars"]), 0)

    def test_force_reservations(self):
        demand = detail.layer_demand(
            np.array([[[200.0, -400.0], [-200.0, 150.0]]]), np.array([[[70.0, -65.0]]])
        )
        self.assertEqual(demand[0], 1085)
        self.assertRaises(
            ValueError, detail.rings, {"keys": [[0, 0, 150, 150, 50]]}, 1250, 60, 25, 14, demand, 420
        )

    def test_direct_head_cages_keep_reference_checks_and_project_gates(self):
        from analytical_addon import metal_node_cage as cages

        g = search.fit_cap(self.result, "Y")
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        names = list(reversed(r["ref"]))
        combo = ["LIGHT", "DENSE", "RESERVE", "LIGHT"]

        def solve(steps, order=names):
            return search.optimize(self.bars, self.o, g, r, nodes=True, steps=steps, order=order)

        for bad in [[], [1] * 4, ["unknown"] * 4, ["LIGHT"] * 3]:
            self.assertRaises(ValueError, solve, [dict(cages=bad)])
        steps = [dict(cages=combo)]
        self.assertRaises(ValueError, solve, steps, [names[0]] * 4)
        self.assertRaises(ValueError, solve, [dict(cages=combo, approved=True)])
        self.assertRaises(ValueError, solve, steps * 2)
        batch = solve(steps)
        json.dumps(batch, allow_nan=False)
        self.assertEqual(len(batch["options"]), 4, batch["reasons"])
        ai = next(x for x in batch["options"] if x["source"] == "IA")
        self.assertEqual(ai["layout"]["nodeCages"], dict(zip(names, combo)))
        self.assertNotIn("nodeCages", g)
        for x in batch["options"]:
            self.assertFalse(x["previewOnly"])
            self.assertEqual(x["summary"]["clashes"], 0)
            a = x["summary"]["nodes"]
            self.assertEqual(a["reference"], 12)
            self.assertEqual(a["legs"], 192)
            self.assertFalse(a["blocked"])
        self.assertLess(
            batch["options"][-1]["summary"]["nodes"]["pileDC"],
            batch["options"][0]["summary"]["nodes"]["pileDC"],
        )
        calc = solver.calculate(self.bars, self.o, ai["layout"], reinforce=True)
        for band in calc["steel"]["route"]["nodePiles"]:
            self.assertEqual(band["mode"], ai["layout"]["nodeCages"][band["nearest"]])
        json.dumps(calc, allow_nan=False)
        self.assertFalse(calc["seismic"]["proof"]["attached"])
        self.assertEqual(calc["seismic"]["proof"]["cyclicPending"], 4)
        plan = calc["steel"]["bars"]
        self.assertEqual({b.get("nodeBand") for b in plan if b.get("nodeBand")}, {"CORE", "SPLIT", "PILE"})
        q = calc["steel"]["supports"][names[0]]["nodeCage"]
        self.assertAlmostEqual(q["splitKN"], q["groupKN"] / 4)
        self.assertGreater(q["inner"]["reserve"], 0)
        self.assertTrue(all(row["groupCutMM"] >= row["cutMM"] - 1e-7 for row in q["pins"]))
        pin = next(b for b in plan if b["kind"] == "PIN" and b["owner"] == names[0])
        pin["developmentMM"] = 1e5
        F = np.zeros((1, 12, 3))
        checks = cages.audit_pins(calc, names[0], plan, F, ["control"])
        self.assertEqual(sum(c["legs"] for c in checks), 46)
        plan.remove(pin)
        self.assertRaises(ValueError, cages.audit_pins, calc, names[0], plan, F, ["control"])

    def test_real_hooks_fail_closed_and_transfer_tracks_the_self_weight_node(self):
        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        for wrong in [None, {}, dict.fromkeys(names, "OTHER")]:
            self.assertRaises(
                ValueError, solver.validate, dict(g, seismicClosures=wrong), self.result["ref"], self.o
            )
        for step in [
            dict(cages=["DENSE"] * 4),
            dict(cages=["DENSE"] * 4, closures=["XY"]),
            dict(cages=["DENSE"] * 4, closures=["YX"] * 4, approved=True),
        ]:
            self.assertRaises(
                ValueError,
                search.optimize,
                self.bars,
                self.o,
                g,
                self.result,
                nodes=True,
                closures=True,
                steps=[step],
                order=names,
            )
        g.update(nodeCages=dict.fromkeys(names, "DENSE"), seismicClosures=dict.fromkeys(names, "XY"))
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        json.dumps(r, allow_nan=False)
        s = r["steel"]
        info = s["route"]["closures"]
        self.assertTrue(info["blocked"])
        self.assertGreater(info["affected"], 0)
        self.assertGreater(info["ties"], 0)
        self.assertEqual(info["geometry"], 0)
        self.assertEqual(info["cover"], 0)
        self.assertEqual(info["wrap"], 0)
        self.assertTrue(search.inspection_only(r, search.summarize(r)))
        self.assertEqual(info["ends"], 2 * sum("hooks" in b for b in s["bars"]))
        for b in s["bars"]:
            if "hooks" in b:
                self.assertTrue(b["openEnds"])
                self.assertNotEqual(b["points"][0], b["points"][-1])
                self.assertAlmostEqual(b["hooks"]["angleDeg"], 135)
                self.assertGreaterEqual(b["hooks"]["tailMM"] + 1e-6, max(75, 6 * b["db"]))
        proof = r["seismic"]["proof"]
        t = proof["transfer"]
        self.assertEqual((t["faces"], t["nodes"], t["pending"]), (69, 70, 69))
        self.assertEqual([p["node"]["balance"]["id"] for p in proof["piles"]], list(range(66, 71)))
        self.assertLess(t["residualKN"], 1e-5)
        self.assertEqual(t["imbalance"], 0)
        self.assertAlmostEqual(t["peak"], proof["computed"]["critical"])

    def test_joint_routing_rejects_untrusted_steps_and_preserves_placements(self):
        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        for extra in (None, ["CENTER"], ["PASS"] * len(names), ["LANES"] * 5):
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars,
                    self.o,
                    g,
                    self.result,
                    nodes=True,
                    closures=True,
                    coordination=True,
                    steps=[dict(cages=["LIGHT"] * 4, closures=["XY"] * 4, coordination=extra)],
                    order=names,
                )
        with self.assertRaises(ValueError):
            solver.validate(dict(g, coordination=dict.fromkeys(names, "CENTER")), self.result["ref"], self.o)
        trial = deepcopy(g)
        search.distribute(trial, dict(zip(names, ["LANES", "FIXED", "CENTER", "FIXED"])))
        self.assertEqual(trial["piles"], g["piles"])
        self.assertEqual(trial["supports"][names[0]]["offset"], g["supports"][names[0]]["offset"])
        self.assertEqual(trial["supports"][names[1]], g["supports"][names[1]])
        self.assertNotEqual(trial["supports"][names[0]]["anchors"], g["supports"][names[0]]["anchors"])

    def test_joint_paths_include_physical_hooks_and_no_strength_approval(self):
        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        g.update(nodeCages=dict.fromkeys(names, "LIGHT"), seismicClosures=dict.fromkeys(names, "XY"))
        search.distribute(g, dict.fromkeys(names, "CENTER"))
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        s = r["steel"]
        self.assertEqual(s["conflicts"], [])
        self.assertEqual(s["summary"]["failed"], 12)
        self.assertEqual(len(s["supports"]), 4)
        self.assertEqual(r["seismic"]["proof"]["transfer"]["pending"], 69)
        self.assertEqual(r["seismic"]["proof"]["cyclicPending"], 4)
        self.assertTrue(
            all(v["nodeCage"]["outer"]["shared"] and v["activeLinks"] >= 1 for v in s["supports"].values())
        )
        for row in s["route"]["hookRows"].values():
            self.assertGreater(row["extra"], 0)
            self.assertEqual(row["pitchIssues"], 0)
            self.assertLessEqual(row["verticalMM"], 100)
            self.assertLessEqual(row["hxMM"], 350)
        self.assertEqual(
            s["route"]["closures"]["ends"],
            sum(2 for b in s["bars"] if b["kind"] in ("LINK", "TIE_X", "TIE_Y")),
        )
        # Force one overlap. The same 3D checker must still report the pair.
        bar = next(b for b in s["bars"] if b.get("supplement"))
        self.assertEqual(clash.audit([bar, dict(bar, id="other")], [], [])[0]["reason"], "Cruce")
        json.dumps(r, allow_nan=False)

    def test_edge_design_only_accepts_complete_strategies(self):
        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        base = dict(
            coordination=["CENTER"] * 4,
            cages=["LIGHT"] * 4,
            closures=["XY"] * 4,
            head="DEEP",
            collars=["PLUS_ONE"] * 4,
        )
        for edit in [
            dict(head="APPROVE"),
            dict(approved=True),
            dict(collars=["PLUS_ONE"]),
            dict(collars=["SKIP"] * 4),
            dict(head={"diameter": 150}),
        ]:
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars,
                    self.o,
                    g,
                    self.result,
                    nodes=True,
                    closures=True,
                    coordination=True,
                    edges=True,
                    steps=[dict(base, **edit)],
                    order=names,
                )
        with self.assertRaises(ValueError):
            search.optimize(self.bars, self.o, g, self.result, edges=True)
        with self.assertRaises(ValueError):
            solver.validate(dict(g, edgeDesign=dict.fromkeys(names, "PLUS_TWO")), self.result["ref"], self.o)

    def test_edge_route_preserves_concrete_checks_and_rejects_interferences(self):
        from analytical_addon import metal_edge_route as edge

        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        g.update(nodeCages=dict.fromkeys(names, "LIGHT"), seismicClosures=dict.fromkeys(names, "XY"))
        search.distribute(g, dict.fromkeys(names, "CENTER"))
        edge.propose(g, "DEEP", dict.fromkeys(names, "PLUS_TWO"))
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        row = edge.summary(r)
        self.assertEqual(row["reference"], 12)
        self.assertEqual(row["pending"], 4)
        self.assertFalse(row["approved"])
        self.assertFalse(r["steel"]["conflicts"])
        self.assertEqual(row["collars"], 96)
        self.assertEqual(r["seismic"]["proof"]["transfer"]["pending"], 69)
        for name, item in row["rows"].items():
            self.assertEqual(set(item["references"]), detail.REFERENCE)
            for k, v in item["references"].items():
                self.assertEqual(v, r["supports"][name]["checks"][k])
            for collar in item["collars"]:
                self.assertAlmostEqual(collar["ratio"], collar["demandKN"] / collar["capacityKN"])
            self.assertGreaterEqual(item["pinDC"], item["groupDC"])
            self.assertEqual(item["residualKN"], 0)
        stats = search.cages.stats(r)
        edge.screen(r, r, stats)
        control = r["steel"]["controls"][0]
        saved = control["ratio"]
        control["ratio"] += 0.1
        with self.assertRaises(ValueError):
            edge.screen(r, r, stats)
        control["ratio"] = saved
        target = row["rows"][names[0]]
        target["limits"].append("Desprendimiento lateral")
        with self.assertRaises(ValueError):
            edge.screen(r, r, stats)
        target["limits"].clear()
        r["steel"]["conflicts"].append({"reason": "Cruce"})
        with self.assertRaises(ValueError):
            edge.screen(r, r, stats)
        json.dumps(row, allow_nan=False)

    def test_collar_must_be_closed_and_fully_inside_key_depth(self):
        from analytical_addon import metal_edge_route as edge

        corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * 50.0
        b = dict(
            conflict=False,
            db=20,
            pad=0.0,
            points=[[x, y, 100] for x, y in [(-90, -90), (90, -90), (90, 90), (-90, 90), (-90, -90)]],
        )
        self.assertTrue(edge.enclose(b, corners, 90, 110))
        self.assertFalse(edge.enclose(b, corners, 91, 110))
        self.assertFalse(edge.enclose(b, corners + 20, 90, 110))
        self.assertFalse(edge.enclose(dict(b, conflict=True), corners, 90, 110))
        self.assertFalse(edge.enclose(dict(b, points=b["points"][:-1]), corners, 90, 110))

    def test_tuning_preserves_equilibrium_and_reference_controls(self):
        from unittest.mock import patch
        from analytical_addon import metal_collectors as co
        from analytical_addon import metal_edge_route as edge, metal_direct_stm as direct
        from analytical_addon import metal_collector_fit as fit

        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        g.update(nodeCages=dict.fromkeys(names, "LIGHT"), seismicClosures=dict.fromkeys(names, "XY"))
        search.distribute(g, dict.fromkeys(names, "CENTER"))
        edge.propose(g, "DEEP", dict.fromkeys(names, "PLUS_TWO"))
        g.update(
            directFan="FOCUS", collectors=dict.fromkeys(names, "BOX"), tuning=dict.fromkeys(names, "BALANCED")
        )
        direct.size_keys(g, self.result)
        g["pathway"] = ["ECONOMY"] * len(g["piles"])
        g["joint"] = dict.fromkeys(names, "SHEAR")
        g["surface"] = dict.fromkeys(names, "Y_FIRST")
        g["embedded"] = dict.fromkeys(names, "DUAL")
        g["capFrame"] = dict.fromkeys(names, "EVEN")
        g["pileTie"] = dict.fromkeys(names, "EVEN")
        frozen = deepcopy(g)
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        self.assertEqual(g, frozen)
        t = r["direct"]["collectors"]
        q = t["summary"]
        a = q["fitStudy"]
        self.assertFalse(q["approved"] or a["approved"])
        self.assertEqual(r["steel"]["summary"]["failed"], 12)
        self.assertTrue(a["checked"])
        self.assertEqual(a["uniform"]["factor"], None)
        self.assertEqual(len(a["states"]), 3)
        self.assertGreater(a["moved"], 0)
        self.assertLess(a["maxResidualKN"], 1e-5)
        self.assertEqual(a["maxResidualKN"], max(v["residualKN"] for v in [*a["states"], a["uniform"]]))
        offset = {(n["owner"], n["index"]): n["offsetMM"] for n in t["nodes"] if n["kind"] == "Colector"}
        # Lower just one node so that the cap bottom governs the available disk.
        first = next(iter(offset))
        cover = max(75, r["assumptions"]["coverMM"])
        offset[first] = [0, 0, q["depthMM"] - g["cap"][4] + cover + 50]
        base = r["direct"]["nodes"]
        bottom = [i for i, n in enumerate(base) if n["kind"] == "Pilote"]

        with patch.object(direct, "topology", return_value=(None, [])):
            block = next(i for i, n in enumerate(base) if n["owner"] == first[0] and n["kind"] == "Anclaje")
            shifted, _, _, _ = co.network(
                r, base, [([block], [], [], [])], bottom, [], q["depthMM"], offsets=offset
            )
        self.assertAlmostEqual(shifted[len(base)]["radiusMM"], 50)
        self.assertTrue(any(v["minDepthMM"] < v["maxDepthMM"] for v in q["levels"]))
        self.assertGreater(q["fit"], 0)
        self.assertEqual(q["fit"] + q["blocked"], q["ties"])
        self.assertEqual(q["pairs"], 0)
        for v in t["links"]:
            self.assertAlmostEqual(v["stiffnessKNmm"] * v["lengthMM"] * 1000, v["eaN"], places=4)
            if v["role"] == "RING":
                self.assertGreaterEqual(v["designKN"], max(v["tensionKN"], v["uniformKN"]))
                self.assertAlmostEqual(v["eaN"], v["sectionMM2"] * 200000, places=4)
                if v.get("seat", {}).get("count"):
                    self.assertLessEqual(v["seat"]["steelDC"], 1)
                    self.assertEqual(tuple(v["stock"]), (v["seat"]["count"], v["seat"]["db"]))
        sh = fit.shifted(r["steel"]["bars"], t["changes"])
        for actual, original in zip(sh, r["steel"]["bars"]):
            self.assertNotIn("adjustMM", original)
            if "adjustMM" in actual:
                self.assertEqual(original["band"], "CORE")
                self.assertIn(actual["kind"], ("TIE_X", "TIE_Y"))
                self.assertLessEqual(abs(actual["adjustMM"]), 6)
                np.testing.assert_allclose(
                    actual["points"], np.add(original["points"], [0, 0, actual["adjustMM"]])
                )
        seats = {frozenset((v["id"], v["id"][:-1])) for v in t["bars"] if v["kind"] == "HEAD"}
        contacts = clash.audit(t["bars"] + sh, *clash.obstacles(r))
        self.assertEqual({frozenset((v["a"], v["b"])) for v in contacts}, seats)
        json.dumps(t, allow_nan=False)
        path = r["direct"]["pathway"]
        info = path["summary"]
        self.assertFalse(info["approved"])
        self.assertEqual(info["references"], 12)
        self.assertEqual(len(info["checks"]), 12)
        self.assertTrue(all("state" in v and not v["resolved"] for v in info["checks"]))
        self.assertTrue(all(b["ld"] >= b["requiredLdMM"] for b in path["bars"]))
        self.assertEqual(info["cases"], q["cases"])
        self.assertEqual(info["anchors"], sum(len(x["anchors"]) for x in g["supports"].values()))
        self.assertEqual(info["keys"], sum(len(x["keys"]) for x in g["supports"].values()))
        self.assertEqual(info["pendingShafts"], len(g["piles"]))
        self.assertLess(info["residual"], 1e-6)
        self.assertGreater(info["before"], 1)
        self.assertLess(info["pileDC"], info["before"])
        self.assertGreater(info["added"], 0)
        self.assertGreater(info["faces"], 0)
        self.assertLessEqual(info["distribution"]["after"], info["distribution"]["before"])
        self.assertTrue(all(v["shaftPending"] for v in path["piles"]))
        keep = [b for b in sh if b["id"] not in path["retired"]]
        physical = path["bars"] + keep + t["bars"]
        self.assertEqual(len({b["id"] for b in physical}), len(physical))
        self.assertEqual(
            {frozenset((v["a"], v["b"])) for v in clash.audit(physical, *clash.obstacles(r))}, seats
        )
        for f in path["piles"] + path["supports"] + path["field"]["faces"]:
            self.assertTrue(set(f["ids"]).issubset({b["id"] for b in physical}))
            force = np.array(f["forces"])
            moment = np.cross((np.array(f["xyz"]) - f["origin"]) / 1000, force)
            np.testing.assert_allclose(np.r_[force.sum(0), moment.sum(0)], f["net"], atol=1e-7)
        cage = path["shaft"]
        self.assertFalse(cage["summary"]["approved"])
        self.assertEqual(cage["summary"]["pending"], len(path["piles"]))
        self.assertTrue(all(v["nodePile"] and v["nodeDC"] > 0 for v in info["checks"]))
        self.assertTrue(
            all(v["concurrent"]["active"] > 0 and 0 <= v["concurrent"]["deg"] <= 90 for v in info["checks"])
        )
        self.assertEqual(set(cage["details"]), {i for row in path["piles"] for i in row["ids"]})
        self.assertEqual(len(cage["supports"]), len(g["supports"]))
        self.assertTrue(all(v["legs"] == v["expected"] for v in cage["supports"]))
        from analytical_addon import metal_shaft_cage

        joint = path["junction"]
        self.assertFalse(q["junction"]["approved"] or joint["summary"]["approved"])
        self.assertEqual(len(joint["rows"]), len(g["supports"]))
        self.assertEqual(sum(v["added"] for v in joint["rows"]), len(joint["bars"]))
        self.assertGreater(len(joint["bars"]), 0)
        self.assertLess(joint["summary"]["dc"], joint["summary"]["beforeDC"])
        positions = {b["id"]: [*b["points"][0][:2], 0] for b in physical + joint["bars"]}
        for v in joint["rows"]:
            self.assertFalse(v["approved"])
            self.assertLessEqual(v["developmentDC"], 1)
            self.assertEqual(v["bypass"], len(g["supports"][v["name"]]["anchors"]))
            f = np.array(v["forces"])
            arm = (np.array([positions[i] for i in v["ids"]]) - v["origin"]) / 1000
            np.testing.assert_allclose(
                np.r_[f.sum(0), np.cross(arm, f).sum(0)], -np.array(v["wrench"]), atol=1e-7
            )
            for control in info["checks"]:
                if control["owner"] == v["name"]:
                    self.assertFalse(control["resolved"])
                    self.assertAlmostEqual(control["jointTrial"], v["after"][control["state"]])
                    self.assertAlmostEqual(control["jointBefore"], control["jointDC"])
        from analytical_addon import metal_surface_transfer as surface

        lift = path["pileTie"]["summary"]
        self.assertFalse(lift["approved"])
        self.assertEqual(lift, info["pileTie"])
        if lift["available"]:
            self.assertLess(lift["residual"], 1e-6)
            self.assertEqual(lift["pairs"], 0)
            self.assertTrue(all("liftDC" in b and not b["resolved"] for b in info["checks"]))
            self.assertEqual(lift["over"], sum(b["liftPathDC"] > 1 for b in info["checks"]))
        else:
            self.assertTrue(lift["reason"])
        frame = path["capFrame"]
        self.assertFalse(frame["summary"]["approved"])
        self.assertEqual(frame["summary"], info["capFrame"])
        if frame["summary"]["available"]:
            self.assertLess(frame["summary"]["residual"], 1e-6)
            self.assertEqual(frame["summary"]["pairs"], 0)
            self.assertTrue(all("frameCapDC" in x and not x["resolved"] for x in info["checks"]))
        else:
            self.assertTrue(frame["summary"]["reason"])
            self.assertFalse(frame["pieces"])
        embedded = path["embedded"]
        self.assertEqual(embedded["summary"], info["embedded"])
        self.assertFalse(embedded["summary"]["approved"])
        self.assertEqual(
            embedded["summary"]["levels"], 2 * sum(len(v["keys"]) for v in g["supports"].values())
        )
        self.assertTrue(all(not x["resolved"] and "embeddedPathDC" in x for x in info["checks"]))
        self.assertLess(embedded["summary"]["residual"], 1e-6)
        route = path["surface"]
        study = route["summary"]
        self.assertFalse(study["approved"])
        self.assertLess(study["residual"], 1e-6)
        self.assertEqual(study["legs"], 4 * sum(len(v["anchors"]) for v in g["supports"].values()))
        self.assertGreater(study["rods"], 0)
        self.assertEqual(len(route["bars"]), 3 * study["rods"])
        self.assertTrue(study["missing"] or study["failed"])
        self.assertTrue(all("crossPathDC" in v and not v["resolved"] for v in info["checks"]))
        self.assertTrue(
            all(
                min(c["availableMM"]) >= b["ldMM"] - 1e-6
                for row in route["rows"]
                for b in row["crossings"]
                for c in b["marks"]
            )
        )
        seats = seats | surface.seats(route["bars"])
        assembled = (
            [metal_shaft_cage.extend(b, cage["details"]) for b in physical]
            + cage["bars"]
            + joint["bars"]
            + route["bars"]
        )
        self.assertEqual(
            {frozenset((v["a"], v["b"])) for v in clash.audit(assembled, *clash.obstacles(r))}, seats
        )
        self.assertTrue(all(b["zone"] in ("NODE", "SHAFT", "RESTRAINT", "INTERIOR") for b in cage["bars"]))
        self.assertFalse(q["angular"]["approved"])
        self.assertEqual(q["angular"]["after"], q["angleFailures"])
        self.assertLess(q["angleFailures"], q["angular"]["before"])
        cross = cage["summary"]["interior"]
        self.assertEqual(cross["crown"] + cross["captured"] + cross["loose"], len(cage["details"]))
        self.assertGreater(cross["captured"], 0)
        self.assertGreater(cross["closures"], 0)
        self.assertEqual(cross["hooks"], 2 * sum("hooks" in v for v in cage["bars"]))
        for v in cage["bars"]:
            if "hooks" in v:
                self.assertTrue(v["openEnds"])
                self.assertTrue(v["hooks"]["engaged"] and v["hooks"]["tangent"])
                self.assertTrue(set(v["wraps"]) <= cage["details"].keys())
                self.assertLessEqual(v["hooks"]["ratio"], 1)
                self.assertGreaterEqual(v["hooks"]["angleDeg"], 134.999)
                self.assertGreaterEqual(v["hooks"]["tailMM"], 74.999)
        json.dumps(path, allow_nan=False)

    def test_tuning_rejects_geometry_stiffness_and_approval_from_ai(self):
        from analytical_addon import metal_collector_fit as fit

        names = list(self.layout["supports"])
        g = dict(self.layout, collectors=dict.fromkeys(names, "BOX"))
        for bad in (None, {}, dict.fromkeys(names, "APPROVE"), dict.fromkeys(names, [])):
            with self.assertRaises(ValueError):
                fit.validate(dict(g, tuning=bad))
        step = dict(
            cages=["LIGHT"] * len(names),
            closures=["XY"] * len(names),
            coordination=["CENTER"] * len(names),
            head="DEEP",
            collars=["PLUS_TWO"] * len(names),
            fan="FOCUS",
            collectors=["BOX"] * len(names),
            tuning=["RESERVE"] * len(names),
        )
        flags = dict(
            nodes=True,
            closures=True,
            coordination=True,
            edges=True,
            direct=True,
            collectors=True,
            tuning=True,
            order=names,
        )
        for patch in (
            dict(tuning=[]),
            dict(tuning=["PASS"] * len(names)),
            dict(offsetMM=[0, 0, 0]),
            dict(eaN=1),
            dict(approved=True),
        ):
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars, self.o, self.layout, self.result, **flags, steps=[dict(step, **patch)]
                )
        for bad in (None, [], ["PASS"] * len(g["piles"]), [dict(ld=2000)] * len(g["piles"])):
            trial = dict(step, pathway=["COMPACT"] * len(g["piles"]), shaft=bad)
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars, self.o, self.layout, self.result, steps=[trial], pathway=True, **flags
                )
        for bad in (None, [], ["PASS"] * len(names), [dict(approved=True)] * len(names)):
            trial = dict(
                step,
                pathway=["COMPACT"] * len(g["piles"]),
                shaft=["LIGHT"] * len(g["piles"]),
                angleGoal="KEYS",
                joint=bad,
            )
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars, self.o, self.layout, self.result, steps=[trial], pathway=True, **flags
                )
        for bad in (None, [], ["PASS"] * len(names), [dict(approved=True)] * len(names)):
            trial = dict(
                step,
                pathway=["COMPACT"] * len(g["piles"]),
                shaft=["LIGHT"] * len(g["piles"]),
                angleGoal="KEYS",
                joint=["SHEAR"] * len(names),
                surface=bad,
            )
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars,
                    self.o,
                    self.layout,
                    self.result,
                    steps=[
                        dict(
                            trial,
                            surface=["X_FIRST"] * len(names),
                            embedded=["DUAL"] * len(names),
                            capFrame=bad,
                        )
                    ],
                    pathway=True,
                    **flags,
                )
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars,
                    self.o,
                    self.layout,
                    self.result,
                    steps=[dict(trial, surface=["X_FIRST"] * len(names), embedded=bad)],
                    pathway=True,
                    **flags,
                )
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars, self.o, self.layout, self.result, steps=[trial], pathway=True, **flags
                )
        for flags in (dict(tuning=1), dict(tuning=True)):
            with self.assertRaises(ValueError):
                search.optimize(self.bars, self.o, self.layout, self.result, **flags)

        from analytical_addon import metal_reinforced_path as path

        for bad in (None, True, [], ["PASS"] * len(g["piles"]), [{}] * len(g["piles"])):
            with self.assertRaises(ValueError):
                path.validate(dict(g, tuning={}, pathway=bad))
        with self.assertRaises(ValueError):
            search.optimize(self.bars, self.o, self.layout, self.result, pathway=True)
        with self.assertRaises(ValueError):
            search.optimize(self.bars, self.o, self.layout, self.result, pathway=1)

    def test_tuning_axial_rigidity_splits_parallel_load(self):
        from analytical_addon import metal_pile_stm as stm

        # Two parallel bars in an otherwise determinate tetrahedron.
        xyz = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
        links = np.array([[0, 1], [0, 1], [0, 2], [0, 3], [1, 2], [1, 3], [2, 3]])
        loads = np.zeros((1, 4, 3))
        loads[0, :2, 0] = [-80, 80]
        f, _, _ = stm.resolve(xyz, links, loads, axial_rigidity=[1, 3, 1, 1, 1, 1, 1])
        np.testing.assert_allclose(f[0], [20, 60, 0, 0, 0, 0, 0], atol=1e-7)
        f, _, _ = stm.resolve(xyz, links, loads)
        np.testing.assert_allclose(f[0, :2], [40, 40])
        for ea in ([1] * 6, [0] * 7, [np.nan] * 7, [-1] * 7):
            with self.assertRaises(ValueError):
                stm.resolve(xyz, links, loads, axial_rigidity=ea)

    def test_collectors_replace_rays_preserving_actions_and_do_not_approve(self):
        from analytical_addon import metal_edge_route as edge, metal_direct_stm as direct

        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        g.update(nodeCages=dict.fromkeys(names, "LIGHT"), seismicClosures=dict.fromkeys(names, "XY"))
        search.distribute(g, dict.fromkeys(names, "CENTER"))
        edge.propose(g, "DEEP", dict.fromkeys(names, "PLUS_TWO"))
        g.update(directFan="FOCUS", collectors=dict.fromkeys(names, "BOX"))
        direct.size_keys(g, self.result)
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        ref = r["direct"]
        t = ref["collectors"]
        q = t["summary"]
        self.assertFalse(q["approved"])
        self.assertEqual(q["cases"], ref["summary"]["cases"] + ref["summary"]["increments"])
        self.assertEqual(q["count"], 4 * len(names))
        self.assertEqual(len(q["levels"]) + len(q["rejected"]), 2)
        self.assertEqual(q["missing"], 0)
        self.assertEqual(q["fit"] + q["blocked"], q["ties"])
        self.assertEqual(q["pairs"], 0)
        self.assertGreater(q["angleFailures"], 0)
        self.assertLess(q["residualKN"], 1e-5)
        self.assertEqual(r["steel"]["summary"]["failed"], 12)
        self.assertFalse(r["steel"]["conflicts"])
        self.assertFalse({b["id"] for b in r["steel"]["bars"]} & {b["id"] for b in t["bars"]})
        self.assertEqual(q["bars"] * 3, len(t["bars"]))
        pts = np.array([n["xyz"] for n in t["nodes"]])
        net = np.array(t["loadsKN"])
        np.testing.assert_allclose(net[: len(ref["nodes"])], ref["loadsKN"])
        np.testing.assert_allclose(net[len(ref["nodes"]) :], 0)
        for v in t["links"]:
            a, b = v["i"], v["j"]
            kinds = {t["nodes"][i]["kind"] for i in (a, b)}
            self.assertFalse("Pilote" in kinds and kinds.intersection(("Anclaje", "Llave")))
            if v["role"] == "RING":
                self.assertEqual(kinds, {"Colector"})
                if "seat" in v and "count" in v["seat"]:
                    self.assertLessEqual(v["seat"]["steelDC"], 1)
                    self.assertLessEqual(v["seat"]["bearingDC"], 1)
            vector = pts[b] - pts[a]
            delta = v["kN"] * vector / np.linalg.norm(vector)
            net[a] += delta
            net[b] -= delta
        np.testing.assert_allclose(net, 0, atol=1e-5)
        json.dumps(t, allow_nan=False)

    def test_collector_bundle_needs_both_seats_and_sufficient_steel(self):
        from analytical_addon import metal_collectors as c

        class Clear:
            def local(self, *_):
                return None

            def clear(self, lines, radius, local, head=False):
                return np.ones(len(lines), bool)

        nodes = [dict(owner="Apoyo", xyz=[x, 0, -550], radiusMM=330) for x in (-500, 500)]
        tie = dict(i=0, j=1, tensionKN=360, tensionCase="Caso", tieMM2=360000 / (0.75 * 420))
        rows, result = c.bundle(self.result, Clear(), nodes, tie, 1)
        self.assertGreater(result["count"], 1)
        self.assertLessEqual(result["steelDC"], 1)
        self.assertEqual(len(rows), 3 * result["count"])
        self.assertAlmostEqual(sum(b["forceKN"] for b in rows if b["kind"] == "SECONDARY"), 360)
        for b in rows:
            if b["kind"] == "HEAD":
                self.assertLessEqual(b["bearingDC"], 1)
                center = nodes[int(b["id"].endswith("B"))]["xyz"]
                self.assertLessEqual(
                    max(np.linalg.norm(np.array(b["points"]) - center, axis=1)) + b["db"] / 2, 330
                )
        for change in (dict(tieMM2=1e6), {}):
            if not change:
                nodes[1]["radiusMM"] = 40
            parts, report = c.bundle(self.result, Clear(), nodes, dict(tie, **change), 1)
            self.assertFalse(parts)
            self.assertIn("reason", report)

    def test_collectors_reject_untrusted_steps_and_duplicate_fields(self):
        from analytical_addon import metal_collectors as c

        names = list(self.layout["supports"])
        plans = dict.fromkeys(names, "CROSS")
        g = dict(self.layout, directFan="WIDE", collectors=plans)
        c.validate(g)
        for bad in (
            dict(g, tieRoute="CW"),
            dict(g, collectors=[]),
            dict(g, collectors={}),
            dict(g, collectors=dict.fromkeys(names, [])),
            dict(g, piles=[None] * 240),
        ):
            with self.assertRaises(ValueError):
                c.validate(bad)
        step = dict(
            cages=["LIGHT"] * len(names),
            closures=["XY"] * len(names),
            coordination=["CENTER"] * len(names),
            head="DEEP",
            collars=["PLUS_TWO"] * len(names),
            fan="WIDE",
            collectors=["BOX"] * len(names),
        )
        flags = dict(
            nodes=True,
            closures=True,
            coordination=True,
            edges=True,
            direct=True,
            collectors=True,
            order=names,
        )
        for patch in (
            dict(collectors=[]),
            dict(collectors=["PASS"] * len(names)),
            dict(approved=True),
            dict(forceKN=0),
            dict(route="CW"),
        ):
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars, self.o, self.layout, self.result, **flags, steps=[dict(step, **patch)]
                )
        for patch in (dict(deviated=True), dict(direct=False), dict(collectors=1)):
            with self.assertRaises(ValueError):
                search.optimize(self.bars, self.o, self.layout, self.result, **dict(flags, **patch))

    def test_direct_fan_balances_plate_keys_anchors_and_piles_without_steel_credit(self):
        from analytical_addon import metal_edge_route as edge, metal_direct_stm as direct

        g = search.fit_cap(self.result, "Y")
        names = list(g["supports"])
        g.update(nodeCages=dict.fromkeys(names, "LIGHT"), seismicClosures=dict.fromkeys(names, "XY"))
        search.distribute(g, dict.fromkeys(names, "CENTER"))
        edge.propose(g, "DEEP", dict.fromkeys(names, "PLUS_TWO"))
        g["directFan"] = "WIDE"
        direct.size_keys(g, self.result)
        r = solver.calculate(self.bars, self.o, g, reinforce=True)
        d = r["direct"]
        q = d["summary"]
        self.assertFalse(q["approved"])
        self.assertEqual(q["cases"], r["cases"])
        self.assertEqual(q["increments"], sum(v["tests"] for v in r["seismic"]["supports"].values()))
        self.assertEqual(q["missing"], 0)
        self.assertLess(q["residualKN"], 1e-5)
        self.assertTrue(q["blocked"])
        self.assertTrue(q["pairs"])
        self.assertEqual(q["pairs"], len(d["trial"]["conflicts"]))
        self.assertFalse(r["steel"]["conflicts"])
        self.assertFalse(any(b["id"].startswith("TD") for b in r["steel"]["bars"]))
        self.assertEqual(r["steel"]["summary"]["failed"], 12)
        self.assertGreater(q["angleFailures"], 0)
        self.assertTrue(all(v["anchors"] == 12 and v["keys"] == 2 for v in q["rows"].values()))
        pts = np.array([n["xyz"] for n in d["nodes"]])
        net = np.array(d["loadsKN"])
        for v in d["links"]:
            a, b = v["i"], v["j"]
            vector = pts[b] - pts[a]
            delta = v["kN"] * vector / np.linalg.norm(vector)
            net[a] += delta
            net[b] -= delta
            if "strutDC" in v:
                self.assertAlmostEqual(v["strutDC"], v["strutMM2"] / v["endMM2"])
            if "trial" in v and "areaMM2" in v["trial"]:
                self.assertGreaterEqual(v["trial"]["areaMM2"], v["tieMM2"])
        np.testing.assert_allclose(net, 0, atol=1e-5)
        json.dumps(d, allow_nan=False)

    def test_direct_strategy_cannot_supply_forces_capacity_or_approval(self):
        for v in ([], "APPROVE", None, {"force": 0}):
            with self.assertRaises(ValueError):
                solver.validate(dict(self.layout, directFan=v), self.result["ref"], self.o)
        for v in (True, 1, "WIDE"):
            with self.assertRaises(ValueError):
                search.optimize(self.bars, self.o, self.layout, self.result, direct=v)
        names = list(self.layout["supports"])
        step = dict(
            cages=["LIGHT"] * len(names),
            closures=["XY"] * len(names),
            coordination=["CENTER"] * len(names),
            head="DEEP",
            collars=["PLUS_TWO"] * len(names),
            fan="WIDE",
        )
        for patch in (dict(fan=[]), dict(fan="APPROVE"), dict(approved=True), dict(capacity=500)):
            with self.assertRaises(ValueError):
                search.optimize(
                    self.bars,
                    self.o,
                    self.layout,
                    self.result,
                    nodes=True,
                    closures=True,
                    coordination=True,
                    edges=True,
                    direct=True,
                    order=names,
                    steps=[dict(step, **patch)],
                )

    def test_strut_tie_angle_is_checked_only_for_opposite_signs_in_same_case(self):
        from analytical_addon import metal_direct_stm as direct

        pairs = np.array([[0, 1], [0, 2]])
        dirs = np.array([[1, 0, 0], [0.99, np.sqrt(1 - 0.99**2), 0]])
        nodes = [{} for _ in range(3)]
        cases = ["A", "B"]
        self.assertEqual(direct.acute_angles(pairs, np.array([[10, 0], [0, -2]]), dirs, cases, nodes), 0)
        self.assertEqual(direct.acute_angles(pairs, np.array([[10, 4], [3, -2]]), dirs, cases, nodes), 1)
        self.assertEqual(nodes[0]["angle"]["case"], "B")
        self.assertLess(nodes[0]["angle"]["deg"], 25)


class ReinforcedPath(unittest.TestCase):
    def setUp(self):
        from analytical_addon import metal_reinforced_path as path

        self.path = path
        self.face = dict(
            ends=[0, 1],
            axis=0,
            sign=1,
            xyz=[[0, y, z] for y in (-400, 400) for z in (-300, 300)],
            bars=[dict(db=20, id=str(i)) for i in range(4)],
        )
        self.centers = np.array([[-1000.0, 0, 0], [1000.0, 0, 0]])

    def test_path_six_resultants_and_reversal(self):
        forces = np.array([[20.0, 5, -1], [30.0, -6, 15], [4.0, 3, 5], [-7.0, 10, 8.0]])
        load = np.stack((forces, -forces))
        rhs = np.stack(
            [self.path.at(self.face["xyz"], load, p) * sign for p, sign in zip(self.centers, [-1, 1])], axis=1
        )
        out, err, _ = self.path.block_field(self.centers, rhs, [self.face], 420)
        self.assertLess(err, 1e-8)
        for j, pos in enumerate(self.centers):
            np.testing.assert_allclose(
                self.path.at(self.face["xyz"], out[0], pos) * (-1) ** j, -rhs[:, j], atol=1e-7
            )
        np.testing.assert_allclose(out[0][0], -out[0][1], atol=1e-8)

    def test_path_never_erases_excess_or_adds_reactions(self):
        load = np.zeros((1, 2, 6))
        load[0, :, 0] = [-1000, 1000]
        _, _, d = self.path.block_field(self.centers, load, [self.face], 420)
        self.assertGreater(d["after"], 1)
        load[0, 0, 1] += 1
        with self.assertRaises(ValueError):
            self.path.block_field(self.centers, load, [self.face], 420)
        with self.assertRaises(ValueError):
            self.path.block_field(self.centers, load * 0, [dict(self.face, xyz=[[0, 0, 0]] * 4)], 420)

    def test_path_concurrent_shear_and_tension(self):
        f = np.zeros((3, 4, 3))
        f[:, 0] = [[90, 0, 0], [0, 54, 0], [65, 30, 0]]
        a = dict(self.face, origin=[0, 0, 0], name="A", gross=1e6)
        study = dict(assumptions=dict(fcMPa=28, fyMPa=420))
        result = self.path.review(a, f, ["N", "V", "NV"], study)
        self.assertEqual(result["case"], "NV")
        self.assertAlmostEqual(result["steelDC"], 115 / (0.75 * 420 * np.pi * 100 / 1000))
        self.assertGreater(result["steelDC"], 1)

    def test_path_development_and_ambiguity(self):
        r = dict(
            layout=dict(cap=[0, 0, 3000, 3000, 1500], piles=[[0, 0]]),
            assumptions=dict(fcMPa=28, fyMPa=420, coverMM=50),
            pileD=900,
            pileLength=12000,
        )
        bar = dict(owner="Pilote 1", kind="START", points=[[0, 0, -2500], [0, 0, -500]], db=20)
        self.path.check_development(r, [], [bar])
        self.assertLess(bar["requiredLdMM"], 1000)
        for points in ([[0, 0, -1600], [0, 0, -500]], [[390, 0, -2500], [390, 0, -500]]):
            with self.assertRaises(ValueError):
                self.path.check_development(r, [], [dict(bar, points=points)])
        r["steel"] = dict(route=dict(edge={"C1": dict(references={"Ref": dict(ratio=8, case="A")})}))
        item = self.path.trace_references(r, [dict(name="C1")], {}, [], ["C1 · A", "A"])[0]
        self.assertFalse(item["resolved"])
        self.assertNotIn("state", item)
