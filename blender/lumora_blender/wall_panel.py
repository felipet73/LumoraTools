"""Review wall and pad sizing without touching the open scene."""

import bpy
from . import frame_panel, resize_panel as ui, steel_checks, steel_compare, steel_resize, wall_design


def inputs(ctx):
    from .rebar_panel import host

    opts = ctx.scene.lumora_steel
    names = (
        sorted({h.name for obj in ctx.selected_objects if (h := host(obj)) and h.lumora_frame.shear_wall})
        if opts.wall_selected
        else None
    )
    return opts.soil_kpa, names, opts.wall_max


def prepare(ctx, model, cages):
    soil, selection, limit = inputs(ctx)
    solved, new, audit, state = wall_design.design(model, cages, soil, selection, limit=limit)
    changed = state["changed"]
    locked, fixed = ui.restrictions(ctx.scene, changed)
    old = {p["name"]: p for p in model["input"]["parts"]}
    parts = {p["name"]: p for p in solved["parts"]}
    for p in solved["input"]["parts"]:
        n = p["name"]
        if n in locked or (n in fixed and old[n] != p):
            raise ValueError(n + " · " + fixed[n])
    preview = []
    for v in audit["walls"]:
        n = v["host"]
        if n not in changed:
            continue
        o = new[n]["options"]
        z = v.get("footing")
        alerts = [row["item"] for row in audit["rows"] if row["host"] in (n, z) and row["state"] == "FUERA"]
        preview.append(
            [
                n,
                f"Espesor {v['thickness']:g} mm · bordes {v['boundary']} mm",
                f"4 Ø{o['main']} por borde · estribos Ø{o['tie']} / {o['pitch']}",
                f"Doble malla Ø{o['web']} · pasos V/H {new[n]['verticalStep']:.0f} / {o['spacing']} mm",
                f"Uso P–M–M {v['critical']['ratio']:.1%} · cortante {v['shear']:.1%}",
                f"Vu {v['Vu']:.1f} / {v['phiVn']:.1f} kN · c {v['c']:.0f} mm",
                f"Junta rugosa (6 mm) · {v['joint']:.1f} / {v['jointCapacity']:.1f} kN",
                *(
                    [
                        ("Zapata nueva" if z in state["additions"] else "Zapata existente")
                        + " · "
                        + " × ".join(f"{x:.2f}" for x in parts[z]["size"])
                        + " m",
                        f"Anclaje vertical {o['embed']} mm",
                        *(
                            [
                                f"q mín. {v['pressure']['minimum']:.2f} kPa · {v['pressure']['minimumCase']}",
                                f"q servicio máx. {v['pressure']['service']:.1f} kPa",
                            ]
                            if "pressure" in v
                            else ["Revisar mallas existentes"]
                        ),
                    ]
                    if z
                    else ["Sin zapata ni anclaje inferior"]
                ),
                *alerts,
            ]
        )
    stats = audit["summary"]
    state.update(
        scene=ctx.scene.as_pointer(),
        source=steel_checks.fingerprint(model, cages),
        wallInputs=inputs(ctx),
        signature=steel_compare.signature(audit, solved, new),
        data=solved["input"],
        preview=preview,
        before=steel_checks.audit(model, cages)["summary"],
        after=stats,
        history=[
            dict(
                action="Prediseño de muros de corte",
                hosts=changed + state["additions"],
                outside=stats["outside"],
                pending=stats["pending"],
                maxBiaxial=stats["maxBiaxial"],
            )
        ],
        limits=dict(step=50, growth=state.pop("growth"), rounds=state["attempts"], neighbours=False),
        stop="Revisar conexiones, comportamiento sísmico y suelo.",
        unresolved=[
            dict(host=n, checks=checks, reason=steel_resize.guidance(checks[0]["item"]))
            for n, checks in steel_resize.problems(solved, audit).items()
        ],
    )
    return state


class LUMORA_OT_wall_design(bpy.types.Operator):
    bl_idname = "lumora.wall_design"
    bl_label = "Dimensionar muros de corte"
    bl_description = "Usa el pórtico calculado para revisar espesor, mallas y elementos de borde de los muros"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(v, v, "") for v in ("PREVIEW", "APPLY", "CANCEL")], options={"SKIP_SAVE"}
    )

    def execute(self, ctx):
        from .rebar_panel import collect

        plan = ui.WALL_PLAN
        opts = ctx.scene.lumora_steel
        try:
            if self.action == "CANCEL":
                plan.clear()
            elif ctx.mode != "OBJECT" or ui.PLAN or ui.FEM_PLAN or steel_compare.session(ctx):
                raise ValueError("Vuelve al modo Objeto y cierra la otra propuesta de dimensionamiento.")
            else:
                model = frame_panel.solved(ctx)
                cages = collect(ctx.scene, model)
                if self.action == "PREVIEW":
                    plan.clear()
                    plan.update(prepare(ctx, model, cages))
                    opts.wall_index = 1
                    opts.proposed = True
                else:
                    if not plan or inputs(ctx) != plan["wallInputs"]:
                        raise ValueError("Recalcula la propuesta con los datos actuales")
                    trace = ui.apply(ctx, model, cages, plan)
                    ui.review(ctx, trace)
                    self.report(
                        {"INFO"},
                        f"Prediseño aplicado · {trace['after']['wallPending']} controles de muros pendientes",
                    )
            ui.redraw(ctx)
            return {"FINISHED"}
        except ui.ERRORS as exc:
            plan.clear()
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def draw(layout, ctx):
    from .structural_panel import _line

    opts = ctx.scene.lumora_steel
    box = layout.box()
    box.prop(
        opts,
        "expand_walls",
        text="Muros de corte",
        icon="TRIA_DOWN" if opts.expand_walls else "TRIA_RIGHT",
        emboss=False,
    )
    if not opts.expand_walls:
        return
    box.prop(opts, "wall_selected")
    box.prop(opts, "wall_max")
    box.prop(opts, "soil_kpa")
    if not opts.soil_kpa:
        _line(box, "Sin presión admisible bruta no se crean zapatas. Usa el estudio geotécnico.", "INFO")
    p = ui.WALL_PLAN
    if not p:
        _line(
            box,
            "Para muros rectangulares continuos y empotrados. Las zapatas existentes mantienen sus dimensiones.",
        )
    box.operator("lumora.wall_design", text="Calcular y previsualizar", icon="VIEWZOOM").action = "PREVIEW"
    if not p or p["scene"] != ctx.scene.as_pointer():
        return
    if inputs(ctx) != p["wallInputs"] or not ui.current_review(ctx, p):
        _line(box, "Cambió la selección, el modelo o los parámetros. Vuelve a calcular.", "ERROR")
    else:
        n = len(p["preview"])
        box.prop(opts, "proposed")
        box.prop(opts, "wall_index", text=f"Muro (1–{n})")
        items = p["preview"][min(opts.wall_index, n) - 1]
        info = box.box()
        info.label(text=items[0], icon="MOD_BUILD")
        for text in items[1:]:
            _line(info, text)
        a = p["after"]
        _line(
            box,
            f"Pórtico completo · {a['outside']} fuera de límite y {a['pending']} por revisar. Muros · {a['wallPending']} pendientes.",
        )
        _line(
            box,
            "Prediseño. Se reemplazará el acero de los muros indicados. Verifica suelo, conexiones y modelo de superficie.",
            "INFO",
        )
        box.operator(
            "lumora.wall_design", text=f"Aplicar a {n} y recalcular", icon="CHECKMARK"
        ).action = "APPLY"
    box.operator("lumora.wall_design", text="Descartar vista previa").action = "CANCEL"
