"""Native Lumora assistant. The web session can only return a draft, never confirm one."""
import json
import re
from time import monotonic
from uuid import uuid4

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from . import bim, rebar_panel as bars, rebar_preview as preview, scene_edit as edit
from .link import LinkError
from . import guided_rebar as specs, native_controls as controls, floor_guide

# Do not save questions, account bindings, replies or approvals in the .blend.
CHANNEL = {}
RUN = {}
ERRORS = {
    "AI_SELECTION_CHANGED": "Cambió la selección, la geometría o el cursor. Cancela y vuelve a iniciar la guía.",
    "AI_INVALID_EDITS": "La propuesta no es válida o un eje está bloqueado. Revisa los objetos y vuelve a pedirla.",
    "AI_EDIT_FAILED": "No se completó la edición. Revisa la consola de Blender.",
    "AI_OBJECT_MODE": "Cambia a modo Objeto para continuar.",
    "AI_READ_ONLY_SELECTION": "La selección contiene una pieza de solo lectura.",
    "AI_SELECTION_LIMIT": "Selecciona hasta 41 objetos.",
}
TARGETS = {"OBJECT", "SELECT", "MESH", "CLASS", "HOST", "ARM", "DRAW", "MANUAL", *controls.LABELS}


def update_preview(_opt, ctx):
    if RUN.get("stage") == "arm" and "draft" in preview.LIVE:
        preview.LIVE["draft"] = draft(ctx)
        preview.option_changed(_opt, ctx)


class GuideOptions(bpy.types.PropertyGroup):
    expanded: BoolProperty(name="Guía IA", description="Trabaja paso a paso sobre la selección de Blender",
                           options={"SKIP_SAVE"})
    mode: EnumProperty(items=[
        ("rebar", "Armar", "Revisar barras, estribos o mallas del anfitrión activo"),
        ("floor", "Planta", "Reconocer anfitriones y revisar el armado por niveles"),
        ("draw", "Dibujar", "Crear en el cursor 3D o modificar objetos seleccionados"),
        ("coach", "Ayuda", "Pedir instrucciones sobre las herramientas instaladas"),
    ], options={"SKIP_SAVE"})
    floor_selected: BoolProperty(name="Solo selección visible", options={"SKIP_SAVE"})
    floor_all: BoolProperty(name="Enviar todos los niveles a la IA", options={"SKIP_SAVE"})
    floor_details: BoolProperty(name="Mostrar parámetros", options={"SKIP_SAVE"})
    floor_prompt: StringProperty(name="Criterios", description="Anota las medidas de los planos por clase o nivel",
                                 maxlen=2000, options={"SKIP_SAVE"})
    prompt: StringProperty(name="Instrucción", maxlen=2000, options={"SKIP_SAVE"},
                           description="Describe lo que quieres hacer. La consulta se envía al pulsar Pedir a la IA")
    acknowledged: BoolProperty(name="He comprobado este paso", options={"SKIP_SAVE"})
    native_target: EnumProperty(name="Control", items=[(k, label, "Localizar en Blender · " + label)
                                for k, label in controls.LABELS.items()], options={"SKIP_SAVE"})
    for key in dict.fromkeys(k for groups in specs.STEPS.values() for group in groups for k in group):
        label, low, high = specs.FIELDS[key]
        if key in bars.SWITCHES:
            __annotations__[key] = BoolProperty(name=label, description=specs.TIPS[key], default=bool(specs.DEFAULTS[key]),
                                                 update=update_preview, options={"SKIP_SAVE"})
        else:
            __annotations__[key] = IntProperty(name=label, description=specs.TIPS[key], min=low, max=high,
                                               default=specs.DEFAULTS[key], update=update_preview, options={"SKIP_SAVE"})
    for i in range(8):
        __annotations__["answer" + str(i)] = StringProperty(maxlen=120, options={"SKIP_SAVE"})
    del key, label, low, high, i


def options(ctx):
    return ctx.window_manager.lumora_guide


def reset(ctx, notice=""):
    controls.sync(ctx)
    if "draft" in preview.LIVE:
        preview.clear()
    RUN.clear()
    RUN["notice"] = notice
    if hasattr(ctx.window_manager, "lumora_guide"):
        opt = options(ctx)
        opt.acknowledged = False
        for i in range(8):
            setattr(opt, "answer" + str(i), "")
    preview.redraw(ctx)


@persistent
def disconnect(*_):
    CHANNEL.clear()
    if RUN.get("online") and RUN.get("floor"):
        floor_guide.stop(bpy.context, "Sesión desconectada. Revisa los borradores recibidos.")
    elif RUN.get("online"):
        reset(bpy.context, "La sesión cambió. Vuelve a conectar la guía.")


@persistent
def clear(*_):
    reset(bpy.context)


def install(enabled):
    for event, handler in [(bpy.app.handlers.load_pre, disconnect), (bpy.app.handlers.load_pre, clear),
                           (bpy.app.handlers.undo_pre, clear), (bpy.app.handlers.redo_pre, clear)]:
        if handler in event:
            event.remove(handler)
        if enabled:
            event.append(handler)
    if enabled:
        bpy.types.WindowManager.lumora_guide = PointerProperty(type=GuideOptions, options={"SKIP_SAVE"})
    else:
        controls.sync(bpy.context)
        CHANNEL.clear()
        RUN.clear()
        del bpy.types.WindowManager.lumora_guide


def connected():
    return bool(CHANNEL and monotonic() < CHANNEL["until"])


def connect(_message):
    disconnect()
    CHANNEL.update(key=uuid4().hex, until=monotonic() + 30)
    options(bpy.context).expanded = True
    preview.redraw(bpy.context)
    return {"session": CHANNEL["key"]}


def channel(message):
    if not connected() or message.get("session") != CHANNEL["key"]:
        raise LinkError("GUIDE_EXPIRED")
    CHANNEL["until"] = monotonic() + (180 if RUN.get("stage") == "waiting" else 30)


def poll(message):
    channel(message)
    if RUN.get("stage") != "waiting" or RUN.get("claimed"):
        return {}
    if monotonic() > RUN["until"]:
        if RUN.get("floor"):
            floor_guide.stop(bpy.context, "La consulta caducó. Se conservan las propuestas recibidas.")
        else:
            reset(bpy.context, "La consulta caducó. Inténtalo de nuevo.")
        return {}
    RUN["claimed"] = True
    return RUN["request"]


def close(message):
    channel(message)
    disconnect()
    return {}


def selected(ctx, host=False):
    objects = edit._selection(ctx, allow_empty=True)
    if host and (len(objects) != 1 or objects[0] != ctx.active_object or objects[0].type != "MESH"):
        raise ValueError("Selecciona un solo anfitrión rectangular en modo Objeto.")
    return objects


def stamp(ctx, objects):
    return (edit._state(ctx, objects), edit._placement(ctx), edit._uid(ctx.active_object) if ctx.active_object else None)


def guard(ctx):
    ctx.view_layer.update()
    objects = selected(ctx)
    if stamp(ctx, objects) != RUN["stamp"]:
        raise LinkError("AI_SELECTION_CHANGED")
    if "host" in RUN:
        current = edit._rebar_option(ctx, objects)
        if current != RUN["host"] or objects[0].get(bars.KEY) != RUN["saved"]:
            raise LinkError("AI_SELECTION_CHANGED")
        if (bars.recognize(objects[0], ctx, guided=True) != RUN["shape"]
                or specs.settings(ctx, objects[0], current["kind"]) != RUN["spec"]):
            raise LinkError("AI_SELECTION_CHANGED")
    return objects


def start(ctx, online):
    opt = options(ctx)
    mode = opt.mode if online else "rebar"
    prompt = opt.prompt.strip()
    if online and (not connected() or len(prompt) < 3):
        raise ValueError("Conecta la guía en Lumora y escribe tu petición.")
    objects = selected(ctx, mode == "rebar")
    ctx.view_layer.update()
    snapshot = stamp(ctx, objects)
    guide = {"mode": mode}
    data = {}
    if mode == "rebar":
        obj = objects[0]
        shape = bars.recognize(obj, ctx, guided=True)
        if obj.get(bars.TAG):
            raise ValueError("Selecciona el anfitrión de hormigón.")
        spec = specs.settings(ctx, obj, shape[0]["kind"])
        host = edit._rebar_option(ctx, objects)
        if not host:
            raise ValueError("Revisa la clase y el armado guardado del anfitrión.")
        if obj.library or len(obj.users_scene) != 1:
            raise ValueError("Usa un anfitrión local de una sola escena.")
        data = dict(shape=shape, host=host, saved=obj.get(bars.KEY), spec=spec)
        guide["host"] = {"kind": host["kind"], "size": host["size"],
                         "values": [{"key": k, "value": v} for k, v in host["values"].items()]}
    elif mode == "coach":
        guide["tools"] = edit._tools()
        guide["nativeControls"] = True
        host = edit._rebar_option(ctx, objects)
        guide["hostKind"] = host["kind"] if host else None
    reset(ctx)
    opt.expanded = True
    RUN.update(data, stamp=snapshot, online=online, mode=mode, prompt=prompt, step=0)
    if online:
        RUN["request"] = {"instruction": prompt, "guidance": guide,
                          "objects": [edit._describe(o, edit._unit(ctx)) for o in objects]}
        wait()
    else:
        arm(ctx, [])


def wait():
    RUN.update(stage="waiting", claimed=False, until=monotonic() + 150)
    RUN["request"]["requestId"] = uuid4().hex


def arm(ctx, changes):
    opt = options(ctx)
    values = dict(RUN["host"]["values"])
    seen = set()
    for change in changes:
        key, value = change["key"], change["value"]
        if key not in values or key in seen or type(value) is not int:
            raise LinkError("AI_INVALID_EDITS")
        if not specs.valid(key, value):
            raise LinkError("AI_INVALID_EDITS")
        seen.add(key)
        values[key] = value
    for k, v in values.items():
        if not specs.valid(k, v):
            raise ValueError("Revisa el valor de " + specs.FIELDS[k][0])
        setattr(opt, k, bool(v) if k in bars.SWITCHES else v)
    RUN.update(stage="arm", step=0)


def draft(ctx):
    opt = options(ctx)
    return {**RUN["spec"], **{specs.name(k): int(getattr(opt, k)) for k in RUN["host"]["values"]}}


def from_web(ctx, values):
    if RUN.get("stage") and not RUN.get("web"):
        return {"issue": "Finaliza o cancela la guía de Blender antes de iniciar otra propuesta."}
    reset(ctx)
    try:
        start(ctx, False)
        arm(ctx, [{"key": k, "value": v} for k, v in values.items()])
        for _ in range(3):
            advance(ctx)
        RUN["web"] = True
        return {"native": True, "bars": RUN["count"], "ties": RUN["ties"], "details": RUN["details"]}
    except (KeyError, ValueError, RuntimeError, TypeError, LinkError) as exc:
        issue = explain(exc)
        reset(ctx, issue)
        return {"issue": issue}


def cage(ctx, spec):
    if RUN["host"]["kind"] == "IfcWall":
        if not specs.valid("wall_tie", spec["tie"]):
            raise ValueError("Elige un diámetro comercial para los cercos.")
        if spec["spacing"] < 2 * spec["pitch"] or spec["spacing"] % spec["pitch"]:
            raise ValueError("El paso de alma debe ser múltiplo del paso de cercos y al menos el doble.")
    layout = bars.steel.layout(RUN["shape"][0], spec)
    if bars.count(layout) > 30000:
        raise ValueError("Divide el lote en menos de 30 000 barras.")
    return layout


def model_plan(ctx):
    state, placement, _ = RUN["stamp"]
    return edit.check_plan(ctx, state, placement, RUN["operations"], RUN["assemblies"])


def text(value, limit=600):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise LinkError("AI_INVALID_EDITS")
    return value.strip()


def receive(ctx, reply):
    guard(ctx)
    opt = options(ctx)
    RUN["summary"] = text(reply["summary"].replace("\n", " "), 1200)
    changes, groups = reply.get("operations", []), reply.get("assemblies", [])
    if (RUN["mode"] != "draw" or "fields" in reply) and (changes or groups):
        raise LinkError("AI_INVALID_EDITS")
    if RUN["mode"] == "coach":
        steps = reply["checkpoints"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
            raise LinkError("AI_INVALID_EDITS")
        for index, item in enumerate(steps):
            if (item["target"] not in TARGETS
                    or (index < len(steps) - 1 and item["target"] in {"DRAW", "ARM"})):
                raise LinkError("AI_INVALID_EDITS")
            text(item["instruction"], 240)
        RUN.update(stage="coach", checkpoints=steps)
        controls.sync(ctx, steps[0]["target"])
    elif RUN["mode"] == "rebar":
        arm(ctx, reply["changes"])
    elif "fields" in reply:
        fields = reply["fields"]
        if not isinstance(fields, list) or not 1 <= len(fields) <= 8 or "fields" in RUN:
            raise LinkError("AI_INVALID_EDITS")
        for i, field in enumerate(fields):
            text(field["label"], 80)
            text(field["hint"], 180)
            if field["unit"] not in ("mm", "cm", "m", "°", "%", "count", "text"):
                raise LinkError("AI_INVALID_EDITS")
            setattr(opt, "answer" + str(i), text(field["suggested"], 120))
        RUN.update(stage="fields", fields=fields)
    elif changes or groups:
        if any(isinstance(g, dict) and ("motion" in g or "rig" in g
               or any(isinstance(p, dict) and "portrait" in p for p in g.get("parts", []))) for g in groups):
            raise LinkError("AI_INVALID_EDITS")
        RUN.update(operations=changes, assemblies=groups)
        objects = model_plan(ctx)
        details = [describe(op, objects) for op in changes]
        for group in groups:
            origin = objects[group["anchorId"]].name if "anchorId" in group else "cursor 3D"
            details.append(f"{group['name']} · {origin} + {group['offset']} m")
            for part in group["parts"]:
                size = " × ".join(map(str, part["size"]))
                detail = (f"{part['name']} · {part['shape']} · {size} m · posición {part['position']} m"
                          f" · giro {part['rotation']}°")
                if "material" in part:
                    detail += " · " + part["material"]["color"]
                if "bevel" in part:
                    detail += f" · bisel {part['bevel']} m"
                details.append(detail)
        notes = reply.get("notes", [])
        if not isinstance(notes, list) or len(notes) > 8:
            raise LinkError("AI_INVALID_EDITS")
        RUN.update(stage="edits", details=details, notes=[text(n.replace("\n", " "), 320) for n in notes])
    else:
        reset(ctx, RUN["summary"])


def reply(message):
    channel(message)
    if (RUN.get("stage") != "waiting" or not RUN["claimed"] or message.get("requestId") != RUN["request"]["requestId"]
            or monotonic() > RUN["until"]):
        raise LinkError("GUIDE_EXPIRED")
    ctx = bpy.context
    if RUN.get("floor"):
        return floor_guide.reply(ctx, message)
    try:
        if message.get("error"):
            reset(ctx, "No se obtuvo una propuesta. Consulta el aviso en Lumora y vuelve a intentarlo.")
        else:
            receive(ctx, message["plan"])
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError, LinkError) as exc:
        reset(ctx, explain(exc))
        raise LinkError("AI_INVALID_EDITS") from exc
    preview.redraw(ctx)
    return {"received": True}


HANDLERS = {"guideConnect": connect, "guidePoll": poll, "guideReply": reply, "guideClose": close}


def describe(op, objects):
    name = objects[op["targetId"]].name
    action = op["action"]
    if action == "MOVE":
        return f"{name} · Desplazar {op['meters']} m"
    if action == "ROTATE":
        return f"{name} · Girar {op['degrees']}°"
    if action == "SCALE":
        return f"{name} · Escalar por {op['factors']}"
    if action == "RENAME":
        return f"{name} → {op['name']}"
    if action == "BEVEL":
        return f"{name} · Bisel de {op['meters']} m · {op['segments']} segmentos"
    return f"{name} · Material {op['color']} · rugosidad {op['roughness']} · metálico {op['metallic']}"

def explain(exc):
    if isinstance(exc, LinkError):
        return ERRORS.get(exc.code, "Revisa el mensaje en Lumora y vuelve a intentarlo.")
    if isinstance(exc, (ValueError, RuntimeError)):
        return str(exc)
    return "La respuesta no corresponde a esta propuesta. Vuelve a intentarlo."


def check_target(ctx, target):
    if target in controls.LABELS:
        return controls.check(ctx, target, options(ctx).acknowledged)
    if ctx.mode != "OBJECT":
        raise ValueError("Cambia a modo Objeto.")
    if target == "MANUAL" and not options(ctx).acknowledged:
        raise ValueError("Este paso necesita tu comprobación manual.")
    if target == "SELECT" and not selected(ctx):
        raise ValueError("Selecciona al menos una pieza.")
    if target in {"MESH", "HOST", "ARM", "CLASS"}:
        objects = selected(ctx)
        if len(objects) != 1 or ctx.active_object != objects[0] or objects[0].type != "MESH":
            raise ValueError("Selecciona una sola malla activa.")
        if target == "CLASS" and bim.current(objects[0])[0] == "IfcBuildingElementProxy":
            raise ValueError("Define una clase en Datos BIM y comprueba de nuevo.")
        if target in {"HOST", "ARM"} and not edit._rebar_option(ctx, objects):
            raise ValueError("Selecciona una viga, columna, losa, zapata o muro de corte rectangular.")


def advance(ctx):
    opt = options(ctx)
    stage = RUN["stage"]
    step = RUN["step"]
    if stage == "coach":
        target = RUN["checkpoints"][step]["target"]
        check_target(ctx, target)
        opt.acknowledged = False
        if target == "ARM":
            start(ctx, False)
            return
        if target == "DRAW":
            opt.mode = "draw"
            opt.prompt = ""
            reset(ctx, "Describe la pieza o el cambio que quieres proponer.")
            return
        if step + 1 == len(RUN["checkpoints"]):
            reset(ctx, "Guía completada.")
            return
    else:
        objects = guard(ctx)
        if stage == "fields":
            answers = []
            for i, field in enumerate(RUN["fields"]):
                value = getattr(opt, "answer" + str(i)).strip()
                number = value.replace(",", ".")
                unit = field["unit"]
                if (not value or not value.isprintable() or (unit != "text" and
                    (not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", number) or abs(float(number)) > 1e6
                     or (unit == "count" and (float(number) < 0 or not float(number).is_integer()))))):
                    raise ValueError("Corrige el campo " + field["label"] + " sin escribir la unidad.")
                answers.append(dict(label=field["label"], unit=unit, value=value))
            if not connected():
                raise ValueError("Vuelve a conectar la guía en Lumora.")
            RUN["request"]["guidance"]["answers"] = answers
            wait()
            return
        if stage == "arm":
            spec = draft(ctx)
            if step == 0:
                preview.start(ctx, objects[0])
                preview.LIVE["draft"] = spec
            elif step == 1:
                specs.check_first(RUN["shape"][0], spec)
            elif step == 2:
                layout = cage(ctx, spec)
                preview.start(ctx, objects[0])
                preview.LIVE["draft"] = spec
                if not preview.refresh(ctx, objects[0]):
                    issue = preview.LIVE.get("error", "No se pudo dibujar el armado.")
                    raise ValueError(issue)
                RUN.update(count=bars.count(layout), ties=len(layout["stations"]), checked=spec,
                           details=specs.details(layout))
                RUN["stage"] = "review"
        elif stage == "edits":
            model_plan(ctx)
            if (step + 1) * 5 >= len(RUN["details"]):
                RUN["stage"] = "review"
        else:
            raise ValueError("Vuelve a iniciar la guía.")
    RUN["step"] += 1
    RUN["approval"] = uuid4().hex


def verify(ctx):
    if RUN.get("stage") != "review":
        raise ValueError("Completa primero los pasos de revisión.")
    objects = guard(ctx)
    if RUN["mode"] == "rebar":
        spec = draft(ctx)
        if (spec != RUN["checked"] or spec != preview.LIVE.get("draft")
                or not preview.active(ctx, objects[0])):
            raise ValueError("Cambió la propuesta. Vuelve al paso anterior y revisa la vista 3D.")
        cage(ctx, spec)
        return objects[0]
    return model_plan(ctx)


def summary():
    if RUN["mode"] == "rebar":
        suffix = " · reemplaza el armado anterior" if RUN["saved"] else ""
        if RUN["host"]["inferred"]:
            suffix += " · asigna " + RUN["host"]["kind"]
        return f"{RUN['shape'][0]['name']} · {RUN['count']} piezas{suffix}"
    return f"{len(RUN['operations'])} cambios · {sum(len(g['parts']) for g in RUN['assemblies'])} piezas nuevas"


class LUMORA_OT_guide_confirm(bpy.types.Operator):
    bl_idname = "lumora.guide_confirm"
    bl_label = "Confirmar cambios en el modelo"
    bl_description = "Volver a validar la selección y aplicar únicamente la propuesta revisada"
    bl_options = {"UNDO", "INTERNAL"}
    token: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, ctx, _event):
        try:
            verify(ctx)
            self.token = RUN["approval"]
            return ctx.window_manager.invoke_props_dialog(self, width=390, confirm_text="Aplicar al modelo")
        except (ValueError, RuntimeError, LinkError) as exc:
            self.report({"WARNING"}, explain(exc))
            return {"CANCELLED"}

    def draw(self, ctx):
        from .structural_panel import _line
        if RUN.get("approval") == self.token:
            _line(self.layout, summary(), "QUESTION")
            if RUN["mode"] == "rebar":
                for detail in RUN["details"]:
                    _line(self.layout, detail)
            _line(self.layout, "Se modificará el modelo activo. Puedes deshacer con Ctrl+Z.")
        else:
            self.layout.label(text="Propuesta caducada", icon="ERROR")

    def execute(self, ctx):
        if not self.token or self.token != RUN.get("approval"):
            return {"CANCELLED"}
        try:
            target = verify(ctx)
            note = summary()
            if RUN["mode"] == "rebar":
                if target.library or not target.users_collection or len(target.users_scene) != 1:
                    raise ValueError("Usa un anfitrión local de una sola escena.")
                old = bars.children(target)
                layout = cage(ctx, RUN["checked"])
                made = bars.place(target, layout, RUN["shape"][1], ctx.scene.unit_settings.scale_length)
                try:
                    target[bars.KEY] = json.dumps(layout["options"])
                    if RUN["host"]["inferred"]:
                        bim.assign_host_class(target, RUN["host"]["kind"])
                except Exception:
                    bars.remove(made)
                    if RUN["saved"] is not None:
                        target[bars.KEY] = RUN["saved"]
                    elif bars.KEY in target:
                        del target[bars.KEY]
                    raise
                bars.remove(old)
            else:
                edit.execute_plan(target, RUN["operations"], RUN["assemblies"])
            reset(ctx, "Aplicado · " + note + ". Ctrl+Z para deshacer.")
            return {"FINISHED"}
        except (ValueError, RuntimeError, LinkError) as exc:
            self.report({"WARNING"}, explain(exc))
            return {"CANCELLED"}


class LUMORA_OT_guide_hint(bpy.types.Operator):
    bl_idname = "lumora.guide_hint"
    bl_label = "Ayuda de este campo"
    bl_description = "Mostrar u ocultar la explicación del campo resaltado"
    bl_options = {"INTERNAL"}
    field: StringProperty(options={"SKIP_SAVE"})

    def execute(self, ctx):
        if self.field not in specs.TIPS:
            return {"CANCELLED"}
        RUN["hint"] = self.field if RUN.get("hint") != self.field else None
        preview.redraw(ctx)
        return {"FINISHED"}


class LUMORA_OT_guide_step(bpy.types.Operator):
    bl_idname = "lumora.guide_step"
    bl_label = "Guía IA de Lumora"
    bl_description = "Validar la selección y avanzar por los controles de la propuesta sin aplicar cambios"
    bl_options = {"INTERNAL"}
    action: EnumProperty(items=[(v, v, "") for v in ("START", "ASK", "NEXT", "BACK", "CANCEL", "SHOW")])

    def execute(self, ctx):
        RUN.pop("error", None)
        try:
            if RUN.get("floor"):
                return {"CANCELLED"}
            if self.action == "CANCEL":
                reset(ctx, "Propuesta descartada.")
            elif self.action == "SHOW" and not RUN.get("stage"):
                target = options(ctx).native_target
                reset(ctx)
                RUN.update(stage="coach", mode="coach", step=0,
                           checkpoints=[{"target": target, "instruction": controls.LABELS[target]}])
            elif self.action in ("START", "ASK"):
                if RUN.get("stage"):
                    raise ValueError("Finaliza o cancela la guía actual.")
                start(ctx, self.action == "ASK")
            elif self.action == "BACK":
                if not RUN.get("step") or RUN["stage"] not in {"arm", "edits", "coach", "review"}:
                    return {"CANCELLED"}
                if RUN["stage"] == "review":
                    if RUN["mode"] == "rebar":
                        preview.start(ctx, guard(ctx)[0])
                        preview.LIVE["draft"] = draft(ctx)
                        RUN["stage"] = "arm"
                    else:
                        RUN["stage"] = "edits"
                if RUN["stage"] == "arm" and RUN["step"] == 1 and "draft" in preview.LIVE:
                    preview.clear()
                RUN.pop("approval", None)
                RUN.pop("web", None)
                options(ctx).acknowledged = False
                RUN["step"] -= 1
            elif RUN.get("stage") in ("arm", "edits", "fields", "coach"):
                advance(ctx)
            else:
                return {"CANCELLED"}
            if RUN.get("stage") == "coach":
                controls.sync(ctx, RUN["checkpoints"][RUN["step"]]["target"])
            preview.redraw(ctx)
            return {"FINISHED"}
        except (TypeError, KeyError, ValueError, RuntimeError, LinkError) as exc:
            RUN["error"] = explain(exc)
            preview.redraw(ctx)
            return {"CANCELLED"}


def draw(ui, ctx):
    from .structural_panel import _line
    opt = options(ctx)
    ui.prop(opt, "expanded", icon="HELP", toggle=True, text="Guía IA · paso a paso")
    if not opt.expanded:
        return
    box = ui.box()
    stage = RUN.get("stage")
    if RUN.get("floor"):
        floor_guide.draw(box, ctx, _line)
        return
    obj = ctx.active_object
    objects = ctx.selected_objects
    if obj and obj.select_get():
        _line(box, f"{len(objects)} en selección · {obj.name}", "RESTRICT_SELECT_OFF")
        if obj.type == "MESH":
            host = RUN.get("host")
            if host and RUN["stamp"][2] == edit._uid(obj):
                dims = " × ".join(f"{v:g}" for v in host["size"])
                _line(box, f"{host['kind']} · {dims} mm")
            else:
                dims = " × ".join(f"{v * edit._unit(ctx):.3g}" for v in obj.dimensions)
                _line(box, f"{bim.current(obj)[0]} · {dims} m (local)")
    else:
        _line(box, "Sin pieza activa · cursor 3D para crear.", "PIVOT_CURSOR")

    def button(where, action, label, icon="FORWARD", accent=True):
        where.operator("lumora.guide_step", text=label, icon=icon, depress=accent).action = action

    def field(key, label):
        row = box.row(align=True)
        if key in specs.TIPS:
            row.operator("lumora.guide_hint", text="", icon="INFO", depress=True).field = key
        else:
            row.label(text="", icon="TRIA_RIGHT")
        row.alert = bool(RUN.get("error"))
        row.prop(opt, key, text=label)
        if RUN.get("hint") == key:
            _line(box, specs.TIPS[key], "INFO")

    if not stage:
        box.prop(opt, "mode", expand=True)
        if opt.mode == "floor":
            floor_guide.draw(box, ctx, _line)
            return
        if RUN.get("notice"):
            _line(box, RUN["notice"], "INFO")
        if opt.mode == "coach":
            box.prop(opt, "native_target")
            button(box, "SHOW", "Resaltar control de Blender", "RESTRICT_SELECT_OFF")
        if ctx.mode != "OBJECT":
            _line(box, "Cambia a modo Objeto para preparar una propuesta.", "INFO")
            box.operator("object.mode_set", text="Cambiar a modo Objeto", depress=True).mode = "OBJECT"
            return
        if opt.mode == "rebar":
            _line(box, "Viga, columna, losa, zapata o muro de corte macizo. Armado preliminar sujeto a revisión profesional.")
            if obj and obj.type == "MESH":
                if bim.current(obj)[0] == "IfcWall":
                    box.prop(obj.lumora_frame, "shear_wall", text="Es un muro de corte")
                elif bim.current(obj)[0] == "IfcBuildingElementProxy":
                    box.operator("lumora.classify", text="Definir clase BIM", icon="MODIFIER")
            button(box, "START", "Guiar armado local", "MOD_WIREFRAME")
        if connected():
            _line(box, "Sesión de Lumora vinculada", "LINKED")
            field("prompt", "Petición")
            button(box, "ASK", "Pedir a la IA", "LIGHT")
        else:
            _line(box, "Abre Lumora y pulsa Conectar guía. Mantén el panel abierto o minimizado.")
            box.operator("lumora.open_ai", text="Abrir Lumora para conectar", icon="LINKED", depress=True)
    else:
        if stage == "waiting":
            expired = monotonic() > RUN["until"] or not connected()
            _line(box, "Consulta caducada. Cancela y vuelve a pedirla." if expired else "Esperando la respuesta de Lumora…", "TIME")
        else:
            if (RUN.get("stamp") and stage != "coach"
                    and (RUN["stamp"][2] != (edit._uid(obj) if obj else None)
                         or {entry[0] for entry in RUN["stamp"][0][2]} != {edit._uid(o) for o in objects})):
                _line(box, "Cambió la selección. Recupera las piezas originales o cancela la guía.", "ERROR")
            if RUN.get("summary"):
                _line(box, RUN["summary"])
            if stage == "arm":
                draw_arm(box, ctx, field, _line)
            elif stage == "fields":
                _line(box, "Revisa los valores sugeridos antes de continuar.", "INFO")
                for i, item in enumerate(RUN["fields"]):
                    unit = item["unit"]
                    field("answer" + str(i), item["label"] + (f" ({unit})" if unit not in ("text", "count") else ""))
                    _line(box, item["hint"])
            elif stage == "coach":
                point = RUN["checkpoints"][RUN["step"]]
                _line(box, f"Paso {RUN['step'] + 1} de {len(RUN['checkpoints'])} · {point['instruction']}")
                target = point["target"]
                if target in controls.LABELS:
                    path = {"CURSOR": "Vista → Cursor 3D", "DIMENSIONS": "Elemento → Transformación"}.get(
                        target, "Propiedades → Objeto" if target in controls.FIELDS else "Cabecera de la vista 3D")
                    _line(box, path + " · " + controls.LABELS[target], "TRIA_RIGHT")
                    controls.mirror(box, ctx, target)
                    if target in controls.FIELDS:
                        _line(box, "Campo nativo. Si lo editas, el cambio es inmediato.")
                if (target in ("HOST", "ARM", "CLASS") and obj and obj.type == "MESH"
                        and bim.current(obj)[0] == "IfcWall"):
                    box.prop(obj.lumora_frame, "shear_wall", text="Es un muro de corte")
                if target == "MANUAL" or target in controls.FIELDS:
                    field("acknowledged", "He comprobado este paso")
                elif point["target"] == "CLASS":
                    box.operator("lumora.classify", icon="MODIFIER", depress=True)
                elif point["target"] == "OBJECT" and ctx.mode != "OBJECT":
                    box.operator("object.mode_set", text="Modo Objeto", depress=True).mode = "OBJECT"
            elif stage == "edits":
                page = RUN["step"]
                _line(box, f"Revisa los cambios · {page + 1} de {(len(RUN['details']) + 4) // 5}")
                for detail in RUN["details"][page*5:page*5+5]:
                    _line(box, detail, "TRIA_RIGHT")
                if not page:
                    for note in RUN["notes"]:
                        _line(box, note, "INFO")
            elif stage == "review":
                _line(box, summary(), "CHECKMARK")
                if RUN["mode"] == "rebar":
                    for detail in RUN["details"]:
                        _line(box, detail)
                    _line(box, "Inspecciona el armado en 3D. Propuesta preliminar para revisión profesional.")
                box.operator("lumora.guide_confirm", text="Revisar y confirmar", icon="CHECKMARK", depress=True)
            if stage != "review":
                label = "Verificar y continuar"
                if stage == "arm" and RUN["step"] == 2:
                    label = "Verificar y ver en 3D"
                elif stage == "fields":
                    label = "Enviar datos a la IA"
                elif stage == "coach":
                    label = {"ARM": "Guiar armado", "DRAW": "Ir a dibujar"}.get(point["target"], label)
                button(box, "NEXT", label)
        row = box.row(align=True)
        if RUN.get("step"):
            button(row, "BACK", "Anterior", "BACK", False)
        button(row, "CANCEL", "Cancelar", "X", False)
    if RUN.get("error"):
        _line(box, RUN["error"], "ERROR")


def draw_arm(box, ctx, field, line):
    step = RUN["step"]
    host = RUN["host"]
    kind = host["kind"]
    labels = (("Bordes y alma", "Cercos y paso") if kind == "IfcWall" else
              ("Mallas", "Paso y área de acero") if kind in specs.SURFACES else ("Barras", "Estribos"))
    line(box, f"{step+1} / 4 · " + ("Anfitrión", *labels)[step], "CHECKMARK")
    if kind == "IfcWall":
        line(box, "Doble cortina · recubrimiento 40 mm. Para vanos usa Elementos finitos.")
    if step == 0:
        if host["inferred"]:
            line(box, "Clase inferida. Se guardará al confirmar.")
        line(box, "Comprueba el anfitrión y las dimensiones.")
        return
    opt = options(ctx)
    line(box, "Ajusta las medidas en mm. Pulsa el icono azul para ver la ayuda de cada campo.")
    if step == 2 and kind in ("IfcSlab", "IfcFooting"):
        line(box, "Áreas en mm²/m. Con malla superior desactivada deja sus áreas en cero.")
    for key in specs.STEPS[kind][step-1]:
        label = {"start_pitch": "Paso inicial", "end_pitch": "Paso final"}.get(key, specs.FIELDS[key][0])
        field(key, label)
        if key in specs.CHOICES:
            line(box, "Ø mm · " + " / ".join(map(str, specs.CHOICES[key])))
        if getattr(opt, key) != host["values"][key]:
            line(box, f"Anterior · {host['values'][key]}")
    if step == 1 and host["kind"] == "IfcColumn":
        line(box, f"{2*(opt.faces+opt.side)} barras verticales")


CLASSES = (GuideOptions, *floor_guide.CLASSES, LUMORA_OT_guide_hint, LUMORA_OT_guide_step, LUMORA_OT_guide_confirm)
