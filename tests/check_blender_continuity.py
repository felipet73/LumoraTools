"""Blender headless check. FRAME_DEMO optionally retains the two revisions."""

import json
import os
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
from test_steel_continuity import variant
import lumora_blender as addon
from lumora_blender import frame_panel, frame_report, frame_link, resize_panel, rebar_panel, steel_checks

structure, cages = variant(4, 0.5, 4, 20)
addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene = ctx.scene
scene.lumora_struct_view = "FRAME"
opts = scene.lumora_frame
opts.earthquake = opts.rigid = opts.infer = True
opts.beam, opts.column = 0.5, 0.8
site = scene.lumora_site
site.zone, site.region, site.soil = "4", "ANDES", "D"
site.rx, site.ry = 8, 5
site.systemx = site.systemy = "RC"
for p in structure["input"]["parts"]:
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple((x + y) / 2 for x, y in zip(p["lo"], p["hi"])))
    obj = ctx.active_object
    obj.name = p["name"]
    obj.dimensions = tuple(y - x for x, y in zip(p["lo"], p["hi"]))
    obj["ifc_class"] = p["kind"]
    obj["ifc_storey"] = "Nivel " + p["name"].split("_")[-1] if "_" in p["name"] else "Nivel 1"
    obj.lumora_member.live = p.get("live", 0)
    obj.display_type = "WIRE"
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
model = frame_panel.solved(ctx)
for p in model["parts"]:
    obj = scene.objects[p["name"]]
    recipe = cages[obj.name]["options"]
    cage = rebar_panel.steel.layout(p, recipe)
    rebar_panel.place(obj, cage, model["basis"], scene.unit_settings.scale_length)
    obj[rebar_panel.KEY] = json.dumps(recipe)
ctx.view_layer.update()
bpy.ops.object.select_all(action="DESELECT")
ctx.view_layer.objects.active = scene.objects["C00"]
for area in ctx.screen.areas:
    if area.type == "VIEW_3D":
        space = area.spaces.active
        space.region_3d.view_distance = 16
        space.region_3d.view_location = (3, 1.93, 4.2)
        space.overlay.show_floor = False
        space.shading.color_type = "MATERIAL"
        space.show_region_ui = True

folder = Path(os.environ["FRAME_DEMO"]) if os.environ.get("FRAME_DEMO") else None
op = bpy.ops.lumora.steel_resize
scene.lumora_steel.stock_mm = 9000
initial = frame_link.inspect({"product": "ETABS"})["frame"]
if folder:
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Tres-pisos-antes.blend"), copy=True, compress=True)
assert op(action="CONTINUITY") == {"FINISHED"}
preview = resize_panel.PLAN
print("preview", preview["changed"], preview["stop"], flush=True)
assert preview["after"]["splices"] == 48
assert initial == frame_link.inspect({"product": "ETABS"})["frame"]
assert op(action="APPLY") == {"FINISHED"}
after = frame_link.inspect({"product": "ETABS"})["frame"]
report = after["columnContinuity"]
assert len(report) == 4 and all(s["connections"] == 2 for s in report)
assert after["steelReview"]["outside"] == initial["steelReview"]["outside"] == 0
assert after["steelReview"]["starters"] == 48
assert after["steelReview"]["pending"] < initial["steelReview"]["pending"]
print(
    "Before and after",
    [
        (k, initial["steelReview"][k], after["steelReview"][k])
        for k in ("pending", "outside", "splices", "starters")
    ],
)
if folder:
    import csv

    cages = rebar_panel.collect(scene, model)
    with open(folder / "Controles.csv", "w", encoding="utf-8-sig", newline="") as dst:
        writer = csv.writer(dst, delimiter=";")
        writer.writerow(["Pieza", "Control", "Estado", "Detalle", "Referencia"])
        for r in steel_checks.audit(model, cages)["rows"]:
            writer.writerow([r[k] for k in ("host", "item", "state", "detail", "source")])
    with open(folder / "Despiece.csv", "w", encoding="utf-8-sig", newline="") as dst:
        writer = csv.writer(dst, delimiter=";")
        writer.writerow(
            [
                "Pieza de inicio",
                "Barra",
                "Diámetro (mm)",
                "Cantidad",
                "L individual (m)",
                "L total (m)",
                "Acero (kg)",
            ]
        )
        for n, c in sorted(cages.items()):
            for row in rebar_panel.steel.schedule(c):
                writer.writerow(
                    [n, *[str(round(v, 5)).replace(".", ",") if isinstance(v, float) else v for v in row]]
                )
    (folder / "Lineas.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Tres-pisos-despues.blend"), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(folder / "Tres-pisos-despues.blend"))
    assert op(action="REVIEW") == {"FINISHED"}
    assert frame_link.inspect({"product": "ETABS"})["frame"]["columnContinuity"] == report
assert op(action="CONTINUITY") == {"FINISHED"}
assert not resize_panel.PLAN["changed"]
print("PASS · four lines, eight joints, physical lap groups, reloaded without duplicates")
