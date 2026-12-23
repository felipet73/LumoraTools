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

# Create a table at the cursor without selecting any existing object.
cube.select_set(False)
bpy.context.scene.cursor.location = (4, 6, 0)
selection = scene_edit.capture({"allowEmpty": True})
assert selection["supportsCreation"] and selection["objects"] == []
top = {
    "name": "Tablero", "shape": "BOX", "size": [1.6, 0.8, 0.05],
    "position": [0, 0, 0.75], "rotation": [0, 0, 0], "bevel": 0.01,
    "material": {"color": "#814C25", "metallic": 0, "roughness": 0.5},
}
legs = [
    {"name": f"Pata {i}", "shape": "CYLINDER", "size": [0.08, 0.08, 0.725],
     "position": [x, y, 0.3625], "rotation": [0, 0, 0]}
    for i, (x, y) in enumerate([(-0.7, -0.3), (-0.7, 0.3), (0.7, -0.3), (0.7, 0.3)], start=1)
]
table = {"name": "Mesa Lumora", "offset": [0, 0, 0], "parts": [top, *legs]}
payload = {"snapshot": selection["snapshot"], "operations": [], "assemblies": [table]}

before = set(bpy.data.objects)
bpy.context.scene.cursor.location.x = 5
reject(payload, "AI_SELECTION_CHANGED")
bpy.context.scene.cursor.location.x = 4
bad_table = {**table, "parts": [top, {**legs[0], "shape": "CUSTOM_SCRIPT"}]}
reject({**payload, "assemblies": [bad_table]}, "AI_INVALID_EDITS")
assert set(bpy.data.objects) == before

summary = scene_edit.apply(payload)
assert summary == {"objects": 0, "changes": 0, "assemblies": 1, "parts": 5}, summary
root = bpy.data.objects["Mesa Lumora"]
assert tuple(root.location) == (4, 6, 0)
assert len(root.children) == 5
assert (root.children[0].parent == root and root.type == "EMPTY")
assert set(bpy.context.selected_objects) == {root, *root.children}
assert bpy.context.view_layer.objects.active == root
tablero = bpy.data.objects["Tablero"]
assert abs(tablero.dimensions.x - 3.2) < 1e-5 and tablero.modifiers[0].type == "BEVEL"
assert tablero.active_material.name.startswith("Lumora")
assert abs(bpy.data.objects["Pata 1"].matrix_world.translation.z - 0.725) < 1e-5
assert scene_edit.apply(payload) == summary
assert set(bpy.data.objects) - before == {root, *root.children}

# An attached insertion uses the selected object's origin after edits in the same plan.
for obj in list(bpy.context.selected_objects):
    obj.select_set(False)
cube.select_set(True)
selection = scene_edit.capture({"allowEmpty": True})
target = selection["objects"][0]["id"]
components = [
    {"name": shape.title(), "shape": shape, "size": [0.2, 0.2, 0.2],
     "position": [i * 0.25, 0, 0.1], "rotation": [0, 0, 0]}
    for i, shape in enumerate(("CONE", "SPHERE", "TORUS"))
]
result = scene_edit.apply({
    "snapshot": selection["snapshot"], "operations": [{"targetId": target, "action": "MOVE", "meters": [0, 0, 1]}],
    "assemblies": [{"name": "Elementos de prueba", "offset": [1, 0, 0], "anchorId": target, "parts": components}],
})
assert result == {"objects": 1, "changes": 1, "assemblies": 1, "parts": 3}
assert tuple(bpy.data.objects["Elementos de prueba"].location) == (2, 4, 2)
assert all(len(bpy.data.objects[p["name"]].data.polygons) for p in components)
print("PASS Creación desde cursor vacío, operación mixta anclada, dimensiones y reintento idempotente")

for obj in list(bpy.context.selected_objects):
    obj.select_set(False)
selection = scene_edit.capture({"allowEmpty": True})
assert selection["supportsLoft"]
torso = {**legs[0], "name": "Torso", "shape": "LOFT", "size": [0.5, 0.3, 0.7],
         "sections": [[0, 0.8, 0.9, 0, 0], [0.45, 0.7, 0.8, 0, 0.1],
                      [0.85, 1, 1, 0, 0.2], [1, 0.4, 0.5, 0, 0.2]]}
def character(part):
    return {"snapshot": selection["snapshot"], "operations": [], "assemblies": [
        {"name": "Personaje", "offset": [0, 0, 0], "parts": [part, {**components[1], "name": "Cabeza"}]}]}
for sections in (None, [], torso["sections"][::-1], [[0, 0, 1, 0, 0], [1, 1, 1, 0, 0]]):
    reject(character({**torso, "sections": sections}), "AI_INVALID_EDITS")
assert scene_edit.apply(character(torso))["parts"] == 2
body = bpy.data.objects["Torso"]
assert all(abs(a - b * 2) < 1e-5 for a, b in zip(body.dimensions, torso["size"]))
assert len(body.data.polygons) == 98
import bmesh
bm = bmesh.new()
bm.from_mesh(body.data)
assert all(edge.is_manifold for edge in bm.edges) and bm.calc_volume(signed=True) > 0
bm.free()
print("PASS Personaje con torso curvo cerrado, normales y dimensiones correctas")

# Pose the left arm and verify that only its own chain follows the bone.
for obj in list(bpy.context.selected_objects):
    obj.select_set(False)
selection = scene_edit.capture({"allowEmpty": True})
assert selection["supportsCharacter"]
parts = []
def segment(role, x, z, height):
    parts.append({"name": "Test " + role, "bone": role, "shape": "SPHERE",
                  "size": [0.16, 0.21, height], "position": [x, 0, z], "rotation": [0, 0, 0]})
segment("hips", 0, 0.9, 0.2)
segment("spine", 0, 1.2, 0.4)
segment("head", 0, 1.55, 0.3)
parts[-1].update(shape="LOFT", face=[0.14, 0.2, 0.72, 0.2],
                 sections=[[0, 0.25, 0.3, 0, 0], [0.5, 1, 1, 0, 0], [1, 0.1, 0.1, 0, 0]])
for side, sign in ((".L", 1), (".R", -1)):
    for role, z, height in [("upper_arm", 1.25, 0.3), ("forearm", 0.95, 0.3), ("hand", 0.72, 0.16),
                            ("thigh", 0.65, 0.4), ("shin", 0.27, 0.36), ("foot", 0.05, 0.1)]:
        segment(role + side, sign * (0.25 if z > 0.7 else 0.1), z, height)
def rig_payload(pieces):
    return {"snapshot": selection["snapshot"], "operations": [], "assemblies": [
        {"name": "Avatar", "offset": [1, 0, 0], "rig": True, "parts": pieces}]}
reject(rig_payload(parts[:-1]), "AI_INVALID_EDITS")
reject(rig_payload([{**parts[0], "face": []}, *parts[1:]]), "AI_INVALID_EDITS")
assert scene_edit.apply(rig_payload(parts))["parts"] == 15
rig = bpy.context.active_object
assert rig.type == 'ARMATURE' and len(rig.pose.bones) == 15 and rig.mode == "OBJECT"
assert len(bpy.data.objects["Test head"].data.vertices) > 10000
def world_vertex(role):
    obj = bpy.data.objects["Test " + role].evaluated_get(bpy.context.evaluated_depsgraph_get())
    return obj.matrix_world @ obj.data.vertices[0].co
left, right = world_vertex("hand.L"), world_vertex("hand.R")
arm = rig.pose.bones["upper_arm.L"]
arm.rotation_mode = 'XYZ'
arm.rotation_euler.x = 1.1
bpy.context.view_layer.update()
assert (left - world_vertex("hand.L")).length > 0.1
assert (right - world_vertex("hand.R")).length < 0.00001
assert len(scene_edit.capture({})["objects"]) == 16
print("PASS Armature, facial relief, posing and opposite hand isolation")
