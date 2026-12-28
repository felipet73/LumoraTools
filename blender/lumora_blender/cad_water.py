"""Blender controls and live reports for linked water and sanitary pipework."""

from collections import defaultdict
import json
import hashlib
import math

import bpy

from . import bim, cad_clearance, cad_live_geometry, cad_hydraulics, cad_mep

CONFIG = "_lumora_cad_water"
PUMP = "_lumora_cad_pump"
TRANSIENT = "_lumora_cad_transient"
SURGE_INPUTS = ("LengthM", "RiseM", "BoreMm", "SpeedMs", "InletBar", "RoughnessMm")
PREFIX = "CAD.Hydraulic."
FIELDS = {
    "gain": "GainM",
    "power": "PowerKW",
    "stackOD": "StackODmm",
    "stackBore": "StackBoreMm",
    "length": "LengthM",
    "rise": "RiseM",
    "inletBar": "InletBar",
    "branched": "Branched",
    "flow": "FlowLps",
    "velocity": "SpeedMs",
    "bar": "MinBar",
    "loss": "LossM",
    "grade": "SlopePct",
    "fill": "FillPct",
    "capacity": "CapacityLps",
}
VAPOR_FIELDS = {
    "sourceCount": "Supplies",
    "vaporBar": "VaporThresholdBar",
    "atmosphere": "AtmosphereKPa",
    "vaporPressure": "VaporPressureKPa",
    "vaporPeakL": "PeakCavityL",
    "vaporStart": "FirstCavityS",
    "vaporPeakAt": "PeakCavityS",
    "vaporEndL": "RemainingCavityL",
    "collapses": "CavityCollapses",
    "lastCollapseAt": "LastCollapseS",
    "voidFraction": "MaxVoidFraction",
}
MESSAGES = {
    "protectInput": "Revisa presiones, márgenes, coeficientes y selección de equipos",
    "protectHost": "Elige tuberías rectas no verticales de la misma red",
    "protectSpace": "Separa las tomas de los extremos, derivaciones y accesorios al menos 15 cm",
    "precharge": "El tanque requiere presión inicial positiva superior a su precarga",
    "setting": "El tarado debe superar la presión inicial y ser menor que la presión máxima",
    "airLimit": "Para dimensionar la ventosa, fija una mínima negativa superior al umbral de vapor",
    "protectStale": "Cambió la red o el escenario. Repite el transitorio y el dimensionamiento",
    "protectMissing": "Revisa los equipos generados o retira el conjunto y vuelve a dimensionar",
    "protectFirst": "Ejecuta primero Transitorio · red completa sobre una bomba, válvula o demanda",
    "absolute": "La presión absoluta de vapor debe ser positiva e inferior a la atmosférica",
    "initialVapor": "El estado inicial ya alcanza la presión de vapor. Revisa cotas y alimentaciones",
    "pump": "Define una curva válida en una bomba de presión de dos puertos",
    "pumpRange": "Caudal fuera de la curva de la bomba",
    "reversePump": "Invierte el sentido de la bomba",
    "event": "Elige una válvula, bomba o tubería con demanda y comprueba los tiempos",
    "deviceNode": "Separa los accesorios con tubería y coloca las demandas fuera de sus puertos",
    "unstable": "Resultado inestable. Revisa los datos de la red",
    "resolution": "Duración excesiva para la red. Reduce el tiempo o revisa tramos muy cortos",
    "pressureOnly": "Requiere una red de agua a presión",
    "outletPressure": "La presión inicial en las demandas debe ser positiva",
    "stackLimit": "Caudal superior a la serie de bajantes",
    "stackSmall": "Diámetro de bajante insuficiente",
    "missing": "Indica los datos de todas las tuberías",
    "mixed": "Se mezclaron presión y gravedad",
    "input": "Revisa diámetro interior, rugosidad y K",
    "geometry": "Geometría de tubería incompatible",
    "source": "Define una o más alimentaciones a presión o una descarga por gravedad",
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


def evaluate(items, links, refs, scale, capture=None):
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
                    if "CAD.MEP.elbows" in obj:
                        from .cad_route_water import bends
                        item["bendK"]=bends(item["points"],dict(elbows=json.loads(obj["CAD.MEP.elbows"]),
                                                              coefficient=obj["CAD.MEP.coefficient"]))
                else:
                    item["k"] = obj.get("CAD.MEP.K")
                    if item["category"] == "IfcPump":
                        item["pump"] = json.loads(obj.get(PUMP, "{}"))
            connections = [link for uid in members for link in pairs[uid]]
            results = cad_hydraulics.solve(members, connections)
            if capture is not None or any(TRANSIENT in refs[key][0] for key in members):
                # Invalidate every member if a remote branch, curve, K, or load changes.
                fields = ("category", "points", "ports", "water", "widthMm", "k", "pump", "bendK")
                inputs = {key: [item.get(field) for field in fields] for key, item in members.items()}
                stamp = hashlib.sha256(json.dumps([inputs, connections], sort_keys=True).encode()).hexdigest()
                for key in members:
                    members[key]["hydraulicStamp"] = stamp
                if capture is not None:
                    capture.append((members, connections, stamp))
        except (KeyError, TypeError, ValueError, IndexError, ArithmeticError) as exc:
            code = str(exc) if str(exc) in MESSAGES else "input"
            results = {uid: dict(issues=[code]) for uid in members}
        for uid, row in results.items():
            item = members[uid]
            if "flow" in row and not item.get("bendK") and item.get("water") and item["water"]["mode"] == "PRESSURE":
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
        if TRANSIENT in obj:
            last = json.loads(obj[TRANSIENT])
            network = "network" in last
            valid = (
                last.get("network") == item.get("hydraulicStamp")
                if network
                else not attrs.get("Branched")
                and last.get("inputs") == [attrs.get(key) for key in SURGE_INPUTS]
            )
            if row and valid:
                if network:
                    for field, name in VAPOR_FIELDS.items():
                        if field in last:
                            attrs[name] = row[field] = last[field]
                    attrs.update(
                        TransientStepS=last["dt"],
                        TransientLowAtS=last["lowAt"],
                        TransientHighAtS=last["highAt"],
                        TransientPeakLps=last["peakFlow"],
                    )
                    row.update(
                        surgeLowAt=last["lowAt"], surgeHighAt=last["highAt"], surgePeak=last["peakFlow"]
                    )
                attrs.update(
                    TransientMinBar=last["low"],
                    TransientMaxBar=last["high"],
                    TransientEvent=last["event"],
                    TransientCSV=last["csv"],
                )
                row.update(surgeMin=last["low"], surgeMax=last["high"])
                if last["warnings"]:
                    attrs["Status"] = " · ".join([*(MESSAGES[e] for e in row["issues"]), *last["warnings"]])
                    row["issues"].append("surgeAlert")
            else:
                _set(obj, TRANSIENT, None)
        if row is not None and item.get("hydraulicStamp"):
            from . import cad_protection

            cad_protection.report(obj, row, item["hydraulicStamp"])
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
    stack_pct: bpy.props.FloatProperty(name="Fracción de área en bajante (%)", default=25, min=10, max=33.33)
    minimum_od: bpy.props.FloatProperty(name="Ø exterior mínimo bajante (mm)", default=110, min=50, max=315)
    manning: bpy.props.FloatProperty(name="Manning n", default=0.013, min=0.005, max=0.1, precision=4)
    fill: bpy.props.FloatProperty(name="Llenado máximo (%)", default=75, min=10, max=90)
    min_grade: bpy.props.FloatProperty(name="Pendiente mínima (%)", default=1.0, min=0, max=100)
    min_speed: bpy.props.FloatProperty(name="Velocidad mínima (m/s)", default=0.6, min=0, max=100)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and _pipe(context.active_object)

    def invoke(self, context, event):
        config = json.loads(context.active_object.get(CONFIG, "{}"))
        self.stack_pct = 100 * config.get("stackFraction", 0.25)
        for prop, key in (
            ("minimum_od", "minimumOD"),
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
            else ("manning", "fill", "min_grade", "min_speed", "stack_pct", "minimum_od")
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
                minimumOD=self.minimum_od,
                stackFraction=self.stack_pct / 100,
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
    start_value: bpy.props.FloatProperty(name="Inicio", default=1, min=0, max=1000, precision=4)
    end_value: bpy.props.FloatProperty(name="Fin", default=1, min=0, max=1000, precision=4)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and _pipe(context.active_object) and CONFIG in context.active_object

    def invoke(self, context, event):
        config = json.loads(context.active_object[CONFIG])
        for side in ("start", "end"):
            kind, value = config.get(side, ("NONE", 1))
            setattr(self, side, "ROOT" if kind in ("SOURCE", "OUTLET") else kind)
            setattr(self, side + "_value", value if kind == "SOURCE" else value or 1)
        return context.window_manager.invoke_props_dialog(self, width=390)

    def draw(self, context):
        from .cad_live import SOURCE

        obj = context.active_object
        gravity = json.loads(obj[CONFIG])["mode"] == "GRAVITY"
        path = cad_live_geometry.run(obj, json.loads(obj[SOURCE]), context.scene.unit_settings.scale_length)
        self.layout.label(text=obj.name)
        self.layout.label(text="Una descarga por red" if gravity else "Una o más alimentaciones por red")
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
            f"{report['count']} elementos calculados · {report['warnings']} con avisos",
        )
        return {"FINISHED"}


def draw(box, obj):
    if bim.metadata(obj)[0] not in ("IfcPipeSegment", "IfcPipeFitting", "IfcPump", "IfcValve"):
        return
    if bim.metadata(obj)[0] == "IfcPump":
        box.operator("lumora.cad_pump")
    if _pipe(obj):
        box.operator("lumora.cad_water", icon="PREFERENCES")
        if CONFIG in obj:
            box.operator("lumora.cad_boundary")
            if json.loads(obj[CONFIG])["mode"] == "PRESSURE":
                box.operator("lumora.cad_surge")
            elif PREFIX + "StackODmm" in obj:
                box.operator("lumora.cad_stack")
    elif "CAD.MEP.K" in obj:
        box.prop(obj, '["CAD.MEP.K"]', text="Pérdida local K")
    else:
        box.operator("lumora.cad_set_k")
    box.operator("lumora.cad_validate", icon="CHECKMARK")
    box.operator("lumora.cad_network_surge", icon="GRAPH")
    if _pipe(obj) and CONFIG in obj and json.loads(obj[CONFIG])["mode"] == "PRESSURE":
        from . import cad_protection

        cad_protection.draw(box, obj)
    status = obj.get(PREFIX + "Status")
    if status:
        for msg in status.split(" · "):
            box.label(text=msg, icon="CHECKMARK" if msg == "OK" else "ERROR")
        for key, title, units in (
            ("TransientMinBar", "Mín. transitorio", "bar"),
            ("TransientMaxBar", "Máx. transitorio", "bar"),
            ("TransientStepS", "Paso de tiempo", "s"),
            ("TransientLowAtS", "Instante de mínima", "s"),
            ("TransientHighAtS", "Instante de máxima", "s"),
            ("TransientPeakLps", "Caudal máximo absoluto", "L/s"),
            ("Supplies", "Alimentaciones", ""),
            ("VaporThresholdBar", "Umbral de vapor", "bar man."),
            ("PeakCavityL", "Volumen máx. de vapor", "L"),
            ("FirstCavityS", "Primera cavidad", "s"),
            ("PeakCavityS", "Instante del máximo", "s"),
            ("RemainingCavityL", "Vapor al terminar", "L"),
            ("CavityCollapses", "Colapsos locales", ""),
            ("LastCollapseS", "Último colapso", "s"),
            ("GainM", "Altura de bomba", "m"),
            ("PowerKW", "Potencia estimada", "kW"),
            ("StackODmm", "Ø exterior propuesto", "mm"),
            ("StackBoreMm", "Ø interior propuesto", "mm"),
            ("FlowLps", "Caudal", "L/s"),
            ("SpeedMs", "Velocidad", "m/s"),
            ("MinBar", "Presión mínima", "bar"),
            ("LossM", "Pérdida", "m"),
            ("CapacityLps", "Capacidad", "L/s"),
            ("SlopePct", "Pendiente", "%"),
            ("FillPct", "Llenado", "%"),
        ):
            if PREFIX + key in obj:
                box.label(text=f"{title} · {obj[PREFIX + key]:.4g} {units}")


class LUMORA_OT_cad_set_k(bpy.types.Operator):
    bl_idname = "lumora.cad_set_k"
    bl_label = "Definir pérdida local K"
    bl_description = "Introduce el coeficiente de pérdida localizada del accesorio seleccionado para recalcular la red"
    bl_options = {"REGISTER", "UNDO"}
    k: bpy.props.FloatProperty(name="Coeficiente K", min=0, max=10000, precision=4)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from .cad_live import refresh, BATCH

        obj = context.active_object
        if (
            not obj
            or not obj.get(BATCH)
            or bim.metadata(obj)[0] not in {"IfcPipeFitting", "IfcPump", "IfcValve"}
        ):
            return {"CANCELLED"}
        obj["CAD.MEP.K"] = self.k
        refresh({"batch": obj[BATCH]})
        return {"FINISHED"}


class LUMORA_OT_cad_pump(bpy.types.Operator):
    bl_idname = "lumora.cad_pump"
    bl_label = "Curva de la bomba"
    bl_description = "Asigna los pares de caudal y altura de la curva del fabricante a la bomba seleccionada"
    bl_options = {"REGISTER", "UNDO"}
    rated: bpy.props.FloatProperty(name="Caudal nominal (L/s)", default=2, min=0.001, max=1e6)
    head: bpy.props.FloatProperty(name="Altura nominal (m)", default=20, min=0.01, max=10000)
    shut: bpy.props.FloatProperty(name="Altura a caudal cero (m)", default=25, min=0.01, max=10000)
    efficiency: bpy.props.FloatProperty(name="Rendimiento (%)", default=70, min=1, max=100)
    reverse: bpy.props.BoolProperty(name="Invertir sentido de impulsión")
    fields = ("rated", "head", "shut", "efficiency", "reverse")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.get("_lumora_cad_source") is not None
            and bim.metadata(obj)[0] == "IfcPump"
        )

    def invoke(self, context, event):
        for k, v in json.loads(context.active_object.get(PUMP, "{}")).items():
            if k in self.fields:
                setattr(self, k, v)
        return context.window_manager.invoke_props_dialog(self, width=400)

    def draw(self, context):
        self.layout.label(text="Curva parabólica · velocidad fija", icon="INFO")
        for k in self.fields:
            self.layout.prop(self, k)
        self.layout.label(text="Sentido inicial del trazado · confirma la ficha técnica")
        self.layout.label(text="Si la curva ya incluye las pérdidas de la bomba usa K = 0")

    def execute(self, context):
        from .cad_live import _json, _set, refresh, BATCH

        if self.shut <= self.head:
            self.report({"WARNING"}, "La altura de cierre debe superar la nominal")
            return {"CANCELLED"}
        obj = context.active_object
        if "CAD.MEP.K" not in obj:
            _set(obj, "CAD.MEP.K", 0.0)
        _set(obj, PUMP, _json({k: getattr(self, k) for k in self.fields}))
        refresh({"batch": obj[BATCH]})
        return {"FINISHED"}


class LUMORA_OT_cad_stack(bpy.types.Operator):
    bl_idname = "lumora.cad_stack"
    bl_label = "Dimensionar bajantes seleccionadas"
    bl_description = "Aplicar la serie PVC propuesta a tramos verticales rectos y sin ediciones"
    bl_options = {"REGISTER", "UNDO"}

    @staticmethod
    def targets(context):
        return [o for o in context.selected_objects if _pipe(o) and PREFIX + "StackODmm" in o]

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        self.layout.label(text="Predimensionamiento · confirma la serie y la ventilación")
        for o in self.targets(context)[:12]:
            self.layout.label(text=f"{o.name} · Ø exterior {o[PREFIX + 'StackODmm']:g} mm")
        self.layout.label(text=f"{len(self.targets(context))} bajantes · revisa uniones y reducciones")

    def execute(self, context):
        from .cad_live import _json, _set, refresh, BATCH, SOURCE
        from .cad_fabrication import Run

        scale = context.scene.unit_settings.scale_length or 1.0
        batches = {o[BATCH] for o in context.selected_objects if _pipe(o)}
        for batch in batches:
            refresh({"batch": batch})
        changes = []
        try:
            for obj in self.targets(context):
                run = Run(obj, scale)
                if len(run.path) != 2 or (run.path[0] - run.path[1]).xy.length > 1e-5:
                    raise ValueError("Selecciona bajantes rectas independientes")
                od = obj[PREFIX + "StackODmm"]
                verts, faces = cad_clearance.sweep(run.path, od / 1000, None)
                inv = obj.matrix_world.inverted()
                changes.append((obj, run.data, od, [inv @ (v / scale) for v in verts], faces))
        except ValueError as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        if not changes:
            self.report({"WARNING"}, "Selecciona una bajante con caudal calculado y diámetro propuesto")
            return {"CANCELLED"}
        for obj, data, od, verts, faces in changes:
            config = json.loads(obj[CONFIG])
            config["bore"] = obj[PREFIX + "StackBoreMm"]
            mesh = obj.data
            mesh.clear_geometry()
            mesh.from_pydata(verts, [], faces)
            mesh.update()
            data.update(signature=cad_live_geometry.signature(mesh), count=len(verts))
            _set(obj, SOURCE, _json(data))
            _set(obj, CONFIG, _json(config))
            _set(obj, "CAD.MEP.WidthMm", od)
        context.view_layer.update()
        for batch in batches:
            refresh({"batch": batch})
        self.report({"INFO"}, f"{len(changes)} bajantes actualizadas · comprueba uniones y normativa")
        return {"FINISHED"}


class LUMORA_OT_cad_surge(bpy.types.Operator):
    bl_idname = "lumora.cad_surge"
    bl_label = "Transitorio · tramo aislado"
    bl_description = "Método de las características en el tramo activo. Genera una serie CSV en Textos"
    event: bpy.props.EnumProperty(
        name="Maniobra",
        items=[
            ("CLOSE", "Cierre de válvula", "Caudal final nulo, carga de entrada fija"),
            ("TRIP", "Parada de bomba", "Retirada de altura en la entrada, carga de salida fija"),
        ],
    )
    head: bpy.props.FloatProperty(name="Altura que se pierde (m)", min=0.01, default=20)
    wave: bpy.props.FloatProperty(name="Celeridad (m/s)", min=10, max=3000, default=1000)
    ramp: bpy.props.FloatProperty(name="Tiempo de maniobra (s)", min=0, default=0.05, precision=4)
    duration: bpy.props.FloatProperty(name="Duración (s)", min=0.001, max=120, default=1)
    limit: bpy.props.FloatProperty(name="Límite manométrico (bar)", min=0.01, default=10)

    @classmethod
    def poll(cls, context):
        return _pipe(context.active_object) and CONFIG in context.active_object

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=425)

    def draw(self, context):
        self.layout.label(text="Tramo único · sin cavitación ni válvula de retención")
        self.layout.prop(self, "event")
        if self.event == "TRIP":
            self.layout.prop(self, "head")
        for k in ("wave", "ramp", "duration", "limit"):
            self.layout.prop(self, k)
        self.layout.label(text="Serie CSV en el editor de texto de Blender", icon="INFO")

    def execute(self, context):
        from .cad_live import refresh, BATCH
        from .cad_design import surge

        obj = context.active_object
        refresh({"batch": obj[BATCH]})
        if PREFIX + "InletBar" not in obj or obj.get(PREFIX + "Branched"):
            self.report({"WARNING"}, "Selecciona un tramo a presión resuelto, recto y sin tomas intermedias")
            return {"CANCELLED"}
        try:
            series = surge(
                obj[PREFIX + "LengthM"],
                obj[PREFIX + "RiseM"],
                obj[PREFIX + "BoreMm"] / 1000,
                obj[PREFIX + "SpeedMs"],
                obj[PREFIX + "InletBar"],
                obj[PREFIX + "RoughnessMm"] / 1000,
                self.wave,
                self.ramp,
                self.duration,
                self.head if self.event == "TRIP" else 0,
            )
        except ValueError as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        low, high = min(r[3] for r in series), max(r[4] for r in series)
        text = bpy.data.texts.new("Transitorio " + obj.name[:34] + ".csv")
        text.write(
            "t_s,entrada_bar,salida_bar,min_bar,max_bar,entrada_ms,salida_ms\n"
            + "".join(",".join(f"{x:.9g}" for x in r) + "\n" for r in series)
        )
        warnings = []
        if low < 0:
            warnings.append("Depresión · comprobar cavitación")
        if high > self.limit:
            warnings.append("Sobrepresión")
        if self.duration < 2 * obj[PREFIX + "LengthM"] / self.wave + self.ramp:
            warnings.append("Amplía la duración")
        obj[TRANSIENT] = json.dumps(
            dict(
                inputs=[obj[PREFIX + k] for k in SURGE_INPUTS],
                event=self.event,
                low=round(low, 6),
                high=round(high, 6),
                warnings=warnings,
                csv=text.name,
                wave=self.wave,
                ramp=self.ramp,
                duration=self.duration,
                limit=self.limit,
                head=self.head if self.event == "TRIP" else 0,
            )
        )
        refresh({"batch": obj[BATCH]})
        self.report(
            {"WARNING"} if warnings else {"INFO"},
            " · ".join([f"{low:.3f} a {high:.3f} bar", *warnings, text.name]),
        )
        return {"FINISHED"}


class LUMORA_OT_cad_network_surge(bpy.types.Operator):
    bl_idname = "lumora.cad_network_surge"
    bl_label = "Transitorio · red completa"
    bl_description = "Simular la propagación por todas las tuberías de la red activa y generar un CSV"
    bl_options = {"REGISTER", "UNDO"}

    atmosphere: bpy.props.FloatProperty(
        name="Presión atmosférica local (kPa abs.)",
        default=101.325,
        min=1,
        max=200,
        precision=3,
        description="Ajusta según la altitud y las condiciones del sitio",
    )
    vapor: bpy.props.FloatProperty(
        name="Presión de vapor (kPa abs.)",
        default=2.339,
        min=0.001,
        max=200,
        precision=3,
        description="Agua a 20 °C por defecto. Usa la presión de saturación a la temperatura del agua",
    )
    selected: bpy.props.BoolProperty(name="Accionar todas las bombas y válvulas seleccionadas")
    wave: bpy.props.FloatProperty(name="Celeridad común (m/s)", min=10, max=3000, default=1000)
    valve_delay: bpy.props.FloatProperty(name="Inicio del cierre (s)", min=0, precision=4)
    valve_ramp: bpy.props.FloatProperty(name="Duración del cierre (s)", min=0, default=0.05, precision=4)
    pump_delay: bpy.props.FloatProperty(name="Inicio de la parada (s)", min=0, precision=4)
    pump_ramp: bpy.props.FloatProperty(name="Parada de bomba (s)", min=0, default=0.15, precision=4)
    duration: bpy.props.FloatProperty(name="Simular (s)", min=0.001, max=120, default=1, precision=3)
    limit: bpy.props.FloatProperty(name="Límite manométrico (bar)", min=0.01, default=10)

    @classmethod
    def poll(cls, context):
        from .cad_live import BATCH

        obj = context.active_object
        return bool(obj and obj.get(BATCH) and context.mode == "OBJECT")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=470)

    def draw(self, context):
        ui = self.layout
        obj = context.active_object
        kind = bim.metadata(obj)[0]
        ui.label(text=obj.name, icon="LINKED")
        ui.prop(self, "selected")
        if not self.selected:
            ui.label(
                text={"IfcPump": "Parada de la bomba activa", "IfcValve": "Cierre de la válvula activa"}.get(
                    kind, "Cierre en la demanda de la tubería activa"
                )
            )
        if self.selected or kind != "IfcPump":
            ui.prop(self, "valve_delay")
            ui.prop(self, "valve_ramp")
        if self.selected or kind == "IfcPump":
            ui.prop(self, "pump_delay")
            ui.prop(self, "pump_ramp")
        for key in ("wave", "duration", "limit"):
            ui.prop(self, key)
        ui.label(text="Retención ideal en bombas · descargas según presión")
        box = ui.box()
        box.label(text="Cavitación y separación de columna · DVCM")
        box.prop(self, "atmosphere")
        box.prop(self, "vapor")
        if self.atmosphere <= self.vapor:
            box.label(text=MESSAGES["absolute"], icon="ERROR")
        else:
            box.label(text=f"Umbral manométrico · {(self.vapor - self.atmosphere) / 100:.4f} bar")
        box.label(text="Ajusta la presión local según la altitud", icon="INFO")
        ui.label(text="Resultados preliminares · CSV en Textos")

    def execute(self, context):
        from .cad_live import BATCH, SOURCE, sync
        from .cad_network_surge import simulate

        active = context.active_object
        batch = active[BATCH]
        networks = []
        sync(context.scene, batch, hydraulic_capture=networks)
        if not active.get(SOURCE):
            return {"CANCELLED"}
        key = json.loads(active[SOURCE])["id"]
        chosen = next((x for x in networks if key in x[0]), None)
        if not chosen:
            self.report({"WARNING"}, active.get(PREFIX + "Status", "Completa y valida los datos hidráulicos"))
            return {"CANCELLED"}
        members, links, stamp = chosen
        objects = {
            json.loads(o[SOURCE])["id"]: o
            for o in context.scene.objects
            if o.get(BATCH) == batch and o.get(SOURCE) and not o.library
        }
        events = {}
        if self.selected:
            for obj in context.selected_objects:
                if bim.metadata(obj)[0] not in ("IfcPump", "IfcValve"):
                    continue
                uid = json.loads(obj.get(SOURCE, "{}")).get("id")
                if obj.get(BATCH) != batch or uid not in members:
                    self.report({"WARNING"}, "Los equipos de la maniobra deben pertenecer a una misma red")
                    return {"CANCELLED"}
                events[uid] = None
        else:
            events[key] = None
        for uid in events:
            events[uid] = (
                (self.pump_delay, self.pump_ramp)
                if members[uid]["category"] == "IfcPump"
                else (self.valve_delay, self.valve_ramp)
            )
        try:
            from . import cad_protection

            devices = cad_protection.installed(objects, members)
            result = simulate(
                members,
                links,
                events,
                self.wave,
                self.duration,
                atmosphere=self.atmosphere,
                vapor_pressure=self.vapor,
                protections=devices,
            )
        except (ValueError, ArithmeticError) as exc:
            self.report({"WARNING"}, MESSAGES.get(str(exc), "Revisa la red de presión y la maniobra"))
            return {"CANCELLED"}
        count, text = store_result(
            objects,
            stamp,
            events,
            active.name,
            result,
            self.wave,
            self.duration,
            self.limit,
            self.atmosphere,
            self.vapor,
        )
        sync(context.scene, batch)
        self.report(
            {"WARNING"} if count else {"INFO"},
            f"{len(members)} piezas · {count} con alertas · {result['steps']} pasos · {text.name}",
        )
        return {"FINISHED"}


def store_result(objects, stamp, events, name, result, wave, duration, limit, atmosphere, vapor):
    from .cad_live import _json, _set

    text = bpy.data.texts.new("Red " + name[:32] + ".csv")

    def line(row):
        t, uid, i, *values = row
        return f"{t:.9g},{uid},{i}," + ",".join(f"{v:.9g}" for v in values) + "\n"

    text.write(
        "t_s,id,tramo,a_bar,b_bar,min_bar,max_bar,qa_Ls,qb_Ls,vapor_L,colapsos_acum\n"
        + "".join(line(r) for r in result["trace"])
    )
    count = 0
    ramps = {ramp for _, ramp in events.values()}
    for uid, entry in result["rows"].items():
        warnings = []
        if entry["vaporPeakL"] > 0:
            warnings.append("Separación de columna por cavitación")
            if entry["collapses"]:
                warnings.append("Colapso de cavidad")
            if entry["voidFraction"] > 0.1:
                warnings.append("Cavidad grande frente a la celda, revisa la discretización")
        elif entry["low"] <= result["vaporBar"] + 1e-7:
            warnings.append("Presión de vapor en puerto compartido")
        elif entry["low"] < 0:
            warnings.append("Depresión por encima del umbral de vapor")
        if entry["high"] > limit:
            warnings.append("Sobrepresión")
        if any((0 < ramp < result["step"] * 3) for ramp in ramps):
            warnings.append("Maniobra corta · comprueba el paso de tiempo")
        count += bool(warnings)
        data = dict(
            network=stamp,
            event="NETWORK",
            csv=text.name,
            action=events.get(uid),
            wave=wave,
            duration=duration,
            limit=limit,
            warnings=warnings,
            dt=result["step"],
            stride=result["stride"],
            atmosphere=atmosphere,
            vaporPressure=vapor,
            sourceCount=result["sourceCount"],
            vaporBar=result["vaporBar"],
            **entry,
        )
        _set(objects[uid], TRANSIENT, _json(data))
    return count, text
