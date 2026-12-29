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
sys.path.insert(0, str(root))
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
from lumora_blender import mass_chart

cfg = dict(
    region="1/1",
    ratio=0.9,
    swell=20,
    cutRate=2,
    fillRate=4,
    rate=0.5,
    axis=True,
    links=[dict(name="Cantera", kind="borrow", at=1, to=0, capacity=80, fee=3, km=5, rate=0.5)],
)
vial = "--nevi" in sys.argv
if vial:
    one["base64"] = base64.b64encode((root / "coordination/Vial-R1.xml").read_bytes()).decode()
    one["name"] = "Vial-R1.xml"
    for link in cfg["links"]:
        link["capacity"] = 1000
    cfg["links"].extend(
        dict(name=f"D{i}", kind="dump", at=i, to=1, capacity=1000, fee=1, km=5, rate=0.5) for i in range(2)
    )
for msg in [one] if vial else [one, two]:
    prev = site.review(dict(msg, road={**req, "mass": cfg}))
    report = prev["road"]
    assert "mass" in report, report.get("massWarning")
    plan = report["mass"]
    assert vial or math.isclose(plan["cost"], 200.18 if msg["revision"] == 1 else 266.91, abs_tol=0.01)
    assert plan["complete"] and len(report["stations"]) == 2
    apply(msg, prev)
    obj = items()[key]
    ctx.view_layer.objects.active = obj
    p.road_tin = items()["TIN/T1"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "diagram.json"
        path.write_text(json.dumps(plan))
        for _ in range(2):
            assert bpy.ops.lumora.mass_chart(filepath=str(path)) == {"FINISHED"}
    charts = [x for x in ctx.scene.objects if x.get("Lumora.Masa")]
    assert len(charts) == 1
    assert charts[0]["Lumora.Revision"] == msg["revision"]
    assert math.isclose(charts[0]["Costo USD"], plan["cost"], abs_tol=0.01)
    try:
        mass_chart.draw(ctx, dict(plan, revision=0))
        assert False
    except ValueError:
        pass
    from test_road_grade import config

    request_grade = config()
    if vial:
        from test_road_nevi import settings

        request_grade = settings()
        request_grade["grade"]["nevi"]["sight"] = dict(spacing=5, lane=1, eye=1.08, target=0.6)
        bpy.ops.object.select_all(action="DESELECT")
        obstacle = base("Pantalla", (3500, -100, 80), 90)
        obstacle.scale.z = 700
        assert bpy.ops.lumora.sight_obstacle(include=True) == {"FINISHED"}
        ctx.view_layer.objects.active = obj
        test = site.review(dict(msg, road={**req, "mass": request_grade}))["road"]["mass"]
        r = test["grade"]["nevi"]["sight"]
        assert not test["complete"] and r["objects"] == 1 and r["blocked"] > 0, r["rays"][0]
        assert all(ray["to"] > ray["pk"] for ray in r["rays"] if "hit" in ray)
        assert all(ray["obstacle"] == "BIM · Pantalla" for ray in r["rays"] if "hit" in ray)
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "rays.json"
            file.write_text(json.dumps(test))
            for _ in range(2):
                assert bpy.ops.lumora.sight_review(filepath=str(file)) == {"FINISHED"}
        assert len([o for o in ctx.scene.objects if o.get("Lumora.Estado") == "Bloqueada"]) == 1
        assert not any(o.get("Lumora.Rasante") for o in ctx.scene.objects)
        obstacle.location.y = -900
        ctx.view_layer.update()
        try:
            mass_chart.draw(ctx, test, diagnostic=True)
            assert False
        except ValueError as exc:
            assert "obstáculos" in str(exc)

    preview = site.review(dict(msg, road={**req, "mass": request_grade}))
    proposal = preview["road"]["mass"]
    assert proposal["complete"]
    original = site._stamp(obj)
    for _ in range(2):
        mass_chart.draw(ctx, proposal)
    designs = [o for o in ctx.scene.objects if o.get("Lumora.Rasante")]
    assert len(designs) == 1 and designs[0]["Lumora.Revision"] == msg["revision"]
    assert site._stamp(obj) == original
    assert designs[0].data.polygons
    if vial:
        assert len(designs[0].data.polygons) > 40 and proposal["grade"]["nevi"]["curves"]
        checked = mass_chart.draw(ctx, proposal, diagnostic=True)
        assert len(checked["rays"]) == 40 and checked["blocked"] == 0 and checked["partial"] == 18
        assert not any(
            o.get("Lumora.Estado") == "Bloqueada" and not o.hide_viewport for o in ctx.scene.objects
        )
        print("Blender NEVI OK")
designs[0].data.vertices[0].co.x += 1
try:
    mass_chart.draw(ctx, proposal)
    assert False
except ValueError:
    pass
charts[0].data.vertices[0].co.x += 1
try:
    mass_chart.draw(ctx, plan)
    assert False
except ValueError:
    pass
print("Blender mass haul OK")
