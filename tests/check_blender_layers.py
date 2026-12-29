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
from lumora_blender import site_review as site, revit_link
from lumora_blender.link import LinkError

addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx.scene.unit_settings.scale_length = 0.01
p = ctx.scene.lumora_control
p.name = "Capas"
p.a = "785321.1 9978123.65 2810"
p.b = "785321.1 9978133.65 2810"
p.c = "785311.1 9978123.65 2810"
assert bpy.ops.lumora.control_action() == {"FINISHED"}
frame = site.review(dict(action="frames"))["frames"][0]["id"]


def request(rev):
    path = root / "coordination" / f"Capas-R{rev}.xml"
    return dict(
        name=path.name,
        source="Capas",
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

import csv


def base(name, position, size, kind="IfcFooting"):
    bpy.ops.mesh.primitive_cube_add(size=1, location=position)
    obj = ctx.active_object
    obj.name = name
    obj["ifc_class"] = kind
    obj.scale = (size,) * 3
    return obj


foot = base("Zapata", (500, 0, -30), 80)
pile = base("Pilote", (1500, 0, 70), 8, "IfcPile")
remote = base("Base exterior", (1000, 460, -180), 40)
ctx.view_layer.update()
key = "CORRIDOR/C1"
req = dict(key=key, terrain="TIN/T1", index=1)
prev = site.review(dict(one, road=req))


def check(report, volume, cut):
    for k, expected in (("volume", volume), ("fill", cut), ("cut", cut)):
        assert math.isclose(report[k], expected, abs_tol=0.001), report
    assert report["covered"] == 2
    assert len(report["clashes"]["hits"]) == 4, report


check(prev["road"], 48, 30)
assert apply(one, prev)["created"] == 4
obj = items()[key]
ctx.view_layer.objects.active = obj
p.road_tin = items()["TIN/T1"]
assert bpy.ops.lumora.control_action(action="road") == {"FINISHED"}
check(json.loads(p.road_result), 48, 30)
assert {foot, pile, remote, obj, items()["NETWORK/P1"], items()["NETWORK/P2"]} <= set(ctx.selected_objects)

assert prev["road"]["layerSpans"] == 2


def material(report):
    return next(m for m in report["materials"] if m["key"] == "layer/base")


assert abs(material(prev["road"])["volume"] - 18) < 1e-6
assert bpy.ops.lumora.road_factors(key="layer/base", swell=20, ratio=0.9, km=12) == {"FINISHED"}
settings = material(json.loads(p.road_result))
assert abs(settings["haul"] - 288) < 1e-5 and settings["configured"]
with tempfile.TemporaryDirectory() as directory:
    path = str(Path(directory) / "road.csv")
    assert bpy.ops.lumora.road_csv(filepath=path) == {"FINISHED"}
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    assert len(rows) == 16
    assert sum(float(r["Transporte m³·km"]) for r in rows if r["Tipo"] == "layer/base") == 288
    blend = str(Path(directory) / "layers.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
    ctx = bpy.context
    assert all(r["state"] == "same" for r in site.review(one)["rows"])
    identity = items()[key][revit_link.IDENTITY]
    original = site.review(dict(two, road=req))
    assert abs(material(original["road"])["haul"] - 384) < 1e-5
    assert apply(two, original)["updated"] == 1
    assert items()[key][revit_link.IDENTITY] == identity and len(items()) == 4
    assert bpy.ops.lumora.control_action(action="road") == {"FINISHED"}
    assert abs(material(json.loads(ctx.scene.lumora_control.road_result))["bank"] - 24 / 0.9) < 1e-5
    assert all(r["state"] == "same" for r in site.review(two)["rows"])
    # Preserve the layer breakdown if the next DWG was exported without shape data.
    import xml.etree.ElementTree as ET

    xml = ET.fromstring(base64.b64decode(two["base64"]))
    prop = next(p for p in xml.iter() if p.get("label") == "item")
    model = json.loads(prop.get("value"))
    model["sections"][1].pop("layers")
    prop.set("value", json.dumps(model))
    missing = dict(two, revision=3, base64=base64.b64encode(ET.tostring(xml)).decode())
    assert next(r for r in site.review(missing)["rows"] if r["key"] == key)["state"] == "conflict"
addon.unregister()
print("PASS · Civil 3D materiales, transporte, CSV, revisión y reapertura")
