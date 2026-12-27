"""Local BIM attributes. Edits belong to objects, even when meshes are shared."""
import json
import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import ifc_builder

_KEY = "_lumora_bim"
_CLASSES = [
    ("KEEP", "Sin cambios", "Conservar la clase de cada objeto"),
    ("RESET", "Restablecer", "Volver a la clase de origen o a la deducida por nombre"),
] + [(name, name, "") for name in sorted(ifc_builder.IFC_CLASSES)]


def _scalar(value):
    return isinstance(value, (str, int, float)) and (not isinstance(value, float) or math.isfinite(value))


def edits(obj):
    raw = obj.get(_KEY)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    result = {}
    if isinstance(data.get("class"), str) and data["class"] in ifc_builder.IFC_CLASSES:
        result["class"] = data["class"]
    if isinstance(data.get("level"), str) and data["level"].strip():
        result["level"] = data["level"].strip()[:255]
    if isinstance(data.get("definitions"), dict) and data["definitions"]:
        result["definitions"] = data["definitions"]
    if isinstance(data.get("props"), dict):
        result["props"] = {k: v for k, v in data["props"].items() if k and _scalar(v)}
    return result


def assign_host_class(obj, category):
    """Persist a confirmed geometric suggestion only in Lumora's BIM override."""
    if category not in {"IfcColumn", "IfcBeam", "IfcSlab"} or current(obj)[0] != "IfcBuildingElementProxy":
        raise ValueError("Revisa la clase actual del anfitrión")
    data = json.loads(obj.get(_KEY, "{}"))
    if not isinstance(data, dict):
        raise ValueError("Revisa los datos BIM del anfitrión")
    data["class"] = category
    obj[_KEY] = json.dumps(data, ensure_ascii=False, allow_nan=False)


def metadata(obj, entity=None, *, fallback=True):
    def text(*keys):
        for key in keys:
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()

    override = edits(obj)
    category = text("ifc_class", "lumoraClass", "IfcClass", "IFCClass", "Class", "Clase")
    level = text("ifc_storey", "lumoraLevel", "IfcBuildingStorey", "Level", "Nivel", "Storey", "level")
    if entity is not None:
        category = entity.is_a()
        try:
            from ifcopenshell.util.element import get_container
            storey = get_container(entity, ifc_class="IfcBuildingStorey")
            if storey and storey.Name:
                level = storey.Name
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            pass
    if fallback and not level and obj.users_collection:
        collection = obj.users_collection[0]
        if collection != bpy.context.scene.collection:
            level = collection.name
    return (override.get("class") or category or ifc_builder.classify(obj.name),
            override.get("level") or level or ("Nivel 0" if fallback else None))


def properties(obj):
    props = {}
    for key in obj.keys():
        if key.startswith("_") or key in ("ifc_class", "ifc_storey", "cycles", "lumoraLevel", "lumoraClass", "lumoraInteraction", "lumoraStops"):
            continue
        value = obj[key]
        if _scalar(value):
            props[key] = value
    props.update(edits(obj).get("props", {}))
    return props


def restore_scene_properties(obj):
    """Rehydrate editable property values emitted by scene._with_bim_metadata."""
    prefix = "Lumora_Propiedades."
    values = {k[len(prefix):]: obj[k] for k in obj.keys()
              if k.startswith(prefix) and len(k) > len(prefix) and _scalar(obj[k])}
    if values:
        obj[_KEY] = json.dumps({"props": values}, ensure_ascii=False, allow_nan=False)
        for name in values:
            del obj[prefix + name]


def _levels(self, context, edit_text):
    from .scene import _bonsai_file
    _, source = _bonsai_file()
    levels = {metadata(obj)[1] for obj in context.scene.objects if obj.type == "MESH"}
    if source is not None:
        levels.update(s.Name for s in source.by_type("IfcBuildingStorey") if s.Name)
    return sorted(levels)


def _targets(context):
    return [o for o in context.selected_objects if o.type == "MESH"]


class _Edit:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return context.mode == "OBJECT" and obj is not None and obj.type == "MESH" and obj.select_get()

    def draw_scope(self, context):
        count = len(_targets(context))
        if count > 1:
            self.layout.prop(self, "batch", text=f"Aplicar a las {count} mallas seleccionadas")
        if not self.batch or count == 1:
            self.layout.label(text=context.active_object.name, icon="OBJECT_DATA")

    def execute(self, context):
        targets = _targets(context) if self.batch else [context.active_object]
        if any(not getattr(obj, "is_editable", True) or obj.library for obj in targets):
            self.report({"ERROR"}, "La selección contiene objetos de solo lectura.")
            return {"CANCELLED"}
        pending = []
        try:
            for obj in targets:
                data = edits(obj)
                self.change(data)
                pending.append((obj, json.dumps(data, ensure_ascii=False, allow_nan=False) if data else None))
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        for obj, value in pending:
            if value:
                obj[_KEY] = value
            elif _KEY in obj:
                del obj[_KEY]
        self.report({"INFO"}, f"Datos BIM actualizados en {len(targets)} objeto(s)")
        return {"FINISHED"}


class LUMORA_OT_classify(_Edit, bpy.types.Operator):
    bl_idname = "lumora.classify"
    bl_label = "Asignar clase y nivel"
    bl_description = "Preparar la clasificación para IFC y GLB sin mover las mallas"

    batch: BoolProperty(default=False, options={"SKIP_SAVE"})
    category: EnumProperty(name="Clase IFC", items=_CLASSES, options={"SKIP_SAVE"})
    level_mode: EnumProperty(name="Nivel", items=[
        ("KEEP", "Sin cambios", "Conservar el nivel de cada objeto"),
        ("SET", "Asignar nivel", "Elegir uno existente o escribir uno nuevo"),
        ("RESET", "Restablecer", "Volver al nivel de origen o a la colección"),
    ], options={"SKIP_SAVE"})
    level: StringProperty(name="Nombre", search=_levels, maxlen=255, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        self.level = current(context.active_object)[1]
        return context.window_manager.invoke_props_dialog(self, width=370)

    def draw(self, context):
        self.draw_scope(context)
        self.layout.prop(self, "category")
        self.layout.prop(self, "level_mode")
        if self.level_mode == "SET":
            self.layout.prop(self, "level")
            self.layout.label(text="Elige un nivel o escribe uno nuevo.")

    def change(self, data):
        if self.category == "RESET":
            data.pop("class", None)
        elif self.category != "KEEP":
            data["class"] = self.category
        if self.level_mode == "RESET":
            data.pop("level", None)
        elif self.level_mode == "SET":
            if not self.level.strip():
                raise ValueError("Escribe el nombre del nivel.")
            data["level"] = self.level.strip()


class LUMORA_OT_property(_Edit, bpy.types.Operator):
    bl_idname = "lumora.bim_property"
    bl_label = "Propiedad BIM"
    bl_description = "Guardar un valor en Lumora_Propiedades para IFC y GLB"

    batch: BoolProperty(default=False, options={"SKIP_SAVE"})
    key: StringProperty(name="Nombre", maxlen=120, options={"SKIP_SAVE"})
    remove: BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    kind: EnumProperty(name="Tipo", items=[
        ("TEXT", "Texto", ""), ("INT", "Entero", ""), ("REAL", "Decimal", ""), ("BOOL", "Sí / No", ""),
    ], options={"SKIP_SAVE"})
    text: StringProperty(name="Valor", maxlen=255, options={"SKIP_SAVE"})
    integer: IntProperty(name="Valor", options={"SKIP_SAVE"})
    number: FloatProperty(name="Valor", precision=5, options={"SKIP_SAVE"})
    flag: BoolProperty(name="Valor", options={"SKIP_SAVE"})

    def invoke(self, context, event):
        value = properties(context.active_object).get(self.key)
        if value is not None:
            if isinstance(value, bool):
                self.kind, self.flag = "BOOL", value
            elif isinstance(value, int):
                self.kind, self.integer = "INT", value
            elif isinstance(value, float):
                self.kind, self.number = "REAL", value
            else:
                self.kind, self.text = "TEXT", value
        return context.window_manager.invoke_props_dialog(self, width=370)

    def draw(self, context):
        self.draw_scope(context)
        if self.remove:
            self.layout.label(text="Quitar el valor de Lumora para " + self.key + "?", icon="TRASH")
            return
        self.layout.prop(self, "key")
        if self.key.strip() in properties(context.active_object):
            self.layout.label(text="Se sustituirá el valor para exportar.", icon="INFO")
        self.layout.prop(self, "kind")
        self.layout.prop(self, {"TEXT": "text", "INT": "integer", "REAL": "number", "BOOL": "flag"}[self.kind])

    def change(self, data):
        key = self.key.strip()
        if not key or key.startswith(("_", "lumora_")) or key in {"id", "ifc_class", "ifc_storey", "lumoraClass", "lumoraLevel"}:
            raise ValueError("Usa un nombre de propiedad válido y no reservado.")
        values = data.setdefault("props", {})
        if data.get("definitions", {}).get(key, {}).get("scope") == "type":
            raise ValueError("Edita el tipo completo desde Modelos BIM.")
        if self.remove:
            values.pop(key, None)
            data.get("definitions", {}).pop(key, None)
            if not values:
                data.pop("props")
        else:
            spec = data.get("definitions", {}).get(key)
            if spec and spec["kind"] != {"TEXT":"text","INT":"integer","REAL":"number","BOOL":"boolean"}[self.kind]:
                raise ValueError("Conserva el tipo de dato del parámetro.")
            values[key] = {"TEXT": self.text, "INT": self.integer, "REAL": self.number, "BOOL": self.flag}[self.kind]


def current(obj):
    from .scene import _bonsai_file
    tool, _ = _bonsai_file()
    return metadata(obj, linked_entity(obj, tool))


def linked_entity(obj, tool):
    try:
        return tool.Ifc.get_entity(obj) if tool else None
    except (AttributeError, RuntimeError, KeyError):
        return None


_INTERACTIONS = [
    ("auto", "Automático", "Usar la clase BIM y el nombre del elemento"),
    ("fixed", "Fijo", "Desactivar la interacción automática"),
    ("hinge-left", "Puerta · bisagra izquierda", ""),
    ("hinge-right", "Puerta · bisagra derecha", ""),
    ("slide-left", "Puerta · corredera izquierda", ""),
    ("slide-right", "Puerta · corredera derecha", ""),
    ("lift", "Ascensor · cabina", "Incluye la plataforma y sus hijos"),
    ("stairs", "Escalera", "Recorrer la geometría de los peldaños"),
]


def lift_stops(text):
    values = sorted({float(v.strip()) for v in text.split(",")})
    if (not 2 <= len(values) <= 128 or 0 not in values
            or any(not math.isfinite(v) or abs(v) > 10000 for v in values)):
        raise ValueError
    return ",".join(str(value) for value in values)


class LUMORA_OT_interaction(bpy.types.Operator):
    bl_idname = "lumora.bim_interaction"
    bl_label = "Interacción en Modelos BIM"
    bl_description = "Configura el comportamiento de la pieza seleccionada durante el recorrido del modelo"
    bl_options = {"REGISTER", "UNDO"}

    kind: EnumProperty(name="Recorrido", items=_INTERACTIONS, options={"SKIP_SAVE"})
    stops: StringProperty(name="Paradas (m)", default="0,3,6", options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (context.mode == "OBJECT" and obj is not None and obj.select_get()
                and obj.type in ("MESH", "EMPTY") and obj.is_editable and not obj.library)

    def invoke(self, context, event):
        obj = context.active_object
        kind = obj.get("lumoraInteraction")
        self.kind = kind if kind in {item[0] for item in _INTERACTIONS} else "auto"
        self.stops = str(obj.get("lumoraStops", "0,3,6"))
        return context.window_manager.invoke_props_dialog(self, width=390)

    def draw(self, context):
        self.layout.label(text=context.active_object.name, icon="OBJECT_DATA")
        self.layout.prop(self, "kind")
        if self.kind == "lift":
            self.layout.prop(self, "stops")
            self.layout.label(text="Alturas desde la cabina. Ejemplo -3, 0, 3.5, 7")
        elif self.kind.startswith(("slide", "hinge")):
            self.layout.label(text="Selecciona solo la hoja cerrada, sin el marco.")

    def execute(self, context):
        obj = context.active_object
        if self.kind == "lift":
            try:
                obj["lumoraStops"] = lift_stops(self.stops)
            except ValueError:
                self.report({"ERROR"}, "Incluye el 0 y otra altura en metros. Separa las alturas con comas.")
                return {"CANCELLED"}
        elif "lumoraStops" in obj:
            del obj["lumoraStops"]
        if self.kind == "auto":
            if "lumoraInteraction" in obj:
                del obj["lumoraInteraction"]
        else:
            obj["lumoraInteraction"] = self.kind
        return {"FINISHED"}


class LUMORA_PT_bim(bpy.types.Panel):
    bl_label = "Datos BIM · IFC y GLB"
    bl_idname = "LUMORA_PT_bim"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Lumora"
    bl_parent_id = "LUMORA_PT_panel"

    def draw(self, context):
        layout = self.layout
        layout.operator("lumora.open_ai", text="Clasificar con IA", icon="MODIFIER").classify = True
        if bpy.ops.lumora.restore_bim_view.poll():
            layout.operator("lumora.restore_bim_view", icon="HIDE_OFF")
        layout.operator("lumora.bim_interaction", icon="TRACKING")
        if not LUMORA_OT_classify.poll(context):
            layout.label(text="Selecciona una malla en modo Objeto.", icon="INFO")
            return
        obj = context.active_object
        category, level = current(obj)
        layout.label(text=obj.name, icon="MESH_DATA")
        box = layout.box()
        box.label(text=category, icon="OUTLINER_OB_GROUP_INSTANCE")
        box.label(text=level, icon="COLLECTION_NEW")
        box.operator("lumora.classify", icon="GREASEPENCIL")
        layout.operator("lumora.bim_property", text="Añadir propiedad", icon="ADD")
        custom = edits(obj).get("props", {})
        for key, value in properties(obj).items():
            if key.startswith("lumora_") or key == "id":
                continue
            row = layout.row(align=True)
            spec = edits(obj).get("definitions", {}).get(key, {})
            unit = spec.get("unit","")
            prefix = "Tipo · " if spec.get("scope")=="type" else ""
            if prefix:
                row.label(text=f"{prefix}{key} · {value} {unit}", icon="LINKED")
                continue
            row.operator("lumora.bim_property", text=f"{prefix}{key} · {value} {unit}", icon="GREASEPENCIL").key = key
            if key in custom:
                remove = row.operator("lumora.bim_property", text="", icon="X")
                remove.key, remove.remove = key, True
