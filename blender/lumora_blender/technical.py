"""Editable Blender families from reviewed Lumora technical specifications."""

import json

import bpy
import bmesh
from mathutils import Matrix, Vector

from . import bim, ifc_builder, ifc_technical as data
from .link import LinkError


def _active():
    obj = bpy.context.active_object
    if not obj or obj.type != "MESH" or not obj.select_get() or obj.library or obj.mode != "OBJECT":
        raise LinkError("NOTHING_SELECTED")
    return obj


def _id(obj):
    return str(getattr(obj, "session_uid", obj.as_pointer()))


def read(message):
    obj = _active() if message.get("active") else None
    sheet = stored(obj) if obj else None
    water = (
        {
            k: v
            for k, v in bim.properties(obj).items()
            if k.startswith(("LM.Guard.", "CAD.Hydraulic.", "CAD.Water."))
        }
        if obj
        else {}
    )
    tags = (
        {k[8:]: v for k, v in bim.properties(obj).items() if k.startswith("CAD.IFC.") and isinstance(v, str)}
        if obj
        else {}
    )
    from . import structural_panel
    return dict(
        structure=structural_panel.properties(obj) if obj else {},
        manufacturer=tags,
        target=_id(obj) if obj else "",
        name=obj.name if obj else "",
        sheet=sheet,
        water=water,
        category=bim.current(obj)[0] if obj else "",
        classes=sorted(ifc_builder.IFC_CLASSES),
    )


def stored(obj):
    if data.KEY not in obj:
        return None
    try:
        return data.validate(json.loads(obj[data.KEY]), ifc_builder.IFC_CLASSES)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return None


def _mesh(ctx, sheet):
    scale = ctx.scene.unit_settings.scale_length
    bm = bmesh.new()
    try:
        for part in sheet["parts"]:
            m = Matrix.Translation(Vector(part["center"]) / scale) @ Matrix.Diagonal(
                [v / (2 * scale) for v in part["size"]] + [1.0]
            )
            if part["shape"] == "BOX":
                bmesh.ops.create_cube(bm, size=2, matrix=m)
            elif part["shape"] == "SPHERE":
                bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1, matrix=m)
            else:
                bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=1, radius2=1, depth=2, matrix=m)
        name = sheet["spec"]["title"]
        mesh = bpy.data.meshes.new(name)
        try:
            bm.to_mesh(mesh)
            mesh.update()
            obj = bpy.data.objects.new(name, mesh)
            ctx.collection.objects.link(obj)
        except Exception:
            bpy.data.meshes.remove(mesh, do_unlink=True)
            raise
    finally:
        bm.free()
    obj.location = ctx.scene.cursor.location
    obj["ifc_class"] = sheet["category"]
    for old in ctx.selected_objects:
        old.select_set(False)
    obj.select_set(True)
    ctx.view_layer.objects.active = obj
    return obj


class LUMORA_OT_technical_apply(bpy.types.Operator):
    bl_idname = "lumora.technical_apply"
    bl_label = "Aplicar ficha técnica Lumora"
    bl_description = "Incorpora a la pieza los campos de la ficha técnica revisada"
    bl_options = {"UNDO"}
    payload: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    target: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, ctx):
        sheet = data.validate(json.loads(self.payload), ifc_builder.IFC_CLASSES)
        if self.target:
            obj = _active()
            if _id(obj) != self.target or bim.current(obj)[0] != sheet["category"]:
                return {"CANCELLED"}
        elif sheet["parts"] and ctx.mode == "OBJECT":
            obj = _mesh(ctx, sheet)
        else:
            return {"CANCELLED"}
        obj[data.KEY] = self.payload
        return {"FINISHED"}


def apply(message):
    try:
        sheet = data.validate(message["sheet"], ifc_builder.IFC_CLASSES)
        target = message["target"]
        if not isinstance(target, str) or (not target and (not sheet["parts"] or sheet["results"])):
            raise ValueError()
        if target and _id(_active()) != target:
            raise LinkError("TECHNICAL_STALE")
        payload = json.dumps(sheet, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        raise LinkError("TECHNICAL_INVALID") from exc
    if bpy.ops.lumora.technical_apply(payload=payload, target=target) != {"FINISHED"}:
        raise LinkError("TECHNICAL_STALE")
    return read({"active": True})


HANDLERS = {"technicalRead": read, "technicalApply": apply}
