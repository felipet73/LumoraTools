"""Run in a factory Blender with FRAME_DEMO set to an output directory."""

import base64
import os
import sys
from pathlib import Path
import bpy
import bmesh

folder = Path(os.environ["FRAME_DEMO"])
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import metal_space_ui as ui, frame_link

addon.register()
ctx = bpy.context
scene = ctx.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene.lumora_struct_view = "STEEL"
scene.lumora_space.expanded = True
op = bpy.ops.lumora.space_steel
braced = os.environ.get("FRAME_BRACED") == "1"
assert op(action="BRACED" if braced else "EXAMPLE") == {"FINISHED"}
scene.lumora_space.arm = 3.0
assert op(action="CALCULATE") == {"FINISHED"}
s = ui.inspect(scene)
assert s["bars"] == 8 and len(s["panels"]) == 4 and len(s["bases"]) == 4
if braced:
    assert len(s["braces"]) == 8 and {d["axis"] for d in s["braces"]} == {"X", "Y"}
    assert all(d["peak"] <= 1 for d in s["braces"])
    assert sum(g.get("kind") == "MOMENT" and "error" not in g for g in s["joints"]) == 2, s["joints"]
    assert any("Calificar" in note for note in s["reviews"])
else:
    assert s["pending"] == 2 and "Eje Y" in s["reviews"][0]
    assert len(s["torsion"]) == 10 and max(t["bimoment"] for t in s["torsion"]) > 0
    assert sum(j.get("kind") == "WEB" and "error" not in j for j in s["joints"]) == 2
    assert len([b for b in s["bases"] if b.get("peak", 2) <= 1]) == 4
print(s["revision"], s["nodes"], s["cases"], s["pending"], s["bases"][0], flush=True)
assert op(action="PREVIEW") == {"FINISHED"}
view = ctx.scene
assert view != scene
assert all("search" in b and b["count"] == len(b["centers"]) for b in s["bases"])
for tag, key in (("Anclaje", "count"), ("Longitudinal_mm", "count"), ("Estribo_mm", "ties")):
    assert sum(tag in ob for ob in view.objects) == sum(
        (b if tag == "Anclaje" else b["cage"])[key] for b in s["bases"]
    )
assert bpy.ops.lumora.metal(view=9) == {"FINISHED"}
assert all(ob.hide_render and ob.hide_viewport for ob in view.objects if ob.get("lumora_cover"))
if not braced:
    assert sum("Llave_mm" in ob for ob in view.objects) == 4
    assert bpy.ops.lumora.metal(view=10) == {"FINISHED"}
assert bpy.ops.lumora.metal(view=3) == {"FINISHED"}
assert not any(ob.hide_render or ob.hide_viewport for ob in view.objects if ob.get("lumora_cover"))
if braced:
    assert len([ob for ob in view.objects if "Solape_mm" in ob]) == 8
    assert len([ob for ob in view.objects if "Eje_PEAC" in ob]) == 16
    assert len(view.lumora_space.overlay.data.edges) == 16
    assert len([ob for ob in view.objects if "Filete_mm" in ob and "Vano_PEAC" in ob]) == 32
    assert len([ob for ob in view.objects if "Cruce_MPa" in ob]) == 8
    assert len([ob for ob in view.objects if "H1_PEAC" in ob]) == 4
    assert s["capacity"]["cases"] == 112 and not s["capacity"]["failed"]
    assert all(b["peak"] > 1 and "7.5" in b["case"] for b in s["bases"])
    for i in (5, 6, 7, 8):
        assert bpy.ops.lumora.metal(view=i) == {"FINISHED"} and view.camera.get("lumora_bridge_camera") == i
else:
    assert len([ob for ob in view.objects if "Demanda_capacidad" in ob]) == 4
    assert bpy.ops.lumora.metal(view=4) == {"FINISHED"} and view.camera.get("lumora_bridge_camera") == 4
bpy.ops.lumora.metal(view=1)
assert len([ob for ob in view.objects if "radius_mm" in ob]) == 4
wire = view.lumora_space.overlay
assert wire and len(wire.data.vertices) == 8
view.lumora_space.step = 1
v = [list(a.co) for a in wire.data.vertices]
view.lumora_space.factor = 150
assert v != [list(a.co) for a in wire.data.vertices]
view.lumora_space.step = 10
view.lumora_space.factor = 50
for ob in view.objects:
    if ob.type == "MESH" and ob != wire:
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        assert all(e.is_manifold for e in bm.edges), ob.name
        bm.free()
ctx.window.scene = scene
pdf = folder / "Acero-3D.pdf"
assert bpy.ops.lumora.space_pdf(filepath=str(pdf)) == {"FINISHED"}
model = folder / "Acero-3D.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(model))
info = frame_link.inspect(dict(product="ETABS"))
assert info["space"]["revision"] == s["revision"]
message = dict(product="ETABS", format="space", revision=s["revision"])
assert base64.b64decode(frame_link.package(message)["base64"]) == pdf.read_bytes()
for prop in ("cover", "maxAnchors", "grout", "cageFy", "anchorMode"):
    original = getattr(ctx.scene.lumora_space, prop)
    setattr(ctx.scene.lumora_space, prop, "RODS" if prop == "anchorMode" else original - 1)
    assert frame_link.inspect(message)["spaceStale"]
    setattr(ctx.scene.lumora_space, prop, original)
    assert frame_link.inspect(message)["space"]["revision"] == s["revision"]
if braced:
    ctx.scene.lumora_space.gussetMax = 36
    assert frame_link.inspect(message)["spaceStale"]
    ctx.scene.lumora_space.gussetMax = 100
    ctx.scene.lumora_space.braceAxes = "X"
    assert frame_link.inspect(message)["spaceStale"]
    ctx.scene.lumora_space.braceAxes = "XY"
    ctx.scene.lumora_space.jointK = 10
    assert frame_link.inspect(message)["spaceStale"]
    ctx.scene.lumora_space.jointK = 40
    assert frame_link.inspect(message)["space"]["revision"] == s["revision"]
ctx.scene.lumora_space.arm = 5
assert frame_link.inspect(message)["spaceStale"]
ctx.scene.lumora_space.arm = 3
ctx.scene.objects[s["joints"][0]["name"]].lumora_steel_ends.mode = "BOTH"
assert frame_link.inspect(message)["spaceStale"]
ctx.scene.objects[s["joints"][0]["name"]].lumora_steel_ends.mode = "DEFAULT"
assert frame_link.inspect(message)["space"]["revision"] == s["revision"]
ctx.scene.lumora_space.windY += 1
assert frame_link.inspect(message)["spaceStale"]
try:
    frame_link.package(message)
except frame_link.LinkError:
    pass
else:
    raise AssertionError("Memoria antigua")
print("OK · acero espacial")
addon.unregister()
