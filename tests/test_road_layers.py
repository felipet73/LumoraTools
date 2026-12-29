from copy import deepcopy
import unittest
from test_civil_geometry import geo, civil, root

road = civil.road_geometry
layers = road.road_materials


def read(rev):
    parts, _ = geo.landxml((root / f"Capas-R{rev}.xml").read_bytes())
    data = {p.key: p for p in parts}
    terrain = data["TIN/T1"]
    return data["CORRIDOR/C1"].civil["sections"], road.terrain(terrain.points, terrain.faces)


class LayerTests(unittest.TestCase):
    def test_areas_repeated_shapes_and_haul(self):
        for rev, width in ((1, 6), (2, 8)):
            sections, tin = read(rev)
            q = road.quantities(sections, tin)
            layers.breakdown(sections, q, {"layer/base": {"swell": 20, "ratio": 0.9, "km": 12}})
            items = {m["key"]: m for m in q["materials"]}
            self.assertEqual(q["layerSpans"], 2)
            self.assertAlmostEqual(q["layerVolume"], q["volume"])
            self.assertEqual(sections[0]["layers"]["base"]["shapes"], 2)
            self.assertAlmostEqual(items["layer/base"]["volume"], 3 * width)
            self.assertAlmostEqual(items["layer/base"]["haul"], 48 * width)
            self.assertAlmostEqual(items["layer/pave1"]["volume"], width)
            self.assertAlmostEqual(items["layer/subbase"]["volume"], 4 * width)
            self.assertTrue(all(m["complete"] for m in items.values()))
            self.assertAlmostEqual(items["cut"]["volume"], 5 * width)
            self.assertAlmostEqual(items["fill"]["volume"], 5 * width)

    def test_cut_is_bank_fill_is_compacted(self):
        factors = dict(swell=25, ratio=0.8, km=4)
        cut = layers.convert("cut", 8, factors)
        self.assertEqual((cut["bank"], cut["loose"], cut["compacted"], cut["haul"]), (8, 10, 6.4, 40))
        fill = layers.convert("fill", 8, factors)
        self.assertEqual((fill["bank"], fill["loose"], fill["compacted"], fill["haul"]), (10, 12.5, 8, 50))
        for bad in (dict(km=-1), dict(swell=-3), dict(ratio=0), dict(ratio=float("nan"))):
            with self.assertRaises(ValueError):
                layers.convert("fill", 10, bad)

    def test_missing_shape_changed_code_and_overlaps(self):
        src, tin = read(1)
        for reason in ("missing", "area", "transition"):
            s = deepcopy(src)
            if reason == "missing":
                del s[0]["layers"]
            elif reason == "transition":
                del s[0]["layers"]["base"]
            else:
                s[0]["layers"]["base"]["area"] += 3
            q = road.quantities(s, tin)
            layers.breakdown(s, q, {})
            self.assertEqual(q["layerSpans"], 1)
            self.assertEqual(q["intervals"][0]["layerWarning"], reason)
            self.assertAlmostEqual(q["layerVolume"], 24)
            self.assertFalse(any(m["complete"] for m in q["materials"] if m["key"].startswith("layer/")))
            self.assertTrue(next(m for m in q["materials"] if m["key"] == "cut")["complete"])

    def test_conversion_and_duplicate_codes(self):
        item = dict(code="Pavimento", area=1230000, shapes=2)
        self.assertAlmostEqual(layers.decode([item], 0.001)["pavimento"]["area"], 1.23)
        with self.assertRaises(ValueError):
            layers.decode([item, dict(item, code="PAVIMENTO")], 1)
