"""Blender adapter. Never substitute a rectangular concrete member for an I section."""

import json
from pathlib import Path
import bpy
from bpy_extras.io_utils import ExportHelper
from mathutils import Vector
from . import metal_frame as frame, metal_report as report
from .frame_exchange import encode
from .frame_geometry import identity
from .metal_scene import Kit, X, Z

KEY = "_lumora_steel_frame"
DIM = ("Canto_mm", "Ancho_mm", "Alma_mm", "Ala_mm")
ERRORS = (ValueError, RuntimeError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError)


def field(label, name, lo=0.0, hi=10000.0, precision=2):
    return bpy.props.FloatProperty(
        name=label, default=frame.DEFAULTS[name], min=lo, max=hi, precision=precision
    )


class MetalOptions(bpy.types.PropertyGroup):
    expanded: bpy.props.BoolProperty()
    showLoads: bpy.props.BoolProperty(name="Cargas y apoyos")
    showDetail: bpy.props.BoolProperty(name="Unión y estabilidad")
    span: bpy.props.FloatProperty(name="Luz (m)", min=1, max=30, default=6)
    story: bpy.props.FloatProperty(name="Altura (m)", min=1, max=12, default=3)
    grade: bpy.props.EnumProperty(
        items=[("A36", "A36 · Fy 248 MPa", ""), ("A572-50", "A572 Gr. 50 · Fy 345 MPa", "")],
        default="A572-50",
    )
    dead: field("D adicional (kN/m)", "dead")
    live: field("L (kN/m)", "live")
    roof: field("Lr (kN/m)", "roof")
    hail: field("Granizo (kN/m)", "hail")
    rain: field("Lluvia (kN/m)", "rain")
    wind: field("W total (kN)", "wind")
    autoQuake: bpy.props.BoolProperty(name="Sismo estático NEC-SE-DS")
    storage: bpy.props.BoolProperty(name="Bodega · incluir 25 % de L")
    quake: field("E total (kN)", "quake")
    kx: field("K mayor", "kx", 0.5, 5)
    ky: field("K menor", "ky", 0.5, 5)
    lb: field("Lb (m) · 0 = tramo", "lb", 0, 100)
    autoSeam: bpy.props.BoolProperty(name="Dimensionar filete alma–ala", default=True)
    seam: field("Filete alma–ala (mm)", "seam", 3, 24)
    deflection: bpy.props.IntProperty(name="Límite D+L · L /", min=100, max=1000, default=300)
    station: field("Corte x/L", "station", 0, 1, 3)
    prying: field("Factor de palanca", "prying", 1, 4)
    diameter: bpy.props.EnumProperty(
        items=[(str(d), f"M{d}", "") for d in frame.joint.HOLE], default="24", name="Perno A325M"
    )
    rows: bpy.props.EnumProperty(
        items=[(str(n), f"{n} filas · {2 * n} pernos", "") for n in (4, 6, 8)], default="4", name="Grupo"
    )
    plate: bpy.props.IntProperty(name="Placa (mm)", min=8, max=64, default=25)
    weld: bpy.props.IntProperty(name="Filete de extremo (mm)", min=3, max=24, default=8)


def options(scene):
    props = scene.lumora_metal
    values = {}
    for key, default in frame.DEFAULTS.items():
        value = getattr(props, key)
        values[key] = round(value, 5) if type(default) == float else type(default)(value)
    if props.autoQuake:
        from .structural_panel import site_data

        values.update(site=site_data(scene)["site"], storage=props.storage, quake=0.0)
    return values


def coordinates(section, L):
    d, b, w, t = section
    poly = [
        (-b / 2, -d / 2),
        (b / 2, -d / 2),
        (b / 2, -d / 2 + t),
        (w / 2, -d / 2 + t),
        (w / 2, d / 2 - t),
        (b / 2, d / 2 - t),
    ]
    return [(x, y, z) for x in (-L / 2, L / 2) for y, z in poly + [(-y, -z) for y, z in poly]]


def inspect_bar(scene, obj):
    if (
        not obj
        or obj.type != "MESH"
        or any(k not in obj for k in DIM)
        or obj.get("ifc_class") not in ("IfcColumn", "IfcBeam")
    ):
        raise ValueError("Selecciona únicamente vigas y columnas I de Lumora")
    if (
        obj.animation_data
        or obj.parent
        or obj.constraints
        or obj.data.shape_keys
        or any(m.type not in ("BEVEL", "WEIGHTED_NORMAL") for m in obj.modifiers)
    ):
        raise ValueError(obj.name + " · Usa perfiles rectos sin animación, vínculos ni deformación")
    if any(
        m.type == "BEVEL" and m.width * scene.unit_settings.scale_length > 0.00201 for m in obj.modifiers
    ):
        raise ValueError(obj.name + " · Revisa el bisel del perfil")
    # For these unparented, unconstrained static profiles the basis already
    # is the world transform. Inactive scenes can have an unevaluated
    # matrix_world immediately after loading a multi-scene .blend.
    world = obj.matrix_basis
    axes = world.to_3x3()
    if any(
        abs(v - (i == j)) > 1e-5
        for i, col in enumerate((axes.transposed() @ axes).col)
        for j, v in enumerate(col)
    ):
        raise ValueError("Sección escalada. Inserta el perfil con sus dimensiones nominales.")
    section = [float(obj[k]) for k in DIM]
    length = float(obj["Longitud_mm"])
    scale = scene.unit_settings.scale_length * 1000
    if (
        len(obj.data.polygons) != 14
        or len(obj.data.vertices) != 24
        or any(
            (vertex.co * scale - Vector(pt)).length > 0.06
            for vertex, pt in zip(obj.data.vertices, coordinates(section, length))
        )
    ):
        raise ValueError(obj.name + " · La malla no coincide con el perfil I nominal")
    direction = axes @ X
    column = obj.get("ifc_class") == "IfcColumn"
    if (column and abs(direction.z) < 0.999999) or (not column and abs(direction.z) > 1e-5):
        raise ValueError("Confirma la orientación y clase de los perfiles")
    pts = [world.translation * scale + s * direction * length / 2 for s in (-1, 1)]
    return dict(
        name=obj.name,
        kind="COLUMN" if column else "BEAM",
        points=pts,
        section=section,
        normal=axes @ Vector((0, 1, 0)),
    )


def read(scene, names):
    if not 1 <= len(names) <= 80:
        raise ValueError("Selecciona las vigas y columnas del pórtico")
    rows = [inspect_bar(scene, scene.objects.get(n)) for n in names]
    beam = next((r for r in rows if r["kind"] == "BEAM"), None)
    if not beam:
        raise ValueError("Incluye la viga o las vigas del pórtico")
    origin = beam["points"][0]
    x = (beam["points"][1] - origin).normalized()
    y = Z.cross(x)
    for row in rows:
        pts = row.pop("points")
        if abs(row.pop("normal").dot(y)) < 0.999999 or any(abs((p - origin).dot(y)) > 0.1 for p in pts):
            raise ValueError("Selecciona un pórtico coplanario con las almas en el plano de análisis")
        row["a"], row["b"] = sorted([[round(p.dot(x), 1), round(p.z, 1)] for p in pts])
    return rows


def source(scene, names, host):
    return identity("metal/1", encode(read(scene, names)), host, encode(options(scene)))


def save(scene, names, host, result, preview):
    scene[KEY] = encode(
        dict(names=names, host=host, source=source(scene, names, host), result=result, preview=preview)
    )


def current(scene):
    state = json.loads(scene.get(KEY, "{}"))
    if not state or state["source"] != source(scene, state["names"], state["host"]):
        raise ValueError("Geometría o ajustes modificados. Recalcula la estructura de acero.")
    return state


def verified(scene):
    state = current(scene)
    if state["preview"]:
        raise ValueError("Aplica o cancela la propuesta antes de exportar")
    return frame.calculate(read(scene, state["names"]), options(scene), state["host"])


def resize(scene, obj, section):
    if (
        obj.library
        or obj.override_library
        or obj.data.library
        or len(obj.users_scene) != 1
        or obj.get("ifc_definition_id")
    ):
        raise ValueError(obj.name + " · Perfil compartido o vinculado")
    obj.data = obj.data.copy()
    for vertex, position in zip(obj.data.vertices, coordinates(section, obj["Longitud_mm"])):
        vertex.co = Vector(position) / (1000 * scene.unit_settings.scale_length)
    obj.data.update()
    for k, v in zip(DIM, section):
        obj[k] = float(v)


def apply(ctx, state):
    scene = ctx.scene
    names, host = state["names"], state["host"]
    if not state["preview"]:
        raise ValueError("Primero dimensiona el pórtico")
    if (
        sorted(obj.name for obj in ctx.selected_objects) != names
        or not ctx.active_object
        or ctx.active_object.name != host
    ):
        raise ValueError("Vuelve a seleccionar los perfiles y a activar el del empalme antes de aplicar")
    before = read(scene, names)
    proposal = frame.calculate(before, options(scene), host, True)
    if proposal["outside"] or encode(proposal) != encode(state["result"]):
        raise ValueError("Revisa los perfiles y la unión antes de aplicar")
    originals = {}
    fields = ("diameter", "rows", "plate", "weld")
    settings = scene.lumora_metal
    old = {k: getattr(settings, k) for k in fields}
    try:
        for item in proposal["members"]:
            obj = scene.objects[item["name"]]
            originals[obj] = (obj.data, [obj[k] for k in DIM])
            resize(scene, obj, item["section"])
        for k in fields:
            setattr(settings, k, type(old[k])(proposal["options"][k]))
        ctx.view_layer.update()
        final = frame.calculate(read(scene, names), options(scene), host)
        if final["outside"] or any(
            json.loads(encode(final[k])) != json.loads(encode(proposal[k]))
            for k in ("members", "connection", "system")
        ):
            raise ValueError("El cálculo cambió al modificar las mallas. Se revierte la operación.")
        save(scene, names, host, final, False)
    except Exception:
        for obj, (mesh, section) in originals.items():
            if obj.data != mesh:
                changed = obj.data
                obj.data = mesh
                if not changed.users:
                    bpy.data.meshes.remove(changed)
                for k, v in zip(DIM, section):
                    obj[k] = v
        for k, v in old.items():
            setattr(settings, k, v)
        ctx.view_layer.update()
        raise


def example(ctx):
    scene = ctx.scene
    settings = scene.lumora_metal
    w, h = settings.span, settings.story
    kit = Kit(scene, scene.cursor.location)
    col = []
    for x in (0, w):
        col.append(kit.profile((x, 0, 0), (x, 0, h), 0.34, 0.18, 0.016, 0.010, kit.dark, "IfcColumn"))
    beam = kit.profile((0, 0, h), (w, 0, h), 0.42, 0.22, 0.018, 0.012, kit.paint)
    ctx.view_layer.update()
    for ob in ctx.selected_objects:
        ob.select_set(False)
    for ob in [beam, *col]:
        ob.select_set(True)
    ctx.view_layer.objects.active = beam


def studio(ctx, state):
    from .metal_finish import studio as build
    from .metal_panel import camera

    r = state["result"]
    m = next(m for m in r["members"] if m["name"] == r["host"])
    scene = bpy.data.scenes.new("Lumora · Detalle de acero")
    before = ctx.scene
    try:
        scene.unit_settings.system = "METRIC"
        build(scene, m["section"], r["connection"]["pattern"], m["cap"]["seam"])
        scene["lumora_detail"] = report.summary(r)["revision"][:12]
        scene.lumora_struct_view = "STEEL"
        scene.lumora_steel.metal_open = True
        ctx.window.scene = scene
        camera(ctx, 1)
    except Exception:
        ctx.window.scene = before
        bpy.data.scenes.remove(scene)
        raise


class LUMORA_OT_metal_frame(bpy.types.Operator):
    bl_idname = "lumora.metal_frame"
    bl_label = "Prediseño de acero estructural"
    bl_description = "Selecciona vigas y columnas de perfil I y revisa sus cargas, apoyos y estabilidad"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(k, k, "") for k in ("EXAMPLE", "CALCULATE", "SIZE", "APPLY", "DETAIL", "CLEAR")],
        options={"SKIP_SAVE"},
    )

    def execute(self, ctx):
        try:
            scene = ctx.scene
            if ctx.mode != "OBJECT":
                raise ValueError("Vuelve al modo Objeto")
            if self.action == "EXAMPLE":
                example(ctx)
            elif self.action == "CLEAR":
                scene.pop(KEY, None)
            elif self.action == "DETAIL":
                studio(ctx, current(scene))
            elif self.action == "APPLY":
                apply(ctx, current(scene))
            else:
                names = sorted(obj.name for obj in ctx.selected_objects)
                if not ctx.active_object or ctx.active_object.name not in names:
                    raise ValueError("Activa el perfil del empalme dentro de la selección")
                host = ctx.active_object.name
                preview = self.action == "SIZE"
                result = frame.calculate(read(scene, names), options(scene), host, preview)
                save(scene, names, host, result, preview)
                self.report(
                    {"INFO"},
                    f"{len(names)} perfiles · {result['kg']:.1f} kg · {result['outside']} fuera de rango",
                )
            return {"FINISHED"}
        except ERRORS as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}


class LUMORA_OT_metal_pdf(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.metal_pdf"
    bl_label = "Memoria de acero"
    bl_description = "Guarda la memoria de resultados del prediseño de perfiles de acero"
    filename_ext = ".pdf"
    filter_glob: bpy.props.StringProperty(default="*.pdf", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            Path(self.filepath).write_bytes(report.document(verified(ctx.scene)))
            return {"FINISHED"}
        except ERRORS + (OSError,) as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}


def button(box, action, title, icon="NONE"):
    box.operator("lumora.metal_frame", text=title, icon=icon).action = action


def draw(ui, ctx):
    from .structural_panel import _line

    scene = ctx.scene
    opts = scene.lumora_metal
    box = ui.box()
    box.prop(
        opts,
        "expanded",
        text="Cálculo de acero · NEC / AISC",
        icon="TRIA_DOWN" if opts.expanded else "TRIA_RIGHT",
        emboss=False,
    )
    if not opts.expanded:
        return
    _line(
        box,
        "Selecciona vigas y columnas I de Lumora. Deja activo el perfil donde revisarás el empalme.",
        "INFO",
    )
    row = box.row(align=True)
    row.prop(opts, "span")
    row.prop(opts, "story")
    button(box, "EXAMPLE", "Insertar pórtico de ejemplo", "ADD")
    box.prop(opts, "grade", text="Material")
    box.prop(opts, "showLoads", toggle=True)
    if opts.showLoads:
        _line(
            box,
            "Bases fijas, nudos rígidos y peso propio automático. W y E son resultantes de proyecto. En una sola viga usa cero y apoyos simples.",
            "INFO",
        )
        for k in ("dead", "live", "roof", "hail", "rain", "wind", "deflection", "autoQuake"):
            box.prop(opts, k)
        if opts.autoQuake:
            _line(
                box,
                "El eje X del sitio representa el plano elegido. Solo pórticos regulares de acero sin arriostramiento. Justifica R y las cargas tributarias.",
                "INFO",
            )
            for k in (
                "zone",
                "soil",
                "region",
                "importance",
                "plan",
                "elevation",
                "systemx",
                "rx",
                "specific",
                "sax",
                "irregular",
            ):
                box.prop(scene.lumora_site, k)
            box.prop(opts, "storage")
        else:
            box.prop(opts, "quake")
    box.prop(opts, "showDetail", toggle=True)
    if opts.showDetail:
        for k in ("kx", "ky", "lb", "station", "prying", "diameter", "rows", "plate", "weld", "autoSeam"):
            box.prop(opts, k)
        if not opts.autoSeam:
            box.prop(opts, "seam")
    row = box.row(align=True)
    button(row, "CALCULATE", "Verificar", "DRIVER")
    button(row, "SIZE", "Dimensionar", "MOD_BUILD")
    if KEY not in scene:
        return
    try:
        state = current(scene)
    except ERRORS:
        _line(box, "Estudio desactualizado. Recalcula la selección.", "ERROR")
        button(box, "CLEAR", "Quitar estudio")
        return
    r = state["result"]
    block = box.box()
    block.label(text="Propuesta · revisar" if state["preview"] else "Resultado en el modelo", icon="INFO")
    block.label(text=f"{r['kg']:.1f} kg en perfiles · {r['outside']} fuera de rango")
    eq = r["system"]["seismic"]
    if eq:
        block.label(text=f"T {eq['period']:.3f} s · V basal {eq['base']:.1f} kN")
    original = {v["name"]: v for v in read(scene, state["names"])}
    for m in r["members"]:
        sub = block.box()
        sub.label(text=m["name"] + f" · {m['peak']:.1%}", icon="ERROR" if m["peak"] > 1 else "MESH_DATA")
        if state["preview"]:
            sub.label(text="Actual · " + report.label(original[m["name"]]["section"]))
        sub.label(text=report.label(m["section"]) + f" · {m['cap']['seam']:g} mm")
        _line(sub, m["critical"] + " · " + m["cases"][m["critical"]])
    c = r["connection"]
    p = c["pattern"]
    block.label(text=f"Empalme · {r['host']} · {c['peak']:.1%}")
    block.label(text=f"2 placas {p['height']:g} × {p['width']:g} × {p['thickness']:g}")
    block.label(text=f"{2 * p['rows']} M{p['diameter']} · Filete {p['weld']:g} mm")
    _line(
        block,
        f"A325M · Pretensión mínima {c['capacities']['pretension'] / 1000:.0f} kN por perno · Clase A",
    )
    _line(block, c["critical"] + " · " + c["cases"][c["critical"]])
    button(block, "DETAIL", "Ver unión en otra escena", "CAMERA_DATA")
    if state["preview"]:
        row = block.row()
        accept = row.row()
        accept.enabled = not r["outside"]
        button(accept, "APPLY", "Aplicar y recalcular", "CHECKMARK")
        button(row, "CLEAR", "Descartar")
    else:
        block.operator("lumora.metal_pdf", text="Guardar memoria PDF", icon="FILE_TICK")
    _line(
        box,
        "Prediseño en el plano. Revisa estabilidad, sismo, palanca y detalle de taller. Verifica las cargas de ejemplo.",
        "ERROR",
    )
