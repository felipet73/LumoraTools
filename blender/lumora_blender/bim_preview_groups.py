"""Private, named preview selections. Neither scene objects nor row numbers are persisted."""
import json
from pathlib import Path
import re
from unicodedata import normalize

import bpy

from . import bim_draft, bim_group_sync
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
        self.synced = None
        self.groups = {}
        self.indices = {}
        if not isinstance(workspace, str) or not 1 <= len(workspace) <= 1024:
            return
        try:
            root = bpy.utils.user_resource("CONFIG", path="lumora/preview-groups", create=True)
            if not root:
                return
            self.path = Path(root) / (bim_draft._digest([workspace, model]) + ".json")
            self.groups, self.cloud = self._read()
        except (OSError, ValueError, RecursionError):
            return
        self.keys = [_key(row) for row in rows]
        for i, key in enumerate(self.keys):
            self.indices[key] = None if key in self.indices else i
        self.available = True
        self._resolve()

    def _read(self):
        if not self.path.exists():
            return {}, {}
        if self.path.stat().st_size > bim_draft._MAX_SIZE:
            raise ValueError
        record = json.loads(self.path.read_bytes())
        if not isinstance(record, dict) or record.get("version") != 1:
            raise ValueError
        cloud = record.get("cloud", {})
        bim_group_sync.validate_checkpoint(cloud)
        return self._validate(record.get("groups")), cloud

    @staticmethod
    def _validate(groups):
        if not isinstance(groups, dict):
            raise ValueError
        for name, members in groups.items():
            if (_name(name) != name or not isinstance(members, list) or not members
                    or any(not isinstance(k, str) or not re.fullmatch("[a-f0-9]{64}", k) for k in members)
                    or len(members) != len(set(members))):
                raise ValueError
        if len({k.casefold() for k in groups}) != len(groups):
            raise ValueError
        return groups

    def _decode(self, rows):
        if (not isinstance(rows, list) or len(rows) > 2048 or
                any(not isinstance(r, dict) or not isinstance(r.get("name"), str) for r in rows)):
            raise ValueError
        groups = {row["name"]: row.get("members") for row in rows}
        if len(groups) != len(rows):
            raise ValueError
        return self._validate(groups)

    def _resolve(self):
        self.resolved = {name: {self.indices[k] for k in keys if self.indices.get(k) is not None}
                         for name, keys in self.groups.items()}

    def describe(self, selection):
        if not self.available:
            return None
        return [{"name": name, "total": len(self.groups[name]),
                 "present": len(ids & selection.all), "visible": len(ids & selection.matches)}
                for name, ids in self.resolved.items()]

    def _selection_keys(self, selection):
        if not selection.rows or any(self.indices[self.keys[i]] != i for i in selection.rows):
            raise LinkError("BLEND_GROUP_STALE")
        return [self.keys[i] for i in sorted(selection.rows)]

    def project(self, message, selection):
        """Exchange one snapshot only. Never merge project access into private sync."""
        if not self.available or message.get("version") != selection.version:
            raise LinkError("BLEND_GROUP_STALE")
        action = message.get("action")
        if action == "share":
            name = message.get("name")
            if not isinstance(name, str) or name not in self.groups:
                raise LinkError("BLEND_GROUP_STALE")
            return {"members": self.groups[name].copy()}
        if action == "update":
            return {"members": self._selection_keys(selection)}
        keys = message.get("members")
        try:
            if action not in ("use", "add") or not isinstance(keys, list) or len(keys) > 400000:
                raise ValueError
            self._validate({"project": keys})
        except ValueError:
            raise LinkError("BLEND_GROUP_STALE") from None
        ids = {self.indices.get(key) for key in keys} & selection.all
        visible = ids & selection.matches
        if visible:
            selection.select(visible, "add" if action == "add" else "replace")
        return {"visible": len(visible), "present": len(ids), "total": len(keys)}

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
            groups[name] = self._selection_keys(selection)
        self._store(groups, self.cloud)

    def _store(self, groups, cloud):
        try:
            # Detect edits made in another open Blender session before replacing the file.
            if self._read() != (self.groups, self.cloud):
                raise LinkError("BLEND_GROUP_CONFLICT")
            bim_draft._replace(self.path, {"version": 1, "groups": groups, "cloud": cloud})
        except (ValueError, OSError, RecursionError):
            raise LinkError("BLEND_GROUP_IO") from None
        self.cloud = cloud
        if self.groups != groups:
            self.groups = groups
            self._resolve()

    def sync(self, message):
        if not self.available:
            raise LinkError("BLEND_GROUP_IO")
        if message.get("action") == "status":
            return {"revision": self.cloud.get("revision")}
        # On an idle poll avoid hashing large, already-acknowledged memberships
        # on Blender's main thread. Group edits always replace the mapping.
        if (message.get("action") == "merge" and message.get("unchanged") is True
                and message.get("revision") == self.cloud.get("revision")
                and self.groups is self.synced and self.cloud.get("revision")):
            return {}
        try:
            groups, cloud, response = bim_group_sync.exchange(
                self.groups, self.cloud, message, self._decode)
        except (TypeError, ValueError, KeyError):
            raise LinkError("BLEND_GROUP_STALE") from None
        if (groups, cloud) != (self.groups, self.cloud):
            self._store(groups, cloud)
        self.synced = None if response.get("dirty") or "upload" in response else self.groups
        return response
