"""Isolated GPU layers for the two sides of a LumoraScene mesh comparison."""
import json
from pathlib import Path
import tempfile
import time

import bpy
import numpy as np

from . import bim_compare
from .bim_preview_3d import InteractivePreview
from .bim_preview_mesh import MeshWriter
from .link import LinkError

_session = None


class _Layer(MeshWriter):
    def surface(self, mat):
        # Only silhouettes, normals and change colors are needed. In particular,
        # never read the original external textures to build these layers.
        return ("solid", (.58, .62, .7, .7))


class _Session:
    def __init__(self, ticket, rows):
        self.ticket = ticket
        self.directory = tempfile.TemporaryDirectory(prefix="lumora-scene-")
        self.rows = [row["id"] for row in rows]
        self.viewport = None
        self.last_contact = time.monotonic()
        self.proxies = 0
        self.bounds = {}

    def capture(self, rows, local, remote):
        folder = Path(self.directory.name)
        details = []
        for i, row in enumerate(rows):
            details.append({"id": i, "status": row["kind"], "changes": row["fields"]})
        (folder / "result.json").write_text(json.dumps({"details": details, "exchange": True}), encoding="utf-8")
        for side, objects in (("before", local), ("after", remote)):
            writer = _Layer(folder, side)
            items = [objects.get(key) for key in self.rows]
            # Incoming meshes still belong to the temporary import scene. They
            # have no evaluated counterpart in the working dependency graph.
            self.proxies += writer.save(items, evaluate=side == "before")
            for i, obj in enumerate(items):
                if not obj:
                    continue
                box = np.asarray(obj.bound_box) @ np.asarray(obj.matrix_world)[:3, :3].T
                box += np.asarray(obj.matrix_world.translation)
                self.bounds.setdefault(i, []).append(box)

    def hide(self):
        view, self.viewport = self.viewport, None
        if view:
            view.close()

    def inspect(self, message):
        self.last_contact = time.monotonic()
        if self.viewport and (not self.viewport.handler or not bim_compare._area(self.viewport.pointer)):
            self.hide()
            return {"closed": True}
        if not self.viewport:
            if not message.get("show"):
                return {"closed": True}
            self.viewport = InteractivePreview(Path(self.directory.name))
            self.viewport.selection.colors = True
        view = self.viewport
        selection = view.selection

        def indices(key):
            values = message[key]
            if not isinstance(values, list) or any(type(i) is not int or i not in selection.all for i in values):
                raise LinkError("BIM_DRAFT_CHANGED")
            return set(values)

        if "visible" in message:
            matches = selection.all if message["visible"] is None else indices("visible")
            if selection.matches != matches:
                selection.matches = matches
                selection.select(selection.rows, "replace")
                view.last_view = view.flags = None
                view.clicks.clear()
        if "selected" in message:
            selection.select(indices("selected"), "replace")
            view.flags = None
        action = message.get("action")
        if message.get("show") or "side" in message or action or not view.handler:
            view.show(message.get("side", "overlay"), message.get("opacity", .5),
                      None if action == "focus" else action)
        if action == "focus" and selection.rows:
            points = np.concatenate([box for i in selection.rows for box in self.bounds[i]])
            view.frame(bim_compare._area(view.pointer), points.min(axis=0), points.max(axis=0), "POST_PIXEL")
        if "selected" in message or "visible" in message:
            bim_compare._area(view.pointer).tag_redraw()
        if message.get("since") == selection.version:
            return {"unchanged": True}
        return {"version": selection.version, "selected": sorted(selection.rows),
                "active": selection.active, "proxies": self.proxies}


@bpy.app.handlers.persistent
def reset(*_):
    global _session
    session, _session = _session, None
    if session:
        try:
            session.hide()
        finally:
            session.directory.cleanup()


def active():
    return _session and _session.viewport


def prepare(ticket, rows, local, remote):
    global _session
    reset()
    if not rows or bpy.app.background:
        return False
    try:
        _session = _Session(ticket, rows)
        _session.capture(rows, local, remote)
        # If a browser crashes or the link drops, never leave the user's
        # viewport covered until the full review ticket expires.
        def disconnected():
            if not _session or _session.ticket != ticket:
                return None
            if _session.viewport and time.monotonic() - _session.last_contact > 30:
                _session.hide()
            return 10

        bpy.app.timers.register(disconnected, first_interval=10)
        return True
    except (RuntimeError, OSError, MemoryError, ValueError, AttributeError, TypeError):
        # Comparison and the safe field picker remain usable without graphics.
        reset()
        return False


def close(ticket):
    if _session and _session.ticket == ticket:
        reset()


def hide(ticket):
    # Closing a panel after changing scenes must restore only its own view.
    if _session and _session.ticket == ticket:
        _session.hide()
    return {"closed": True}


def inspect(message):
    if not _session or _session.ticket != message.get("ticket"):
        raise LinkError("BIM_DRAFT_CHANGED")
    try:
        return _session.inspect(message)
    except (RuntimeError, OSError, ValueError, TypeError, MemoryError, AttributeError, KeyError):
        _session.hide()
        raise LinkError("BLEND_PREVIEW_FAILED") from None


class LUMORA_OT_close_scene_preview(bpy.types.Operator):
    bl_idname = "lumora.close_scene_preview"
    bl_label = "Cerrar vista previa de LumoraScene"

    def execute(self, context):
        if _session:
            _session.hide()
        return {"FINISHED"}
