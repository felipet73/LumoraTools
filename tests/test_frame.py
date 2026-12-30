"""Analytical checks and exchange invariants independent of the Blender UI."""

import json
import math
import sys
import unittest
from importlib import import_module
from io import BytesIO
from pathlib import Path
from types import ModuleType
from zipfile import ZipFile

import numpy as np

pkg = ModuleType("analytical_addon")
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[pkg.__name__] = pkg
geo = import_module(pkg.__name__ + ".frame_geometry")
fe = import_module(pkg.__name__ + ".frame_solver")
exchange = import_module(pkg.__name__ + ".frame_exchange")
csi = import_module(pkg.__name__ + ".frame_csi")
SITE = dict(
    soil="D",
    zone=4,
    region="ANDES",
    importance=1.0,
    plan=1.0,
    elevation=1.0,
    systemx="RC",
    systemy="WALL",
    rx=8,
    ry=5,
    specific=False,
    sax=0.0,
    say=0.0,
)


def part(name, kind, x, y, z, b, h, d, **kw):
    return dict(
        name=name, kind=kind, lo=[x - b / 2, y - h / 2, z - d / 2], hi=[x + b / 2, y + h / 2, z + d / 2], **kw
    )


def bay():
    parts = []
    for x in (0, 6):
        for y in (0, 4):
            parts.extend(
                [
                    part(f"C{x}{y}", geo.COLUMN, x, y, 1.5, 0.4, 0.4, 3),
                    part(f"Z{x}{y}", geo.FOOTING, x, y, -0.25, 2, 2, 0.5),
                ]
            )
        parts.append(part(f"V{x}", geo.BEAM, x, 2, 2.75, 0.3, 3.6, 0.5))
    for y in (0, 4):
        parts.append(part(f"B{y}", geo.BEAM, 3, y, 2.75, 5.6, 0.3, 0.5))
    parts.append(part("L", geo.SLAB, 3, 2, 2.9, 6, 4, 0.2, live=2))
    return parts


class Geometry(unittest.TestCase):
    def test_face_connections_and_tributaries(self):
        m = geo.generate(bay())
        self.assertEqual(len(m["nodes"]), 8)
        self.assertEqual(len(m["bars"]), 8)
        self.assertEqual(sum(bool(n["support"]) for n in m["nodes"]), 4)
        self.assertEqual(sorted(b["area"] for b in m["bars"]), [0, 0, 0, 0, 4, 4, 8, 8])
        self.assertAlmostEqual(m["slabs"]["L"]["area"], 24)
        self.assertFalse(m["warnings"])
        self.assertEqual(m, geo.generate(list(reversed(bay()))))

    def test_one_way_and_actual_overhang(self):
        p = bay()
        p[-1].update(distribution="X", lo=[-0.1, 0.0, 2.8])
        m = geo.generate(p)
        self.assertAlmostEqual(sum(b["area"] for b in m["bars"]), 24.4)
        self.assertEqual([round(b["area"], 1) for b in m["bars"] if b["area"]], [12.2, 12.2])

    def test_split_T_and_cross(self):
        p = bay() + [
            part("A", geo.BEAM, 3, 2, 2.75, 0.25, 3.7, 0.5),
            part("H", geo.BEAM, 3, 2, 2.75, 5.7, 0.25, 0.5),
        ]
        m = geo.generate(p)
        self.assertEqual(len(m["bars"]), 16)
        cross = next(n for n in m["nodes"] if n["xyz"] == [3, 2, 3])
        self.assertEqual(sorted(cross["members"]), ["A", "A", "H", "H"])
        self.assertAlmostEqual(sum(x["area"] for x in m["bars"]), 24)

    def test_incomplete_grid_rejected_or_alerted(self):
        for parts, error in [
            (bay() + [dict(bay()[-1], name="Duplicate")], "superpuestas"),
            (bay() + [dict(bay()[0], name="Duplicate")], "superpuestos"),
            (bay() + [part("Orphan", geo.COLUMN, 11, 11, 1, 0.4, 0.4, 2)], "desconectado"),
            ([p for p in bay() if p["kind"] != geo.FOOTING], "apoyos"),
            ([bay()[0], bay()[1], bay()[-1]], "vigas opuestas"),
            (bay() + [dict(bay()[1], name="Duplicate")], "Dos zapatas"),
        ]:
            with self.subTest(error):
                with self.assertRaisesRegex(ValueError, error):
                    geo.generate(parts)
        m = geo.generate([p for p in bay() if p["kind"] != geo.FOOTING], assume=True)
        self.assertEqual(len(m["warnings"]), 4)

    def test_single_missing_footing_requires_confirmation(self):
        p = [item for item in bay() if item["name"] != "Z00"]
        with self.assertRaisesRegex(ValueError, "Base libre"):
            geo.generate(p)
        p[0]["support"] = "FREE"
        self.assertTrue(any("Extremo libre" in w for w in geo.generate(p)["warnings"]))

    def test_splitting_a_continuous_column(self):
        p = bay()
        p[0]["hi"][2] = 6
        m = geo.generate(p)
        col = [b for b in m["bars"] if b["name"] == "C00"]
        self.assertEqual(len(col), 2)
        self.assertEqual(col[0]["j"], col[1]["i"])
        self.assertTrue(any("libre" in w for w in m["warnings"]))

    def test_invalid_input(self):
        for bad in [{"live": float("nan")}, {"fc": 60}, {"density": 0}]:
            p = bay()
            p[-1].update(bad)
            with self.assertRaises(ValueError):
                geo.generate(p)


class Analysis(unittest.TestCase):
    def test_single_fixed_column_axial_gravity_and_lateral(self):
        p = [part("C", geo.COLUMN, 0, 0, 2, 0.3, 0.5, 4, support="FIXED", fixed=20)]
        m = fe.solve(geo.generate(p), SITE)
        L = 4.0
        E = 4700000 * math.sqrt(28)
        A = 0.3 * 0.5
        base, tip = m["nodes"]
        self.assertAlmostEqual(base["reactions"][2][0], 20 + A * L * 24)
        self.assertAlmostEqual(tip["displacements"][2][0], -(20 + A * L * 24 / 2) * L / (E * A))
        for i, I in enumerate([0.5 * 0.3**3 / 12, 0.3 * 0.5**3 / 12]):
            H = tip["earthquake"][i]
            self.assertGreater(H, 0)
            self.assertAlmostEqual(base["reactions"][i][5 + i], -H)
            self.assertAlmostEqual(abs(base["reactions"][4 - i][5 + i]), L * H)
            self.assertAlmostEqual(tip["displacements"][i][5 + i], H * L**3 / (3 * E * I))
        self.assertLess(max(m["result"]["balance"]), 1e-7)

    def test_wind_reversal_and_balanced_base(self):
        m = fe.solve(
            geo.generate([part("C", geo.COLUMN, 0, 0, 2, 0.4, 0.4, 4, support="FIXED", wx=20, wy=-10)])
        )
        cases = m["result"]["cases"]
        self.assertIn("4 WX+", cases)
        self.assertIn("6 WY−", cases)
        base = np.array(m["nodes"][0]["reactions"])
        self.assertAlmostEqual((base @ cases["3 WX+"])[0], -10)
        self.assertAlmostEqual((base @ cases["4 WX−"])[4], 80)
        self.assertAlmostEqual((base @ cases["6 WY−"])[3], 40)
        self.assertFalse(any(sum(abs(v) for v in row[5:]) > 1 for row in cases.values()))

    def test_pin_mechanism_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "inestable"):
            fe.solve(geo.generate([part("C", geo.COLUMN, 0, 0, 1.5, 0.4, 0.4, 3, support="PIN")]))

    def test_fixed_ended_uniform_beam(self):
        m = geo.generate(bay()[:-1])
        # Independent benchmark with both beam ends fixed.
        for n in m["nodes"]:
            n["support"] = "FIXED"
        fe.solve(m)
        b = next(x for x in m["bars"] if x["name"] == "B0")
        q, L = b["weight"], 6
        a = fe.cuts(b, np.eye(len(fe.CASES))[0])
        self.assertEqual(len(a), 3)
        self.assertAlmostEqual(abs(a[0][3]), q * L / 2)
        self.assertAlmostEqual(a[0][5], q * L**2 / 12)
        self.assertAlmostEqual(a[1][1], 0)
        self.assertAlmostEqual(a[1][0], L / 2)
        self.assertAlmostEqual(a[1][5], -q * L**2 / 24)

    def test_energy_symmetry_rigid_and_flexible(self):
        for rigid in (True, False):
            m = fe.solve(geo.generate(bay()), SITE, rigid=rigid)
            # Slab, four columns including corner overlap and four clear-length beams.
            D = 24 * (
                24 * 0.2
                + 4 * 0.4 * 0.4 * 3
                - 4 * 0.2 * 0.2 * 0.2
                + 2 * (5.6 + 3.6) * (0.3 * 0.5 - 0.15 * 0.2)
            )
            self.assertAlmostEqual(m["result"]["totals"][0], D)
            self.assertAlmostEqual(m["result"]["totals"][1], 48)
            for n in m["nodes"]:
                if n["support"]:
                    self.assertAlmostEqual(n["reactions"][2][0], D / 4)
                    self.assertAlmostEqual(n["reactions"][2][1], 12)
            self.assertLess(max(m["result"]["balance"]), 1e-8)
            for b in m["bars"]:
                k, t = fe.stiffness(b, 1.0)
                np.testing.assert_allclose(k, k.T)
                np.testing.assert_allclose(t @ t.T, np.eye(12))

    def test_asymmetric_slab_retains_load_and_equilibrium(self):
        p = bay()
        p[-1].update(usage="LIGHT", roof=2, hail=1, rain=2.5)
        p[0].update(fixed=140)
        m = fe.solve(geo.generate(p), SITE, rigid=True)
        self.assertAlmostEqual(m["result"]["floors"][0]["storageWeight"], 36)
        self.assertIn("2 R", m["result"]["cases"])
        self.assertIn("5 EX−", m["result"]["cases"])
        self.assertLess(max(m["result"]["balance"]), 1e-7)
        self.assertGreater(m["result"]["floors"][0]["x"]["drift"], 0)


def example():
    m = fe.solve(geo.generate(bay()), SITE)
    m.update(format="lumora-frame/1", input=dict(parts=bay()), basis=[1.0, 0.0])
    return m


class Exchange(unittest.TestCase):
    def test_ifc_graph_and_native_loads(self):
        import ifcopenshell as ifc
        import ifcopenshell.validate as validate

        m = example()
        f = ifc.file.from_string(exchange.export(m, "ifc").decode())
        log = validate.json_logger()
        validate.validate(f, log)
        self.assertFalse(log.statements, log.statements[:1])
        for kind, count in {
            "IfcStructuralAnalysisModel": 1,
            "IfcStructuralPointConnection": 8,
            "IfcStructuralCurveMember": 8,
            "IfcRelConnectsStructuralMember": 16,
            "IfcStructuralLoadCase": 4,
            "IfcStructuralPointReaction": 16,
            "IfcBoundaryNodeCondition": 4,
            "IfcRelAssignsToProduct": 12,
            "IfcBeam": 4,
        }.items():
            self.assertEqual(len(f.by_type(kind)), count, kind)
        total = sum(n.AppliedLoad.ForceZ for n in f.by_type("IfcStructuralPointReaction"))
        self.assertAlmostEqual(total, 1000 * sum(m["result"]["totals"]), places=4)

    def test_comparison_checks_and_does_not_overwrite(self):
        m = example()
        p = exchange.exchange_data(m)
        row = dict(id=p["nodes"][0]["id"], case="D", reaction=[0] * 6)
        data = dict(revision=p["revision"], rows=[row], source="External", units="kN,m,rad")
        original = json.dumps(m)
        res = exchange.compare(m, data)
        self.assertEqual(len(res["rows"]), 6)
        self.assertEqual(json.dumps(m), original)
        for patch in [
            dict(units="N"),
            dict(revision="old"),
            dict(rows=[row, row]),
            dict(rows=[dict(row, reaction=[math.inf] * 6)]),
        ]:
            with self.assertRaises(ValueError):
                exchange.compare(m, {**data, **patch})

    def test_bundle_inert_labels(self):
        m = example()
        m["warnings"].append("</script><script>alert(1)</script>")
        with ZipFile(BytesIO(exchange.export(m, "zip"))) as z:
            self.assertIsNone(z.testzip())
            self.assertIn("frame_csi.py", z.namelist())
            self.assertIn("frame_opensees.py", z.namelist())
            self.assertEqual(len(json.loads(z.read("frame.json"))["bars"]), 8)
            self.assertNotIn(b"</script><script>", z.read("memoria.html"))

    def test_three_sources_tolerances_coverage_and_replacement(self):
        m = example()
        key = m["nodes"][0]["id"]
        ref = [a[0] for a in m["nodes"][0]["reactions"]]
        packet = dict(source="ETABS", revision=exchange.revision(m), units="kN,m,rad",
                      rows=[dict(id=key, case="D", reaction=ref)])
        m["comparison"] = exchange.review(m, packet)
        changed = dict(packet, source="OpenSees 3.8",
                       rows=[dict(id=key, case="D", reaction=[ref[0] + 12, *ref[1:]])])
        study = m["comparison"] = exchange.review(m, changed)
        self.assertEqual(study["sources"], ["Blender", "OpenSees 3.8", "ETABS"])
        self.assertEqual([r["outside"] for r in study["stats"]], [1, 0, 1])
        for stats in study["stats"]:
            self.assertEqual(stats["compared"], 6)
            self.assertGreater(stats["missing"], 0)
        self.assertEqual(study["stats"][2]["worst"]["field"], "Fx")
        self.assertAlmostEqual(study["stats"][2]["worst"]["delta"], -12)
        with ZipFile(BytesIO(exchange.export(m, "zip"))) as z:
            csv = z.read("comparacion.csv").decode("utf-8-sig")
            self.assertIn("PENDIENTE", csv)
            self.assertIn("REVISAR", csv)
            self.assertIn("OpenSees,ETABS", csv)
            self.assertIn('id="reviewFilters"', z.read("memoria.html").decode())
        updated = exchange.review(m, dict(changed, source="OpenSees 3.9"), dict(study["limits"], kN=15))
        self.assertEqual(len(updated["reports"]), 2)
        self.assertEqual(sum(s["outside"] for s in updated["stats"]), 0)
        self.assertEqual(study["stats"][0]["outside"], 1)
        m["input"]["version"] = "changed"
        with self.assertRaises(ValueError):
            exchange.review(m, packet)
        current = exchange.review(m, dict(packet, revision=exchange.revision(m)))
        self.assertEqual(current["sources"], ["Blender", "ETABS"])

    def test_partial_sections_and_drift_require_complete_observations(self):
        m = example()
        s = dict(id=m["bars"][0]["id"], case="D", station=0.5, values=[0] * 6)
        rows = [dict(id=n["id"], case="D", displacement=[0] * 6) for n in m["nodes"] if not n["support"]]
        packet = dict(revision=exchange.revision(m), source="ETABS", units="kN,m,rad",
                      convention="lumora-local-positive/1", rows=rows, sections=[s])
        for patch in (dict(convention=""), dict(sections=[s, s]), dict(sections=[dict(s, station=0.2)]),
                      dict(sections=[dict(s, values=[True] * 6)]), dict(sections=[dict(s, id="absent")])):
            with self.assertRaises(ValueError):
                exchange.review(m, dict(packet, **patch))
        result = exchange.compare(m, packet)["rows"]
        self.assertEqual(sum(r["kind"] == "drift" for r in result), 2)
        self.assertEqual(sum(r["kind"] == "section" for r in result), 6)
        rows.pop()
        result = exchange.compare(m, packet)["rows"]
        self.assertFalse(any(r["kind"] == "drift" or r["case"] == "Servicio D+L" for r in result))

    def test_modal_flexibility_and_limits(self):
        spec = dict(masses=[4, 1])
        periods = fe.periods(spec, [[0.25, 0.0], [0.0, 0.25]])
        self.assertAlmostEqual(periods[0], 2 * math.pi)
        self.assertAlmostEqual(periods[1], math.pi)
        for invalid in ([[0, 1], [0, 1]], [[1, 0], [0, -1]], [[0]], [[math.inf, 0], [0, 1]]):
            with self.assertRaises(ValueError):
                fe.periods(spec, invalid)
        m = example()
        data = exchange.exchange_data(m)
        self.assertNotIn("periods", data["modal"])
        with self.assertRaises(ValueError):
            exchange.review(m, dict(source="ETABS", units=data["units"], revision=data["revision"],
                                    rows=[dict(id=m["nodes"][0]["id"], case="D", reaction=[0]*6)],
                                    modal=dict(data["modal"], masses=[]), flexibility=[]))
        spec = fe.modal_spec([dict(ids=range(25), dead=25, storageWeight=0, shares=[0.04]*25)])
        self.assertEqual(len(spec["dofs"]), 50)
        self.assertAlmostEqual(sum(spec["masses"]), 50 / 9.80665)

    def test_csi_face_axes_and_ambiguous_stations(self):
        class Api:
            class Results:
                @staticmethod
                def FrameForce(name, *args):
                    return (4, [name]*4, [0, 2, 2, 4], ["e"]*4, [0]*4, ["LM_D"]*4, [""]*4, [0]*4,
                            *[[i]*4 for i in range(1, 7)], 0)

        for axis, expected in [(0, [1, -3, 2, 4, -6, 5]), (2, [1, 3, -2, 4, 6, -5])]:
            bar = dict(length=4, axis=axis, id="bar")
            rows = list(csi.section_forces(Api(), bar, "B1", "LM_D", "D"))
            self.assertEqual([r["station"] for r in rows], [0, 1])
            self.assertEqual(rows[0]["values"], expected)

    def test_csi_commands_with_fake_interfaces(self):
        calls = []

        class Endpoint:
            def __init__(self, path=""):
                self.path = path

            def __getattr__(self, key):
                return Endpoint(self.path + "." + key)

            def __call__(self, *args):
                calls.append((self.path, args))
                if self.path.endswith("SetCaseSelectedForOutput"):
                    self.__class__.case = args[0]
                if self.path.endswith("FrameForce"):
                    assert len(args) == 16
                    return (1, [args[0]], [0], ["beam"], [0], [self.case], [""], [0],
                            *[[i] for i in range(6)], 0)
                if self.path.endswith(("JointDispl", "JointReact")):
                    assert len(args) == 14
                    if self.case.startswith("LM_FLEX_"):
                        i = int(self.case.split("_")[-1]) - 1
                        j, axis = data["modal"]["dofs"][i]
                        return (1, [args[0]], [args[0]], [self.case], [""], [0],
                                *[[float(k == axis and args[0] == names[j])] for k in range(6)], 0)
                    return (1, [args[0]], [args[0]], [self.case], [""], [0], *[[i] for i in range(6)], 0)
                if self.path.endswith("AddCartesian"):
                    return args[4], 0
                if self.path.endswith("AddByPoint"):
                    return args[4], 0
                return 0

        data = exchange.exchange_data(example())
        names, patterns = csi.build(Endpoint(), data, "SAP2000")
        self.assertEqual(len(names), 8)
        self.assertEqual(set(patterns), {0, 1, 5, 6})
        self.assertEqual(sum(name.endswith(".AddByPoint") for name, args in calls), 8)
        self.assertTrue(all(args[2] == 0.0 for name, args in calls if name.endswith(".LoadPatterns.Add")))
        self.assertTrue(any(name.endswith("SetLoadDistributed") for name, args in calls))
        external = csi.extract(Endpoint(), data, "SAP2000", names, patterns)
        self.assertEqual(len(external["rows"]), 32)
        self.assertEqual(external["rows"][0]["reaction"], list(range(6)))
        self.assertEqual(exchange.compare(example(), external)["count"], 32)
        frames = []
        names, patterns = csi.build(Endpoint(), data, "ETABS", frames)
        self.assertEqual(len(frames), 8)
        self.assertEqual(sum(name.endswith(".SetOutputStations") for name, args in calls), 8)
        external = csi.extract(Endpoint(), data, "ETABS", names, patterns, frames)
        self.assertEqual(len(external["sections"]), 32)
        stats = exchange.review(example(), external)["stats"][0]
        # The identity flexibility from this fake has repeated modes.
        self.assertEqual(stats["compared"], (8 * 6 + 4 * 6 + 8 * 6 + 2) * 5)
        self.assertEqual(stats["missing"], 2 * 8 * 6 * 5 + 8)  # Keep the entire repeated eigenspace.
        self.assertIn("flexibility", external)
        with self.assertRaises(RuntimeError):
            csi.call(lambda: 1)
