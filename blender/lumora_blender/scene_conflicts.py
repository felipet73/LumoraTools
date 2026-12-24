"""Per-field decisions scoped to one exchange review. Never edit the scene here."""
from .link import LinkError


class Resolutions:
    def __init__(self, rows):
        self.fields = {r["id"]: tuple(f for f in r["fields"] if f in r["conflicts"])
                       for r in rows}
        self.version = 0
        self.choices = {}

    def report(self):
        return {"version": self.version, "choices": {k: v.copy() for k, v in self.choices.items()}}

    def decide(self, ids, field, side, version, pending_only=False):
        if type(version) is not int or version != self.version:
            raise LinkError("BIM_DRAFT_CHANGED")
        if (not isinstance(ids, list) or not ids or len(ids) > len(self.fields) or
                any(not isinstance(k, str) or k not in self.fields for k in ids) or
                side not in ("incoming", "local", "pending") or type(pending_only) is not bool or
                field not in ("all", "transform", "geometry", "material", "add", "hide")):
            raise LinkError("SCENE_INVALID")
        changed = False
        for key in ids:
            values = self.choices.get(key, {})
            for name in self.fields[key]:
                if field not in ("all", name) or (pending_only and name in values):
                    continue
                if values.get(name, "pending") == side:
                    continue
                if side == "pending":
                    values.pop(name)
                else:
                    values[name] = side
                changed = True
            if values:
                self.choices[key] = values
            else:
                self.choices.pop(key, None)
        if changed:
            self.version += 1

    def check(self, version, selected):
        # A late click in Blender must never be overwritten by an older web
        # selection, even if the client has already closed its preview.
        if type(version) is not int or version != self.version:
            raise LinkError("SCENE_RESOLUTION_CHANGED")
        if not isinstance(selected, dict):
            raise LinkError("SCENE_INVALID")
        for key, fields in self.fields.items():
            edits = selected.get(key, [])
            if not isinstance(edits, list):
                raise LinkError("SCENE_INVALID")
            for field in fields:
                decision = self.choices.get(key, {}).get(field)
                if not decision or (decision == "incoming") != (field in edits):
                    raise LinkError("SCENE_INVALID")
