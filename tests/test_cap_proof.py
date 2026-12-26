"""Verification fixtures only. No commercial or soil qualification is implied."""

import json
import unittest
from math import pi
import numpy as np
from test_metal_layout import BRACED
from analytical_addon import metal_layout_proof as proof


class ProjectEvidence(unittest.TestCase):
    def test_optional_jackets_bound_to_project(self):
        previous = self.doc.copy()
        previous.pop("jackets")
        proof.validate(previous, self.g, self.ref, self.o)
        self.doc["jackets"]["gapMM"] = 7.5
        proof.validate(self.doc, self.g, self.ref, self.o)
        with self.assertRaises(ValueError):
            proof.validate(self.doc, self.g, self.ref, dict(self.o, cycleProject="Other"))
        self.doc["jackets"]["tests"]["unknown"] = {}
        with self.assertRaises(ValueError):
            proof.validate(self.doc, self.g, self.ref, self.o)

    def setUp(self):
        self.g = dict(
            depth=1200,
            diameter=63.5,
            piles=[[0, 0], [0, 1], [1, 0]],
            supports={"S": dict(anchors=[[0, 0]])},
            breakout=dict(mode="CAP", head=110, penetration=315),
        )
        self.o = dict(
            BRACED,
            cycleProject="Demo",
            pileTie=True,
            pileEfficiency=0.8,
            pileD=1000,
            pileLength=10,
            pileC=1000,
            pileT=1000,
            pileV=1000,
            pileCs=500,
            pileVs=500,
            pileTs=500,
            blockC=5000,
            blockT=500,
            blockV=1000,
        )
        self.ref = {"S": dict(xy=[10, 20])}
        self.doc = proof.template(self.g, self.ref, self.o)

    def test_binding_and_invalid_input(self):
        proof.validate(proof.read(json.dumps(self.doc)), self.g, self.ref, self.o)
        self.assertRaises(ValueError, proof.read, '{"schema":0,"schema":1}')
        self.assertRaises(
            ValueError, proof.validate, self.doc, self.g, self.ref, dict(self.o, cycleProject="Other")
        )
        self.assertRaises(ValueError, proof.validate, self.doc, dict(self.g, depth=1300), self.ref, self.o)
        self.doc["soil"]["profiles"]["A"][0]["retention"] = 1.1
        self.assertRaises(ValueError, proof.validate, self.doc, self.g, self.ref, self.o)

    def test_layer_reduction_and_group_governing(self):
        r = dict(layout=self.g, cases=2, pileD=1000, metrics=dict(pilePeak=None))
        self.doc["soil"].update(
            report="Synthetic",
            cyclicBasis="Test",
            authorized=True,
            efficiency=0.9,
            blockDesignKN=120,
            blockServiceKN=150,
            profiles={
                "A": [
                    dict(thicknessM=5, designKPa=20, serviceKPa=8, retention=0.5),
                    dict(thicknessM=5, designKPa=10, serviceKPa=6, retention=0.6),
                ]
            },
        )
        loads = np.zeros((3, 3, 3))
        loads[:, :, 2] = np.array([[-100, -60, 300], [0, -150, 200], [-20, 0, 50]]) * 1000
        loads[1, 1, 0] = 300000

        def calculate():
            return proof.geotech(self.doc, r, self.o, loads, ["A", "B", "D"])

        a = calculate()
        self.assertAlmostEqual(a["design"]["piles"][0]["capacityKN"], pi * 80 * 0.8)
        self.assertAlmostEqual(a["service"]["piles"][0]["capacityKN"], pi * 38 * 0.8)
        self.assertEqual(a["design"]["totalKN"], 160)
        self.assertAlmostEqual(a["design"]["blockRatio"], 160 / 120)
        self.assertAlmostEqual(a["design"]["interaction"]["ratio"], 150 / (pi * 80 * 0.8) + 300 / 800)
        self.assertTrue(a["issues"])
        self.doc["soil"]["profiles"]["A"][0]["thicknessM"] = 2
        self.assertIsNone(calculate()["design"]["piles"][0]["ratio"])
        self.doc["soil"]["profiles"]["A"][0]["thicknessM"] = 5
        self.o["pileTie"] = False
        self.assertTrue(any("habilitar" in x for x in calculate()["issues"]))

    def test_nodal_envelopes_do_not_sum_unrelated_forces(self):
        external = np.zeros((2, 3, 3))
        external[1, 0, 2] = 105000
        nodes = proof.node_forces(
            np.array([[0, 1], [1, 2]]), np.array([[101.0, 21.0], [10.0, 90.0]]), external, ["A", "B"]
        )
        self.assertEqual(nodes, [(105, "B"), (101, "A"), (90, "B")])
        n = proof.face(nodes[1], 10000, 20000, 25)
        self.assertAlmostEqual(n["ratio"], 101000 / (0.75 * 0.85 * 0.60 * 25 * 10000))
        nodes = [dict(n), dict(n)]
        proof.footprints(nodes, 50, np.array([[np.inf, 100], [100, np.inf]]), np.array([300, 300]))
        self.assertTrue(all(row["outside"] and row["ratio"] is None for row in nodes))

    def test_embedment_protocol_and_test_blocks(self):
        v = self.doc["supports"]["S"]
        c = v["cycle"]
        c.update(qualification="Synthetic", requiredProtocol="A", demandSource="Demands")
        seq = [dict(cycles=12, minKN=0, maxKN=610)]
        c["bolt"].update(
            product="F",
            lot="L",
            report="T",
            protocol="A",
            freeMM=600,
            designKN=900,
            residualKN=700,
            slipMM=0.2,
            slipLimitMM=0.3,
            demand=seq,
            test=[dict(seq[0])],
        )
        loads = np.zeros((2, 1, 3))
        loads[1, 0, 2] = 609000

        def review():
            return proof.anchor_cycle("S", v, self.doc, self.g, self.o, loads, 240)

        self.assertFalse(review()["issues"])
        c["bolt"]["embedMM"] = 805
        c["bolt"]["test"][0]["cycles"] = 11
        c["bolt"]["slipMM"] = 0.5
        result = review()
        self.assertEqual(result["failed"], [1])
        self.assertGreater(result["ratio"], 1)
        self.assertTrue(any("empotramiento" in s for s in result["issues"]))
        c["source"] = "project"
        self.assertTrue(review()["issues"])
