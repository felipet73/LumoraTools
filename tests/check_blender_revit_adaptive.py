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
         make("fixed", "network", [-2, 0, 0], ports=[port(0, [-2, 0, 0], "A", 1)]),
         make("wall", "wall", [0, 0, 0], [4, 0, 0], wallUniqueId="w1", links=["door", "window"],
              orientation="straight", normal=[0, -1, 0]),
         make("other", "wall", [5, 0, 0], [5, 6, 0], wallUniqueId="w2", orientation="straight", normal=[1, 0, 0]),
         make("door", "door", [1, 0, 0], hostId="wall", hostRevision="r1"),
         make("window", "window", [2, 0, .8], hostId="wall", hostRevision="r1")]
link.receive(dict(format=link.FORMAT, units="m", document="m", elements=parts))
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


door = active("door")
change = bpy.ops.lumora.revit_rehost
assert change(target="other", project=False, distance=2.) == {"FINISHED"}
edited = selection()["door"]
r = edited["relations"]
assert edited["edited"] and r["hostId"] == "wall" and r["rehost"]["uniqueId"] == "w2"
near(r["delta"], [4, 2, 0])
near(edited["vertices"][0], [5, 2.25, 0])
assert change(target="other", project=False, distance=8.) == {"CANCELLED"}
near(selection()["door"]["relations"]["delta"], [4, 2, 0])
assert change(restore=True) == {"FINISHED"}
assert not selection()["door"]["edited"]
active("window")
assert change(target="other", project=False, distance=3.5) == {"FINISHED"}
near(selection()["window"]["relations"]["delta"], [3, 3.5, 0])
fit = active("tee")
branches.reset()
fit.location.x += 50
ctx.view_layer.update()
assert branches._pending
for key in branches._pending:
    branches._pending[key] = 0
branches.tick()
assert not branches.warning(fit), branches.warning(fit)
assert "stretch" in rel.read(objects["B"])
batch = selection()
assert set(batch) == {"tee", "A", "B", "C"}
near(batch["A"]["vertices"][0], [.5, 0, 0])
near(batch["A"]["vertices"][1], [-2, 0, 0])
near(batch["B"]["vertices"][1], [4, 0, 0])
near(batch["C"]["vertices"][1], [1, 4, 0])
near(batch["C"]["relations"]["endDelta"], [.5, 0, 0])
near(batch["A"]["vertices"][2], [.5, 0, .1])
for x in (36., 79., 50.):
    fit.location.x = 25+x
    near(selection()["B"]["vertices"][0], [1+x/100, 0, 0])
before = [link._local_state(objects[k]) for k in "ABC"]
for x, y in ((75., 30.), (450., 0.), (-175., 0.)):
    fit.location.xy = (x, y)
    try:
        selection()
    except LinkError as exc:
        assert exc.code == "REVIT_BRANCH"
    else:
        raise AssertionError("Incompatible displacement accepted")
    assert [link._local_state(objects[k]) for k in "ABC"] == before
fit.location.xy = (25., 0.)
ctx.view_layer.update()
branches.follow(scene, [fit])
assert all(link._local_state(objects[k]) == objects[k][link.LOCAL] for k in "ABC")
# Preserve the existing whole-network translation, including open ends.
bpy.ops.lumora.revit_related()
for obj in ctx.selected_objects:
    obj.location.x += 50
rigid = selection()
near(rigid["A"]["relations"]["endDelta"], [.5, 0, 0])
near(rigid["B"]["relations"]["endDelta"], [.5, 0, 0])
addon.unregister()
print("PASS · 90° wall change, insertion pivot, reset, automatic tee stretch, free end, fixed endpoint and atomic rejection")
