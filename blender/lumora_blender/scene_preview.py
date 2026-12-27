"""Isolated GPU layers for the two sides of a LumoraScene mesh comparison."""
import json
from pathlib import Path
import tempfile
import time

import bpy

from . import bim_compare
from .bim_preview_3d import InteractivePreview
from .scene_result import SceneResult
from .link import LinkError

_session = None


class _Session:
    def __init__(self, ticket, rows, decisions):
        self.decisions = decisions
        self.ticket = ticket
        self.directory = tempfile.TemporaryDirectory(prefix="lumora-scene-")
        self.rows = [row["id"] for row in rows]
        self.labels = [row["name"] for row in rows]
        self.viewport = None
        self.last_contact = time.monotonic()
        self.result = SceneResult(rows, decisions)

    def capture(self, rows, local, remote):
        folder = Path(self.directory.name)
        details = []
        for i, row in enumerate(rows):
            details.append({"id": i, "status": row["kind"], "changes": row["fields"]})
        (folder / "result.json").write_text(json.dumps({"details": details, "exchange": True}), encoding="utf-8")
        self.result.capture(folder, local, remote)

    def refresh(self):
        view = self.viewport
        if self.result.refresh() and view:
            view.lookup.pop("result", None)
            if view.side == "result":
                view.last_view = None
                view.clicks.clear()
                self.prune()

    def prune(self):
        view = self.viewport
        selection = view.selection
        removed = [i for i in selection.rows if self.result.result[i, 4, 3] < 0]
        if removed:
            selection.select(removed, "subtract")
            view.flags = None

    def hide(self):
        view, self.viewport = self.viewport, None
        if view:
            view.close()

    def inspect(self, message):
        self.last_contact = time.monotonic()
        if "checked" in message or "context" in message:
            self.result.configure(message)
            self.refresh()
        if self.viewport and (not self.viewport.handler or not bim_compare._area(self.viewport.pointer)):
            self.hide()
            return {"closed": True}
        if not self.viewport:
            if not message.get("show"):
                return {"closed": True}
            self.viewport = InteractivePreview(Path(self.directory.name), exchange=self.result)
            self.viewport.selection.colors = True
            # Use comparison names, not the staging import's .001 suffixes.
            self.viewport.names.update((i, self.labels[i]) for i in self.viewport.names)
            if self.decisions:
                self.viewport.selection_hint = _hint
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
        side = message.get("side", "overlay" if message.get("show") else view.side)
        if side == "result":
            self.prune()
        elif side in ("before", "after"):
            hidden = "added" if side == "before" else "missing"
            invisible = [i for i in selection.rows if selection.tags[i][0] == hidden]
            if invisible:
                selection.select(invisible, "subtract")
                view.flags = None
        action = message.get("action")
        if message.get("show") or "side" in message or action or not view.handler:
            view.show(side, message.get("opacity", view.opacity),
                      None if action == "focus" else action)
        if action == "focus" and selection.rows:
            bounds = self.result.extent(selection.rows, side, reserve=True)
            if bounds:
                view.frame(bim_compare._area(view.pointer), *bounds, "POST_PIXEL")
        if any(k in message for k in ("selected", "visible", "context", "checked")):
            bim_compare._area(view.pointer).tag_redraw()
        if message.get("since") == selection.version:
            return {"unchanged": True}
        return {"version": selection.version, "selected": sorted(selection.rows),
                "active": selection.active, "proxies": self.result.proxies,
                "approximate": self.result.approximate}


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


def prepare(ticket, rows, local, remote, decisions=None):
    global _session
    reset()
    if not rows or bpy.app.background:
        return False
    try:
        _session = _Session(ticket, rows, decisions)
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
    bl_description = "Cierra la comparación de LumoraScene sin aplicar el resultado combinado"

    def execute(self, context):
        if _session:
            _session.hide()
        return {"FINISHED"}


def redraw():
    if _session:
        _session.refresh()
    view = active()
    area = view and bim_compare._area(view.pointer)
    if area:
        area.tag_redraw()


def _picked():
    view = active()
    if not view or not view.handler or not _session.decisions:
        return []
    fields = _session.decisions.fields
    return [_session.rows[i] for i in view.selection.rows if fields[_session.rows[i]]]


def _hint():
    keys = _picked()
    if not keys:
        return ""
    decisions = _session.decisions
    total = sum(len(decisions.fields[k]) for k in keys)
    count = sum(len(decisions.choices.get(k, {})) for k in keys)
    return f"Conflictos de la selección    {count}/{total}    ·    Clic derecho para elegir versión"


def draw_conflicts(layout):
    picked = _picked()
    if not picked:
        return
    decisions = _session.decisions
    box = layout.box()
    selection = active().selection
    title = _session.labels[selection.active] if len(selection.rows) == 1 else f"{len(picked)} de {len(selection.rows)}"
    box.label(text=f"Conflictos · {title}", icon='MODIFIER')
    labels = {"transform": "Transformación", "geometry": "Geometría", "material": "Material",
              "add": "Agregar malla", "hide": "Ocultar pieza"}
    options = []
    for field, name in labels.items():
        keys = [k for k in picked if field in decisions.fields[k]]
        if keys:
            options.append((field, name, [decisions.choices.get(k, {}).get(field, "pending") for k in keys]))
    if len(options) > 1:
        options.insert(0, ("all", "Todos los conflictos", [v for _, _, values in options for v in values]))
    for field, name, values in options:
        box.label(text=f"{name} · {len(values)}")
        row = box.row(align=True)
        for side, label in (("local", "Local"), ("incoming", "Recibida"), ("pending", "Pendiente")):
            count = values.count(side)
            text = f"{label} · {count}" if len(values) > 1 else label
            op = row.operator("lumora.resolve_scene", text=text, depress=count == len(values))
            op.ticket = _session.ticket
            op.selection = active().selection.version
            op.version = decisions.version
            op.side, op.field = side, field
    box.label(text="Confirma en Aplicar selección", icon='INFO')


class LUMORA_OT_scene_choices(bpy.types.Operator):
    bl_idname = "lumora.scene_choices"
    bl_label = "Resolver conflictos de la selección"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context):
        view = active()
        return bool(view and context.region and context.region.type == 'WINDOW' and context.space_data
                    and context.space_data.as_pointer() == view.pointer and _picked())

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=310)

    def draw(self, context):
        draw_conflicts(self.layout)

    def execute(self, context):
        return {"FINISHED"}


class LUMORA_OT_resolve_scene(bpy.types.Operator):
    bl_idname = "lumora.resolve_scene"
    bl_label = "Preparar decisión para la selección 3D"
    bl_options = {"INTERNAL"}

    ticket: bpy.props.StringProperty()
    selection: bpy.props.StringProperty()
    version: bpy.props.IntProperty()
    side: bpy.props.StringProperty()
    field: bpy.props.StringProperty()

    def execute(self, context):
        picked = _picked()
        if not picked or self.ticket != _session.ticket or self.selection != active().selection.version:
            return {"CANCELLED"}
        try:
            _session.decisions.decide(picked, self.field, self.side, self.version)
        except LinkError:
            return {"CANCELLED"}
        redraw()
        return {"FINISHED"}
