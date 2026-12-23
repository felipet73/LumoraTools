"""Build a private, indexed Blender library without opening it in the user's session."""
import json
from pathlib import Path
import sys
from uuid import uuid4

import bpy

# Blender starts this script in a separate factory session.
sys.path.insert(0, str(Path(__file__).parent))
from bim_diff_worker import _appearance, _persistent_id, _properties  # noqa: E402


def index(root):
    scene_name = (root / "scene.txt").read_text(encoding="utf-8")
    result = bpy.ops.wm.open_mainfile(filepath=str(root / "source.blend"), load_ui=False, use_scripts=False)
    if "FINISHED" not in result or scene_name not in bpy.data.scenes:
        raise ValueError("Scene unavailable")
    scene = bpy.data.scenes[scene_name]
    if scene != bpy.context.scene:
        bpy.context.window.scene = scene
    bpy.context.view_layer.update()
    marker = "_lumora_" + uuid4().hex
    rows, materials, images = [], {}, {}
    objects = sorted(scene.objects, key=lambda o: o.name)
    local = set()
    for i, obj in enumerate(objects):
        props = _properties(obj)
        _, refs, _ = _appearance(obj, materials, images)
        rows.append({
            "name": obj.name, "type": obj.type, "uid": _persistent_id(props),
            "position": list(obj.matrix_world.translation),
            "linked": bool(obj.library or obj.override_library),
            "collections": [c.name for c in obj.users_collection if c != scene.collection],
            "root": scene.collection in obj.users_collection,
            "materials": [s.name for s in obj.material_slots if s.material][:12],
            "textures": sorted({ref[2][0] for ref in refs})[:12],
            "external": any(not ref[2][-1] and ref[2][4] for ref in refs),
        })
        if not rows[-1]["linked"]:
            # The append operation may rename any data-block. These private
            # markers let us identify dependencies even when names collide.
            obj[marker] = i
            local.add(obj)
    for image in bpy.data.images:
        if not image.library and image.filepath.startswith("//"):
            image[marker] = image.filepath
    if local:
        bpy.data.libraries.write(str(root / "objects.blend"), local, path_remap='NONE')
    (root / "index.json").write_text(json.dumps({"marker": marker, "rows": rows}), encoding="utf-8")


if __name__ == "__main__":
    index(Path(sys.argv[-1]))
