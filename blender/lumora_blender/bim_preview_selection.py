"""Local focus, visibility and selection for one staged Blender preview."""
from uuid import uuid4

from .link import LinkError


FILTERS = ("all", "modified", "recovered", "unchanged", "geometry", "position",
           "transform", "properties", "materials", "textures", "name")


class PreviewSelection:
    """Only visible rows can be edited. The isolation set is a snapshot."""

    def __init__(self, names, details, previous=None, groups=None):
        self.groups = groups
        self.tool = previous.tool if previous else "click"
        self.all = frozenset(names)
        self.tags = {d["id"]: (d["status"], *d["changes"]) for d in details}
        self.colors = previous.colors if previous else False
        self.filter = previous.filter if previous else "all"
        self.isolated = previous.isolated & self.all if previous and previous.isolated else None
        self.matches = self._matches(self.filter, self.isolated)
        # A revised proposal may have removed every isolated or matching piece.
        if not self.matches:
            self.filter, self.isolated, self.matches = "all", None, self.all
        self.rows = previous.rows & self.matches if previous else set()
        self.active = previous.active if previous and previous.active in self.rows else None
        self._changed()

    def _matches(self, change, isolated):
        scope = isolated if isolated is not None else self.all
        if change == "all":
            return scope
        return frozenset(i for i in scope if change in self.tags.get(i, ()))

    def _changed(self):
        if self.active not in self.rows:
            self.active = min(self.rows, default=None)
        self.version = uuid4().hex

    def select(self, hits, mode):
        visible = self.matches.intersection(hits)
        if mode == "add":
            self.rows.update(visible)
        elif mode == "subtract":
            self.rows.difference_update(visible)
        else:
            self.rows = set(visible)
        self._changed()

    def pick(self, hits, extend):
        # In overlay mode a second click reaches the other visible layer.
        if not hits and extend:
            return
        row = (hits[1] if len(hits) > 1 and self.active == hits[0]
               else hits[0] if hits else None)
        self.update({"toggle" if extend else "row": row})

    def update(self, message):
        commands = [key for key in ("row", "toggle", "selection", "isolate", "filter", "reset", "tool", "group")
                    if key in message]
        colors = message.get("colors", self.colors)
        if len(commands) > 1 or type(colors) is not bool:
            raise LinkError("BLEND_ELEMENTS_CHANGED")
        if not commands and colors == self.colors:
            return
        if "tool" in message:
            if message["tool"] not in ("click", "box", "lasso"):
                raise LinkError("BLEND_ELEMENTS_CHANGED")
            self.tool = message["tool"]
        elif "group" in message:
            if not self.groups:
                raise LinkError("BLEND_GROUP_IO")
            self.groups.edit(message["group"], self)
        elif "row" in message or "toggle" in message:
            key = commands[0]
            row = message[key]
            if row is None and key == "row":
                self.rows.clear()
            elif type(row) is not int or row not in self.matches:
                raise LinkError("BLEND_ELEMENTS_CHANGED")
            elif key == "toggle":
                if row in self.rows:
                    self.rows.remove(row)
                else:
                    self.rows.add(row)
                    self.active = row
            else:
                self.rows, self.active = {row}, row
        elif "selection" in message:
            if message["selection"] not in ("all", "clear"):
                raise LinkError("BLEND_ELEMENTS_CHANGED")
            self.rows = set(self.matches) if message["selection"] == "all" else set()
        elif commands:
            if "filter" in message:
                if message["filter"] not in FILTERS:
                    raise LinkError("BLEND_ELEMENTS_CHANGED")
                self.filter = message["filter"]
            elif "isolate" in message:
                if type(message["isolate"]) is not bool or (message["isolate"] and not self.rows):
                    raise LinkError("BLEND_ELEMENTS_CHANGED")
                self.isolated = frozenset(self.rows) if message["isolate"] else None
            elif message["reset"] is True:
                self.filter, self.isolated = "all", None
            else:
                raise LinkError("BLEND_ELEMENTS_CHANGED")
            self.matches = self._matches(self.filter, self.isolated)
            self.rows.intersection_update(self.matches)
        self.colors = colors
        self._changed()

    def report(self, since=None):
        # Don't stream thousands of IDs on every idle local poll.
        if since == self.version:
            return {"unchanged": True}
        return {"tool": self.tool, "groups": self.groups.describe(self) if self.groups else None,
                "row": self.active, "colors": self.colors, "rows": sorted(self.rows),
                "filter": self.filter, "isolate": self.isolated is not None,
                "matches": None if self.matches is self.all else sorted(self.matches),
                "version": self.version}
