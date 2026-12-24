"""Host-bound steel. Curve bundles keep object count independent of stirrup count."""

import json

import bpy
import numpy as np
from bpy.props import IntProperty, PointerProperty
from mathutils import Vector

from . import bim, frame_panel
from . import reinforcement as steel

KEY = "_lumora_rebar_layout"
TAG = "_lumora_rebar_group"
FIELDS = {
    "cover": ("Recubrimiento libre", 1, 300),
    "offset": ("Primer y último eje", 5, 2000),
    "bottom": ("Inferiores", 2, 50),
    "bottom_d": ("Ø inferior", 4, 64),
    "top": ("Superiores", 2, 50),
    "top_d": ("Ø superior", 4, 64),
    "faces": ("Por cara X · con esquinas", 2, 50),
    "side": ("Extras por cara Y", 0, 48),
    "vertical_d": ("Ø vertical", 4, 64),
    "tie": ("Ø estribo", 4, 32),
    "start_n": ("Cantidad inicio", 1, 500),
    "start_pitch": ("Cada", 10, 2000),
    "end_n": ("Cantidad fin", 1, 500),
    "end_pitch": ("Cada", 10, 2000),
    "pitch": ("Paso central máximo", 10, 2000),
}


class SteelOptions(bpy.types.PropertyGroup):
    __annotations__ = {}
    for key, (label, low, high) in FIELDS.items():
        __annotations__[key] = IntProperty(name=label, default=steel.DEFAULTS[key], min=low, max=high)
    del key, label, low, high


def host(obj):
    if obj and obj.get(TAG):
        obj = obj.parent
    return obj if obj and obj.type == "MESH" else None


def shape(obj, ctx):
    graph = ctx.evaluated_depsgraph_get()
    xyz = frame_panel._points(obj, graph, ctx.scene.unit_settings.scale_length)
    c, s = frame_panel.grid_basis(obj.evaluated_get(graph))
    xyz[:, :2] = xyz[:, :2] @ np.array([[c, -s], [s, c]])
    return dict(
        kind=bim.current(obj)[0],
        name=obj.name,
        lo=xyz.min(axis=0).round(5).tolist(),
        hi=xyz.max(axis=0).round(5).tolist(),
    ), [c, s]


def bundles(data, basis):
    grouped = {}
    for role, d, points in steel.paths(data, basis):
        grouped.setdefault((role, d), []).append(points)
    return grouped


def place(obj, data, basis, scale):
    groups = bundles(data, basis)
    made = []
    try:
        for (role, d), paths in groups.items():
            name = f"{role} · Ø{d} · {obj.name}"
            curve = bpy.data.curves.new(name, "CURVE")
            item = bpy.data.objects.new(name, curve)
            made.append(item)
            item[TAG] = role
            item["Diametro_mm"] = d
            item["Cantidad"] = len(paths)
            curve.dimensions = "3D"
            curve.bevel_depth = d / (2000 * scale)
            curve.bevel_resolution = 2
            curve.use_fill_caps = True
            item.show_in_front = True
            item.color = (1, 0.31, 0.03, 1) if role == "Estribo" else (0.03, 0.56, 0.95, 1)
            mat_name = "Lumora · Estribos" if role == "Estribo" else "Lumora · Acero longitudinal"
            mat = bpy.data.materials.get(mat_name)
            if mat is None:
                mat = bpy.data.materials.new(mat_name)
                mat.diffuse_color = item.color
                mat.metallic = 0.55
            curve.materials.append(mat)
            anchor = obj.matrix_world.translation
            for path in paths:
                line = curve.splines.new("POLY")
                line.points.add(len(path) - 1)
                for pt, xyz in zip(line.points, path):
                    pt.co = (*(Vector(xyz) / scale - anchor), 1)
                line.use_cyclic_u = role == "Estribo"
            obj.users_collection[0].objects.link(item)
            item.parent = obj
            item.matrix_parent_inverse = obj.matrix_world.inverted()
            item.location = anchor
            item.lock_location = item.lock_rotation = item.lock_scale = (True, True, True)
    except Exception:
        remove(made)
        raise
    return made


def remove(items):
    for item in items:
        curve = item.data
        bpy.data.objects.remove(item, do_unlink=True)
        if curve and curve.users == 0 and isinstance(curve, bpy.types.Curve):
            bpy.data.curves.remove(curve)


def children(obj):
    return [o for o in obj.children if o.get(TAG)]


def collect(scene, model):
    """Block stale, edited or partial bundles instead of printing obsolete steel."""
    cages = {}
    scale = scene.unit_settings.scale_length
    groups = {}
    for item in scene.objects:
        if item.get(TAG):
            if not item.parent or KEY not in item.parent:
                raise ValueError("Acero sin anfitrión · " + item.name)
            groups.setdefault(item.parent.name, []).append(item)
    for p in model["parts"]:
        obj = scene.objects[p["name"]]
        if KEY not in obj:
            continue
        cage = steel.layout(p, json.loads(obj[KEY]))
        expected = bundles(cage, model["basis"])
        error = ValueError("Regenera el armado de " + obj.name + " antes de exportar")
        for item in groups.pop(obj.name, []):
            key = (item[TAG], item.get("Diametro_mm"))
            paths = expected.pop(key, None)
            if not paths or item.type != "CURVE" or item.modifiers or item.data.shape_keys:
                raise error
            crv = item.data
            if len(crv.splines) != len(paths) or abs(crv.bevel_depth * scale - key[1] / 2000) > 1e-6:
                raise error
            t = item.matrix_world
            if not np.allclose(np.array(t.to_3x3()).T @ np.array(t.to_3x3()), np.eye(3), atol=1e-5):
                raise error
            for spline, points in zip(crv.splines, paths):
                if (
                    spline.type != "POLY"
                    or len(spline.points) != len(points)
                    or spline.use_cyclic_u != (key[0] == "Estribo")
                ):
                    raise error
                for pt, xyz in zip(spline.points, points):
                    if abs(pt.radius - 1) > 1e-5 or ((t @ pt.co.xyz) * scale - Vector(xyz)).length > 0.0001:
                        raise error
        if expected:
            raise error
        cages[obj.name] = cage
    if groups:
        raise ValueError("Hay armados fuera del pórtico · " + next(iter(groups)))
    return cages


class LUMORA_OT_steel(bpy.types.Operator):
    bl_idname = "lumora.steel"
    bl_label = "Armadura del anfitrión"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(s, s, "") for s in ("APPLY", "READ", "REMOVE", "REBUILD", "FOCUS")]
    )
    batch: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, ctx):
        try:
            if ctx.mode != "OBJECT":
                raise ValueError("Cambia a modo Objeto")
            opts = ctx.scene.lumora_steel
            active = host(ctx.active_object)
            if not active:
                raise ValueError("Selecciona una pieza anfitriona")
            if self.action == "FOCUS":
                for o in ctx.selected_objects:
                    o.select_set(False)
                active.select_set(True)
                ctx.view_layer.objects.active = active
                return {"FINISHED"}
            if self.action == "READ":
                for k, v in json.loads(active[KEY]).items():
                    setattr(opts, k, v)
                return {"FINISHED"}
            targets = list(dict.fromkeys(host(o) for o in ctx.selected_objects)) if self.batch else [active]
            if not targets or None in targets:
                raise ValueError("Selecciona solo anfitriones o su armado")
            draft = {key: getattr(opts, key) for key in FIELDS}
            pending = []
            old = []
            for o in targets:
                if o.library or not o.users_collection or len(o.users_scene) > 1:
                    raise ValueError("Usa anfitriones locales de una sola escena")
                old.extend(children(o))
                if self.action == "REMOVE":
                    continue
                part, basis = shape(o, ctx)
                spec = json.loads(o[KEY]) if self.action == "REBUILD" else draft
                try:
                    cage = steel.layout(part, spec)
                except ValueError as exc:
                    raise ValueError(o.name + " · " + str(exc)) from exc
                pending.append((o, cage, basis))
            if sum(len(c["stations"]) + len(c["bars"]) for _, c, _ in pending) > 30000:
                raise ValueError("Divide el lote en menos de 30 000 barras")
            made = []
            try:
                for o, cage, basis in pending:
                    made.extend(place(o, cage, basis, ctx.scene.unit_settings.scale_length))
            except Exception:
                remove(made)
                raise
            if ctx.active_object.get(TAG):
                ctx.view_layer.objects.active = active
                active.select_set(True)
            remove(old)
            for o in targets:
                if KEY in o:
                    del o[KEY]
            for o, cage, _ in pending:
                o[KEY] = json.dumps(cage["options"])
            self.report({"INFO"}, f"{len(targets)} anfitriones · {len(made)} grupos de acero")
            return {"FINISHED"}
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def draw(ui, ctx):
    from .structural_panel import _line

    obj = host(ctx.active_object)
    if not obj or bim.current(obj)[0] not in steel.ROLE:
        _line(
            ui,
            "Selecciona una viga, nervio (IfcBeam) o columna (IfcColumn) en Datos BIM. Usa prismas rectangulares.",
            "INFO",
        )
        if obj and ctx.active_object == obj:
            op = ui.operator("lumora.classify", text="Definir anfitrión en Datos BIM", icon="MODIFIER")
            if bim.current(obj)[0] == "IfcBuildingElementProxy":
                try:
                    part, _ = shape(obj, ctx)
                    x, y, z = (b - a for a, b in zip(part["lo"], part["hi"]))
                    if max(x, y, z) > 2 * sorted((x, y, z))[1]:
                        op.category = "IfcColumn" if z > max(x, y) else "IfcBeam"
                        ui.label(text="Sugerencia por geometría · " + op.category)
                except ValueError:
                    pass
        return

    def button(where, action, text, batch=False):
        op = where.operator("lumora.steel", text=text)
        op.action = action
        op.batch = batch

    kind = steel.role(dict(name=obj.name, kind=bim.current(obj)[0]))
    ui.label(text=kind + " · " + obj.name, icon="MOD_ARRAY")
    if ctx.active_object != obj:
        button(ui, "FOCUS", "Seleccionar anfitrión")
    if KEY in obj:
        box = ui.box()
        for item in children(obj):
            box.label(text=f"{item[TAG]} · {item.get('Cantidad', 0)} Ø{item.get('Diametro_mm', 0)}")
        button(box, "READ", "Copiar parámetros a la propuesta")
        button(box, "REBUILD", "Reajustar a dimensiones actuales")
        button(box, "REMOVE", "Quitar armado de esta pieza")
    ui.label(text="Propuesta · milímetros")
    opts = ctx.scene.lumora_steel
    ui.prop(opts, "cover")
    selected = {o for item in ctx.selected_objects if (o := host(item))}
    mixed = len({bim.current(o)[0] for o in selected} & set(steel.ROLE)) > 1
    for label, fields in [
        ("Verticales · columnas", ("faces", "side", "vertical_d")),
        ("Longitudinales · vigas y nervios", ("bottom", "bottom_d", "top", "top_d")),
    ]:
        if not mixed and (kind == "Columna") != (fields[0] == "faces"):
            continue
        box = ui.box()
        box.label(text=label)
        for k in fields:
            box.prop(opts, k)
    box = ui.box()
    box.label(text="Estribos · desde cada extremo")
    for k in ("tie", "offset"):
        box.prop(opts, k)
    for side in ("start", "end"):
        row = box.row(align=True)
        row.prop(opts, side + "_n")
        row.prop(opts, side + "_pitch")
    box.prop(opts, "pitch")
    try:
        p, _ = shape(obj, ctx)
        draft = steel.layout(p, {k: getattr(opts, k) for k in FIELDS})
        box.label(text=f"{len(draft['stations'])} estribos · centro cada {draft['middle']:.1f} mm")
        box.label(text=f"Masa teórica · {sum(r[-1] for r in steel.schedule(draft)):.2f} kg")
        box.label(text=f"Luz libre mín. entre barras · {draft['clearance']:.1f} mm")
    except ValueError as exc:
        _line(ui, str(exc), "ERROR")
    button(ui, "APPLY", "Aplicar a este anfitrión")
    if len(selected) > 1:
        button(ui, "APPLY", "Aplicar propuesta a la selección", True)
        button(ui, "REBUILD", "Reajustar selección con sus valores", True)
    _line(
        ui,
        "El lote usa los valores de cada tipo. Inicio en el menor eje del modelo o al pie. Revisa separaciones, anclajes, ganchos y confinamiento. Longitudes teóricas sin dobleces.",
        "INFO",
    )


CLASSES = (SteelOptions, LUMORA_OT_steel)


def install(enabled):
    if enabled:
        bpy.types.Scene.lumora_steel = PointerProperty(type=SteelOptions)
    else:
        del bpy.types.Scene.lumora_steel
