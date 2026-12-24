"""Native smoke test using the two stages of check_blender_walls."""

import os, sys, json
from pathlib import Path
from zipfile import ZipFile
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_panel, frame_link, frame_ifc, cad_openings

folder = Path(os.environ["FRAME_DEMO"])
addon.register()
ctx = bpy.context
op = bpy.ops.lumora.wall_fem
bpy.ops.wm.open_mainfile(filepath=str(folder / "Muros-068.blend"))
s = ctx.scene
model = frame_panel.solved(ctx)
host = next(p for p in model["parts"] if p["kind"] == "IfcWall")
ob = s.objects[host["name"]]
w, t, h = host["size"]
length = max(w, t)
holes = [[0.6, 1.4, 0, 2.1], [0.6, 1.4, 3, 5.1]]
verts, faces = cad_openings.cut_segment(length, min(w, t), h, holes)
mesh = bpy.data.meshes.new("Puertas")
scale = s.unit_settings.scale_length
from mathutils import Vector
from lumora_blender.frame_geometry import world


def local(x, y, z):
    a, b, c = host["center"]
    p = [a + x - length / 2, b + y, c + z - h / 2] if w > t else [a - y, b + x - length / 2, c + z - h / 2]
    return ob.matrix_world.inverted() @ (Vector(world(model, p)) / scale)


mesh.from_pydata([local(*v) for v in verts], [], faces)
mesh.update()
ob.data = mesh
ctx.view_layer.update()
frame_panel.calculate(ctx, False)
frame_panel.calculate(ctx, True)
assert op(action="RUN") == {"FINISHED"}
m = frame_panel.solved(ctx)
assert m["fem"]["summary"]["openings"] == 2
assert b"VanosPasantes" in frame_ifc.snapshot(m)
(folder / "perforado.ifc").write_bytes(frame_ifc.snapshot(m))
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Vanos-070.blend"), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(folder / "Muros-069.blend"))
s = ctx.scene
bpy.ops.object.select_all(action="DESELECT")
for p in frame_panel.solved(ctx)["parts"]:
    if p["kind"] == "IfcWall":
        obj = s.objects[p["name"]]
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
opts = s.lumora_steel
opts.expand_walls = False
opts.expand_fem = True
opts.fem_refine = True
opts.soil_kpa = 150
before = frame_link.inspect(dict(product="ETABS"))["frame"]
assert op(action="ADD") == {"FINISHED"}
state = s[frame_panel.KEY]
assert op(action="ADD") == {"CANCELLED"} and state == s[frame_panel.KEY]
opts.fem_sill = 3
assert op(action="ADD") == {"FINISHED"}
path = folder / "Muros-070.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
after = frame_link.inspect(dict(product="ETABS"))["frame"]
assert before["revision"] == after["revision"] and before["detailRevision"] != after["detailRevision"]
print(after["wallFEM"], flush=True)
assert after["wallFEM"]["openings"] == 8 and after["wallFEM"]["difference"] < 0.05
for route in ("OPEN_BIM", "TRADITIONAL"):
    ctx.scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        assert json.loads(z.read("muros-mef.json"))["summary"] == after["wallFEM"]
assert op(action="CLEAR") == {"FINISHED"}
assert not frame_panel.solved(ctx)["fem"]["additional"]
assert op(action="DROP") == {"FINISHED"}
assert "fem" not in frame_panel.solved(ctx)
print("OK · vanos físicos, hipótesis, revisión y expediente")
addon.unregister()
