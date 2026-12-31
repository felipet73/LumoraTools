"""Transient review and transactional replacement of local rectangular hosts."""

import json
from math import atan2

import bpy
import numpy as np

from . import bim, frame_panel, steel_checks, steel_resize, steel_compare as compare
from .steel_checks import fingerprint


# Only one outstanding preview. Keep Blender objects and computed matrices
# out of both the .blend and the preview, including across undo/file changes.
PLAN = {}
COMMERCIAL_RUN = {}
WALL_PLAN = {}
FEM_PLAN = {}
LAST = {}
BATCHES = {}
ERRORS = (ValueError, KeyError, RuntimeError, TypeError, np.linalg.LinAlgError)


@bpy.app.handlers.persistent
def clear(*_):
    compare.clear()
    PLAN.clear()
    COMMERCIAL_RUN.clear()
    WALL_PLAN.clear()
    FEM_PLAN.clear()
    LAST.clear()
    BATCHES.clear()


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
    if "pieces" in c:
        lines.append(f"Continuidad · {len(c['pieces'])} inicios · {c['splices']} traslapes")
    if o["lap"]:
        lines.append(f"Traslape {o['lap']} en {o['lap_at']} / {o['lap_next']}")
    joint = o.get("joint", {})
    if "ends" in joint:
        lines.append(f"Capas · subir {joint['up']} / bajar {joint['down']} mm")
        for label, end in zip(("Inicio", "Fin"), joint["ends"]):
            for face, spec in end.items():
                kind = "cabeza" if "head" in spec else f"gancho girado {spec['angle']}°"
                lines.append(f"{label} · {face} · {spec['reach']:g} mm · {kind}")
    elif o["anchor_start"] or o["anchor_end"]:
        lines.append(f"Anclajes {o['anchor_start']} / {o['anchor_end']}")
    return lines


def proposed_details(model, cages, names):
    parts = {p["name"]: p for p in model["parts"]}
    result = {}
    for name in names:
        dims = " × ".join(f"{v*1000:.0f}" for v in parts[name]["size"])
        cage = cages.get(name)
        if not cage:
            result[name] = [dims, "Sin armado"]
        elif cage.get("wall"):
            result[name] = [dims, "Jaula de muro reajustada"]
        else:
            result[name] = describe(cage)
    return result


def prepare(ctx, model, cages, drift=False, columns=False, continuity=False, joints=False):
    from . import frame_drift
    from .rebar_panel import host

    opts = ctx.scene.lumora_steel
    selection = {h.name for obj in ctx.selected_objects if (h := host(obj))} if opts.selected_only else None
    locked, fixed = restrictions(ctx.scene, [p["name"] for p in model["parts"]] if drift else cages)
    if continuity or joints:
        from . import steel_continuity, steel_joints
        search = steel_joints.search if joints else steel_continuity.search
        settings = {k: getattr(opts, "joint_" + k) for k in (
            "heads", "head_d", "head_t", "top_d", "top_t", "mechanical", "clear", "sleeve_d", "sleeve_l", "fu", "capacity", "ref"
        )} if joints else {}
        updated, new, stats = yield from search(
            model, cages, opts.stock_mm, opts.auto_foot, selection, locked,
            **({"settings": settings} if joints else {})
        )
        stats["stackPlan"] = True
        stats["signature"] = compare.signature(steel_checks.audit(updated, new), updated, new)
    else:
        search = frame_drift.correct if drift else steel_resize.search
        updated, new, stats = yield from search(
            model, cages, opts.increment, opts.growth, selection, opts.rounds,
            opts.neighbours, locked, fixed, interactive=True,
            **({"columns_only": True} if columns else {}),
        )
    return proposal(ctx, model, cages, updated, new, stats)


def proposal(ctx, model, cages, updated, new, stats):
    names = stats["changed"]
    before = proposed_details(model, cages, names)
    after = proposed_details(updated, new, names)
    return dict(
        scene=ctx.scene.as_pointer(),
        source=fingerprint(model, cages),
        data=updated["input"],
        recipes={n: new[n]["options"] for n in names if n in new},
        bare=[n for n in names if n not in new],
        details={n: (before[n], after[n]) for n in names},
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


def restrictions(scene, names):
    from . import rebar_panel
    from .scene import _bonsai_file

    locked = {}
    fixed = {}
    tool, _ = _bonsai_file()
    for name in names:
        obj = scene.objects[name]
        if any(
            x.library or x.override_library or len(x.users_scene) != 1 or not x.users_collection
            for x in [obj, *rebar_panel.children(obj)]
        ):
            locked[name] = fixed[name] = "Pieza o acero vinculado o compartido entre escenas."
        elif (
            obj.data.library
            or obj.data.shape_keys
            or obj.modifiers
            or obj.animation_data
            or obj.data.animation_data
        ):
            fixed[name] = "Sección fija por malla vinculada, animación o modificadores."
        elif obj.get("ifc_definition_id") or bim.linked_entity(obj, tool):
            fixed[name] = "Sección fija por vínculo IFC."
    return locked, fixed


def insert(scene, part, basis, scale, created):
    from .frame_geometry import WALL, world

    name = part["name"]
    if bpy.data.objects.get(name):
        raise ValueError("Nombre ocupado · " + name)
    mesh = bpy.data.meshes.new(name)
    try:
        obj = bpy.data.objects.new(name, mesh)
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise
    created.append(obj)
    spans = [(high - low) / (2 * scale) for low, high in zip(part["lo"], part["hi"])]
    center = [(low + high) / 2 for low, high in zip(part["lo"], part["hi"])]
    a, b, h = spans
    vertices = [(x, y, z) for z in (-h, h) for x, y in ((-a, -b), (a, -b), (a, b), (-a, b))]
    mesh.from_pydata(
        vertices, [], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    )
    mesh.update()
    obj.location = [v / scale for v in world({"basis": basis}, center)]
    obj.rotation_euler.z = atan2(basis[1], basis[0])
    obj["ifc_class"], obj["ifc_storey"] = part["kind"], part["storey"]
    obj.lumora_frame.shear_wall = part["kind"] == WALL
    obj.lumora_frame.support = part["support"]
    obj.lumora_member.fc = part["fc"]
    obj.lumora_member.density = part["density"]
    scene.collection.objects.link(obj)


def apply(ctx, model, cages, plan):
    from . import rebar_panel as steel_ui

    scene = ctx.scene
    if plan.get("scene") != scene.as_pointer() or plan["source"] != fingerprint(model, cages):
        raise ValueError("La propuesta caducó. Vuelve a calcularla.")
    scale = scene.unit_settings.scale_length
    old_parts = {p["name"]: p for p in model["input"]["parts"]}
    added = {p["name"]: p for p in plan["data"]["parts"] if p["name"] not in old_parts}
    if (
        set(added) != set(plan.get("additions", ()))
        or added
        and "comparison" not in plan
        and "wallInputs" not in plan
    ):
        raise ValueError("Elementos nuevos fuera de la comparación")
    shapes = {
        p["name"]: p for p in plan["data"]["parts"] if p["name"] in old_parts and p != old_parts[p["name"]]
    }
    bare = {n for n in plan.get("bare", []) if n not in cages and n in plan["changed"]}
    if not shapes.keys() <= plan["recipes"].keys() | bare:
        raise ValueError("Hay cambios geométricos fuera de la propuesta")
    originals = {}
    old = []
    if not plan["changed"] and not added:
        raise ValueError("No hay cambios que aplicar")
    locked, fixed = restrictions(scene, plan["changed"])
    for name in plan["changed"]:
        if name in locked or name in shapes and name in fixed:
            raise ValueError(f"{name} · {fixed[name]}")
        obj = scene.objects[name]
        items = steel_ui.children(obj)
        old.extend(items)
        originals[obj] = (obj.data, obj.get(steel_ui.KEY))
    raw = scene[frame_panel.KEY]
    made, created = [], []
    try:
        for p in added.values():
            insert(scene, p, model["basis"], scale, created)
        for name, p in shapes.items():
            obj = scene.objects[name]
            obj.data = obj.data.copy()
            reshape(obj, model["basis"], scale, p)
        ctx.view_layer.update()
        actual = frame_panel.inputs(ctx)
        if actual != plan["data"]:
            raise ValueError("Las dimensiones obtenidas no coinciden con la propuesta")
        solved = steel_resize.solve(actual, model["format"])
        if "jointLibrary" in plan:
            if actual != model["input"]:
                raise ValueError("El rediseño comercial solo modifica el armado de los nudos.")
            solved = {**model, **solved, "jointLibrary": plan["jointLibrary"]}
        elif "jointLibrary" in model:
            solved["jointLibrary"] = model["jointLibrary"]
        if "netSettings" in plan:
            from . import wall_fem

            solved["fem"] = wall_fem.study(solved, **plan["netSettings"])
        parts = {p["name"]: p for p in solved["parts"]}
        for name, recipe in plan["recipes"].items():
            obj = scene.objects[name]
            cage = steel_ui.steel.layout(parts[name], recipe)
            made.extend(steel_ui.place(obj, cage, solved["basis"], scale))
            obj[steel_ui.KEY] = json.dumps(recipe)
        ctx.view_layer.update()
        rebuilt = steel_ui.collect(scene, solved, skip=set(old))
        report = steel_checks.audit(solved, rebuilt)
        summary = report["summary"]
        if any(k in plan for k in ("comparison", "wallInputs", "netSettings", "stackPlan")) and compare.signature(
            report, solved, rebuilt
        ) != plan["signature"]:
            raise ValueError("El resultado aplicado difiere del recálculo. Se revierte la operación.")
        if any("columns" in step for step in plan.get("history", [])):
            # Revalidate every storey and end against the live reconstruction.
            original = steel_checks.audit(model, cages)
            reason = steel_resize.rejection(original, report)
            if reason:
                raise ValueError("Se revierte la optimización · " + reason)
        # Compare counts exactly. Last-bit differences may arise when the
        # saved model was solved with a different linear algebra backend.
        if any(
            not np.isclose(value, plan["after"][key], rtol=1e-9, atol=1e-12)
            if isinstance(value, float) and plan["after"][key] is not None
            else value != plan["after"][key]
            for key, value in summary.items()
        ):
            raise ValueError("El recálculo no coincide con la propuesta")
        trace = (
            {}
            if "netSettings" in plan
            else {k: plan[k] for k in ("before", "history", "stop", "limits", "attempts", "unresolved")}
        )
        if plan.get("stackPlan") and "resize" in model:
            previous = steel_checks.audit(model, cages).get("resize")
            if previous:
                trace["before"] = previous["before"]
                trace["history"] = [h for h in previous["history"] if "continuity" not in h] + trace["history"]
        trace["after"] = summary
        if "comparison" in plan:
            trace["comparison"] = plan["comparison"]
        if "netSettings" not in plan:
            solved["resize"] = dict(trace, source=fingerprint(solved, rebuilt))
        frame_panel.save(ctx, solved)
    except Exception:
        steel_ui.remove(made)
        for obj in created:
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        for obj, (mesh, recipe) in originals.items():
            if recipe is None:
                if steel_ui.KEY in obj:
                    del obj[steel_ui.KEY]
            else:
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

    return solved.get("resize")


def active(ctx):
    comparison = compare.session(ctx)
    if comparison and comparison.get("results"):
        return compare.selected(ctx)
    state = PLAN or LAST
    if state.get("scene") == ctx.scene.as_pointer():
        return state


def review(ctx, record, preview=False):
    clear()
    target = PLAN if preview else LAST
    target.update(record, scene=ctx.scene.as_pointer())
    opts = ctx.scene.lumora_steel
    opts.expand_resize = True
    opts.change_index = opts.issue_index = opts.check_index = 1
    redraw(ctx)


def redraw(ctx):
    if ctx.screen:
        for area in ctx.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def current_review(ctx, record):
    from .rebar_panel import collect

    try:
        model = frame_panel.state(ctx)
        if not model:
            return False
        if "steel_source" not in frame_panel.CACHE:
            frame_panel.CACHE["steel_source"] = fingerprint(model, collect(ctx.scene, model))
        return frame_panel.CACHE["steel_source"] == record["source"]
    except ERRORS:
        return False


def draw_overlay(ctx):
    # Draw translucent boxes on the physical hosts. Never recolor materials or
    # change visibility, object display mode, selection or saved viewport styles.
    record = active(ctx)
    if WALL_PLAN.get("scene") == ctx.scene.as_pointer() and not compare.session(ctx):
        from .wall_panel import inputs

        record = WALL_PLAN if WALL_PLAN["wallInputs"] == inputs(ctx) else None
    if not record or ctx.mode != "OBJECT":
        return
    opts = ctx.scene.lumora_steel
    proposed = opts.proposed and (record is WALL_PLAN or record is PLAN or compare.selected(ctx) is record)
    if not (proposed or (opts.highlight and record["unresolved"])) or not current_review(ctx, record):
        return
    from mathutils import Vector
    from gpu_extras.batch import batch_for_shader
    import gpu

    rows = record["unresolved"] if opts.highlight else []
    current = rows[min(len(rows), opts.issue_index) - 1]["host"] if rows else None

    def visible(name):
        obj = ctx.view_layer.objects.get(name)
        return obj and obj.visible_get(viewport=ctx.space_data)

    pending = tuple(r["host"] for r in rows if visible(r["host"]))
    changed = tuple(n for n in record["changed"] if visible(n)) if proposed else ()
    if proposed:
        changed += tuple(record.get("additions", ()))
    key = (pending, changed, current, ctx.window.as_pointer(), record.get("signature"))
    if BATCHES.get("key") != key:
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        batches = []
        from .frame_geometry import world

        parts = {p["name"]: p for p in record["data"]["parts"]} if changed else {}
        for names, rgb, proposal in (
            (changed, (0.02, 1, 0.84), True),
            ([n for n in pending if n != current], (1, 0.035, 0.025), False),
            ([current] if current in pending else [], (1, 0.6, 0.025), False),
        ):
            faces, edges = [], []
            for name in names:
                if proposal:
                    p = parts[name]
                    corners = [
                        Vector(world(record["data"], [p[side][axis] for axis, side in enumerate(sides)]))
                        / ctx.scene.unit_settings.scale_length
                        for x in ("lo", "hi")
                        for sides in ((x, "lo", "lo"), (x, "lo", "hi"), (x, "hi", "hi"), (x, "hi", "lo"))
                    ]
                else:
                    obj = ctx.view_layer.objects[name]
                    corners = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
                for a, b, c, d in (
                    (0, 1, 2, 3),
                    (4, 7, 6, 5),
                    (0, 4, 5, 1),
                    (1, 5, 6, 2),
                    (2, 6, 7, 3),
                    (3, 7, 4, 0),
                ):
                    faces.extend(corners[i] for i in (a, b, c, a, c, d))
                for i in range(4):
                    j = (i + 1) % 4
                    edges.extend(corners[k] for k in (i, j, i + 4, j + 4, i, i + 4))
            if faces:
                for kind, coords, alpha in (
                    ("TRIS", faces, 0.09 if proposal else 0.24),
                    ("LINES", edges, 1),
                ):
                    batches.append((batch_for_shader(shader, kind, {"pos": coords}), (*rgb, alpha)))
        if changed and record.get("stackPlan"):
            from . import reinforcement as steel

            from .steel_joints import outlines
            lines = [[], [], [], [], []]
            for name in changed:
                cage = steel.layout(parts[name], record["recipes"][name])
                for label, _, points in steel.paths(cage, record["data"]["basis"]):
                    i = 1 if label.startswith("Empalme") else 2 if label.startswith(("Amarre", "Estribo")) else 0
                    pts = [Vector(pt) / ctx.scene.unit_settings.scale_length for pt in points]
                    lines[i].extend(v for a, b in zip(pts, pts[1:]) for v in (a, b))
                for label, a, b in outlines(cage, record["data"]["basis"]):
                    lines[3 if label == "Acoplador" else 4].extend(
                        Vector(pt) / ctx.scene.unit_settings.scale_length for pt in (a, b)
                    )
            colors = ((0, 1, .9, 1), (1, .35, .04, 1), (.55, .7, 1, .35), (.45, .96, .07, 1), (.92, .1, .48, 1))
            for coords, color in zip(lines, colors):
                if coords:
                    batches.append((batch_for_shader(shader, "LINES", {"pos": coords}), color))
        BATCHES.update(key=key, shader=shader, batches=batches)
    depth, mask, blend = gpu.state.depth_test_get(), gpu.state.depth_mask_get(), gpu.state.blend_get()
    try:
        gpu.state.depth_test_set("NONE")
        gpu.state.depth_mask_set(False)
        gpu.state.blend_set("ALPHA")
        shader = BATCHES["shader"]
        shader.bind()
        for batch, color in BATCHES["batches"]:
            shader.uniform_float("color", color)
            batch.draw(shader)
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
        gpu.state.depth_mask_set(mask)


def focus(ctx, record):
    opts = ctx.scene.lumora_steel
    rows = record["unresolved"]
    name = rows[min(opts.issue_index, len(rows)) - 1]["host"]
    obj = ctx.view_layer.objects.get(name)
    if not obj and name in record.get("additions", ()):
        if ctx.area and ctx.area.type == "VIEW_3D":
            from .frame_geometry import world
            from mathutils import Vector

            part = next(p for p in record["data"]["parts"] if p["name"] == name)
            region = ctx.space_data.region_3d
            low, high = (
                Vector(world(record["data"], part[q])) / ctx.scene.unit_settings.scale_length
                for q in ("lo", "hi")
            )
            region.view_location = (low + high) / 2
            region.view_distance = (high - low).length * 1.6
        return
    if not obj or not obj.visible_get() or obj.hide_select:
        raise ValueError(f"{name} está oculto o bloqueado para selección.")
    for previous in ctx.selected_objects:
        previous.select_set(False)
    obj.select_set(True)
    ctx.view_layer.objects.active = obj
    if ctx.area and ctx.area.type == "VIEW_3D":
        region = next(r for r in ctx.area.regions if r.type == "WINDOW")
        with ctx.temp_override(region=region):
            bpy.ops.view3d.view_selected(use_all_regions=False)


class LUMORA_OT_steel_resize(bpy.types.Operator):
    bl_idname = "lumora.steel_resize"
    bl_label = "Redimensionar pórtico"
    bl_description = "Tras calcular el pórtico, configura límites e iteraciones y compara la propuesta de secciones y armado"
    bl_options = {"UNDO"}
    index: bpy.props.IntProperty(default=0, min=0, max=2, options={"SKIP_SAVE"})
    action: bpy.props.EnumProperty(
        items=[
            (v, v, "")
            for v in (
                "PREVIEW",
                "DRIFT",
                "COLUMNS",
                "CONTINUITY",
                "JOINTS",
                "APPLY",
                "CANCEL",
                "REVIEW",
                "FOCUS",
                "CLOSE",
                "LOCAL",
                "LAYOUT",
                "PICK",
                "COMPUTE",
                "RECHECK",
                "ACCEPT",
                "FINISH",
            )
        ],
        options={"SKIP_SAVE"},
    )

    def start(self, ctx):
        from .rebar_panel import collect

        if self.action == "COMPUTE":
            return compare.calculate(ctx)
        clear()
        model = frame_panel.solved(ctx)
        return prepare(ctx, model, collect(ctx.scene, model), self.action == "DRIFT",
                       self.action == "COLUMNS", self.action == "CONTINUITY", self.action == "JOINTS")

    def invoke(self, ctx, event):
        if self.action not in ("PREVIEW", "DRIFT", "COLUMNS", "CONTINUITY", "JOINTS", "COMPUTE") or bpy.app.background:
            return self.execute(ctx)
        try:
            self.search = self.start(ctx)
        except ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        self.timer = ctx.window_manager.event_timer_add(0.04, window=ctx.window)
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def cancel(self, ctx):
        ctx.window_manager.event_timer_remove(self.timer)
        ctx.workspace.status_text_set(None)
        self.search.close()
        redraw(ctx)

    def modal(self, ctx, event):
        if event.type == "ESC":
            self.cancel(ctx)
            return {"CANCELLED"}
        if event.type == "TIMER":
            try:
                iteration, attempt, label = next(self.search)
                if self.action == "COMPUTE":
                    ctx.workspace.status_text_set(
                        f"Recálculo {iteration} de {attempt} · {label} · Esc para cancelar"
                    )
                    return {"RUNNING_MODAL"}
                ctx.workspace.status_text_set(
                    f"Iteración {iteration} · Alternativa {attempt} · {label} · Esc para cancelar"
                )
            except StopIteration as done:
                self.cancel(ctx)
                if self.action == "COMPUTE":
                    compare.show(ctx, done.value)
                else:
                    review(ctx, done.value, True)
                return {"FINISHED"}
            except ERRORS as exc:
                self.cancel(ctx)
                self.report({"WARNING"}, str(exc))
                return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .rebar_panel import collect

        if self.action in ("LOCAL", "LAYOUT", "CLOSE", "COMPUTE", "PICK", "RECHECK", "ACCEPT", "FINISH"):
            try:
                if self.action in ("LOCAL", "LAYOUT"):
                    compare.start_local(ctx, self.action == "LAYOUT")
                elif self.action == "FINISH":
                    compare.finalize(ctx)
                elif self.action == "CLOSE":
                    compare.clear()
                    BATCHES.clear()
                elif self.action == "COMPUTE":
                    compare.show(ctx, steel_resize.finish(self.start(ctx)))
                elif self.action == "PICK":
                    compare.pick(ctx, self.index)
                elif self.action == "RECHECK":
                    compare.recheck(ctx)
                else:
                    trace = compare.apply(ctx)
                    review(ctx, trace)
                    self.report(
                        {"INFO"}, f"Pórtico recalculado · {trace['after']['outside']} fuera de límite"
                    )
                redraw(ctx)
                return {"FINISHED"}
            except ERRORS as exc:
                msg = {
                    "STEEL_EMPTY": "Sin límites excedidos corregibles en este alcance.",
                    "STEEL_BLOCKED": "Revisa el sismo, la estabilidad y los armados del pórtico.",
                }
                self.report({"WARNING"}, msg.get(str(exc), str(exc)))
                return {"CANCELLED"}
        if self.action == "CANCEL":
            clear()
            redraw(ctx)
            return {"FINISHED"}
        try:
            if self.action in ("PREVIEW", "DRIFT", "COLUMNS", "CONTINUITY", "JOINTS"):
                review(ctx, steel_resize.finish(self.start(ctx)), True)
                return {"FINISHED"}
            model = frame_panel.solved(ctx)
            cages = collect(ctx.scene, model)
            if self.action == "REVIEW":
                trace = steel_checks.audit(model, cages).get("resize")
                if not trace:
                    raise ValueError("Sin historial vigente. Calcula otra propuesta.")
                review(ctx, trace)
            elif self.action == "FOCUS":
                state = active(ctx)
                if not state or state["source"] != fingerprint(model, cages) or not state["unresolved"]:
                    raise ValueError("Repite el cálculo para localizar la pieza.")
                focus(ctx, state)
            else:
                if "jointLibrary" in PLAN:
                    self.report({"WARNING"}, "Confirma el rediseño desde el catálogo de Lumora.")
                    return {"CANCELLED"}
                trace = apply(ctx, model, cages, PLAN)
                review(ctx, trace)
                self.report({"INFO"}, f"Pórtico recalculado · {trace['after']['outside']} fuera de límite")
            return {"FINISHED"}
        except ERRORS as exc:
            if self.action != "FOCUS":
                clear()
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def draw_pending(box, opts, rows):
    from .structural_panel import _line

    if not rows:
        return
    panel = box.box()
    header = panel.row()
    header.alert = True
    header.label(text=f"Piezas por resolver · {len(rows)}", icon="ERROR")
    panel.prop(opts, "highlight")
    if opts.highlight:
        _line(panel, "Rojo · pendientes    Ámbar · actual")
    panel.prop(opts, "issue_index", text=f"Pieza de {len(rows)}")
    current = rows[min(opts.issue_index, len(rows)) - 1]
    _line(panel, current["host"])
    panel.operator(
        "lumora.steel_resize", text="Seleccionar y enfocar", icon="ZOOM_SELECTED"
    ).action = "FOCUS"
    _line(panel, current["reason"], "INFO")
    checks = current["checks"]
    if len(checks) > 1:
        panel.prop(opts, "check_index", text=f"Control de {len(checks)}")
    item = checks[min(opts.check_index, len(checks)) - 1]
    _line(panel, item["item"] + " · " + item["source"])
    _line(panel, item["detail"])
    _line(panel, steel_resize.guidance(item["item"]))


def draw_changes(box, opts, plan):
    from .structural_panel import _line

    names = plan["changed"]
    box.prop(opts, "change_index", text=f"Cambio de {len(names)}")
    name = names[min(opts.change_index, len(names)) - 1]
    _line(box, name + " · mm")
    for label, lines in zip(("Actual", "Propuesta"), plan["details"][name]):
        panel = box.box()
        panel.label(text=label)
        for line in lines:
            panel.label(text=line)


def draw(ui, ctx):
    from .structural_panel import _line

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
    if comparison := compare.session(ctx):
        compare.draw(box, ctx, comparison)
        return
    state = active(ctx)
    if state and not current_review(ctx, state):
        _line(box, "El modelo o el armado cambió. Vuelve a calcular.", "ERROR")
        box.operator("lumora.steel_resize", text="Cerrar revisión").action = "CANCEL"
        return
    if not state:
        try:
            model = frame_panel.state(ctx)
        except ERRORS:
            model = None
        box.label(text="Pórtico calculado · milímetros")
        box.prop(opts, "selected_only")
        box.prop(opts, "increment")
        box.prop(opts, "growth")
        _line(box, "Aumento acumulado por pieza. Usa 0 para ajustar solo el acero.")
        box.prop(opts, "rounds")
        box.prop(opts, "neighbours")
        box.operator("lumora.steel_resize", text="Calcular propuesta", icon="VIEWZOOM").action = "PREVIEW"
        if model and model.get("result"):
            panel = box.box()
            panel.prop(opts, "stock_mm")
            panel.prop(opts, "auto_foot")
            panel.operator("lumora.steel_resize", text="Continuar columnas entre pisos", icon="LINKED").action = "CONTINUITY"
            _line(panel, "Para rediseñar nudos selecciona las vigas y las líneas completas o desactiva el límite de selección.")
            if catalog := model.get("jointLibrary"):
                _line(panel, f"Fichas guardadas · {catalog['asOf']}. Comprueba su vigencia en LumoraCloud.")
            _line(panel, "Lumora → Ensayos de anclajes → Catálogo de nudos. Revisa las conexiones en Verificar armado.")
            panel.prop(opts, "joint_heads")
            if opts.joint_heads:
                for key in ("head_d", "head_t", "top_d", "top_t"):
                    panel.prop(opts, "joint_" + key)
                _line(panel, "0 estima la dimensión según la barra. Confirma el producto.")
            panel.prop(opts, "joint_clear")
            panel.prop(opts, "joint_mechanical")
            if opts.joint_mechanical:
                for key in ("sleeve_d", "sleeve_l", "fu", "capacity", "ref"):
                    panel.prop(opts, "joint_" + key)
                _line(panel, "0 usa dimensiones estimadas o deja la resistencia pendiente.")
            panel.operator("lumora.steel_resize", text="Rediseñar nudos", icon="MOD_BUILD").action = "JOINTS"
            _line(panel, "Propuesta preliminar. Confirma cabezas, manguitos y ensayos sísmicos antes de fabricar.")
            if model["input"].get("spectralDesign"):
                box.operator("lumora.steel_resize", text="Optimizar columnas P–Mx–My", icon="MOD_BUILD").action = "COLUMNS"
                _line(box, "Prueba secciones en X e Y, barras por cara y estribos. Requiere el armado del pórtico.")
                box.operator("lumora.steel_resize", text="Corregir derivas NEC", icon="MOD_BUILD").action = "DRIFT"
                _line(box, "Prueba secciones de columnas, muros macizos y vigas. Admite piezas sin armado.")
            compare.draw_entry(box, opts)
        if model and model.get("resize"):
            box.operator(
                "lumora.steel_resize", text="Revisar último cálculo", icon="TIME"
            ).action = "REVIEW"
        return
    first, last = state["before"], state["after"]
    box.label(text="Vista previa" if PLAN else "Resultado aplicado")
    if supply := state.get("jointLibrary", {}).get("supply"):
        _line(box, f"{supply['quantity']} dispositivos · USD {supply['cents']/100:,.2f} · entrega {supply['arrival']}")
        for line in supply["lines"]:
            _line(box, f"{line['item']} · {line['quantity']} uds. · USD {line['cents']/100:,.2f}")
            for offer in line["offers"]:
                if offer["units"]:
                    _line(box, f"{offer['vendor']} · {offer['units']} de {offer['available']} · {offer['arrival']}")
    box.label(text=f"{len(state['history'])} intervenciones · {state['attempts']} alternativas")
    for label, key in [
        ("Fuera de límite", "outside"),
        ("Extremos fuera", "biaxialOutside"),
        ("Por revisar", "pending"),
    ]:
        box.label(text=f"{label}   {first[key]} → {last[key]}")
    if first.get("maxSpectralDrift") is not None and last.get("maxSpectralDrift") is not None:
        _line(box, f"Deriva CQC   {first['maxSpectralDrift']:.3%} → {last['maxSpectralDrift']:.3%} · límite 2 %")
        _line(box, f"Excesos por piso y eje   {first['spectralOutside']} → {last['spectralOutside']}")
        if last["missing"]:
            _line(box, f"{last['missing']} piezas sin armado. Falta comprobar la resistencia.", "INFO")
    if PLAN and state.get("stackPlan"):
        box.prop(opts, "proposed")
        _line(box, "Turquesa · barras continuas. Naranja · traslapes. Azul · confinamiento.")
    for iteration in state["history"]:
        if runs := iteration.get("continuity"):
            _line(box, f"{len(runs)} líneas · {sum(s['connections'] for s in runs)} uniones de piso")
            _line(box, f"{last['splices']} traslapes · {last['starters']} arranques del modelo")
            _line(box, f"Barras sin dispositivos · {iteration['steelBefore']:.2f} → {iteration['steelAfter']:.2f} kg")
            box.prop(opts, "stack_index", text=f"Línea de {len(runs)}")
            run = runs[min(opts.stack_index, len(runs))-1]
            _line(box, " → ".join(run["hosts"]))
            _line(box, f"{run['bars']} Ø{run['diameter']} · corte máx. {run['longest']:.1f} / {run['stock']} mm")
            if joint := run.get("joint"):
                _line(box, f"{joint['rows']} filas · {joint['clashes']} con cruces · {joint['hooks']} ganchos")
                _line(box, f"Cabezas en rosa · {joint['beamHeads']} en vigas · {joint['topHeads']} superiores")
                _line(box, f"{joint['couplers']} acopladores en verde · confirmar productos y montaje")
            for host, group, start, lap in run["cuts"]:
                _line(box, f"{host} · {'AB'[group]} · {start:g} a {start+lap:g} mm desde la base")
            if run["issues"]:
                box.prop(opts, "stack_check", text=f"Aviso de {len(run['issues'])}")
                row = run["issues"][min(opts.stack_check, len(run["issues"]))-1]
                _line(box, f"{row['host']} · {row['state']} · {row['item']}")
                _line(box, row["detail"])
        if study := iteration.get("columns"):
            _line(box, f"{study['sections']} secciones · {study['layouts']} opciones de armado")
            a, b = study["materialsBefore"], study["materialsAfter"]
            _line(box, f"Acero total · {a['steel']:.2f} → {b['steel']:.2f} kg")
            _line(box, f"Hormigón · {a['concrete']:.3f} → {b['concrete']:.3f} m³")
            if PLAN and PLAN["changed"]:
                name = PLAN["changed"][min(opts.change_index, len(PLAN["changed"]))-1]
                for item in study["columns"]:
                    if item["host"] == name:
                        end = item["after"]
                        _line(box, f"{name} · N{end['node']} · {end['case']} · uso {end['ratio']:.2%}")
    if first["maxBiaxial"] is not None and last["maxBiaxial"] is not None:
        box.label(text=f"Uso máx.   {first['maxBiaxial']:.1%} → {last['maxBiaxial']:.1%}")
    if state["history"]:
        box.prop(
            opts,
            "show_history",
            text="Iteraciones aceptadas",
            icon="TRIA_DOWN" if opts.show_history else "TRIA_RIGHT",
            emboss=False,
        )
        if opts.show_history:
            for i, change in enumerate(state["history"], 1):
                _line(box, f"{i} · {change['action']} · {change['outside']} fuera")
    _line(box, state["stop"])
    if "comparison" in state:
        data = state["comparison"]
        item = data["alternatives"][data["index"]]
        _line(box, f"Alternativa {data['index'] + 1} de {len(data['alternatives'])} · {data['origin']}")
        _line(box, "Hipótesis · " + item["choice"]["reason"])
    if last["outside"] and not last["unstable"]:
        compare.draw_entry(box, opts)
    draw_pending(box, opts, state["unresolved"])
    _line(box, "Preliminar · revisar con especialista")
    if PLAN and PLAN["changed"]:
        draw_changes(box, opts, PLAN)
        label = "Aplicar mejora parcial" if last["outside"] else "Aplicar y recalcular"
        if "jointLibrary" in PLAN:
            _line(box, "Confirma desde Catálogo de nudos en Lumora para revalidar las fichas.")
        else:
            box.operator("lumora.steel_resize", text=label, icon="CHECKMARK").action = "APPLY"
    box.operator("lumora.steel_resize", text="Descartar" if PLAN else "Cerrar revisión").action = "CANCEL"
