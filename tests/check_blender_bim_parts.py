"""Run with blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_parts.py."""
from pathlib import Path
import sys
import tempfile
import json

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_blender_bim_compare import addon, cube, texture, versions
from check_blender_bim_restore import check_error
from lumora_blender import bim_restore, bim_blend, bim_draft


def image(obj):
    return next(n.image for n in obj.active_material.node_tree.nodes if n.type == 'TEX_IMAGE')


def rough(obj):
    return obj.active_material.node_tree.nodes.get("Principled BSDF").inputs["Roughness"]


def check(folder):
    first, _ = versions(folder)
    objects = bpy.data.objects
    objects["Muro revisado"].location.z = 6
    objects["Puerta"].scale = (2, 1, 1)
    objects["Puerta"]["Local"] = 24
    objects["Material"].location.y = 9
    obj = objects["Imagen"]
    rough(obj).default_value = .77
    obj["Local"] = True
    before = image(obj).packed_file.data
    piece = objects["Pieza"]
    piece.data.uv_layers.active.data[0].uv.x = .37
    piece.data["local"] = "dato"
    local_slot = bpy.data.materials.new("Actual")
    piece.data.materials.append(local_slot)
    def begin():
        token = bim_restore.handle({"operation":"begin", "model":bim_draft.model_key(),"file":first[0]})
        def call(op, **data):
            return bim_restore.handle({**token,"operation":op,**data})
        assert token["supportsParts"] and token["interactivePreview"]
        bim_blend.finish(call("stage", base64=first[1]))
        ids = {r["name"]:r["id"] for r in call("catalog")["rows"]}
        return token, call, ids
    token, call, ids = begin()
    parts = {str(ids[name]):[part] for name,part in [
        ("Muro","properties"),("Puerta","position"),("Material","materials"),
        ("Pieza","geometry"),("Imagen","textures")]}
    selected = [int(i) for i in parts]
    for bad in ([], ["invented"], ["geometry","geometry"], 5):
        check_error("BLEND_ELEMENTS_CHANGED", {**token,"operation":"review","ids":selected,
                                               "parts":{**parts,str(selected[0]):bad}})
    deleted = ids["Demolido"]
    check_error("BLEND_ELEMENTS_CHANGED", {**token,"operation":"review","ids":[deleted],
                                           "parts":{str(deleted):["materials"]}})
    plan = call("review", ids=selected, parts=parts)
    assert plan["partial"] == 5
    for op, data in [("navigate", {"key":"stale"}), ("navigate", {"side":"overlay"}),
                     ("show", {"side":"overlay"}), ("preview", {"interactive":"false"})]:
        check_error("BLEND_ELEMENTS_CHANGED", {**token, "operation":op, "key":plan["key"], **data})
    # Invalid camera requests are rejected before touching GPU state.
    view = object.__new__(bim_restore.bim_preview_3d.InteractivePreview)
    for value, action in [(-.1,None), (1.01,None), (True,None), (float("nan"),None), (.5,"apply")]:
        try:
            view.show("overlay", value, action)
            raise AssertionError("invalid navigation accepted")
        except bim_restore.LinkError as e:
            assert e.code == "BLEND_ELEMENTS_CHANGED"
    original = bpy.data.filepath, bpy.data.is_dirty, set(bpy.data.user_map())
    job = call("preview", key=plan["key"], interactive=True)
    try:
        interactive = bim_blend.finish(job)
    except Exception:
        print((job.folder / "render.log").read_text()[-1800:])
        raise
    assert token["previewEditing"]
    assert interactive["proxies"] == 0
    changes = {row["id"]: row["changes"] for row in interactive["details"]}
    for index, mask in parts.items():
        assert set(mask) <= set(changes[int(index)]), (mask, changes)
    assert all(row["status"] == "modified" for row in interactive["details"])
    check_error("BLEND_ELEMENTS_CHANGED", {**token, "operation":"promote", "key":plan["key"]})
    check_error("BLEND_ELEMENTS_CHANGED", {**token, "operation":"revise", "key":"old"})
    for side in ("before", "after"):
        assert (job.folder / (side+".bin")).stat().st_size == 5*36*48
        assert json.loads((job.folder / (side+".json")).read_text())["batches"]
    assert (job.folder/"before.bin").read_bytes() != (job.folder/"after.bin").read_bytes()
    print("PASS evaluated before and after triangles for the interactive viewport")
    job = call("preview", key=plan["key"])
    try:
        rendered = bim_blend.finish(job)
    except Exception:
        print((job.folder / "render.log").read_text()[-1600:])
        raise
    assert len(rendered["details"]) == 5
    assert ["BIM.Costo","15","10"] in rendered["details"][0]["fields"]
    assert (job.folder / "before.png").read_bytes() != (job.folder / "after.png").read_bytes()
    assert original == (bpy.data.filepath, bpy.data.is_dirty, set(bpy.data.user_map()))
    assert image(objects["Imagen"]).packed_file.data == before
    print("PASS preview of unsaved scene, before/after, properties, no writes")
    del job
    assert call("apply", key=plan["key"], confirmed=True)["count"] == 5
    assert objects["Muro revisado"].location.z == 6
    assert json.loads(objects["Muro revisado"]["_lumora_bim"])["props"]["Costo"] == 10
    assert objects["Puerta"].location.z == 0 and objects["Puerta"].scale.x == 2
    assert objects["Puerta"]["Local"] == 24
    assert objects["Material"].location.y == 9 and rough(objects["Material"]).default_value == .5
    assert abs(rough(objects["Imagen"]).default_value - .77) < .001 and objects["Imagen"]["Local"]
    assert image(objects["Imagen"]).packed_file.data != before
    piece = objects["Pieza"]
    assert piece.data.vertices[0].co.x == -1
    assert abs(piece.data.uv_layers.active.data[0].uv.x - .37) < .001
    assert piece.data["local"] == "dato" and piece.active_material == local_slot
    assert len(objects)==7, list(objects)
    call("close")
    print("PASS five independent parts and preservation of unselected data")
    obj = objects["Imagen"]
    chosen = next(n for n in obj.active_material.node_tree.nodes if n.type == 'TEX_IMAGE')
    chosen.image = texture(folder / "local.png", (0,1,0,1))
    green = chosen.image
    companion = cube("Shared", (8,0,0))
    companion.data = obj.data
    obj.location.z = 5
    token, call, ids = begin()
    i = ids["Imagen"]
    chosen.name = "Renamed image slot"
    plan = call("review", ids=[i], parts={str(i):["position","materials"]})
    check_error("BLEND_PARTS_SLOTS", {**token,"operation":"apply","key":plan["key"],"confirmed":True})
    assert image(obj) == green and obj.location.z == 5 and obj.data == companion.data
    chosen.name = "Image Texture"
    plan = call("review", ids=[i], parts={str(i):["position","materials"]})
    assert call("apply", key=plan["key"], confirmed=True)["count"] == 1
    obj = objects["Imagen"]
    assert obj.location.z == 0 and rough(obj).default_value == .5
    assert image(obj) == green and obj["Local"] and abs(rough(companion).default_value - .77) < .001
    call("close")
    print("PASS combined choices, material preserves local image, shared data and rollback on mismatch")


if __name__ == "__main__":
    addon.register()
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder))
    addon.unregister()
