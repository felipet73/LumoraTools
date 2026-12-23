"""Exchange a self-contained GLB with LumoraScene without replacing the .blend."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import UUID

import bpy

from . import bim, bim_activity, model_files
from .link import LinkError

_REF = "_lumora_scene_revision"


def _revision(value):
    try:
        if (str(UUID(value["sceneId"])) != value["sceneId"] or type(value["version"]) is not int
                or value["version"] < 1 or not isinstance(value["name"], str)
                or not 1 <= len(value["name"]) <= 120):
            raise ValueError
        return {key: value[key] for key in ("sceneId", "version", "name")}
    except (TypeError, KeyError, AttributeError, ValueError):
        raise LinkError("SCENE_INVALID") from None


def _status():
    scene = bpy.context.scene
    try:
        ref = _revision(json.loads(scene.get(_REF, "")))
    except (TypeError, ValueError, LinkError):
        ref = None
    return {**bim_activity.status(), "name": scene.name, "revision": ref}


def _validate(raw):
    if len(raw) > model_files.MAX_BYTES:
        raise LinkError("FILE_TOO_LARGE")
    try:
        n = int.from_bytes(raw[12:16], "little")
        if (raw[:8] != b"glTF\x02\x00\x00\x00" or int.from_bytes(raw[8:12], "little") != len(raw)
                or raw[16:20] != b"JSON" or not 0 < n <= len(raw) - 20):
            raise ValueError
        doc = json.loads(raw[20:20+n])
        if (len(doc["scenes"]) != 1 or not doc["scenes"][0]["nodes"] or
                any("uri" in item for kind in ("buffers", "images") for item in doc.get(kind, []))):
            raise ValueError
    except (ValueError, IndexError, KeyError, TypeError):
        raise LinkError("SCENE_INVALID") from None


def _export():
    from .scene import _with_bim_metadata
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "LumoraScene.glb"
        result = bpy.ops.export_scene.gltf(
            filepath=str(path), export_format="GLB", use_active_scene=True, use_visible=True,
            export_cameras=True, export_lights=True, export_animations=True, export_skins=True,
            export_morph=True, export_extras=True, export_apply=False)
        if "FINISHED" not in result or not path.exists():
            raise LinkError("SCENE_INVALID")
        if path.stat().st_size > model_files.MAX_BYTES:
            raise LinkError("FILE_TOO_LARGE")
        raw = _with_bim_metadata(path.read_bytes())
    _validate(raw)
    return {"base64": base64.b64encode(raw).decode("ascii"), "size": len(raw),
            "digest": hashlib.sha256(raw).hexdigest()}


def _import(message):
    ref = _revision(message.get("revision"))
    raw = model_files.decode(message.get("base64"))
    if hashlib.sha256(raw).hexdigest() != message.get("digest"):
        raise LinkError("BLEND_INTEGRITY")
    _validate(raw)
    window = bpy.context.window
    old = window.scene
    before = set(bpy.data.user_map())
    try:
        scene = bpy.data.scenes.new(ref["name"])
        window.scene = scene
        with tempfile.TemporaryDirectory() as folder, bpy.context.temp_override(window=window):
            path = Path(folder) / "LumoraScene.glb"
            path.write_bytes(raw)
            result = bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True)
            if "FINISHED" not in result or not scene.objects or window.scene != scene:
                raise LinkError("SCENE_INVALID")
        for obj in scene.objects:
            if obj.type == "MESH":
                bim.restore_scene_properties(obj)
        scene.camera = next((o for o in scene.objects if o.type == "CAMERA"), None)
        scene[_REF] = json.dumps(ref)
        if bpy.ops.ed.undo_push.poll():
            bpy.ops.ed.undo_push(message="Abrir escena de LumoraScene")
        return _status()
    except Exception:
        window.scene = old
        added = set(bpy.data.user_map()) - before
        if added:
            bpy.data.batch_remove(ids=added)
        raise LinkError("SCENE_INVALID") from None


def handle(message):
    op = message.get("operation")
    if op == "status":
        return _status()
    bim_activity.check(message.get("document"))
    if message.get("confirmed") is not True:
        raise LinkError("BIM_DRAFT_CHANGED")
    if op == "open":
        return _import(message)
    if op == "publish":
        return _export()
    if op == "mark":
        bpy.context.scene[_REF] = json.dumps(_revision(message.get("revision")))
        if bpy.ops.ed.undo_push.poll():
            bpy.ops.ed.undo_push(message="Vincular versión de LumoraScene")
        return _status()
    raise LinkError("UNKNOWN_ACTION")
