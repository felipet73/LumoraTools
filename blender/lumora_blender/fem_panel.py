"""Review a net wall study alongside the gross frame in the Blender viewport."""

from copy import deepcopy
import bpy
from . import frame_panel, wall_fem, frame_geometry


def settings(o):
    return dict(
        step=round(o.fem_step, 5),
        modulus=o.fem_modulus,
        coupling=o.fem_coupling,
        soil=o.fem_soil,
        joint=o.fem_joint,
        bearing=o.soil_kpa,
        refine=o.fem_refine,
    )


class LUMORA_OT_wall_fem(bpy.types.Operator):
    bl_idname = "lumora.wall_fem"
    bl_label = "Analizar muros por elementos finitos"
    bl_description = "Revisa los muros, vanos y vínculos del pórtico antes de calcular la malla de elementos finitos"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(s, s, "") for s in ("RUN", "ADD", "CLEAR", "DROP")], options={"SKIP_SAVE"}
    )

    def execute(self, ctx):
        from .rebar_panel import host
        from .resize_panel import FEM_PLAN

        FEM_PLAN.clear()

        try:
            o = ctx.scene.lumora_steel
            model = frame_panel.solved(ctx)
            if self.action == "DROP":
                frame_panel.save(ctx, {k: v for k, v in model.items() if k not in ("fem", "comparison")})
                o.fem_overlay = False
                return {"FINISHED"}
            holes = deepcopy(model.get("fem", {}).get("additional", {}))
            if self.action in ("ADD", "CLEAR"):
                targets = {
                    h.name for ob in ctx.selected_objects if (h := host(ob)) and h.lumora_frame.shear_wall
                }
                if not targets:
                    raise ValueError("Selecciona al menos un muro de corte")
                for name in sorted(targets):
                    if self.action == "CLEAR":
                        holes.pop(name, None)
                    else:
                        a, z = o.fem_offset, o.fem_sill
                        holes.setdefault(name, []).append(
                            [round(v, 5) for v in (a, a + o.fem_width, z, z + o.fem_height)]
                        )
            fem = wall_fem.study(model, holes, **settings(o))
            from . import frame_exchange

            updated = dict(model, fem=fem)
            if updated.get("comparison", {}).get("revision") != frame_exchange.revision(updated):
                updated.pop("comparison", None)
            frame_panel.save(ctx, updated)
            o.fem_overlay = True
            ctx.scene.lumora_frame.overlay = False
            summary = fem["summary"]
            self.report(
                {"INFO"},
                f"MEF · {summary['elements']} Q4 · {summary['outside']} fuera de límite · {summary['pending']} por revisar",
            )
            return {"FINISHED"}
        except (ValueError, ArithmeticError, MemoryError) as exc:
            self.report({"WARNING"}, str(exc) or "Memoria insuficiente. Aumenta el paso.")
            return {"CANCELLED"}


def draw(ui, ctx):
    from .structural_panel import _line

    o = ctx.scene.lumora_steel
    box = ui.box()
    box.prop(
        o,
        "expand_fem",
        text="Elementos finitos · Muros de corte",
        icon="TRIA_DOWN" if o.expand_fem else "TRIA_RIGHT",
        emboss=False,
    )
    if not o.expand_fem:
        return
    try:
        m = frame_panel.state(ctx)
    except ValueError as e:
        _line(box, str(e), "ERROR")
        return
    if not m or not m.get("result", {}).get("seismic"):
        _line(box, "Marca los muros de corte y calcula el pórtico con sismo en ambos ejes.", "INFO")
        return
    walls = [p for p in m["parts"] if p["kind"] == frame_geometry.WALL]
    if not walls:
        _line(box, "Activa Muro de corte en las piezas IfcWall del pórtico.", "INFO")
        return
    count = sum(len(p.get("openings", [])) for p in walls)
    box.label(text=f"{len(walls)} muros · {count} vanos físicos · Q4 lineal")
    box.prop(o, "fem_step")
    box.prop(o, "fem_refine")
    box.prop(o, "fem_options", icon="PREFERENCES", toggle=True)
    if o.fem_options:
        for prop in ("fem_modulus", "fem_coupling", "fem_joint", "fem_soil", "soil_kpa"):
            box.prop(o, prop)
        _line(
            box,
            "0 en unión o balasto presupone rigidez infinita en esa interfaz. Para balasto se requiere zapata centrada. Usa datos del estudio de suelos.",
            "INFO",
        )
    box.operator(
        "lumora.wall_fem", text="Calcular edificio con membranas", icon="MOD_PHYSICS"
    ).action = "RUN"
    box.prop(o, "fem_whatif", toggle=True, icon="MOD_BOOLEAN")
    if o.fem_whatif:
        _line(
            box,
            "En metros desde el extremo inferior de menor X o Y local del muro. Afecta solo al cálculo MEF de los muros seleccionados.",
            "INFO",
        )
        for prop in ("fem_offset", "fem_width", "fem_sill", "fem_height"):
            box.prop(o, prop)
        box.operator("lumora.wall_fem", text="Añadir vano y calcular", icon="ADD").action = "ADD"
        box.operator(
            "lumora.wall_fem", text="Quitar vanos de ensayo y calcular", icon="REMOVE"
        ).action = "CLEAR"
    study = m.get("fem")
    if not study:
        return
    if study["settings"] != settings(o):
        _line(
            box,
            "Parámetros editados. Se muestra y exporta el último cálculo. Recalcula para actualizarlos.",
            "ERROR",
        )
    s = study["summary"]
    result = box.box()
    result.label(text=f"{s['elements']} Q4 · {s['openings']} vanos · {s['couplings']} acoples")
    result.label(text=f"Deriva MEF {s['drift']:.3%} · Barras {s['referenceDrift']:.3%}")
    diff = s["difference"]
    result.label(
        text="Sin comparar mallas" if diff is None else f"Variación máxima h/2 · {diff:.2%}",
        icon="ERROR" if diff is None or diff > 0.05 else "MOD_TRIANGULATE",
    )
    result.label(
        text=f"{s['outside']} fuera de límite · {s['pending']} por revisar",
        icon="ERROR" if s["outside"] else "INFO",
    )
    result.prop(o, "fem_overlay", icon="MESH_GRID", toggle=True)
    if o.fem_overlay:
        result.prop(o, "fem_field", text="")
        peak = max(max(p[o.fem_field]) for p in study["panels"])
        result.label(text=f"Azul 0   →   Rojo {peak:.3f} MPa")
        result.prop(ctx.scene.lumora_frame, "view", text="Deformada")
        if ctx.scene.lumora_frame.view != "NONE":
            result.prop(ctx.scene.lumora_frame, "gain")
    result.prop(o, "fem_index")
    if o.fem_index > len(study["panels"]):
        _line(result, "Solo hay " + str(len(study["panels"])) + " muros. Se muestra el último.", "INFO")
    p = study["panels"][min(o.fem_index, len(study["panels"])) - 1]
    result.label(text=p["host"], icon="OBJECT_DATA")
    result.label(text=f"Máx. |τ| {p['peakShear']:.3f} MPa · {p['peakCase']}")
    for i, b in enumerate(p["couplings"], 1):
        a, x, c, d = b["rect"]
        result.label(text=f"Vano {i} · {x - a:.2f} m · dintel {d - c:.2f} m")
        result.label(text=f"V izq./der. · {b['ends'][0]['V']:.1f} / {b['ends'][1]['V']:.1f} kN")
    for t in p["transfers"]:
        result.label(text=f"{t['z']:+.2f} m · {t['force']:.1f} kN · " + ("Losa" if t["slabs"] else "Nudo"))
    base = p["base"]
    result.label(text=f"Base · {base['shear']:.1f} kN · {base.get('footing', 'Sin zapata')}")
    if "pressure" in base:
        q = base["pressure"]["minimum"]
        result.label(
            text=f"q mín. {q:.1f} kPa" + (" · Despegue" if q < 0 else ""), icon="ERROR" if q < 0 else "INFO"
        )
    for row in study["rows"]:
        if row["state"] == "FUERA" and row["host"] == p["host"]:
            _line(result, row["item"] + " · " + row["detail"], "ERROR")
    _line(
        box,
        "Prediseño NEC y ACI. El pórtico de referencia usa sección bruta. Regenerar el pórtico borra el estudio y los vanos de ensayo.",
        "INFO",
    )
    draw_design(box, ctx, p)
    box.operator("lumora.wall_fem", text="Descartar estudio MEF", icon="TRASH").action = "DROP"


def batches(scene, m):
    import gpu
    from gpu_extras.batch import batch_for_shader

    panels = m["fem"]["panels"]
    field = scene.lumora_steel.fem_field
    opts = scene.lumora_frame
    scale = scene.unit_settings.scale_length
    peak = max(1e-12, max(max(p[field]) for p in panels))
    coords, colors, lines = [], [], []
    for p in panels:
        points = []
        axis = p["axis"]
        motion = p["displacements"].get(opts.view)
        for i, (x, z) in enumerate(p["points"]):
            q = p["origin"].copy()
            q[axis] += x + (opts.gain * motion[i][0] if motion else 0)
            q[2] += z + (opts.gain * motion[i][1] if motion else 0)
            q[1 - axis] += p["thickness"] / 2
            points.append(tuple(v / scale for v in frame_geometry.world(m, q)))
        for cell, value in zip(p["cells"], p[field]):
            r = value / peak
            colors.extend(
                [(min(1, 2 * r), 0.12 + 0.75 * (1 - abs(2 * r - 1)), min(1, 2 - 2 * r), 0.88)] * 6
            )
            coords.extend(points[cell[k]] for k in (0, 1, 2, 0, 2, 3))
            lines.extend(points[cell[k]] for k in (0, 1, 1, 2, 2, 3, 3, 0))
    shader = gpu.shader.from_builtin("SMOOTH_COLOR")
    return [
        (shader, batch_for_shader(shader, kind, {"pos": pos, "color": color}))
        for kind, pos, color in (
            ("TRIS", coords, colors),
            ("LINES", lines, [(0.01, 0.02, 0.05, 0.50)] * len(lines)),
        )
    ]


def draw_overlay(ctx):
    scene = ctx.scene
    steel = getattr(scene, "lumora_steel", None)
    from .resize_panel import FEM_PLAN

    show = current(ctx, FEM_PLAN)
    cache = frame_panel.CACHE
    if (
        not steel
        or not (steel.fem_overlay or show)
        or ctx.mode != "OBJECT"
        or not cache.get("valid")
        or cache.get("raw") != scene.get(frame_panel.KEY)
        or "fem" not in cache["data"]
    ):
        return
    import gpu

    opts = scene.lumora_frame
    key = steel.fem_field, opts.view, opts.gain, scene.unit_settings.scale_length
    if show:
        if "batch" not in FEM_PLAN:
            FEM_PLAN["batch"] = steel_batch(scene, cache["data"], FEM_PLAN)
    elif cache.get("femKey") != key:
        cache.update(femBatch=batches(scene, cache["data"]), femKey=key)
    depth, mask, blend = gpu.state.depth_test_get(), gpu.state.depth_mask_get(), gpu.state.blend_get()
    try:
        gpu.state.depth_test_set("NONE")
        gpu.state.depth_mask_set(False)
        gpu.state.blend_set("ALPHA")
        for shader, batch in FEM_PLAN["batch"] if show else cache["femBatch"]:
            shader.bind()
            batch.draw(shader)
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
        gpu.state.depth_mask_set(mask)


def preview(ctx, m, cages, o):
    from . import fem_design, steel_checks, steel_detail, steel_compare, resize_panel as ui

    if ui.WALL_PLAN or ui.PLAN or steel_compare.session(ctx):
        raise ValueError("Cierra la otra propuesta de dimensionamiento antes de revisar el armado MEF.")
    ui.clear()
    opts = settings(o)
    trial, new, iterations = fem_design.propose(m, o.wall_max, opts)
    combined = {**cages, **new}
    if sum(steel_detail.count(c) for c in combined.values()) > 30000:
        raise ValueError("Se superan las 30 000 barras admisibles en esta vista previa")
    audit = steel_checks.audit(trial, combined)
    blocks = []
    if len(audit["summary"].get("femSteel", [])) != len(new):
        raise ValueError("No se pudo verificar el armado de todos los muros")
    if trial["fem"]["additional"]:
        blocks.append("Hay vanos de ensayo. Modela los huecos físicos y recalcula.")
    if trial["fem"]["summary"]["outside"] or audit["summary"]["wallOutside"]:
        failures = [
            v for v in trial["fem"]["rows"] + audit["rows"] if v["state"] == "FUERA" and v["host"] in new
        ]
        blocks.extend(v["host"] + " · " + v["item"] + " · " + v["detail"] for v in failures[:4])
        if not failures:
            blocks.append("Revisa los controles fuera de límite del MEF o los muros.")
    locked, fixed = ui.restrictions(ctx.scene, new)
    original = {p["name"]: p for p in m["input"]["parts"]}
    for p in trial["input"]["parts"]:
        n = p["name"]
        if n in locked or n in fixed and p != original[n]:
            blocks.append(n + " · " + fixed[n])
    ui.FEM_PLAN.update(
        scene=ctx.scene.as_pointer(),
        raw=ctx.scene[frame_panel.KEY],
        source=steel_checks.fingerprint(m, cages),
        after=audit["summary"],
        recipes={n: c["options"] for n, c in new.items()},
        proposed=new,
        data=trial["input"],
        changed=list(new),
        iterations=iterations,
        netSettings=opts,
        limit=o.wall_max,
        signature=steel_compare.signature(audit, trial, combined),
        blocks=blocks,
    )


def current(ctx, plan):
    s = ctx.scene
    o = s.lumora_steel
    return bool(
        plan
        and plan["scene"] == s.as_pointer()
        and plan["raw"] == s.get(frame_panel.KEY)
        and plan["netSettings"] == settings(o)
        and plan["limit"] == o.wall_max
    )


class LUMORA_OT_fem_steel(bpy.types.Operator):
    bl_idname = "lumora.fem_steel"
    bl_label = "Predimensionar muros con esfuerzos MEF"
    bl_description = "Usa los esfuerzos de la malla calculada para proponer el armado del muro antes de confirmarlo"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(s, s, "") for s in ("PREVIEW", "APPLY", "CANCEL")], options={"SKIP_SAVE"}
    )

    def execute(self, ctx):
        from . import rebar_panel, resize_panel as ui

        try:
            plan = ui.FEM_PLAN
            if self.action == "CANCEL":
                plan.clear()
            else:
                m = frame_panel.solved(ctx)
                o = ctx.scene.lumora_steel
                cages = rebar_panel.collect(ctx.scene, m, replace_net=True)
                if self.action == "PREVIEW":
                    preview(ctx, m, cages, o)
                else:
                    if not current(ctx, plan):
                        raise ValueError("La propuesta caducó. Vuelve a calcularla.")
                    if plan["blocks"]:
                        raise ValueError(plan["blocks"][0])
                    ui.apply(ctx, m, cages, plan)
                    ui.clear()
                    o.fem_overlay = False
                    self.report({"INFO"}, "Armado MEF aplicado. Revisa los controles pendientes.")
            ui.redraw(ctx)
            return {"FINISHED"}
        except ui.ERRORS + (ArithmeticError, MemoryError) as exc:
            self.report({"WARNING"}, str(exc) or "Memoria insuficiente. Aumenta el paso.")
            return {"CANCELLED"}


def draw_design(box, ctx, p):
    from .resize_panel import FEM_PLAN as plan
    from .structural_panel import _line

    o = ctx.scene.lumora_steel
    box.prop(o, "wall_max")
    host = ctx.scene.objects.get(p["host"])
    from .rebar_panel import KEY

    if host and host.get(KEY):
        import json

        try:
            options = json.loads(host[KEY])
            if options.get("fem"):
                spec = json.loads(options["spec"])
                box.label(text=f"Armado guardado · Ø{spec['web']} @ {spec['spacing']} mm", icon="MESH_GRID")
        except (TypeError, KeyError, ValueError, AttributeError):
            _line(box, "Revisa la información del armado guardado.", "ERROR")
    box.operator(
        "lumora.fem_steel", text="Dimensionar y previsualizar armado", icon="MOD_WIREFRAME"
    ).action = "PREVIEW"
    if not current(ctx, plan):
        return
    row = box.box()
    stats = plan["after"]["femSteel"]
    row.label(
        text=f"{len(stats)} muros · {sum(r['kg'] for r in stats):.1f} kg · {plan['iterations']} iter."
    )
    s = plan["proposed"][p["host"]]["spec"]
    row.label(text=f"{p['host']} · {p['thickness'] * 1000:g} → {s['thickness']:g} mm")
    row.label(text=f"Doble malla Ø{s['web']} @ {s['spacing']} mm")
    row.label(text=f"Bordes {s['edge']} mm · 4 Ø{s['main']} · Ø{s['tie']} @ {s['pitch']}")
    row.label(text=f"Uso N-M {s['pm']:.1%} · Corte {s['shear']:.1%}")
    for i, b in enumerate(s["beams"], 1):
        row.label(text=f"Acople {i} · {b['count']} Ø{b['main']} por cara · Ø{b['tie']} @ {b['pitch']}")
        if b["diagonal"]:
            row.label(text=f"Diagonales 2 × 4 Ø{b['diagonal']}")
    _line(
        row,
        "Verde · bordes. Rosa · jambas. Ámbar · acoples. Revisa anclajes, interferencias y cimentación. Se sustituye el acero de todos los muros.",
        "INFO",
    )
    for reason in plan["blocks"]:
        _line(row, reason, "ERROR")
    buttons = row.row()
    apply = buttons.row()
    apply.enabled = not plan["blocks"]
    apply.operator("lumora.fem_steel", text="Aplicar", icon="CHECKMARK").action = "APPLY"
    buttons.operator("lumora.fem_steel", text="Cancelar").action = "CANCEL"


def steel_batch(scene, m, plan):
    import gpu
    from gpu_extras.batch import batch_for_shader
    from .reinforcement import paths

    coords, colors = [], []
    scale = scene.unit_settings.scale_length
    for cage in plan["proposed"].values():
        for role, _, pts in paths(cage, m["basis"]):
            name = role.lower()
            color = next(
                (
                    rgb
                    for key, rgb in (
                        ("jamba", (0.95, 0.18, 0.43)),
                        ("diagonal", (0.81, 0.16, 1)),
                        ("acople", (1, 0.6, 0.03)),
                        ("antepecho", (1, 0.6, 0.03)),
                        ("borde", (0.1, 0.86, 0.46)),
                    )
                    if key in name
                ),
                (0.08, 0.64, 1),
            )
            line = [tuple(q / scale for q in v) for v in pts]
            for a, b in zip(line, line[1:]):
                coords.extend((a, b))
                colors.extend([(*color, 0.78)] * 2)
    shader = gpu.shader.from_builtin("SMOOTH_COLOR")
    return [(shader, batch_for_shader(shader, "LINES", {"pos": coords, "color": colors}))]
