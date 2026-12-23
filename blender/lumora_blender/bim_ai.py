"""Read local geometry and commit only reviewed BIM fields in one undo step."""
from dataclasses import dataclass
import hashlib
import json
import math
import re
from uuid import uuid4

import bpy

from . import bim, bim_draft, ifc_builder
from .bim_view import COLORS, ReviewView
from .link import LinkError
from .scene_edit import _uid

_LEGACY_LIMIT = 40
_capture = None
_pending = None
_receipt = None


@dataclass
class _Snapshot:
    token: str
    scope: str
    state: list
    # Keep identifiers, not RNA references that can go stale after undo/delete.
    by_uid: dict
    targets: dict
    sync: bool
    view: ReviewView
    order: dict | None
    identity: dict


@bpy.app.handlers.persistent
def restore_view(*_):
    if _capture:
        _capture.view.restore()


class LUMORA_OT_restore_bim_view(bpy.types.Operator):
    bl_idname = "lumora.restore_bim_view"
    bl_label = "Restaurar vista de revisión"
    bl_description = "Recuperar la visibilidad y los colores anteriores a la revisión BIM"

    @classmethod
    def poll(cls, context):
        return bool(_capture and _capture.view.status()["changed"])

    def execute(self, context):
        restore_view()
        return {"FINISHED"}


def reset():
    global _capture, _receipt
    restore_view()
    _capture = _receipt = None


def _geometry(obj, graph, unit):
    # Blender bundles NumPy. Keep vertices and the fingerprint on this machine.
    import numpy as np
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    try:
        if not mesh or not mesh.polygons:
            raise LinkError("BIM_NO_FACES")
        points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", points)
        mesh.calc_loop_triangles()
        indices = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", indices)
        matrix = np.array(evaluated.matrix_world)
        digest = hashlib.sha256(points)
        digest.update(indices)
        digest.update(matrix)
        world = (points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]) * unit
        low, high = world.min(axis=0), world.max(axis=0)
        if not np.isfinite(world).all():
            raise LinkError("IFC_INVALID_GEOMETRY")
        area = 0.
        for start in range(0, len(indices), 3 * 32768):
            a, b, c = world[indices[start:start+3*32768].reshape(-1, 3).T]
            area += float(np.linalg.norm(np.cross(b-a, c-a), axis=1).sum()) / 2
        return {
            "size": (high-low).round(5).tolist(),
            "center": ((high+low)/2).round(5).tolist(),
            "base": round(float(low[2]), 5),
            "area": round(area, 5),
            "triangles": len(indices)//3,
        }, digest.digest()
    finally:
        evaluated.to_mesh_clear()


def _read(scope, batched=True, pinned=None, order=None):
    from .scene import _bonsai_file
    context = bpy.context
    if context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    context.view_layer.update()
    if pinned is not None:
        # Navigating the review changes Blender's selection. Revalidate the
        # originally captured objects, including anything now deselected.
        source = (o for o in context.scene.objects if _uid(o) in pinned)
    elif scope == "model":
        source = context.scene.objects  # Includes meshes hidden in the viewport.
    elif scope == "visible":
        source = context.visible_objects
    else:
        source = context.selected_objects
    sort_key = _uid if order is None else lambda obj: order.get(obj.name, len(order))
    meshes = sorted((obj for obj in source if obj.type == "MESH"), key=sort_key)
    if not meshes:
        raise LinkError("AI_NO_SELECTION")
    if not batched and len(meshes) > _LEGACY_LIMIT:
        raise LinkError("BIM_SELECTION_LIMIT")
    graph = context.evaluated_depsgraph_get()
    tool, _ = _bonsai_file()
    unit = context.scene.unit_settings.scale_length or 1.
    state = [_uid(context.scene), unit]
    objects, rows = [], []
    skipped = {"readOnly": 0, "noFaces": 0}
    for obj in meshes:
        if obj.library or obj.override_library or not getattr(obj, "is_editable", True):
            if scope != "model":
                raise LinkError("AI_READ_ONLY_SELECTION")
            skipped["readOnly"] += 1
            continue
        try:
            geometry, signature = _geometry(obj, graph, unit)
        except LinkError as exc:
            if scope != "model" or exc.code != "BIM_NO_FACES":
                raise
            skipped["noFaces"] += 1
            continue
        entity = bim.linked_entity(obj, tool)
        category, level = bim.metadata(obj, entity)
        override = bim.edits(obj)
        objects.append(obj)
        row = {
            "manualClass": "class" in override, "manualLevel": "level" in override,
            "id": str(len(objects)), "name": obj.name, "category": category, "level": level,
            "material": obj.active_material.name if obj.active_material else "",
            "properties": bim.properties(obj), **geometry,
        }
        rows.append(row)
        state.append((_uid(obj), _uid(obj.data), signature, row, obj.get(bim._KEY)))
    if not objects:
        raise LinkError("BIM_NO_EDITABLE_MESHES")
    return objects, rows, state, skipped


def _capture_scope(scope, batched, message):
    restore_view()
    return _begin(scope, message.get("syncSelection") is True, _read(scope, batched))


def resume(record):
    restore_view()
    scope = record["scope"]
    order = {name: i for i, name in enumerate(record["names"])}
    pinned = None
    if scope == "selected":
        pinned = {_uid(o) for o in bpy.context.scene.objects if o.name in order}
    try:
        data = _read(scope, pinned=pinned, order=order)
    except LinkError as exc:
        if exc.code == "AI_OBJECT_MODE":
            raise
        raise LinkError("BIM_DRAFT_CHANGED") from None
    bim_draft.verify(record, data[2])
    return _begin(scope, True, data, order)


def _begin(scope, sync, data, order=None):
    global _capture
    objects, rows, state, skipped = data
    token = uuid4().hex
    _capture = _Snapshot(
        token, scope, state, {_uid(o): r["id"] for o, r in zip(objects, rows)},
        {r["id"]: (o.name, _uid(o), _uid(o.data)) for o, r in zip(objects, rows)}, sync, ReviewView(), order, bim_draft._identity(state),
    )
    return {"source": bim_draft.portable(_capture), "snapshot": token, "objects": rows, "classes": sorted(ifc_builder.IFC_CLASSES),
            "skipped": skipped, "syncSelection": sync, "reviewView": sync}


def capture(message):
    scope = "visible" if message.get("visible") is True else "selected"
    return _capture_scope(scope, message.get("batched") is True, message)


def capture_model(message):
    # Separate action so an older add-on cannot silently fall back to the selection.
    return _capture_scope("model", True, message)


def _review(message):
    if (not _capture or not _capture.sync or message.get("snapshot") != _capture.token
            or _uid(bpy.context.scene) != _capture.state[0]):
        raise LinkError("AI_SELECTION_CHANGED")
    if bpy.context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    return _capture


def selection(message):
    snapshot = _review(message)
    # Polling runs on the main thread. Do not evaluate geometry or re-read BIM.
    ids = [snapshot.by_uid[_uid(o)] for o in bpy.context.selected_objects
           if _uid(o) in snapshot.by_uid]
    active = bpy.context.view_layer.objects.active
    key = snapshot.by_uid.get(_uid(active)) if active else None
    result = {"activeId": key if key in ids else None, "ids": ids}
    if "inspect" in message:
        keys = message["inspect"]
        if not isinstance(keys, list) or len(keys) > 40:
            raise LinkError("AI_INVALID_EDITS")
        snapshot.view.check_layer()
        _, area, _ = _viewport()
        result["view"] = {**snapshot.view.status(), "hidden": [
            k for k in keys if not _target(snapshot, k).visible_get(viewport=area.spaces.active)
        ]}
    return result


def _viewport():
    from . import _pane
    context = bpy.context
    # Prefer the 3D area hosting WebView2. For an external browser use the
    # largest 3D area belonging to this scene and view layer.
    candidates = []
    for window in context.window_manager.windows:
        if window.scene != context.scene or window.view_layer != context.view_layer:
            continue
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            if region:
                preferred = _pane is not None and area.as_pointer() == _pane.area
                candidates.append((preferred, region.width * region.height, window, area, region))
    if not candidates:
        raise LinkError("BIM_NO_VIEWPORT")
    return max(candidates, key=lambda c: c[:2])[2:]


def _target(snapshot, key):
    if not isinstance(key, str) or key not in snapshot.targets:
        raise LinkError("AI_INVALID_EDITS")
    name, uid, data_uid = snapshot.targets[key]
    obj = bpy.context.scene.objects.get(name)
    if not obj or _uid(obj) != uid or obj.type != "MESH" or _uid(obj.data) != data_uid:
        raise LinkError("AI_SELECTION_CHANGED")
    return obj


def review_view(message):
    operation = message.get("operation")
    if operation == "restore":
        # Closing an old tab must not restore a newer review's viewport.
        if _capture and message.get("snapshot") == _capture.token:
            restore_view()
        return {"changed": False, "colored": False, "blocked": 0}
    snapshot = _review(message)
    view = snapshot.view
    _, area, _ = _viewport()
    space = area.spaces.active
    blocked = 0
    if operation == "colors":
        issues = message.get("issues")
        if not isinstance(issues, dict) or any(not isinstance(v, str) or v not in COLORS for v in issues.values()):
            raise LinkError("AI_INVALID_EDITS")
        pairs = [(_target(snapshot, k), v) for k, v in issues.items()]
        if any(o.library or o.override_library or not getattr(o, "is_editable", True) for o, _ in pairs):
            raise LinkError("AI_READ_ONLY_SELECTION")
    elif operation in ("hide", "show", "isolate"):
        ids = message.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= len(snapshot.targets):
            raise LinkError("AI_INVALID_EDITS")
        targets = {_target(snapshot, k) for k in ids}
        if len(targets) != len(ids):
            raise LinkError("AI_INVALID_EDITS")
    else:
        raise LinkError("AI_INVALID_EDITS")
    try:
        if operation == "colors":
            view.highlight(pairs, space)
        else:
            blocked = view.visibility_action(operation, targets, space)
        area.tag_redraw()
    except (RuntimeError, ReferenceError):
        view.restore()
        raise LinkError("BIM_VIEW_FAILED") from None
    return {**view.status(), "blocked": blocked}


def focus(message):
    snapshot = _review(message)
    obj = _target(snapshot, message.get("objectId"))
    context = bpy.context
    window, area, region = _viewport()
    with context.temp_override(window=window, area=area, region=region):
        # Respect hidden/locked collections and local view. Never unhide
        # objects or move a locked render camera as a side effect of review.
        if obj.hide_select or not obj.visible_get(viewport=context.space_data) or obj not in context.selectable_objects:
            raise LinkError("BIM_NOT_SELECTABLE")
        if not bpy.ops.view3d.view_selected.poll():
            raise LinkError("BIM_NO_VIEWPORT")
        if context.region_data.view_perspective == "CAMERA":
            context.region_data.view_perspective = "PERSP"
        for other in context.selected_objects:
            if other != obj:
                other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        if "FINISHED" not in bpy.ops.view3d.view_selected(use_all_regions=False):
            raise LinkError("BIM_NO_VIEWPORT")
        area.tag_redraw()
    return selection(message)


def _text(value, limit):
    return (isinstance(value, str) and value and value == value.strip() and
            len(value) <= limit and value.isprintable())


def _value(value):
    return (type(value) is bool or type(value) is int and abs(value) <= 2147483647 or
            type(value) is float and math.isfinite(value) and abs(value) <= 1e9 or _text(value, 255))


def _prepare(objects, changes):
    invalid = LinkError("AI_INVALID_EDITS")
    if not isinstance(changes, list) or not 1 <= len(changes) <= len(objects):
        raise invalid
    seen = set()
    pending = []
    for change in changes:
        if not isinstance(change, dict) or set(change) - {"id", "category", "level", "properties"}:
            raise invalid
        key = change.get("id")
        if not isinstance(key, str) or key not in objects or key in seen:
            raise invalid
        seen.add(key)
        obj = objects[key]
        data = bim.edits(obj)
        if "category" in change:
            if not isinstance(change["category"], str) or change["category"] not in ifc_builder.IFC_CLASSES:
                raise invalid
            data["class"] = change["category"]
        if "level" in change:
            if not _text(change["level"], 160):
                raise invalid
            data["level"] = change["level"]
        props = change.get("properties", {})
        if not isinstance(props, dict) or len(props) > 12 or not (props or "category" in change or "level" in change):
            raise invalid
        for name, value in props.items():
            if (not _text(name, 80) or not re.fullmatch(r"[^\W\d_][\w ()²³/°-]*", name)
                    or name.lower().startswith("lumora") or name.lower() in {
                        "id", "ifc_class", "ifc_storey", "globalid", "constructor", "prototype"
                    } or not _value(value)):
                raise invalid
            data.setdefault("props", {})[name] = value
        pending.append((obj, obj.get(bim._KEY), json.dumps(data, ensure_ascii=False, allow_nan=False)))
    return pending


def _refresh_after_apply(snapshot):
    # The operator only changes these BIM overrides. Preserve the original object
    # order, scoped selection and geometry. Re-read the evaluated model on Apply.
    state = snapshot.state[:2]
    objects, rows = [], []
    for uid, data_uid, signature, original, _ in snapshot.state[2:]:
        obj = _target(snapshot, original["id"])
        override = bim.edits(obj)
        row = {**original, "manualClass": "class" in override, "manualLevel": "level" in override,
               "category": override.get("class", original["category"]),
               "level": override.get("level", original["level"]), "properties": bim.properties(obj)}
        state.append((uid, data_uid, signature, row, obj.get(bim._KEY)))
        objects.append(obj)
        rows.append(row)
    return _begin(snapshot.scope, True, (objects, rows, state, {}), snapshot.order)


class LUMORA_OT_apply_bim(bpy.types.Operator):
    bl_idname = "lumora.apply_bim"
    bl_label = "Aplicar clasificación BIM revisada"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        if not _pending:
            return {"CANCELLED"}
        written = []
        try:
            for obj, previous, value in _pending:
                obj[bim._KEY] = value
                written.append((obj, previous))
        except Exception:
            for obj, previous in reversed(written):
                if previous is None:
                    del obj[bim._KEY]
                else:
                    obj[bim._KEY] = previous
            return {"CANCELLED"}
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        return {"FINISHED"}


def validate_snapshot(snapshot, error):
    restore_view()
    try:
        pinned = snapshot.by_uid if snapshot.sync and snapshot.scope == "selected" else None
        objects, rows, state, _ = _read(snapshot.scope, pinned=pinned, order=snapshot.order)
    except LinkError:
        raise LinkError(error) from None
    if state != snapshot.state:
        raise LinkError(error)
    return objects, rows


def apply(message):
    global _capture, _pending, _receipt
    token, changes = message.get("snapshot"), message.get("changes")
    if _receipt and (token, changes) == _receipt[:2]:
        return _receipt[2]
    if not _capture or _capture.token != token:
        raise LinkError("AI_SELECTION_CHANGED")
    objects, rows = validate_snapshot(_capture, "AI_SELECTION_CHANGED")
    _pending = _prepare({r["id"]: o for r, o in zip(rows, objects)}, changes)
    try:
        if "FINISHED" not in bpy.ops.lumora.apply_bim():
            raise LinkError("AI_EDIT_FAILED")
        result = {"count": len(_pending)}
        if _capture.sync and message.get("continueReview") is True:
            result["capture"] = _refresh_after_apply(_capture)
        else:
            _capture = None
        _receipt = (token, changes, result)
        return result
    finally:
        _pending = None


HANDLERS = {
    "captureBim": capture, "captureBimModel": capture_model, "applyBim": apply,
    "bimReviewView": review_view, "bimReviewDraft": bim_draft.handle,
    "bimSelection": selection, "focusBim": focus,
}
