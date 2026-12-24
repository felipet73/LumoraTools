"""Exchange a self-contained GLB with LumoraScene without replacing the .blend."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import UUID, uuid4

import bpy

from . import bim, bim_activity, bim_draft, model_files
from .link import LinkError

_REF = "_lumora_scene_revision"
_pending = None


def _revision(value):
    try:
        if (str(UUID(value["sceneId"])) != value["sceneId"] or type(value["version"]) is not int
                or value["version"] < 1 or not isinstance(value["name"], str)
                or not 1 <= len(value["name"]) <= 120):
            raise ValueError
        result = {key: value[key] for key in ("sceneId", "version", "name")}
        if type(value.get("original")) is int and 0 < value["original"] < result["version"]:
            result["original"] = value["original"]
        if value.get("partial") is True:
            result["partial"] = True
        return result
    except (TypeError, KeyError, AttributeError, ValueError):
        raise LinkError("SCENE_INVALID") from None


def _status():
    scene = bpy.context.scene
    try:
        ref = _revision(json.loads(scene.get(_REF, "")))
    except (TypeError, ValueError, LinkError):
        ref = None
    return {**bim_activity.status(), "name": scene.name, "revision": ref, "nativeSources": True, "compare": True, "preview3d": True}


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
    from .scene_changes import identify
    identify(bpy.context.scene)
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


def discard_snapshot():
    global _pending
    if _pending:
        _pending[2].tmp.cleanup()
        _pending = None


def _snapshot(document):
    """Capture both files on the main thread, with no opportunity for edits between them."""
    global _pending
    from . import bim_blend, bim_resources
    discard_snapshot()
    if bim_resources.edited_images()["count"]:
        raise LinkError("BLEND_UNSAVED_IMAGES")
    glb = _export()
    job = bim_blend._save_copy(True, True, False, unsaved_name="LumoraScene.blend")
    # Use two bounded HTTP responses. A single-use ticket owns the frozen
    # .blend until the panel collects it or the temporary copy expires.
    ticket = uuid4().hex
    _pending = (ticket, document, job)

    def expire():
        if _pending and _pending[0] == ticket:
            discard_snapshot()

    bpy.app.timers.register(expire, first_interval=300, persistent=True)
    return {**glb, "ticket": ticket}


def _take_snapshot(message):
    global _pending
    if not _pending or _pending[:2] != (message.get("ticket"), message.get("document")):
        raise LinkError("BIM_DRAFT_CHANGED")
    job = _pending[2]
    _pending = None
    return job  # bim_blend.finish runs the isolated packer off the UI thread.


def _open_blend(message):
    from . import bim_blend
    ref = _revision(message.get("revision"))
    name = bim_blend._name(message.get("name"))
    scene = message.get("scene")
    if not isinstance(scene, str) or not scene:
        raise LinkError("SCENE_INVALID")
    # Reuse the review library's integrity checks, dirty-file protection,
    # isolated download folder and script-disabled loader.
    result = bim_blend.handle({**message, "operation": "open", "activityDocument": message["document"],
                               "model": bim_draft._digest([name, scene])})
    bpy.context.scene[_REF] = json.dumps(ref)
    return {**_status(), "resources": result["resources"]}


def handle(message):
    op = message.get("operation")
    if op == "status":
        return _status()
    if op == "preview" and message.get("hide") is True and message.get("confirmed") is True:
        from . import scene_preview
        result = scene_preview.hide(message.get("ticket"))
        if "resolutionVersion" in message:
            from . import scene_changes
            scene_changes.last_decisions(message, result)
        return result
    bim_activity.check(message.get("document"))
    if message.get("confirmed") is not True:
        raise LinkError("BIM_DRAFT_CHANGED")
    if op == "preview":
        from . import scene_changes
        return scene_changes.preview(message)
    if op in {"baseline", "compare", "apply"}:
        from . import scene_changes
        result = scene_changes.handle(message, _status(), _revision, _validate, _REF)
        return result if op != "apply" else _status()
    if op == "snapshot":
        return _snapshot(message["document"])
    if op == "blend":
        return _take_snapshot(message)
    if op == "checkBlend":
        from . import bim_blend
        return bim_blend.handle({"operation": "check"})
    if op == "openBlend":
        return _open_blend(message)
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
