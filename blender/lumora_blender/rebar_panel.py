"""Host-bound steel. Curve bundles keep object count independent of stirrup count."""

import json
import textwrap

import bpy
from . import member_ui, rebar_preview
import numpy as np
from bpy.props import IntProperty, PointerProperty
from mathutils import Vector

from . import bim, frame_panel, steel_checks, resize_panel, wall_panel, fem_panel, metal_panel
from . import metal_analysis, metal_space_ui, metal_layout_ui
from . import reinforcement as steel
from .steel_detail import count

KEY = "_lumora_rebar_layout"
TAG = "_lumora_rebar_group"

FIELDS = {
    "embed": ("Anclaje bajo columna (mm)", 1, 5000),
    "as_flange_top": ("As adicional superior", 0, 5000),
    "as_flange_bottom": ("As adicional inferior", 0, 5000),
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
    "tail": ("Cola · 0 automática", 0, 500),
    "anchor_start": ("Proyección inicio", 0, 1500),
    "anchor_end": ("Proyección fin", 0, 1500),
    "aggregate": ("Tamaño máx. del árido", 4, 80),
    "lap": ("Traslape B · 0 sin declarar", 0, 5000),
    "lap_at": ("Inicio del traslape", 0, 100000),
    "lap_next": ("Otro inicio · 0 sin declarar", 0, 100000),
    "lap_percent": ("% de acero en cada grupo", 1, 100),
    "slab_cover": ("Recubrimiento losa", 1, 300),
    "foot_cover": ("Recubrimiento zapata", 1, 300),
    "mesh_x": ("Ø X", 8, 36),
    "mesh_y": ("Ø Y", 8, 36),
    "pitch_x": ("Paso máx. X", 25, 500),
    "pitch_y": ("Paso máx. Y", 25, 500),
    "as_bot_x": ("Inferior X", 0, 5000),
    "as_bot_y": ("Inferior Y", 0, 5000),
    "as_top_x": ("Superior X", 0, 5000),
    "as_top_y": ("Superior Y", 0, 5000),
}
SWITCHES = {
    "physical": "Modelar traslapes alternados",
    "starters": "Arranques en L hacia zapata",
    "cross": "Amarres suplementarios",
    "inward": "Patillas hacia el centro",
    "hooked": "Ganchos sísmicos alternos",
    "slab_upper": "Malla superior de losa",
    "foot_upper": "Malla superior de zapata",
    "tighten": "Ajustar paso a mínimos y As indicada",
}


TIPS = {
    "cover": "Distancia libre entre la superficie de hormigón y el exterior del estribo en mm",
    "offset": "Desde cada extremo al centro del primer o último estribo en mm",
    "faces": "Barras por cara paralela a X, incluidas ambas esquinas. Dos caras opuestas",
    "side": "Barras intermedias por cara paralela a Y, sin volver a contar las esquinas",
    "vertical_d": "Diámetro de cada barra vertical de la columna en mm",
    "bottom": "Cantidad de barras longitudinales inferiores de la viga",
    "top": "Cantidad de barras longitudinales superiores de la viga",
    "bottom_d": "Diámetro de barras inferiores en mm",
    "top_d": "Diámetro de barras superiores en mm",
    "tie": "Diámetro de la barra que forma cada estribo en mm",
    "start_n": "Número de estribos desde el pie de la columna o inicio de la viga",
    "end_n": "Número de estribos desde la cabeza de la columna o final de la viga",
    "start_pitch": "Separación entre ejes de los estribos de inicio en mm",
    "end_pitch": "Separación entre ejes de los estribos finales en mm",
    "pitch": "Separación máxima en el tramo central en mm. El paso real se ajusta a la longitud libre",
    "aggregate": "Tamaño máximo del árido en mm para revisar la luz libre entre barras",
    "hooked": "Alternar la posición del cierre de estribos consecutivos",
    "tail": "Extensión recta del gancho en mm. Deja cero para usar el cálculo automático",
    "starters": "Añadir arranques hacia la zapata. Comprueba su posición respecto a las mallas",
    "cross": "Añadir trabas interiores de sujeción para las barras intermedias",
    "inward": "Orientar las patillas hacia el centro de la sección",
    "embed": "Longitud proyectada por debajo de la columna en mm",
    "physical": "Dibujar los empalmes alternados para incluirlos en la cantidad de acero",
    "lap": "Longitud de traslape de tracción en mm. Cero indica que falta definirla",
    "lap_at": "Posición del primer grupo de empalmes desde el inicio en mm",
    "lap_next": "Posición del segundo grupo en mm. Con cero se conservan barras continuas",
    "lap_percent": "Fracción de barras empalmadas en una sección para la comprobación",
    "tighten": "Reducir el paso para alcanzar la cuantía mínima y el área de acero solicitada",
    "anchor_start": "Proyección del anclaje desde la cara inicial de la viga hacia el apoyo en mm",
    "anchor_end": "Proyección hacia el apoyo final en mm",
}
for axis in ("x", "y"):
    TIPS["mesh_" + axis] = "Diámetro de las barras de malla en " + axis.upper() + " en mm"
    TIPS["pitch_" + axis] = "Separación máxima entre barras de malla en " + axis.upper() + " en mm"
    for layer, side in (("top", "superior"), ("bot", "inferior")):
        TIPS[f"as_{layer}_{axis}"] = f"Área de acero {side} en {axis.upper()} en mm²/m. Cero usa el mínimo"
for prefix, element in (("slab", "losa"), ("foot", "zapata")):
    TIPS[prefix + "_cover"] = f"Distancia libre al exterior del acero en la {element} en mm"
    TIPS[prefix + "_upper"] = f"Añadir una segunda malla en la cara superior de la {element}"
for layer in ("top", "bottom"):
    TIPS["as_flange_" + layer] = "Área eficaz de losa en mm² para capacidad. No se suma al metrado"


class SteelOptions(bpy.types.PropertyGroup):
    guide: bpy.props.BoolProperty(name="Guía paso a paso", default=True, options={"SKIP_SAVE"},
                                  description="Mostrar las instrucciones de armado junto a los controles")

    metal_open: bpy.props.BoolProperty(default=False)
    metal_type: bpy.props.EnumProperty(
        items=[
            ("BRIDGE", "Puente · Montaje animado", ""),
            ("BEAM", "Viga I", ""),
            ("COLUMN", "Columna I", ""),
            ("SPLICE", "Empalme con placas y pernos", ""),
            ("HANGER", "Péndola con horquilla", ""),
        ]
    )
    metal_span: bpy.props.FloatProperty(name="Luz (m)", min=16, max=48, default=24)
    metal_length: bpy.props.FloatProperty(name="Longitud por tramo (m)", min=0.8, max=25, default=3)
    metal_depth: IntProperty(name="Canto (mm)", min=80, max=1800, default=460)
    metal_width: IntProperty(name="Ancho (mm)", min=60, max=700, default=240)
    metal_flange: IntProperty(name="Ala (mm)", min=5, max=70, default=21)
    metal_web: IntProperty(name="Alma (mm)", min=5, max=60, default=14)
    metal_bolt: IntProperty(name="Perno Ø (mm)", min=16, max=30, default=24)
    metal_pin: IntProperty(name="Pasador Ø (mm)", min=32, max=54, default=46)
    for key, (label, low, high) in FIELDS.items():
        __annotations__[key] = IntProperty(name=label, description=TIPS[key], default=steel.DEFAULTS[key], min=low, max=high,
                                           update=rebar_preview.option_changed)
    for key, label in SWITCHES.items():
        __annotations__[key] = bpy.props.BoolProperty(
            name=label, description=TIPS[key], default=bool(steel.DEFAULTS[key]) or key == "hooked", update=rebar_preview.option_changed
        )
    del key, label, low, high
    expand_fem: bpy.props.BoolProperty()
    fem_step: bpy.props.FloatProperty(name="Paso máximo (m)", default=0.35, min=0.05, max=2, precision=3)
    fem_refine: bpy.props.BoolProperty(name="Comparar con paso mitad")
    fem_options: bpy.props.BoolProperty(name="Rigidez y cimentación")
    fem_whatif: bpy.props.BoolProperty(name="Ensayar aberturas")
    fem_modulus: bpy.props.FloatProperty(name="E efectivo / Ec", default=1, min=0.05, max=1)
    fem_coupling: bpy.props.FloatProperty(name="E dintel / E efectivo", default=1, min=0.05, max=1)
    fem_joint: bpy.props.FloatProperty(name="Unión por planta (kN/m)", min=0, max=1e9)
    fem_soil: bpy.props.FloatProperty(name="Balasto vertical (kN/m³)", min=0, max=1e9)
    fem_offset: bpy.props.FloatProperty(name="Distancia a jamba", default=0.6, min=0.02)
    fem_width: bpy.props.FloatProperty(name="Ancho libre", default=0.8, min=0.02)
    fem_sill: bpy.props.FloatProperty(name="Altura del antepecho desde base", min=0)
    fem_height: bpy.props.FloatProperty(name="Altura libre", default=2.1, min=0.02)
    fem_index: IntProperty(name="Muro", min=1, max=800, default=1)
    fem_overlay: bpy.props.BoolProperty(name="Superponer malla", options={"SKIP_SAVE"})
    fem_field: bpy.props.EnumProperty(
        name="Envolvente",
        items=[("shear", "Cortante absoluto", ""), ("compression", "Compresión vertical", "")],
    )
    expand_walls: bpy.props.BoolProperty()
    wall_selected: bpy.props.BoolProperty(name="Solo muros seleccionados")
    wall_index: IntProperty(name="Muro", min=1, max=800, default=1)
    wall_max: IntProperty(name="Espesor límite (mm)", min=300, max=600, default=450, step=50)
    soil_kpa: bpy.props.FloatProperty(name="q adm. bruta (kPa)", min=0, max=10000, default=0, precision=1)
    expand_resize: bpy.props.BoolProperty()
    joint_heads: bpy.props.BoolProperty(name="Permitir cabezas de anclaje", default=True,
        description="Probar remates de columna y cabezas en filas de vigas donde no caben los retornos")
    joint_mechanical: bpy.props.BoolProperty(name="Acopladores en columnas", default=False,
        description="Proponer uniones tipo 2 en lugar de traslapes. Confirma resistencia, roscas y ensayos")
    joint_clear: IntProperty(name="Holgura de cruce (mm)", default=1, min=0, max=50,
        description="Margen adicional entre envolventes. Confirma tolerancias de montaje con el fabricante")
    joint_head_d: IntProperty(name="Ø cabeza de viga (mm)", min=0, max=250)
    joint_head_t: IntProperty(name="Espesor en viga (mm)", min=0, max=150)
    joint_top_d: IntProperty(name="Ø remate superior (mm)", min=0, max=250)
    joint_top_t: IntProperty(name="Espesor del remate (mm)", min=0, max=150)
    joint_sleeve_d: IntProperty(name="Ø exterior del manguito (mm)", min=0, max=250)
    joint_sleeve_l: IntProperty(name="Longitud del manguito (mm)", min=0, max=600)
    joint_fu: IntProperty(name="fu de la barra (MPa)", default=630, min=420, max=1500)
    joint_capacity: bpy.props.FloatProperty(name="Resistencia declarada (kN)", min=0, max=10000)
    joint_ref: bpy.props.StringProperty(name="Ficha o ensayo", maxlen=150)
    stack_index: IntProperty(name="Línea", min=1, default=1, options={"SKIP_SAVE"})
    stack_check: IntProperty(name="Aviso", min=1, default=1, options={"SKIP_SAVE"})
    stock_mm: IntProperty(name="Largo comercial (mm)", default=6000, min=3000, max=24000,
        description="Longitud disponible de cada barra. Incluye dobleces y traslapes físicos")
    auto_foot: bpy.props.BoolProperty(name="Proponer arranques en L", default=True,
        description="Solo con zapata y malla verificables. Revisa la transferencia y los dobleces")
    increment: IntProperty(name="Incremento", min=10, max=100, default=50)
    growth: IntProperty(name="Aumento máximo", min=0, max=500, default=150)
    rounds: IntProperty(name="Máx. iteraciones", min=1, max=20, default=8)
    neighbours: bpy.props.BoolProperty(
        name="Probar vigas del nudo",
        default=True,
        description="El buscador prueba anchos. Las alternativas también pueden variar el peralte en el eje crítico",
    )
    extra_growth: IntProperty(name="Margen adicional", min=0, max=100, default=50, step=10)
    show_history: bpy.props.BoolProperty()
    show_centers: bpy.props.BoolProperty(name="Centros en ejes del edificio", options={"SKIP_SAVE"})
    accept_layout: bpy.props.BoolProperty(name="Acepto las hipótesis preliminares", options={"SKIP_SAVE"})
    proposed: bpy.props.BoolProperty(name="Superponer cambios en turquesa", default=True)
    highlight: bpy.props.BoolProperty(name="Resaltar piezas pendientes", default=True)
    issue_index: IntProperty(name="Pieza pendiente", min=1, default=1, options={"SKIP_SAVE"})
    check_index: IntProperty(name="Control", min=1, default=1, options={"SKIP_SAVE"})
    selected_only: bpy.props.BoolProperty(
        name="Solo fallos de la selección",
        description="También ajusta caras de vigas contiguas al ensanchar columnas",
    )
    change_index: IntProperty(name="Pieza", min=1, default=1)


def proposal(opts):
    return {k: int(getattr(opts, k)) for k in steel.DEFAULTS}


def host(obj):
    if obj and obj.get(TAG):
        obj = obj.parent
    return obj if obj and obj.type == "MESH" else None


def shape(obj, ctx):
    graph = ctx.evaluated_depsgraph_get()
    xyz = frame_panel._points(obj, graph, ctx.scene.unit_settings.scale_length)
    return projected(obj.name, bim.current(obj)[0], xyz, frame_panel.grid_basis(obj.evaluated_get(graph)))


def projected(name, kind, xyz, basis):
    c, s = basis
    xyz[:, :2] = xyz[:, :2] @ np.array([[c, -s], [s, c]])
    return dict(
        kind=kind,
        name=name,
        lo=xyz.min(axis=0).round(5).tolist(),
        hi=xyz.max(axis=0).round(5).tolist(),
    ), [c, s]


def recognize(obj, ctx, *, guided=False):
    """Prefer BIM and names. Only suggest a role for a genuinely anonymous prism."""
    part, basis = shape(obj, ctx)
    if guided and part["kind"] == "IfcWall":
        if not obj.lumora_frame.shear_wall:
            raise ValueError("Confirma que la pieza es un muro de corte antes de armarla.")
        return part, basis
    if part["kind"] in steel.ROLE:
        return part, basis
    if part["kind"] == "IfcBuildingElementProxy":
        x, y, z = (hi - lo for lo, hi in zip(part["lo"], part["hi"]))
        short, long = sorted((x, y))
        if z >= 2 * long and long < 4 * short:
            part["kind"] = "IfcColumn"
        elif long >= 2 * max(z, short) and z < 4 * short:
            part["kind"] = "IfcBeam"
        elif short >= 5 * z and z <= .30:
            part["kind"] = "IfcSlab"
        else:
            raise ValueError("Geometría ambigua. Confirma el tipo en Datos BIM, en especial losas y zapatas.")
        part["inferred"] = True
        return part, basis
    if guided:
        raise ValueError("Revisa la clase BIM. Elige una columna, viga, losa, zapata o muro de corte rectangular.")
    raise ValueError("Revisa la clase en Datos BIM. El armado admite columnas, vigas, losas y zapatas rectangulares.")


def set_options(opts, values):
    for k, v in values.items():
        if k not in ("stack", "joint"):
            setattr(opts, k, bool(v) if k in SWITCHES else v)


class LUMORA_OT_rebar_start(bpy.types.Operator):
    bl_idname = "lumora.rebar_start"
    bl_label = "Armar elemento seleccionado"
    bl_description = "Detectar el anfitrión y mostrar barras y estribos en 3D antes de aplicar"

    def execute(self, ctx):
        ctx.scene.lumora_struct_view = "REBAR"
        obj = host(ctx.active_object)
        rebar_preview.clear()
        try:
            if ctx.mode != "OBJECT" or not obj or not ctx.active_object.select_get():
                raise ValueError("Selecciona una malla o su armadura en modo Objeto")
            part, _ = recognize(obj, ctx)
            if KEY in obj:
                set_options(ctx.scene.lumora_steel, {**steel.DEFAULTS, **json.loads(obj[KEY])})
            rebar_preview.start(ctx, obj)
            self.report({"INFO"}, "Vista previa 3D · " + steel.role(part))
            return {"FINISHED"}
        except (TypeError, ValueError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_rebar_stop(bpy.types.Operator):
    bl_idname = "lumora.rebar_stop"
    bl_label = "Cancelar vista previa"
    bl_description = "Ocultar la propuesta sin modificar el modelo"

    def execute(self, ctx):
        rebar_preview.clear()
        rebar_preview.redraw(ctx)
        return {"FINISHED"}


def bundles(data, basis):
    grouped = {}
    for role, d, points in steel.paths(data, basis):
        grouped.setdefault((role, d), []).append(points)
    if data.get("devices"):
        from .steel_joints import device_paths
        for role, d, points, _ in device_paths(data, basis):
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
            for prefix, color in [
                ("Jamba", (0.94, 0.23, 0.45, 1)),
                ("Acople", (1, 0.65, 0.035, 1)),
                ("Diagonal", (0.79, 0.18, 0.98, 1)),
                ("Antepecho", (1, 0.65, 0.035, 1)),
                ("Estribo de jamba", (0.94, 0.23, 0.45, 1)),
                ("Estribo de acople", (1, 0.43, 0.025, 1)),
                ("Estribo de borde", (1, 0.31, 0.03, 1)),
                ("Borde vertical", (0.1, 0.83, 0.44, 1)),
                ("Arranque", (0.1, 0.83, 0.44, 1)),
                ("Empalme", (0.81, 0.2, 0.69, 1)),
                ("Cabeza de", (0.92, 0.1, 0.48, 1)),
                ("Acoplador", (0.45, 0.96, 0.07, 1)),
                ("Amarre", (1, 0.78, 0.07, 1)),
            ]:
                if role.startswith(prefix):
                    item.color = color
                    mat_name = "Lumora · " + prefix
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
                line.use_cyclic_u = role == "Estribo" and not data["lifts"]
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


def collect(scene, model, skip=(), *, replace_net=False, only=None):
    """Block stale, edited or partial bundles instead of printing obsolete steel."""
    cages = {}
    scale = scene.unit_settings.scale_length
    groups = {}
    for item in scene.objects if only is None else only:
        if item.get(TAG) and item not in skip:
            if not item.parent or KEY not in item.parent:
                raise ValueError("Acero sin anfitrión · " + item.name)
            groups.setdefault(item.parent.name, []).append(item)
    for p in model["parts"]:
        obj = scene.objects[p["name"]]
        if KEY not in obj:
            continue
        cage = steel.layout(p, json.loads(obj[KEY]))
        if cage.get("fem") and not replace_net:
            from .fem_design import source

            if cage["options"]["source"] != source(model):
                raise ValueError(obj.name + " · armado MEF desactualizado. Vuelve a dimensionar.")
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
                    or spline.use_cyclic_u != (key[0] == "Estribo" and not cage["lifts"])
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
    if only is None and any("pieces" in c for c in cages.values()):
        from .steel_continuity import validate

        validate(model["parts"], cages)
    return cages


def member_demand(obj, ctx, opts):
    """Read local loads and solve the current strip or concentric footing.
    This transfers area targets to the editable draft, never an enlarged trial.
    """
    from math import ceil

    from .structural_concrete import design
    from .structural_panel import member_data

    part, _ = shape(obj, ctx)
    data = member_data(obj, ctx.scene)
    kind = part["kind"]
    if kind not in ("IfcSlab", "IfcFooting"):
        raise ValueError("Selecciona una losa o zapata")
    foot = kind == "IfcFooting"
    size = [hi - lo for lo, hi in zip(part["lo"], part["hi"])]
    b, _, length = data["dimensions"]
    if abs(size[0] - size[1]) < 0.001:
        if not foot or data["inputs"]["support_x"] != data["inputs"]["support_y"]:
            raise ValueError("Sección cuadrada con dirección ambigua. Indica As por eje en la propuesta.")
    # Check the inner course (Y) for both directions, conservatively.
    d = max(opts.mesh_x, opts.mesh_y)
    params = dict(data["inputs"], bar=d, cover=opts.foot_cover if foot else opts.slab_cover + d)
    out = design(kind, data["dimensions"], params)["current"]
    if out["issues"]:
        raise ValueError("Revisa Pieza · " + out["issues"][0])
    values = dict(as_bot_x=0, as_bot_y=0, as_top_x=0, as_top_y=0)
    if foot:
        first_x = abs(b - size[0]) < 0.001
        for a, key in zip("xy", "xy" if first_x else "yx"):
            values["as_bot_" + a] = ceil(out[key]["steel"]["required"])
    else:
        axis = "x" if abs(length - size[0]) < 0.001 else "y"
        for side, key in (("bot", "bottom"), ("top", "top")):
            if key in out:
                values["as_" + side + "_" + axis] = ceil(out[key]["required"])
    if max(values.values()) > 5000:
        raise ValueError("As fuera de rango. Revisa la sección.")
    for key, v in values.items():
        setattr(opts, key, v)
    if not foot and out.get("top"):
        opts.slab_upper = True
    opts.tighten = True


class LUMORA_OT_steel(bpy.types.Operator):
    bl_idname = "lumora.steel"
    bl_label = "Armadura del anfitrión"
    bl_description = "Revisa la propuesta de armado del anfitrión activo antes de aplicarla o retirar el armado anterior"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(s, s, "") for s in ("APPLY", "READ", "REMOVE", "REBUILD", "FOCUS", "DEMAND")]
    )
    batch: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def description(cls, ctx, props):
        if props.batch:
            return "Actualizar todos los anfitriones seleccionados. Revisa los parámetros de cada clase antes de continuar"
        return {
            "APPLY": "Crear o reemplazar solo las barras de Lumora del anfitrión activo y confirmar su clase sugerida",
            "REMOVE": "Retirar las barras generadas por Lumora sin borrar el anfitrión",
            "READ": "Cargar las medidas y diámetros guardados en esta pieza",
            "FOCUS": "Activar el elemento de hormigón que contiene estas barras",
            "DEMAND": "Estimar el área de acero requerida con las cargas configuradas en Pieza",
            "REBUILD": "Conservar la configuración guardada y recalcular con las dimensiones actuales",
        }.get(props.action, cls.bl_label)

    def execute(self, ctx):
        try:
            if ctx.mode != "OBJECT":
                raise ValueError("Cambia a modo Objeto")
            if "draft" in rebar_preview.LIVE:
                raise ValueError("Confirma o cancela la propuesta en Guía IA antes de editar el armado")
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
            if self.action == "DEMAND":
                member_demand(active, ctx, opts)
                self.report(
                    {"INFO"}, "As recalculada para la pieza activa. Revisa los ejes antes de aplicar."
                )
                return {"FINISHED"}
            if self.action == "READ":
                set_options(opts, {**steel.DEFAULTS, **json.loads(active[KEY])})
                return {"FINISHED"}
            targets = list(dict.fromkeys(host(o) for o in ctx.selected_objects)) if self.batch else [active]
            if not targets or None in targets:
                raise ValueError("Selecciona solo anfitriones o su armado")
            if self.action != "REBUILD":
                for obj in targets:
                    stack = json.loads(obj.get(KEY, "{}")).get("stack")
                    if stack and set(stack["names"]) - {target.name for target in targets}:
                        raise ValueError("Selecciona la línea completa para sustituir sus barras continuas.")
            draft = proposal(opts)
            pending = []
            inferred = None
            old = []
            for o in targets:
                if o.library or not o.users_collection or len(o.users_scene) > 1:
                    raise ValueError("Usa anfitriones locales de una sola escena")
                old.extend(children(o))
                if self.action == "REMOVE":
                    continue
                if self.action == "APPLY" and not self.batch and rebar_preview.active(ctx, o):
                    part, basis = recognize(o, ctx)
                    if part.get("inferred"):
                        inferred = part["kind"]
                else:
                    part, basis = shape(o, ctx)
                spec = json.loads(o[KEY]) if self.action == "REBUILD" else draft
                try:
                    cage = steel.layout(part, spec)
                except ValueError as exc:
                    raise ValueError(o.name + " · " + str(exc)) from exc
                pending.append((o, cage, basis))
            if sum(count(c) for _, c, _ in pending) > 30000:
                raise ValueError("Divide el lote en menos de 30 000 barras")
            made = []
            try:
                for o, cage, basis in pending:
                    made.extend(place(o, cage, basis, ctx.scene.unit_settings.scale_length))
                if inferred:
                    bim.assign_host_class(active, inferred)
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
            rebar_preview.clear()
            rebar_preview.redraw(ctx)
            self.report({"INFO"}, f"{len(targets)} anfitriones · {len(made)} grupos de acero")
            return {"FINISHED"}
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_steel_review(bpy.types.Operator):
    bl_idname = "lumora.steel_review"
    bl_label = "Verificar armado · NEC y ACI"
    bl_description = (
        "Recalcular controles del modelo actual y consultar cada anfitrión sin alterar el acero"
    )

    def reset_page(self, ctx):
        self.page = 1

    index: IntProperty(default=1, min=1, options={"SKIP_SAVE"}, update=reset_page)
    issues: bpy.props.BoolProperty(
        name="Solo alertas y pendientes", default=True, options={"SKIP_SAVE"}, update=reset_page
    )
    capacity: bpy.props.BoolProperty(
        name="Solo capacidad", default=False, options={"SKIP_SAVE"}, update=reset_page
    )

    def load(self, ctx):
        if ctx.mode != "OBJECT":
            raise ValueError("Cambia a modo Objeto")
        try:
            model = frame_panel.solved(ctx)
        except ValueError:
            model = frame_panel.inputs(ctx)
        self.review = steel_checks.audit(model, collect(ctx.scene, model))
        self.names = list(dict.fromkeys(row["host"] for row in self.review["rows"]))
        active = host(ctx.active_object)
        if active and active.name in self.names:
            self.index = self.names.index(active.name) + 1

    def invoke(self, ctx, event):
        try:
            self.load(ctx)
        except (ValueError, KeyError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return ctx.window_manager.invoke_props_dialog(self, width=690, confirm_text="Seleccionar anfitrión")

    def draw(self, ctx):
        ui = self.layout
        summary = self.review["summary"]
        ui.label(
            text=f"{steel_checks.BASIS}   /   {summary['outside']} fuera de límite   /   {summary['pending']} por revisar"
        )
        row = ui.row()
        row.prop(self, "index", text=f"Pieza de {len(self.names)}")
        row.prop(self, "issues")
        row.prop(self, "capacity")
        ui.label(
            text=f"{summary['splices']} empalmes · {summary['starters']} arranques · {summary['crossTies']} amarres · {summary['joints']} nudos con cálculo"
        )
        if summary["unstable"]:
            ui.label(text="Estabilidad fuera del método simplificado · capacidad suspendida", icon="ERROR")
        else:
            ui.label(
                text=f"Biaxial · {summary['biaxialOutside']} de {summary['biaxialEnds']} extremos fuera de límite"
            )
        if review := self.review.get("jointReview"):
            if review["stale"]:
                ui.label(text="Cambió el armado o el modelo. Vuelve a verificar el catálogo en Lumora.", icon="ERROR")
            else:
                groups = review["groups"]
                total = sum(g["count"] for g in groups)
                verified = sum(g["count"] for g in groups if g["state"] == "OK")
                ui.label(text=f"Control documental · {verified} de {total} dispositivos · versión consultada el {review['asOf']}")
                if supply := review.get("supply"):
                    ui.label(text=f"Oferta guardada · USD {supply['cents']/100:,.2f} · entrega {supply['arrival']} · sin reserva")
                ui.label(text="Revalida las fuentes en LumoraCloud antes de usar el resultado. Revisa también montaje y geometría.")
        name = self.names[min(self.index, len(self.names)) - 1]
        ui.label(text=name, icon="MOD_ARRAY")
        if review and not review["stale"]:
            from .joint_catalog import selected
            for group in review["groups"]:
                if name in group["hosts"] and (item := selected(group)):
                    p = item["product"]
                    msg = f"{group['group']} · {group['state']} · {p['fabricante']} {p['referencia']} · lote {p['lote']}"
                    for line in textwrap.wrap(msg, 80):
                        ui.label(text=line)
        shown = [
            r
            for r in self.review["rows"]
            if r["host"] == name
            and (not self.capacity or r.get("category") in ("capacity", "wall"))
            and (not self.issues or r["state"] != "OK")
        ]
        if not shown:
            ui.label(text="Sin resultados para este filtro")
        # Page long member reports to keep the confirmation button accessible.
        pages = max(1, (len(shown) + 4) // 5)
        page = min(pages, self.page)
        if pages > 1:
            ui.prop(self, "page", text=f"Página de {pages}")
        box = ui.box()
        for r in shown[5 * (page - 1) : 5 * page]:
            row = box.row()
            row.alert = r["state"] == "FUERA"
            row.label(
                text=r["item"] + " · " + r["source"],
                icon={"OK": "CHECKMARK", "FUERA": "ERROR", "REVISAR": "INFO"}[r["state"]],
            )
            for text in textwrap.wrap(r["detail"], 82):
                box.label(text=text)
        ui.label(text="Preliminar · fy 420 MPa. Consulta el informe completo en el expediente.")

    page: IntProperty(default=1, min=1, options={"SKIP_SAVE"})

    def execute(self, ctx):
        if not getattr(self, "names", None):
            try:
                self.load(ctx)
            except (ValueError, KeyError, TypeError) as exc:
                self.report({"WARNING"}, str(exc))
                return {"CANCELLED"}
        obj = ctx.view_layer.objects.get(self.names[min(self.index, len(self.names)) - 1])
        if not obj or not obj.visible_get():
            self.report({"WARNING"}, "El anfitrión no está visible")
            return {"CANCELLED"}
        for item in ctx.selected_objects:
            item.select_set(False)
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
        return {"FINISHED"}


def draw_metal(ui, ctx):
    if not ctx.scene.get("lumora_detail"):
        metal_space_ui.draw(ui, ctx)
    if ctx.scene.get("lumora_space_view"):
        return
    metal_analysis.draw(ui, ctx)
    metal_panel.draw(ui, ctx)


def draw(ui, ctx):
    draw_host(ui, ctx)
    ui.separator()
    ui.operator("lumora.steel_review", icon="VIEWZOOM")
    wall_panel.draw(ui, ctx)
    fem_panel.draw(ui, ctx)
    resize_panel.draw(ui, ctx)


def draw_host(ui, ctx):
    from .structural_panel import _line

    opts = ctx.scene.lumora_steel
    ui.prop(opts, "guide", icon="HELP")
    if opts.guide:
        _line(ui, "1 · En modo Objeto selecciona la pieza y pulsa Armar elemento seleccionado. Comprueba su clase y medidas.")
    obj = host(ctx.active_object)
    if not obj or ctx.mode != "OBJECT" or not ctx.active_object.select_get():
        _line(ui, "Selecciona una malla o sus barras en modo Objeto.", "INFO")
        return
    live = rebar_preview.active(ctx, obj)
    if "draft" in rebar_preview.LIVE:
        _line(ui, "El armado temporal se ajusta y confirma en Guía IA, al inicio del panel Lumora.", "INFO")
        return
    if live:
        row = ui.row(align=True)
        row.label(text="Vista previa 3D", icon="HIDE_OFF")
        row.operator("lumora.rebar_stop", text="Cancelar", icon="X")
        _line(ui, "Azul · barras   Naranja · estribos   Verde · amarres y arranques")
    if obj and obj.lumora_frame.shear_wall and bim.current(obj)[0] == "IfcWall":
        if KEY in obj:
            ui.operator("lumora.steel", text="Retirar armado del muro", icon="TRASH").action = "REMOVE"
        _line(
            ui,
            "Usa Elementos finitos para armar con vanos o Muros de corte para predimensionar la sección bruta.",
            "INFO",
        )
        return
    try:
        part, _ = recognize(obj, ctx)
    except (ValueError, RuntimeError) as exc:
        _line(ui, str(exc), "INFO")
        if obj == ctx.active_object:
            ui.operator("lumora.classify", text="Definir anfitrión en Datos BIM", icon="MODIFIER")
        return
    if part.get("inferred"):
        _line(ui, "Sugerencia por geometría · " + part["kind"] + ". La clase se guardará al aplicar.", "INFO")
        if obj == ctx.active_object:
            ui.operator("lumora.classify", text="Cambiar clase en Datos BIM")
        if not live:
            return

    def button(where, action, text, batch=False):
        op = where.operator("lumora.steel", text=text)
        op.action = action
        op.batch = batch

    kind = steel.role(part)
    ui.label(text=kind + " · " + obj.name, icon="MOD_ARRAY")
    sizes = [round(1000 * (b-a)) for a,b in zip(part["lo"],part["hi"])]
    ui.label(text=" × ".join(map(str, sizes)) + " mm · X / Y / altura")
    if ctx.active_object != obj:
        button(ui, "FOCUS", "Seleccionar anfitrión")
    if KEY in obj:
        box = ui.box()
        for item in children(obj):
            box.label(text=f"{item[TAG]} · {item.get('Cantidad', 0)} Ø{item.get('Diametro_mm', 0)}")
        button(box, "READ", "Copiar parámetros a la propuesta")
        button(box, "REBUILD", "Reajustar a dimensiones actuales")
        button(box, "REMOVE", "Quitar armado de esta pieza")
    if opts.guide:
        _line(ui, "2 · Ajusta el recubrimiento y las barras en mm según tus planos. Pasa el cursor por cada campo para ver su función.")
    ui.label(text="Propuesta · milímetros")
    selected = {o for item in ctx.selected_objects if (o := host(item))}
    types = {bim.current(o)[0] for o in selected} | {part["kind"]}
    ui.prop(obj.lumora_member, "fc")
    ui.prop(opts, "aggregate")
    if types & {"IfcSlab", "IfcFooting"}:
        box = ui.box()
        box.label(text="Mallas ortogonales · X exterior")
        upper = False
        for kind, tag in (("IfcFooting", "foot"), ("IfcSlab", "slab")):
            if kind in types:
                box.prop(opts, tag + "_cover")
                box.prop(opts, tag + "_upper")
                upper |= getattr(opts, tag + "_upper")
        for a in "xy":
            row = box.row(align=True)
            row.prop(opts, "mesh_" + a)
            row.prop(opts, "pitch_" + a)
        box.prop(opts, "tighten")
        if bim.current(obj)[0] in ("IfcSlab", "IfcFooting"):
            button(box, "DEMAND", "Calcular As con cargas de Pieza")
            _line(box, "Solo para el anfitrión activo. Recalcula al cambiar cargas o dimensiones.", "INFO")
        box.label(text="As requerida · mm²/m · 0 solo mínimo")
        for face in ["bot", "top"] if upper else ["bot"]:
            row = box.row(align=True)
            for a in "xy":
                row.prop(opts, "as_" + face + "_" + a)
        _line(
            box, "El mínimo geométrico no sustituye el cálculo por cargas, suelo y punzonamiento.", "INFO"
        )
    if types & {"IfcBeam", "IfcColumn"}:
        ui.prop(opts, "cover")
        if "IfcColumn" in types:
            box = ui.box()
            box.label(text="Verticales · columnas")
            for k in ("faces", "side", "vertical_d"):
                box.prop(opts, k)
            box.label(text=f"{2 * (opts.faces + opts.side)} barras verticales en total")
            box.prop(opts, "starters")
            if opts.starters:
                box.prop(opts, "embed")
                box.prop(opts, "inward")
                _line(
                    box, "Proyección a cara exterior. Verifica la zapata y el cruce con sus mallas.", "INFO"
                )
            box.prop(opts, "cross")
        if "IfcBeam" in types:
            box = ui.box()
            box.label(text="Longitudinales · vigas y nervios")
            for face in ("bottom", "top"):
                row = box.row(align=True)
                row.prop(opts, face)
                row.prop(opts, face + "_d")
            box.label(text="Anclaje 90° · 0 sin retorno")
            for k in ("anchor_start", "anchor_end"):
                box.prop(opts, k)
            _line(
                box,
                "Desde la cara de la viga hacia el apoyo. El retorno inferior se retranquea dos diámetros.",
                "INFO",
            )
        box = ui.box()
        if "IfcBeam" in types:
            box.label(text="Capacidad · aporte de losa (mm²)")
            for k in ("as_flange_top", "as_flange_bottom"):
                box.prop(opts, k)
            _line(box, "Área eficaz adicional en la cota de cada capa. No añade barras al metrado.", "INFO")
            box = ui.box()
        if opts.guide:
            _line(box, "3 · Define diámetro, distancia al primer estribo, cantidad y separación en cada extremo. Después ajusta el tramo central.")
        box.label(text="Estribos · desde cada extremo")
        for k in ("tie", "offset", "hooked"):
            box.prop(opts, k)
        if opts.hooked:
            box.prop(opts, "tail")
        for side in ("start", "end"):
            row = box.row(align=True)
            row.prop(opts, side + "_n")
            row.prop(opts, side + "_pitch")
        box.prop(opts, "pitch")
        box = ui.box()
        box.label(text="Empalmes de tracción · clase B")
        box.prop(opts, "physical")
        box.prop(opts, "lap")
        if opts.lap:
            for k in ("lap_at", "lap_next"):
                box.prop(opts, k)
            if opts.physical:
                _line(
                    box, "Alterna una barra de cada dos. Segundo inicio 0 deja las demás continuas.", "INFO"
                )
            else:
                box.prop(opts, "lap_percent")
                box.label(text="Solo control, sin cambiar barras")
    box = ui.box()
    if opts.guide:
        step = 4 if types & {"IfcBeam", "IfcColumn"} else 3
        _line(ui, f"{step} · Gira la vista con el botón central. Revisa las separaciones y la masa. Aplica a la pieza activa o cancela la vista previa." if live
              else "Pulsa Armar elemento seleccionado para ver la propuesta en 3D antes de aplicar.")
    box.label(text="Vista previa de la propuesta")
    try:
        draft = steel.layout(part, proposal(opts))
        if draft.get("grids"):
            for name, g in draft["grids"].items():
                box.label(text=f"{name} · {g['count']} Ø{g['d']} cada {g['pitch']:.1f}")
        else:
            box.label(text=f"{len(draft['stations'])} estribos · centro cada {draft['middle']:.1f} mm")
            box.label(text=f"{count(draft)} piezas · {draft['splices']} empalmes")
        box.label(text=f"Masa teórica · {sum(r[-1] for r in steel.schedule(draft)):.2f} kg")
        box.label(text=f"Luz libre mín. entre barras · {draft['clearance']:.1f} mm")
    except ValueError as exc:
        _line(ui, str(exc), "ERROR")
    else:
        button(ui, "APPLY", "Aplicar armado y clase IFC" if part.get("inferred") else "Aplicar a este anfitrión")
    if len(selected) > 1 and not part.get("inferred"):
        button(ui, "APPLY", "Aplicar propuesta a la selección", True)
        button(ui, "REBUILD", "Reajustar selección con sus valores", True)
    _line(
        ui,
        "El lote usa los valores de cada tipo. Inicio en el menor eje del modelo o al pie. Tras aplicar, verifica el modelo. Solo se miden traslapes modelados.",
        "INFO",
    )


CLASSES = (
    SteelOptions,
    LUMORA_OT_rebar_start,
    LUMORA_OT_rebar_stop,
    LUMORA_OT_steel,
    LUMORA_OT_steel_review,
    resize_panel.LUMORA_OT_steel_resize,
    wall_panel.LUMORA_OT_wall_design,
    fem_panel.LUMORA_OT_wall_fem,
    fem_panel.LUMORA_OT_fem_steel,
    metal_panel.LUMORA_OT_metal,
    metal_analysis.MetalOptions,
    metal_space_ui.EndOptions,
    metal_space_ui.PileOption,
    metal_space_ui.SpaceOptions,
    metal_space_ui.LUMORA_OT_pile_option,
    member_ui.LUMORA_OT_copy_axis,
    member_ui.LUMORA_OT_assign_member,
    member_ui.LUMORA_OT_relay_member,
    member_ui.LUMORA_OT_members_in,
    member_ui.LUMORA_OT_members_out,
    member_ui.LUMORA_OT_member_forces,
    metal_layout_ui.metal_layout_scene.LUMORA_OT_layout_pair,
    metal_layout_ui.LUMORA_OT_layout,
    metal_layout_ui.LUMORA_OT_layout_edit,
    metal_layout_ui.LUMORA_OT_layout_export,
    metal_layout_ui.LUMORA_OT_cap_proof,
    metal_space_ui.LUMORA_OT_space_steel,
    metal_space_ui.LUMORA_OT_space_pdf,
    metal_space_ui.LUMORA_OT_cycles_template,
    metal_space_ui.LUMORA_OT_cycles_load,
    metal_space_ui.LUMORA_OT_cycles_clear,
    metal_analysis.LUMORA_OT_metal_frame,
    metal_analysis.LUMORA_OT_metal_pdf,
)


def install(enabled):
    rebar_preview.install(enabled)
    resize_panel.clear()
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        if enabled:
            handlers.append(resize_panel.clear)
        elif resize_panel.clear in handlers:
            handlers.remove(resize_panel.clear)
    if enabled:
        bpy.types.Object.lumora_steel_ends = PointerProperty(type=metal_space_ui.EndOptions)
        bpy.types.Scene.lumora_space = PointerProperty(type=metal_space_ui.SpaceOptions)
        bpy.types.Scene.lumora_metal = PointerProperty(type=metal_analysis.MetalOptions)
        bpy.types.Scene.lumora_steel = PointerProperty(type=SteelOptions)
    else:
        del bpy.types.Object.lumora_steel_ends
        del bpy.types.Scene.lumora_space, bpy.types.Scene.lumora_steel, bpy.types.Scene.lumora_metal
