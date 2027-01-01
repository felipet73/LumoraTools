"""One cancellable 16K Cycles worker per authenticated Lumora Link session."""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

from . import panorama_batch as batch
from .link import LinkError
from .model_files import decode

BLOCK = 512 * 1024
_active = None
_selection = None


def _saved():
    import bpy
    path = bpy.data.filepath
    # Background Blender has no saved undo marker and reports dirty even
    # immediately after opening an unchanged file.
    if not path or (not bpy.app.background and bpy.data.is_dirty) or not os.path.isfile(path):
        raise LinkError("PANORAMA_SAVE")
    stat = os.stat(path)
    scene = bpy.context.scene
    return path, stat.st_mtime_ns, stat.st_size, scene.name, scene.frame_current


def cameras(_msg):
    """Only expose camera metadata. The web client never supplies a .blend path."""
    import bpy
    from mathutils import Vector
    global _selection
    revision = _saved()
    scene = bpy.context.scene
    scale = scene.unit_settings.scale_length
    items = []
    poses = {}
    for camera in scene.objects:
        if camera.type != "CAMERA":
            continue
        m = camera.matrix_world
        pos = m.translation * scale
        forward = m.to_quaternion() @ Vector((0, 0, -1))
        eye = [pos.x, pos.z, -pos.y]
        aim = [pos.x + forward.x, pos.z, -pos.y - forward.y]
        if abs(forward.x) + abs(forward.y) < 1e-6:
            aim = [eye[0], eye[1], eye[2] - 1]
        key = str(len(items))
        poses[key] = {"position": [x / scale for x in eye], "target": [x / scale for x in aim]}
        items.append({"id": key, "name": camera.name, "position": eye, "target": aim})
    if not items:
        raise LinkError("PANORAMA_NO_CAMERA")
    token = secrets.token_hex(16)
    _selection = (token, revision, poses)
    fingerprint = hashlib.sha256(json.dumps([revision, poses]).encode()).hexdigest()
    return {"selection": token, "revision": fingerprint, "title": scene.name, "points": items}


class _Capture:
    def __init__(self, size, first=0, resume=None, parent=None):
        self.destination = None
        self.resume = resume
        self.first = first
        self.token = secrets.token_hex(16)
        self.size = size
        self.offset = 0
        self.touched = time.monotonic()
        self.folder = tempfile.TemporaryDirectory(dir=parent, prefix="lumora-pano-")
        self.root = Path(self.folder.name)
        self.process = None

    def launch(self):
        import bpy
        worker = Path(__file__).with_name("panorama_worker.py")
        threads = max(1, min(8, (os.cpu_count() or 2) // 2))
        self.process = subprocess.Popen(
            [bpy.app.binary_path, "--background", "--factory-startup", "--disable-autoexec",
             "--threads", str(threads), "--python-exit-code", "1", "--python", str(worker),
             "--", str(self.root)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        self.folder.cleanup()


def clear():
    global _active
    job, _active = _active, None
    if job:
        job.close()


def expire():
    if _active and time.monotonic() - _active.touched > 300:
        clear()


def _job(msg):
    expire()
    if not _active or msg.get("job") != _active.token:
        raise LinkError("PANORAMA_RENDER_FAILED")
    _active.touched = time.monotonic()
    return _active


def start(msg):
    global _active
    expire()
    if batch.running():
        raise LinkError("PANORAMA_BUSY")
    first = msg.get("first", 0)
    if type(first) is not int or not 0 <= first < 512:
        raise LinkError("BAD_REQUEST")
    resume = msg.get("resumeKey")
    if resume is not None and (not isinstance(resume, str) or len(resume) != 36):
        raise LinkError("BAD_REQUEST")
    if _active:
        # Reconnect a refreshed browser to its own worker. Rotate the lease
        # so late requests from the old page cannot cancel the resumed view.
        if not resume or resume != _active.resume or first < _active.first:
            raise LinkError("PANORAMA_BUSY")
        if _active.process and _active.process.poll() in (None, 0):
            _active.token = secrets.token_hex(16)
            _active.touched = time.monotonic()
            return {"job": _active.token, "first": first, "attached": True}
        clear()  # the previous tab only sent part of the GLB
    if "selection" in msg:
        if not _selection or msg["selection"] != _selection[0] or _saved() != _selection[1]:
            raise LinkError("PANORAMA_CHANGED")
        pose = _selection[2].get(str(msg.get("cameraId")))
        if not pose:
            raise LinkError("PANORAMA_NO_CAMERA")
        path, _, _, scene, frame = _selection[1]
        job = _Capture(0, first, resume)
        metadata = {"first": first, "camera": pose, "settings": {"samples": msg.get("samples")},
                    "blend": path, "scene": scene, "frame": frame}
        (job.root / "scene.json").write_text(json.dumps(metadata), encoding="utf8")
        job.launch()
        _active = job
        return {"job": job.token, "first": first}
    size = msg.get("bytes")
    if type(size) is not int or not 20 <= size <= 0xffffffff or not isinstance(msg.get("camera"), dict):
        raise LinkError("BAD_REQUEST")
    meta = json.dumps(dict(first=first, **{k: msg.get(k) for k in ("camera", "settings", "light", "sky")}))
    if len(meta) > 1024 * 1024:
        raise LinkError("BAD_REQUEST")
    job = _Capture(size, first, resume)
    (job.root / "scene.json").write_text(meta, encoding="utf8")
    _active = job
    return {"job": job.token, "first": first}


def append(msg):
    global _active
    job = _job(msg)
    data = msg.get("data")
    if (job.process or job.offset != msg.get("offset") or not isinstance(data, str)
            or len(data) > ((BLOCK + 2) // 3) * 4):
        raise LinkError("BAD_REQUEST")
    block = decode(data)
    if len(block) != min(BLOCK, job.size - job.offset):
        raise LinkError("BAD_REQUEST")
    if not job.offset and (block[:8] != b"glTF\x02\0\0\0" or int.from_bytes(block[8:12], "little") != job.size):
        raise LinkError("INVALID_FILE")
    with (job.root / "scene.glb").open("ab") as f:
        f.write(block)
    job.offset += len(block)
    if job.offset == job.size:
        if job.destination:
            _active = None
            _handoff(job)
        else:
            job.launch()
    return {"offset": job.offset}


def read(msg):
    job = _job(msg)
    index = msg.get("index")
    if not job.process or type(index) is not int or not job.first <= index < 512:
        raise LinkError("BAD_REQUEST")
    # Pause at a JPEG boundary. Keep serving the already completed cells
    # until the browser has committed them, even while rendering is paused.
    marker = job.root / "pause"
    if msg.get("paused") is True:
        marker.touch(exist_ok=True)
    else:
        marker.unlink(missing_ok=True)
    status = job.process.poll()
    if status:
        clear()
        raise LinkError("PANORAMA_RENDER_FAILED")
    cells = []
    for i in range(index, min(index + 4, 512)):
        path = job.root / f"{i}.jpg"
        if not path.is_file():
            if status == 0:
                clear()
                raise LinkError("PANORAMA_RENDER_FAILED")
            break
        cells.append(base64.b64encode(path.read_bytes()).decode("ascii"))
    return {"index": index, "cells": cells}


def cancel(msg):
    _job(msg)
    clear()
    return {}


def batch_status(msg):
    try:
        return batch.status(batch.directory(msg), msg.get("action"))
    except (ValueError, OSError) as exc:
        raise LinkError(str(exc) if isinstance(exc, ValueError) else "PANORAMA_STORAGE") from exc


def _handoff(job):
    target = job.destination
    batch.write(job.root, "state", {"stage": "starting", "index": 0, "count": 0})
    # Expose the queue only when every input is on disk.
    job.root.rename(target)
    job.folder.cleanup()
    batch.launch(target)


def dispatch(msg):
    global _active
    expire()
    try:
        dest = batch.directory(msg)
        api = batch.api_base(msg.get("api"))
    except (TypeError, ValueError, OSError) as exc:
        raise LinkError("PANORAMA_API") from exc
    if dest.is_dir():
        return {"attached": True, **batch_status({**msg, "action": "resume"})}
    if _active and getattr(_active, "destination", None) == dest:
        clear()
    if _active or batch.running():
        raise LinkError("PANORAMA_BUSY")
    items = msg.get("views")
    if not isinstance(items, list) or not 1 <= len(items) <= 500 or not all(isinstance(i, dict) for i in items):
        raise LinkError("BAD_REQUEST")
    views = []
    size = msg.get("bytes")
    if size is None:
        if not _selection or _saved() != _selection[1]:
            raise LinkError("PANORAMA_CHANGED")
        path, mtime, length, scene, frame = _selection[1]
        for item in items:
            pose = _selection[2].get(str(item.get("cameraId")))
            if not pose or item.get("selection") != _selection[0]:
                raise LinkError("PANORAMA_NO_CAMERA")
            views.append(dict(camera=pose, settings={"samples": item.get("samples")}, blend=path,
                              scene=scene, frame=frame, revision=[mtime, length]))
    else:
        if type(size) is not int or not 20 <= size <= 0xffffffff:
            raise LinkError("BAD_REQUEST")
        for item in items:
            if not isinstance(item.get("camera"), dict):
                raise LinkError("BAD_REQUEST")
            views.append({k: item.get(k) for k in ("camera", "settings", "light", "sky")})
    job = _Capture(size or 0, parent=dest.parent)
    job.destination = dest
    batch.write(job.root, "job", dict(api=api, batch=msg["batch"], key=msg["key"], views=views))
    if not size:
        _handoff(job)
        return {"attached": True}
    _active = job
    return {"job": job.token, "attached": False}


HANDLERS = {
    "panoramaBatch": dispatch,
    "panoramaBatchStatus": batch_status,
    "panoramaCameras": cameras,
    "panoramaStart": start,
    "panoramaAppend": append,
    "panoramaRead": read,
    "panoramaClose": cancel,
}
