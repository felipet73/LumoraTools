"""Transient review and transactional replacement of local rectangular hosts."""

import json

import bpy
import numpy as np

from . import bim, frame_exchange, frame_panel, steel_checks, steel_resize
from .frame_geometry import identity


# Only one outstanding preview. Keep Blender objects and computed matrices
# out of both the .blend and the preview, including across undo/file changes.
PLAN = {}


@bpy.app.handlers.persistent
def clear(*_):
    PLAN.clear()


def fingerprint(model, cages):
    options = {k: v["options"] for k, v in cages.items()}
    return identity(frame_exchange.revision(model), frame_exchange.encode(options))


def describe(c):
    if c.get("grids"):
        return [f"{key} Ø{g['d']} / {g['pitch']:.1f}" for key, g in c["grids"].items()]
    o = c["options"]
    if c["kind"] == "Columna":
        bars = f"{len(c['bars'])} Ø{o['vertical_d']}"
    else:
        bars = f"{o['top']} Ø{o['top_d']} + {o['bottom']} Ø{o['bottom_d']}"
    lines = [
        f"{c['width']:g} × {c['depth']:g} · L {c['length']:g}",
        bars,
        f"E Ø{o['tie']} / {o['start_pitch']}–{o['pitch']}–{o['end_pitch']}",
    ]
    if o["cross"] and c["kind"] == "Columna":
        lines.append(f"Amarres por estribo · {len(c['crosses'])}")
    lines.append(f"Recubrimiento {o['cover']} · Eje {o['offset']}")
    if o["lap"]:
        lines.append(f"Traslape {o['lap']} en {o['lap_at']} / {o['lap_next']}")
    if o["anchor_start"] or o["anchor_end"]:
        lines.append(f"Anclajes {o['anchor_start']} / {o['anchor_end']}")
    return lines


def prepare(ctx, model, cages):
    from .rebar_panel import host

    opts = ctx.scene.lumora_steel
    selection = {h.name for obj in ctx.selected_objects if (h := host(obj))} if opts.selected_only else None
    updated, new, stats = steel_resize.size(model, cages, opts.increment, opts.growth, selection)
    names = stats["changed"]
    return dict(
        scene=ctx.scene.as_pointer(),
        source=fingerprint(model, cages),
        data=updated["input"],
        recipes={n: new[n]["options"] for n in names},
        details={n: (describe(cages[n]), describe(new[n])) for n in names},
        **stats,
    )


def reshape(obj, basis, scale, part):
    """Edit a private mesh copy in grid coordinates. Keep object, parent and local axes."""
    c, s = basis
    matrix = np.array(obj.matrix_world)
    world = scale * np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) @ matrix[:3]
    t = world[:, :3]
    vertices = obj.data.vertices
    xyz = np.empty(3 * len(vertices), dtype=np.float32)
    vertices.foreach_get("co", xyz)
    grid = xyz.reshape(-1, 3) @ t.T + world[:, 3]
    lo = np.array(part["lo"])
    grid = lo + (grid - grid.min(axis=0)) * (np.array(part["hi"]) - lo) / np.ptp(grid, axis=0)
    vertices.foreach_set("co", ((grid - world[:, 3]) @ np.linalg.inv(t).T).astype(np.float32).ravel())
    obj.data.update()


def apply(ctx, model, cages, plan):
    from . import rebar_panel as steel_ui
    from .scene import _bonsai_file

    scene = ctx.scene
    if plan.get("scene") != scene.as_pointer() or plan["source"] != fingerprint(model, cages):
        raise ValueError("La propuesta caducó. Vuelve a calcularla.")
    scale = scene.unit_settings.scale_length
    old_parts = {p["name"]: p for p in model["input"]["parts"]}
    shapes = {p["name"]: p for p in plan["data"]["parts"] if p != old_parts[p["name"]]}
    if not shapes.keys() <= plan["recipes"].keys():
        raise ValueError("Hay cambios geométricos fuera de la propuesta")
    originals = {}
    old = []
    tool, _ = _bonsai_file()
    for name in plan["changed"]:
        obj = scene.objects[name]
        items = steel_ui.children(obj)
        if any(
            x.library or x.override_library or len(x.users_scene) != 1 or not x.users_collection
            for x in [obj, *items]
        ):
            raise ValueError("Usa piezas locales de una sola escena · " + name)
        if name in shapes and (
            obj.data.library
            or obj.data.shape_keys
            or obj.modifiers
            or obj.animation_data
            or obj.data.animation_data
            or obj.get("ifc_definition_id")
            or bim.linked_entity(obj, tool)
        ):
            raise ValueError(
                "La sección requiere una malla local editable sin vínculo IFC ni modificadores · " + name
            )
        old.extend(items)
        originals[obj] = (obj.data, obj[steel_ui.KEY])
    raw = scene[frame_panel.KEY]
    made = []
    try:
        for name, p in shapes.items():
            obj = scene.objects[name]
            obj.data = obj.data.copy()
            reshape(obj, model["basis"], scale, p)
        ctx.view_layer.update()
        actual = frame_panel.inputs(ctx)
        if actual != plan["data"]:
            raise ValueError("Las dimensiones obtenidas no coinciden con la propuesta")
        solved = steel_resize.solve(actual, model["format"])
        parts = {p["name"]: p for p in solved["parts"]}
        for name, recipe in plan["recipes"].items():
            obj = scene.objects[name]
            cage = steel_ui.steel.layout(parts[name], recipe)
            made.extend(steel_ui.place(obj, cage, solved["basis"], scale))
            obj[steel_ui.KEY] = json.dumps(recipe)
        ctx.view_layer.update()
        rebuilt = steel_ui.collect(scene, solved, skip=set(old))
        summary = steel_checks.audit(solved, rebuilt)["summary"]
        # Compare counts exactly. Last-bit differences may arise when the
        # saved model was solved with a different linear algebra backend.
        if any(
            not np.isclose(value, plan["after"][key], rtol=1e-9, atol=1e-12)
            if isinstance(value, float) and plan["after"][key] is not None
            else value != plan["after"][key]
            for key, value in summary.items()
        ):
            raise ValueError("El recálculo no coincide con la propuesta")
        frame_panel.save(ctx, solved)
    except Exception:
        steel_ui.remove(made)
        for obj, (mesh, recipe) in originals.items():
            obj[steel_ui.KEY] = recipe
            if obj.data != mesh:
                changed = obj.data
                obj.data = mesh
                if not changed.users:
                    bpy.data.meshes.remove(changed)
        scene[frame_panel.KEY] = raw
        frame_panel.CACHE.clear()
        ctx.view_layer.update()
        raise
    if ctx.active_object in old:
        ctx.view_layer.objects.active = ctx.active_object.parent
        ctx.active_object.select_set(True)
    steel_ui.remove(old)
    for mesh in {mesh for mesh, _ in originals.values()}:
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
    ctx.view_layer.update()


class LUMORA_OT_steel_resize(bpy.types.Operator):
    bl_idname = "lumora.steel_resize"
    bl_label = "Redimensionar pórtico"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(v, v, "") for v in ("PREVIEW", "APPLY", "CANCEL")], options={"SKIP_SAVE"}
    )

    def execute(self, ctx):
        from .rebar_panel import collect

        if self.action == "CANCEL":
            clear()
            return {"FINISHED"}
        try:
            model = frame_panel.solved(ctx)
            cages = collect(ctx.scene, model)
            if self.action == "PREVIEW":
                clear()
                PLAN.update(prepare(ctx, model, cages))
                ctx.scene.lumora_steel.change_index = 1
                self.report({"INFO"}, "Revisa los cambios y controles pendientes en Acero")
            else:
                apply(ctx, model, cages, PLAN)
                self.report({"INFO"}, f"Pórtico recalculado · {PLAN['after']['outside']} fuera de límite")
                clear()
            return {"FINISHED"}
        except (ValueError, KeyError, RuntimeError, TypeError, np.linalg.LinAlgError) as exc:
            clear()
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def draw(ui, ctx):
    opts = ctx.scene.lumora_steel
    box = ui.box()
    box.prop(
        opts,
        "expand_resize",
        text="Redimensionar",
        icon="TRIA_DOWN" if opts.expand_resize else "TRIA_RIGHT",
        emboss=False,
    )
    if not opts.expand_resize:
        return
    if PLAN.get("scene") != ctx.scene.as_pointer():
        box.label(text="Pórtico calculado · milímetros")
        box.prop(opts, "selected_only")
        box.prop(opts, "increment")
        box.prop(opts, "growth")
        box.label(text="0 para ajustar solo el acero")
        box.operator("lumora.steel_resize", text="Calcular propuesta", icon="VIEWZOOM").action = "PREVIEW"
        return
    first, last = PLAN["before"], PLAN["after"]
    box.label(text=f"{PLAN['attempts']} alternativas · {len(PLAN['changed'])} piezas")
    for label, key in [
        ("Fuera de límite", "outside"),
        ("Extremos fuera", "biaxialOutside"),
        ("Por revisar", "pending"),
    ]:
        box.label(text=f"{label}   {first[key]} → {last[key]}")
    if first["maxBiaxial"] is not None and last["maxBiaxial"] is not None:
        box.label(text=f"Uso máx.   {first['maxBiaxial']:.1%} → {last['maxBiaxial']:.1%}")
    box.prop(opts, "change_index", text=f"Cambio de {len(PLAN['changed'])}")
    name = PLAN["changed"][min(opts.change_index, len(PLAN["changed"])) - 1]
    box.label(text=name + " · mm")
    for label, lines in zip(("Actual", "Propuesta"), PLAN["details"][name]):
        panel = box.box()
        panel.label(text=label)
        for line in lines:
            panel.label(text=line)
    if last["outside"]:
        box.label(text="Aún hay límites excedidos", icon="ERROR")
    box.label(text="Preliminar · revisar con especialista")
    box.operator("lumora.steel_resize", text="Aplicar y recalcular", icon="CHECKMARK").action = "APPLY"
    box.operator("lumora.steel_resize", text="Descartar").action = "CANCEL"
