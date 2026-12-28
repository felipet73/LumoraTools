"""Propose another wall without discarding the original Revit anchors."""
import json
import math

import bpy
from bpy.props import BoolProperty, FloatProperty, StringProperty
from mathutils import Matrix, Vector

from . import revit_link as link, revit_relations as rel, revit_openings
from .connector_sync import SourceIndex, SyncError
from .link import LinkError


def walls(self, context, text):
    obj = context.active_object
    if obj:
        for wall in context.scene.objects:
            if (wall.get(link.DOCUMENT) == obj.get(link.DOCUMENT) and wall.get(rel.KEY)
                    and wall.get("ifc_class") in ("IfcWall", "IfcWallStandardCase") and wall.visible_get()):
                yield wall.name


def wall_axis(wall, scale):
    if not wall or not wall.get(rel.KEY) or not wall.visible_get():
        raise ValueError("Muestra ambos muros en la vista.")
    r = rel.export(wall, wall.matrix_world, scale)
    if (r["kind"] != "wall" or not r.get("wallUniqueId") or not r.get("normal")
            or r.get("orientation") != "straight" or not r.get("end") or not r["delta"]
            or Vector(r["delta"]).length > rel.TOL or not wall.get(link.REVISION)):
        raise ValueError("Vuelve a enviar ambos muros rectos desde Revit.")
    axis = Vector(r["end"]) - Vector(r["start"])
    if axis.length < rel.TOL or abs(axis.z) > rel.TOL:
        raise ValueError("Se requieren muros con eje horizontal.")
    return r, axis


def propose(context, obj, wall, distance):
    scale = context.scene.unit_settings.scale_length
    data = rel.read(obj)
    if not data or data["base"]["kind"] not in ("door", "window") or obj.library:
        raise ValueError("Activa una puerta o ventana vinculada.")
    r = rel.export(obj, obj.matrix_world, scale)
    if not r["delta"] or obj.delta_rotation_euler[:] != (0., 0., 0.) or any(obj.delta_location):
        raise ValueError("Actualiza la abertura desde Revit antes de cambiar el muro.")
    doc = obj.get(link.DOCUMENT)
    index = SourceIndex(context.scene.objects, doc, link.IDENTITY, link.DOCUMENT)
    host = index.resolve(r["hostId"])
    if (not doc or not host or not wall or host.get(link.DOCUMENT) != doc or wall.get(link.DOCUMENT) != doc
            or index.resolve(wall.get(link.IDENTITY)) != wall or index.resolve(obj[link.IDENTITY]) != obj):
        raise ValueError("Elige un muro del mismo documento.")
    base, _ = wall_axis(host, scale)
    target, axis = wall_axis(wall, scale)
    if (obj[link.IDENTITY] not in base["links"] or host.get(link.REVISION) != r.get("hostRevision")
            or not r.get("levelId") or base.get("levelId") != r["levelId"] or target.get("levelId") != r["levelId"]):
        raise ValueError("Comprueba la revisión y el nivel de los muros y la abertura.")
    start = Vector(r["start"])
    origin = Vector(data["origin"])
    if host == wall:
        data.pop("rehost", None)
        point, angle = start, 0.
    else:
        a, b = Vector(base["normal"]), Vector(target["normal"])
        angle = math.atan2(a.cross(b).z, a.dot(b))
        begin = Vector(target["start"])
        along = (start + Vector(r["delta"]) - begin).dot(axis.normalized()) if distance is None else distance
        if not 0 < along < axis.length:
            raise ValueError(f"Indica una distancia interior al muro de {axis.length:.3f} m.")
        point = begin + axis.normalized() * along
        point.z = start.z
        data["rehost"] = dict(id=wall[link.IDENTITY], uniqueId=target["wallUniqueId"],
                              revision=wall[link.REVISION], turn=angle)
    # Rotate around the insertion point, never around the first mesh vertex.
    obj.location = point / scale + Matrix.Rotation(angle, 3, 'Z') @ (origin - start / scale)
    obj.rotation_euler.z = angle
    obj[rel.KEY] = json.dumps(data, separators=(",", ":"))
    context.view_layer.update()
    revit_openings.update(context.scene, [obj])


class LUMORA_OT_revit_rehost(bpy.types.Operator):
    bl_idname = "lumora.revit_rehost"
    bl_label = "Cambiar muro anfitrión"
    bl_description = "Indica el nuevo muro para la puerta o ventana vinculada y revisa la posición del vano"
    bl_options = {"REGISTER", "UNDO"}
    target: StringProperty(name="Muro", search=walls, search_options={'SUGGESTION'})
    project: BoolProperty(name="Proyectar posición actual", default=True)
    distance: FloatProperty(name="Desde el inicio (m)", min=0, default=1, precision=4)
    restore: BoolProperty(default=False, options={"HIDDEN"})

    def invoke(self, context, event):
        if self.restore:
            return self.execute(context)
        self.target = next((o.name for o in context.selected_objects
                            if o != context.active_object and o.get("ifc_class") == "IfcWall"), "")
        return context.window_manager.invoke_props_dialog(self, width=370)

    def draw(self, context):
        self.layout.prop(self, "target")
        self.layout.prop(self, "project")
        if not self.project:
            self.layout.prop(self, "distance")
        self.layout.label(text="Revit recreará la instancia con otro ID.", icon="INFO")
        self.layout.label(text="Vista previa local en muros rectos compatibles.")

    def execute(self, context):
        obj = context.active_object
        if not obj or context.mode != "OBJECT":
            return {"CANCELLED"}
        try:
            target = context.scene.objects.get(self.target)
            if self.restore:
                target = SourceIndex(context.scene.objects, obj.get(link.DOCUMENT), link.IDENTITY,
                                     link.DOCUMENT).resolve(rel.read(obj)["base"]["hostId"])
            propose(context, obj, target, None if self.project else self.distance)
        except (LinkError, SyncError, ValueError, KeyError, TypeError) as exc:
            self.report({"WARNING"}, str(exc) if isinstance(exc, ValueError) else "Comprueba los vínculos de Revit.")
            return {"CANCELLED"}
        return {"FINISHED"}
