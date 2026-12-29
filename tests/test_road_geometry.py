"""Numerical controls for the metric road exchange. No Blender dependency."""

from copy import deepcopy
from collections import Counter
import unittest

from test_civil_geometry import civil, geo, root

road = civil.road_geometry


def pilot(revision=1):
    parts, _ = geo.landxml((root / f"Corredor-R{revision}.xml").read_bytes())
    src = {p.key: p for p in parts}
    tin = src["TIN/T1"]
    return src["CORRIDOR/C1"].civil["sections"], road.terrain(tin.points, tin.faces)


class RoadTests(unittest.TestCase):
    def closed(self, sections):
        pts, faces = road.mesh(*road.loft(sections))
        self.assertGreater(len(pts), 0)
        edges = Counter((a, b) for f in faces for a, b in zip(f, f[1:] + f[:1]))
        self.assertTrue(all(n == edges[(j, i)] == 1 for (i, j), n in edges.items()))
        for f in faces:
            self.assertEqual(len({tuple(pts[i]) for i in f}), 3)

    def test_clipped_tin_across_zero_and_revision(self):
        for rev, width in [(1, 6), (2, 8)]:
            sections, tin = pilot(rev)
            self.closed(sections)
            q = road.quantities(sections, tin)
            self.assertEqual(q["covered"], 2)
            self.assertAlmostEqual(q["volume"], width * 20 * 0.4, 6)
            self.assertAlmostEqual(q["cut"], width * 5)
            self.assertAlmostEqual(q["fill"], width * 5)
            self.assertEqual(q["intervals"][0]["fill"], 0)
            self.assertEqual(q["intervals"][1]["cut"], 0)
            plot = road.view(sections[1], tin, 0)
            self.assertEqual(plot["ground"][0][0][1], 2810)
            self.assertEqual(plot["pk"], 1010)

    def test_sign_change_inside_triangle(self):
        tin = road.terrain([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(2, 1, 0)])
        cut, fill = road.integrate([(0, 0, -1), (1, 0, 1), (0, 1, 1)], tin)
        self.assertAlmostEqual(cut, 1 / 24)
        self.assertAlmostEqual(fill, 5 / 24)

    def test_hole_even_if_double_coverage_hides_it(self):
        design = [(0, 0, 1), (2, 0, 1), (0, 1, 1)]
        points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        for n in [1, 2]:
            self.assertIsNone(road.integrate(design, road.terrain(points, [(0, 1, 2)] * n)))
        sections, _ = pilot()
        result = road.quantities(sections, road.terrain(points, [(0, 1, 2)]))
        self.assertIsNone(result["fill"])
        self.assertEqual(result["intervals"][1]["warning"], "coverage")
        self.assertAlmostEqual(result["volume"], 48)

    def test_incomplete_missing_or_disjoint_sections(self):
        sections, tin = pilot()
        self.assertIsNone(road.quantities(sections)["cut"])
        sections[2]["region"] = "another"
        self.assertEqual(road.quantities(sections, tin)["covered"], 1)
        sections[1]["datum"] = []
        result = road.quantities(sections, tin)
        self.assertIsNone(result["volume"])
        self.assertEqual(result["intervals"][0]["warning"], "section")

    def test_different_breaks_taper_and_zero_outer_edge(self):
        sections, tin = pilot()
        sections[0]["top"].pop(1)
        sections[0]["datum"].pop(1)
        sections[1]["datum"].pop(1)
        self.closed(sections)
        self.assertAlmostEqual(road.quantities(sections, tin)["volume"], 48)
        for s in sections:
            s["top"][0][-1] = s["datum"][0][-1]
        self.closed(sections)
        self.assertLess(road.quantities(sections, tin)["volume"], 48)
        sections[1]["top"][1][-1] -= 1
        self.assertIsNone(road.quantities(sections, tin)["volume"])

    def test_overlapping_regions_do_not_double_count(self):
        sections, tin = pilot()
        copy = deepcopy(sections)
        for s in copy:
            s["region"] = "different"
        q = road.quantities(sections + copy, tin)
        self.assertIsNone(q["volume"])
        self.assertEqual(q["covered"], 0)
        self.assertTrue(all(row["warning"] == "overlap" for row in q["intervals"]))

    def test_partial_totals_only_when_covered(self):
        sections, tin = pilot()
        sections[0]["datum"].pop()
        result = road.quantities(sections, tin)
        self.assertEqual(result["solid"], 1)
        self.assertAlmostEqual(result["volume"], 24)
        self.assertAlmostEqual(result["fill"], 30)
        self.assertAlmostEqual(result["cut"], 0)
