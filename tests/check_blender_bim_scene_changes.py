"""Run with Blender. Test a linked revision without overwriting the editable scene."""
import sys
from pathlib import Path
from uuid import uuid4

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender.lumora_scene import handle
from lumora_blender.link import LinkError


def status():
    return handle({"operation": "status"})


def send(op, **extra):
    return handle(dict(operation=op, confirmed=True, document=status()["document"], **extra))


def reject(op, code, **extra):
    try:
        send(op, **extra)
    except LinkError as exc:
        assert exc.code == code, exc.code
    else:
        raise AssertionError(op)


scene = bpy.context.scene
cube = bpy.context.object
cube.modifiers.new("Bisel", "BEVEL")
cube["GlobalId"] = "MyBIM"
twin = cube.copy()
scene.collection.objects.link(twin)
bpy.ops.mesh.primitive_cube_add(location=(0, 0, 3))
actor = bpy.context.object
actor.keyframe_insert("location", frame=1)
actor.keyframe_insert("location", frame=20)
action = actor.animation_data.action
base = send("publish")
ref = dict(sceneId=str(uuid4()), version=1, name="Feria")
send("mark", revision=ref)
assert not send("compare",revision=ref,**base)["rows"]
cid = cube["lumoraSceneId"]
tid = twin["lumoraSceneId"]
aid = actor["lumoraSceneId"]
assert len({cid,tid,aid}) == 3
shared = twin.data
cube.name = "Renombrado"
cube.location.x = 5
actor.location.x = 4
actor.keyframe_insert("location", frame=1)
twin.hide_viewport = True
bpy.ops.mesh.primitive_uv_sphere_add(location=(2, 3, 1))
added = bpy.context.object
extra = added.copy()
scene.collection.objects.link(extra)
cube.data = added.data.copy()
red = bpy.data.materials.new("Rojo")
red.diffuse_color = (1, 0, 0, 1)
cube.data.materials.append(red)
incoming = send("publish")
nextref = {**ref, "version": 2}
addid = added["lumoraSceneId"]
bpy.data.objects.remove(extra, do_unlink=True)
bpy.data.objects.remove(added, do_unlink=True)
cube.data = shared
actor.location.x = 0
actor.keyframe_insert("location", frame=1)
cube.location.x = 2
cube.name = "Mi muro"
twin.hide_viewport = False
bpy.context.view_layer.update()
count = len(bpy.data.scenes), len(bpy.data.objects), len(bpy.data.meshes)


def preview():
    ticket = send("baseline", revision=ref, **base)["ticket"]
    plan = send("compare", ticket=ticket, revision=nextref, **incoming)
    assert (len(bpy.data.scenes), len(bpy.data.objects), len(bpy.data.meshes)) == count
    assert scene == bpy.context.scene and cube.location.x == 2
    return plan


plan = preview()
rows = {row["id"]: row for row in plan["rows"]}
assert set(rows[cid]["fields"]) == {"transform", "geometry", "material"}
assert rows[cid]["conflicts"] == ["transform"]
assert "transform" in rows[aid]["blocked"]
assert rows[tid]["fields"] == ["hide"]
reject("apply", "SCENE_INVALID", revision=nextref, ticket=plan["ticket"], choices={aid:["transform"]}, **incoming)
plan = preview()
cube.location.y = 3
reject("apply", "BIM_DRAFT_CHANGED", revision=nextref, ticket=plan["ticket"], choices={cid:["transform"]}, **incoming)
cube.location.y = 0
plan = preview()
choices = {cid:["transform","material","geometry"], tid:["hide"], addid:["add"]}
result = send("apply", ticket=plan["ticket"], revision=nextref, choices=choices, **incoming)
assert len(bpy.data.objects) == count[1]+1 and bpy.context.scene == scene
assert cube.location.x == 5 and len(cube.data.vertices) > 100
assert cube.material_slots[0].material.diffuse_color[0] > .98
assert cube.modifiers["Bisel"] and cube["GlobalId"]=="MyBIM" and cube.name=="Mi muro"
assert twin.hide_viewport and twin.data == shared and len(shared.vertices)==8
assert actor.animation_data.action == action and actor.location.x == 0
assert result["revision"]["version"] == 2 and result["revision"]["partial"]
assert next(o for o in scene.objects if o.get("lumoraSceneId")==addid).location.x == 2
reject("apply","BIM_DRAFT_CHANGED",ticket=plan["ticket"],revision=nextref,choices=choices,**incoming)
print("PASS native selective merge, shared meshes, animation and modifiers, stale review and cleanup")
