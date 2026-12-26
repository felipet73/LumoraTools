"""Manufacturer comparison uses synthetic evidence only."""

from copy import deepcopy
import unittest
from test_metal_anchor_transfer import trial
from analytical_addon import metal_cycle_compare as vendors, metal_cyclic as cycles


def candidate(base, part, manufacturer):
    ref = dict(id="20000000-0000-4000-8000-000000000002", digest="f" * 64, name="Example.pdf", version=1)
    refs = [
        dict(
            ref,
            kind=kind,
            citations=[dict(page=1, field=k, quote="SYNTHETIC", edited=False) for k in sorted(fields)],
        )
        for kind, fields in (("sheet", vendors.SHEET | {"designKN"}), ("test", vendors.TEST))
    ]
    info = dict(projectId="30000000-0000-4000-8000-000000000003", refs=refs)
    series = [dict(minKN=0, maxKN=800, cycles=10)]
    record = dict(
        product="Test",
        grade="X",
        report="Demo",
        lot="sample",
        manufacturer=manufacturer,
        testedManufacturer=manufacturer,
        protocol="demo",
        demand=series,
        test=deepcopy(series),
        slipLimitMM=0.5,
        slipMM=0.3,
        designKN=1100,
        residualKN=900,
        evidence=info,
    )
    record.update(cycles.detail(base)[part])
    record.update(testedProduct=record["product"])
    if part == "bolt":
        record.update(freeMM=8 * base["diameter"])
    else:
        record.update(requiredGrade="X")
    return dict(
        component=part,
        record=record,
        requiredProtocol="demo",
        demandSource="Demo",
        supports=[dict(name=base["name"], detail=cycles.review(deepcopy(base), {}, "Work")["detail"])],
    )


class Manufacturers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = trial(optimizeClosures=True, positionCoupler=True)
        cls.base["name"] = "A"

    def setUp(self):
        self.bases = {"A": deepcopy(self.base)}
        self.before = deepcopy(self.bases)
        self.options = [candidate(self.base, "bolt", m) for m in ("A", "B")]

    def compare(self, records=None):
        return vendors.compare(self.bases, "Work", records or {}, self.options)

    def test_same_demand_preserves_model_and_rejects_insufficient_test(self):
        self.options[0]["record"]["test"][0]["cycles"] = 8
        groups = self.compare()
        self.assertEqual(self.bases, self.before)
        p = dict(name="A", component="bolt", candidate=1)
        self.assertEqual(vendors.select(groups, self.options, [p]), [self.options[1]])
        self.assertRaises(ValueError, vendors.select, groups, self.options, [dict(p, candidate=0)])
        self.assertRaises(ValueError, vendors.select, groups, self.options, [dict(p, candidate=12)])
        self.assertRaises(ValueError, vendors.select, groups, self.options, [dict(p, candidate=True)])

    def test_mismatched_demand_blocks_whole_pair(self):
        self.options[1]["record"]["slipLimitMM"] = 0.8
        self.assertTrue(self.compare()[0]["issues"])
        self.options.pop()
        self.assertTrue(
            self.compare(
                {
                    "A": dict(
                        detail=self.options[0]["supports"][0]["detail"],
                        protocol={"bolt": "different"},
                        bolt=self.options[0]["record"],
                        demandSource="Demo",
                    )
                }
            )[0]["issues"]
        )

    def test_document_mismatch_or_missing_provenance(self):
        item = self.options[0]["record"]
        for field, wrong in (
            ("testedProduct", "YYY"),
            ("testedManufacturer", "B"),
            ("testedGrade", "ZZZ"),
            ("testedDiameterMM", 1),
        ):
            original = item.get(field)
            item[field] = wrong
            self.assertTrue(self.compare()[0]["options"][0]["issues"], field)
            if original is None:
                del item[field]
            else:
                item[field] = original
            self.assertFalse(self.compare()[0]["options"][0]["issues"])
        item["evidence"]["refs"].pop()
        self.assertTrue(self.compare()[0]["options"][0]["issues"])

    def test_other_sleeve_is_not_a_drop_in_replacement(self):
        self.options = [candidate(self.base, "sleeve", m) for m in ("A", "B")]
        self.options[1]["record"].update(product="New", testedProduct="New")
        a, b = self.compare()[0]["options"]
        self.assertFalse(a["issues"])
        self.assertTrue(b["redesign"])
        self.assertTrue(b["issues"])
        self.assertFalse(b["reviewOnly"])
        alt = self.options[1]["record"]
        refs = alt["evidence"]["refs"][0]
        refs["citations"].extend(
            dict(page=1, field=k, quote="SYNTHETIC", edited=False) for k in ("outerMM", "lengthMM")
        )
        self.assertTrue(self.compare()[0]["options"][1]["reviewOnly"])
        self.assertRaises(
            ValueError,
            vendors.select,
            self.compare(),
            self.options,
            [dict(name="A", component="sleeve", candidate=1)],
        )
        for field, value in (
            ("protocol", "different"),
            ("outerMM", 49),
            ("diameterMM", 28),
            ("slipMM", 2),
            ("residualKN", 50),
        ):
            previous = alt[field]
            alt[field] = value
            self.assertFalse(self.compare()[0]["options"][1]["reviewOnly"], field)
            alt[field] = previous
