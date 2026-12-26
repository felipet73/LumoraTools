"""Transient alternatives on top of either a live frame or an unapplied local preview."""

from uuid import uuid4

import bpy
import numpy as np

from . import (
    frame_exchange,
    frame_panel,
    steel_checks,
    steel_ideas as ideas,
    steel_resize as resize,
    steel_mix as mix,
    steel_topology as topology,
)
from .frame_geometry import identity
from .link import LinkError

SESSION = {}
STALE = "La comparación caducó. Vuelve a leer los pendientes."


def clear():
    SESSION.clear()


def session(ctx):
    return SESSION if SESSION.get("scene") == ctx.scene.as_pointer() else None


def selected(ctx):
    state = session(ctx)
    if state and state.get("results"):
        return state["results"][state["index"]].get("plan")


def selection_names(ctx):
    from . import rebar_panel

    opts = ctx.scene.lumora_steel
    return (
        sorted(
            {h.name for obj in ctx.view_layer.objects if obj.select_get() and (h := rebar_panel.host(obj))}
        )
        if opts.selected_only
        else None
    )


def snapshot(ctx, optimizing=False):
    from . import resize_panel as ui, rebar_panel

    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    source = steel_checks.fingerprint(model, cages)
    preview = ui.PLAN if ui.PLAN.get("scene") == ctx.scene.as_pointer() else None
    if preview and preview["source"] != source:
        raise ValueError("STEEL_STALE")
    opts = ctx.scene.lumora_steel
    selection = selection_names(ctx)
    locked, fixed = ui.restrictions(ctx.scene, cages)
    base, steel, report = ideas.rebuild(model, cages, preview)
    if preview and report["summary"] != preview["after"]:
        raise ValueError("STEEL_STALE")
    scope = ideas.scope(base, steel, report, selection, locked, fixed, opts.neighbours, opts.extra_growth)
    ticket = identity(
        "steel-ideas/1",
        source,
        str(ctx.scene.as_pointer()),
        steel_checks.fingerprint(base, steel),
        frame_exchange.encode([scope["brief"], selection, locked, fixed, opts.neighbours, bool(preview)]),
    )
    data = dict(
        ticket=ticket, scene=ctx.scene.as_pointer(), preview=bool(preview), source=source, scope=scope
    )
    if optimizing:
        data.update(baseline=(base, steel, report), selection=selection)
    return data


def exchange(message, send=False, layout=False):
    from . import resize_panel as ui

    ctx = bpy.context
    if session(ctx):
        raise LinkError("STEEL_BUSY")
    try:
        data = snapshot(ctx, optimizing=True)
        base, _, _ = data.pop("baseline")
        brief = data["scope"]["brief"]
        if not send or layout:
            rows = topology.catalog(base, data["scope"]["targets"])
        if not send:
            return dict(
                ticket=data["ticket"],
                brief=brief,
                preview=data["preview"],
                layouts=[v["brief"] for v in rows],
            )
        if message.get("ticket") != data["ticket"]:
            raise LinkError("STEEL_STALE")
        if layout:
            if not rows or not isinstance(message.get("proposals"), list):
                raise LinkError("STEEL_INVALID")
            choices = topology.choices(rows, message["proposals"])
            data["layouts"] = rows
        else:
            choices = ideas.validate(message.get("proposals"), brief)
        clear()
        SESSION.update(data, choices=choices, origin="IA")
        ctx.scene.lumora_struct_view = "STEEL"
        ctx.scene.lumora_steel.expand_resize = True
        ui.redraw(ctx)
        return dict(count=len(choices))
    except ui.ERRORS as exc:
        code = str(exc)
        raise LinkError(
            code if code in ("STEEL_STALE", "STEEL_EMPTY", "STEEL_INVALID") else "STEEL_BLOCKED"
        ) from exc


def optimization_start(message):
    """Create a local, ephemeral run. An API response can never invoke apply()."""
    from . import resize_panel as ui

    ctx = bpy.context
    if session(ctx):
        raise LinkError("STEEL_BUSY")
    data = snapshot(ctx, optimizing=True)
    if data["ticket"] != message.get("ticket"):
        raise LinkError("STEEL_STALE")
    base = data.pop("baseline")
    run = mix.start(
        base,
        data["scope"],
        data["selection"],
        ctx.scene.lumora_steel.neighbours,
        message.get("priority"),
        message.get("limit"),
    )
    clear()
    SESSION.update(
        data,
        origin="IA",
        run=run,
        run_id=uuid4().hex,
        turn=uuid4().hex,
        before=base[2]["summary"],
        quantities=run["initial"],
        choices=[],
    )
    ctx.scene.lumora_struct_view = "STEEL"
    ctx.scene.lumora_steel.expand_resize = True
    ui.redraw(ctx)
    return progress(SESSION)


def progress(state):
    run = state["run"]
    stats = run["base"][2]["summary"]
    return dict(
        runId=state["run_id"],
        turn=state["turn"],
        completed=len(run["history"]),
        outside=stats["outside"],
        pending=stats["pending"],
        peak=stats["maxBiaxial"],
        amounts=run["amounts"],
        initial=run["initial"],
        stop=run["stop"],
        improved=any(row["winner"] is not None for row in run["history"]),
        packet=None if run["stop"] else mix.packet(run),
    )


def finalize(ctx):
    from . import resize_panel as ui

    state = session(ctx)
    if not state or "run" not in state:
        raise ValueError(STALE)
    run = state["run"]
    if not run["stop"]:
        run["stop"] = "Detenido por el usuario o por interrupción del vínculo."
    if not run["history"]:
        clear()
    ui.redraw(ctx)


def optimization_step(message):
    from . import resize_panel as ui

    ctx = bpy.context
    state = session(ctx)
    if not state or state.get("run_id") != message.get("runId") or "run" not in state:
        raise LinkError("STEEL_STALE")
    if message.get("finish") is True:
        finalize(ctx)
        return dict(closed=True)
    if state["turn"] != message.get("turn") or state["run"]["stop"]:
        raise LinkError("STEEL_STALE")
    model, cages = fresh(ctx)
    opts = ctx.scene.lumora_steel
    if (
        opts.neighbours != state["run"]["neighbours"]
        or opts.extra_growth != state["scope"]["brief"]["maxGrowth"]
        or selection_names(ctx) != state["selection"]
    ):
        raise LinkError("STEEL_STALE")
    run, trials, best = mix.advance(state["run"], message.get("proposals"))
    # Each case is a complete path from the common base, even on later rounds.
    preview = ui.PLAN if state["preview"] else None
    trace = list(preview["history"]) if preview else []
    for row in run["history"][:-1]:
        if row["winner"] is not None:
            chosen = row["cases"][row["winner"]]
            metrics = chosen["metrics"]
            trace.append(
                dict(
                    action=f"IA · Ronda {row['index']}",
                    hosts=chosen["hosts"],
                    outside=metrics["errors"],
                    pending=metrics["pending"],
                    maxBiaxial=metrics["peak"],
                )
            )
    total_attempts = sum(len(row["cases"]) for row in run["history"])
    # Retain the winning combination from a prior round if no better one survived.
    options = []
    if best is None and state.get("results") and not state["results"][0]["reason"]:
        options.append((state["choices"][0], state["results"][0]))
    for i in sorted(range(len(trials)), key=lambda j: (j != best, bool(trials[j]["block"]), j)):
        c = trials[i]
        choice = dict(
            strategy="mix",
            round=len(run["history"]),
            actions=c["codes"],
            reason=c["reason"],
            local=c["local"],
        )
        result = dict(reason=c["block"])
        if "result" in c:
            result = review_case(
                state,
                preview,
                cages,
                state["before"],
                choice,
                *c["result"],
                c["hosts"],
                c["block"],
                total_attempts,
                trace,
            )
            result["plan"]["limits"]["rounds"] = run["limit"]
            result["hosts"] = sorted(
                set(c["hosts"]).union(
                    *(v["hosts"] for v in trace[len(preview["history"]) if preview else 0 :])
                )
            )
        options.append((choice, result))
    state.update(run=run, turn=uuid4().hex, choices=[item[0] for item in options[:3]])
    show(ctx, dict(results=[item[1] for item in options[:3]]))
    return progress(state)


def optimization(message, start=False):
    from . import resize_panel as ui

    try:
        return optimization_start(message) if start else optimization_step(message)
    except LinkError:
        raise
    except ui.ERRORS as e:
        key = str(e)
        raise LinkError(
            key if key in ("STEEL_EMPTY", "STEEL_BLOCKED", "STEEL_INVALID") else "STEEL_STALE"
        ) from e


HANDLERS = {
    "steelBrief": exchange,
    "steelLayoutIdeas": lambda message: exchange(message, True, True),
    "steelIdeas": lambda message: exchange(message, True),
    "steelOptimizeStart": lambda m: optimization(m, True),
    "steelOptimizeStep": optimization,
}


def start_local(ctx, layout=False):
    if session(ctx):
        raise ValueError("Cierra primero la comparación.")
    data = snapshot(ctx, optimizing=layout)
    if layout:
        rows = topology.catalog(data.pop("baseline")[0], data["scope"]["targets"])
        if not rows:
            raise ValueError("No se encontraron vanos compatibles en los niveles del pórtico.")
        data["layouts"] = rows
        choices = topology.choices(rows)
    else:
        choices = ideas.local(data["scope"]["brief"])
    clear()
    SESSION.update(data, choices=choices, origin="Local")


def fresh(ctx):
    from . import resize_panel as ui, rebar_panel

    state = session(ctx)
    if not state:
        raise ValueError(STALE)
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    if steel_checks.fingerprint(model, cages) != state["source"]:
        raise ValueError(STALE)
    locked, fixed = ui.restrictions(ctx.scene, cages)
    if locked != state["scope"]["locked"] or fixed != state["scope"]["fixed"]:
        raise ValueError(STALE)
    return model, cages


def signature(report, model, cages):
    # Bind every host check, not only the peak ratio or the number of failures.
    return identity(
        steel_checks.fingerprint(model, cages),
        frame_exchange.encode(report["rows"]),
        frame_exchange.encode(report["summary"]),
        frame_exchange.encode(model["result"]),
    )


def review_case(
    state, preview, cages, before, choice, solved, new, audit, changes, why, attempts, previous
):
    from . import resize_panel as ui

    stats = audit["summary"]
    pending = resize.problems(solved, audit)
    unresolved = [
        dict(host=n, checks=v, reason=why or "El control sigue fuera de límite tras el recálculo.")
        for n, v in sorted(pending.items())
    ]
    history = list(previous)
    history.append(
        dict(
            action=state["origin"] + " · " + ideas.title(choice),
            hosts=changes,
            outside=stats["outside"],
            pending=stats["pending"],
            maxBiaxial=stats["maxBiaxial"],
        )
    )
    total = sorted(n for n in new if n in cages and new[n] != cages[n])
    plan = dict(
        scene=state["scene"],
        source=state["source"],
        data=solved["input"],
        changed=total,
        recipes={n: new[n]["options"] for n in total},
        details={n: (ui.describe(cages[n]), ui.describe(new[n])) for n in total},
        before=preview["before"] if preview else before,
        after=stats,
        history=history,
        attempts=(preview["attempts"] if preview else 0) + attempts,
        limits=dict(
            step=10,
            growth=state["scope"]["brief"]["maxGrowth"],
            rounds=1,
            neighbours=bool(state["scope"]["connected"]),
        ),
        stop=why
        or (
            "Mejora parcial. Revisa las piezas pendientes."
            if stats["outside"]
            else "Sin límites calculados excedidos."
        ),
        unresolved=unresolved,
        signature=signature(audit, solved, new),
    )
    result = dict(plan=plan, reason=why, stats=stats, amounts=ideas.quantities(solved, new), hosts=changes)
    if "layout" in choice:
        plan["additions"] = changes
        plan["recipes"].update({n: new[n]["options"] for n in changes if n in new})
        plan["stop"] = why or topology.notice(choice["layout"])
        result["metrics"] = topology.metrics(solved, audit)
        for row in unresolved:
            if row["host"] in changes and row["host"] not in new:
                row["reason"] = "Armado del muro pendiente de diseño."
    return result


def calculate(ctx):
    from . import resize_panel as ui

    model, cages = fresh(ctx)
    state = session(ctx)
    preview = ui.PLAN if state["preview"] else None
    base, steel, report = ideas.rebuild(model, cages, preview)
    before = report["summary"]
    quantities = ideas.quantities(base, steel)
    results = []
    for i, choice in enumerate(state["choices"], 1):
        yield i, len(state["choices"]), ideas.title(choice)
        try:
            if "layouts" in state:
                layout = state["layouts"][choice["layout"]["slot"] - 1]
                solved, new, audit, changes = topology.evaluate(base, steel, layout)
                why = topology.block(report, audit)
            else:
                solved, new, audit, changes, why = ideas.evaluate(
                    base, steel, report, state["scope"], choice
                )
            results.append(
                review_case(
                    state,
                    preview,
                    cages,
                    before,
                    choice,
                    solved,
                    new,
                    audit,
                    changes,
                    why,
                    len(state["choices"]),
                    preview["history"] if preview else [],
                )
            )
        except (ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
            results.append(dict(reason=str(exc) or "Geometría no viable."))
    fresh(ctx)
    if session(ctx) is not state:
        raise ValueError(STALE)
    return dict(
        results=results, before=before, quantities=quantities, base_metrics=topology.metrics(base, report)
    )


def pick(ctx, index):
    from . import resize_panel as ui

    state = session(ctx)
    if not state or not 0 <= index < len(state.get("results", [])):
        raise ValueError(STALE)
    state.update(index=index, verified=False)
    ui.BATCHES.clear()
    opts = ctx.scene.lumora_steel
    opts.change_index = opts.issue_index = opts.check_index = 1
    opts.accept_layout = False
    ui.redraw(ctx)


def show(ctx, comparison):
    SESSION.update(comparison)
    pick(ctx, next((i for i, v in enumerate(comparison["results"]) if not v["reason"]), 0))


def recheck(ctx):
    model, cages = fresh(ctx)
    state = session(ctx)
    state["verified"] = False
    if "run" in state and not state["run"]["stop"]:
        raise ValueError("Finaliza las rondas antes de recalcular la elección.")
    plan = selected(ctx)
    if not plan or state["results"][state["index"]]["reason"]:
        raise ValueError("Alternativa bloqueada. Revisa el motivo.")
    solved, new, report = ideas.rebuild(model, cages, plan)
    if "layouts" in state:
        topology.verify(model, solved, plan["additions"])
        ctx.scene.lumora_steel.accept_layout = False
    else:
        resize.check_topology(model, solved)
    if signature(report, solved, new) != plan["signature"]:
        raise ValueError("El recálculo integral difiere de la comparación.")
    state["verified"] = True


def apply(ctx):
    from . import resize_panel as ui

    model, cages = fresh(ctx)
    state = session(ctx)
    if not state.get("verified"):
        raise ValueError("Recalcula la alternativa antes de aplicar.")
    plan = selected(ctx)
    if not plan or state["results"][state["index"]]["reason"]:
        raise ValueError("Alternativa bloqueada.")
    plan["comparison"] = dict(
        origin=state["origin"],
        index=state["index"],
        preview=state["preview"],
        before=state["before"],
        quantities=state["quantities"],
        alternatives=[
            dict(choice=c, **{k: v for k, v in r.items() if k != "plan"})
            for c, r in zip(state["choices"], state["results"])
        ],
    )
    if "layouts" in state:
        if not ctx.scene.lumora_steel.accept_layout:
            raise ValueError("Confirma las hipótesis del prediseño antes de incorporar piezas.")
        plan["comparison"]["baseMetrics"] = state["base_metrics"]
    if "run" in state:
        run = state["run"]
        plan["comparison"]["optimization"] = {k: run[k] for k in ("history", "priority", "limit", "stop")}
        plan["attempts"] = sum(len(v["cases"]) for v in run["history"]) + (
            ui.PLAN.get("attempts", 0) if state["preview"] else 0
        )
    return ui.apply(ctx, model, cages, plan)


def operator(layout, action, text, icon="NONE"):
    op = layout.operator("lumora.steel_resize", text=text, icon=icon)
    op.action = action
    return op


def draw_entry(box, opts):
    from .structural_panel import _line

    panel = box.box()
    panel.label(text="Alternativas para pendientes", icon="LIGHT")
    panel.prop(opts, "extra_growth")
    _line(
        panel,
        "En la optimización el margen se acumula por pieza entre rondas. Usa 0 para conservar secciones.",
    )
    panel.operator("lumora.open_ai", text="Proponer alternativas con IA", icon="URL").structural = True
    operator(panel, "LOCAL", "Comparar opciones locales")
    _line(panel, "Si el ajuste no basta, usa Proponer elementos con IA o prueba vanos locales.")
    operator(panel, "LAYOUT", "Ensayar muros, vigas o columnas", "ADD")


def draw(box, ctx, state):
    from . import resize_panel as ui
    from .structural_panel import _line

    opts = ctx.scene.lumora_steel
    box.label(text=f"Alternativas · {state['origin']}", icon="LIGHT")
    _line(box, "Base · " + ("Propuesta sin aplicar" if state["preview"] else "Modelo actual"))
    operator(box, "CLOSE", "Cerrar comparación", "X")
    if not ui.current_review(ctx, state):
        _line(box, STALE, "ERROR")
        return
    if "run" in state:
        run = state["run"]
        _line(box, f"Rondas {len(run['history'])} de {run['limit']} · {mix.PRIORITIES[run['priority']]}")
        if not run["stop"]:
            _line(box, "Optimizando por pieza. El modelo permanece intacto.", "TIME")
            if run["history"]:
                operator(box, "FINISH", "Detener y revisar")
            _line(box, f"{run['base'][2]['summary']['outside']} fuera de límite")
            return
        _line(box, run["stop"], "INFO")
        for row in run["history"]:
            index = row["winner"]
            if index is None:
                _line(box, f"Ronda {row['index']} · Sin mejora")
            else:
                stats = row["cases"][index]["metrics"]
                _line(
                    box,
                    f"Ronda {row['index']} · {stats['errors']} fuera · {stats['amounts']['steel']:.1f} kg · {stats['amounts']['concrete']:.3f} m³",
                )
    if "layouts" in state:
        _line(
            box,
            "Nuevos elementos · prediseño a 28 MPa. Revisa interferencias, armado y sistema sísmico.",
            "INFO",
        )
    if "results" not in state:
        for i, c in enumerate(state["choices"], 1):
            _line(box, f"{i} · {ideas.title(c)}")
            _line(box, c["reason"])
        operator(box, "COMPUTE", "Calcular y comparar", "VIEWZOOM")
        return
    before = state["before"]

    def summary(stats):
        value = stats["maxBiaxial"]
        return f"{stats['outside']} fuera · {stats['pending']} por revisar" + (
            f" · Biaxial {value:.2%}" if value is not None else ""
        )

    def indicators(panel, stats, metrics):
        col = panel.column(align=True)
        col.scale_y = 0.88
        col.label(text=f"{stats['outside']} fuera  ·  {stats['pending']} por revisar")
        if stats["maxBiaxial"] is not None:
            col.label(text=f"Biaxial máx.   {stats['maxBiaxial']:.2%}")
        if metrics["drift"] is not None:
            col.label(text=f"Deriva máx.   {metrics['drift']:.3%}")
        col.label(text=f"D {metrics['dead']:.1f} kN  ·  {metrics['supports']} apoyos")
        return col

    if "layouts" in state:
        indicators(box, before, state["base_metrics"])
    else:
        _line(box, summary(before))
    for i, (c, r) in enumerate(zip(state["choices"], state["results"])):
        panel = box.box()
        row = panel.row()
        row.alert = bool(r["reason"])
        operator(
            row,
            "PICK",
            f"{i + 1} · {ideas.title(c)}",
            "RADIOBUT_ON" if i == state["index"] else "RADIOBUT_OFF",
        ).index = i
        if "stats" in r:
            delta = {k: r["amounts"][k] - v for k, v in state["quantities"].items()}
            steel = (
                "Acero por diseñar"
                if c.get("layout", {}).get("kind") == "wall"
                else f"Acero {delta['steel']:+.2f} kg"
            )
            concrete = f"Hormigón {delta['concrete']:+.3f} m³"
            if "metrics" in r:
                col = indicators(panel, r["stats"], r["metrics"])
                col.label(text=steel)
                col.label(text=concrete)
            else:
                _line(panel, summary(r["stats"]))
                _line(panel, f"{steel} · {concrete}")
        if r["reason"]:
            _line(panel, "Bloqueada · " + r["reason"], "ERROR")
    active = state["results"][state["index"]]
    _line(box, "Hipótesis · " + state["choices"][state["index"]]["reason"], "INFO")
    if "run" in state:
        choice = state["choices"][state["index"]]
        _line(box, "Ajuste local" if choice["local"] else "Propuesta de IA")
        for row in run["history"]:
            number = row["index"]
            if number > choice["round"]:
                break
            if number == choice["round"]:
                actions = choice["actions"]
            elif row["winner"] is not None:
                actions = row["cases"][row["winner"]]["actions"]
            else:
                continue
            _line(box, f"Ronda {number} · Cambios por pieza")
            for name, code in sorted(actions.items()):
                _line(box, f"{name} · {ideas.title(mix.action(code))}")
    plan = active.get("plan")
    if not plan:
        return
    if "layouts" in state:
        layout = state["choices"][state["index"]]["layout"]
        _line(box, topology.notice(layout), "INFO")
        box.prop(
            opts, "show_centers", icon="TRIA_DOWN" if opts.show_centers else "TRIA_RIGHT", emboss=False
        )
        if opts.show_centers:
            for p in plan["data"]["parts"]:
                if p["name"] in plan["additions"]:
                    xyz = [(v + w) / 2 for v, w in zip(p["lo"], p["hi"])]
                    _line(box, f"{p['name']} · ({xyz[0]:.2f}, {xyz[1]:.2f}, {xyz[2]:.2f}) m")
    else:
        _line(box, f"{len(active['hosts'])} piezas ajustadas respecto de la base.")
    box.prop(opts, "proposed")
    if opts.proposed and "layouts" not in state:
        _line(box, "Volumen propuesto de cada pieza que cambia de sección o armado.")
    if plan["after"]["maxQi"] is not None:
        _line(
            box,
            f"Qi máximo {plan['after']['maxQi']:.5f} · P-Delta {plan['after']['maxFactor']:.3f}"
            if plan["after"]["maxFactor"]
            else "P-Delta fuera del método.",
        )
    if not active["reason"]:
        if state["verified"]:
            _line(box, "Recálculo integral coincidente. Requiere revisión profesional.", "CHECKMARK")
            label = "Aplicar mejora parcial" if plan["after"]["outside"] else "Aplicar alternativa"
            if "layouts" in state:
                box.prop(opts, "accept_layout")
                row = box.row()
                row.enabled = opts.accept_layout
                operator(row, "ACCEPT", "Incorporar al prediseño", "ADD")
            else:
                operator(box, "ACCEPT", label, "CHECKMARK")
        else:
            operator(box, "RECHECK", "Recalcular modelo completo", "FILE_REFRESH")
    ui.draw_pending(box, opts, plan["unresolved"])
    if plan["changed"]:
        ui.draw_changes(box, opts, plan)
