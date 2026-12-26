"""Synthetic documents only. No project or product qualification."""

from math import pi
import numpy as np
import unittest
import test_cap_proof as fixture
from analytical_addon import (
    metal_layout_proof as proof,
    metal_cap_cloud as cloud,
    metal_cap_faces as faces,
)

PID = "11111111-1111-4111-8111-111111111111"
SRC = dict(id="22222222-2222-4222-8222-222222222222", version=5, digest="a" * 64, name="synthetic.pdf")


def record(kind, **values):
    fields = [
        dict(field=k, value=v, unit=cloud.UNITS[kind][k], page=2, quote=str(v)) for k, v in values.items()
    ]
    row = (
        dict(thicknessM=10, designKPa=80, serviceKPa=40, retention=0.5)
        if kind == "soil"
        else dict(cycles=20, minKN=0, maxKN=610)
    )
    return dict(
        source=SRC.copy(),
        pages=[2],
        kind=kind,
        targets=["P1"] if kind == "soil" else ["S"],
        fields=fields,
        rows=[dict(row, page=2, quote="simulated")],
        authorize=False,
    )


class CloudStudy(unittest.TestCase):
    def setUp(self):
        x = fixture.ProjectEvidence()
        x.setUp()
        self.x = x
        self.soil = record("soil", report="X", efficiency=0.7, cyclicBasis="B", blockDesignKN=1000)
        self.test = record(
            "test",
            product="Product",
            lot="L",
            protocol="A",
            report="Y",
            freeMM=550,
            designKN=800,
            residualKN=700,
            slipMM=0.1,
            qualification="Q",
            headMM=110,
            penetrationMM=315,
            fcMPa=x.o["fc"],
            **proof.hardware(x.g)
        )
        self.demand = record("demand", requiredProtocol="A", demandSource="S", slipLimitMM=0.2)

    def test_layers_are_scoped_and_cannot_grant_uplift(self):
        raw = cloud.merge(self.x.doc, [self.soil], PID)
        proof.validate(raw, self.x.g, self.x.ref, self.x.o, PID)
        d = cloud.resolve(raw, PID)
        self.assertFalse(d["soil"]["authorized"])
        self.assertEqual(d["piles"][1]["profile"], "Pendiente")
        self.assertAlmostEqual(
            proof.integrate(d["soil"]["profiles"]["Cloud-1"], 1000)["designKN"], 400 * pi
        )
        self.assertEqual(self.x.doc["soil"]["report"], "")
        self.assertRaises(ValueError, cloud.resolve, raw, SRC["id"])
        self.assertRaises(ValueError, cloud.merge, self.x.doc, [dict(self.soil, authorize=True)], PID)

    def test_separate_demand_and_qualification(self):
        x = self.x

        def audit(d):
            doc = cloud.resolve(d, PID)
            return proof.anchor_cycle(
                "S", doc["supports"]["S"], doc, x.g, x.o, np.array([[[0, 0, 609000]], [[0, 0, 0]]]), 240
            )

        base = cloud.merge(x.doc, [self.test], PID)
        self.assertTrue(audit(base)["issues"])
        complete = cloud.merge(base, [self.demand], PID)
        self.assertFalse(audit(complete)["issues"])
        partial = cloud.merge(complete, [dict(self.test, fields=self.test["fields"][:-1])], PID)
        self.assertTrue(audit(partial)["issues"])
        self.assertFalse(audit(complete)["issues"])
        self.test["rows"][0]["cycles"] = 19
        self.assertEqual(audit(cloud.merge(complete, [self.test], PID))["failed"], [1])

    def test_reject_wrong_citations_versions_and_targets(self):
        for entry in [
            dict(self.test, pages=[1]),
            dict(self.soil, targets=["S"]),
            dict(self.test, rows=[dict(self.test["rows"][0], minKN=-1)]),
            dict(self.test, fields=[dict(self.test["fields"][0], unit="kN")]),
            dict(self.test, source=dict(SRC, version=9)),
        ]:
            with self.assertRaises(ValueError):
                cloud.resolve(cloud.merge(self.x.doc, [entry, self.demand], PID), PID)

    def test_normals_and_hole(self):
        a = faces.section(100, 80, 20, [1, 0])
        np.testing.assert_allclose(a, [pi * (100**2 - 20**2), 4 * 80 * (100 - 20)])
        # At 45° both ellipses are complete when h >= R.
        self.assertAlmostEqual(faces.section(100, 125, 20, 0.5**0.5), a[0] * 2**0.5)
        v = {}
        faces.effective(v, [(90, 0, "strut", 2)], np.array([[0.0, 0.0, 100000.0]]), ["load"], 28, 100, 20)
        self.assertEqual(v["computed"]["case"], "strut")
        self.assertAlmostEqual(v["computed"]["areaMM2"], 8000)
