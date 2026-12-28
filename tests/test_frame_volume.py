"""Conforming joint cores and replay of an external perimeter solution."""

import unittest
from types import SimpleNamespace

import numpy as np

from test_frame import exchange, fe, SITE
from test_frame_bearing import building
from analytical_addon import (
    frame_border as border, frame_patch, frame_solid, frame_volume, frame_refine as ref,
)


def column():
    data = building()
    model = fe.solve(ref.generate(data), SITE, design=False)
    model["input"] = data
    model["result"]["refinement"] = dict(data["refinement"])
    zone = next(z for z in ref.regions(model) if z["label"].endswith("(0, 0)"))
    zone.update(cutTest=True, coupledMargins=[1, 1.25, 1.5], radiusMm=0,
                transition=True, joint=True, volume=True, transferKN=0.5)
    return model, zone


class Volume(unittest.TestCase):
    def test_real_column_and_two_beams_without_inventing_wall(self):
        model, zone = column()
        grid = frame_patch.mesh(model, zone, 1, 2, 10000, surfaces=True)
        vol = frame_volume.describe(grid)
        self.assertEqual(set(vol["members"]), {"C00", "B0", "V0", "L"})
        self.assertGreater(vol["sharedCells"], 0)
        gross = sum(grid["sizes"][mask].prod(axis=1).sum() for mask in grid["masks"].values())
        self.assertAlmostEqual(vol["unionM3"] + vol["overlapM3"], gross)
        for kind, face in frame_volume.skin(grid):
            self.assertIn(kind, ("IfcBeam", "IfcColumn", "IfcSlab"))
            self.assertEqual(len(face) % 6, 0)
        self.assertGreater(grid["domain"][1][0], 1.4)

    def test_complete_jambs_lintel_and_clear_ligament_in_both_planes(self):
        for axis in (0, 1):
            wall = dict(name="W", kind="IfcWall", shell=2, openings=[[.6,1.4,0,2.1],[.6,1.4,3.9,5.1]])
            lo = np.array([4.7,-1.,2.2])
            hi = np.array([6.5,1.,4.8])
            def box(p,a,b):
                p["lo"], p["hi"] = (v if not axis else [v[1],v[0],v[2]] for v in (a,b))
                p["size"] = np.subtract(p["hi"],p["lo"]).tolist()
                return p
            box(wall,[5,-.15,0],[7,.15,6])
            beam = box(dict(kind="IfcBeam"),[.2,-.15,2.5],[11.8,.15,3.])
            if axis:
                lo[:2],hi[:2]=lo[:2][::-1].copy(),hi[:2][::-1].copy()
            frame_volume.extend([beam,wall],wall,dict(bounds=[5,6.2,3.3,4.5]),lo,hi,1)
            self.assertLess(lo[axis],5)
            self.assertGreater(hi[axis],7)
            self.assertTrue(2.1 < lo[2] < 2.5)
            self.assertTrue(5.1 < hi[2] < 5.5)

    def test_no_beam_is_not_a_complete_joint(self):
        with self.assertRaisesRegex(ValueError,"viga"):
            frame_volume.extend([],{}, {}, np.zeros(3), np.ones(3), 1)


class Exterior(unittest.TestCase):
    def test_polynomial_trace_off_plane_and_missing_active_rotation(self):
        xyz = np.array([[0.,2.,0.],[0.,2.,3.],[2.,2.,3.],[2.,2.,0.]])
        b = SimpleNamespace(xyz=xyz, shells={"W":[dict(nodes=[0,1,2,3])]})
        q = np.zeros((4,6,1))
        q[:,0,0] = xyz[:,0]*xyz[:,2]
        q[:,5,0] = 2
        pt = np.array([[.5,2.1,1.5]])
        value = border.sample(b,dict(name="W"),[0,2],pt,q)
        self.assertAlmostEqual(value[0,0,0],.55)
        q[0,4,0]=np.nan
        with self.assertRaisesRegex(ValueError,"giros"):
            border.sample(b,dict(name="W"),[0,2],pt,q)
        with self.assertRaisesRegex(ValueError,"Sin celda"):
            border.sample(b,dict(name="W"),[0,2],pt+4,q)

    def test_no_stale_revision_or_silent_zero(self):
        m,_ = column()
        self.assertIn("reason",border.reference(m))
        m["comparison"]=dict(revision="other",reports=[dict(source="ETABS",observations=[])])
        self.assertIn("otra revisión",border.reference(m)["reason"])
        m["comparison"]["revision"]=exchange.revision(m)
        trace=border.reference(m)
        self.assertTrue(np.isnan(trace["u"][:,:,0]).all())

    def test_separate_boundary_solution_preserves_original_and_detects_drift(self):
        m,z=column()
        b=frame_patch.Boundary(m)
        b.external=dict(source="ETABS",revision=exchange.revision(m),active=["D"],u=b.motion.copy())
        def run():
            _,u,*_,row=frame_solid.step(m,b,z,1,2,10000)
            return u,row["border"]
        u,match=run()
        self.assertTrue(match["passed"])
        self.assertLess(match["coreMm"],1e-7)
        b.external["u"][:,0,0]+=.01
        v,changed=run()
        np.testing.assert_allclose(v,u,atol=1e-12)
        self.assertFalse(changed["passed"])
        self.assertGreater(changed["coreMm"],9.)
        self.assertLess(changed["transfer"]["error"],1e-5)
        b.external=dict(reason="Sin revisión")
        _,check=run()
        self.assertFalse(check["passed"])

    def test_local_file_without_volume_rejected(self):
        with self.assertRaisesRegex(ValueError,"volumétricos"):
            exchange.export(column()[0],"junctions")
