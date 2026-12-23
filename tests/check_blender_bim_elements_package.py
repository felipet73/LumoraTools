"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_elements_package.py"""
import base64
import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_blender_bim_compare import addon
from lumora_blender import bim_blend, bim_draft, bim_restore, bim_preview_3d
from lumora_blender.bim_preview_groups import SelectionGroups
from lumora_blender.link import LinkError


def reject(fn, payload, code):
    try:
        bim_blend.finish(fn(payload))
    except LinkError as exc:
        assert exc.code == code, exc.code
        return
    raise AssertionError(code)


addon.register()
with tempfile.TemporaryDirectory(prefix="private_workstation_") as root:
    path = Path(root) / "PrivateProject.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    original = path.read_bytes()
    cube = bpy.data.objects["Cube"]
    bpy.ops.mesh.primitive_cube_add(location=(12, 3, 4))
    other = bpy.context.object
    other.name = "NeverShareMe"
    cube.parent = other
    cube.location = (1, 2, 3)
    cube["private"] = "OutsideSelection"
    cube["GlobalId"] = "one"
    cube.modifiers.new("Bevel", 'BEVEL')
    image = bpy.data.images.new("Wood", width=16, height=16)
    image.generated_color = (.5, .3, .1, 1.)
    image.filepath_raw = "//Wood.png"
    image.file_format = "PNG"
    image.save()
    texture = Path(root) / "Wood.png"
    expected = texture.read_bytes()
    mat = bpy.data.materials.new("Oak")
    mat.use_nodes = True
    tree = mat.node_tree
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    tree.links.new(node.outputs[0], tree.nodes["Principled BSDF"].inputs[0])
    cube.data.materials.clear()
    cube.data.materials.append(mat)
    cube.data.materials.append(bpy.data.materials.new("PrivateUnusedMaterial"))
    bpy.context.view_layer.update()
    model = bim_draft.model_key()
    start = bim_restore.handle(dict(operation="begin", workspace="example", model=model,
        file=dict(name=path.name, scene=bpy.context.scene.name)))
    assert start["packElements"]
    msg = dict(operation="packElements", token=start["token"], key="plan", name="Chairs",
               model=model, confirmed=True, version="v", members=[bim_draft._digest(["MESH", "one", None])])
    session = bim_restore._current
    session.plan = ("plan", [], [])
    preview = object.__new__(bim_preview_3d.InteractivePreview)
    preview.selection = SimpleNamespace(version="v")
    session.preview = preview
    session.groups = SimpleNamespace(available=True, groups={"Chairs": msg["members"]})
    session.groups.project = lambda m, s: SelectionGroups.project(session.groups, m, s)
    reject(bim_restore.handle, dict(msg, version="x"), "BLEND_GROUP_STALE")
    reject(bim_restore.handle, dict(msg, members=["a" * 64]), "BLEND_GROUP_STALE")
    other["GlobalId"] = "one"
    reject(bim_restore.handle, msg, "BLEND_GROUP_MISSING")
    del other["GlobalId"]
    ref = tree.nodes.new("ShaderNodeTexCoord")
    ref.object = other
    reject(bim_restore.handle, msg, "BLEND_GROUP_UNSUPPORTED")
    tree.nodes.remove(ref)
    before = set(bpy.data.user_map())
    packed = bim_blend.finish(bim_restore.handle(msg))
    assert set(bpy.data.user_map()) == before
    assert path.read_bytes() == original and not image.packed_file and cube.parent == other
    assert packed["resources"]["packed"] == 1 and session.preview is preview
    raw = base64.b64decode(packed["base64"])
    assert not any(k in raw for k in (b"NeverShareMe", b"PrivateProject", b"private_workstation_",
                                     b"OutsideSelection", b"PrivateUnusedMaterial"))
    texture.unlink()
    reject(bim_restore.handle, msg, "BLEND_PACK_FAILED")
    session.preview = None
    bim_restore.reset()
    bpy.ops.wm.read_factory_settings(use_empty=False)
    dest = bpy.data.objects["Cube"]
    dest.location.x = 100
    dest["private"] = "keep"
    status = bim_blend.handle(dict(operation="activityStatus"))
    assert status["importElements"]
    req = dict(packed, operation="importElements", group="Chairs", total=1,
               document=status["document"], confirmed=True, model=model)
    before = set(bpy.data.user_map())
    reject(bim_blend.handle, dict(req, document="x"), "BIM_DRAFT_CHANGED")
    reject(bim_blend.handle, dict(req, digest="x"), "BLEND_INTEGRITY")
    # Even a correctly hashed model is not a library of detached group pieces.
    reject(bim_blend.handle, dict(req, size=len(original), digest=hashlib.sha256(original).hexdigest(),
                                   base64=base64.b64encode(original).decode()), "BLEND_GROUP_IMPORT_FAILED")
    reject(bim_blend.handle, dict(req, total=3), "BLEND_GROUP_IMPORT_FAILED")
    reject(bim_blend.handle, dict(req, model="x"), "BLEND_GROUP_IMPORT_FAILED")
    with patch.object(bim_blend.bim_activity, "frame", side_effect=RuntimeError()):
        reject(bim_blend.handle, req, "BLEND_GROUP_IMPORT_FAILED")
    assert set(bpy.data.user_map()) == before
    result = bim_blend.handle(req)
    assert result["selected"] == 1 and not bpy.data.filepath
    imported = bpy.data.collections[result["collection"]].objects[0]
    assert bpy.context.selected_objects == [imported] and imported != dest
    assert not imported.parent and tuple(imported.location) == (13, 5, 7)
    assert len(imported.data.vertices) > 8 and len(imported.material_slots) == 1
    tree = imported.material_slots[0].material.node_tree
    assert tree.nodes["Principled BSDF"].inputs[0].links[0].from_node.image.packed_file.data == expected
    assert dest["private"] == "keep" and dest.location.x == 100
    destination = Path(root) / "Receiver.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(destination))
    bpy.ops.wm.open_mainfile(filepath=str(destination), load_ui=False, use_scripts=False)
    imported = bpy.data.collections[result["collection"]].objects[0]
    tree = imported.material_slots[0].material.node_tree
    assert tree.nodes["Principled BSDF"].inputs[0].links[0].from_node.image.packed_file.data == expected
    assert bpy.data.objects["Cube"]["private"] == "keep"
addon.unregister()
print("PASS isolated native group library, dependency refusal, embedded textures, additive import, collisions and rollback")
