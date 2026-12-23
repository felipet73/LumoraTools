"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_view.py"""
from pathlib import Path
import sys
import json
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, bim_ai, scene
from lumora_blender.link import LinkError

lumora_blender.register()
ctx = bpy.context
a = ctx.active_object
a.color = (0.2, 0.5, 0.7, 0.8)
original_color = tuple(a.color)
material = a.active_material
bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
b = ctx.active_object
bpy.ops.mesh.primitive_cube_add(location=(6, 0, 0))
c = ctx.active_object
c.hide_set(True)
a.select_set(True)
space = next(area for area in ctx.screen.areas if area.type == "VIEW_3D").spaces.active
space.shading.type = "WIREFRAME"
space.shading.color_type = "RANDOM"


def capture(model=False):
    global token, ids
    fn = bim_ai.capture_model if model else bim_ai.capture
    data = fn({"syncSelection": True, "visible": True})
    token = data["snapshot"]
    ids = {o["name"]: o["id"] for o in data["objects"]}
    assert data["reviewView"]


def action(operation, *objects, **kwargs):
    return bim_ai.review_view({"snapshot": token, "operation": operation,
                               "ids": [ids[o.name] for o in objects], **kwargs})


def original():
    assert tuple(a.color) == original_color and a.active_material == material
    assert space.shading.type == "WIREFRAME" and space.shading.color_type == "RANDOM"
    assert not a.hide_get() and not b.hide_get() and c.hide_get()


capture()
assert len(ids) == 2
for invalid in ({"ids": []}, {"ids": ["1", "1"]}, {"ids": ["1", "999"]}, {"snapshot": "stale"}):
    try:
        action("hide", a, **invalid)
    except LinkError:
        pass
    else:
        raise AssertionError(invalid)
    original()
action("hide", a)
assert a.hide_get() and not b.hide_get()
action("show", a)
assert not a.hide_get()
action("isolate", b)
assert a.hide_get() and not b.hide_get() and c.hide_get()
assert not bpy.data.objects["Camera"].hide_get()
action("isolate", a)
assert not a.hide_get() and b.hide_get() and c.hide_get()
assert action("colors", issues={ids[a.name]: "conflict", ids[b.name]: "low"})["colored"]
assert a.color[0] > 0.9 and b.color[1] > 0.3
assert a.active_material == material and not bim.edits(a)
assert space.shading.type == "SOLID" and space.shading.color_type == "OBJECT"
status = bim_ai.selection({"snapshot": token, "inspect": list(ids.values())})["view"]
assert status == {"changed": True, "colored": True, "hidden": [ids[b.name]]}
action("colors", issues={ids[b.name]: "level"})
assert tuple(a.color) == original_color and b.color[2] > 0.9
action("colors", issues={})
assert b.hide_get() and space.shading.type == "WIREFRAME"
action("colors", issues={ids[a.name]: "low"})
assert bim_ai.apply({"snapshot": token, "changes": [{"id": ids[b.name], "level": "Piso"}]}) == {"count": 1}
assert bim.current(b)[1] == "Piso"
original()
capture(True)
action("show", c)
assert not c.hide_get()
action("isolate", c)
assert a.hide_get() and b.hide_get() and not c.hide_get()
action("restore", snapshot="old")
assert a.hide_get()
action("restore")
original()
action("hide", b)
action("colors", issues={ids[a.name]: "low"})
with tempfile.TemporaryDirectory() as folder:
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(folder) / "clean.blend"))
    original()
action("hide", a)
assert bpy.ops.lumora.restore_bim_view() == {"FINISHED"}
original()
action("isolate", a)
raw = scene._glb_bytes()
doc = json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])
assert {n["name"] for n in doc["nodes"] if "mesh" in n} == {a.name, b.name}
original()
action("isolate", a)
data = scene.ifc_bytes()
assert b.name.encode() in data
original()
action("hide", a)
capture()
original()
action("hide", a)
action("colors", issues={ids[a.name]: "conflict"})
lumora_blender.unregister()
original()
print("PASS visibility, isolation, highlights and restoration on apply, save, reset and close")
