"""CAD topology and IFC4 relations without the Blender runtime."""
import importlib
import math
import os
import sys
import unittest
from types import ModuleType

package = ModuleType("cad_test_addon")
package.__path__ = [os.path.join(os.path.dirname(__file__), "..", "blender", "lumora_blender")]
sys.modules[package.__name__] = package
mep = importlib.import_module("cad_test_addon.cad_mep")
stretch = importlib.import_module("cad_test_addon.cad_stretch")
openings = importlib.import_module("cad_test_addon.cad_openings")
ib = importlib.import_module("cad_test_addon.ifc_builder")
step = importlib.import_module("cad_test_addon.ifc_step")


def pipe(key, a, b, **extra):
    return dict(id=key, points=[a, b], category="IfcPipeSegment", kind="path", offset=0., **extra)


class ConnectionsTest(unittest.TestCase):
    def test_system_crossing_branch_and_vertical(self):
        trunk = pipe("A", (0,0,0), (4,0,0), system="FIRE")
        rows = [trunk, pipe("B", (1,0,0), (1,0,3), system="fire"),
                pipe("C", (2,-1,0), (2,1,0)), pipe("D", (2,0,3), (3,0,3)),
                pipe("E", (4,0,0), (4,1,0), attributes={"SISTEMA":"Cold"})]
        links, networks, free = mep.resolve(rows, .02, [])
        self.assertEqual((len(links), networks, free), (1,1,9))
        self.assertEqual(trunk["neighbors"], ["B"])

    def test_fitting_replaces_direct_joint_and_cannot_bridge_two_systems(self):
        rows = [pipe("A", (0,0,0), (1,0,0), system="cold"),
                pipe("B", (1,0,0), (2,0,0), system="cold"),
                pipe("C", (1,0,0), (1,1,0), system="hot"),
                dict(id="D", points=[(1,0,0)], kind="block", category="IfcValve", offset=0.)]
        links, networks, free = mep.resolve(rows, .02, [])
        self.assertEqual((len(links), networks, free), (2,1,4))
        self.assertEqual(rows[3]["neighbors"], ["A","B"])
        self.assertEqual(rows[0]["neighbors"], ["D"])

    def test_duplicate_origin_does_not_create_an_all_to_all_network(self):
        issues = []
        items = [dict(id=str(i), points=[(0,0,0)], kind="block", category="IfcValve", offset=0.)
                 for i in range(100)]
        self.assertEqual(mep.resolve(items, .02, issues), ([],0,100))
        self.assertEqual(len(issues), 100)
        self.assertTrue(all(kind=="crowded" for _, kind in issues))

    def test_fit_endpoint_and_keep_stationary_tee(self):
        points = [(0,0,0),(6,0,0)]
        contacts = [((0,0,0),(1,1,1)),((3,0,0),None)]
        self.assertEqual(stretch.route(points, contacts, .02),
                         ([(1,1,1),(3,0,0),(6,0,0)],[0,0]))
        self.assertEqual(stretch.route(points, [((3,0,0),(4,0,0))], .02), (points,[0]))

    def test_fit_polyline_and_two_moving_ends(self):
        line = [(0,0,0),(0,0,2),(4,0,2)]
        contacts = [(line[0], (1,0,0)), (line[2], (4,2,2))]
        self.assertEqual(stretch.route(line, contacts, .01),
                         ([(1,0,0),(0,0,2),(4,2,2)],[0,1]))
        self.assertEqual(stretch.route(line, [(line[1], (2,1,2))], .01),
                         ([(0,0,0),(2,1,2),(4,0,2)],[0,1]))

    def test_conflicting_and_collapsed_endpoints_are_rejected(self):
        a, b = (0,0,0), (1,0,0)
        self.assertIsNone(stretch.route([a,b], [(a,b)], .01))
        self.assertIsNone(stretch.route([a,b], [(b,(1,1,0)),(b,(1,2,0))], .01))
        self.assertIsNone(stretch.route([a,b], [((2,0,0),(1,1,0))], .01))

    def test_manifold_sill_jamb_header_and_stacked_openings(self):
        holes = [(0, .8, 0, 2.1), (1,2,.8,1.5), (1,2,2,2.5), (3,4,0,2.2)]
        verts, faces = openings.cut_segment(4,.2,3,holes)
        data = ib.mesh_metrics(verts, faces)
        self.assertTrue(data['closed'])
        self.assertAlmostEqual(data['volume'],.2*(12-.8*2.1-.7-.5-2.2),places=4)

    def test_both_ifc_writers_pair_only_present_ports(self):
        try:
            import ifcopenshell
            import ifcopenshell.validate
        except ImportError:
            self.skipTest("IfcOpenShell unavailable")
        v, f = openings.cut_segment(1.,.1,.1,[])
        part = dict(name="A", ifc_class="IfcPipeSegment", vertices=v, faces=f, storey="P1",
                    cad_ports=[("link",(1.,0.,.05)),("hidden",(0.,0.,.05))])
        other = dict(part,name="B",vertices=[(x+1.,y,z) for x,y,z in v], cad_ports=[("link",(1.,0.,.05))])
        model = dict(project="MEP",objects=[part,other])
        for source in (ib.build_ifc(model).to_string(), step.export(model).decode("ascii")):
            db = ifcopenshell.file.from_string(source)
            log = ifcopenshell.validate.json_logger()
            ifcopenshell.validate.validate(db, log)
            self.assertFalse(log.statements, str(log.statements)[:300])
            self.assertEqual(len(db.by_type("IfcDistributionPort")),2)
            link, = db.by_type("IfcRelConnectsPorts")
            ports = [link.RelatingPort,link.RelatedPort]
            self.assertEqual({p.Nests[0].RelatingObject.Name for p in ports},{"A","B"})
            self.assertEqual([p.PredefinedType for p in ports],["PIPE","PIPE"])
            for p in ports:
                from ifcopenshell.util.placement import get_local_placement
                self.assertLess(math.dist(get_local_placement(p.ObjectPlacement)[:3,3],(1.,0.,.05)),1e-6)


routing = importlib.import_module("cad_test_addon.cad_route")


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.settings = dict(mode="90",slope=0,reverse=False,clearanceMm=25)

    def test_free_axis_order_and_bounded_detour(self):
        start, end = (0,0,0), (5,2,1)
        calls = []

        def avoid(path):
            calls.append(path)
            return [((1,-1,-1),(2,3,1))] if all(-1 <= p[1] <= 3 and -1 <= p[2] <= 1 for p in path) else []

        path, knots, issue = routing.plan([start,end], set(), self.settings,.1,avoid)
        self.assertIsNone(issue)
        self.assertEqual([path[k] for k in knots],[start,end])
        self.assertLessEqual(len(calls),30)
        for a,b in zip(path,path[1:]):
            self.assertEqual(sum(x!=y for x,y in zip(a,b)),1)

    def test_reverse_grade_with_internal_tap(self):
        opts = dict(self.settings,mode="45",reverse=True,slope=2)
        tap = (2,1,3)
        path, knots, warning = routing.plan([(0,0,1),tap,(4,3,0)],{1},opts,.08,lambda path:[])
        self.assertIsNone(warning)
        self.assertEqual(path[knots[1]],tap)
        for a,b in zip(path,path[1:]):
            self.assertAlmostEqual(b[2]-a[2],.02*math.dist(a[:2],b[:2]))

    def test_only_one_fixed_downstream_endpoint(self):
        path,_,issue = routing.plan([(0,0,0),(4,0,0)],{1},dict(self.settings,slope=1.5),.08,lambda path:[])
        self.assertIsNone(issue)
        self.assertAlmostEqual(path[0][2],.06)
        self.assertEqual(path[-1][2],0)

    def test_incompatible_grade_and_no_solution(self):
        pts = [(0,0,0),(4,0,0)]
        self.assertEqual(routing.plan(pts,{0,1},dict(self.settings,slope=2),.05,lambda path:[])[2],
                         "slopeConflict")
        def blocked(path):
            return [((-1,-1,-1),(5,1,1))]
        path,_,issue = routing.plan(pts,set(),self.settings,.05,blocked)
        self.assertEqual(issue,"clash")
        self.assertEqual(pts,path)
