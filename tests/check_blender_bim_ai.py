"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_ai.py"""
import json
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, bim_ai, scene
from lumora_blender.link import LinkError


def reject(token, changes, code="AI_INVALID_EDITS"):
    try:
        bim_ai.apply({"snapshot": token, "changes": changes})
    except LinkError as e:
        assert e.code == code, e.code
    else:
        raise AssertionError("invalid batch accepted")


lumora_blender.register()
scene._bonsai_file = lambda: (None, None)
a = bpy.context.active_object
a.name = "Tabique"
a["Codigo"] = 42
a.scale = (3, .2, 1.5)
a.location.z = 4.5
bpy.context.scene.unit_settings.scale_length = .5
bpy.ops.mesh.primitive_cube_add()
b = bpy.context.active_object
b.name = "Mesa"
assert bpy.ops.lumora.classify(category="IfcFurniture", level_mode="SET", level="Planta") == {"FINISHED"}
assert bim_ai.capture({})["objects"][0]["manualClass"]
assert len(bim_ai.capture({"visible": True})["objects"]) == 2
a.select_set(True)
capture = bim_ai.capture({})
first, other = [next(r for r in capture["objects"] if r["name"] == obj.name) for obj in (a, b)]
assert first["size"] == [3., .2, 1.5] and first["base"] == 1.5
assert first["area"] == 10.8 and first["triangles"] == 12
assert first["properties"] == {"Codigo": 42} and bim.edits(a) == {}
change = {"id": first["id"], "category": "IfcPlate", "level": "Piso 3",
          "properties": {"Nueva": True, "Cota base (m)": 1.5}}
token = capture["snapshot"]
for invalid in ({"id": "99"}, {"category": "IfcFake"}, {"level": "  "}, {"script": "bad"},
                {"properties": {"lumoraClass": "bad"}}, {"properties": {"X": []}},
                {"properties": {"X": float("nan")}}, {"id": first["id"]}):
    reject(token, [change, {"id": other["id"], "level": "Cambio", **invalid}])
assert bim.edits(a) == {}
for mutate in (lambda: b.select_set(False), lambda: setattr(a.location, "x", 4),
               lambda: setattr(a.data.vertices[0].co, "y", 0), lambda: a.__setitem__("Codigo", 20)):
    token = bim_ai.capture({})["snapshot"]
    mutate()
    reject(token, [change], "AI_SELECTION_CHANGED")
    assert bim.edits(a) == {}
    b.select_set(True)
message = {"snapshot": bim_ai.capture({})["snapshot"], "changes": [change]}
assert bim_ai.apply(message) == bim_ai.apply(message) == {"count": 1}
assert bim.current(a) == ("IfcPlate", "Piso 3") and bim.properties(a)["Codigo"] == 20
assert bim.current(b) == ("IfcFurniture", "Planta") and "Nueva" not in bim.properties(b)
data = scene.ifc_bytes()
assert b"IFCPLATE(" in data and b"Piso 3" in data and b"Nueva" in data
with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp) / "modelo.glb"
    assert bpy.ops.lumora.export_glb(filepath=str(target)) == {"FINISHED"}
    raw = target.read_bytes()
    doc = json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])
    extra = next(n["extras"] for n in doc["nodes"] if n["name"] == "Tabique")
    assert extra["lumoraClass"] == "IfcPlate" and extra["lumoraLevel"] == "Piso 3"
    assert extra["Lumora_Propiedades.Nueva"] is True
lumora_blender.unregister()
print("PASS reviewed BIM proposals, stale detection, IFC and GLB")
