"""Private, user-requested .blend copies for the BIM review panel."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import bpy

from . import bim_activity, bim_ai, bim_compare, bim_draft, bim_preview, bim_relink, bim_resources, bim_restore, bim_thumbnail, model_files
from .link import LinkError


_recovery = None


@bpy.app.handlers.persistent
def reset_recovery(*_):
    global _recovery
    if _recovery:
        _recovery.cancel()
        _recovery = None


def _name(value):
    # Never take a destination or directory from the browser.
    if (not isinstance(value, str) or not 7 <= len(value) <= 200
            or not value.lower().endswith(".blend") or value != value.strip()
            or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', value)
            or re.match(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])\s*\.", value, re.I)):
        raise LinkError("BLEND_NAME")
    return value


def _encoded(path, name, scene, resources=None, preview=None):
    if path.stat().st_size > model_files.MAX_BYTES:
        raise LinkError("FILE_TOO_LARGE")
    raw = path.read_bytes()
    if not raw.startswith(b"BLENDER"):
        raise LinkError("INVALID_FILE")
    result = {"name": name, "scene": scene, "size": len(raw),
              "digest": hashlib.sha256(raw).hexdigest(), "base64": base64.b64encode(raw).decode("ascii")}
    if preview:
        result["preview"] = preview
    if resources is not None:
        result["resources"] = resources
    return result


class _PackingJob:
    """Only plain values cross to the link thread. Never call bpy there."""
    def __init__(self, tmp, name, scene, edited, preview, worker=bim_resources.__file__):
        self.worker = worker
        self.tmp = tmp
        self.name = name
        self.scene = scene
        self.edited = edited
        self.preview = preview
        self.binary = bpy.app.binary_path

    def run(self):
        with self.tmp as folder:
            root = Path(folder)
            target = root / "packed.blend"
            manifest = root / "report.json"
            try:
                subprocess.run(
                    [self.binary, "--background", "--factory-startup", "--disable-autoexec",
                     "--threads", "2", "--python-exit-code", "1", "--python", self.worker,
                     "--", str(root / "source.blend"), str(target), str(manifest)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                resources = json.loads(manifest.read_text(encoding="utf-8"))
                resources["edited"] = self.edited
                return _encoded(target, self.name, self.scene, resources, self.preview)
            except (OSError, ValueError, subprocess.SubprocessError):
                raise LinkError("BLEND_PACK_FAILED") from None


def finish(value):
    # The HTTP request waits for the worker, leaving the UI timer free.
    return value.run() if isinstance(value, (_PackingJob, bim_compare._Job, bim_restore.IndexJob, bim_preview.PreviewJob)) else value


def _copy(message):
    snapshot = bim_ai._review(message)
    if not bpy.data.filepath or message.get("model") != bim_draft.model_key():
        raise LinkError("BLEND_NAME")
    bim_ai.validate_snapshot(snapshot, "BIM_DRAFT_CHANGED")
    return _save_copy(message.get("packResources") is True, "packResources" in message,
                      message.get("withPreview") is True)


def package_group(message):
    # Only package the current document after confirming a live restore session.
    # Never pack paths supplied by the browser or taken from the staged file.
    if message.get("confirmed") is not True or message.get("model") != bim_draft.model_key():
        raise LinkError("BIM_DRAFT_CHANGED")
    if bim_resources.edited_images()["count"]:
        raise LinkError("BLEND_UNSAVED_IMAGES")
    return _save_copy(True, True, False)


def _save_copy(pack, audit, with_preview, *, unsaved_name=None):
    name = _name(Path(bpy.data.filepath).name if bpy.data.filepath else unsaved_name)
    scene = bpy.context.scene.name
    tmp = tempfile.TemporaryDirectory(prefix="lumora-review-")
    try:
        path = Path(tmp.name) / "source.blend"
        edited = bim_resources.edited_images() if pack else None
        # Resolve // paths from the original location in the isolated worker.
        result = bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, compress=False,
                                             check_existing=False, relative_remap=pack)
        if "FINISHED" not in result or not path.is_file():
            raise LinkError("BLEND_COPY_FAILED")
        preview = bim_thumbnail.capture(path) if with_preview else None
        if pack:
            if path.stat().st_size > model_files.MAX_BYTES:
                raise LinkError("FILE_TOO_LARGE")
            job = _PackingJob(tmp, name, scene, edited, preview)
            tmp = None  # the worker now owns the temporary directory
            return job
        resources = bim_resources.report() if audit else None
        return _encoded(path, name, scene, resources, preview)
    finally:
        if tmp is not None:
            tmp.cleanup()


def _check_open():
    if bpy.data.is_dirty or bpy.context.mode != "OBJECT":
        raise LinkError("BLEND_DIRTY")
    # A new or renamed document during the download invalidates the confirmation.
    return bim_draft._digest([bim_draft._session, bpy.data.filepath, bpy.context.scene.name])


def _open(message, *, standalone=False):
    global _recovery
    if "activityDocument" in message:
        bim_activity.check(message["activityDocument"])
    if message.get("confirmed") is not True or _check_open() != message.get("current"):
        raise LinkError("BLEND_DIRTY")
    name = _name(message.get("name"))
    scene = message.get("scene")
    if not standalone and (not isinstance(scene, str) or not scene
            or bim_draft._digest([name, scene]) != message.get("model")):
        raise LinkError("BIM_DRAFT_CHANGED")
    raw = model_files.decode(message.get("base64"))
    if (not (raw.startswith(b"BLENDER") or (standalone and raw.startswith((b"\x28\xb5\x2f\xfd", b"\x1f\x8b")))) or len(raw) != message.get("size")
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
    if standalone:
        return
    if bpy.context.scene.name != scene and scene in bpy.data.scenes and bpy.context.window:
        bpy.context.window.scene = bpy.data.scenes[scene]
    if bim_draft.model_key() != message["model"]:
        raise LinkError("BIM_DRAFT_CHANGED")
    _recovery = bim_relink.Recovery()
    return {"model": bim_draft.model_key(), "resources": bim_resources.report(), "linkToken": _recovery.token,
            "document": bim_activity.status()["document"]}


def handle(message):
    operation = message.get("operation")
    try:
        if operation in ("openModel", "saveModel"):
            from . import model_revision
            return model_revision.run(message)
        if operation == "activityStatus":
            return bim_activity.status()
        if operation == "importElements":
            from .bim_group_elements import insert
            return insert(message)
        if operation == "activityFocus":
            return bim_activity.focus(message)
        if operation == "copy":
            return _copy(message)
        if operation == "check":
            return {"current": _check_open()}
        if operation == "open":
            return _open(message)
        if operation in ("locate", "preview", "stage", "relink", "cancelRelink"):
            if not _recovery:
                raise LinkError("BIM_DRAFT_CHANGED")
            return _recovery.handle(message)
        raise LinkError("UNKNOWN_ACTION")
    except OSError:
        raise LinkError("BIM_DRAFT_IO") from None
    except RuntimeError:
        if operation not in ("copy", "open", "openModel", "saveModel"):
            raise LinkError("BLEND_RELINK_FAILED") from None
        raise LinkError("BLEND_COPY_FAILED" if operation in ("copy", "saveModel") else "BLEND_OPEN_FAILED") from None


HANDLERS = {"bimReviewBlend": handle, "bimCompare": bim_compare.handle,
            "bimRestoreElements": bim_restore.handle}
