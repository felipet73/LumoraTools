"""Compatibility of surfaces, end conditions, modal correspondence and CSI call contract."""

import math
import unittest
from copy import deepcopy
from types import SimpleNamespace

import numpy as np

from test_frame import SITE, bay, csi, exchange, fe, geo
from analytical_addon import frame_interfaces as interfaces, frame_modes


class Homology(unittest.TestCase):
    def test_arm_release_and_continuous_cuts(self):
        parts = bay()
        parts[0]["released"] = [4, 11]
        parts[4].update(released=[4, 11], eccentricity=[0.1, -0.2])
        model = fe.solve(geo.generate(parts), SITE)
        beam = next(b for b in model["bars"] if b["name"] == parts[4]["name"])
        self.assertEqual(beam["offset"], [-0.1, 0, -0.2])
        self.assertLess(max(model["result"]["balance"]), 1e-6)
        for d in [4, 11]:
            self.assertFalse(any(beam["actions"][d]))
        parts[4]["released"] = [0]
        with self.assertRaises(ValueError):
            geo.generate(parts)

    def test_slab_conserves_weight_and_in_plane_rigid_body_energy(self):
        parts = bay()
        model = fe.solve(geo.generate(parts), SITE)
        parts[-1]["membrane"] = True
        new = fe.solve(geo.generate(parts), SITE)
        np.testing.assert_allclose(new["result"]["totals"], model["result"]["totals"])
        slab, = new["result"]["interfaces"]
        k = np.array(slab["stiffness"])
        self.assertEqual(np.linalg.matrix_rank(k), 5)
        np.testing.assert_allclose(k @ np.tile([3., 2.], 4), 0, atol=1e-7)
        self.assertFalse(any(slab["dead"]))
        self.assertFalse(np.allclose(new["result"]["modal"]["periods"], model["result"]["modal"]["periods"]))

    def test_unit_loads_redistribute_and_retain_restraint_force(self):
        data = dict(nodes=[dict(support="FIXED"), dict(support=None)], revision="r", active=["D"],
                    interfaces=[dict(dofs=[0, 6], delta=[[2, -2], [-2, 2]], dead=[0., 1.])],
                    modal=dict(dofs=[[1, 0]], masses=[1.]))
        def response(case):
            return [[0]*6, [0.25 if case == "LM_FLEX_1" else 0.5] + [0]*5]
        loads, extra, expected = interfaces.couple(data, response)
        self.assertAlmostEqual(extra["flexibility"][0][0], 1/6)
        self.assertAlmostEqual(expected["D"][6], 3/6)
        self.assertAlmostEqual(loads["D"][0][0], 1.)
        self.assertAlmostEqual(loads["D"][1][0], 0.)
        data["interfaces"][0]["delta"] = [[-4, 4], [4, -4]]
        with self.assertRaises(ValueError):
            interfaces.couple(data, response)

    def test_csi_second_solve_adds_corrections_without_erasing_original_loads(self):
        selected, loads, calls = [], [], []
        def motion(name, *args):
            v = 0.25 if selected[-1] == "LM_FLEX_1" else 0.5
            return (1, [name], [name], [selected[-1]], [""], [0], [v], *[[0.] for _ in range(5)], 0)
        results = SimpleNamespace(JointDispl=motion, Setup=SimpleNamespace(
            DeselectAllCasesAndCombosForOutput=lambda: 0,
            SetCaseSelectedForOutput=lambda case: selected.append(case) or 0))
        api = SimpleNamespace(Results=results, SetModelIsLocked=lambda flag: calls.append(flag) or 0,
                              PointObj=SimpleNamespace(SetLoadForce=lambda *args: loads.append(args) or 0),
                              File=SimpleNamespace(Save=lambda: calls.append("save") or 0),
                              Analyze=SimpleNamespace(RunAnalysis=lambda: calls.append("solve") or 0))
        data = dict(nodes=[dict(id="tip", support=None)], revision="rev", active=["D"], cases=["D"],
                    interfaces=[dict(dofs=[0], delta=[[4.]], dead=[0.])])
        extra, expected = csi.apply_interfaces(api, data, ["N1"], {0: "LM_D"})
        self.assertEqual(calls, [False, "save", "solve"])
        self.assertEqual(loads, [("N1", "LM_D", [-1., 0., 0., 0., 0., 0.], False)])
        self.assertEqual(extra, {"interfaceRevision": "rev"})
        self.assertAlmostEqual(expected["D"][0], .25)
        with self.assertRaises(ValueError):
            interfaces.check_motion(data, [dict(id="tip", case="D", displacement=[.5]*6)], expected)

    def test_csi_maps_bending_axes_and_offsets(self):
        calls = []
        def capture(*args):
            calls.append(args)
            return 0
        m = SimpleNamespace(FrameObj=SimpleNamespace(SetReleases=capture, SetInsertionPoint=capture))
        csi.connections(m, "F", dict(released=[4, 11], offset=[0, .02, .08]))
        arm, release = calls
        self.assertEqual(arm[-3:], ([0, .02, .08], [0, .02, .08], "Global"))
        self.assertEqual(release[1:3], ([False]*5 + [True], [False]*4 + [True, False]))

    def test_mode_swap_sign_scale_and_rotated_eigenspace(self):
        base = dict(periods=[1., .8], shapes=[[1., 0.], [0., 1.]])
        alt = dict(periods=[1.1, .79], shapes=[[0., -2.], [3., 0.]])
        result = frame_modes.assign(base, alt, np.array([2., 1.]), .9)
        self.assertEqual([item["index"] for item in result], [2, 1])
        self.assertEqual([item["sign"] for item in result], [1, -1])
        alt.update(shapes=[[1., -1.], [1., 1.]])
        result = frame_modes.assign(base, alt, np.ones(2), .9)
        self.assertEqual(result[0]["state"], "Revisar")
        alt["periods"] = base["periods"] = [1., 1.]
        group = frame_modes.assign(base, alt, np.ones(2), .9)
        self.assertTrue(all(item["state"] == "Grupo por revisar" for item in group))
        self.assertTrue(all(math.isclose(item["subspace"], 1) for item in group))

    def test_net_revision_and_required_interface_solution(self):
        parts = bay()
        parts[-1]["membrane"] = True
        m = fe.solve(geo.generate(parts), SITE)
        m.update(format="lumora-frame/1", input=dict(parts=parts), basis=[1., 0.])
        data = exchange.exchange_data(m)
        row = dict(case="D", id=data["nodes"][0]["id"], displacement=[0]*6)
        packet = dict(source="ETABS", units=data["units"], revision=data["revision"], rows=[row])
        with self.assertRaisesRegex(ValueError, "membranas"):
            exchange.review(m, packet)
        fem = dict(additional={}, settings=dict(step=.2))
        m["fem"] = deepcopy(fem)
        earlier = exchange.revision(m)
        self.assertNotEqual(earlier, data["revision"])
        m["fem"]["additional"]["W"] = [[.1, .9, 0., 2.]]
        self.assertNotEqual(earlier, exchange.revision(m))
        with self.assertRaisesRegex(ValueError, "Recalcula"):
            exchange.exchange_data(m)
