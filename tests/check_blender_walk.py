"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_walk.py"""
import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import scene, bim

bpy.utils.register_class(bim.LUMORA_OT_interaction)
try:
    door = bpy.context.active_object
    door.name = "Puerta"
    assert bpy.ops.lumora.bim_interaction(kind="hinge-right") == {"FINISHED"}
    bpy.ops.object.empty_add()
    lift = bpy.context.active_object
    lift.name = "Cabina"
    assert bpy.ops.lumora.bim_interaction(kind="lift", stops="3.5,0,-3,3.5") == {"FINISHED"}
    assert lift["lumoraStops"] == "-3.0,0.0,3.5"
    for invalid in ["0", "1,2", "0,NaN", "0,inf", "2,,0"]:
        try:
            bim.lift_stops(invalid)
        except ValueError:
            continue
        raise AssertionError(invalid)
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.active_object.parent = lift
    assert bpy.ops.lumora.bim_interaction(kind="stairs") == {"FINISHED"}
    raw = scene._glb_bytes()
    gltf = json.loads(raw[20:20+int.from_bytes(raw[12:16], "little")])
    entries = {n["name"]: n.get("extras", {}) for n in gltf["nodes"]}
    assert entries["Puerta"]["lumoraInteraction"] == "hinge-right"
    assert entries["Cabina"]["lumoraInteraction"] == "lift"
    assert entries["Cabina"]["lumoraStops"] == "-3.0,0.0,3.5"
    assert any(d.get("lumoraInteraction") == "stairs" for d in entries.values())
    assert bpy.ops.lumora.bim_interaction(kind="auto") == {"FINISHED"}
    assert "lumoraInteraction" not in bpy.context.active_object
    print("PASS GLB leaf, grouped lift, stops, stairs and validation")
finally:
    bpy.utils.unregister_class(bim.LUMORA_OT_interaction)
