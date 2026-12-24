"""Blender controls and live reports for linked water and sanitary pipework."""

from collections import defaultdict
import json
import math

import bpy

from . import bim, cad_clearance, cad_live_geometry, cad_hydraulics, cad_mep

CONFIG = "_lumora_cad_water"
PREFIX = "CAD.Hydraulic."
FIELDS = {
    "flow": "FlowLps",
    "velocity": "SpeedMs",
    "bar": "MinBar",
    "loss": "LossM",
    "grade": "SlopePct",
    "fill": "FillPct",
    "capacity": "CapacityLps",
}
MESSAGES = {
    "missing": "Indica los datos de todas las tuberías",
    "mixed": "Se mezclaron presión y gravedad",
    "input": "Revisa diámetro interior, rugosidad y K",
    "geometry": "Geometría de tubería incompatible",
    "source": "Define una alimentación o descarga por red",
    "boundary": "Condiciones de extremo incompatibles",
    "ports": "Revisa los puertos de los accesorios",
    "open": "Faltan condiciones en extremos libres",
    "flow": "Falta caudal de diseño",
    "loop": "Malla no admitida para este cálculo",
    "convergence": "El cálculo no convergió",
    "pressure": "Presión insuficiente",
    "transition": "Reynolds en transición",
    "capacity": "Se supera la capacidad al llenado indicado",
    "fast": "Velocidad alta",
    "slow": "Velocidad baja",
    "grade": "Pendiente insuficiente",
    "uphill": "Tramo horizontal o en contrapendiente",
    "vertical": "Bajante fuera del cálculo de Manning",
    "noFlow": "Tramo sin caudal",
    "unresolved": "Genera los codos para incluir sus pérdidas",
}


def evaluate(items, links, refs, scale):
    from .cad_live import _set

    groups, pairs = defaultdict(dict), defaultdict(list)
    for item in items:
        uid = item["id"]
        if cad_mep.DOMAINS.get(item["category"]) != "PIPE":
            continue
        key = item["network"] or uid
        groups[key][uid] = item
    for link in links:
        pairs[link[0]].append(link)
    for members in groups.values():
        if not any(CONFIG in refs[uid][0] for uid in members):
            continue
        try:
            for uid, item in members.items():
                obj = refs[uid][0]
                if item["category"] == "IfcPipeSegment":
                    if item["kind"] != "path":
                        raise ValueError("geometry")
                    item["widthMm"] = cad_clearance.profile(obj, scale)[0] * 1000
                    item["water"] = json.loads(obj[CONFIG]) if CONFIG in obj else None
                else:
                    item["k"] = obj.get("CAD.MEP.K")
            results = cad_hydraulics.solve(members, [l for uid in members for l in pairs[uid]])
        except (KeyError, TypeError, ValueError, IndexError, ArithmeticError) as exc:
            code = str(exc) if str(exc) in MESSAGES else "input"
            results = {uid: dict(issues=[code]) for uid in members}
        for uid, row in results.items():
            item = members[uid]
            if "flow" in row and item.get("water") and item["water"]["mode"] == "PRESSURE":
                p = item["points"]
                if any(
                    math.dist(a, b) + math.dist(b, c) - math.dist(a, c) > 1e-5
                    for a, b, c in zip(p, p[1:], p[2:])
                ):
                    row["issues"].append("unresolved")
            item["validation"] = row
    # Clear stale values if a pipe is detached, reclassified or manually edited.
    lookup = {i["id"]: i for i in items}
    for uid, (obj, data) in refs.items():
        if cad_mep.DOMAINS.get(data["category"]) != "PIPE":
            continue
        item = lookup.get(uid, {})
        row, config = item.get("validation"), item.get("water") or {}
        if row is None and PREFIX + "Status" not in obj and CONFIG not in obj:
            continue
        attrs = {}
        if row is not None:
            attrs["Status"] = " · ".join(MESSAGES[e] for e in row["issues"]) or "OK"
            attrs.update({name: round(row[k], 6) for k, name in FIELDS.items() if k in row})
        elif CONFIG in obj:
            attrs["Status"] = MESSAGES["geometry"]
        if isinstance(config, dict) and "bore" in config and "mode" in config:
            attrs["BoreMm"] = config["bore"]
            attrs["Mode"] = config["mode"]
            if config["mode"] == "GRAVITY":
                attrs["Manning"] = config.get("manning")
            else:
                attrs["RoughnessMm"] = config.get("roughness")
        for key in list(obj.keys()):
            if key.startswith(PREFIX) and key[len(PREFIX) :] not in attrs:
                _set(obj, key, None)
        for key, value in attrs.items():
            _set(obj, PREFIX + key, value)


def summary(items):
    rows = [
        dict(id=i["id"], name=i["name"], network=i.get("network", ""), **i["validation"])
        for i in items
        if "validation" in i
    ]
    rows.sort(key=lambda row: not row["issues"])
    return dict(count=len(rows), warnings=sum(bool(r["issues"]) for r in rows), rows=rows[:100])


def _pipe(obj):
    from .cad_live import _routable

    return _routable(obj) and bim.metadata(obj)[0] == "IfcPipeSegment"


class LUMORA_OT_cad_water(bpy.types.Operator):
    bl_idname = "lumora.cad_water"
    bl_label = "Datos hidráulicos"
    bl_description = "Configurar agua a presión o saneamiento en las tuberías seleccionadas"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(
        name="Servicio",
        items=[
            ("PRESSURE", "Agua a presión · 20 °C", "Darcy-Weisbach"),
            ("GRAVITY", "Sanitaria por gravedad", "Manning a superficie libre"),
            ("OFF", "Quitar cálculo", "Retirar configuración y resultados"),
        ],
    )
    bore: bpy.props.FloatProperty(name="Diámetro interior (mm)", min=0, max=100000, precision=2)
    roughness: bpy.props.FloatProperty(name="Rugosidad (mm)", default=0.0015, min=0, max=100, precision=5)
    max_speed: bpy.props.FloatProperty(name="Velocidad máxima (m/s)", default=3.0, min=0.01, max=100)
    min_bar: bpy.props.FloatProperty(name="Presión mínima (bar)", default=1.0, min=0, max=1000)
    manning: bpy.props.FloatProperty(name="Manning n", default=0.013, min=0.005, max=0.1, precision=4)
    fill: bpy.props.FloatProperty(name="Llenado máximo (%)", default=75, min=10, max=90)
    min_grade: bpy.props.FloatProperty(name="Pendiente mínima (%)", default=1.0, min=0, max=100)
    min_speed: bpy.props.FloatProperty(name="Velocidad mínima (m/s)", default=0.6, min=0, max=100)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and _pipe(context.active_object)

    def invoke(self, context, event):
        config = json.loads(context.active_object.get(CONFIG, "{}"))
        for prop, key in (
            ("mode", "mode"),
            ("bore", "bore"),
            ("roughness", "roughness"),
            ("min_bar", "minimumBar"),
            ("max_speed", "maxSpeed"),
            ("manning", "manning"),
            ("min_speed", "minSpeed"),
            ("fill", "fill"),
            ("min_grade", "minimumGrade"),
        ):
            if key in config:
                setattr(self, prop, config[key])
        return context.window_manager.invoke_props_dialog(self, width=410)

    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Tuberías seleccionadas · {sum(_pipe(o) for o in context.selected_objects)}")
        layout.prop(self, "mode")
        if self.mode == "OFF":
            return
        layout.prop(self, "bore")
        layout.prop(self, "max_speed")
        props = (
            ("roughness", "min_bar")
            if self.mode == "PRESSURE"
            else ("manning", "fill", "min_grade", "min_speed")
        )
        for key in props:
            layout.prop(self, key)
        layout.label(text="Verifica los límites del proyecto y las fichas técnicas.", icon="INFO")

    def execute(self, context):
        from .cad_live import _json, _set, refresh, BATCH

        pipes = [o for o in context.selected_objects if _pipe(o) and not o.library]
        scale = context.scene.unit_settings.scale_length or 1.0
        if self.mode != "OFF" and (
            not pipes
            or self.bore < 0.1
            or any(self.bore > cad_clearance.profile(o, scale)[0] * 1000 + 0.001 for o in pipes)
            or (self.mode == "GRAVITY" and self.min_speed > self.max_speed)
        ):
            self.report({"WARNING"}, "Revisa el diámetro interior y los límites de velocidad")
            return {"CANCELLED"}
        for obj in pipes:
            config = json.loads(obj.get(CONFIG, "{}"))
            if config.get("mode") != self.mode:
                config = {}
            config.update(
                mode=self.mode,
                bore=self.bore,
                roughness=self.roughness,
                maxSpeed=self.max_speed,
                minimumBar=self.min_bar,
                manning=self.manning,
                fill=self.fill,
                minimumGrade=self.min_grade,
                minSpeed=self.min_speed,
            )
            _set(obj, CONFIG, _json(config) if self.mode != "OFF" else None)
        for batch in {o[BATCH] for o in pipes}:
            refresh({"batch": batch})
        return {"FINISHED"}


class LUMORA_OT_cad_boundary(bpy.types.Operator):
    bl_idname = "lumora.cad_boundary"
    bl_label = "Condiciones de los extremos"
    bl_description = "Asignar alimentación, caudal, descarga o cierre a la tubería activa"
    bl_options = {"REGISTER", "UNDO"}

    choices = [
        ("NONE", "Interior / sin asignar", ""),
        ("ROOT", "Alimentación / descarga", ""),
        ("FLOW", "Caudal de diseño", ""),
        ("CLOSED", "Cerrado", ""),
    ]
    start: bpy.props.EnumProperty(name="Inicio", items=choices)
    end: bpy.props.EnumProperty(name="Fin", items=choices)
    start_value: bpy.props.FloatProperty(name="Inicio", default=1, min=0.00001, max=1000, precision=4)
    end_value: bpy.props.FloatProperty(name="Fin", default=1, min=0.00001, max=1000, precision=4)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and _pipe(context.active_object) and CONFIG in context.active_object

    def invoke(self, context, event):
        config = json.loads(context.active_object[CONFIG])
        for side in ("start", "end"):
            kind, value = config.get(side, ("NONE", 1))
            setattr(self, side, "ROOT" if kind in ("SOURCE", "OUTLET") else kind)
            setattr(self, side + "_value", value or 1)
        return context.window_manager.invoke_props_dialog(self, width=390)

    def draw(self, context):
        from .cad_live import SOURCE

        obj = context.active_object
        gravity = json.loads(obj[CONFIG])["mode"] == "GRAVITY"
        path = cad_live_geometry.run(obj, json.loads(obj[SOURCE]), context.scene.unit_settings.scale_length)
        self.layout.label(text=obj.name)
        self.layout.label(text="Una descarga por red" if gravity else "Una alimentación por red")
        for i, side in ((0, "start"), (-1, "end")):
            box = self.layout.box()
            if path:
                box.label(text="XYZ (m) · " + " / ".join(f"{v:.3f}" for v in path["points"][i]))
            box.prop(self, side)
            kind = getattr(self, side)
            if kind == "FLOW":
                box.prop(self, side + "_value", text="Aporte (L/s)" if gravity else "Demanda (L/s)")
            if kind == "ROOT" and not gravity:
                box.prop(self, side + "_value", text="Presión disponible (bar)")

    def execute(self, context):
        from .cad_live import _json, _set, refresh, BATCH

        obj = context.active_object
        config = json.loads(obj[CONFIG])
        for side in ("start", "end"):
            kind = getattr(self, side)
            if kind == "NONE":
                config.pop(side, None)
                continue
            if kind == "ROOT":
                kind = "OUTLET" if config["mode"] == "GRAVITY" else "SOURCE"
            config[side] = [kind, getattr(self, side + "_value") if kind in ("SOURCE", "FLOW") else 0]
        _set(obj, CONFIG, _json(config))
        refresh({"batch": obj[BATCH]})
        return {"FINISHED"}


class LUMORA_OT_cad_validate(bpy.types.Operator):
    bl_idname = "lumora.cad_validate"
    bl_label = "Validar red hidráulica"
    bl_description = "Recalcular la planta y seleccionar las piezas con avisos"

    def execute(self, context):
        from .cad_live import refresh, BATCH

        active = context.active_object
        if not active or not active.get(BATCH):
            return {"CANCELLED"}
        batch = active[BATCH]
        report = refresh({"batch": batch})["hydraulics"]
        if not report["count"]:
            self.report({"WARNING"}, "Define los datos hidráulicos en las tuberías de la red")
            return {"CANCELLED"}
        if report["warnings"]:
            for o in context.visible_objects:
                o.select_set(
                    o == active or (o.get(BATCH) == batch and o.get(PREFIX + "Status", "OK") != "OK")
                )
        self.report(
            {"WARNING"} if report["warnings"] else {"INFO"},
            f'{report["count"]} elementos calculados · {report["warnings"]} con avisos',
        )
        return {"FINISHED"}


def draw(box, obj):
    if bim.metadata(obj)[0] not in ("IfcPipeSegment", "IfcPipeFitting", "IfcValve"):
        return
    if _pipe(obj):
        box.operator("lumora.cad_water", icon="PREFERENCES")
        if CONFIG in obj:
            box.operator("lumora.cad_boundary")
    elif "CAD.MEP.K" in obj:
        box.prop(obj, '["CAD.MEP.K"]', text="Pérdida local K")
    else:
        box.operator("lumora.cad_set_k")
    box.operator("lumora.cad_validate", icon="CHECKMARK")
    status = obj.get(PREFIX + "Status")
    if status:
        for msg in status.split(" · "):
            box.label(text=msg, icon="CHECKMARK" if msg == "OK" else "ERROR")
        for key, title, units in (
            ("FlowLps", "Caudal", "L/s"),
            ("SpeedMs", "Velocidad", "m/s"),
            ("MinBar", "Presión mínima", "bar"),
            ("LossM", "Pérdida", "m"),
            ("CapacityLps", "Capacidad", "L/s"),
            ("SlopePct", "Pendiente", "%"),
            ("FillPct", "Llenado", "%"),
        ):
            if PREFIX + key in obj:
                box.label(text=f"{title} · {obj[PREFIX+key]:.4g} {units}")


class LUMORA_OT_cad_set_k(bpy.types.Operator):
    bl_idname = "lumora.cad_set_k"
    bl_label = "Definir pérdida local K"
    bl_options = {"REGISTER", "UNDO"}
    k: bpy.props.FloatProperty(name="Coeficiente K", min=0, max=10000, precision=4)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from .cad_live import refresh, BATCH

        obj = context.active_object
        if not obj or not obj.get(BATCH) or bim.metadata(obj)[0] not in {"IfcPipeFitting", "IfcValve"}:
            return {"CANCELLED"}
        obj["CAD.MEP.K"] = self.k
        refresh({"batch": obj[BATCH]})
        return {"FINISHED"}
