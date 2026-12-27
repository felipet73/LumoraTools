"""Transient per-level review for Blender. Only the local confirmation operator writes."""
from collections import Counter
from time import monotonic
from uuid import uuid4

import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty

from . import floor_plan as plan, guided_rebar as specs, rebar_preview as preview, scene_edit as edit
from .scene import _bonsai_file

PAGE = 6


def group(state):
    return state["levels"][state["names"][state["index"]]]


def all_rows(state):
    return [r for level in state["levels"].values() for r in level]


def chosen(state, batch):
    rows = group(state)
    return [r for r in rows if r["marked"]] if batch else [rows[state["focus"]]]


def overlay(ctx):
    from .native_guide import RUN
    state = RUN.get("floor")
    if not state or ctx.mode != "OBJECT" or plan.identity(ctx) != state["scene"]:
        return
    rows = group(state)
    for i, row in enumerate(rows):
        if row["done"] or row["issue"] or row["stale"]:
            continue
        try:
            obj = plan.resolve(ctx, row)
            if not obj.visible_get(viewport=ctx.space_data):
                continue
            if tuple(tuple(v) for v in obj.matrix_world) != row["matrix"]:
                continue
            data = None
            focus = i == state["focus"]
            if "gpu" not in row:
                data = preview.geometry(plan.layout(row), row["shape"][1], state["scene"][2],
                                        lines=not focus)
                data[2][:] = (preview.GREEN if focus else preview.BLUE if row["marked"] else preview.ORANGE)
            preview.draw_geometry(row, data)
        except plan.ERRORS:
            # A hidden or replaced object is checked again on confirmation.
            continue


def stop(ctx, message):
    from .native_guide import RUN
    state = RUN["floor"]
    state["notice"] = message
    state.pop("queue", None)
    RUN.pop("request", None)
    RUN.update(stage="floor", online=False)
    preview.redraw(ctx)


def send_next(ctx):
    from . import native_guide as guide
    state = guide.RUN["floor"]
    plan.same_scene(ctx, state)
    while state["queue"]:
        state["batch"] += 1
        pending = []
        ctx.view_layer.update()
        for r in state["queue"].pop(0):
            try:
                pending.append((r, plan.verify(ctx, r)))
            except plan.ERRORS as exc:
                r.update(stale=True, issue=str(exc), marked=False)
        if not pending:
            continue
        state["sent"] = [r for r, _ in pending]
        guide.RUN["request"] = plan.request(state, pending, state["prompt"])
        guide.RUN["online"] = True
        guide.wait()
        return
    stop(ctx, f"IA · {state['processed']} piezas revisadas. Comprueba los avisos y la vista 3D.")


def ask(ctx, state, opt):
    from .native_guide import connected
    if not connected():
        raise ValueError("Conecta la guía desde Lumora.")
    groups = [state["levels"][name] for name in state["names"]] if opt.floor_all else [group(state)]
    queue = []
    for level in groups:
        available = [r for r in level if not r["done"] and not r["stale"]]
        queue.extend(available[i:i+40] for i in range(0, len(available), 40))
    if not queue:
        raise ValueError("No quedan piezas pendientes en el ámbito elegido.")
    prompt = opt.floor_prompt.strip() or "Revisa los anfitriones de hormigón y propón el armado según los ajustes del proyecto."
    state.update(queue=queue, batches=len(queue), batch=0, processed=0, prompt=prompt,
                 requested=sum(map(len, queue)))
    send_next(ctx)


def reply(ctx, message):
    from .native_guide import RUN
    state = RUN["floor"]
    try:
        if message.get("error"):
            raise ValueError("Sin respuesta de IA. Puedes revisar los borradores locales.")
        plan.same_scene(ctx, state)
        ctx.view_layer.update()
        for r in state["sent"]:
            try:
                plan.verify(ctx, r)
            except plan.ERRORS as exc:
                r.update(stale=True, issue=str(exc), marked=False)
                raise ValueError("Cambió " + r["name"] + ". Revisa la planta.") from exc
        plan.receive(state["sent"], message["plan"])
        state["processed"] += len(state["sent"])
        state["version"] = uuid4().hex
        send_next(ctx)
    except plan.ERRORS as exc:
        stop(ctx, f"Lote {state['batch']} sin aplicar · {exc}")
    preview.redraw(ctx)
    return {"received": True}


def locate(ctx, row):
    obj = plan.resolve(ctx, row)
    for selected in ctx.selected_objects:
        selected.select_set(False)
    obj.select_set(True)
    ctx.view_layer.objects.active = obj
    if ctx.area and ctx.area.type == "VIEW_3D":
        region = next((r for r in ctx.area.regions if r.type == "WINDOW"), None)
        if region:
            with ctx.temp_override(region=region):
                bpy.ops.view3d.view_selected()


def action(ctx, op):
    from . import native_guide as guide
    run, opt = guide.RUN, guide.options(ctx)
    act = op.action
    if act == "SCAN" and not run.get("stage"):
        state = plan.scan(ctx, opt.floor_selected)
        guide.reset(ctx)
        preview.clear()
        opt.expanded = True
        run.update(stage="floor", mode="floor", floor=state)
        return
    state = run.get("floor")
    if not state:
        raise ValueError("Lee la planta primero.")
    if act == "CLOSE":
        guide.reset(ctx, "Revisión cerrada. El armado confirmado se conserva.")
        return
    if act == "STOP":
        stop(ctx, "Consulta detenida. Se conservan las propuestas recibidas.")
        return
    if run["stage"] != "floor":
        raise ValueError("Espera la respuesta o detén la consulta.")
    plan.same_scene(ctx, state)
    state.update(version=uuid4().hex, notice="")
    rows = group(state)
    if act == "LEVEL":
        for r in rows:
            r.pop("gpu", None)
        state.update(index=(state["index"]+op.index) % len(state["names"]), page=0, focus=0)
    elif act == "PAGE":
        pages = (len(rows)+PAGE-1)//PAGE
        state["page"] = (state["page"] + op.index) % pages
        rows[state["focus"]].pop("gpu", None)
        state["focus"] = state["page"] * PAGE
        rows[state["focus"]].pop("gpu", None)
    elif act in ("FOCUS", "MARK", "ACTIVE"):
        idx = op.index
        if act == "ACTIVE":
            obj = ctx.active_object
            idx = next((i for i, r in enumerate(rows) if obj and r["id"] == edit._uid(obj)), -1)
        if not 0 <= idx < len(rows):
            raise ValueError("Selecciona un anfitrión de este nivel.")
        r = rows[idx]
        r.pop("gpu", None)
        if act == "MARK":
            if not plan.ready(r):
                raise ValueError("Revisa la pieza antes de marcarla.")
            r["marked"] = not r["marked"]
        else:
            if act == "FOCUS":
                locate(ctx, r)
            rows[state["focus"]].pop("gpu", None)
            state.update(focus=idx, page=idx//PAGE)
    elif act in ("ALL", "NONE", "SELECTED"):
        ids = {edit._uid(o) for o in ctx.selected_objects}
        for r in rows:
            r["marked"] = plan.automatic(r) and (act == "ALL" or (act == "SELECTED" and r["id"] in ids))
            r.pop("gpu", None)
    elif act == "ASK":
        ask(ctx, state, opt)
    elif act == "OMITTED":
        state["omitted"] = (state["omitted"] + 1) % max(1, len(state["issues"]))
    elif act == "REFRESH":
        row = rows[state["focus"]]
        obj = plan.resolve(ctx, row)
        ctx.view_layer.update()
        replacement = plan.inspect(ctx, obj, _bonsai_file()[0])
        if (not replacement or replacement["stamp"][-1] != row["stamp"][-1]
                or abs(replacement["z"] - row["z"]) > .001 or row["done"]):
            raise ValueError("Cambió el nivel o el anfitrión. Cierra la revisión y vuelve a leer la planta.")
        replacement.update(level=row["level"], estimated=row["estimated"])
        rows[state["focus"]] = replacement
        state["notice"] = "Se volvió a leer la pieza. Revisa la nueva propuesta."
    else:
        raise ValueError("Acción de revisión desconocida")


class LUMORA_OT_floor_step(bpy.types.Operator):
    bl_idname = "lumora.floor_step"
    bl_label = "Revisar planta estructural"
    bl_description = "Reconocer o revisar propuestas sin crear barras en el modelo"
    bl_options = {"INTERNAL"}
    action: StringProperty(options={"SKIP_SAVE"})
    index: IntProperty(options={"SKIP_SAVE"})

    def execute(self, ctx):
        from .native_guide import RUN
        RUN.pop("error", None)
        try:
            action(ctx, self)
            preview.redraw(ctx)
            return {"FINISHED"}
        except plan.ERRORS as exc:
            RUN["error"] = str(exc)
            preview.redraw(ctx)
            return {"CANCELLED"}


def checked(token, batch):
    from .native_guide import RUN
    state = RUN.get("floor")
    if not token or not state or state["version"] != token or RUN["stage"] != "floor":
        raise ValueError("Revisa la propuesta actual antes de confirmar.")
    rows = chosen(state, batch)
    if not rows or any(r["done"] or r["stale"] for r in rows):
        raise ValueError("Elige propuestas pendientes.")
    return state, rows


class LUMORA_OT_floor_edit(bpy.types.Operator):
    bl_idname = "lumora.floor_edit"
    bl_label = "Ajustar propuesta de armado"
    bl_description = "Editar el borrador. En lote solo se propagan los campos que cambies para la misma clase"
    bl_options = {"INTERNAL"}
    batch: BoolProperty(options={"SKIP_SAVE"})
    token: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, ctx, _event):
        from .native_guide import RUN, options
        try:
            self.token = RUN["floor"]["version"]
            _, rows = checked(self.token, self.batch)
            if len({r["kind"] for r in rows}) > 1:
                raise ValueError("Ajusta por lotes de la misma clase.")
            for k, v in rows[0]["values"].items():
                setattr(options(ctx), k, bool(v) if k in plan.bars.SWITCHES else v)
            return ctx.window_manager.invoke_props_dialog(self, width=400, confirm_text="Actualizar vista 3D")
        except plan.ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

    def draw(self, ctx):
        from .native_guide import options
        try:
            _, rows = checked(self.token, self.batch)
        except ValueError:
            self.layout.label(text="Propuesta caducada")
            return
        self.layout.label(text=f"{plan.LABEL[rows[0]['kind']]} · {len(rows)} · mm y mm²/m")
        if self.batch:
            self.layout.label(text="Solo se propagarán los cambios respecto a la primera pieza.")
        if rows[0]["held"]:
            self.layout.label(text="Al aceptar confirmas la revisión del aviso de IA.", icon="INFO")
        for keys in specs.STEPS[rows[0]["kind"]]:
            box = self.layout.box()
            for key in keys:
                box.prop(options(ctx), key)
                if key in specs.CHOICES:
                    box.label(text="Ø " + " / ".join(map(str, specs.CHOICES[key])))

    def execute(self, ctx):
        from .native_guide import options
        try:
            state, rows = checked(self.token, self.batch)
            if len({r["kind"] for r in rows}) > 1:
                raise ValueError("Selecciona una sola clase.")
            first = rows[0]["values"]
            delta = {k: int(getattr(options(ctx), k)) for k, v in first.items() if getattr(options(ctx), k) != v}
            if any(not specs.valid(k, v) for k, v in delta.items()):
                raise ValueError("Comprueba los diámetros comerciales.")
            for r in rows:
                plan.propose(r, {**r["values"], **delta})
                r.update(source="Manual", held=False, marked=self.batch and plan.ready(r))
            state.update(version=uuid4().hex, notice="Vista previa actualizada. Revisa los cambios.")
            preview.redraw(ctx)
            return {"FINISHED"}
        except plan.ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_floor_apply(bpy.types.Operator):
    bl_idname = "lumora.floor_apply"
    bl_label = "Confirmar armado de planta"
    bl_options = {"INTERNAL", "UNDO"}
    bl_description = "Volver a validar las piezas y crear solo el armado aprobado. Se puede deshacer"
    batch: BoolProperty(options={"SKIP_SAVE"})
    token: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, ctx, _event):
        from .native_guide import RUN
        if RUN.get("stage") != "floor":
            return {"CANCELLED"}
        self.token = RUN["floor"]["version"]
        return ctx.window_manager.invoke_props_dialog(self, width=420, confirm_text="Aprobar y aplicar")

    def draw(self, ctx):
        try:
            state, rows = checked(self.token, self.batch)
        except ValueError:
            self.layout.label(text="Propuesta caducada")
            return
        ui = self.layout
        ui.label(text=f"{state['names'][state['index']]} · {len(rows)} anfitriones · {sum(r['count'] for r in rows)} barras")
        for kind, count in Counter(r["kind"] for r in rows).items():
            ui.label(text=f"{plan.LABEL[kind]} · {count}")
        for r in rows[:6]:
            ui.label(text=f"{r['name']} · {r['count']} barras")
        if len(rows) > 6:
            ui.label(text=f"Y {len(rows)-6} piezas marcadas más")
        for field, text in (("existing", "Reemplazar armados existentes"), ("inferred", "Guardar clases inferidas"),
                            ("estimated", "Con nivel estimado")):
            n = sum(r[field] for r in rows)
            if n:
                ui.label(text=f"{text} · {n}", icon="ERROR")
        ui.label(text="Armado preliminar. Requiere revisión profesional.", icon="INFO")

    def execute(self, ctx):
        from .native_guide import RUN
        try:
            state, rows = checked(self.token, self.batch)
            plan.apply(ctx, state, rows)
            RUN.pop("error", None)
            preview.redraw(ctx)
            return {"FINISHED"}
        except plan.ERRORS as exc:
            if RUN.get("stage") == "floor":
                RUN["error"] = str(exc)
                RUN["floor"]["version"] = uuid4().hex
            self.report({"WARNING"}, str(exc))
            preview.redraw(ctx)
            return {"CANCELLED"}


def draw(box, ctx, line):
    from .native_guide import RUN, connected, options
    opt = options(ctx)
    state = RUN.get("floor")

    def button(ui, action, label, icon="NONE", index=0, active=False):
        op = ui.operator("lumora.floor_step", text=label, icon=icon, depress=active)
        op.action, op.index = action, index

    if not state:
        line(box, "Reconoce las mallas visibles y agrupa el armado por nivel BIM o cota estimada.")
        box.prop(opt, "floor_selected")
        button(box, "SCAN", "Reconocer planta", "VIEW3D", active=True)
        line(box, "La lectura es local. Después puedes pedir una propuesta a la IA.", "INFO")
    elif RUN["stage"] == "waiting":
        line(box, f"IA · lote {state['batch']} de {state['batches']} · {state['sent'][0]['level']}", "TIME")
        box.progress(factor=state["processed"]/max(1, state["requested"]), text=f"{state['processed']} revisadas")
        if monotonic() > RUN["until"]:
            line(box, "La consulta caducó. Detén el envío y vuelve a pedirla.", "ERROR")
        button(box, "STOP", "Detener y seguir revisando", "CANCEL")
    else:
        i = state["index"]
        rows = group(state)
        focus = state["focus"]
        current = rows[focus]
        marked = chosen(state, True)
        done = sum(r["done"] for r in rows)
        header = box.row(align=True)
        button(header, "LEVEL", "", "TRIA_LEFT", -1)
        header.label(text=f"{i+1}/{len(state['names'])} · {state['names'][i]}")
        button(header, "LEVEL", "", "TRIA_RIGHT", 1)
        box.progress(factor=done/len(rows), text=f"{done}/{len(rows)} aplicados · {state['total']} en total")
        if connected():
            box.prop(opt, "floor_all")
            box.prop(opt, "floor_prompt")
            button(box, "ASK", "Proponer armado con IA", "LIGHT", active=True)
            line(box, "Envía nombres, ubicación, medidas, materiales y ajustes de los pendientes.")
        line(box, "Verde · activa   Azul · marcadas   Naranja · pendientes")
        page = state["page"]
        for idx in range(page*PAGE, min(len(rows), (page+1)*PAGE)):
            r = rows[idx]
            row = box.row(align=True)
            if plan.ready(r):
                button(row, "MARK", "", "CHECKBOX_HLT" if r["marked"] else "CHECKBOX_DEHLT", idx)
            else:
                row.label(text="", icon="CHECKMARK" if r["done"] else "ERROR")
            button(row, "FOCUS", r["name"], "VIEWZOOM", idx, idx == focus)
        if len(rows) > PAGE:
            nav = box.row(align=True)
            button(nav, "PAGE", "", "TRIA_LEFT", -1)
            nav.label(text=f"Página {page+1} de {(len(rows)+PAGE-1)//PAGE}")
            button(nav, "PAGE", "", "TRIA_RIGHT", 1)
        button(box, "ACTIVE", "Revisar selección 3D", "RESTRICT_SELECT_OFF")
        part = box.box()
        line(part, f"{plan.LABEL[current['kind']]} · {current['name']} · {current['source']}")
        line(part, " × ".join(f"{v:g}" for v in current["host"]["size"]) + " mm")
        if current["estimated"]:
            line(part, "Nivel estimado por cota. Comprueba la asignación.", "INFO")
        if not current["done"] and current["marked"]:
            line(part, "Incluida en el lote", "CHECKBOX_HLT")
        if current["done"]:
            line(part, "Aplicado", "CHECKMARK")
        else:
            if current["existing"] or current["inferred"]:
                line(part, "Reemplaza el armado previo" if current["existing"] else "Al aprobar se guarda la clase inferida", "INFO")
            if current["note"]:
                line(part, current["note"], "ERROR" if current["held"] else "INFO")
            if current["issue"]:
                line(part, current["issue"], "ERROR")
            if not current["stale"]:
                if not current["issue"]:
                    line(part, f"{current['count']} barras · " + " · ".join(current["details"]))
                part.prop(opt, "floor_details", text="Mostrar parámetros")
                if opt.floor_details:
                    for k, v in current["values"].items():
                        label = specs.FIELDS[k][0]
                        old = current["host"]["values"][k]
                        line(part, f"{label} · {v}" + (f" (antes {old})" if old != v else ""))
                part.operator("lumora.floor_edit", text="Revisar y ajustar", icon="PREFERENCES").batch = False
                if plan.ready(current):
                    part.operator("lumora.floor_apply", text="Aprobar elemento", icon="CHECKMARK").batch = False
            button(part, "REFRESH", "Volver a leer la pieza", "FILE_REFRESH")
        tools = box.row(align=True)
        button(tools, "ALL", "Listos", "CHECKBOX_HLT")
        button(tools, "SELECTED", "Selección")
        button(tools, "NONE", "Limpiar")
        line(box, "El marcado automático omite clases inferidas, armados previos y avisos de IA.")
        if marked:
            if len({r["kind"] for r in marked}) == 1:
                box.operator("lumora.floor_edit", text="Ajustar lote", icon="PREFERENCES").batch = True
            box.operator("lumora.floor_apply", text=f"Aprobar lote · {len(marked)}", icon="CHECKMARK", depress=True).batch = True
        if state["notice"]:
            line(box, state["notice"], "INFO")
        if state["ignored"]:
            line(box, f"Otras clases BIM omitidas · {state['ignored']}")
        if state["issues"]:
            n = state["omitted"]
            line(box, f"Fuera de revisión · {n+1}/{len(state['issues'])} · " + " · ".join(state["issues"][n]), "INFO")
            if len(state["issues"]) > 1:
                button(box, "OMITTED", "Siguiente aviso", "TRIA_RIGHT")
        if not connected():
            box.operator("lumora.open_ai", text="Abrir Lumora para conectar IA", icon="LINKED")
        line(box, "Propuesta preliminar. Requiere revisión profesional.")
        button(box, "CLOSE", "Cerrar y descartar pendientes", "X")
    if RUN.get("error"):
        line(box, RUN["error"], "ERROR")


CLASSES = (LUMORA_OT_floor_step, LUMORA_OT_floor_edit, LUMORA_OT_floor_apply)
