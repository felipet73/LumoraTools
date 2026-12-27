"""Blender workflow for sizing and placing water hammer protection."""

import json
import math
from uuid import uuid4

import bpy
from mathutils import Vector

from . import bim, cad_live, cad_network_surge, cad_surge_devices, cad_water, revit_link

PLAN = "_lumora_guard_plan"
ASSEMBLY = "_lumora_guard_set"
NAMES = {"TANK": "Tanque hidroneumático", "RELIEF": "Válvula de alivio", "AIR": "Ventosa combinada"}
FLAGS = {
    "inactive": "Un equipo no actuó en la maniobra. Verifica su necesidad",
    "minimum": "Presión inferior a la mínima",
    "maximum": "Presión superior a la máxima",
    "vapor": "Persiste la cavitación",
    "resolution": "Cavidad grande respecto a la celda",
    "empty": "Tanque sin reserva de agua",
    "series": "Se excede la serie de tamaños",
    "air": "Queda aire en la red al finalizar",
    "worse": "Empeora un extremo de presión",
    "diameter": "DN mayor que la tubería de conexión",
    "clearance": "Revisar el espacio entre equipos",
}


def capture(context):
    obj = context.active_object
    batch = obj[cad_live.BATCH]
    groups = []
    cad_live.sync(context.scene, batch, hydraulic_capture=groups)
    objects = {
        json.loads(o[cad_live.SOURCE])["id"]: o
        for o in context.scene.objects
        if o.get(cad_live.BATCH) == batch and o.get(cad_live.SOURCE) and not o.library
    }
    uid = json.loads(obj[cad_live.SOURCE])["id"]
    for members, links, stamp in groups:
        if uid not in members:
            continue
        source = json.loads(obj.get(cad_water.TRANSIENT, "{}"))
        if source.get("network") != stamp or "atmosphere" not in source:
            raise ValueError("protectFirst")
        events = {}
        for key in members:
            data = json.loads(objects[key].get(cad_water.TRANSIENT, "{}"))
            if data.get("csv") != source["csv"] or data.get("network") != stamp:
                raise ValueError("protectFirst")
            if data.get("action"):
                events[key] = data["action"]
        scenario = dict(
            events=events,
            wave=source["wave"],
            duration=source["duration"],
            atmosphere=source["atmosphere"],
            vapor_pressure=source["vaporPressure"],
        )
        return objects, uid, members, links, stamp, scenario
    raise ValueError("protectStale")


def site(member, fraction):
    a, b = map(Vector, member["points"])
    if abs((b - a).normalized().z) > 0.999:
        raise ValueError("protectHost")
    return a.lerp(b, fraction)


def installed(objects, members):
    specs = []
    for key in members:
        plan = json.loads(objects[key].get(PLAN, "{}"))
        if not plan.get("assembly"):
            continue
        generated = [o for o in bpy.context.scene.objects if o.get(ASSEMBLY) == plan["assembly"]]
        for d in plan["devices"]:
            if d["host"] not in members or len(members[d["host"]]["points"]) != 2:
                raise ValueError("protectMissing")
            expected = site(members[d["host"]], d["station"])
            parts = [o for o in generated if o.get("LM.Guard.Device") == d["kind"]]
            if len(parts) != 2 or {o.get("LM.Guard.Part") for o in parts} != {"BRANCH", "BODY"}:
                raise ValueError("protectMissing")
            for part in parts:
                if (
                    part.get("LM.Guard.DNmm") != d["dn"]
                    or part.get("LM.Guard.Host") != objects[d["host"]].get(revit_link.IDENTITY)
                    or any(abs(v - 1) > 1e-5 for v in part.matrix_world.to_scale())
                    or (part.matrix_world.to_3x3() @ Vector((0, 0, 1)) - Vector((0, 0, 1))).length > 1e-5
                ):
                    raise ValueError("protectMissing")
                pos = expected.copy()
                if part["LM.Guard.Part"] == "BODY":
                    pos.z += d["lift"]
                if (
                    part.matrix_world.translation * bpy.context.scene.unit_settings.scale_length - pos
                ).length > 0.001:
                    raise ValueError("protectMissing")
            specs.append(d)
    return specs


def _profile(d):
    r = d["dn"] * 0.0005
    flange = max(0.032, 1.85 * r)
    if d["kind"] == "TANK":
        # Two dished ends and a straight shell, scaled to nominal water + gas volume.
        radius = (d["liters"] * 0.001 / (math.pi * (2.8 + 4 / 3))) ** (1 / 3)
        h = radius * 4.8
        return [
            (0, r),
            (0.04, r),
            (0.04, flange),
            (0.057, flange),
            (0.057, r),
            (0.09, r),
            *[
                (0.10 + h * x, radius * f)
                for x, f in [
                    (0, 0.32),
                    (0.045, 0.63),
                    (0.105, 0.88),
                    (0.16, 0.98),
                    (0.21, 1),
                    (0.79, 1),
                    (0.84, 0.98),
                    (0.895, 0.88),
                    (0.955, 0.63),
                    (1, 0.32),
                ]
            ],
            (0.11 + h, 0.012),
            (0.14 + h, 0.012),
        ]
    if d["kind"] == "RELIEF":
        return [
            (h * flange, w * flange)
            for h, w in [
                (0, r / flange),
                (0.5, r / flange),
                (0.5, 1),
                (0.8, 1),
                (0.8, 0.8),
                (1.1, 0.8),
                (1.5, 1.25),
                (2.8, 1.25),
                (3.2, 0.85),
                (3.2, 1),
                (3.6, 1),
                (3.6, 0.74),
                (5, 0.74),
                (5.2, 1),
                (5.5, 1),
                (5.5, r / flange),
                (6, r / flange),
            ]
        ]
    return [
        (h * flange, w * flange)
        for h, w in [
            (0, r / flange),
            (0.5, r / flange),
            (0.5, 1),
            (0.8, 1),
            (0.8, 0.75),
            (1.5, 1.25),
            (3.8, 1.25),
            (3.8, 1.45),
            (4.2, 1.45),
            (4.2, 0.8),
            (4.6, 0.8),
            (4.6, 1.5),
            (5, 1.5),
            (5.3, 0.78),
        ]
    ]


def geometry(context, host, member, d, group, created, source_id=None):
    scale = context.scene.unit_settings.scale_length or 1
    kind = d["kind"]
    point = site(member, d["station"])
    if source_id is None and not host.get(revit_link.IDENTITY):
        host[revit_link.IDENTITY] = "blend-" + uuid4().hex
    colors = {"TANK": (0.04, 0.32, 0.66, 1), "RELIEF": (0.85, 0.14, 0.055, 1), "AIR": (0.02, 0.55, 0.42, 1)}
    for branch in (True, False):
        r = d["dn"] * 0.0005
        profile = [(0, r), (d["lift"], r)] if branch else _profile(d)
        label = ("Derivación · " if branch else "") + NAMES[kind] + f" DN {d['dn']}"
        verts = [
            (rad * math.cos(i * math.pi / 8) / scale, rad * math.sin(i * math.pi / 8) / scale, z / scale)
            for z, rad in profile
            for i in range(16)
        ]
        faces = [tuple(reversed(range(16))), tuple(range(len(verts) - 16, len(verts)))]
        for j in range(0, len(verts) - 16, 16):
            for i in range(16):
                k = (i + 1) % 16
                faces.append((j + i, j + k, j + 16 + k, j + 16 + i))
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(label, mesh)
        created.append(obj)
        collection = host.users_collection[0] if host is not None else context.scene.collection
        collection.objects.link(obj)
        obj.location = (point + Vector((0, 0, 0 if branch else d["lift"]))) / scale
        obj[ASSEMBLY] = group
        obj["ifc_class"] = "IfcPipeSegment" if branch else "IfcTank" if kind == "TANK" else "IfcValve"
        obj["ifc_storey"] = bim.metadata(host)[1] if host is not None else "Revit"
        obj["LM.Guard.Device"] = kind
        obj["LM.Guard.Part"] = "BRANCH" if branch else "BODY"
        obj["LM.Guard.Host"] = source_id or host[revit_link.IDENTITY]
        obj["LM.Guard.DNmm"] = d["dn"]
        if not branch:
            for key, target in (
                ("liters", "CapacityL"),
                ("precharge", "PrechargeBar"),
                ("setting", "SettingBar"),
                ("outDn", "ExhaustDNmm"),
                ("full", "FullOpenBar"),
                ("cd", "Cd"),
                ("exponent", "Exponent"),
            ):
                if key in d:
                    obj["LM.Guard." + target] = d[key]
            obj["LM.Guard.PeakLps"] = d["performance"]["peakLps"]
        color = (0.16, 0.26, 0.31, 1) if branch else colors[kind]
        mat = bpy.data.materials.new(label)
        mat.diffuse_color = obj.color = color
        mesh.materials.append(mat)


def report(obj, row, stamp):
    if PLAN not in obj:
        return
    p = json.loads(obj[PLAN])
    row["protection"] = dict(
        before=p["before"],
        after=p["after"],
        limits=p["limits"],
        flags=p["flags"],
        warnings=[FLAGS[k] for k in p["flags"]],
        devices=p["devices"],
        placed=bool(p.get("assembly")),
        stale=stamp != p["stamp"] or not current(obj, p),
    )


def current(obj, p):
    source = json.loads(obj.get(cad_water.TRANSIENT, "{}"))
    return p["stamp"] == source.get("network") and p.get("csv") == source.get("csv")


def draw(box, obj):
    card = box.box()
    card.label(text="Golpe de ariete", icon="MOD_FLUIDSIM")
    if PLAN not in obj:
        card.operator("lumora.guard_size", icon="DRIVER_DISTANCE")
        return
    p = json.loads(obj[PLAN])
    for label, name in (("Antes", "before"), ("Con protecciones", "after")):
        s = p[name]
        card.label(text=f"{label} · {s['low']:.3f} / {s['high']:.3f} bar")
        card.label(text=f"{s['cavitating']} piezas con cavitación · {s['collapses']} colapsos")
    for d in p["devices"]:
        item = card.box()
        item.label(text=NAMES[d["kind"]] + f" · DN {d['dn']}")
        item.label(text=f"{d['hostName']} · {100 * d['station']:.0f} %")
        if "liters" in d:
            item.label(text=f"{d['liters']} L · Precarga {d['precharge']:.3f} bar")
        elif "setting" in d:
            item.label(text=f"Tarado {d['setting']:.3f} bar · {d['performance']['dischargeL']:.3f} L")
        else:
            item.label(text=f"Salida DN {d['outDn']} · Aire máx. {d['performance']['peakAirL']:.3f} L")
        item.label(text=f"Caudal pico {d['performance']['peakLps']:.3f} L/s")
    if not current(obj, p):
        card.label(text="Comparación desactualizada", icon="ERROR")
    else:
        for code in p["flags"]:
            card.label(text=FLAGS[code], icon="ERROR")
        if not p["flags"]:
            card.label(text="Dentro de límites en esta maniobra", icon="CHECKMARK")
    if p.get("assembly"):
        card.operator("lumora.guard_remove", icon="TRASH")
    else:
        if current(obj, p):
            card.operator("lumora.guard_place", icon="ADD")
        card.operator("lumora.guard_size", text="Volver a dimensionar")
        card.operator("lumora.guard_remove", text="Descartar propuesta")


def _error(op, exc):
    op.report({"WARNING"}, cad_water.MESSAGES.get(str(exc), "Revisa la red y los equipos de protección"))
    return {"CANCELLED"}


class LUMORA_OT_guard_size(bpy.types.Operator):
    bl_idname = "lumora.guard_size"
    bl_label = "Dimensionar protecciones"
    bl_description = "Usar la última maniobra de red y verificar los tamaños antes de crear equipos"
    bl_options = {"REGISTER", "UNDO"}

    tank: bpy.props.BoolProperty(name=NAMES["TANK"], default=True)
    relief: bpy.props.BoolProperty(name=NAMES["RELIEF"], default=True)
    air: bpy.props.BoolProperty(name=NAMES["AIR"], default=True)
    tank_host: bpy.props.StringProperty(name="Tubería del tanque")
    relief_host: bpy.props.StringProperty(name="Tubería del alivio")
    air_host: bpy.props.StringProperty(name="Tubería de la ventosa")
    tank_at: bpy.props.FloatProperty(name="Posición (%)", default=25, min=2, max=98)
    relief_at: bpy.props.FloatProperty(name="Posición (%)", default=55, min=2, max=98)
    air_at: bpy.props.FloatProperty(name="Posición (%)", default=80, min=2, max=98)
    lower: bpy.props.FloatProperty(name="Mínima admisible (bar)", default=-0.15, precision=3)
    upper: bpy.props.FloatProperty(name="Máxima admisible (bar)", default=4, min=0.01, precision=3)
    precharge: bpy.props.FloatProperty(name="Precarga (bar) · 0 automática", default=0, min=0, precision=3)
    setting: bpy.props.FloatProperty(name="Tarado (bar) · 0 automático", default=0, min=0, precision=3)
    exponent: bpy.props.FloatProperty(name="Exponente politrópico", default=1.2, min=1, max=1.4)
    margin: bpy.props.FloatProperty(name="Factor de reserva", default=1.25, min=1, max=3)
    cd: bpy.props.FloatProperty(name="Coeficiente de descarga", default=0.65, min=0.1, max=1)

    @classmethod
    def poll(cls, ctx):
        return ctx.mode == "OBJECT" and cad_live._routable(ctx.active_object)

    def invoke(self, ctx, event):
        if cad_water.TRANSIENT not in ctx.active_object:
            return _error(self, ValueError("protectFirst"))
        for k in ("tank", "relief", "air"):
            setattr(self, k + "_host", ctx.active_object.name)
        return ctx.window_manager.invoke_props_dialog(self, width=510)

    def draw(self, ctx):
        ui = self.layout
        ui.label(text="Último transitorio · Presiones manométricas", icon="GRAPH")
        row = ui.row(align=True)
        row.prop(self, "lower")
        row.prop(self, "upper")
        for k in ("tank", "relief", "air"):
            box = ui.box()
            box.prop(self, k)
            if getattr(self, k):
                row = box.row()
                row.prop_search(self, k + "_host", ctx.scene, "objects", text="")
                row.prop(self, k + "_at")
                if k == "tank":
                    box.prop(self, "precharge")
                    box.prop(self, "exponent")
                if k == "relief":
                    box.prop(self, "setting")
        ui.prop(self, "margin")
        ui.prop(self, "cd")
        ui.label(text="Ventosa en punto alto · mínima negativa para admisión")
        ui.label(text="Predimensionamiento · Verifica curvas y ubicación", icon="INFO")

    def execute(self, ctx):
        try:
            self._obj = obj = ctx.active_object
            objects, key, members, links, stamp, scenario = capture(ctx)
            if json.loads(obj.get(PLAN, "{}")).get("assembly"):
                raise ValueError("protectMissing")
            stations = {}
            for kind in cad_surge_devices.KINDS:
                k = kind.lower()
                if getattr(self, k):
                    name = getattr(self, k + "_host") or obj.name
                    uid = next((u for u, o in objects.items() if o.name == name and u in members), None)
                    if uid is None or len(members[uid]["points"]) != 2:
                        raise ValueError("protectHost")
                    f = getattr(self, k + "_at") / 100
                    site(members[uid], f)
                    stations[kind] = (uid, f)
            self._trial = cad_surge_devices.trials(
                members,
                links,
                scenario,
                key,
                stations,
                self.lower,
                self.upper,
                margin=self.margin,
                cd=self.cd,
                exponent=self.exponent,
                precharge=self.precharge,
                setting=self.setting,
                existing=installed(objects, members),
            )
            self._stamp = stamp
            self._csv = json.loads(obj[cad_water.TRANSIENT])["csv"]
            if bpy.app.background:
                while True:
                    state = self._advance(ctx)
                    if state:
                        return state
            self._timer = ctx.window_manager.event_timer_add(0.05, window=ctx.window)
            ctx.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        except (ValueError, KeyError, ArithmeticError) as exc:
            return _error(self, exc)

    def _advance(self, ctx):
        try:
            next(self._trial)
            return None
        except StopIteration as done:
            p, _, _ = done.value
        if self._obj != ctx.active_object:
            raise ValueError("protectStale")
        objects, uid, members, links, stamp, _ = capture(ctx)
        if stamp != self._stamp or self._csv != json.loads(self._obj[cad_water.TRANSIENT])["csv"]:
            raise ValueError("protectStale")
        spaces = []
        for d in p["devices"]:
            member = members[d["host"]]
            d.update(hostName=objects[d["host"]].name, lift=max(0.28, d["dn"] * 0.003))
            if d["dn"] > member["widthMm"] + 0.1:
                p["flags"].append("diameter")
            pos = site(member, d["station"])
            radius = max(v[1] for v in _profile(d))
            if any((pos - prev).length < radius + r + 0.05 for prev, r in spaces):
                p["flags"].append("clearance")
            spaces.append((pos, radius))
        p.update(stamp=stamp, csv=self._csv, flags=list(dict.fromkeys(p["flags"])))
        cad_live._set(self._obj, PLAN, cad_live._json(p))
        self.report({"WARNING"} if p["flags"] else {"INFO"}, "Propuesta lista · Revisa presiones y tamaños")
        return {"FINISHED"}

    def modal(self, ctx, event):
        if event.type == "ESC":
            self.cancel(ctx)
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"RUNNING_MODAL"}
        try:
            state = self._advance(ctx)
        except (ValueError, KeyError, ArithmeticError, ReferenceError) as exc:
            state = _error(self, exc)
        if state:
            self.cancel(ctx)
            return state
        ctx.workspace.status_text_set("Comprobando protecciones · Esc para cancelar")
        return {"RUNNING_MODAL"}

    def cancel(self, ctx):
        ctx.window_manager.event_timer_remove(self._timer)
        ctx.workspace.status_text_set(None)


class LUMORA_OT_guard_place(bpy.types.Operator):
    bl_idname = "lumora.guard_place"
    bl_label = "Crear equipos y derivaciones"
    bl_description = "Modela las protecciones hidráulicas dimensionadas con sus derivaciones en la red"
    bl_options = {"REGISTER", "UNDO"}

    accept: bpy.props.BoolProperty(name="Crear como propuesta con alertas pendientes")

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_props_dialog(self, width=425)

    def draw(self, ctx):
        p = json.loads(ctx.active_object[PLAN])
        for d in p["devices"]:
            self.layout.label(text=f"{NAMES[d['kind']]} · DN {d['dn']}")
        if p["flags"]:
            for k in p["flags"]:
                self.layout.label(text=FLAGS[k], icon="ERROR")
            self.layout.prop(self, "accept")
        self.layout.label(text="Revit · Incluye los ramales y las tuberías principales")

    def execute(self, ctx):
        obj = ctx.active_object
        created = []
        try:
            p = json.loads(obj[PLAN])
            objects, uid, members, links, stamp, scenario = capture(ctx)
            if p.get("assembly") or not current(obj, p) or stamp != p["stamp"]:
                raise ValueError("protectStale")
            if p["flags"] and not self.accept:
                self.report({"WARNING"}, "Revisa las alertas antes de crear la propuesta")
                return {"CANCELLED"}
            specs = [*installed(objects, members), *p["devices"]]
            result = cad_network_surge.simulate(members, links, **scenario, protections=specs)
            group = uuid4().hex
            for d in p["devices"]:
                geometry(ctx, objects[d["host"]], members[d["host"]], d, group, created)
            _, text = cad_water.store_result(
                objects,
                stamp,
                scenario["events"],
                obj.name,
                result,
                scenario["wave"],
                scenario["duration"],
                p["limits"][1],
                scenario["atmosphere"],
                scenario["vapor_pressure"],
            )
            p.update(assembly=group, csv=text.name)
            cad_live._set(obj, PLAN, cad_live._json(p))
            ctx.view_layer.update()
            cad_live.sync(ctx.scene, obj[cad_live.BATCH])
            return {"FINISHED"}
        except (KeyError, ValueError, RuntimeError, ArithmeticError) as exc:
            for part in created:
                bpy.data.objects.remove(part, do_unlink=True)
            return _error(self, exc)


class LUMORA_OT_guard_remove(bpy.types.Operator):
    bl_idname = "lumora.guard_remove"
    bl_label = "Retirar protecciones generadas"
    bl_description = "Elimina los equipos de protección generados por Lumora. Revisa la red antes de recalcular"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        obj = ctx.active_object
        p = json.loads(obj[PLAN])
        if p.get("assembly"):
            parts = [o for o in ctx.scene.objects if o.get(ASSEMBLY) == p["assembly"]]
            expected = {(d["kind"], role) for d in p["devices"] for role in ("BODY", "BRANCH")}
            actual = {(o.get("LM.Guard.Device"), o.get("LM.Guard.Part")) for o in parts}
            if (
                not actual <= expected
                or len(actual) != len(parts)
                or any(o.library or len(o.users_scene) > 1 for o in parts)
            ):
                self.report(
                    {"WARNING"}, "Revisa copias o vínculos de las protecciones antes de retirar el conjunto"
                )
                return {"CANCELLED"}
            for part in parts:
                bpy.data.objects.remove(part, do_unlink=True)
            current_csv = json.loads(obj.get(cad_water.TRANSIENT, "{}")).get("csv")
            for item in ctx.scene.objects:
                if (
                    item.get(cad_live.BATCH) == obj[cad_live.BATCH]
                    and cad_water.TRANSIENT in item
                    and json.loads(item[cad_water.TRANSIENT]).get("csv") in (p["csv"], current_csv)
                ):
                    cad_live._set(item, cad_water.TRANSIENT, None)
        cad_live._set(obj, PLAN, None)
        cad_live.sync(ctx.scene, obj[cad_live.BATCH])
        return {"FINISHED"}
