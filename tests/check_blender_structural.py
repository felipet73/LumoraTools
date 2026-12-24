"""Blender --background smoke test. Set STRUCT_DEMO for the four independent examples."""

import json
import os
import sys
from pathlib import Path

import bpy

sys.path.insert(0, os.environ.get("STRUCT_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import cad_plan, revit_link, scene, technical
from lumora_blender import structural_panel as panel

addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx.scene.unit_settings.scale_length = 0.1
site = ctx.scene.lumora_site
site.zone = "4"
site.soil = "D"
site.region = "ANDES"
site.systemy = "WALL"
site.rx = 8
site.ry = 5
for i in range(3):
    assert bpy.ops.lumora.struct_floor() == {"FINISHED"}
    f = site.floors[i]
    f.dead = 1000
    f.live = 200
    f.kx = 100000
    f.ky = 80000
assert bpy.ops.lumora.struct_seismic() == {"FINISHED"}
assert abs(panel.latest_site(ctx.scene)["directions"]["x"]["base"] - 446.4) < 0.001


def member(name, category, dims, position, color, **inputs):
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple(10 * x for x in position))
    obj = ctx.active_object
    obj.name = name
    obj.dimensions = tuple(10 * x for x in dims)
    obj["ifc_class"] = category
    obj["ifc_storey"] = "Muestras"
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    obj.data.materials.append(mat)
    for k, v in inputs.items():
        setattr(obj.lumora_member, k, v)
    return obj


slab = member(
    "Losa L1",
    "IfcSlab",
    (6, 4, 0.20),
    (0, 2, 3.1),
    (0.38, 0.62, 0.77),
    live=0,
    usage="HOME",
    dead=1.5,
    cover=20,
    bar=12,
)
footing = member(
    "Zapata Z1",
    "IfcFooting",
    (2.5, 2.5, 0.55),
    (-2, -0.3, -0.275),
    (0.18, 0.36, 0.46),
    fixed=700,
    live=5,
    tributary=40,
    cover=75,
    allowable=200,
    support_x=0.4,
    support_y=0.4,
)
column = member(
    "Columna C1",
    "IfcColumn",
    (0.5, 0.5, 3),
    (-2, -0.3, 1.5),
    (0.03, 0.54, 0.48),
    fixed=800,
    eq_n=10,
    share=10,
    floor=1,
    bar=20,
)
beam = member(
    "Viga V1",
    "IfcBeam",
    (6, 0.22, 0.30),
    (0, -0.7, 2.85),
    (0.95, 0.45, 0.1),
    dead=4,
    live=2,
    tributary=3,
    eq_m=20,
    eq_v=15,
)
ctx.view_layer.update()
bpy.ops.object.select_all(action="SELECT")
assert bpy.ops.lumora.struct_member(batch=True) == {"FINISHED"}
assert panel.latest(beam, ctx.scene)["proposal"]
assert panel.latest(slab, ctx.scene)["current"]["loads"]["L"] == 2
assert abs(panel.latest(column, ctx.scene)["parameters"]["eq_v"] - 44.64) < 0.001
result = technical.read(dict(active=True))["structure"]
assert result["LM.Struct.Status"] == "REVIEW" and result["LM.Struct.Kind"] == "IfcBeam"
assert panel.properties(footing)["LM.Struct.Status"] == "PRELIMINARY"
assert panel.properties(slab)["LM.Struct.Kind"] == "IfcSlab"
sent = revit_link.send(dict(selected=True))["elements"]
assert len(sent) == 4 and all("LM.Struct.Status" in e["properties"] for e in sent)
raw = scene._glb_bytes()
assert b"_lumora_structural" not in raw and b"lumora_member" not in raw
doc = json.loads(raw[20 : 20 + int.from_bytes(raw[12:16], "little")])
assert len([n for n in doc["nodes"] if n.get("extras", {}).get("LM.Struct.Status")]) == 4
ifc = scene.ifc_bytes()
assert ifc.count(b"LM.Struct.Status") == 4
if path := os.environ.get("STRUCT_DEMO"):
    folder = Path(path)
    for area in ctx.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.region_3d.view_distance = 105
            area.spaces.active.region_3d.view_location = (0, 10, 15)
            area.spaces.active.shading.color_type = "MATERIAL"
            area.spaces.active.show_region_ui = True
    report = folder / "memoria.json"
    assert bpy.ops.lumora.struct_html(filepath=str(folder / "memoria.html")) == {"FINISHED"}
    assert bpy.ops.lumora.struct_report(filepath=str(report)) == {"FINISHED"}
    assert len(json.loads(report.read_text())["members"]) == 4
    (folder / "Muestras.glb").write_bytes(raw)
    (folder / "Muestras.ifc").write_bytes(ifc)
    bpy.ops.object.select_all(action="DESELECT")
    beam.select_set(True)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Muestras.blend"), compress=True)
    bpy.ops.object.select_all(action="SELECT")
site.floors[0].dead += 10
assert not panel.latest_site(ctx.scene) and not panel.latest(column, ctx.scene)
assert panel.latest(beam, ctx.scene)
site.floors[0].dead -= 10
before = beam[panel.RESULT]
beam.lumora_member.dead = 5
footing.lumora_member.allowable = 0
assert bpy.ops.lumora.struct_member(batch=True) == {"CANCELLED"}
assert beam[panel.RESULT] == before
assert panel.properties(beam) == {"LM.Struct.Status": "STALE"}
assert panel.properties(footing) == {"LM.Struct.Status": "STALE"}
assert bpy.ops.lumora.struct_member() == {"FINISHED"}
beam.scale.z *= 2
ctx.view_layer.update()
assert not panel.latest(beam, ctx.scene)
try:
    panel.report_data(ctx.scene, [beam])
except ValueError:
    pass
else:
    raise AssertionError("Se exportó un cálculo obsoleto")
cad_plan.build(
    dict(
        items=[
            dict(
                id="S",
                layer="Obra",
                category="IfcColumn",
                kind="block",
                rotation=0.3,
                points=[[1, 2, 0]],
                width=0.45,
                height=3.0,
                offset=0.0,
                structuralFields={"LM_D_KNM2": 1.5, "LM_FC_MPA": 32.0},
                manufacturerFields={"Manufacturer": "Ejemplo"},
            )
        ]
    )
)
obj = next(o for o in ctx.scene.objects if "CAD.Struct.dead" in o)
assert obj["CAD.IFC.Manufacturer"] == "Ejemplo"
assert panel.dimensions(obj, "IfcColumn", ctx.scene) == [0.45, 0.45, 3]
obj.data.vertices[0].co.x += 0.5
obj.data.update()
ctx.view_layer.update()
try:
    panel.dimensions(obj, "IfcColumn", ctx.scene)
except ValueError:
    pass
else:
    raise AssertionError("Se aceptó una sección irregular")
ctx.view_layer.objects.active = obj
assert bpy.ops.lumora.struct_tags() == {"FINISHED"}
assert obj.lumora_member.dead == 1.5 and obj.lumora_member.fc == 32
addon.unregister()
print("PASS Blender structural panel, envelopes, transactions, CAD, Revit, IFC and GLB")
