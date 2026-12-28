"""Delivery of apply results to the local Revit retry queue.

Revit owns the mapping to live UniqueIds. Blender only returns exchange keys
and fixed reason codes for a ticket that Revit created on this computer.
"""
import json
import os
from hashlib import sha256
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .link import LinkError


def ticket(document, transfer):
    if not re.fullmatch("[0-9a-f]{32}", transfer):
        return None
    local = os.environ.get("LOCALAPPDATA") if os.name == "nt" else (
        os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    if not local:
        return None
    key = sha256(("push/" + document).encode()).hexdigest().upper()
    path = Path(local) / "Lumora" / "Transfers" / "Revit-v1" / f"{key}.{transfer}.sent"
    return path if path.is_file() else None


def deliver(path, outcomes, repaired=(), groups=None):
    # No paths from the mesh file or the socket. Publish the whole report
    # atomically so the Revit command can run as soon as Apply finishes.
    if not path.is_file():
        raise FileNotFoundError()
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(dict(transfer=path.stem.split(".")[-1], results=outcomes,
                           repaired=list(repaired), meshGroups=groups or {}), stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path.with_suffix(".applied"))
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


class Report:
    def __init__(self, path=None):
        self.path = path
        self.failed = {}
        self.repaired = {}
        self.mesh_groups = {}
        self.waiting_for_detail = False
        self.success = set()
        self.deferred = 0

    def reject(self, key, exc, stage):
        if isinstance(exc, LinkError):
            code = getattr(exc, "review_code", exc.code)
            if code not in {"REVIT_MESH", "REVIT_PIECE_LIMIT", "REVIT_NATIVE", "REVIT_RESTORE_RFA",
                            "REVIT_TEXTURE", "REVIT_TEXTURE_MISSING", "REVIT_SHADER", "REVIT_INVALID"}:
                return False
        elif isinstance(exc, (RuntimeError, ValueError, TypeError, OverflowError)):
            code = stage
        else:
            return False
        self.failed[key] = code
        return True

    def finish(self, result):
        result.update(failed=len(self.failed), deferred=self.deferred, applicationReceipt=False)
        if self.path:
            try:
                deliver(self.path, self.outcomes(), self.repaired, self.mesh_groups)
                result["canRetriangulate"] = bool(self.mesh_groups) or self.waiting_for_detail
                result["applicationReceipt"] = True
            except OSError:
                # A committed model must never be re-applied due to disk I/O.
                result["feedbackError"] = True
        return result

    def outcomes(self):
        return {**dict.fromkeys(self.success, ""), **self.failed}
