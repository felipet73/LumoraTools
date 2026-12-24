"""Transient alternatives on top of either a live frame or an unapplied local preview."""

import bpy
import numpy as np

from . import frame_exchange, frame_panel, steel_checks, steel_ideas as ideas, steel_resize as resize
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


def snapshot(ctx):
    from . import resize_panel as ui, rebar_panel

    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    source = steel_checks.fingerprint(model, cages)
    preview = ui.PLAN if ui.PLAN.get("scene") == ctx.scene.as_pointer() else None
    if preview and preview["source"] != source:
        raise ValueError("STEEL_STALE")
    opts = ctx.scene.lumora_steel
    selection = (
        sorted(
            {h.name for obj in ctx.view_layer.objects if obj.select_get() and (h := rebar_panel.host(obj))}
        )
        if opts.selected_only
        else None
    )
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
    return dict(
        ticket=ticket, scene=ctx.scene.as_pointer(), preview=bool(preview), source=source, scope=scope
    )


def exchange(message, send=False):
    from . import resize_panel as ui

    ctx = bpy.context
    if session(ctx):
        raise LinkError("STEEL_BUSY")
    try:
        data = snapshot(ctx)
        brief = data["scope"]["brief"]
        if not send:
            return dict(ticket=data["ticket"], brief=brief, preview=data["preview"])
        if message.get("ticket") != data["ticket"]:
            raise LinkError("STEEL_STALE")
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


HANDLERS = {"steelBrief": exchange, "steelIdeas": lambda message: exchange(message, True)}


def start_local(ctx):
    if session(ctx):
        raise ValueError("Cierra primero la comparación.")
    data = snapshot(ctx)
    clear()
    SESSION.update(data, choices=ideas.local(data["scope"]["brief"]), origin="Local")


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
            solved, new, audit, changes, why = ideas.evaluate(base, steel, report, state["scope"], choice)
            stats = audit["summary"]
            pending = resize.problems(solved, audit)
            unresolved = [
                dict(host=n, checks=v, reason=why or "El control sigue fuera de límite tras el recálculo.")
                for n, v in sorted(pending.items())
            ]
            history = list(preview["history"]) if preview else []
            history.append(
                dict(
                    action=state["origin"] + " · " + ideas.title(choice),
                    hosts=changes,
                    outside=stats["outside"],
                    pending=stats["pending"],
                    maxBiaxial=stats["maxBiaxial"],
                )
            )
            total = sorted(n for n in new if new[n] != cages[n])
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
                attempts=(preview["attempts"] if preview else 0) + len(state["choices"]),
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
            results.append(
                dict(
                    plan=plan, reason=why, stats=stats, amounts=ideas.quantities(solved, new), hosts=changes
                )
            )
        except (ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
            results.append(dict(reason=str(exc) or "Geometría no viable."))
    fresh(ctx)
    if session(ctx) is not state:
        raise ValueError(STALE)
    return dict(results=results, before=before, quantities=quantities)


def pick(ctx, index):
    from . import resize_panel as ui

    state = session(ctx)
    if not state or not 0 <= index < len(state.get("results", [])):
        raise ValueError(STALE)
    state.update(index=index, verified=False)
    ui.BATCHES.clear()
    opts = ctx.scene.lumora_steel
    opts.change_index = opts.issue_index = opts.check_index = 1
    ui.redraw(ctx)


def show(ctx, comparison):
    SESSION.update(comparison)
    pick(ctx, next((i for i, v in enumerate(comparison["results"]) if not v["reason"]), 0))


def recheck(ctx):
    model, cages = fresh(ctx)
    state = session(ctx)
    state["verified"] = False
    plan = selected(ctx)
    if not plan or state["results"][state["index"]]["reason"]:
        raise ValueError("Alternativa bloqueada. Revisa el motivo.")
    solved, new, report = ideas.rebuild(model, cages, plan)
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
    _line(panel, "Margen adicional por alternativa, en mm. Usa 0 para conservar secciones.")
    panel.operator("lumora.open_ai", text="Proponer alternativas con IA", icon="URL").structural = True
    operator(panel, "LOCAL", "Comparar opciones locales")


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
            _line(panel, summary(r["stats"]))
            delta = {k: r["amounts"][k] - v for k, v in state["quantities"].items()}
            _line(panel, f"Acero {delta['steel']:+.2f} kg · Hormigón {delta['concrete']:+.3f} m³")
        if r["reason"]:
            _line(panel, "Bloqueada · " + r["reason"], "ERROR")
    active = state["results"][state["index"]]
    _line(box, "Hipótesis · " + state["choices"][state["index"]]["reason"], "INFO")
    plan = active.get("plan")
    if not plan:
        return
    _line(box, f"{len(active['hosts'])} piezas ajustadas respecto de la base.")
    box.prop(opts, "proposed")
    if opts.proposed:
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
            operator(box, "ACCEPT", label, "CHECKMARK")
        else:
            operator(box, "RECHECK", "Recalcular modelo completo", "FILE_REFRESH")
    ui.draw_pending(box, opts, plan["unresolved"])
    if plan["changed"]:
        ui.draw_changes(box, opts, plan)
