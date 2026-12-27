"""Apply validated edits and assemblies in the active Blender scene."""

import logging
import json
from math import cos, degrees, isfinite, radians, sin, tau
import re
from uuid import uuid4

import bpy
import bmesh
from mathutils import Euler, Quaternion, Vector

from .link import LinkError
from . import portrait
from .character import MOTIONS, PARENTS, animate, build_rig, face_point


MAX_OBJECTS = 41
MAX_CHANGES = 72
MAX_PARTS = 40
_log = logging.getLogger(__name__)
_capture = None
_pending = None
_result = None
_receipt = None


def _uid(block):
    return str(getattr(block, "session_uid", block.as_pointer()))


def _selection(context, allow_empty=False):
    if context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    objects = sorted(context.selected_objects, key=_uid)
    if not objects and not allow_empty:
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


def _placement(context):
    collection = context.view_layer.active_layer_collection.collection
    return _uid(collection), tuple(context.scene.cursor.location)


def _tools():
    """Expose only static operator help. Never accept an operator to execute."""
    from . import classes

    sections = {
        "structural_panel": "Estructuras",
        "frame_panel": "Estructuras → Pórtico",
        "municipal_panel": "Expediente municipal",
        "revit_review": "Comparar con Revit",
        "revit_host": "Comparar con Revit",
        "bim": "Datos BIM · IFC y GLB",
        "bim_ai": "Datos BIM · IFC y GLB",
        "member_ui": "Tekla y ETABS",
    }
    tools = []
    for cls in classes:
        if not issubclass(cls, bpy.types.Operator) or not cls.is_registered:
            continue
        if "INTERNAL" in getattr(cls, "bl_options", ()) or cls.bl_idname == "lumora.apply_ai_edits":
            continue
        module = cls.__module__.split(".")[-1]
        section = sections.get(module, "Lumora")
        if module in ("rebar_panel", "fem_panel", "resize_panel", "wall_panel"):
            section = "Estructuras → Hormigón armado"
        elif module.startswith("metal_"):
            section = "Estructuras → Estructuras metálicas"
        elif module.startswith("cad_"):
            section = "AutoCAD · MEP"
        tools.append(dict(section=section, label=cls.bl_label, tip=cls.__dict__.get("bl_description", "")))
    return tools


def capture(message):
    global _capture
    context = bpy.context
    objects = _selection(context, allow_empty=message.get("allowEmpty") is True)
    context.view_layer.update()
    token = uuid4().hex
    option = _rebar_option(context, objects)
    _capture = (token, _state(context, objects), _placement(context), option)
    return {
        "snapshot": token,
        "objects": [_describe(obj, _unit(context)) for obj in objects],
        "supportsCreation": True,
        "supportsNativeGuide": True,
        "supportsLoft": True,
        "supportsCharacter": True,
        "supportsMotion": True,
        "motionPresets": list(MOTIONS),
        "supportsPortrait": True,
        "rebar": option,
        "tools": _tools(),
    }


def _number(value, minimum, maximum):
    return type(value) in (int, float) and minimum <= value <= maximum and isfinite(value)


def _vector(value, minimum, maximum):
    return isinstance(value, list) and len(value) == 3 and all(_number(n, minimum, maximum) for n in value)


def _unlocked(values, locks, unchanged):
    return all(not lock or value == unchanged for value, lock in zip(values, locks))


def _name(value):
    return isinstance(value, str) and 1 <= len(value.strip()) <= 100 and value.isprintable()


def _material_properties(values):
    return (
        isinstance(values, dict) and values.keys() == {"color", "roughness", "metallic"}
        and isinstance(values["color"], str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", values["color"])
        and _number(values["roughness"], 0, 1) and _number(values["metallic"], 0, 1)
    )


def _validate(changes, objects):
    if not isinstance(changes, list) or len(changes) > MAX_CHANGES:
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
            ok = values.keys() == {"name"} and _name(values.get("name"))
        elif action == "MATERIAL":
            ok = obj.type == "MESH" and _material_properties(values)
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


def _valid_sections(rows):
    if not isinstance(rows, list) or not 2 <= len(rows) <= 20:
        return False
    previous = -1
    for row in rows:
        if not (isinstance(row, list) and len(row) == 5 and _number(row[0], 0, 1)
                and row[0] > previous and all(_number(n, 0.01, 1) for n in row[1:3])
                and all(_number(n, -1, 1) for n in row[3:])):
            return False
        previous = row[0]
    return rows[0][0] == 0 and previous == 1


def _validate_assemblies(assemblies, objects):
    if not isinstance(assemblies, list) or len(assemblies) > 4:
        raise LinkError("AI_INVALID_EDITS")
    total = 0
    has_portrait = False
    for group in assemblies:
        fields = {"name", "offset", "parts"}
        if not isinstance(group, dict) or not fields <= group.keys() <= fields | {"anchorId", "rig", "motion"}:
            raise LinkError("AI_INVALID_EDITS")
        if "anchorId" in group and (not isinstance(group["anchorId"], str) or group["anchorId"] not in objects):
            raise LinkError("AI_INVALID_EDITS")
        parts = group["parts"]
        if not (_name(group["name"]) and _vector(group["offset"], -1000, 1000)
                and isinstance(parts, list) and 1 <= len(parts) <= MAX_PARTS):
            raise LinkError("AI_INVALID_EDITS")
        rig = group.get("rig", False)
        if "motion" in group and (not rig or not isinstance(group["motion"], str) or group["motion"] not in MOTIONS):
            raise LinkError("AI_INVALID_EDITS")
        if type(rig) is not bool or (rig and len(assemblies) != 1):
            raise LinkError("AI_INVALID_EDITS")
        roles = set()
        total += len(parts)
        if total > MAX_PARTS:
            raise LinkError("AI_INVALID_EDITS")
        for part in parts:
            fields = {"name", "shape", "position", "size", "rotation"}
            if not isinstance(part, dict) or not fields <= part.keys() <= fields | {"material", "bevel", "sections", "bone", "face", "portrait"}:
                raise LinkError("AI_INVALID_EDITS")
            if rig:
                if not isinstance(part.get("bone"), str) or part["bone"] not in PARENTS:
                    raise LinkError("AI_INVALID_EDITS")
                roles.add(part["bone"])
            elif "bone" in part:
                raise LinkError("AI_INVALID_EDITS")
            if "portrait" in part:
                if has_portrait or part["shape"] != "SPHERE" or (rig and part["bone"] != "head"):
                    raise LinkError("AI_INVALID_EDITS")
                portrait.validate(part["portrait"])
                has_portrait = True
            if "face" in part:
                features = part["face"]
                if not (part["shape"] == "LOFT" and isinstance(features, list) and len(features) == 4
                        and all(_number(v, low, high) for v, (low, high) in zip(features,
                            ((0.03, 0.22), (0.12, 0.3), (0.45, 1), (0.14, 0.26))))):
                    raise LinkError("AI_INVALID_EDITS")
            if not (_name(part["name"]) and part["shape"] in ("BOX", "CYLINDER", "CONE", "SPHERE", "TORUS", "LOFT")
                    and _vector(part["position"], -100, 100) and _vector(part["size"], 0.001, 100)
                    and _vector(part["rotation"], -360, 360)):
                raise LinkError("AI_INVALID_EDITS")
            if part["shape"] == "LOFT":
                if not _valid_sections(part.get("sections")):
                    raise LinkError("AI_INVALID_EDITS")
            elif "sections" in part:
                raise LinkError("AI_INVALID_EDITS")
            if "material" in part and not _material_properties(part["material"]):
                raise LinkError("AI_INVALID_EDITS")
            if "bevel" in part and (part["shape"] != "BOX"
                    or not _number(part["bevel"], 0.001, min(1, min(part["size"]) / 2))):
                raise LinkError("AI_INVALID_EDITS")

        if rig and roles != set(PARENTS):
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


def _torus(mesh, size):
    rings = 40
    sides = 16
    vertices = []
    faces = []
    for i in range(rings):
        around = tau * i / rings
        for j in range(sides):
            cross = tau * j / sides
            radius = 0.36 + 0.14 * cos(cross)
            vertices.append((size.x * radius * cos(around), size.y * radius * sin(around),
                             size.z * 0.5 * sin(cross)))
            a = i * sides
            b = ((i + 1) % rings) * sides
            k = (j + 1) % sides
            faces.append((a + j, b + j, b + k, a + k))
    mesh.from_pydata(vertices, [], faces)
    mesh.update()


def _loft(mesh, size, rows, features):
    # Normalize the entire envelope so even curved parts match the requested dimensions.
    steps = 96 if features else 32
    if features:
        rings = []
        for a, b in zip(rows, rows[1:]):
            count = max(1, round((b[0] - a[0]) * 112))
            rings.extend([[v + (w - v) * i / count for v, w in zip(a, b)] for i in range(count)])
        rows = rings + [rows[-1]]
    points = [(x + w * cos(i * tau / steps) / 2, y + d * sin(i * tau / steps) / 2, z)
              for z, w, d, x, y in rows for i in range(steps)]
    if features:
        points = [face_point(*point, features) for point in points]
    bounds = [(min(axis), max(axis)) for axis in zip(*points)]
    vertices = [tuple(((v - low) / (high - low) - 0.5) * length
                      for v, (low, high), length in zip(point, bounds, size)) for point in points]
    faces = []
    for start in range(0, len(vertices) - steps, steps):
        for i in range(steps):
            a, b = start + i, start + (i + 1) % steps
            faces.append((a, b, b + steps, a + steps))
    faces.append(tuple(reversed(range(steps))))
    faces.append(tuple(range(len(vertices) - steps, len(vertices))))
    mesh.from_pydata(vertices, [], faces)
    mesh.update()


def _primitive(mesh, shape, size, sections=None, features=None):
    if shape == "LOFT":
        _loft(mesh, size, sections, features)
    elif shape == "TORUS":
        _torus(mesh, size)
    else:
        bm = bmesh.new()
        try:
            if shape == "BOX":
                bmesh.ops.create_cube(bm, size=1)
            elif shape == "SPHERE":
                bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.5)
            else:
                bmesh.ops.create_cone(
                    bm, cap_ends=True, segments=32, radius1=0.5,
                    radius2=0 if shape == "CONE" else 0.5, depth=1,
                )
            for vert in bm.verts:
                vert.co = tuple(co * span for co, span in zip(vert.co, size))
            bm.to_mesh(mesh)
        finally:
            bm.free()
    for face in mesh.polygons:
        face.use_smooth = shape in ("SPHERE", "TORUS") or (
            shape in ("CYLINDER", "CONE", "LOFT") and len(face.vertices) < 32
        )


def _new_object(collection, name, data, rollback):
    obj = bpy.data.objects.new(name.strip(), data)
    rollback.append(lambda: bpy.data.objects.remove(obj, do_unlink=True))
    collection.objects.link(obj)
    return obj


def _insert_assemblies(context, assemblies, objects, unit, rollback):
    collection = context.view_layer.active_layer_collection.collection
    inserted = []
    roots = []
    for group in assemblies:
        anchor = objects.get(group.get("anchorId"))
        origin = anchor.matrix_world.translation if anchor else context.scene.cursor.location
        armature = None
        bindings = []
        if group.get("rig"):
            armature = bpy.data.armatures.new(group["name"])
            rollback.append(lambda data=armature: bpy.data.armatures.remove(data))
        root = _new_object(collection, group["name"], armature, rollback)
        root["lumora_generated"] = True
        root.location = origin + Vector(group["offset"]) / unit
        root.empty_display_size = 0.1 / unit
        roots.append(root)
        inserted.append(root)
        for part in group["parts"]:
            mesh = bpy.data.meshes.new(part["name"].strip())
            rollback.append(lambda mesh=mesh: bpy.data.meshes.remove(mesh))
            size = Vector(part["size"]) / unit
            if "portrait" in part:
                portrait.make_mesh(mesh, part["portrait"], size)
            else:
                _primitive(mesh, part["shape"], size, part.get("sections"), part.get("face"))
            obj = _new_object(collection, part["name"], mesh, rollback)
            obj.parent = root
            obj.location = Vector(part["position"]) / unit
            obj.rotation_euler = tuple(radians(angle) for angle in part["rotation"])
            if armature:
                bindings.append((part["bone"], obj))
            if "portrait" in part:
                _material(obj, {"color": "#ffffff", "metallic": 0, "roughness": .62}, rollback)
                portrait.finish(obj, part["portrait"], size, rollback)
            elif "material" in part:
                _material(obj, part["material"], rollback)
            if "bevel" in part:
                _apply_change(obj, {"action": "BEVEL", "meters": part["bevel"], "segments": 3}, unit, rollback)
            inserted.append(obj)
        if armature:
            context.view_layer.update()
            build_rig(context, root, bindings)
            if group.get("motion"):
                animate(context, root, bindings, group["motion"])
    context.view_layer.update()
    previous = list(context.selected_objects)
    active = context.view_layer.objects.active

    def restore_selection():
        for obj in inserted:
            obj.select_set(False)
        for obj in previous:
            obj.select_set(True)
        context.view_layer.objects.active = active

    rollback.append(restore_selection)
    for obj in previous:
        obj.select_set(False)
    for obj in inserted:
        obj.select_set(True)
    context.view_layer.objects.active = roots[0]
    return len(inserted) - len(roots)


class LUMORA_OT_apply_ai_edits(bpy.types.Operator):
    bl_idname = "lumora.apply_ai_edits"
    bl_label = "Aplicar edición de IA de Lumora"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        global _result
        if _pending is None:
            return {"CANCELLED"}
        objects, changes, assemblies = _pending
        rollback = []
        try:
            for change in changes:
                _apply_change(objects[change["targetId"]], change, _unit(context), rollback)
            if assemblies:
                context.view_layer.update()
                created = _insert_assemblies(context, assemblies, objects, _unit(context), rollback)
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
        if assemblies:
            _result.update(assemblies=len(assemblies), parts=created)
        return {"FINISHED"}


def check_plan(context, state, placement, changes, assemblies):
    try:
        selected = _selection(context, allow_empty=True)
        context.view_layer.update()
    except LinkError:
        raise LinkError("AI_SELECTION_CHANGED") from None
    if _state(context, selected) != state:
        raise LinkError("AI_SELECTION_CHANGED")
    objects = {_uid(obj): obj for obj in selected}
    _validate(changes, objects)
    _validate_assemblies(assemblies, objects)
    if not changes and not assemblies:
        raise LinkError("AI_INVALID_EDITS")
    if assemblies:
        if _placement(context) != placement:
            raise LinkError("AI_SELECTION_CHANGED")
        collection = context.view_layer.active_layer_collection.collection
        if collection.library or not getattr(collection, "is_editable", True):
            raise LinkError("AI_CREATE_READ_ONLY")
    return objects


def execute_plan(objects, changes, assemblies):
    global _pending, _result
    _pending = (objects, changes, assemblies)
    _result = None
    try:
        if "FINISHED" not in bpy.ops.lumora.apply_ai_edits() or _result is None:
            raise LinkError("AI_EDIT_FAILED")
        return _result
    finally:
        _pending = None


def apply(message):
    global _capture, _receipt
    snapshot, changes, assemblies = message.get("snapshot"), message.get("operations"), message.get("assemblies", [])
    if _receipt is not None and (snapshot, changes, assemblies) == _receipt[:3]:
        return _receipt[3]
    if _capture is None or snapshot != _capture[0]:
        raise LinkError("AI_SELECTION_CHANGED")
    objects = check_plan(bpy.context, _capture[1], _capture[2], changes, assemblies)
    result = execute_plan(objects, changes, assemblies)
    _receipt = (snapshot, changes, assemblies, result)
    _capture = None
    return result


def _rebar_option(ctx, objects):
    from . import rebar_panel as ui

    if len(objects) != 1 or objects[0] != ctx.active_object or objects[0].type != "MESH":
        return None
    obj = objects[0]
    try:
        part, _ = ui.recognize(obj, ctx)
        kind = part["kind"]
        if kind not in ("IfcBeam", "IfcColumn"):
            return None
        names = ["cover", "tie", "offset", "start_n", "start_pitch", "pitch", "end_n", "end_pitch"]
        names += ["faces", "side", "vertical_d"] if kind == "IfcColumn" else ["top", "top_d", "bottom", "bottom_d"]
        spec = ui.proposal(ctx.scene.lumora_steel)
        if ui.KEY in obj:
            spec.update(json.loads(obj[ui.KEY]))
        return {"kind": kind, "inferred": bool(part.get("inferred")),
                "size": [round(1000 * (b - a), 2) for a, b in zip(part["lo"], part["hi"])],
                "values": {k: spec[k] for k in names},
                "fields": {k: [*ui.FIELDS[k], ui.TIPS[k]] for k in names}}
    except (ValueError, KeyError, TypeError, RuntimeError):
        return None


def preview_rebar(message):
    """Only prepare the draft. Applying steel always needs a native confirmation."""
    global _capture
    from . import rebar_panel as ui, rebar_preview

    ctx = bpy.context
    if _capture is None or message.get("snapshot") != _capture[0] or not _capture[3]:
        raise LinkError("AI_SELECTION_CHANGED")
    objects = _selection(ctx)
    ctx.view_layer.update()
    if _state(ctx, objects) != _capture[1] or _rebar_option(ctx, objects) != _capture[3]:
        raise LinkError("AI_SELECTION_CHANGED")
    values = message.get("values")
    if not isinstance(values, dict) or values.keys() != _capture[3]["values"].keys() or any(
        type(v) is not int or not ui.FIELDS[k][1] <= v <= ui.FIELDS[k][2] for k, v in values.items()
    ):
        raise LinkError("AI_INVALID_EDITS")
    obj = objects[0]
    opts = ctx.scene.lumora_steel
    spec = ui.proposal(opts)
    if ui.KEY in obj:
        spec.update(json.loads(obj[ui.KEY]))
    spec.update(values)
    try:
        part, _ = ui.recognize(obj, ctx)
        draft = ui.steel.layout(part, spec)
        if ui.count(draft) > 30000:
            raise ValueError("Divide el lote en menos de 30 000 barras")
    except ValueError as exc:
        return {"issue": str(exc)}
    ui.set_options(opts, spec)
    ctx.scene.lumora_struct_view = "REBAR"
    rebar_preview.start(ctx, obj)
    _capture = (*_capture[:3], _rebar_option(ctx, objects))
    return {"bars": ui.count(draft), "ties": len(draft["stations"])}


HANDLERS = {"captureEdits": capture, "applyEdits": apply, "previewRebar": preview_rebar}
