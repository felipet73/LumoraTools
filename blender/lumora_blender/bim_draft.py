"""Explicit, local BIM review checkpoints. Never embed drafts in a shared .blend."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time
from uuid import uuid4

import bpy

from .link import LinkError

_MAX_SIZE = 64 * 1024 * 1024
_session = uuid4().hex


@bpy.app.handlers.persistent
def new_file(*_):
    global _session
    _session = uuid4().hex


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _identity(state):
    # Object/session IDs change when a .blend is re-opened. Recheck exact object
    # names, evaluated geometry, transforms, units and metadata across sessions.
    items = [(geom.hex(), row, overrides) for _, _, geom, row, overrides in state[2:]]
    return {"model": _digest([state[1], items]), "session": _session,
            "objects": _digest([state[0], [s[:2] for s in state[2:]]])}


def verify(record, state):
    saved = record["identity"]
    current = _identity(state)
    if (saved["model"] != current["model"] or
            (saved["session"] == current["session"] and saved["objects"] != current["objects"])):
        raise LinkError("BIM_DRAFT_CHANGED")


def _path(workspace):
    if not isinstance(workspace, str) or not 1 <= len(workspace) <= 1024:
        raise LinkError("AI_INVALID_EDITS")
    folder = bpy.utils.user_resource("CONFIG", path="lumora/bim-reviews", create=True)
    if not folder:
        raise LinkError("BIM_DRAFT_IO")
    key = _digest([workspace, os.path.normcase(bpy.data.filepath), bpy.context.scene.name])
    return Path(folder) / (key + ".json")


def _read(path):
    if not path.exists():
        return None
    if path.stat().st_size > _MAX_SIZE:
        raise LinkError("BIM_DRAFT_INVALID")
    record = json.loads(path.read_bytes())
    if (not isinstance(record, dict) or record.get("version") != 1 or
            record.get("scope") not in ("model", "visible", "selected") or
            not isinstance(record.get("names"), list) or not record["names"] or
            not isinstance(record.get("identity"), dict) or
            not isinstance(record.get("summary"), dict) or
            not isinstance(record["summary"].get("revision"), str) or
            any(type(record["summary"].get(k)) is not int for k in ("pending", "total", "savedAt")) or
            not isinstance(record.get("draft"), dict) or
            _digest(record["draft"]) != record.get("checksum")):
        raise LinkError("BIM_DRAFT_INVALID")
    return record


def _write(path, snapshot, draft):
    if not isinstance(draft, dict) or not isinstance(draft.get("rows"), list):
        raise LinkError("BIM_DRAFT_INVALID")
    rows = draft["rows"]
    if (len(rows) != len(snapshot.targets) or
            {r["proposal"]["id"] for r in rows} != set(snapshot.targets) or
            any(r.get("decision") not in ("approved", "rejected", "pending") for r in rows)):
        raise LinkError("BIM_DRAFT_INVALID")
    summary = {"revision": uuid4().hex, "savedAt": int(time() * 1000), "total": len(rows),
               "pending": sum(r["decision"] == "pending" for r in rows)}
    record = {"version": 1, "summary": summary, "scope": snapshot.scope,
              "names": [s[3]["name"] for s in snapshot.state[2:]],
              "identity": _identity(snapshot.state), "draft": draft, "checksum": _digest(draft)}
    data = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > _MAX_SIZE:
        raise LinkError("FILE_TOO_LARGE")
    tmp = NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return summary


def handle(message):
    from . import bim_ai
    operation = message.get("operation")
    try:
        path = _path(message.get("workspace"))
        record = _read(path)
        summary = record["summary"] if record else None
        if operation == "status":
            return {"saved": summary, "unsavedFile": not bpy.data.filepath}
        if message.get("revision") != (summary["revision"] if summary else None):
            raise LinkError("BIM_DRAFT_CONFLICT")
        if operation == "save":
            snapshot = bim_ai._review(message)
            bim_ai.validate_snapshot(snapshot, "BIM_DRAFT_CHANGED")
            return _write(path, snapshot, message.get("draft"))
        if record and operation == "resume":
            return {"capture": bim_ai.resume(record), "draft": record["draft"]}
        if record and operation == "delete":
            path.unlink()
            return {}
        raise LinkError("BIM_DRAFT_CONFLICT")
    except OSError:
        raise LinkError("BIM_DRAFT_IO") from None
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, RecursionError):
        raise LinkError("BIM_DRAFT_INVALID") from None
