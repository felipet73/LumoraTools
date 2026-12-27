"""Independent shell grids, material removal, design trace and exports."""

import csv
from io import BytesIO
import unittest
from unittest.mock import Mock
from zipfile import ZipFile

import numpy as np

from test_frame import bay, part, fe, geo, exchange, csi, SITE
from analytical_addon import frame_surface_steel as steel, frame_stability


def surfaces(axis=0, combined=True, n=2):
    parts = bay() if combined else []
    if combined:
        parts[-1].update(shell=n, voids=[[4.0, 6.0, 2.0, 4.0], [1.0, 2.0, 1.0, 2.0]])
    wall = part(
        "M",
        geo.WALL,
        3,
        0,
        1.5,
        4,
        0.2,
        3,
        support="FIXED",
        openings=[[1.5, 2.5, 0.0, 2.0]],
        shell=n,
        wx=25,
        wy=12,
        fixed=10,
    )
    parts.append(wall)
    if axis:
        for p in parts:
            for k in ("lo", "hi"):
                p[k][0], p[k][1] = p[k][1], p[k][0]
        if combined:
            parts[-2].update(voids=[[2.0, 4.0, 4.0, 6.0], [1.0, 2.0, 1.0, 2.0]])
    m = fe.solve(geo.generate(parts), SITE, 0.5, 0.8, False)
    m.update(format="lumora-frame/1", input=dict(parts=parts), basis=[1, 0])
    return m


class Surfaces(unittest.TestCase):
    def test_wall_axes_net_gravity_and_storey_mass(self):
        for k in (0, 1):
            for n in (2, 4):
                m = surfaces(k, False, n)
                self.assertFalse(m["bars"])
                self.assertEqual({c["plane"] for c in m["shells"]}, {"YZ" if k else "XZ"})
                self.assertAlmostEqual(m["result"]["totals"][0], 58)
                (floor,) = m["result"]["floors"]
                self.assertAlmostEqual(floor["z"], 3)
                # Gross area 12, opening area 2, first moment of remaining material 16.
                self.assertAlmostEqual(floor["dead"], 16 * 0.2 * 24 / 3 + 10)
                self.assertTrue(all(m["nodes"][i]["xyz"][2] == 3 for i in floor["ids"]))
                self.assertLess(max(m["result"]["balance"]), 1e-7)
                self.assertIn("plateMap", exchange.export(m, "html").decode())

    def test_net_slab_no_load_on_missing_material(self):
        m = surfaces()
        self.assertAlmostEqual(m["slabs"]["L"]["area"], 19.0)
        self.assertAlmostEqual(m["result"]["totals"][1], 38.0)
        self.assertAlmostEqual(frame_stability.stories(m)[0]["P"], m["result"]["floors"][0]["dead"] + 38.0)
        pts = set()
        for c in m["shells"]:
            x, y, z = np.mean([m["nodes"][i]["xyz"] for i in c["nodes"]], axis=0)
            if c["plane"] == "XY":
                self.assertFalse(x > 4 and y > 2 or 1 < x < 2 and 1 < y < 2)
            else:
                self.assertFalse(2.5 < x < 3.5 and z < 2)
            pts.update(c["nodes"])
        self.assertEqual(len(m["nodes"]), len({tuple(n["xyz"]) for n in m["nodes"]}))
        self.assertTrue(any(set(m["nodes"][i]["members"]) >= {"M", "L"} for i in pts))

    def test_reject_invalid_geometry(self):
        for cut in ([[1, 2, 1, 2], [1, 3, 1, 3]], [[0, 7, 2, 3]], [[1, 1, 1, 2]]):
            parts = bay()
            parts[-1].update(shell=2, voids=cut)
            with self.assertRaises(ValueError):
                geo.generate(parts)

    def test_design_governing_load_and_face(self):
        m = surfaces()
        for draft in m["result"]["surfaceSteel"]:
            p = next(p for p in m["parts"] if p["name"] == draft["name"])
            self.assertEqual(len(draft["groups"]), 4)
            for g in draft["groups"]:
                c = m["shells"][g["cell"] - 1]
                self.assertEqual(c["id"], g["id"])
                np.testing.assert_allclose(
                    g["actions"], np.asarray(c["resultants"]) @ m["result"]["cases"][g["case"]], atol=1e-7
                )
                self.assertGreaterEqual(g["provided"], g["required"])
                self.assertAlmostEqual(g["required"], max(g["minimum"], g["demand"]))
            segments = list(steel.preview(p, draft))
            self.assertTrue(segments)
            for _, a, b in segments:
                for x, y, z in np.linspace(a, b, 21):
                    if draft["plane"] == "XY":
                        self.assertFalse(x > 4 and y > 2 or 1 < x < 2 and 1 < y < 2)
                    else:
                        self.assertFalse(2.5 < x < 3.5 and z < 2)

    def test_signed_interaction_and_unbuildable_mesh(self):
        m = surfaces(0, False)
        for c in m["shells"]:
            c["resultants"] = np.zeros((8, 9))
            c["resultants"][3, 0] = 12
            c["resultants"][5, 0] = 4
        (design,) = steel.design(m)
        lower, _, upper, _ = design["groups"]
        self.assertGreater(lower["demand"], upper["demand"])
        self.assertAlmostEqual(lower["demand"], 1.4 * 16 * 1e6 / (lower["lever"] * 0.9 * 420))
        m["parts"][0]["shellCover"] = 99
        (draft,) = steel.design(m)
        self.assertTrue(draft["pending"])
        self.assertFalse(draft["groups"])

    def test_csi_wall_properties_and_conventions(self):
        m = surfaces(1, False)
        data = exchange.exchange_data(m)
        api = Mock()
        api.PropArea.SetWall.return_value = api.PropMaterial.SetMaterial.return_value = 0
        api.PropMaterial.SetMPIsotropic.return_value = api.AreaObj.SetLocalAxes.return_value = 0
        api.PointObj.SetLoadForce.return_value = 0
        api.AreaObj.AddByPoint.side_effect = lambda n, pts, blank, sec, name: (pts, name, 0)
        names = csi.build_shells(api, data, "ETABS", [n["id"] for n in m["nodes"]], lambda k: k)
        self.assertEqual(len(names), len(m["shells"]))
        self.assertEqual(api.PropArea.SetWall.call_args.args[1:3], (1, 2))
        api.PropArea.SetSlab.assert_not_called()
        self.assertEqual(sum(p.get("wallGravity", 0) for p in data["nodes"]), 10.0)
        incoming = dict(
            source="ETABS",
            units=data["units"],
            revision=data["revision"],
            rows=[dict(id=m["nodes"][0]["id"], case="D", displacement=[0] * 6)],
            shellResults=[dict(id=m["shells"][0]["id"], case="D", values=[0] * 8)],
        )
        with self.assertRaises(ValueError):
            exchange.review(m, dict(incoming, shellConvention="lumora-xy-bottom/1"))
        self.assertIn(
            "Muu",
            {
                v["field"]
                for v in exchange.compare(m, dict(incoming, shellConvention=data["shellConvention"]))["rows"]
            },
        )

    def test_exchange_contains_surface_members_and_design(self):
        m = surfaces()
        with ZipFile(BytesIO(exchange.export(m, "zip"))) as z:
            ifc = z.read("portico.ifc").upper()
            self.assertEqual(ifc.count(b"IFCSTRUCTURALSURFACEMEMBER("), len(m["shells"]))
            rows = list(csv.DictReader(z.read("armado-laminas.csv").decode("utf-8-sig").splitlines()))
            self.assertEqual(len(rows), 8)
            self.assertTrue(all(row["revision"] == exchange.revision(m) for row in rows))
            self.assertTrue(all(None not in row and None not in row.values() for row in rows))
