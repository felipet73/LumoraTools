"""Run with Blender --background --factory-startup --python-exit-code 1."""

import base64
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
root = Path(__file__).parent
sys.path.insert(0, os.getenv("FRAME_ADDON", str(root.parent / "blender")))
import lumora_blender as addon
from lumora_blender import site_review as site, revit_link, coordination_ui
from lumora_blender.link import LinkError

addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx.scene.unit_settings.scale_length = 0.01
p = ctx.scene.lumora_control
p.name = "Avenida"
p.a = "785321.1 9978123.65 2810"
p.b = "785321.1 9978133.65 2810"
p.c = "785311.1 9978123.65 2810"
assert bpy.ops.lumora.control_action() == {"FINISHED"}
frame = site.review(dict(action="frames"))["frames"][0]["id"]


def request(rev):
    path = root / "coordination" / f"Avenida-R{rev}.xml"
    return dict(
        name=path.name,
        source="Avenida",
        revision=rev,
        frame=frame,
        base64=base64.b64encode(path.read_bytes()).decode(),
        action="preview",
    )


def apply(msg, preview):
    selected = [r["key"] for r in preview["rows"] if r["state"] in ("create", "update")]
    return site.review(dict(msg, action="apply", token=preview["token"], selected=selected))


def expect_error(msg, code, previous=None):
    try:
        if previous:
            apply(msg, previous)
        else:
            site.review(msg)
        raise AssertionError(code)
    except LinkError as exc:
        assert exc.code == code, exc.code


def items():
    return {o[site.PART]: o for o in ctx.scene.objects if site.PART in o}


one, two = request(1), request(2)
original = site.review(one)
assert len(original["rows"]) == 9 and apply(one, original)["created"] == 9
assert all(r["state"] == "same" for r in site.review(one)["rows"])
expect_error(dict(one, source="Copia"), "SITE_ID")
objects = items()
ids = {key: obj[revit_link.IDENTITY] for key, obj in objects.items()}
assert len(set(ids.values())) == 9
assert len(objects["CORRIDOR/C1"].data.edges) == 120
assert len(objects["NETWORK/E1"].data.polygons) == 16
assert json.loads(objects["NETWORK/E1"].data["Lumora.Civil"])["start"] == "D1"
grade = objects["PROFILE/B1"]
ctx.view_layer.objects.active = grade
p.station = "1+025,50"
assert bpy.ops.lumora.control_action(action="station") == {"FINISHED"}
assert math.dist(ctx.scene.cursor.location, (2550, 0, 51)) < 0.01
assert abs(coordination_ui.at_station(grade, "1025.5")[2] - 0.02) < 0.0001
before = site.review(two)
corridor = objects["CORRIDOR/C1"]
corridor.data.vertices[0].co.z += 40
objects["NETWORK/E2"].location.y += 25
bpy.data.objects.remove(objects["NETWORK/D3"], do_unlink=True)
expect_error(two, "SITE_STALE", before)
preview = site.review(two)
states = {row["key"]: row["state"] for row in preview["rows"]}
assert (
    states["CORRIDOR/C1"] == "conflict"
    and states["NETWORK/E2"] == "local"
    and states["NETWORK/D3"] == "deletedLocal"
), states
assert apply(two, preview) == dict(created=0, updated=3, preserved=6)
assert abs(corridor.data.vertices[0].co.z - 40) < 0.001
assert abs(coordination_ui.at_station(grade, "1025.5")[0].z - 76) < 0.01
expect_error(one, "SITE_REVISION")
with tempfile.TemporaryDirectory() as folder:
    file = str(Path(folder) / "Avenida.blend")
    bpy.ops.wm.save_as_mainfile(filepath=file)
    bpy.ops.wm.open_mainfile(filepath=file, load_ui=False)
    assert len(ctx.scene.objects) == len(items()) == 8
    assert all(ids[k] == o[revit_link.IDENTITY] for k, o in items().items())
    assert not any(r["state"] in ("create", "update") for r in site.review(two)["rows"])
    assert abs(items()["NETWORK/E2"].location.y - 225) < 0.001
print(
    "PASS · Civil 3D R1/R2 · 9 objetos · 3 actualizaciones · PK, conflicto, edición y baja locales preservados"
)
addon.unregister()
