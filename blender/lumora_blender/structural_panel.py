"""Native Blender panel for the NEC screening workflow. No geometry is changed."""

import json
from pathlib import Path

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    PointerProperty,
    StringProperty,
)
from bpy_extras.io_utils import ExportHelper

from . import bim, frame_panel, municipal_panel, rebar_panel
from . import structural_concrete as rc
from . import structural_loads as nec

RESULT = "_lumora_structural_result"
GLOBAL = "_lumora_structural_seismic"
PREFIX = "LM.Struct."
NAMES = {
    "dead": "D adicional · kN/m²",
    "live": "L · kN/m²",
    "roof": "Lr cubierta · kN/m²",
    "hail": "S granizo · kN/m²",
    "rain": "R lluvia · kN/m²",
    "fixed": "D directa",
    "tributary": "Tributación",
    "fc": "f’c · MPa",
    "cover": "Recubrimiento · mm",
    "tie": "Ø estribo · mm",
    "bar": "Ø principal · mm",
    "density": "Peso propio · kN/m³",
    "span": "Luz en m · 0 geométrica",
    "effective": "Factor K",
    "ratio": "As / Ag",
    "allowable": "q adm. bruta · kPa",
    "overburden": "Relleno · kPa",
    "support_x": "Apoyo X · m",
    "support_y": "Apoyo Y · m",
    "wind_m": "Mw · kN·m",
    "wind_n": "Pw · kN",
    "wind_v": "Vw · kN",
    "eq_m": "Me · kN·m",
    "eq_n": "Pe · kN",
    "eq_v": "Ve · kN",
}
SYSTEM_ITEMS = [
    ("RC", "Pórtico especial de HA", "Sin muros"),
    ("WALL", "HA con muros", ""),
    ("STEEL", "Acero sin arriostrar", ""),
    ("BRACED", "Acero arriostrado", ""),
]
FLOOR_FIELDS = ("height", "dead", "live", "storage", "kx", "ky")
SITE_FIELDS = (
    "soil",
    "region",
    "importance",
    "irregular",
    "plan",
    "elevation",
    "systemx",
    "systemy",
    "rx",
    "ry",
    "specific",
    "sax",
    "say",
)
CAD_FIELDS = {
    "LM_D_KNM2": "dead",
    "LM_L_KNM2": "live",
    "LM_LR_KNM2": "roof",
    "LM_FC_MPA": "fc",
    "LM_QADM_KPA": "allowable",
}


class LumoraFloor(bpy.types.PropertyGroup):
    height: FloatProperty(name="Cota desde base · m", min=0, max=500)
    dead: FloatProperty(name="D total · kN", min=0)
    live: FloatProperty(name="L total · kN", min=0)
    storage: BoolProperty(name="Bodega · sumar 25 % de L")
    kx: FloatProperty(name="Kx · kN/m", min=0)
    ky: FloatProperty(name="Ky · kN/m", min=0)


class LumoraSite(bpy.types.PropertyGroup):
    floors: CollectionProperty(type=LumoraFloor)
    zone: EnumProperty(
        update=frame_panel.changed,
        name="Zona",
        items=[("NONE", "Elegir zona", "")]
        + [
            (str(i), f"{name} · Z = {nec.ZONES[i]:g}", "")
            for i, name in enumerate(("I", "II", "III", "IV", "V", "VI"))
        ],
    )
    soil: EnumProperty(
        update=frame_panel.changed,
        name="Suelo",
        items=[("NONE", "Elegir perfil", "")] + [(s, s, "") for s in nec.SOILS],
    )
    region: EnumProperty(
        update=frame_panel.changed,
        name="Región",
        items=[
            ("NONE", "Elegir región", ""),
            ("COAST", "Costa salvo Esmeraldas", ""),
            ("ANDES", "Sierra, Esmeraldas, Galápagos", ""),
            ("EAST", "Oriente", ""),
        ],
    )
    importance: EnumProperty(
        update=frame_panel.changed,
        name="Importancia I",
        items=[
            ("1", "Otras · 1,0", ""),
            ("1.3", "Ocupación especial · 1,3", ""),
            ("1.5", "Esenciales · 1,5", ""),
        ],
    )
    plan: FloatProperty(update=frame_panel.changed, name="φP", default=1, min=0.1, max=1)
    elevation: FloatProperty(update=frame_panel.changed, name="φE", default=1, min=0.1, max=1)
    systemx: EnumProperty(update=frame_panel.changed, name="Sistema X", items=SYSTEM_ITEMS)
    systemy: EnumProperty(update=frame_panel.changed, name="Sistema Y", items=SYSTEM_ITEMS)
    rx: FloatProperty(update=frame_panel.changed, name="Rx", default=1, min=1, max=8)
    ry: FloatProperty(update=frame_panel.changed, name="Ry", default=1, min=1, max=8)
    irregular: BoolProperty(update=frame_panel.changed, name="Configuración irregular")
    specific: BoolProperty(update=frame_panel.changed, name="Requiere espectro de sitio")
    sax: FloatProperty(update=frame_panel.changed, name="Sa X de sitio · g", min=0, max=20, precision=4)
    say: FloatProperty(update=frame_panel.changed, name="Sa Y de sitio · g", min=0, max=20, precision=4)


class LumoraMember(bpy.types.PropertyGroup):
    usage: EnumProperty(
        update=frame_panel.changed,
        name="Uso · mín. L",
        items=[("CUSTOM", "Manual", "")] + [(k, f"{v[0]} · {v[1]:g}", "") for k, v in nec.USES.items()],
    )
    swap: BoolProperty(name="Intercambiar ejes locales X/Y")
    share: FloatProperty(name="Fracción de cortante (%)", min=0, max=100)
    direction: EnumProperty(name="Dirección de cálculo", items=[("x", "X", ""), ("y", "Y", "")])
    floor: bpy.props.IntProperty(name="Piso", default=1, min=1, max=100)
    for key, default in rc.DEFAULTS.items():
        __annotations__[key] = FloatProperty(
            update=frame_panel.changed,
            name=NAMES[key],
            default=default,
            min=-1e6 if key.startswith(("eq_", "wind_")) else 0,
            precision=4,
        )
    del key, default


def values(source, keys):
    return {key: getattr(source, key) for key in keys}


def site_data(scene):
    site = scene.lumora_site
    if site.zone == "NONE" or site.soil == "NONE" or site.region == "NONE":
        raise ValueError("Define zona, perfil de suelo y región")
    fields = values(site, SITE_FIELDS)
    fields["importance"] = float(site.importance)
    return dict(
        floors=[values(f, FLOOR_FIELDS) for f in site.floors], site=dict(zone=int(site.zone), **fields)
    )


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def latest_site(scene):
    if GLOBAL not in scene:
        return None
    try:
        record = json.loads(scene[GLOBAL])
        if record["input"] == site_data(scene):
            return record["output"]
    except (TypeError, KeyError, ValueError):
        pass
    return None


def _rectangular(mesh, transform):
    """Verify a closed prism against gravity, including permuted CAD axes.
    Project on a side face normal. Reject openings, tapers and missing faces
    instead of using a bounding box that would overstate the section.
    """
    import numpy as np

    if not mesh.polygons or len(mesh.vertices) > 20000:
        raise ValueError("Usa un prisma rectangular simple por elemento")
    xyz = np.empty(3 * len(mesh.vertices), dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz)
    # Work relative to a vertex and omit translation, even far from the origin.
    # A Revit family may use local X or Y for its height.
    raw = xyz.reshape(-1, 3).astype(float)
    points = (raw - raw[0]) @ transform.T
    if not np.isfinite(points).all():
        raise ValueError("Coordenadas no válidas en la pieza")
    ids = np.empty(3 * len(mesh.loop_triangles), dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", ids)
    idx = ids.reshape(-1, 3)
    a, b, c = points[idx].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    if not len(normals):
        raise ValueError("Malla sin caras")
    magnitudes = np.linalg.norm(normals, axis=1)
    flat = (magnitudes > 1e-10) & (np.linalg.norm(normals[:, :2], axis=1) < magnitudes * 1e-5)
    if not flat.any():
        raise ValueError("Pieza inclinada o sin bases horizontales. Revisa la geometría respecto a la vertical del modelo.")
    nx, ny = normals[np.argmax(np.linalg.norm(normals[:, :2], axis=1)), :2]
    mag = float(np.hypot(nx, ny))
    if mag < 1e-10:
        raise ValueError("Revisa las caras laterales")
    if abs(nx) < abs(ny):
        nx, ny = ny, -nx
    points[:, :2] = points[:, :2] @ (np.array([[nx, -ny], [ny, nx]]) / mag)
    points -= points.min(axis=0)
    dims = points.max(axis=0)
    faces = points[idx]
    areas = np.linalg.norm(normals, axis=1) / 2
    seen = np.zeros(len(areas), dtype=bool)
    for i in range(3):
        expected = dims[(i + 1) % 3] * dims[(i + 2) % 3]
        for end in (0, dims[i]):
            mask = np.all(abs(faces[:, :, i] - end) < 1e-5, axis=1)
            if expected <= 0 or abs(areas[mask].sum() - expected) > 0.0005 * expected:
                raise ValueError("Se requiere un prisma rectangular macizo, sin huecos ni recortes")
            seen |= mask
    if not seen.all():
        raise ValueError("Hay caras interiores o inclinadas")
    return [round(float(v), 6) for v in dims]


def prism_dimensions(evaluated, scale, *, keep_local_xy=False):
    import numpy as np

    matrix = np.array(evaluated.matrix_world)[:3, :3]
    sizes = np.linalg.norm(matrix, axis=0)
    if not np.isfinite(sizes).all() or min(sizes) <= 1e-12:
        raise ValueError("Revisa la escala del anfitrión")
    axes = matrix / sizes
    if np.max(abs(axes.T @ axes - np.eye(3))) > 1e-5:
        raise ValueError("Transformación con sesgo. Comprueba los ejes del anfitrión y su padre.")
    # Maintain the member calculator's historical X/Y convention on upright
    # objects. All other orientations are measured from the evaluated faces.
    if keep_local_xy and np.linalg.norm(axes[:2, 2]) < 1e-7:
        matrix = np.diag(sizes)
    return _rectangular(evaluated.data, matrix * scale)


def dimensions(obj, kind, scene):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    x, y, z = prism_dimensions(evaluated, scene.unit_settings.scale_length, keep_local_xy=True)
    if obj.lumora_member.swap:
        x, y = y, x
    if kind == "IfcColumn":
        return [x, y, z]
    if kind == "IfcFooting":
        return [x, z, y]
    if kind == "IfcBeam":
        return [min(x, y), z, max(x, y)]
    return [
        max(x, y) if not obj.lumora_member.swap else min(x, y),
        z,
        min(x, y) if not obj.lumora_member.swap else max(x, y),
    ]


def member_data(obj, scene):
    kind = bim.current(obj)[0]
    if kind not in rc.KINDS:
        raise ValueError("Clasifica la pieza como viga, losa, columna o zapata")
    m = obj.lumora_member
    p = values(m, rc.DEFAULTS)
    if kind in ("IfcColumn", "IfcFooting"):
        p["span"] = 0.0
    else:
        p["wind_n"] = p["eq_n"] = 0.0
    if kind == "IfcSlab":
        p["tributary"] = 1.0
    dims = dimensions(obj, kind, scene)
    data = dict(kind=kind, dimensions=dims, inputs=p, usage=m.usage)
    if m.usage in nec.USES:
        data["enteredLive"] = p["live"]
        p["live"] = max(p["live"], nec.USES[m.usage][1])
    if kind == "IfcColumn" and m.share > 0:
        seismic = latest_site(scene)
        if not seismic:
            raise ValueError("Actualiza primero el sismo del edificio")
        shares = sum(
            other.lumora_member.share
            for other in scene.objects
            if other.type == "MESH"
            and other.lumora_member.share
            and other.lumora_member.direction == m.direction
            and other.lumora_member.floor == m.floor
            and bim.current(other)[0] == "IfcColumn"
        )
        if shares > 100.0001:
            raise ValueError("El reparto supera el 100 % en este piso y dirección")
        rows = seismic["directions"][m.direction]["rows"]
        if m.floor > len(rows):
            raise ValueError("Piso fuera del edificio")
        row = rows[m.floor - 1]
        shear = row["shear"] * m.share / 100
        p["eq_v"] = shear
        p["eq_m"] = shear * dims[2] / 2
        data["link"] = dict(
            floor=m.floor, direction=m.direction, share=m.share, shear=row["shear"], site=site_data(scene)
        )
    return data


def latest(obj, scene):
    if RESULT not in obj:
        return None
    try:
        record = json.loads(obj[RESULT])
        if record["input"] == member_data(obj, scene):
            return record["output"]
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def properties(obj):
    """Transmit current summaries only. The original model and armature are never resized."""
    if RESULT not in obj:
        return {PREFIX + "Status": "STALE"} if PREFIX + "Status" in bim.properties(obj) else {}
    result = latest(obj, bpy.context.scene)
    if not result:
        return {PREFIX + "Status": "STALE"}
    cur = result["current"]
    short = dict(
        Status="REVIEW" if cur["issues"] else "PRELIMINARY",
        Basis=nec.BASIS,
        Kind=result["kind"],
        PuKN=cur["Pu"],
        MuKNm=cur["Mu"],
        VuKN=cur["Vu"],
        PuCase=cur["PuCase"],
        MuCase=cur["MuCase"],
        VuCase=cur["VuCase"],
        FcMPa=result["parameters"]["fc"],
        FyMPa=rc.FY,
        Scope=result["scope"],
    )
    if result["warnings"] or cur["issues"]:
        short["Review"] = " · ".join(cur["issues"] + result["warnings"])
    if result["proposal"]:
        short["SuggestedMm"] = size_text(result["proposal"], result["kind"])
    if cur.get("bottom"):
        short["Bottom"] = cur["bottom"]["layout"]
    if cur.get("provided"):
        short["AsMm2"] = cur["provided"]
    if cur.get("service"):
        short["ServiceKPa"] = cur["service"]
        for axis in ("x", "y"):
            short["Mu" + axis.upper() + "KNmM"] = cur[axis]["Mu"]
            short["Vu" + axis.upper() + "KNM"] = cur[axis]["Vu"]
        if "punch" in cur:
            short.update(PunchKN=cur["punch"], PhiPunchKN=cur["phiPunch"])
    return {PREFIX + k: v for k, v in short.items()}


def size_text(row, kind):
    b, h, l = row["dimensions"]
    dims = {"IfcBeam": [b, h], "IfcColumn": [b, h], "IfcSlab": [h], "IfcFooting": [b, l, h]}[kind]
    return " × ".join(f"{x * 1000:.0f}" for x in dims) + " mm"


class LUMORA_OT_floor_edit(bpy.types.Operator):
    bl_idname = "lumora.struct_floor"
    bl_label = "Añadir nivel estructural"
    bl_description = "Agrega un nivel al esquema del edificio para definir su altura y cargas"
    bl_options = {"UNDO"}
    remove: bpy.props.IntProperty(default=-1, options={"SKIP_SAVE"})

    def execute(self, ctx):
        levels = ctx.scene.lumora_site.floors
        if 0 <= self.remove < len(levels):
            levels.remove(self.remove)
        elif self.remove < 0 and len(levels) < 100:
            last = levels[-1].height if levels else 0.0
            levels.add().height = last + 3.0
        else:
            return {"CANCELLED"}
        return {"FINISHED"}


class LUMORA_OT_seismic(bpy.types.Operator):
    bl_idname = "lumora.struct_seismic"
    bl_label = "Calcular sismo X/Y"
    bl_description = "Revisa ubicación, suelo, niveles y sistema resistente antes de evaluar las dos direcciones"
    bl_options = {"UNDO"}

    def execute(self, ctx):
        try:
            data = site_data(ctx.scene)
            result = nec.seismic(**data)
            ctx.scene[GLOBAL] = encode(dict(input=data, output=result))
            self.report(
                {"INFO"},
                "Cortante basal · "
                + " / ".join(f"{d['base']:.1f} kN" for d in result["directions"].values()),
            )
            return {"FINISHED"}
        except ValueError as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}


class LUMORA_OT_member_calc(bpy.types.Operator):
    bl_idname = "lumora.struct_member"
    bl_label = "Calcular y predimensionar"
    bl_description = "Calcula la pieza activa con las dimensiones, cargas y materiales especificados"
    bl_options = {"UNDO"}
    batch: BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, ctx):
        try:
            obj = None
            objects = ctx.selected_objects if self.batch else [ctx.active_object]
            if not objects or len(objects) > 200:
                raise ValueError("Selecciona de 1 a 200 piezas")
            pending = []
            for obj in objects:
                if not obj or obj.type != "MESH" or obj.library or ctx.mode != "OBJECT":
                    raise ValueError("Selecciona mallas editables en modo Objeto")
                data = member_data(obj, ctx.scene)
                result = rc.design(data["kind"], data["dimensions"], data["inputs"])
                if data["usage"] in nec.USES:
                    name, minimum, point = nec.USES[data["usage"]]
                    result["usage"] = dict(name=name, minimum=minimum, concentrated=point)
                    if point:
                        result["warnings"].append(
                            f"Verificar carga concentrada de {point:g} kN por separado"
                        )
                    if data["usage"] in ("LIGHT", "HEAVY"):
                        result["warnings"].append("Bodega · comprobar la mayor carga prevista")
                if "link" in data:
                    result["warnings"].append("Reparto estático manual · columna biempotrada, M = Vh/2")
                pending.append((obj, encode(dict(input=data, output=result))))
            for obj, record in pending:
                obj[RESULT] = record
            self.report({"INFO"}, f"{len(pending)} piezas calculadas · revisa hipótesis y alertas")
            return {"FINISHED"}
        except ValueError as e:
            self.report(
                {"WARNING"},
                f"{obj.name if obj else 'Selección'} · {e}" if objects and len(objects) <= 200 else str(e),
            )
            return {"CANCELLED"}


def hints(obj):
    return {k: obj["CAD.Struct." + k] for k in CAD_FIELDS.values() if "CAD.Struct." + k in obj}


class LUMORA_OT_cad_loads(bpy.types.Operator):
    bl_idname = "lumora.struct_tags"
    bl_label = "Tomar valores de AutoCAD"
    bl_description = "Revisa los valores detectados en la pieza procedente de AutoCAD antes de incorporarlos al cálculo"
    bl_options = {"UNDO"}

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_props_dialog(self, width=390)

    def draw(self, ctx):
        for k, v in hints(ctx.active_object).items():
            self.layout.label(text=f"{NAMES[k]} · {v:g}")
        self.layout.label(text="Sustituye solo estos datos. Comprueba las unidades.")

    def execute(self, ctx):
        data = hints(ctx.active_object)
        if not data:
            return {"CANCELLED"}
        for k, v in data.items():
            setattr(ctx.active_object.lumora_member, k, v)
        return {"FINISHED"}


def report_data(scene, objects):
    results = []
    if GLOBAL in scene and not latest_site(scene):
        raise ValueError("Recalcula el sismo antes de exportar")
    for obj in objects:
        if RESULT not in obj:
            continue
        if not latest(obj, scene):
            raise ValueError("Recalcula " + obj.name)
        results.append(dict(name=obj.name, **json.loads(obj[RESULT])))
    if not results and GLOBAL not in scene:
        raise ValueError("Sin resultados para exportar")
    return dict(
        basis=nec.BASIS,
        scope="Predimensionamiento · revisión estructural y geotécnica pendiente",
        units="kN, kN·m, m, kPa, MPa, mm y mm²",
        building=json.loads(scene.get(GLOBAL, "null")),
        members=results,
    )


class LUMORA_OT_struct_report(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.struct_report"
    bl_label = "Guardar memoria de cálculo"
    bl_description = "Exporta el cálculo de la pieza con sus hipótesis y resultados para revisión"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            data = report_data(ctx.scene, ctx.scene.objects)
            Path(self.filepath).write_text(
                json.dumps(data, allow_nan=False, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return {"FINISHED"}
        except (ValueError, OSError) as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}


class LUMORA_OT_struct_html(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.struct_html"
    bl_label = "Guardar memoria visual"
    bl_description = "Genera una memoria visual del cálculo para consultarla en el navegador"
    filename_ext = ".html"
    filter_glob: StringProperty(default="*.html", options={"HIDDEN"})

    def execute(self, ctx):
        from . import structural_report

        try:
            data = report_data(ctx.scene, ctx.scene.objects)
            Path(self.filepath).write_text(structural_report.render(data), encoding="utf-8")
            return {"FINISHED"}
        except (ValueError, OSError) as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}


def _line(ui, message, icon="NONE"):
    import textwrap

    for line in textwrap.wrap(message, max(22, int(bpy.context.region.width / 8) - 6)):
        ui.label(text=line, icon=icon)
        icon = "NONE"


def site_fields(ui, s):
    for k in ("zone", "soil", "region", "importance"):
        ui.prop(s, k)
    row = ui.row(align=True)
    for k in ("plan", "elevation"):
        row.prop(s, k)
    for a in ("x", "y"):
        ui.prop(s, "system" + a)
        ui.prop(s, "r" + a)
    ui.prop(s, "irregular")
    ui.prop(s, "specific")
    if s.specific or float(s.importance) > 1 or s.sax or s.say:
        ui.prop(s, "sax")
        ui.prop(s, "say")
    _line(
        ui,
        "Suelo F fuera de alcance. Verifica microzonificación, ocupación y estudio para ciudades de más de 100 000 habitantes.",
        "INFO",
    )


def _building(ui, scene):
    s = scene.lumora_site
    site_fields(ui, s)
    _line(ui, "Pesos totales de piso. Rigideces laterales de entrepiso en kN/m, 0 si se desconocen.")
    for i, f in enumerate(s.floors):
        box = ui.box()
        row = box.row()
        row.label(text=f"Piso {i + 1}")
        row.operator("lumora.struct_floor", text="", icon="X").remove = i
        box.prop(f, "height")
        for k in ("dead", "live", "storage"):
            box.prop(f, k)
        row = box.row(align=True)
        row.prop(f, "kx")
        row.prop(f, "ky")
    ui.operator("lumora.struct_floor", icon="ADD")
    ui.operator("lumora.struct_seismic", icon="DRIVER_DISTANCE")
    result = latest_site(scene)
    if not result:
        if GLOBAL in scene:
            ui.label(text="Sismo desactualizado", icon="ERROR")
        return
    ui.label(text=f"Peso sísmico · {result['weight']:.2f} kN")
    for axis, d in result["directions"].items():
        box = ui.box()
        box.label(text=f"{axis.upper()} · Cortante basal {d['base']:.2f} kN")
        box.label(text=f"T {d['period']:.3f} s · Sa {d['usedSa']:.3f} g")
        box.label(text=f"Momento basal {d['overturning']:.1f} kN·m")
        modal = d.get("modal")
        if modal:
            box.label(text=f"Modal CQC · V {modal['base']:.2f} kN")
            box.label(text=f"{len(modal['modes'])} modos · masa {modal['participation'] * 100:.1f} %")
            box.label(text=f"T₁ {modal['modes'][0]['period']:.3f} s · ajuste ×{modal['adjustment']:.3f}")
        for i, r in enumerate(d["rows"]):
            box.label(text=f"{i + 1} · F {r['force']:.2f} · V {r['shear']:.2f} kN")
            if "drift" in r:
                box.label(text=f"Deriva inelástica · {100 * r['drift']:.3f} %")
            if modal:
                box.label(text=f"Modal · V {modal['shears'][i]:.1f} kN · {modal['drifts'][i] * 100:.3f} %")
    for warning in result["warnings"]:
        _line(ui, warning, "ERROR")
    _line(ui, result["scope"])


def _section(ui, r, kind, bar):
    ui.label(text=size_text(r, kind))
    if kind in ("IfcBeam", "IfcSlab"):
        ui.label(text=f"Luz {r['span']:.2f} m · d {r['d']:.0f} mm")
        for k, label in (("bottom", "Inferior"), ("top", "Superior")):
            if k in r:
                ui.label(text=f"{label} · {r[k]['layout']}")
        if "transverseMin" in r:
            ui.label(text=f"Transversal mín. {r['transverseMin']:.0f} mm²/m")
    elif kind == "IfcColumn" and "bars" in r:
        ui.label(text=f"{r['bars']} Ø{bar:g} · ρ {100 * r['ratio']:.2f} %")
        ui.label(text=f"φPn máx. {r['phiPn']:.1f} kN")
        ui.label(text=f"Esbeltez {r['slenderness']:.1f}")
    elif kind == "IfcFooting" and "service" in r:
        ui.label(text=f"Presión de servicio {r['service']:.1f} kPa")
        if "punch" in r:
            ui.label(text=f"Vpunz {r['punch']:.1f} / {r['phiPunch']:.1f} kN")
        for a in ("x", "y"):
            ui.label(text=f"{a.upper()} · Mu {r[a]['Mu']:.1f} kN·m/m · Vu {r[a]['Vu']:.1f} kN/m")
            if steel := r[a]["steel"]:
                ui.label(text=f"{a.upper()} · {steel['layout']}")
    if r.get("ties"):
        ui.label(text=f"Estribos por corte · paso {r['ties']['spacing']} mm")


def _member(ui, ctx):
    obj = ctx.active_object
    kind = bim.current(obj)[0] if obj and obj.type == "MESH" else None
    if kind not in rc.KINDS:
        _line(
            ui,
            "Selecciona una viga, columna, losa o zapata. En Datos BIM puedes asignar la clase IFC.",
            "INFO",
        )
        return
    m = obj.lumora_member
    ui.label(text=rc.KINDS[kind] + " · " + obj.name, icon="MESH_DATA")
    axial = kind in ("IfcColumn", "IfcFooting")
    if kind in ("IfcSlab", "IfcColumn"):
        ui.prop(m, "swap", text="Luz larga" if kind == "IfcSlab" else "Intercambiar b y h")
    try:
        ui.label(text=size_text({"dimensions": dimensions(obj, kind, ctx.scene)}, kind))
    except ValueError as e:
        _line(ui, str(e), "ERROR")
        return
    if hints(obj):
        ui.operator("lumora.struct_tags")
    box = ui.box()
    box.label(text="Material · fy 420 MPa")
    for k in ("fc", "density", "cover", "bar"):
        box.prop(m, k)
    if kind in ("IfcBeam", "IfcColumn"):
        box.prop(m, "tie")
    if not axial:
        box.prop(m, "span")
    if kind == "IfcColumn":
        box.prop(m, "ratio")
        box.prop(m, "effective")
    if kind == "IfcFooting":
        _line(box, "Zapata interior centrada. Recubrimiento ≥75 mm. Usa el estudio geotécnico.")
        for k in ("support_x", "support_y", "allowable", "overburden"):
            box.prop(m, k)
    box = ui.box()
    box.label(text="Cargas · peso propio automático")
    if kind != "IfcSlab":
        box.prop(m, "tributary", text="Área tributaria · m²" if axial else "Ancho tributario · m")
    box.prop(m, "usage")
    for k in ("dead", "live", "roof", "hail", "rain"):
        box.prop(m, k)
    if m.usage in nec.USES:
        _line(
            box,
            f"Tabla 9 · se usa la mayor de L ingresada y mínima, {max(m.live, nec.USES[m.usage][1]):g} kN/m².",
        )
    box.prop(m, "fixed", text="D adicional · kN" if axial else "D lineal · kN/m")
    box = ui.box()
    _line(box, "Efectos locales W y E por separado. Se evalúan ambos signos.")
    if axial:
        box.prop(m, "wind_n")
        box.prop(m, "eq_n")
    if kind == "IfcColumn":
        box.prop(m, "share")
        if m.share:
            box.prop(m, "direction")
            box.prop(m, "floor")
            _line(box, "Reparto manual de V estático de piso. Se adopta M = Vh/2 por extremo.")
    if kind != "IfcFooting" or any((m.eq_m, m.eq_v, m.wind_m, m.wind_v)):
        if kind == "IfcFooting":
            _line(box, "Zapata solo axial. Revisa los momentos y cortantes heredados.", "ERROR")
        for k in ("wind_m", "wind_v"):
            box.prop(m, k)
        if kind != "IfcColumn" or not m.share:
            for k in ("eq_m", "eq_v"):
                box.prop(m, k)
    ui.operator("lumora.struct_member", icon="CHECKMARK")
    if len(ctx.selected_objects) > 1:
        ui.operator("lumora.struct_member", text="Calcular selección con datos propios").batch = True
    output = latest(obj, ctx.scene)
    if not output:
        if RESULT in obj or PREFIX + "Status" in bim.properties(obj):
            ui.label(text="Pieza desactualizada", icon="ERROR")
        return
    r = output["current"]
    box = ui.box()
    box.label(text="Sección actual · predimensionamiento")
    _section(box, r, kind, m.bar)
    for key, unit in (("Pu", "kN"), ("Mu", "kN·m"), ("Vu", "kN")):
        if r[key]:
            box.label(text=f"{key} {r[key]:.2f} {unit} · Comb. {r[key + 'Case']}")
    for warning in r["issues"] + output["warnings"]:
        _line(box, warning, "ERROR")
    if output["proposal"]:
        box = ui.box()
        box.label(text="Alternativa · sin cambiar la malla")
        _section(box, output["proposal"], kind, m.bar)
    elif r["issues"]:
        _line(box, "Sin alternativa dentro de la serie ensayada")
    _line(ui, output["scope"], "INFO")


class LUMORA_PT_structures(bpy.types.Panel):
    bl_label = "Estructuras · NEC, ACI y AISC"
    bl_idname = "LUMORA_PT_structures"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Lumora"
    bl_parent_id = "LUMORA_PT_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        layout = self.layout
        layout.label(text="NEC 2015 · ACI 318S-14 · AISC 360-10/16")
        _line(layout, "Estudio preliminar. Requiere revisión profesional.", "INFO")
        nav = layout.column(align=True)
        row = nav.row(align=True)
        for section in ("ELEMENT", "BUILDING", "FRAME"):
            row.prop_enum(ctx.scene, "lumora_struct_view", section)
        nav.prop_enum(ctx.scene, "lumora_struct_view", "REBAR", icon="MOD_WIREFRAME")
        nav.prop_enum(ctx.scene, "lumora_struct_view", "STEEL", icon="MOD_BUILD")
        launch = layout.row()
        launch.scale_y = 1.25
        launch.operator("lumora.rebar_start", icon="OUTLINER_OB_CURVE")
        if ctx.scene.lumora_struct_view == "REBAR":
            rebar_panel.draw(layout, ctx)
            return
        if ctx.scene.lumora_struct_view == "STEEL":
            rebar_panel.draw_metal(layout, ctx)
            return
        if ctx.scene.lumora_struct_view == "FRAME":
            frame_panel.draw(layout, ctx)
            return
        if ctx.scene.lumora_struct_view == "BUILDING":
            _building(layout, ctx.scene)
        else:
            _member(layout, ctx)
        layout.operator("lumora.struct_html", text="Memoria visual · HTML", icon="FILE_TEXT")
        layout.operator("lumora.struct_report", text="Datos completos · JSON", icon="EXPORT")


CLASSES = (
    *frame_panel.CLASSES,
    *rebar_panel.CLASSES,
    LumoraFloor,
    LumoraSite,
    LumoraMember,
    LUMORA_OT_floor_edit,
    LUMORA_OT_seismic,
    LUMORA_OT_member_calc,
    LUMORA_OT_cad_loads,
    LUMORA_OT_struct_report,
    LUMORA_OT_struct_html,
    LUMORA_PT_structures,
    *municipal_panel.CLASSES,
)


def install(enabled):
    frame_panel.install(enabled)
    rebar_panel.install(enabled)
    municipal_panel.install(enabled)
    if enabled:
        bpy.types.Scene.lumora_site = PointerProperty(type=LumoraSite)
        bpy.types.Scene.lumora_struct_view = EnumProperty(
            items=[
                ("ELEMENT", "Pieza", "Revisar geometría, materiales y cargas de un elemento"),
                ("BUILDING", "Edificio", "Configurar el análisis del edificio y sus niveles"),
                ("FRAME", "Pórtico", "Reconocer conexiones, apoyos y cargas del pórtico"),
                ("STEEL", "Estructuras metálicas", "Perfiles, uniones y pórticos de acero"),
                ("REBAR", "Hormigón armado", "Barras, estribos, mallas y verificación del armado"),
            ]
        )
        bpy.types.Object.lumora_member = PointerProperty(type=LumoraMember)
    else:
        del bpy.types.Scene.lumora_site, bpy.types.Scene.lumora_struct_view, bpy.types.Object.lumora_member
