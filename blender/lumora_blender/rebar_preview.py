"""Transient 3D cage. Nothing in this module creates or edits Blender objects."""

import bpy
import numpy as np
from bpy.app.handlers import persistent

from . import reinforcement as steel
from .steel_detail import count

LIVE = {}
BLUE = (0.08, 0.65, 1.0)
ORANGE = (1.0, 0.33, 0.035)
GREEN = (0.1, 0.9, 0.52)


def redraw(ctx):
    if ctx and ctx.screen:
        for area in ctx.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


@persistent
def clear(*_):
    LIVE.clear()


def option_changed(_opts, ctx):
    if LIVE:
        LIVE.pop("signature", None)
        redraw(ctx)


@persistent
def invalidate(scene, graph):
    if LIVE and (graph.id_type_updated("OBJECT") or graph.id_type_updated("MESH")):
        LIVE.pop("signature", None)


def install(enable):
    clear()
    for event, callback in [
        (bpy.app.handlers.load_pre, clear),
        (bpy.app.handlers.undo_pre, clear),
        (bpy.app.handlers.redo_pre, clear),
        (bpy.app.handlers.depsgraph_update_post, invalidate),
    ]:
        if callback in event:
            event.remove(callback)
        if enable:
            event.append(callback)


def identity(ctx, obj):
    return (ctx.scene.as_pointer(), obj.as_pointer(), obj.data.as_pointer())


def active(ctx, obj):
    return bool(obj and LIVE.get("target") == identity(ctx, obj)
                and ctx.mode == "OBJECT" and ("draft" in LIVE or ctx.scene.lumora_struct_view == "REBAR"))


def start(ctx, obj):
    clear()
    LIVE["target"] = identity(ctx, obj)
    redraw(ctx)


def geometry(cage, basis, scale, *, lines=False):
    """Use the same bar paths, closure rules and metric diameters as place()."""
    if count(cage) > 30000:
        raise ValueError("Divide el lote en menos de 30 000 barras")
    a, b, radii, colors = [], [], [], []
    for role, dia, line in steel.paths(cage, basis):
        if role == "Estribo" and not cage["lifts"]:
            line = [*line, line[0]]
        color = (ORANGE if role.startswith(("Estribo", "Alma horizontal", "Y ")) else
                 GREEN if role.startswith(("Amarre", "Arranque", "Borde vertical")) else BLUE)
        n = len(line) - 1
        a.extend(line[:-1])
        b.extend(line[1:])
        radii.extend([dia / 2000] * n)
        colors.extend([color] * n)
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if not len(a):
        raise ValueError("Sin trazados para previsualizar")
    length = np.linalg.norm(b - a, axis=1)
    use = length > 1e-9
    a, b = a[use], b[use]
    colors = np.asarray(colors, dtype=float)[use]
    # For very dense cages, retain every centreline and bound GPU memory.
    if lines or len(a) > 24000:
        return "LINES", np.stack((a, b), axis=1).reshape(-1, 3) / scale, colors.repeat(2, axis=0), None
    tangent = (b - a) / length[use, None]
    ref = np.eye(3)[np.argmin(abs(tangent), axis=1)]
    u = np.cross(tangent, ref)
    u /= np.linalg.norm(u, axis=1)[:, None]
    v = np.cross(tangent, u)
    sides = 10
    theta = (np.arange(sides) * (2 * np.pi / sides))[None, :, None]
    normals = u[:, None] * np.cos(theta) + v[:, None] * np.sin(theta)
    shell = normals * np.asarray(radii)[use, None, None]
    points = np.stack((a[:, None] + shell, b[:, None] + shell), axis=1)
    light = .66 + .34 * (normals @ np.array([-.42, -.61, .67]))
    rgb = (colors[:, None, :] * light[:, :, None]).reshape(-1, sides, 3)
    j = np.arange(sides)
    k = (j + 1) % sides
    faces = np.stack([j, k, j + sides, k, k + sides, j + sides], axis=1).reshape(-1, 3)
    indices = faces[None] + (np.arange(len(a)) * 2 * sides)[:, None, None]
    return "TRIS", points.reshape(-1, 3) / scale, rgb.repeat(2, axis=0).reshape(-1, 3), indices.reshape(-1, 3)


def refresh(ctx, obj):
    from . import rebar_panel

    if not active(ctx, obj):
        return
    scale = ctx.scene.unit_settings.scale_length
    opts = ctx.scene.lumora_steel
    spec = LIVE.get("draft") or rebar_panel.proposal(opts)
    signature = (scale, spec, obj.name, tuple(val for row in obj.matrix_world for val in row))
    if signature != LIVE.get("signature"):
        LIVE.pop("gpu", None)
        LIVE.pop("geometry", None)
        LIVE.pop("error", None)
        try:
            part, basis = rebar_panel.recognize(obj, ctx, guided="draft" in LIVE)
            draft = steel.layout(part, spec)
            LIVE["geometry"] = geometry(draft, basis, scale)
        except (TypeError, KeyError, ValueError, RuntimeError) as exc:
            LIVE["error"] = str(exc)
        LIVE["signature"] = signature
    return LIVE.get("geometry")


def draw_overlay(ctx):
    if not LIVE:
        return
    from . import rebar_panel

    obj = rebar_panel.host(ctx.active_object)
    if not active(ctx, obj) or not obj.visible_get(viewport=ctx.space_data) or not ctx.active_object.select_get():
        return
    data = refresh(ctx, obj)
    if data is None:
        return
    draw_geometry(LIVE, data)


def draw_geometry(cache, data):
    import gpu
    from gpu_extras.batch import batch_for_shader

    if "gpu" not in cache:
        mode, points, colors, indices = data
        shader = gpu.shader.from_builtin("SMOOTH_COLOR")
        rgba = np.column_stack((colors, np.ones(len(colors))))
        batch = batch_for_shader(shader, mode, {"pos": points.astype("f"), "color": rgba.astype("f")},
                                 indices=indices.astype("i") if indices is not None else None)
        cache["gpu"] = shader, batch
    shader, batch = cache["gpu"]
    depth, mask = gpu.state.depth_test_get(), gpu.state.depth_mask_get()
    try:
        gpu.state.depth_test_set("NONE")
        gpu.state.depth_mask_set(False)
        shader.bind()
        batch.draw(shader)
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.depth_mask_set(mask)
