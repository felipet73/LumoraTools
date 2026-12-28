"""Independent slabs with Portico.blend from check_blender_frame.py. Output in FRAME_DEMO."""

import os
import sys
from pathlib import Path
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender
from lumora_blender import frame_link, frame_panel

lumora_blender.register()
ctx = bpy.context
folder = Path(os.environ["FRAME_DEMO"])
ctx.scene.lumora_frame.rigid = False
for obj in ctx.scene.objects:
    if obj.name.startswith("Losa "):
        obj.lumora_frame.shell = True
        obj.lumora_frame.divisions = 3
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
info = frame_link.inspect(dict(product="ETABS"))["frame"]
print("Láminas", info["components"])
assert info["components"]["shells"] == 36 and info["components"]["combinations"] == 24
model = frame_panel.solved(ctx)
assert len(model["nodes"]) == 62 and len(model["bars"]) == 54
assert abs(model["result"]["totals"][1] - 192) < .001
assert max(model["result"]["balance"]) < 1e-6
overlay = frame_panel.overlay_geometry(model, .1, "Servicio D+L", 100)
edges = [points for kind,points,_ in overlay if kind == "LINES"]
assert len(edges[0]) == len(edges[1]) > 2*len(model["bars"])
assert bpy.ops.lumora.frame_export(mode="zip", filepath=str(folder/"Laminas.zip")) == {"FINISHED"}
bpy.ops.wm.save_as_mainfile(filepath=str(folder/"Laminas.blend"), compress=True)
