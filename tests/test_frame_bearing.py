"""Contact geometry, force transfer and rigid-body kinematics of slab bearings."""

from copy import deepcopy
import unittest
from unittest.mock import Mock

import numpy as np

from test_frame import bay, exchange, fe, SITE
from test_frame_refine import window
from test_frame_surfaces import surfaces
from analytical_addon import frame_refine as ref, frame_opensees, frame_bearing


def building():
    data = window(local=True, bearings=True, limit=5000, steps=2, force=0.5, mm=0.001)
    data.update(parts=bay(), site=SITE)
    data["parts"][0].update(fixed=10, wx=2, wy=-5)
    data["parts"][-1].update(shell=2)
    return data


class Bearings(unittest.TestCase):
    def test_actual_clipped_footprint_and_void(self):
        data = building()
        data["parts"][-1].update(voids=[[4.0, 6.0, 2.0, 4.0]])
        m = ref.generate(data)
        faces = m["bearings"]["faces"]
        self.assertEqual({f["support"] for f in faces}, {"C00", "C04", "C60"})
        for f in faces:
            self.assertAlmostEqual(f["area"], 0.04)
            self.assertEqual(f["sections"], 1)
        self.assertFalse(any(n.get("master") is not None and n["xyz"][:2] == [6, 4] for n in m["nodes"]))

    def test_mesh_grading_preserves_net_contact(self):
        d = building()
        base = ref.generate(d)
        d["refinement"]["grading"] = 4
        graded = ref.generate(d)
        self.assertGreater(len(graded["nodes"]), len(base["nodes"]))
        frame_bearing.compatible(base, graded)
        self.assertNotEqual(exchange.revision(base), exchange.revision(graded))
        d["refinement"]["grading"] = 50
        with self.assertRaisesRegex(ValueError, "espesor"):
            ref.generate(d)

    def test_contact_clipped_by_small_void(self):
        d = building()
        d["parts"][-1].update(voids=[[0.1, 0.2, 0.1, 0.2]])
        m = ref.generate(d)
        face = next(f for f in m["bearings"]["faces"] if f["support"] == "C00")
        self.assertAlmostEqual(face["area"], 0.03)
        self.assertLess(max(fe.solve(m, design=False)["result"]["balance"]), 1e-7)

    def test_projection_and_work_in_both_diaphragms(self):
        for rigid in (True, False):
            m = ref.generate(building())
            fe.solve(m, SITE, rigid=rigid, design=False)
            self.assertLess(max(m["result"]["balance"]), 1e-7)
            self.assertLess(m["result"]["sparse"]["residual"], 1e-7)
            for n in m["nodes"]:
                if "master" in n:
                    origin = m["nodes"][n["master"]]
                    arm = np.subtract(n["xyz"], origin["xyz"])
                    ref_u = np.asarray(origin["displacements"])
                    actual = np.asarray(n["displacements"])
                    np.testing.assert_allclose(actual[3:], ref_u[3:], atol=1e-12)
                    np.testing.assert_allclose(
                        actual[:3], ref_u[:3] + np.cross(ref_u[3:].T, arm).T, atol=1e-12
                    )
            # The redistribution must preserve each load's six global resultants.
            for k in (0, 7, 8):
                result = np.zeros(6)
                count = 0
                for i, case, load in m["bearingLoads"]:
                    if k == case:
                        count += 1
                        result += load
                        result[3:] += np.cross(m["nodes"][i]["xyz"], load[:3])
                self.assertGreater(count, 3)
                np.testing.assert_allclose(result, 0, atol=1e-12)

    def test_column_nodal_work_unchanged(self):
        from unittest.mock import patch

        m = ref.generate(building())
        original = deepcopy(m)
        with patch.object(frame_bearing, "spread", return_value=None):
            fe.solve(original, SITE, design=False)
        fe.solve(m, SITE, design=False)
        for a, b in zip(m["nodes"], original["nodes"], strict=True):
            np.testing.assert_allclose(a["displacements"], b["displacements"], atol=1e-10)
        self.assertAlmostEqual(sum(f[2] for i, c, f in m["bearingLoads"] if c == 0 and f[2] < 0), -10)

    def test_wall_crown_loads_both_orientations(self):
        for axis in (0, 1):
            data = building()
            data["parts"] = surfaces(axis)["input"]["parts"]
            m = ref.generate(data)
            fe.solve(m, SITE, design=False)
            (crown,) = m["bearings"]["crowns"]
            self.assertAlmostEqual(crown["length"], 4)
            self.assertGreater(crown["nodes"], 2)
            self.assertAlmostEqual(sum(n.get("wallGravity", 0) for n in m["nodes"]), 10.0)
            np.testing.assert_allclose(np.sum([n["wind"] for n in m["nodes"]], axis=0), [25, 12])
            self.assertAlmostEqual(sum(n["xyz"][axis] * n.get("wallGravity", 0) for n in m["nodes"]), 30.0)
            (wall,) = [f for f in m["bearings"]["faces"] if f["support"] == "M"]
            self.assertGreater(wall["sections"], 1)
            self.assertAlmostEqual(wall["area"], 0.4)

    def test_same_zones_physical_area_and_gate(self):
        data = building()
        base = deepcopy(data)
        del base["refinement"]["bearings"]
        axis_model = ref.generate(base)
        self.assertNotIn("bearings", axis_model)
        initial = ref.generate(data)
        original = fe.solve(deepcopy(initial), SITE, design=False)
        m = ref.solve(initial)
        frame_bearing.compatible(original, m)
        r = m["result"]["refinement"]
        self.assertEqual([z["label"] for z in r["zones"]], [z["label"] for z in ref.regions(axis_model)])
        self.assertGreater(r["pending"], 0)
        self.assertEqual(m["result"]["surfaceSteel"], [])
        self.assertNotEqual(exchange.revision(m), exchange.revision(axis_model))
        self.assertIn("caras verdes", exchange.export(m, "html").decode())
        self.assertEqual(len(list(exchange.bearings_csv(m))), 5)
        m["bearings"]["faces"][0]["area"] *= 0.9
        with self.assertRaisesRegex(ValueError, "superficie"):
            ref._global(original, m, 0.05, data["refinement"])

    def test_transfer_in_opensees_packet(self):
        m = ref.generate(building())
        fe.solve(m, SITE, design=False)
        data = exchange.exchange_data(m)
        ops = Mock()
        frame_opensees.build(ops, data)
        self.assertEqual(ops.rigidLink.call_count, m["bearings"]["links"])
        self.assertGreater(ops.rigidLink.call_count, 0)
        frame_opensees.loading(ops, data, 7)
        total = np.zeros(6)
        for call in ops.load.call_args_list:
            i, *load = call.args
            total += load
            total[3:] += np.cross(data["nodes"][i - 1]["xyz"], load[:3])
        np.testing.assert_allclose(total, [2, 0, 0, 0, 6, 0], atol=1e-10)

    def test_offset_must_not_silently_use_wrong_contact(self):
        d = building()
        d["parts"][0]["eccentricity"] = [0.01, 0]
        with self.assertRaisesRegex(ValueError, "excéntrico"):
            ref.generate(d)
