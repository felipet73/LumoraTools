"""Plate patch, Navier benchmark, CSI boundary and signed design review."""

import math
import unittest
from unittest.mock import Mock

import numpy as np

from test_frame import bay, fe, geo, exchange, csi, SITE
from analytical_addon import frame_shell as shell


def example(n=2):
    parts = bay()
    parts[0].update(wx=6)
    parts[-1].update(shell=n)
    parts[4].update(released=[4,11])
    model = fe.solve(geo.generate(parts), SITE)
    model.update(format="lumora-frame/1", input=dict(parts=parts), basis=[1.,0.])
    return model


def navier(n):
    # Square simply supported at all edges. Only w, Rx, Ry participate.
    side, t = 4., .04
    h = side/n
    k = shell.element(h,h,t,28)[0]
    ids = [6*i+d for i in range(4) for d in (2,3,4)]
    k = k[np.ix_(ids,ids)]
    count = 3*(n+1)**2
    K = np.zeros((count,count))
    load = np.zeros(count)
    for j in range(n):
        for i in range(n):
            start = j*(n+1)+i
            dofs = [3*(start+p)+d for p in (0,1,n+2,n+1) for d in range(3)]
            K[np.ix_(dofs,dofs)] += k
            load[dofs[::3]] -= h*h/4
    free = [i for i in range(count) if i%3 or (0 < i//3//(n+1) < n and 0 < i//3%(n+1) < n)]
    x = np.linalg.solve(K[np.ix_(free,free)], load[free])
    rigidity = 4.7e6*math.sqrt(28)*t**3/(12*(1-.2**2))
    return -x[free.index(3*((n+1)**2//2))]*rigidity/side**4


class Plates(unittest.TestCase):
    def test_rigid_modes_bending_and_convergence(self):
        k, recover = shell.element(2.,1.,.15,28)
        np.testing.assert_allclose(k,k.T,atol=1e-9)
        eig = np.linalg.eigvalsh(k)
        self.assertEqual(sum(abs(eig)<1e-7),6)
        self.assertGreater(eig[6],0)
        # w=x²/2, Ry=−x. Positive bottom tension and no spurious transverse shear.
        displacement = [v for x in (0,2,2,0) for v in (0,0,x*x/2,0,-x,0)]
        rigidity = 4.7e6*math.sqrt(28)*.15**3/(12*(1-.2**2))
        np.testing.assert_allclose(recover @ displacement,[0,0,0,rigidity,.2*rigidity,0,0,0],atol=1e-8)
        coarse, fine = navier(4), navier(8)
        self.assertLess(abs(fine-.00406235),abs(coarse-.00406235))
        self.assertAlmostEqual(fine,.00406235,delta=.00406235*.03)

    def test_mesh_conservation_and_physical_hinges(self):
        ref = fe.solve(geo.generate(bay()), SITE)
        m = example(3)
        self.assertEqual(len(m["shells"]),9)
        self.assertFalse(any(b["patches"] for b in m["bars"]))
        np.testing.assert_allclose(m["result"]["totals"][:5], ref["result"]["totals"][:5])
        self.assertEqual([d for b in m["bars"] for d in b.get("released",[])],[4,11])
        packet = exchange.exchange_data(m)
        self.assertNotIn("interfaces", packet)
        for c in packet["shells"]:
            self.assertFalse({"resultants", "stiffness"}.intersection(c))
        self.assertNotEqual(packet["revision"], exchange.revision(example(2)))
        with self.assertRaises(ValueError):
            example(1)

    def test_slab_connects_columns_without_beams(self):
        parts = [p for p in bay() if p["kind"] != geo.BEAM]
        parts[-1]["shell"] = 2
        m = fe.solve(geo.generate(parts))
        self.assertEqual(len(m["bars"]),4)
        center = next(a for a in m["nodes"] if a["xyz"] == [3.,2.,3.])
        self.assertLess(center["displacements"][2][0],0)
        self.assertAlmostEqual(sum(a["reactions"][2][1] for a in m["nodes"] if a["support"]),48)

    def test_csi_areas_loads_and_ambiguous_results(self):
        m = example()
        packet = exchange.exchange_data(m)
        api = Mock()
        api.PropArea.SetSlab.return_value = api.PropMaterial.SetMaterial.return_value = 0
        api.PropMaterial.SetMPIsotropic.return_value = api.AreaObj.SetLocalAxes.return_value = 0
        api.PointObj.SetLoadForce.return_value = 0
        api.AreaObj.AddByPoint.side_effect = lambda n, pts, blank, sec, name: (pts,name,0)
        names = csi.build_shells(api,packet,"ETABS",[n["id"] for n in m["nodes"]],lambda k:k)
        self.assertEqual(names,["LMA1","LMA2","LMA3","LMA4"])
        self.assertEqual(api.PropArea.SetSlab.call_args.args[1:3], (0,2))
        forces = api.PointObj.SetLoadForce.call_args_list
        self.assertAlmostEqual(sum(c.args[2][2] for c in forces if c.args[1]==1),-48.)
        cols = [["A"]*4,["e"]*4,list("abcd"),["LM_D"]*4,[""]*4,[0]*4]
        cols.extend([[i-1,i,i,i+1] for i in range(6,23)])
        api.Results.AreaForceShell.return_value = (4,*cols,0)
        self.assertEqual(csi.shell_force(api,"A","LM_D"),[6,7,8,13,14,15,19,20])
        cols[2][2] = "a"
        self.assertIsNone(csi.shell_force(api,"A","LM_D"))
        api.Results.AreaForceShell.return_value = (8,*cols,0)
        self.assertIsNone(csi.shell_force(api,"A","LM_D"))

    def test_design_signs_missing_patterns_and_invalid_packets(self):
        m = example()
        cell = m["shells"][0]
        observations = [dict(id=cell["id"],case=c,values=[v]*8) for c,v in (("D",10),("L",5),("EX",20))]
        pkt = dict(revision=exchange.revision(m), source="ETABS",units="kN,m,rad",
                   rows=[dict(id=m["nodes"][0]["id"],case="D",displacement=[0]*6)],
                   shellResults=observations,shellConvention="lumora-xy-bottom/1")
        m["comparison"] = exchange.review(m,pkt)
        study = exchange.review(m,dict(pkt,source="OpenSees",shellResults=observations[:1]))
        self.assertEqual(len(study["design"][0]["stats"]),3)
        rows = {case: (unit,values) for case,kind,_,key,x,field,unit,values
                in exchange.benchmark.design_matrix(m,study) if key==cell["id"] and field=="Mxx"}
        self.assertEqual(rows["5 EX−"][0],"kN·m/m")
        self.assertEqual(rows["5 EX−"][1][1:],[None,-3])
        self.assertEqual(rows["1"][1][1:],[14,14])
        self.assertEqual(rows["2"][1][1:],[None,20])
        self.assertIn("PENDIENTE",{r[-1] for r in exchange.comparison_csv(m,study,design=True)})
        for bad in (dict(shellResults=observations*2),dict(shellConvention="wrong"),
                    dict(shellResults=[dict(observations[0],values=[math.nan]*8)]),
                    dict(shellResults=[dict(observations[0],id="unknown")])):
            with self.assertRaises(ValueError):
                exchange.review(m,dict(pkt,**bad))
