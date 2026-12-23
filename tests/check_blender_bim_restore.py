"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_restore.py"""
import base64
import json
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_blender_bim_compare import versions, cube, addon, copy_file
from lumora_blender import bim_blend, bim_draft, bim_restore
from lumora_blender.link import LinkError


def check_error(code, msg):
    try:
        bim_restore.handle(msg)
        raise AssertionError(code)
    except LinkError as error:
        assert error.code == code, (error.code, code)


def check(folder):
    first, second = versions(folder)
    obj = bpy.data.objects
    picture = obj["Imagen"]
    shared = cube("Otra pieza", (10, 0, 0))
    shared.data = picture.data
    current_image = next(n.image for n in shared.active_material.node_tree.nodes if n.type == "TEX_IMAGE")
    blue = current_image.packed_file.data
    shared["Presupuesto"] = 222
    child = cube("Hijo", (5, 0, 0))
    child.parent = obj["Puerta"]
    bpy.context.view_layer.update()
    world = child.matrix_world.copy()
    path = Path(bpy.data.filepath)
    request = {"operation":"begin", "model":bim_draft.model_key(), "file": first[0]}
    check_error("BLEND_ELEMENTS_MODEL", {**request, "model":"wrong"})
    token = bim_restore.handle(request)

    def call(operation, **extra):
        return bim_restore.handle({**token, "operation": operation, **extra})

    check_error("BLEND_INTEGRITY", {**token, "operation":"stage", "base64":second[1]})
    assert bim_blend.finish(call("stage", base64=first[1]))["ready"]
    rows = {r["name"]:r for r in call("catalog")["rows"]}
    assert rows["Muro"]["target"] == "Muro revisado"
    assert rows["Demolido"]["target"] is None
    assert rows["Imagen"]["textures"] == ["Acabado"]
    ids = [rows[n]["id"] for n in ["Demolido", "Muro", "Material", "Imagen", "Puerta"]]
    check_error("BLEND_ELEMENTS_CHANGED", {**token, "operation":"review", "ids":[ids[0],ids[0]]})
    plan = call("review", ids=ids)
    assert (plan["recover"], plan["replace"]) == (1,4)
    apply = {**token,"operation":"apply", "key":plan["key"]}
    check_error("BLEND_ELEMENTS_CHANGED", apply)
    obj["Muro revisado"]["Local"] = "edit after review"
    check_error("BLEND_ELEMENTS_CHANGED", {**apply, "confirmed":True})
    assert "Demolido" not in obj
    # Force a failure after the first remap to check that the original object
    # and the shared data survive rollback, with no imported data left behind.
    original = bim_restore._destination
    def unavailable(_):
        raise LinkError("BLEND_ELEMENTS_DEPENDENCY")
    before = set(bpy.data.user_map())
    try:
        bim_restore._destination = unavailable
        failed = call("review", ids=[ids[3], ids[0]])
        check_error("BLEND_ELEMENTS_DEPENDENCY", {**token, "operation":"apply",
                    "key":failed["key"], "confirmed":True})
        assert set(bpy.data.user_map()) == before
        assert obj["Imagen"] == picture and picture.data == shared.data
        assert "Demolido" not in obj
    finally:
        bim_restore._destination = original
    plan = call("review", ids=ids)
    shared["Presupuesto"] = 330
    changed = obj["Pieza"].data.vertices[0].co.x
    assert call("apply", key=plan["key"], confirmed=True)["count"] == 5
    assert call("apply", key=plan["key"], confirmed=True)["count"] == 5
    assert "Demolido" in obj and "Muro revisado" not in obj and "Nuevo" in obj
    assert json.loads(obj["Muro"]["_lumora_bim"])["props"]["Costo"] == 10
    assert "Local" not in obj["Muro"]
    assert obj["Material"].active_material.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value == .5
    restored = next(n.image for n in obj["Imagen"].active_material.node_tree.nodes if n.type == "TEX_IMAGE")
    assert restored != current_image and restored.packed_file.data != blue
    assert current_image.packed_file.data == blue and obj["Imagen"].data != shared.data
    assert shared["Presupuesto"] == 330 and obj["Pieza"].data.vertices[0].co.x == changed
    assert obj["Puerta"].location.z == 0 and child.parent == obj["Puerta"] and child.matrix_world == world
    assert len(obj) == 10, [o.name for o in obj]
    assert not any(k.startswith("_lumora_") and k != "_lumora_bim" for o in obj for k in o.keys())
    assert path == Path(bpy.data.filepath) and path.read_bytes() == base64.b64decode(second[1])
    root = bim_restore._current.root
    call("close")
    assert not root.exists()
    print("PASS selective restore, identity, consent, stale edits, shared mesh, materials, packed image, child pose and file")


def dependencies(folder):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parent = cube("Armario", (0, 0, 0))
    parent["GlobalId"] = "ID-001"
    child = cube("Tirador", (1, 0, 0))
    child.parent = parent
    collection = bpy.data.collections.new("Muebles")
    bpy.context.scene.collection.children.link(collection)
    collection.objects.link(child)
    bpy.context.scene.collection.objects.unlink(child)
    mat = bpy.data.materials.new("Lacado")
    mat.use_nodes = True
    child.data.materials.append(mat)
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = bpy.data.images.new("Laca", width=2, height=2)
    node.image.source = 'FILE'
    node.image.filepath_raw = "//recursos/laca.png"
    file, raw = copy_file(folder / "Mobiliario.blend")
    bpy.data.objects.remove(child, do_unlink=True)
    bpy.data.objects.remove(parent, do_unlink=True)
    token = bim_restore.handle({"operation":"begin", "model":bim_draft.model_key(), "file":file})

    def call(operation, **extra):
        return bim_restore.handle({**token, "operation": operation, **extra})

    bim_blend.finish(call("stage",base64=raw))
    rows = {r["name"]:r for r in call("catalog")["rows"]}
    assert rows["Tirador"]["external"]
    ids = [rows["Tirador"]["id"]]
    plan = call("review", ids=ids)
    before = set(bpy.data.user_map())
    check_error("BLEND_ELEMENTS_DEPENDENCY", {**token,"operation":"apply","key":plan["key"],"confirmed":True})
    assert set(bpy.data.user_map()) == before
    parent = cube("Armario nuevo", (4, 0, 0))
    parent["GlobalId"] = "ID-001"
    other = cube("Copia", (0, 2, 0))
    other["GlobalId"] = "ID-001"
    assert next(r for r in call("catalog")["rows"] if r["name"]=="Armario")["issue"] == "ambiguous"
    del other["GlobalId"]
    call("catalog")
    plan = call("review", ids=ids)
    assert call("apply",key=plan["key"],confirmed=True)["count"] == 1
    recovered = collection.objects["Tirador"]
    assert recovered.parent == parent and parent.location.x == 4
    image = next(n.image for n in recovered.active_material.node_tree.nodes if n.type == "TEX_IMAGE")
    assert image.filepath == "//recursos/laca.png", image.filepath
    assert len(bpy.data.objects) == 3
    call("close")
    print("PASS dependency rollback, ambiguous IDs, reconnect local parent, collection and external image path")


if __name__ == "__main__":
    addon.register()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
        dependencies(Path(directory))
    addon.unregister()
