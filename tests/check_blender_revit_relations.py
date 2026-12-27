"""Run with Blender --background --factory-startup --python-exit-code 1."""
import json
import sys
import tempfile
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_review as review
from lumora_blender.link import LinkError

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx = bpy.context
ctx.scene.unit_settings.scale_length = .01


def piece(key, kind, *, links=None, host=None, ports=None, end=None, level="L1"):
    relations = dict(kind=kind, typeId="t1", levelId=level, hostId=host, links=links or [],
                     ports=ports or [], start=[1, 2, 0], end=end)
    return dict(id=key, name=key, category="IfcBuildingElementProxy", level=level, revision="1",
                vertices=[[1, 2, 0], [2, 2, 0], [2, 2, 3]], faces=[[0, 1, 2]], color=[110, 110, 130],
                properties={}, relations=relations)


def receive(*items, document="doc"):
    return link.receive(dict(format=link.FORMAT, units="m", elements=list(items), document=document))


def export():
    ctx.view_layer.update()
    return {it["id"]: it["relations"] for it in link._export({"selected": False}, "doc")}


def rejected(call, code):
    try:
        call()
    except LinkError as exc:
        assert exc.code == code, exc.code
    else:
        raise AssertionError(code)


def port(i, peer, peer_port):
    return dict(id=i, peerId=peer, peerPort=peer_port, point=[1, 2, 0], systemId="sys")


wall = piece("wall", "wall", links=["door", "window"], end=[4, 2, 0])
door = piece("door", "door", host="wall")
window = piece("window", "window", host="wall")
beam = piece("beam", "beam", end=[6, 2, 0])
column = piece("column", "column", end=[1, 2, 3])
column["relations"]["topLevelId"] = "L2"
run = piece("pipe", "network", ports=[port(0, None, None), port(1, "tee", 0)])
tee = piece("tee", "network", ports=[port(0, "pipe", 1), port(1, "branch", 0), port(2, None, None)])
branch = piece("branch", "network", ports=[port(0, "tee", 1)])
items = [wall, door, window, beam, column, run, tee, branch]
stream = tempfile.TemporaryFile()
for item in items:
    stream.write((json.dumps(item) + "\n").encode())
review.stage(stream, len(items), "doc")
s = review._session
s.choose([1], True)
rejected(s.apply, "REVIT_RELATED")
assert len(ctx.scene.objects) == 0
s.current = 1
bpy.ops.lumora.revit_decide(action="linked")
assert s.total == 3
s.current = 7
bpy.ops.lumora.revit_decide(action="linked")
assert s.total == 6
s.choose([3, 4], True)
assert s.apply()["created"] == 8
review.cancel()
objects = ctx.scene.objects
assert receive(*items)["kept"] == 8
ctx.view_layer.objects.active = objects["door"]
assert bpy.ops.lumora.revit_slide(distance=4) == {"CANCELLED"}
assert bpy.ops.lumora.revit_slide(distance=.45) == {"FINISHED"}
objects["window"].location.z += 30
objects["beam"].scale.x = 1.25
objects["column"].scale.z = 1.5
first = export()
assert first["door"]["hostId"] == "wall" and first["door"]["delta"] == [.45, 0, 0]
assert first["window"]["delta"] == [0, 0, .3]
assert first["beam"]["endDelta"] == [1.25, 0, 0]
assert first["column"]["endDelta"] == [0, 0, 1.5] and first["column"]["topLevelId"] == "L2"
objects["beam"].scale.y = 1.2
objects["door"].data.vertices[0].co.z += .25
objects["window"].rotation_euler.z = .5
assert all(export()[k]["delta"] is None for k in ("beam", "door", "window"))
receive(run, document="other")
ctx.view_layer.objects.active = objects["pipe"]
assert bpy.ops.lumora.revit_related() == {"FINISHED"}
assert {o.name for o in ctx.selected_objects} == {"pipe", "tee", "branch"}
for obj in ctx.selected_objects:
    obj.location.y += 70
network = export()
assert all(network[k]["delta"] == [0, .7, 0] for k in ("pipe", "tee", "branch"))
assert network["tee"]["ports"] == tee["relations"]["ports"]
objects["branch"].hide_set(True)
assert bpy.ops.lumora.revit_related() == {"CANCELLED"}
objects["branch"].hide_set(False)
objects["pipe"].location.y -= 70
rejected(lambda: receive(dict(run, revision="2"), tee, branch), "REVIT_RELATED")
assert objects["pipe"][link.REVISION] == "1"
bad = piece("bad", "network", ports=[port(1, "tee", 0), port(1, None, None)])
rejected(lambda: receive(bad), "REVIT_INVALID")
rejected(lambda: receive(piece("x", "door")), "REVIT_INVALID")
assert len(objects) == 9
addon.unregister()
print("PASS · hosted sets, axes, units, rejected edits, MEP branch, isolated document and atomic conflicts")
