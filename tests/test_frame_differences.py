"""Signed combinations, independent pair coverage and locations in the Blender view."""

from copy import deepcopy
import unittest

from test_frame import example, exchange, geo
from test_frame_surfaces import surfaces
from analytical_addon import frame_differences as diff


def packet(m, source):
    rows, sections = [], []
    for case in exchange.benchmark.active_cases(m):
        ref = exchange.benchmark._reference(m, case)
        for node in m["nodes"]:
            key = node["id"]
            row = dict(id=key, case=case, displacement=ref["displacement", key, None])
            if node["support"]:
                row["reaction"] = ref["reaction", key, None]
            rows.append(row)
        for bar in m["bars"]:
            for x in exchange.benchmark.STATIONS:
                key = bar["id"]
                sections.append(dict(id=key, case=case, station=x, values=ref["section", key, x]))
    return dict(
        units="kN,m,rad",
        source=source,
        convention="lumora-local-positive/1",
        revision=exchange.revision(m),
        rows=rows,
        sections=sections,
    )


class Differences(unittest.TestCase):
    def test_three_engines_signed_terms_and_partial_coverage(self):
        m = example()
        ref = packet(m, "OpenSees 3.8")
        m["comparison"] = exchange.review(m, ref)
        incoming = deepcopy(ref)
        incoming["source"] = "ETABS"
        support = m["nodes"][0]["id"]
        joint = next(n["id"] for n in m["nodes"] if not n["support"])
        for row in incoming["rows"]:
            if row["id"] == support and row["case"] == "EX":
                row["reaction"][2] += 7
            if row["id"] == joint and row["case"] == "L":
                row["displacement"][1] -= 0.05
        cut = next(r for r in incoming["sections"] if r["station"] == 0.5 and r["case"] == "D")
        cut["values"][4] += 100
        cut["values"][5] += 75
        study = exchange.review(m, incoming)
        self.assertEqual(study["sources"], ["Blender", "ETABS", "OpenSees 3.8"])
        plus, marks = diff.compare(m, study, "5 EX+", [0, 1])
        self.assertEqual(plus["outside"], 4)
        self.assertEqual(
            marks, {("reaction", support, None), ("displacement", joint, None), ("section", cut["id"], 0.5)}
        )
        self.assertEqual(plus["locations"], 3)
        self.assertEqual(plus["byKind"]["section"]["outside"], 2)
        self.assertEqual(diff.compare(m, study, "5 EX+", [0, 2])[0]["outside"], 0)
        for pair, delta in [([0, 1], -7), ([1, 2], 7)]:
            result, _ = diff.compare(m, study, "5 EX−", pair, "reaction")
            w = result["worst"]
            self.assertAlmostEqual(w["delta"], delta)
            self.assertAlmostEqual(w["b"] - w["a"], delta)
            self.assertAlmostEqual(w["limit"], 0.01 + max(abs(w["a"]), abs(w["b"])) * 0.01)
        service, _ = diff.compare(m, study, "Servicio D+L", [0, 1], "displacement")
        self.assertAlmostEqual(service["worst"]["delta"], -0.05)
        self.assertEqual(service["outside"], 1)
        self.assertEqual(diff.compare(m, study, "1", [0, 1], "displacement")[0]["outside"], 0)
        total = next(c for c in study["design"] if c["case"] == "5 EX+")
        self.assertEqual(total["stats"][0]["outside"], plus["outside"])
        self.assertEqual(total["stats"][0]["compared"], plus["compared"])
        csv = exchange.comparison_csv(m, study, design=True)
        next(csv)
        self.assertEqual(
            {r[2] for r in csv if r[1] == "5 EX+" and r[-1] == "REVISAR"},
            {"reaction", "displacement", "section"},
        )
        for row in incoming["rows"]:
            if row["case"] == "EX" and row["id"] == support:
                del row["reaction"]
        partial = exchange.review(m, incoming)
        result, marks = diff.compare(m, partial, "5 EX+", [0, 1], "reaction")
        self.assertEqual((result["missing"], result["outside"], marks), (6, 0, set()))
        self.assertEqual(diff.compare(m, partial, "5 EX+", [0, 2], "reaction")[0]["missing"], 0)
        self.assertEqual(diff.compare(m, partial, "2", [0, 1], "reaction")[0]["missing"], 0)

    def test_exact_limit_and_sign_cancellation(self):
        m = example()
        data = packet(m, "ETABS")
        support = m["nodes"][0]["id"]
        for row in data["rows"]:
            if row["id"] == support and row["case"] in ("D", "L"):
                row["reaction"][0] += 2 if row["case"] == "D" else -2
        limits = dict(exchange.benchmark.DEFAULTS, percent=0, kN=1.0)
        study = exchange.review(m, data, limits)
        self.assertEqual(diff.compare(m, study, "Servicio D+L", [0, 1])[0]["outside"], 0)
        self.assertEqual(diff.compare(m, study, "1", [0, 1])[0]["outside"], 1)
        for delta, expected in [(1, False), (1.01, True)]:
            _, _, d, allowed = next(exchange.benchmark.evaluate([0, delta], "kN", limits))
            self.assertEqual(abs(d) > allowed, expected)
        for case, pair in [("invented", [0, 1]), ("1", [1, 0]), ("1", [0, True])]:
            with self.assertRaises(ValueError):
                diff.compare(m, study, case, pair)

    def test_rotated_offset_axis_and_independent_shell_markers(self):
        m = example()
        m["basis"] = [0, 1]
        b = m["bars"][0]
        b["offset"] = [0.25, -0.15, 0]
        support = m["nodes"][b["i"]]
        point = ("section", b["id"], 0.5)
        keys = {
            point,
            ("section", b["id"], 0.0),
            ("reaction", support["id"], None),
            ("displacement", support["id"], None),
        }
        groups, locations = diff.geometry(m, keys, 0.1)
        xyz = [
            (a + c) / 2 + d
            for a, c, d in zip(m["nodes"][b["i"]]["xyz"], m["nodes"][b["j"]]["xyz"], b["offset"])
        ]
        for value, expected in zip(locations[point], geo.world(m, xyz)):
            self.assertAlmostEqual(value, expected / 0.1)
        self.assertEqual([len(coords) for _, coords, _ in groups], [2, 2, 96, 6])
        m = surfaces(0, False)
        c = m["shells"][0]
        groups, _ = diff.geometry(m, {("shell", c["id"], None)}, 1)
        self.assertEqual([(style, len(coords)) for style, coords, _ in groups], [("TRIS", 6), ("LINES", 8)])
