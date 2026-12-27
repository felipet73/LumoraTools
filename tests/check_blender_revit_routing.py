"""Real Blender fixture. Run with --factory-startup --background --python-exit-code 1."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_branches as branches, revit_relations as rel
from lumora_blender.link import LinkError

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx = bpy.context
scene = ctx.scene
from lumora_blender import revit_openings as openings, revit_preview as preview


def build(key, kind, shapes, **extra):
    vertices, faces = [], []
    for x,y,z,w,d,h in shapes:
        b = len(vertices)
        vertices.extend([[x+i*w,y+j*d,z+k*h] for k in (0,1) for i,j in [(0,0),(1,0),(1,1),(0,1)]])
        faces.extend([[i+b for i in f] for f in [[2,1,0],[0,3,2],[4,5,6],[6,7,4],[0,1,4],[4,1,5],
                                               [1,2,5],[5,2,6],[2,3,6],[6,3,7],[3,0,7],[7,0,4]]])
    return dict(id=key, name=key, category="Ifc"+kind.title(), level="L1", color=[120]*3, properties={}, revision="v1",
                vertices=vertices, faces=faces, relations=dict(kind=kind,typeId="T",levelId="L",ports=[],**extra))


base=build("W","wall",[
  (-3,0,0,.85,.2,3),(-2.15,0,2.25,1.1,.2,.75),(-1.05,0,0,1.05,.2,3),
  (0,0,0,2,.2,.85),(0,0,2.25,2,.2,.75),(2,0,0,1,.2,3)],links=["D","F"],start=[-3,.1,0],end=[3,.1,0],
  orientation="straight",normal=[0,-1,0],wallUniqueId="w-1")
door=build("D","door",[(-2.13,.05,0,1.06,.045,2.23)],hostId="W",hostRevision="v1",links=[],start=[-1.6,.1,0])
win=build("F","window",[(0,.11,.85,2,.02,1.4)],hostId="W",hostRevision="v1",links=[],start=[1,.1,.85])
wall2=build("W2","wall",[(2.8,-3,0,.2,3.,3.)],links=[],start=[2.9,-3,0],end=[2.9,0,0],
            orientation="straight",normal=[-1,0,0],wallUniqueId="w-2")
link.receive(dict(format=link.FORMAT,units="m",document="demo",elements=[base,door,win,wall2]))
objects = scene.objects


def active(name):
    bpy.ops.object.select_all(action="DESELECT")
    obj = objects[name]
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def selection():
    ctx.view_layer.update()
    return {it["id"]: it for it in link._export({"selected": True}, "m")}


def near(a, b):
    assert math.dist(a, b) < rel.TOL, (a, b)



def solid(x, z=1, key="W"):
    ctx.view_layer.update()
    obj = objects[key]
    p, direction = ((x,-1,z),(0,1,0)) if key=="W" else ((1,x,z),(1,0,0))
    return obj.ray_cast(obj.matrix_world.inverted() @ Vector(p), Vector(direction))[0]


door = active("D")
change = bpy.ops.lumora.revit_rehost
original = [objects[k].data for k in ("W", "W2")]
assert not solid(-1.6) and not solid(1) and solid(-1.6, key="W2")
door.location.x += .7
ctx.view_layer.update()
assert openings._pending
openings.tick()
assert not openings.warning(door), openings.warning(door)
assert solid(-1.6) and not solid(-.9) and not solid(1)
assert change(target="W2", project=False, distance=1.4) == {"FINISHED"}
assert not openings.warning(door), openings.warning(door)
assert solid(-.9) and solid(-1.6) and not solid(1) and not solid(-1.6,key="W2")
for k in ("W","W2"):
    assert link._local_state(objects[k]) == objects[k][link.LOCAL]
    objects[k].select_set(True)
sent = {e["id"]: e for e in link._export({"selected": True}, "demo")}
assert sent["D"]["edited"] and not sent["W"]["edited"] and not sent["W2"]["edited"]
assert len(sent["W"]["vertices"]) == len(base["vertices"])
active("F")
assert bpy.ops.lumora.revit_slide(distance=0.4) == {"FINISHED"}
assert solid(.2) and not solid(1) and not solid(-1.6,key="W2")
active("D")
assert change(restore=True) == {"FINISHED"}
assert not solid(-1.6) and solid(.2) and solid(-1.6,key="W2")
active("F")
assert bpy.ops.lumora.revit_slide(distance=-.4) == {"FINISHED"}
assert [objects[k].data for k in ("W","W2")] == original
assert not solid(.2)
scene.unit_settings.scale_length = .01
def make(key, kind, start, end=None, **kw):
    x, y, z = start
    return dict(id=key, name=key, revision="r1", category="Ifc"+kind.title(), level="L1", properties={},
                vertices=[[x+.25, y, z], [x+.25, y, z+1], end or [x, y+1, z]],
                faces=[[0, 1, 2]], color=[130]*3,
                relations=dict(dict(typeId="T", levelId="L1", kind=kind, start=start, end=end,
                                    links=[], ports=[]), **kw))


def port(i, point, peer=None, other=None):
    return dict(id=i, point=point, peerId=peer, peerPort=other, systemId="s1")


def run(key, a, b, i, far=None):
    p = make(key, "network", a, b, role="run",
             ports=[port(0, a, "tee", i), port(1, b, far, 0 if far else None)])
    p.update(category="IfcPipeSegment", vertices=[a, b, [a[0], a[1], a[2]+.1]])
    return p


p, q, t = [0, 0, 0], [1, 0, 0], [.5, .3, 0]
tee = make("tee", "network", p, role="fitting",
           ports=[port(1, p, "A", 0), port(2, q, "B", 0), port(3, t, "C", 0)])
parts = [tee, run("A", p, [-2, 0, 0], 1, "fixed"), run("B", q, [4, 0, 0], 2),
         run("C", t, [.5, 4, 0], 3),
         make("fixed", "network", [-2, 0, 0], ports=[port(0, [-2, 0, 0], "A", 1)])]
parts[1]["relations"].update(runSize=[.08,0],runUp=[0,0,1])
link.receive(dict(format=link.FORMAT, units="m", document="m", elements=parts))
fit = active("tee")
run = objects["A"]
base_mesh = run.data
fit.location.y += 60
batch = selection()
assert set(batch) == {"tee","A","B","C"}
r = batch["A"]["relations"]
assert len(r["route"]) == 4 and len(run.data.vertices) == 20*24
for pt, expected in zip(r["route"], [[0,.6,0],[-1,.6,0],[-1,0,0],[-2,0,0]]):
    near(pt, expected)
near(batch["B"]["relations"]["endDelta"], [0,.6,0])
near(batch["C"]["relations"]["endDelta"], [0,0,0])
before = [link._local_state(objects[k]) for k in "ABC"]
fit.location.y -= 50
try:
    selection()
except LinkError as exc:
    assert exc.code == "REVIT_BRANCH"
else:
    raise AssertionError("Short elbow clearance accepted")
assert [link._local_state(objects[k]) for k in "ABC"] == before
# Simulate a fresh edit after the previous timer has finished. Returning
# exactly to the baseline still has to retire the preview via depsgraph.
branches.reset()
fit.location.y -= 10
ctx.view_layer.update()
assert (scene.as_pointer(), fit.name) in branches._pending
for key in branches._pending:
    branches._pending[key] = 0
branches.tick()
assert run.data == base_mesh and not run.data.get(preview.ROUTE)
assert all(link._local_state(objects[k]) == objects[k][link.LOCAL] for k in "ABC")
# A compound offset must restore the orientation of the rectangular socket.
from lumora_blender import revit_routing as routing
duct = dict(r, runSize=[.12,.08])
path = routing.plan(duct, Vector((0,.6,.7)), Vector((0,0,0)))
assert len(path) == 6
verts, faces = routing.sweep(duct, path, rel.read(run))
for k in range(4):
    near((verts[k-4]-verts[k]) * .01, [-2,-.6,-.7])
addon.unregister()
print("PASS · live door/window cuts, protected wall export, tee dogleg, clearance, atomic restore")
