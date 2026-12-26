"""Native steel portal, design preview, reanalysis, persisted results and rendering geometry."""

import os, sys
from pathlib import Path
import bpy, bmesh

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import metal_analysis as ui, frame_link

addon.register()
folder = Path(os.environ["FRAME_DEMO"])
ctx = bpy.context
scene = ctx.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene.lumora_struct_view = "STEEL"
scene.lumora_metal.expanded = True
site = scene.lumora_site
site.zone = "3"
site.region = "ANDES"
site.soil = "D"
site.systemx = "STEEL"
site.rx = 3
scene.lumora_metal.autoQuake = True
op = bpy.ops.lumora.metal_frame
assert op(action="EXAMPLE") == {"FINISHED"}
assert op(action="CALCULATE") == {"FINISHED"}
before = ui.current(scene)["result"]
assert op(action="SIZE") == {"FINISHED"}
trial = ui.current(scene)["result"]
assert trial["outside"] == 0 and trial["kg"] < before["kg"]
scene.lumora_metal.wind += 1
assert op(action="APPLY") == {"CANCELLED"}
scene.lumora_metal.wind -= 1
ctx.active_object.select_set(False)
assert op(action="APPLY") == {"CANCELLED"}
ctx.active_object.select_set(True)
assert op(action="APPLY") == {"FINISHED"}
m = ui.verified(scene)
print("Steel", before["kg"], m["kg"], m["connection"]["pattern"], flush=True)
assert op(action="DETAIL") == {"FINISHED"}
assert ctx.scene != scene
seams = [o for o in ctx.scene.objects if o.get("Tipo") == "Alma–ala"]
assert len(seams) == 8 and all(
    o["Cateto_mm"] == next(r["cap"]["seam"] for r in m["members"] if r["name"] == m["host"]) for o in seams
)
for obj in ctx.scene.objects:
    if obj.type == "MESH":
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        assert all(e.is_manifold for e in bm.edges), obj.name
        bm.free()
assert (
    sum(obj.name.startswith("Perno") for obj in ctx.scene.objects) == 2 * m["connection"]["pattern"]["rows"]
)
ctx.window.scene = scene
assert bpy.ops.lumora.metal_pdf(filepath=str(folder / "Memoria.pdf")) == {"FINISHED"}
path = folder / "Portico-072.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
assert ui.verified(ctx.scene)["kg"] == trial["kg"]
status = frame_link.inspect(dict(product="ETABS"))
assert status["metal"]["seismic"]["base"] > 0 and status["frame"] is None
request = dict(product="ETABS", format="metal", revision=status["metal"]["revision"])
assert frame_link.package(request)["mime"] == "application/pdf"
ctx.scene.lumora_metal.dead += 1
try:
    frame_link.package(request)
except frame_link.LinkError:
    pass
else:
    raise AssertionError("Se descargó una memoria desactualizada")
print("OK · pórtico y detalle")
addon.unregister()
