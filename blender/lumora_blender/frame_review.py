"""Blender presentation for load-combination differences. Never edits meshes or materials."""

import bpy
from bpy.props import EnumProperty

from . import frame_benchmark as bench, frame_differences as diff, frame_exchange

KINDS = [
    ("all", "Todos los resultados", ""),
    ("reaction", "Reacciones", "Fuerzas y momentos en apoyos"),
    ("displacement", "Desplazamientos y giros", "Traslaciones y giros en nudos"),
    ("section", "Esfuerzos en barras", "Secciones a 0, 50 y 100 % de la longitud"),
    ("shell", "Láminas", "Resultantes por unidad de longitud"),
    ("wall", "Muros · membrana", "Acciones en la interfaz"),
    ("slab", "Losas · membrana", "Acciones en la interfaz"),
]


def redraw(ctx):
    for area in ctx.screen.areas if ctx.screen else ():
        if area.type == "VIEW_3D":
            area.tag_redraw()


def hide(ctx):
    from .frame_panel import CACHE

    CACHE.pop("difference", None)
    CACHE.pop("settings", None)
    redraw(ctx)


def visible(ctx):
    from .frame_panel import CACHE, review_limits

    view = CACHE.get("difference")
    if view and view["scene"] == ctx.scene and CACHE.get("valid") and view["limits"] == review_limits(ctx):
        return view
    return None


def show(ctx, model, case, pair, kind, focus=False):
    from . import frame_panel

    study = model["comparison"]
    if (
        study["revision"] != frame_exchange.revision(model)
        or study["limits"] != frame_panel.review_limits(ctx)
        or not study.get("evaluation")
    ):
        raise ValueError("Actualiza la comparación antes de resaltar.")
    result, points = diff.compare(model, study, case, pair, kind)
    scale = ctx.scene.unit_settings.scale_length
    groups, locations = diff.geometry(model, points, scale)
    opts = ctx.scene.lumora_frame
    combos = diff.combinations(study)
    ci = next(i for i, c in enumerate(combos) if c["case"] == case)
    pi = next(i for i, s in enumerate(combos[ci]["stats"]) if s["pair"] == pair)
    opts.diff_case, opts.diff_pair, opts.diff_kind = ci + 1, pi + 1, kind
    hide(ctx)
    frame_panel.CACHE["difference"] = dict(
        scene=ctx.scene,
        result=result,
        limits=study["limits"],
        groups=groups,
    )
    if focus and points and ctx.screen:
        worst = result["worst"]
        center = locations[worst["kind"], worst["id"], worst["station"]]
        for area in ctx.screen.areas:
            if area.type != "VIEW_3D":
                continue
            view = area.spaces.active.region_3d
            if view and view.view_perspective != "CAMERA":
                view.view_location = center
                view.view_distance = 4.0 / scale
                break
    return result


def save(ctx, model, study):
    from . import frame_panel

    model = dict(model, comparison=study)
    frame_panel.save(ctx, model)
    frame_panel.CACHE.update(raw=ctx.scene[frame_panel.KEY], data=model, valid=True)
    opts = ctx.scene.lumora_frame
    opts.lateral_pair, opts.lateral_case, opts.lateral_page = 1, 1, 1
    first = next(((p, c) for p, pair in enumerate(study.get("seismic", []), 1)
                  for c, g in enumerate(pair["groups"], 1) if g["outside"]), None)
    if first:
        opts.lateral_pair, opts.lateral_case = first
    selected = diff.critical(study)
    if selected:
        ci, _, pair = selected
        return show(ctx, model, diff.combinations(study)[ci]["case"], pair["pair"], "all")
    opts.diff_case, opts.diff_pair, opts.diff_kind = 1, 1, "all"
    return None


def refresh(ctx, model):
    from .frame_panel import review_limits

    study = model["comparison"]
    if not study.get("reports") or study["revision"] != frame_exchange.revision(model):
        raise ValueError("Importa los resultados de la revisión vigente.")
    new = bench.assess(bench.reference(model), study["reports"], study["revision"], review_limits(ctx))
    return new, save(ctx, model, new)


def choices(study, opts):
    combos = diff.combinations(study)
    if not combos:
        raise ValueError("No hay combinaciones activas.")
    if not 1 <= opts.diff_case <= len(combos):
        raise ValueError(f"Selecciona una combinación del 1 al {len(combos)}.")
    combo = combos[opts.diff_case - 1]
    if not 1 <= opts.diff_pair <= len(combo["stats"]):
        raise ValueError(f"Selecciona un par del 1 al {len(combo['stats'])}.")
    pair = combo["stats"][opts.diff_pair - 1]["pair"]
    return combo, pair


class LUMORA_OT_frame_differences(bpy.types.Operator):
    bl_idname = "lumora.frame_differences"
    bl_label = "Revisar diferencias de cálculo"
    bl_description = (
        "Usa los resultados de esta revisión sin modificar el modelo ni ejecutar programas externos"
    )
    action: EnumProperty(
        items=[
            ("show", "Mostrar", ""),
            ("focus", "Enfocar", ""),
            ("hide", "Ocultar", ""),
            ("refresh", "Actualizar", ""),
        ]
    )

    def execute(self, ctx):
        from .frame_panel import solved

        try:
            if self.action == "hide":
                hide(ctx)
                return {"FINISHED"}
            model = solved(ctx)
            if self.action == "refresh":
                _, result = refresh(ctx, model)
            else:
                opts = ctx.scene.lumora_frame
                combo, pair = choices(model["comparison"], opts)
                result = show(ctx, model, combo["case"], pair, opts.diff_kind, self.action == "focus")
            if result:
                self.report(
                    {"INFO"},
                    f"Ubicaciones · {result['locations']} · Fuera · {result['outside']} · Sin dato · {result['missing']}",
                )
            else:
                self.report(
                    {"INFO"}, "Sin excesos entre los resultados disponibles. Revisa los pendientes."
                )
            return {"FINISHED"}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def lateral_panel(ui, opts, study):
    from .structural_panel import _line

    pairs = study.get("seismic")
    if not pairs:
        return
    box = ui.box()
    box.prop(opts, "lateral_open")
    if not opts.lateral_open:
        return
    if len(pairs) > 1 or opts.lateral_pair > 1:
        box.prop(opts, "lateral_pair", text=f"Par de motores · 1 a {len(pairs)}")
    if opts.lateral_pair > len(pairs):
        _line(box,"Revisa el número del par de motores.", "INFO")
        return
    pair = pairs[opts.lateral_pair - 1]
    groups = pair["groups"]
    _line(box," → ".join(study["sources"][i] for i in pair["pair"]))
    flagged = [str(i) for i, g in enumerate(groups, 1) if g["outside"]]
    if flagged:
        _line(box, "Grupos fuera de margen · " + ", ".join(flagged), "ERROR")
    box.prop(opts,"lateral_case",text=f"Grupo · 1 a {len(groups)}")
    if opts.lateral_case > len(groups):
        _line(box,"Elige el grupo 1 para los modos o uno posterior para las cargas.", "INFO")
        return
    data = groups[opts.lateral_case - 1]
    _line(box, f"{data['case']} · {data['outside']} fuera · {data['missing']} pendientes")
    if data["notes"]:
        _line(box, "Posibles causas y comprobaciones", "INFO")
        for note in data["notes"]:
            _line(box,note)
    modal = data["case"] == "Modal XY"
    if data["case"].startswith("NEC "):
        _line(box, "Flexibilidad de cada motor · posproceso NEC común. Derivas de borde con P-Δ · 1000 ppm = 0,1 %.")
    else:
        _line(box, "Masa común XY · modos por objetivo. Δ de masa en puntos porcentuales." if modal else
              "Deriva media de primer orden · 1000 ppm = 0,1 %. Cortante = −Σ reacciones.")
    rows = data["rows"]
    pages = (len(rows)+5)//6
    if pages>1 or opts.lateral_page>1:
        box.prop(opts,"lateral_page",text=f"Página · 1 a {pages}")
    if opts.lateral_page>pages:
        _line(box,"Vuelve a la primera página.", "INFO")
        return
    def fmt(value):
        return "—" if value is None else f"{value:.5g}"
    start = (opts.lateral_page-1)*6
    for row in rows[start:start+6]:
        cell = box.box()
        cell.alert = row["state"]=="Revisar"
        _line(cell,row["label"]+" · "+row["state"])
        _line(cell, f"{fmt(row['a'])} → {fmt(row['b'])} {row['unit']}")
        if row["delta"] is not None:
            _line(cell, f"Δ {fmt(row['delta'])} · margen {fmt(row['limit'])}")
        if "mac" in row:
            _line(cell,"MAC o subespacio · "+fmt(row["mac"]))


def panel(ui, ctx, study):
    from .frame_panel import review_limits
    from .structural_panel import _line

    box = ui.box()
    box.label(text="Diferencias por combinación · 3D")
    opts = ctx.scene.lumora_frame
    box.operator("lumora.frame_differences", text="Reevaluar tolerancias", icon="FILE_REFRESH").action = (
        "refresh"
    )
    if not study.get("evaluation") or study["limits"] != review_limits(ctx):
        _line(box, "Reevalúa los resultados guardados antes de usar los nuevos márgenes.", "INFO")
        return
    lateral_panel(ui, opts, study)
    combos = diff.combinations(study)
    if not combos:
        return
    box.prop(opts, "diff_case", text=f"Combinación · {len(combos)} en total")
    if len(combos[0]["stats"]) > 1 or opts.diff_pair > 1:
        box.prop(opts, "diff_pair", text=f"Par de motores · {len(combos[0]['stats'])} en total")
    try:
        combo, pair = choices(study, opts)
    except ValueError as exc:
        _line(box, str(exc), "INFO")
        if visible(ctx):
            box.operator("lumora.frame_differences", text="Ocultar diferencias", icon="HIDE_ON").action = (
                "hide"
            )
        return
    _line(box, combo["case"] + " · " + " ".join(f"{k:+g}{c}" for c, k in combo["factors"].items()))

    def names(indices):
        return " → ".join(study["sources"][i] for i in indices)

    _line(box, names(pair))
    box.prop(opts, "diff_kind", text="")
    stats = combo["stats"][opts.diff_pair - 1]
    counts = stats if opts.diff_kind == "all" else stats["byKind"].get(opts.diff_kind)
    if counts:
        _line(
            box,
            f"Selección · {counts['compared']} comparados · {counts['outside']} fuera · {counts['missing']} sin dato",
        )
    else:
        _line(box, "El modelo no tiene este tipo de resultado.", "INFO")
    row = box.row(align=True)
    row.enabled = bool(counts and counts["compared"])
    row.operator("lumora.frame_differences", text="Resaltar", icon="HIDE_OFF").action = "show"
    focus = row.row(align=True)
    focus.enabled = bool(counts and counts["outside"])
    focus.operator("lumora.frame_differences", text="Enfocar mayor", icon="VIEWZOOM").action = "focus"
    view = visible(ctx)
    if not view:
        return
    result = view["result"]
    _line(
        box,
        "Vista · "
        + result["case"]
        + " · "
        + names(result["pair"])
        + " · "
        + next(label for key, label, _ in KINDS if key == result["kind"]),
    )
    _line(
        box,
        f"Ubicaciones · {result['locations']} · Fuera · {result['outside']} · Sin dato · {result['missing']}",
    )
    if result["outside"]:
        _line(box, "Aro rojo · reacción. Cruz rosa · movimiento. Naranja · esfuerzo.")
        w = result["worst"]
        station = "" if w["station"] is None else f" · x/L {w['station']:g}"
        _line(
            box,
            f"{w['name']}{station} · {w['field']} · {w['a']:.5g} → {w['b']:.5g} · Δ {w['delta']:+.5g} · margen {w['limit']:.5g} {w['unit']}",
        )
    box.operator("lumora.frame_differences", text="Ocultar diferencias", icon="HIDE_ON").action = "hide"
