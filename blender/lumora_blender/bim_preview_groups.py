"""Private, named preview selections. Neither scene objects nor row numbers are persisted."""
import json
from pathlib import Path
import re
from unicodedata import normalize

import bpy

from . import bim_draft
from .link import LinkError


def _name(value):
    if not isinstance(value, str):
        raise ValueError
    label = normalize("NFC", value.strip())
    if not 1 <= len(label) <= 64 or not label.isprintable():
        raise ValueError
    return label


def _key(row):
    # Never fall back to a name if a UID is present on either version.
    return bim_draft._digest([row["type"], row["uid"], None if row["uid"] else row["name"]])


class SelectionGroups:
    def __init__(self, workspace, model, rows):
        self.available = False
        self.groups = {}
        self.indices = {}
        if not isinstance(workspace, str) or not 1 <= len(workspace) <= 1024:
            return
        try:
            root = bpy.utils.user_resource("CONFIG", path="lumora/preview-groups", create=True)
            if not root:
                return
            self.path = Path(root) / (bim_draft._digest([workspace, model]) + ".json")
            self.groups = self._read()
        except (OSError, ValueError, RecursionError):
            return
        self.keys = [_key(row) for row in rows]
        for i, key in enumerate(self.keys):
            self.indices[key] = None if key in self.indices else i
        self.available = True
        self._resolve()

    def _read(self):
        if not self.path.exists():
            return {}
        if self.path.stat().st_size > bim_draft._MAX_SIZE:
            raise ValueError
        record = json.loads(self.path.read_bytes())
        if not isinstance(record, dict) or record.get("version") != 1:
            raise ValueError
        groups = record.get("groups")
        if not isinstance(groups, dict):
            raise ValueError
        for name, members in groups.items():
            if (_name(name) != name or not isinstance(members, list) or not members
                    or any(not isinstance(k, str) or not re.fullmatch("[a-f0-9]{64}", k) for k in members)
                    or len(members) != len(set(members))):
                raise ValueError
        return groups

    def _resolve(self):
        self.resolved = {name: {self.indices[k] for k in keys if self.indices.get(k) is not None}
                         for name, keys in self.groups.items()}

    def describe(self, selection):
        if not self.available:
            return None
        return [{"name": name, "total": len(self.groups[name]),
                 "present": len(ids & selection.all), "visible": len(ids & selection.matches)}
                for name, ids in self.resolved.items()]

    def edit(self, request, selection):
        if (not self.available or not isinstance(request, dict)
                or request.get("version") != selection.version):
            raise LinkError("BLEND_GROUP_STALE")
        action = request.get("action")
        try:
            name = _name(request.get("name"))
        except ValueError:
            raise LinkError("BLEND_GROUP_NAME") from None
        if action == "save":
            if any(name.casefold() == k.casefold() for k in self.groups):
                raise LinkError("BLEND_GROUP_NAME")
        elif name not in self.groups or action not in ("load", "add", "delete", "replace"):
            raise LinkError("BLEND_GROUP_STALE")
        if action in ("load", "add"):
            ids = self.resolved[name] & selection.matches
            if not ids:
                raise LinkError("BLEND_GROUP_STALE")
            selection.select(ids, "add" if action == "add" else "replace")
            return
        groups = self.groups.copy()
        if action == "delete":
            del groups[name]
        else:
            if not selection.rows or any(self.indices[self.keys[i]] != i for i in selection.rows):
                raise LinkError("BLEND_GROUP_STALE")
            groups[name] = [self.keys[i] for i in sorted(selection.rows)]
        try:
            # Detect edits made in another open Blender session before replacing the file.
            if self._read() != self.groups:
                raise LinkError("BLEND_GROUP_CONFLICT")
            bim_draft._replace(self.path, {"version": 1, "groups": groups})
        except (ValueError, OSError, RecursionError):
            raise LinkError("BLEND_GROUP_IO") from None
        self.groups = groups
        self._resolve()
