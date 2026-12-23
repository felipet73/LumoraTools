"""Private, user-requested .blend copies for the BIM review panel."""
import base64
import hashlib
from pathlib import Path
import re
import tempfile

import bpy

from . import bim_ai, bim_draft, model_files
from .link import LinkError


def _name(value):
    # Never take a destination or directory from the browser.
    if (not isinstance(value, str) or not 7 <= len(value) <= 200
            or not value.lower().endswith(".blend") or value != value.strip()
            or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', value)
            or re.match(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])\s*\.", value, re.I)):
        raise LinkError("BLEND_NAME")
    return value


def _copy(message):
    snapshot = bim_ai._review(message)
    if not bpy.data.filepath or message.get("model") != bim_draft.model_key():
        raise LinkError("BLEND_NAME")
    name = _name(Path(bpy.data.filepath).name)
    # Validate and restore transient review colors/visibility before serialization.
    bim_ai.validate_snapshot(snapshot, "BIM_DRAFT_CHANGED")
    with tempfile.TemporaryDirectory(prefix="lumora-review-") as tmp:
        path = Path(tmp) / name
        result = bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, compress=False,
                                             check_existing=False, relative_remap=False)
        if "FINISHED" not in result or not path.is_file():
            raise LinkError("BLEND_COPY_FAILED")
        if path.stat().st_size > model_files.MAX_BYTES:
            raise LinkError("FILE_TOO_LARGE")
        raw = path.read_bytes()
    if not raw.startswith(b"BLENDER"):
        raise LinkError("INVALID_FILE")
    return {"name": name, "scene": bpy.context.scene.name, "size": len(raw),
            "digest": hashlib.sha256(raw).hexdigest(), "base64": base64.b64encode(raw).decode("ascii")}


def _check_open():
    if bpy.data.is_dirty or bpy.context.mode != "OBJECT":
        raise LinkError("BLEND_DIRTY")
    # A new or renamed document during the download invalidates the confirmation.
    return bim_draft._digest([bim_draft._session, bpy.data.filepath, bpy.context.scene.name])


def _open(message):
    if message.get("confirmed") is not True or _check_open() != message.get("current"):
        raise LinkError("BLEND_DIRTY")
    name = _name(message.get("name"))
    scene = message.get("scene")
    if (not isinstance(scene, str) or not scene
            or bim_draft._digest([name, scene]) != message.get("model")):
        raise LinkError("BIM_DRAFT_CHANGED")
    raw = model_files.decode(message.get("base64"))
    if (not raw.startswith(b"BLENDER") or len(raw) != message.get("size")
            or hashlib.sha256(raw).hexdigest() != message.get("digest")):
        raise LinkError("BLEND_INTEGRITY")
    root = bpy.utils.user_resource("DATAFILES", path="lumora/cloud-models", create=True)
    if not root:
        raise LinkError("BIM_DRAFT_IO")
    # Keep a writable local file for Ctrl+S, never overwrite an earlier download.
    folder = Path(tempfile.mkdtemp(prefix="review-", dir=root))
    path = folder / name
    try:
        with path.open("xb") as target:
            target.write(raw)
        result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        if "FINISHED" not in result:
            raise LinkError("BLEND_OPEN_FAILED")
    except Exception:
        if bpy.data.filepath != str(path):
            path.unlink(missing_ok=True)
            folder.rmdir()
        raise
    bim_ai.reset()
    if bpy.context.scene.name != scene and scene in bpy.data.scenes and bpy.context.window:
        bpy.context.window.scene = bpy.data.scenes[scene]
    if bim_draft.model_key() != message["model"]:
        raise LinkError("BIM_DRAFT_CHANGED")
    return {"model": bim_draft.model_key()}


def handle(message):
    operation = message.get("operation")
    try:
        if operation == "copy":
            return _copy(message)
        if operation == "check":
            return {"current": _check_open()}
        if operation == "open":
            return _open(message)
        raise LinkError("UNKNOWN_ACTION")
    except OSError:
        raise LinkError("BIM_DRAFT_IO") from None
    except RuntimeError:
        raise LinkError("BLEND_COPY_FAILED" if operation == "copy" else "BLEND_OPEN_FAILED") from None


HANDLERS = {"bimReviewBlend": handle}
