"""Blender --background --factory-startup --python-exit-code 1 -P tests/check_blender_coordination.py"""
import base64
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Vector

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_plan, revit_link, site_review
from lumora_blender.link import LinkError

fixtures = Path(__file__).parent / "coordination"
doc = "survey-01"
site = dict(location="Obra", name="Quito", crs="UTM84-17S", epsg=32717, definition="UTM",
            origin=[785321.1, 9978123.65, 2810.0], x=[0, 1], y=[-1, 0],
            angle=math.pi/2, latitude=-.004, longitude=-1.37, elevation=2810, timeZone=-5,
            projectBase=[1, 2, 3], survey=[20, 12, 7])


def payload(source, revision):
    tin = source == "Terreno"
    f = fixtures / f"{source}-R{revision}.{'xml' if tin else 'dxf'}"
    return dict(name=f.name, revision=revision, source=source, frame=doc if tin else "local",
                base64=base64.b64encode(f.read_bytes()).decode(), compare=["TIN/A1", "TIN/B2"] if tin else None)


def preview(source):
    return site_review.review(dict(source, action="preview"))


def commit(source, expected):
    selected = [r["key"] for r in expected["rows"] if r["state"] in ("create", "update")]
    return site_review.review(dict(source, action="apply", token=expected["token"], selected=selected))


def refuse(fn, code):
    try:
        fn()
        raise AssertionError(code)
    except LinkError as exc:
        assert exc.code == code, exc.code


def mesh(name):
    return next(o for o in bpy.context.scene.objects if o.get(site_review.PART) == name)


def main():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    bpy.context.scene.unit_settings.scale_length = .01
    slab = dict(id="revit-floor", name="Losa", category="IfcSlab", level="PB", revision="1",
                vertices=[[0,0,0],[6,0,0],[6,6,0],[0,6,0]], faces=[[0,1,2],[0,2,3]],
                color=[140,160,200], properties={"Revit.Id":"130"}, site=site)
    assert revit_link._publish([slab],doc)["created"] == 1
    assert site_review.review(dict(action="frames"))["frames"][0]["id"] == doc
    wall = dict(id="A", layer="W", category="IfcWall", kind="path", width=.15, height=3.,
                offset=0., points=[[0,0,0],[6,0,0]])
    plan = dict(name="Planta", drawingId="plan-1", revision=1, items=[wall])
    pre = cad_plan.revision(dict(plan, action="preview"))
    assert cad_plan.revision(dict(plan,action="apply",token=pre["token"],selected=["A"]))["created"] == 1
    n = len(bpy.context.scene.objects)
    tin, dxf = payload("Terreno",1), payload("Estructura",1)
    refuse(lambda: preview(dict(tin,frame="local")), "SITE_DISTANCE")
    report = preview(tin)
    print("TIN", report["earthwork"],flush=True)
    assert report["revit"] == report["plan"] == 1
    assert abs(report["earthwork"]["footprint"] - 288) < 1e-5
    assert abs(report["earthwork"]["net"]) < 1e-5
    assert commit(tin, report)["created"] == 2
    terrain = mesh("TIN/B2")
    points = [(terrain.matrix_world @ v.co)*.01 for v in terrain.data.vertices]
    for control in [(0,0,0),(6,0,0),(0,6,0)]:
        assert min((v-Vector(control)).length for v in points) < .0001
    report = preview(dxf)
    assert len(report["rows"]) == 5 and report["rows"][-1]["volume"] is None
    assert all(abs(r["volume"]-.36)<1e-6 for r in report["rows"][:-1])
    assert commit(dxf, report)["created"] == 5
    assert all(r["state"]=="same" for p in (tin,dxf) for r in preview(p)["rows"])
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp)/"pilot.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    assert all(r["state"]=="same" for p in (tin,dxf) for r in preview(p)["rows"])
    second = payload("Estructura",2)
    pre = preview(second)
    obj = mesh(pre["rows"][0]["key"])
    obj.location.y += 50
    bpy.context.view_layer.update()
    refuse(lambda: commit(second,pre),"SITE_STALE")
    changed = preview(second)
    assert [r["state"] for r in changed["rows"]] == ["conflict","update","same","same","same"]
    assert commit(second,changed)["updated"] == 1
    assert obj.location.y == 50
    assert abs(mesh(changed["rows"][1]["key"]).location.x-650)<1e-4
    update = payload("Terreno",2)
    report = preview(update)
    assert abs(report["earthwork"]["net"]-72)<1e-5
    assert commit(update,report)["updated"] == 1
    assert all(r["state"]=="same" for r in preview(update)["rows"])
    refuse(lambda: preview(tin),"SITE_REVISION")
    assert [r["state"] for r in preview(second)["rows"]].count("conflict")==1
    assert len(bpy.context.scene.objects)==n+7
    # Exercise the actual outbound mesh contract, including the original
    # shared reference, after editing the CAD instance and updating the TIN.
    export = dict(selected=False, type=revit_link.history.ACTION)
    sent = list(revit_link._export(export,doc,True))
    assert len(sent)==n+7 and sent[0]["site"]==site and sum("site" in r for r in sent)==1
    assert len(set(r["id"] for r in sent)) == len(sent)
    assert [r["id"] for r in sent] == [r["id"] for r in revit_link._export(export,doc,True)]
    assert any(r["name"]=="Plataforma" and abs(r["vertices"][0][2]-.25)<1e-5 for r in sent)
    def solids(v):
        path = fixtures/f"Pilares-R{v}.lmcad"
        return dict(name=path.name, source="Pilares", revision=v, frame="local",
                    base64=base64.b64encode(path.read_bytes()).decode())

    first = preview(solids(1))
    assert first["info"]["ignored"] == 1
    assert commit(solids(1), first)["created"] == 3
    first_send = list(revit_link._export(export, doc, True))
    assert len(first_send)==n+10
    rows = [dict(id=p["id"], before=None, revision="r1", stamp=p["stamp"], deleted=False)
            for p in first_send if "Lumora.Elemento" in p["properties"]]
    assert len(rows)==10
    revit_link.history.control(dict(format=revit_link.FORMAT, batch=dict(op="commit", document=doc,
                               scope=revit_link.scene_scope(bpy.context.scene), rows=rows)))
    mesh("SOLID/10/BB").location.y += 50
    bpy.context.view_layer.update()
    second = preview(solids(2))
    assert [r["state"] for r in second["rows"]]==["update","conflict","update"]
    assert commit(solids(2), second)["updated"]==2
    assert mesh("SOLID/10/BB").location.y==150
    assert [r["state"] for r in preview(solids(2))["rows"]]==["same","conflict","same"]
    returned = list(revit_link._export(export, doc, True))
    assert len(returned)==len(first_send)
    assert {p["id"] for p in returned}=={p["id"] for p in first_send}
    changed=[p for p in returned if p["properties"].get("Lumora.Elemento","").startswith("SOLID/")]
    assert len(changed)==3 and all(p["edited"] and p["revision"]=="r1" for p in changed)
    assert sum("Lumora.Xref" in p["properties"] for p in changed)==2
    print("PASS · 12 IDs estables · 2 referencias, 1 edición local y acuse de Revit")
    print("PASS · Revit + planta + LandXML + DXF 3D, dos revisiones, tres hitos y edición conservada")


addon.register()
try:
    main()
finally:
    addon.unregister()
