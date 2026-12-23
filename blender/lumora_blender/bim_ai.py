"""Read local geometry and commit only reviewed BIM fields in one undo step."""
import hashlib
import json
import math
import re
from uuid import uuid4

import bpy

from . import bim, ifc_builder
from .link import LinkError
from .scene_edit import _uid

_LEGACY_LIMIT = 40
_capture = None
_pending = None
_receipt = None


def reset():
    global _capture, _receipt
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


def _read(scope, batched=True):
    from .scene import _bonsai_file
    context = bpy.context
    if context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    context.view_layer.update()
    if scope == "model":
        source = context.scene.objects  # Includes meshes hidden in the viewport.
    elif scope == "visible":
        source = context.visible_objects
    else:
        source = context.selected_objects
    meshes = sorted((obj for obj in source if obj.type == "MESH"), key=_uid)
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


def _capture_scope(scope, batched):
    global _capture
    _, rows, state, skipped = _read(scope, batched)
    token = uuid4().hex
    _capture = (token, scope, state)
    return {"snapshot": token, "objects": rows, "classes": sorted(ifc_builder.IFC_CLASSES),
            "skipped": skipped}


def capture(message):
    scope = "visible" if message.get("visible") is True else "selected"
    return _capture_scope(scope, message.get("batched") is True)


def capture_model(message):
    # Separate action so an older add-on cannot silently fall back to the selection.
    return _capture_scope("model", True)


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


def apply(message):
    global _capture, _pending, _receipt
    token, changes = message.get("snapshot"), message.get("changes")
    if _receipt and (token, changes) == _receipt[:2]:
        return _receipt[2]
    if not _capture or _capture[0] != token:
        raise LinkError("AI_SELECTION_CHANGED")
    try:
        objects, rows, state, _ = _read(_capture[1])
    except LinkError:
        raise LinkError("AI_SELECTION_CHANGED") from None
    if state != _capture[2]:
        raise LinkError("AI_SELECTION_CHANGED")
    _pending = _prepare({r["id"]: o for r, o in zip(rows, objects)}, changes)
    try:
        if "FINISHED" not in bpy.ops.lumora.apply_bim():
            raise LinkError("AI_EDIT_FAILED")
        result = {"count": len(_pending)}
        _receipt = (token, changes, result)
        _capture = None
        return result
    finally:
        _pending = None


HANDLERS = {"captureBim": capture, "captureBimModel": capture_model, "applyBim": apply}
