"""Run with blender --background --factory-startup --python-exit-code 1 --python tests/check_blender_scene_edit.py."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import bpy
from lumora_blender import scene_edit
from lumora_blender import register

register()
cube = bpy.context.active_object
other = cube.copy()
other.name = "Otro objeto, fuera de la selección"
bpy.context.collection.objects.link(other)
other.select_set(False)
cube.select_set(True)
bpy.context.scene.unit_settings.scale_length = 0.5

def plan():
    result = scene_edit.capture({})
    assert [item["name"] for item in result["objects"]] == ["Cube"]
    return result["snapshot"], result["objects"][0]["id"]

def reject(message, code):
    try:
        scene_edit.apply(message)
    except scene_edit.LinkError as error:
        assert error.code == code, (error, code)
    else:
        raise AssertionError(code)

token, target = plan()
reject({"snapshot": token, "operations": [
    {"targetId": target, "action": "MOVE", "meters": [0, 2, 0]},
    {"targetId": scene_edit._uid(other), "action": "RENAME", "name": "Unexpected"},
]}, "AI_INVALID_EDITS")
assert cube.location.length == 0
other.select_set(True)
reject({"snapshot": token, "operations": [{"targetId": target, "action": "MOVE", "meters": [0, 2, 0]}]}, "AI_SELECTION_CHANGED")
other.select_set(False)
token, target = plan()
cube.location.x = 1
reject({"snapshot": token, "operations": [{"targetId": target, "action": "MOVE", "meters": [0, 2, 0]}]}, "AI_SELECTION_CHANGED")
cube.location.x = 0
token, target = plan()
payload = {"snapshot": token, "operations": [
    {"targetId": target, "action": "MOVE", "meters": [0, 2, 0]},
    {"targetId": target, "action": "ROTATE", "degrees": [0, 0, 90]},
    {"targetId": target, "action": "SCALE", "factors": [2, 1, 1]},
    {"targetId": target, "action": "RENAME", "name": "Módulo Lumora"},
    {"targetId": target, "action": "MATERIAL", "color": "#0A54AA", "roughness": 0.55, "metallic": 0.05},
    {"targetId": target, "action": "BEVEL", "meters": 0.02, "segments": 3},
]}
result = scene_edit.apply(payload)
assert result == {"objects": 1, "changes": 6}, result
assert scene_edit.apply(payload) == result
assert cube.name == "Módulo Lumora" and tuple(cube.location) == (0, 4, 0)
assert abs(cube.rotation_euler.z - 1.5708) < 0.001
assert cube.scale.x == 2 and len(cube.modifiers) == 1 and abs(cube.modifiers[0].width - 0.04) < 1e-6
assert cube.material_slots[0].material.name.startswith("Lumora")
assert other.location.length == 0 and not other.modifiers
assert not other.material_slots or not other.material_slots[0].material.name.startswith("Lumora")
print("PASS Blender real: 6 operaciones, unidades, selección cambiada, material aislado y reintento idempotente")
