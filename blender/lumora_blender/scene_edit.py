"""Preview and apply a bounded plan to the user's current Blender selection."""

import logging
from math import degrees, isfinite, radians
import re
from uuid import uuid4

import bpy
from mathutils import Euler, Quaternion, Vector

from .link import LinkError


MAX_OBJECTS = 24
MAX_CHANGES = 72
_log = logging.getLogger(__name__)
_capture = None
_pending = None
_result = None
_receipt = None


def _uid(block):
    return str(getattr(block, "session_uid", block.as_pointer()))


def _selection(context):
    if context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    objects = sorted(context.selected_objects, key=_uid)
    if not objects:
        raise LinkError("AI_NO_SELECTION")
    if len(objects) > MAX_OBJECTS:
        raise LinkError("AI_SELECTION_LIMIT")
    if any(not getattr(obj, "is_editable", obj.library is None) or obj.override_library for obj in objects):
        raise LinkError("AI_READ_ONLY_SELECTION")
    return objects


def _unit(context):
    return context.scene.unit_settings.scale_length or 1.0


def _rotation(obj):
    if obj.rotation_mode == "QUATERNION":
        return obj.rotation_quaternion.copy()
    if obj.rotation_mode == "AXIS_ANGLE":
        angle, *axis = obj.rotation_axis_angle
        return Quaternion(axis, angle)
    return obj.rotation_euler.to_quaternion()


def _describe(obj, unit):
    return {
        "id": _uid(obj),
        "name": obj.name,
        "type": obj.type,
        "position": [round(value * unit, 5) for value in obj.location],
        "rotation": [round(degrees(value), 4) for value in _rotation(obj).to_euler()],
        "scale": [round(value, 5) for value in obj.scale],
        "size": [round(value * unit, 5) for value in obj.dimensions],
        "materials": [slot.name[:100] for slot in obj.material_slots[:12]],
        "parented": obj.parent is not None,
        "hasChildren": bool(obj.children),
    }


def _state(context, objects):
    return (
        _uid(context.scene), _unit(context),
        [
            (
                _uid(obj), obj.name, obj.type, _uid(obj.data) if obj.data is not None else None,
                tuple(tuple(row) for row in obj.matrix_world), tuple(obj.location), tuple(_rotation(obj)),
                tuple(obj.scale), tuple(obj.dimensions),
                tuple((_uid(slot.material) if slot.material else None, slot.link) for slot in obj.material_slots),
                tuple((modifier.name, modifier.type) for modifier in obj.modifiers),
                _uid(obj.parent) if obj.parent is not None else None,
                tuple(sorted(_uid(child) for child in obj.children)),
            )
            for obj in objects
        ],
    )


def capture(_message):
    global _capture
    context = bpy.context
    objects = _selection(context)
    context.view_layer.update()
    token = uuid4().hex
    _capture = (token, _state(context, objects))
    return {"snapshot": token, "objects": [_describe(obj, _unit(context)) for obj in objects]}


def _number(value, minimum, maximum):
    return type(value) in (int, float) and minimum <= value <= maximum and isfinite(value)


def _vector(value, minimum, maximum):
    return isinstance(value, list) and len(value) == 3 and all(_number(n, minimum, maximum) for n in value)


def _unlocked(values, locks, unchanged):
    return all(not lock or value == unchanged for value, lock in zip(values, locks))


def _validate(changes, objects):
    if not isinstance(changes, list) or not 1 <= len(changes) <= MAX_CHANGES:
        raise LinkError("AI_INVALID_EDITS")
    seen = set()
    for change in changes:
        if not isinstance(change, dict):
            raise LinkError("AI_INVALID_EDITS")
        target = change.get("targetId")
        action = change.get("action")
        values = {key: value for key, value in change.items() if key not in ("targetId", "action")}
        if not isinstance(target, str) or target not in objects or not isinstance(action, str):
            raise LinkError("AI_INVALID_EDITS")
        if (target, action) in seen:
            raise LinkError("AI_INVALID_EDITS")
        seen.add((target, action))
        obj = objects[target]
        if action == "MOVE":
            ok = (values.keys() == {"meters"} and _vector(values.get("meters"), -1000, 1000)
                  and _unlocked(values["meters"], obj.lock_location, 0))
        elif action == "ROTATE":
            ok = (values.keys() == {"degrees"} and _vector(values.get("degrees"), -3600, 3600)
                  and not any(obj.lock_rotation) and not (obj.lock_rotations_4d and obj.lock_rotation_w))
        elif action == "SCALE":
            ok = (values.keys() == {"factors"} and _vector(values.get("factors"), 0.01, 100)
                  and _unlocked(values["factors"], obj.lock_scale, 1))
        elif action == "RENAME":
            name = values.get("name")
            ok = values.keys() == {"name"} and isinstance(name, str) and 1 <= len(name.strip()) <= 100 and name.isprintable()
        elif action == "MATERIAL":
            color = values.get("color")
            ok = (
                obj.type == "MESH" and values.keys() == {"color", "roughness", "metallic"}
                and isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", color)
                and _number(values.get("roughness"), 0, 1) and _number(values.get("metallic"), 0, 1)
            )
        elif action == "BEVEL":
            segments = values.get("segments")
            ok = (
                obj.type == "MESH" and values.keys() == {"meters", "segments"}
                and _number(values.get("meters"), 0.001, 10) and type(segments) is int and 1 <= segments <= 12
            )
        else:
            ok = False
        if not ok:
            raise LinkError("AI_INVALID_EDITS")


def _set(obj, field, new_value, rollback):
    old = getattr(obj, field)
    if field in ("location", "scale", "rotation_quaternion", "rotation_euler"):
        old = old.copy()
    elif field == "rotation_axis_angle":
        old = tuple(old)
    rollback.append(lambda: setattr(obj, field, old))
    setattr(obj, field, new_value)


def _linear_color(hex_color):
    srgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in srgb) + (1.0,)


def _material(obj, change, rollback):
    mat = bpy.data.materials.new(name="Lumora · " + obj.name)
    rollback.append(lambda: bpy.data.materials.remove(mat))
    color = _linear_color(change["color"])
    mat.diffuse_color = color
    mat.roughness = change["roughness"]
    mat.metallic = change["metallic"]
    mat.use_nodes = True
    surface = mat.node_tree.nodes.get("Principled BSDF")
    surface.inputs["Base Color"].default_value = color
    surface.inputs["Roughness"].default_value = change["roughness"]
    surface.inputs["Metallic"].default_value = change["metallic"]

    if obj.material_slots:
        for slot in obj.material_slots:
            # An OBJECT override leaves other users of the same mesh and material intact.
            data_link = slot.link
            old = slot.material

            def restore(slot=slot, data_link=data_link, old=old):
                if data_link == "OBJECT":
                    slot.material = old
                slot.link = data_link

            rollback.append(restore)
            slot.link = "OBJECT"
            slot.material = mat
    else:
        if obj.data.users > 1 or obj.data.library:
            mesh = obj.data.copy()
            rollback.append(lambda: bpy.data.meshes.remove(mesh))
            _set(obj, "data", mesh, rollback)
        obj.data.materials.append(mat)
        rollback.append(lambda: obj.data.materials.pop(index=0))


def _apply_change(obj, change, unit, rollback):
    action = change["action"]
    if action == "MOVE":
        _set(obj, "location", obj.location + Vector(change["meters"]) / unit, rollback)
    elif action == "SCALE":
        _set(obj, "scale", tuple(value * factor for value, factor in zip(obj.scale, change["factors"])), rollback)
    elif action == "ROTATE":
        delta = Euler(tuple(radians(n) for n in change["degrees"]), "XYZ").to_quaternion()
        rotation = delta @ _rotation(obj)
        if obj.rotation_mode == "QUATERNION":
            _set(obj, "rotation_quaternion", rotation, rollback)
        elif obj.rotation_mode == "AXIS_ANGLE":
            axis, angle = rotation.to_axis_angle()
            _set(obj, "rotation_axis_angle", (angle, *axis), rollback)
        else:
            _set(obj, "rotation_euler", rotation.to_euler(obj.rotation_mode, obj.rotation_euler), rollback)
    elif action == "RENAME":
        _set(obj, "name", change["name"].strip(), rollback)
    elif action == "MATERIAL":
        _material(obj, change, rollback)
    elif action == "BEVEL":
        modifier = obj.modifiers.new(name="Bisel Lumora", type="BEVEL")
        rollback.append(lambda: obj.modifiers.remove(modifier))
        modifier.width = change["meters"] / unit
        modifier.segments = change["segments"]


class LUMORA_OT_apply_ai_edits(bpy.types.Operator):
    bl_idname = "lumora.apply_ai_edits"
    bl_label = "Aplicar edición de IA de Lumora"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        global _result
        if _pending is None:
            return {"CANCELLED"}
        objects, changes = _pending
        rollback = []
        try:
            for change in changes:
                _apply_change(objects[change["targetId"]], change, _unit(context), rollback)
        except Exception:
            _log.exception("Could not apply a Lumora selection edit")
            for restore in reversed(rollback):
                try:
                    restore()
                except Exception:
                    _log.exception("Could not restore part of the selection")
            return {"CANCELLED"}
        touched = {change["targetId"] for change in changes}
        _result = {"objects": len(touched), "changes": len(changes)}
        return {"FINISHED"}


def apply(message):
    global _capture, _pending, _result, _receipt
    snapshot, changes = message.get("snapshot"), message.get("operations")
    if _receipt is not None and (snapshot, changes) == _receipt[:2]:
        return _receipt[2]
    if _capture is None or snapshot != _capture[0]:
        raise LinkError("AI_SELECTION_CHANGED")
    context = bpy.context
    try:
        selected = _selection(context)
        context.view_layer.update()
    except LinkError:
        raise LinkError("AI_SELECTION_CHANGED") from None
    if _state(context, selected) != _capture[1]:
        raise LinkError("AI_SELECTION_CHANGED")
    objects = {_uid(obj): obj for obj in selected}
    _validate(changes, objects)
    _pending = (objects, changes)
    _result = None
    try:
        if "FINISHED" not in bpy.ops.lumora.apply_ai_edits() or _result is None:
            raise LinkError("AI_EDIT_FAILED")
        _receipt = (snapshot, changes, _result)
        _capture = None
        return _result
    finally:
        _pending = None


HANDLERS = {"captureEdits": capture, "applyEdits": apply}
