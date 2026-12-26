"""Blender integration, after check_blender_fem, including stale-preview protection."""

import os, sys, json
from pathlib import Path
from zipfile import ZipFile
import bpy
from mathutils import Vector

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_panel, frame_link, cad_openings, rebar_panel, resize_panel
from lumora_blender.frame_geometry import world

folder = Path(os.environ["FRAME_DEMO"])
addon.register()
ctx = bpy.context
op = bpy.ops.lumora.fem_steel
bpy.ops.wm.open_mainfile(filepath=str(folder / "Muros-070.blend"))
s = ctx.scene
before = s[frame_panel.KEY]
assert op(action="PREVIEW") == {"FINISHED"}
assert resize_panel.FEM_PLAN["blocks"]
assert op(action="APPLY") == {"CANCELLED"}
assert s[frame_panel.KEY] == before
assert op(action="CANCEL") == {"FINISHED"}
model = frame_panel.solved(ctx)
scale = s.unit_settings.scale_length
for host in model["parts"]:
    if host["kind"] != "IfcWall":
        continue
    ob = s.objects[host["name"]]
    rebar_panel.remove(rebar_panel.children(ob))
    if rebar_panel.KEY in ob:
        del ob[rebar_panel.KEY]
    w, t, h = host["size"]
    length = max(w, t)
    holes = [[0.6, 1.4, 0, 2.1], [0.6, 1.4, 3, 5.1]]
    verts, faces = cad_openings.cut_segment(length, min(w, t), h, holes)
    mesh = bpy.data.meshes.new("Puertas")

    def local(x, y, z):
        a, b, c = host["center"]
        p = (
            [a + x - length / 2, b + y, c + z - h / 2]
            if w > t
            else [a - y, b + x - length / 2, c + z - h / 2]
        )
        return ob.matrix_world.inverted() @ (Vector(world(model, p)) / scale)

    mesh.from_pydata([local(*v) for v in verts], [], faces)
    mesh.update()
    ob.data = mesh
ctx.view_layer.update()
frame_panel.calculate(ctx, False)
frame_panel.calculate(ctx, True)
assert bpy.ops.lumora.wall_fem(action="RUN") == {"FINISHED"}
assert op(action="PREVIEW") == {"FINISHED"}
print("Bloqueos", resize_panel.FEM_PLAN["blocks"], flush=True)
o = s.lumora_steel
o.wall_max += 50
assert op(action="APPLY") == {"CANCELLED"}
o.wall_max -= 50
assert op(action="APPLY") == {"FINISHED"}
s.lumora_struct_view = "STEEL"
path = folder / "Muros-071.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
after = frame_link.inspect(dict(product="ETABS"))["frame"]
net = after["steelReview"]["femSteel"]
assert len(net) == 4 and sum(c["couplings"] for c in net) == 8
print(net[0])
for route in ("OPEN_BIM", "TRADITIONAL"):
    ctx.scene.lumora_dossier.delivery = route
    path = folder / (route + "-071.zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        assert len(json.loads(z.read("armado-mef.json"))) == 4
print("OK · Armado físico MEF y expediente")
addon.unregister()
