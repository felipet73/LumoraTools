"""Independent closed-form, equilibrium, connection and refusal checks."""

import unittest
from copy import deepcopy
from math import pi, sqrt
import json
import test_frame  # noqa: F401 - initialize the standalone add-on package
from analytical_addon import metal_frame as frame, metal_member as steel, metal_joint as joint, metal_report

I = (420, 220, 12, 18)
O = frame.DEFAULTS
BEAM = dict(name="V1", a=[0, 3000], b=[6000, 3000], kind="BEAM", section=I)
PORTAL = [
    BEAM,
    dict(name="C1", a=[0, 0], b=[0, 3000], kind="COLUMN", section=(340, 180, 10, 16)),
    dict(name="C2", a=[6000, 0], b=[6000, 3000], kind="COLUMN", section=(340, 180, 10, 16)),
]


class Steel(unittest.TestCase):
    def test_section_against_outer_minus_cutouts(self):
        p = steel.properties(I)
        self.assertEqual(p["A"], 420 * 220 - 384 * 208)
        self.assertAlmostEqual(p["Ix"], (220 * 420**3 - 208 * 384**3) / 12)
        self.assertAlmostEqual(p["Iy"], (420 * 220**3 - 384 * 220**3 + 384 * 12**3) / 12)
        self.assertEqual(p["Zx"], (220 * 420**2 - 208 * 384**2) / 4)

    def test_lateral_restraint_and_column_buckling(self):
        p = steel.capacities(I, 15000, dict(O, lb=1))
        unbraced = steel.capacities(I, 15000, O)
        self.assertLess(p["Lb"], p["Lp"])
        self.assertGreater(unbraced["Lb"], p["Lr"])
        self.assertAlmostEqual(p["phiM"], 0.9 * 345 * p["Zx"])
        self.assertLess(unbraced["phiM"], p["phiM"])
        self.assertAlmostEqual(unbraced["Fcr"], 0.877 * unbraced["Fe"])
        self.assertEqual(unbraced["phiPc"], p["phiPc"])
        self.assertLess(steel.capacities(I, 15000, dict(O, ky=2))["phiPc"], p["phiPc"])
        self.assertGreater(
            steel.capacities((600, 280, 5, 10), 3000, O)["constraints"]["B4.1a · alma en compresión"], 1
        )

    def test_nec_ac_ductile_limits_and_slender_web(self):
        p = steel.properties(I)
        for ca, limit in [(0, 2.45), (0.125, 2.45 * (1 - 0.93 * 0.125)), (0.5, 0.77 * 2.43), (2, 1.49)]:
            a = steel.seismic_limits(I, p["A"], 345, ca * 0.9 * p["A"] * 345)
            self.assertAlmostEqual(a["NEC-SE-AC tabla 4 · alma"], 32 / (limit * sqrt(200000 / 345)))
            self.assertAlmostEqual(a["NEC-SE-AC tabla 4 · ala"], 220 / (36 * 0.30 * sqrt(200000 / 345)))
        p = steel.capacities((600, 280, 5, 10), 3000, O)
        self.assertAlmostEqual(p["phiV"], 0.9 * 0.6 * 600 * 5 * 1.51 * 5 * 200000 / 116**2)
        self.assertIn("NEC-SE-AC tabla 4 · ala", frame.calculate(PORTAL, O, "V1")["members"][0]["checks"])

    def test_h1_both_branches(self):
        p = steel.capacities(I, 3500, O)
        for ratio, expected in [(0.1, 0.55), (0.4, 0.4 + 4 / 9)]:
            checks = steel.utilization(p, p["phiPc"] * ratio, -0.5 * p["phiM"], 0)
            self.assertAlmostEqual(checks["H1 · interacción"], expected)
        self.assertGreater(steel.utilization(p, -1.2 * p["phiPt"], 0, 0)["D2 · tracción"], 1)

    def test_simple_udl_exact_reactions_moment_and_displacement(self):
        o = dict(O, wind=0, quake=0)
        e, sys = frame.solve([BEAM], o)
        e = e[0]
        q = o["dead"] + e["p"]["A"] * 7850 * 9.80665 / 1e6 / 1000
        L = 6000
        self.assertAlmostEqual(sys["cases"][0]["reactions"][1], 1.4 * q * L / 2)
        self.assertAlmostEqual(sys["cases"][0]["reactions"][2], 1.4 * q * L / 2)
        self.assertAlmostEqual(e["actions"][1][3], 1.4 * q * L * L / 8, places=6)
        self.assertAlmostEqual(e["service"], 5 * (q + o["live"]) * L**4 / (384 * 200000 * e["p"]["Ix"]))

    def test_frame_equilibrium_and_sign_reversal(self):
        data, sys = frame.solve(PORTAL, O)
        self.assertEqual(len(sys["cases"]), 14)
        for case in sys["cases"]:
            r = case["reactions"]
            self.assertAlmostEqual(sum(r[::3]) / 1000, -case["lateral"], places=6)
            self.assertAlmostEqual(sum(r[1::3]) / 1000, case["gravity"], places=6)
            self.assertLess(case["iterations"], 24)
        plus, minus = [r for r in sys["cases"] if r["case"].startswith("5")]
        self.assertAlmostEqual(plus["motion"][3], -minus["motion"][9], places=6)
        self.assertGreater(abs(plus["motion"][3]), 0)
        self.assertGreater(len(data[0]["actions"]), 3 * 13)

    def test_j3_single_plane_interaction_and_plate(self):
        p = joint.pattern(I, 20, 4, 25, 8)
        a = joint.check(I, p, [("A", 0, 40e6, 0), ("B", 0, 40e6, 600000)], O)
        cap = a["capacities"]
        self.assertEqual(p["hole"], 22)
        self.assertEqual(cap["pretension"], 142000)
        self.assertAlmostEqual(
            a["actions"][1]["slip"], 0.30 * (1.13 * 142000 - 40e6 / 402 / 2 * O["prying"])
        )
        self.assertGreater(a["checks"]["J3.8/9 · deslizamiento clase A"], 1)
        self.assertAlmostEqual(cap["boltShear"], 0.75 * 372 * 100 * pi)
        self.assertAlmostEqual(a["actions"][0]["tension"], 40e6 / 402 / 2 * O["prying"])
        self.assertAlmostEqual(a["actions"][1]["shear"], 75000)
        self.assertLess(a["actions"][1]["phiT"], a["actions"][0]["phiT"])
        self.assertEqual(a["cases"]["J3.7 · tracción y corte"], "B")
        thick = joint.check(I, joint.pattern(I, 20, 4, 50, 8), [("A", 0, 40e6, 0)], O)
        self.assertAlmostEqual(thick["capacities"]["bending"], 4 * cap["bending"])
        self.assertAlmostEqual(thick["capacities"]["block"], 2 * cap["block"])

    def test_j2_weld_and_geometric_limits(self):
        self.assertAlmostEqual(steel.fillet_per_mm(8, 345, 450), 0.75 * 0.6 * 490 * 8 / sqrt(2))
        a = joint.check(I, joint.pattern(I, 24, 4, 25, 4), [("A", 0, 0, 1.1e6)], O)
        self.assertGreater(a["checks"]["J2 · filete mínimo"], 1)
        self.assertGreater(a["checks"]["J3.6 · corte por perno"], 1)
        with self.assertRaises(ValueError):
            joint.pattern((200, 140, 10, 14), 30, 8, 25, 6)

    def test_resize_recomputes_and_preserves_source(self):
        inputs = deepcopy(PORTAL)
        r = frame.calculate(inputs, O, "V1", True)
        self.assertEqual(inputs, PORTAL)
        self.assertEqual(r["outside"], 0)
        self.assertGreater(r["iterations"], 1)
        for a, b in zip(inputs, r["members"]):
            a["section"] = b["section"]
        after = frame.calculate(inputs, r["options"], "V1")
        self.assertEqual(after["members"], r["members"])
        self.assertEqual(after["connection"], r["connection"])
        self.assertNotEqual(after["system"], frame.solve(PORTAL, O)[1])
        raw = json.loads(json.dumps(after))
        self.assertTrue(metal_report.document(raw).startswith(b"%PDF"))
        self.assertEqual(metal_report.summary(raw), metal_report.summary(after))

    def test_rejects_disconnected_unresolved_or_impossible(self):
        for invalid in (
            [BEAM],
            PORTAL + [dict(BEAM, name="dup")],
            PORTAL + [dict(BEAM, name="lost", a=[0, 4000], b=[6000, 4000])],
            PORTAL + [dict(PORTAL[1], name="T", a=[2000, 0], b=[2000, 3000])],
        ):
            with self.assertRaises(ValueError):
                frame.calculate(invalid, O, "V1")
        with self.assertRaises(ValueError):
            frame.calculate(PORTAL, dict(O, dead=float("nan")), "V1")
        bad = frame.calculate([BEAM], dict(O, wind=0, quake=0, live=9000), "V1", True)
        self.assertGreater(bad["outside"], 0)

    def test_nec_static_rebuilds_mass_and_story_drift(self):
        site = dict(
            zone=3,
            soil="D",
            region="ANDES",
            systemx="STEEL",
            rx=3,
            plan=1,
            elevation=1,
            importance=1,
            specific=False,
            sax=0,
            irregular=False,
        )
        options = dict(O, site=site, storage=False)
        initial = frame.calculate(PORTAL, options, "V1")
        r = frame.calculate(PORTAL, options, "V1", True)
        eq = r["system"]["seismic"]
        self.assertAlmostEqual(eq["period"], 0.072 * 3**0.8)
        self.assertAlmostEqual(eq["base"], eq["Sa"] * eq["weight"] / 3)
        self.assertAlmostEqual(
            eq["weight"], O["dead"] * 6 + 9.80665 * (r["members"][0]["kg"] + r["members"][1]["kg"]) / 1000
        )
        self.assertAlmostEqual(sum(q["force"] for q in eq["rows"]), eq["base"])
        self.assertNotEqual(initial["system"]["seismic"]["weight"], eq["weight"])
        self.assertGreater(r["members"][1]["checks"]["NEC-SE-DS · deriva"], 0)
        with self.assertRaises(ValueError):
            frame.calculate(PORTAL, dict(options, site=dict(site, irregular=True)), "V1")

    def test_two_storeys_lateral_split_and_separate_wind(self):
        site = dict(
            zone=2,
            soil="C",
            region="COAST",
            systemx="STEEL",
            rx=3,
            plan=1,
            elevation=1,
            importance=1,
            specific=False,
            sax=0,
            irregular=False,
        )
        bars = deepcopy(PORTAL)
        for bar in PORTAL:
            upper = deepcopy(bar)
            upper["name"] += "-2"
            for k in ("a", "b"):
                upper[k][1] += 3000
            bars.append(upper)
        system = frame.solve(bars, dict(O, site=site, storage=True))[1]
        eq = system["seismic"]
        self.assertAlmostEqual(sum(q["force"] for q in eq["rows"]), eq["base"])
        self.assertGreater(eq["rows"][1]["force"], eq["rows"][0]["force"])
        self.assertAlmostEqual(sum(system["cases"][-1]["reactions"][::3]) / -1000, eq["base"], places=5)
