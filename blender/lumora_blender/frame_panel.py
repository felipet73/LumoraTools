"""Blender operators for reviewing, solving and exchanging an analytical frame."""

import json
import math
from pathlib import Path

import bpy
import numpy as np
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    BoolVectorProperty,
    FloatVectorProperty,
    PointerProperty,
    StringProperty,
)
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import bim, frame_benchmark, frame_solver, frame_stability, frame_review
from . import frame_geometry as geo

KEY = "_lumora_frame"
FORMAT = "lumora-frame/1"
OVERLAY = None
CACHE = {}
INPUTS = ("density", "fc", "fixed", "usage", *geo.LOADS)
SUPPORTS = [
    ("AUTO", "Por contacto", "Zapatas empotradas por defecto"),
    ("FIXED", "Empotrado", "Restringe seis grados de libertad"),
    ("PIN", "Articulado", "Solo traslaciones"),
    ("FREE", "Sin apoyo", "La unión a otras barras se conserva"),
]


def changed(self, ctx):
    CACHE.pop("valid", None)


def review_limits(ctx):
    o = ctx.scene.lumora_frame
    return dict(zip(("percent", "m", "rad", "kN", "kN·m", "ratio", "s", "mac", "kN/m", "kN·m/m", "pp"), (
        o.diff_percent, o.diff_mm / 1000, o.diff_mrad / 1000, o.diff_force, o.diff_moment, o.diff_ppm / 1e6,
        o.diff_ms / 1000, o.diff_mac, o.diff_line, o.diff_bending, o.diff_pp,
    )))


class FrameOptions(bpy.types.PropertyGroup):
    refine: BoolProperty(name="Refinar vanos, apoyos y esquinas", update=changed,
        description="Recalcula el edificio y espera dos pasos estables antes de predimensionar el armado de cada lámina")
    bearings: BoolProperty(name="Apoyos por superficie y zonas rígidas",update=changed,
        description="Usa las caras de columnas y muros en contacto con losas de lámina. Supone unión monolítica sin deslizamiento ni separación")
    grading: IntProperty(name="Franjas por espesor · 0 sin gradación",min=0,max=12,default=0,update=changed,
        description="Divide el espesor por este valor para fijar el ancho inicial junto a caras, ejes y vanos. Requiere más nudos")
    history_open: BoolProperty(name="Ver pasos del refinamiento")
    refine_percent: FloatProperty(name="Variación relativa · %", default=5, min=0.1, max=10, update=changed)
    refine_steps: IntProperty(name="Pasos máximos", default=20, min=2, max=32, update=changed)
    refine_limit: IntProperty(name="Máximo de nudos", default=24000, min=50, max=50000, update=changed,
        description="Presupuesto de nudos para la resolución dispersa. Reduce este límite en equipos con poca memoria")
    refine_force: FloatProperty(name="N, Q y tracción · kN/m",default=.5,min=.001,max=2,precision=3,update=changed)
    refine_moment: FloatProperty(name="Momentos · kN·m/m",default=.05,min=.001,max=.2,precision=3,update=changed)
    refine_mm: FloatProperty(name="Traslaciones · mm",default=.001,min=.0001,max=.01,precision=4,update=changed)
    solid_divisions: IntProperty(name="Divisiones por espesor", default=7, min=4, max=8,
        description="Empieza con dos y aumenta de una en una. Cada recorte admite hasta 32.000 nudos dentro del límite global")
    solid_margin: FloatProperty(name="Margen en espesores", default=1, min=1, max=3,
        description="Distancia entre la zona y los cortes artificiales. Repite con otro margen para evaluar el contorno")
    solid_sweep: BoolProperty(name="Analizar sensibilidad de cortes",default=True,
        description="Compara tres distancias en las mismas zonas e integra fuerzas en las caras de transmisión")
    solid_coupled: BoolProperty(name="Acoplar láminas y sólidos",default=True,
        description="Resuelve fuerzas, giros y desplazamientos en conjunto. Solo el perímetro exterior sigue al edificio")
    solid_transition: BoolProperty(name="Optimizar apoyos y muros",default=True,
        description="Ensayo elástico local con sección bruta junto al sólido y rigidez de proyecto al exterior. Incluye excentricidad, cortante y dos capas finas")
    solid_joint: BoolProperty(name="Sección losa–viga y tensiones equilibradas",default=True,
        description="Descuenta la porción de viga incluida en la losa y recupera las tracciones desde las fuerzas nodales. Conserva los controles originales")
    solid_volume: BoolProperty(name="Encuentro completo 3D y contraste de borde", default=True,
        description="Amplía el núcleo de hormigón hasta ambas jambas y vigas incidentes. Importa la comparación de OpenSees, ETABS o SAP2000 de la misma revisión para comprobar el borde")
    solid_span: FloatProperty(name="Aumento total · espesores",default=.75,min=.2,max=2,
        description="Se estudian el margen inicial, el intermedio y el final, con un máximo de tres espesores")
    solid_radius: FloatProperty(name="Radio de vanos · mm",default=0,min=0,max=1000,
        description="Radio común en las esquinas entrantes de los vanos. Cero conserva la arista recta. Contrasta el detalle de obra")
    solid_source: StringProperty(name="Plano o detalle de obra",maxlen=150,
        description="Identifica el respaldo del radio común y las superficies. Deja vacío para ensayar una hipótesis")
    solid_force: FloatProperty(name="Tolerancia de caras · kN",default=.5,min=.001,max=2,precision=3,
        description="Umbral absoluto de fuerzas integradas. Se combina con la tolerancia relativa del estudio")
    solid_view: EnumProperty(name="Recorte 3D",options={"SKIP_SAVE"},default="BASE",
        items=[("BASE","Inicial","Primer margen"),("MID","Intermedio","Segundo margen"),
               ("FAR","Final","Tercer margen"),("SHARP","Arista recta","Referencia sin radio en el primer margen")])
    refine_zone: IntProperty(name="Zona del anfitrión", min=1, default=1,options={"SKIP_SAVE"},
        description="Ubica la franja de control en el muro o losa seleccionados")
    preview_steel: BoolProperty(name="Vista previa del armado de lámina", default=False, options={"SKIP_SAVE"},
        description="Malla preliminar del anfitrión activo. No crea barras en el modelo")
    diff_case: IntProperty(name="N.º de combinación", default=1, min=1, options={"SKIP_SAVE"})
    diff_pair: IntProperty(name="Par de motores", default=1, min=1, options={"SKIP_SAVE"})
    diff_kind: EnumProperty(name="Resultado", items=frame_review.KINDS, default="all", options={"SKIP_SAVE"})
    show_limits: BoolProperty(name="Tolerancias de comparación")
    diff_percent: FloatProperty(name="Relativa · %", min=0, max=100, default=1)
    diff_mm: FloatProperty(name="Traslación · mm", min=0, precision=4, default=0.01)
    diff_mrad: FloatProperty(name="Giro · mrad", min=0, precision=4, default=0.01)
    diff_force: FloatProperty(name="Fuerza · kN", min=0, precision=4, default=0.01)
    diff_moment: FloatProperty(name="Momento · kN·m", min=0, precision=4, default=0.01)
    diff_line: FloatProperty(name="Lámina · kN/m", min=0, precision=4, default=0.01)
    diff_bending: FloatProperty(name="Lámina · kN·m/m", min=0, precision=4, default=0.01)
    combination: IntProperty(name="Combinación", default=1, min=1,
        description="Número de orden en la memoria. Usa las flechas para cambiar de combinación")
    diff_mac: FloatProperty(name="MAC mínimo", default=0.90, min=0, max=1, precision=3,
        description="Coincidencia mínima entre formas XY ponderadas por masa. Los modos casi repetidos se revisan aparte")
    diff_ms: FloatProperty(name="Período · ms", min=0, precision=3, default=1)
    diff_pp: FloatProperty(name="Masa modal · puntos porcentuales", default=0.5, min=0, max=100, precision=3,
        description="Diferencia absoluta admisible de masa participante X o Y, sin sumar margen relativo")
    lateral_open: BoolProperty(name="Derivas, modos y espectro NEC")
    lateral_pair: IntProperty(name="Par de motores", default=1, min=1, options={"SKIP_SAVE"})
    lateral_case: IntProperty(name="Grupo de resultados", default=1, min=1, options={"SKIP_SAVE"})
    lateral_page: IntProperty(name="Página", default=1, min=1, options={"SKIP_SAVE"})
    diff_ppm: FloatProperty(name="Deriva · ppm", min=0, default=10)
    tolerance: FloatProperty(update=changed, name="Tolerancia · mm", min=1, max=100, default=10)
    infer: BoolProperty(
        update=changed, name="Empotrar bases sin zapata", description="Solo en la cota mínima"
    )
    earthquake: BoolProperty(update=changed, name="Sismo estático y espectral X/Y")
    modal_target: FloatProperty(name="Objetivo de masa por eje (%)", min=90, max=100, default=90, precision=2,
        update=changed, description="Extrae modos hasta cubrir este porcentaje en ambos ejes. Revisa también los modos significativos")
    spectral_design: BoolProperty(name="Dimensionar con espectro", default=True, update=changed,
        description="Añade CQC espacial con excentricidad, P-Δ y raíz X² + Y² al diseño estático. Desactiva para reproducir el cálculo anterior")
    spectral_method: EnumProperty(name="Combinación de modos", items=[
        ("CQC", "CQC", "Incluye la correlación entre modos"),
        ("SRSS", "SRSS", "Contraste sin correlación modal")], default="CQC")
    spectral_axis: EnumProperty(name="Dirección", items=[("x", "X", ""), ("y", "Y", "")], default="x")
    spectral_floor: IntProperty(name="Piso desde la base", min=1, default=1)
    rigid: BoolProperty(
        update=changed,
        name="Diafragma rígido por cota",
        description="Compatibiliza desplazamientos horizontales en todo el nivel",
    )
    beam: FloatProperty(update=changed, name="I efectiva / Ig · vigas", default=1, min=0.05, max=1)
    column: FloatProperty(update=changed, name="I efectiva / Ig · columnas", default=1, min=0.05, max=1)
    overlay: BoolProperty(name="Ver ejes, nudos y áreas", default=False, options={"SKIP_SAVE"})
    view: EnumProperty(
        name="Desplazamientos nodales",
        items=[
            ("NONE", "Geometría", ""),
            ("D", "Permanente", ""),
            ("Servicio D+L", "Servicio D+L", ""),
            ("EX", "Sismo X", ""),
            ("EY", "Sismo Y", ""),
            ("WX", "Viento X", ""),
            ("WY", "Viento Y", ""),
        ],
        options={"SKIP_SAVE"},
    )
    gain: FloatProperty(name="Ampliación ×", default=50, min=1, max=500, options={"SKIP_SAVE"})


class FramePart(bpy.types.PropertyGroup):
    shear_wall: BoolProperty(
        update=changed,
        name="Muro de corte",
        description="El pórtico usa la referencia bruta. En Hormigón armado → Elementos finitos se consideran vanos pasantes",
    )
    shell: BoolProperty(name="Lámina · flexión y membrana", update=changed,
        description="Malla ortogonal de cuatro nudos con cortante transversal y huecos pasantes. Aplica las cargas directamente a las láminas")
    shell_cover: FloatProperty(name="Recubrimiento libre · mm", min=20, max=150, default=40, update=changed)
    shell_fy: FloatProperty(name="fy · MPa", min=200, max=600, default=420, update=changed)
    shell_min: FloatProperty(name="Cuantía total por eje · %", min=0, max=5, default=0, update=changed,
        description="Cero usa 0,18 % en losas y 0,25 % en muros, repartido entre caras. Mínimo editable 0,10 %")
    shell_pitch: IntProperty(name="Paso máximo · mm", min=75, max=300, default=250, update=changed)
    divisions: IntProperty(name="Divisiones por lado", default=3, min=2, max=8, update=changed,
        description="Usa la misma malla en paños vecinos y compara con otra más fina. Máximo 400 nudos sin refinamiento automático")
    membrane: BoolProperty(name="Membrana Q4 en el plano", update=changed,
        description="Rigidez horizontal del paño entre sus cuatro nudos. Mantiene las cargas tributarias")
    eccentricity: FloatVectorProperty(name="Brazos locales · mm", size=2, min=-5000, max=5000,
        update=changed, description="Desfase del eje analítico respecto a los nudos en y, z locales. Igual en I y J")
    releases: BoolVectorProperty(name="Liberar momentos", size=4, update=changed,
        description="Rótula de flexión en el extremo físico. Se conserva la continuidad de los cortes interiores")
    wx: FloatProperty(update=changed, name="W X en cabeza · kN")
    wy: FloatProperty(update=changed, name="W Y en cabeza · kN")
    exclude: BoolProperty(update=changed, name="Excluir del pórtico")
    support: EnumProperty(update=changed, name="Apoyo inferior", items=SUPPORTS)
    distribution: EnumProperty(
        update=changed,
        name="Trabajo de losa",
        items=[
            ("AUTO", "Por paño", ""),
            ("X", "Unidireccional X", ""),
            ("Y", "Unidireccional Y", ""),
            ("TWO", "Dos direcciones · 45°", ""),
        ],
    )


def _points(obj, graph, scale, *, wall=False):
    from .structural_panel import prism_dimensions

    evaluated = obj.evaluated_get(graph)
    matrix = np.array(evaluated.matrix_world)
    mesh = evaluated.data
    if not wall:
        prism_dimensions(evaluated, scale)
    else:
        # The wall opening detector still expects vertical local Z.
        sizes = np.linalg.norm(matrix[:3, :3], axis=0)
        if min(sizes) <= 0 or abs(matrix[2, 2]) < 0.999999 * sizes[2]:
            raise ValueError("Para analizar vanos, alinea el eje Z de la superficie con la vertical del modelo")
        axes = matrix[:3, :3] / sizes
        if np.max(abs(axes.T @ axes - np.eye(3))) > 1e-5:
            raise ValueError("Transformación con sesgo")
        if len(mesh.vertices) < 8:
            raise ValueError("Superficie incompleta")
    raw = np.empty(3 * len(mesh.vertices), dtype=np.float32)
    mesh.vertices.foreach_get("co", raw)
    return (raw.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]) * scale


def grid_basis(obj):
    normals = np.array([tuple(face.normal) for face in obj.data.polygons])
    transform = np.array(obj.matrix_world)[:3, :3]
    normals = normals @ np.linalg.inv(transform)
    dx, dy = normals[np.argmax(np.linalg.norm(normals[:, :2], axis=1)), :2]
    angle = (math.atan2(dy, dx) + math.pi / 4) % (math.pi / 2) - math.pi / 4
    if abs(abs(angle) - math.pi / 4) < 1e-6:
        angle = math.pi / 4
    c, s = round(math.cos(angle), 8), round(math.sin(angle), 8)
    return c, s


def inputs(ctx):
    from .structural_panel import site_data

    scene = ctx.scene
    opts = scene.lumora_frame
    graph = ctx.evaluated_depsgraph_get()
    points = []
    triangles = {}
    parts = []
    ignored = []
    for obj in sorted(scene.objects, key=lambda o: o.name):
        if obj.type != "MESH":
            continue
        kind, storey = bim.current(obj)
        setting = obj.lumora_frame
        if setting.exclude or (
            kind not in (geo.BEAM, geo.COLUMN, geo.SLAB, geo.FOOTING)
            and not (kind == geo.WALL and setting.shear_wall)
        ):
            if setting.exclude or kind.startswith(
                ("IfcWall", "IfcMember", "IfcPile", "IfcPlate", "IfcStair")
            ):
                ignored.append(obj.name)
            continue
        if len(parts) >= 800:
            raise ValueError("Límite de 800 piezas")
        try:
            surface = kind == geo.WALL or (kind == geo.SLAB and setting.shell)
            xyz = _points(obj, graph, scene.unit_settings.scale_length, wall=surface)
            if surface:
                mesh = obj.evaluated_get(graph).data
                tri = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
                mesh.loop_triangles.foreach_get("vertices", tri)
                triangles[obj.name] = tri.reshape(-1, 3)
        except ValueError as exc:
            raise ValueError(obj.name + " · " + str(exc)) from exc
        points.append(xyz)
        p = dict(
            name=obj.name,
            kind=kind,
            storey=storey,
            support=setting.support,
            distribution=setting.distribution,
        )
        if kind in (geo.SLAB, geo.WALL) and setting.shell:
            p["shell"] = setting.divisions
            if setting.shell_cover != 40:
                p["shellCover"] = setting.shell_cover
            if setting.shell_fy != 420:
                p["shellFy"] = setting.shell_fy
            if setting.shell_min:
                p["shellMinimum"] = max(.001,setting.shell_min/100)
            if setting.shell_pitch != 250:
                p["shellSpacing"] = setting.shell_pitch
        elif kind == geo.SLAB and setting.membrane:
            p["membrane"] = True
        if kind in (geo.BEAM, geo.COLUMN):
            if any(setting.eccentricity):
                p["eccentricity"] = [v / 1000 for v in setting.eccentricity]
            if any(setting.releases):
                p["released"] = [v for v, flag in zip((4, 5, 10, 11), setting.releases) if flag]
        if kind in geo.VERTICAL:
            p.update(wx=setting.wx, wy=setting.wy)
        p.update({key: getattr(obj.lumora_member, key) for key in INPUTS})
        source = obj.get("GlobalId")
        if not source:
            from .scene import _bonsai_file

            tool, _ = _bonsai_file()
            source = getattr(bim.linked_entity(obj, tool), "GlobalId", None)
        if isinstance(source, str):
            p["sourceId"] = source
        parts.append(p)
    if not parts:
        raise ValueError("Clasifica las mallas en Datos BIM antes de generar")
    # Use a horizontal face edge of the first beam to recover the common rotated grid.
    seed = next((i for i, p in enumerate(parts) if p["kind"] == geo.BEAM), 0)
    obj = scene.objects[parts[seed]["name"]].evaluated_get(graph)
    c, s = grid_basis(obj)
    for p, xyz in zip(parts, points):
        xyz[:, :2] = xyz[:, :2] @ np.array([[c, -s], [s, c]])
        lo, hi = xyz.min(axis=0), xyz.max(axis=0)
        # Check that all eight bounding corners exist in this common orientation.
        corners = np.minimum(abs(xyz - lo), abs(xyz - hi)).max(axis=1) < 1e-4
        shaped = p["kind"] == geo.SLAB and p.get("shell")
        if not shaped and len(np.unique(xyz[corners] > (lo + hi) / 2, axis=0)) != 8:
            raise ValueError(p["name"] + " · se requiere una retícula ortogonal común")
        if p["name"] in triangles:
            from .wall_openings import detect

            try:
                holes = detect(xyz, triangles[p["name"]], slab=bool(shaped))
            except ValueError as exc:
                raise ValueError(p["name"] + " · " + str(exc)) from exc
            if holes:
                p["voids" if shaped else "openings"] = holes
        p.update(lo=lo.round(5).tolist(), hi=hi.round(5).tolist())
    ids = [p["sourceId"] for p in parts if p.get("sourceId")]
    if len(ids) != len(set(ids)):
        raise ValueError("GlobalId de origen repetido. Revisa las copias IFC.")
    settings = {}
    if opts.earthquake and opts.spectral_design:
        settings["spectralDesign"] = True
    if opts.modal_target != 90:
        settings["modalTarget"] = float(opts.modal_target)
    if opts.refine and any(p.get("shell") for p in parts):
        settings["refinement"] = {k: getattr(opts, "refine_" + k)
                                  for k in ("percent", "steps", "limit", "force", "moment", "mm")}
        settings["refinement"]["local"] = True
        if opts.bearings:
            settings["refinement"]["bearings"] = True
            if opts.grading:
                settings["refinement"]["grading"] = opts.grading
    return dict(
        **settings,
        parts=parts,
        basis=[c, s],
        tolerance=opts.tolerance / 1000,
        assume=opts.infer,
        ignored=ignored,
        beam=opts.beam,
        column=opts.column,
        rigid=opts.rigid,
        site=site_data(scene)["site"] if opts.earthquake else None,
    )


def state(ctx, fresh=False):
    raw = ctx.scene.get(KEY)
    if not raw:
        return None
    if CACHE.get("raw") != raw:
        CACHE.clear()
        data = json.loads(raw)
        if data.get("format") != FORMAT:
            raise ValueError("Vuelve a generar la estructura")
        CACHE.update(raw=raw, data=data)
    model = CACHE["data"]
    if ctx.mode != "OBJECT":
        raise ValueError("Vuelve al modo Objeto para revisar el pórtico")
    if fresh or "valid" not in CACHE:
        CACHE["valid"] = False
        CACHE["valid"] = model["input"] == inputs(ctx)
    if not CACHE["valid"]:
        raise ValueError("Modelo desactualizado · vuelve a generar")
    return model


@bpy.app.handlers.persistent
def invalidate(scene, graph):
    if any(
        u.is_updated_geometry
        or u.is_updated_transform
        or isinstance(u.id, (bpy.types.Object, bpy.types.Scene, bpy.types.Collection))
        for u in graph.updates
    ):
        CACHE.pop("valid", None)
        CACHE.pop("steel_source", None)


def save(ctx, model):
    ctx.scene[KEY] = json.dumps(model, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    CACHE.clear()
    for area in ctx.screen.areas:
        if area.type == "VIEW_3D":
            area.tag_redraw()


def calculate(ctx, solve):
    if ctx.mode != "OBJECT":
        raise ValueError("Usa modo Objeto")
    data = inputs(ctx)
    if solve:
        previous = state(ctx, True)
        if not previous:
            raise ValueError("Genera y revisa el modelo antes de calcular")
    from . import frame_refine

    model = frame_refine.generate(data)
    # Retain the dated file references on regeneration. Only an identical frame and cages can use them.
    raw = ctx.scene.get(KEY)
    if raw:
        library = json.loads(raw).get("jointLibrary")
        if library:
            model["jointLibrary"] = library
    if solve:
        if "refinement" in data:
            wm=ctx.window_manager
            wm.progress_begin(0,data["refinement"]["limit"])
            try:
                model = frame_refine.solve(model,progress=wm.progress_update)
            finally:
                wm.progress_end()
        else:
            frame_solver.solve(model, data["site"], data["beam"], data["column"], data["rigid"])
        from .frame_exchange import reference, revision

        if "fem" in previous:
            from . import wall_fem

            prior = previous["fem"]
            model["fem"] = wall_fem.study(model, prior["additional"], **prior["settings"])
        study = previous.get("comparison", {})
        if study.get("reports") and study["revision"] == revision(model):
            model["comparison"] = frame_benchmark.assess(
                reference(model), study["reports"], revision(model), review_limits(ctx)
            )
    for i in range(0, len(data["ignored"]), 6):
        model["warnings"].append("Fuera del análisis · " + ", ".join(data["ignored"][i : i + 6]))
    if "comparison" in model:
        frame_review.save(ctx, model, model["comparison"])
    else:
        save(ctx, model)


class LUMORA_OT_frame_generate(bpy.types.Operator):
    bl_idname = "lumora.frame_generate"
    bl_label = "Generar modelo analítico"
    bl_description = "Reconoce nudos, barras y apoyos a partir de los elementos clasificados del edificio"
    bl_options = {"UNDO"}
    solve: BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, ctx):
        try:
            calculate(ctx, self.solve)
            ctx.scene.lumora_frame.overlay = True
            self.report(
                {"INFO"},
                "Revisa resultados preliminares"
                if self.solve
                else "Revisa apoyos y áreas antes de calcular",
            )
            return {"FINISHED"}
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def solved(ctx):
    m = state(ctx, True)
    if not m or "result" not in m:
        raise ValueError("Calcula el edificio primero")
    return m


class LUMORA_OT_frame_solids(bpy.types.Operator):
    bl_idname = "lumora.frame_solids"
    bl_label = "Resolver pendientes con sólidos 3D"
    bl_description = ("Continúa la malla solo en zonas pendientes y comprueba las uniones con hexaedros. "
                      "Si cambia la malla, vuelve a comparar con el cálculo externo")
    bl_options = {"UNDO"}

    def execute(self, ctx):
        from . import frame_refine

        wm = ctx.window_manager
        try:
            previous = solved(ctx)
            study = previous["result"].get("refinement")
            if not study:
                raise ValueError("Calcula primero con refinamiento y apoyos por superficie")
            opts = ctx.scene.lumora_frame
            settings = dict(margin=opts.solid_margin, divisions=opts.solid_divisions)
            if opts.solid_sweep:
                settings.update(cutSpan=round(opts.solid_span,5),radiusMm=round(opts.solid_radius,4),
                                source=opts.solid_source,transferKN=opts.solid_force,coupled=opts.solid_coupled,
                                transition=opts.solid_transition, joint=opts.solid_joint, volume=opts.solid_volume)
            wm.progress_begin(0, 2 * study["limit"])
            try:
                result = frame_refine.solve(previous, progress=wm.progress_update, solid=settings)
            finally:
                wm.progress_end()
            if previous.get("comparison") and not result.get("comparison"):
                result["warnings"].append("Cambió la malla. Exporta y compara la nueva revisión.")
            save(ctx, result)
            opts.overlay = True
            opts.preview_steel = True
            ref = result["result"]["refinement"]
            self.report({"INFO"}, f"Pendientes · {ref['pending']} de lámina y {ref['solid']['pending']} de sólido")
            return {"FINISHED"}
        except (ValueError, np.linalg.LinAlgError, MemoryError) as exc:
            self.report({"WARNING"}, str(exc) or "Memoria insuficiente")
            return {"CANCELLED"}


class LUMORA_OT_frame_export(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.frame_export"
    bl_label = "Exportar análisis"
    bl_description = "Guarda el modelo analítico calculado para intercambiarlo o comparar sus resultados"
    mode: EnumProperty(
        items=[(n, n, "") for n in ("html", "json", "ifc", "zip", "junctions")], options={"HIDDEN", "SKIP_SAVE"}
    )

    @property
    def filename_ext(self):
        return ".zip" if self.mode == "junctions" else "." + self.mode

    def execute(self, ctx):
        try:
            from . import frame_exchange

            m = solved(ctx)
            from . import rebar_panel

            cages = rebar_panel.collect(ctx.scene, m) if self.mode in ("zip", "ifc", "junctions") else None
            raw = frame_exchange.export(m, self.mode, cages)
            Path(bpy.path.ensure_ext(self.filepath, self.filename_ext)).write_bytes(raw)
            return {"FINISHED"}
        except (ValueError, OSError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_frame_compare(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.frame_compare"
    bl_label = "Comparar resultados externos"
    bl_description = "Contrasta los resultados externos con el cálculo del pórtico. Revisa unidades y correspondencia de barras"
    bl_options = {"UNDO"}
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            from . import frame_exchange

            m = solved(ctx)
            f = Path(self.filepath)
            limit = frame_exchange.result_limit(m)
            if f.stat().st_size > limit:
                raise ValueError(f"Archivo mayor de {limit // 1_000_000} MB")
            comparison = frame_exchange.review(
                m, json.loads(f.read_text(encoding="utf-8-sig")), review_limits(ctx)
            )
            frame_review.save(ctx, m, comparison)
            return {"FINISHED"}
        except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
            self.report({"WARNING"}, "Comparación inválida · " + str(exc))
            return {"CANCELLED"}


def overlay_geometry(m, scale, view="NONE", gain=1, host=None, zone=1, cut="BASE"):
    def world(v):
        return tuple(x / scale for x in geo.world(m, v))

    faces = [[], []]
    lines = []
    supports = []
    points = []
    deformed = []
    for n in m["nodes"]:
        (supports if n["support"] else points).append(world(n["xyz"]))
    edges = set()
    for cell in m.get("shells", []):
        ids = cell["nodes"]
        for i,j in zip(ids, ids[1:]+ids[:1]):
            edges.add(tuple(sorted((i,j))))
    for first, last in sorted(edges) + [(b["i"], b["j"]) for b in m["bars"]]:
        for i in (first, last):
            node = m["nodes"][i]
            lines.append(world(node["xyz"]))
            if "result" in m and view in m["result"]["cases"]:
                u = np.asarray(node["displacements"]) @ m["result"]["cases"][view]
                deformed.append(world(np.asarray(node["xyz"]) + gain * u[:3]))
    for b in m["bars"]:
        for patch in b["patches"]:
            vs = [world([x, y, b["start"][2]]) for x, y in patch["polygon"]]
            faces[b["axis"]].extend(vs[i] for i in (0, 1, 2, 0, 2, 3))
    steel = {"−":[], "+":[]}
    if host:
        from .frame_surface_steel import preview
        active = m.get("fem",{}).get("analysis",m)
        for draft in active.get("result",{}).get("surfaceSteel",[]):
            if draft["name"] == host:
                part = next(p for p in m["parts"] if p["name"]==host)
                for row,a,b in preview(part,draft):
                    steel[row["face"]].extend((world(a),world(b)))
    groups = [("LINES",points,color) for points,color in zip(steel.values(),
              ((.2,.65,1.,1.),(1.,.27,.6,1.))) if points]
    if host:
        study = active.get("result", {}).get("refinement", {})
        zones = [z for z in study.get("zones", []) if z["name"] == host]
        if zones:
            from .frame_refine import patch
            z = zones[min(zone, len(zones))-1]
            color = (.2, 1, .4, .7) if z["passes"] >= 2 else (1, .29, .02, .75)
            groups.append(("TRIS", [world(x) for x in patch(m, z)], color))
            if z.get("solid"):
                from .frame_solid import outline, interface_geometry, variant
                preview_zone,settings=variant(z,study["solid"],cut)
                rim, marker = outline(m, preview_zone, settings)
                if preview_zone.get("coupledMargins") and preview_zone["solid"]["history"]:
                    from .frame_coupling import wire
                    from .frame_solid import recreate
                    mesh = recreate(m,preview_zone,settings)
                    band, perimeter = wire(m,mesh,preview_zone)
                    row = preview_zone["solid"]["history"][-1]
                    if row.get("junction"):
                        from .frame_volume import skin

                        colors = {"IfcSlab": (.16,.63,1,.19), "IfcBeam": (1,.65,.1,.29),
                                  "IfcWall": (.07,.92,.66,.23), "IfcColumn": (.07,.92,.66,.23)}
                        for kind, vertices in skin(mesh):
                            groups.append(("TRIS", [world(x) for x in vertices], colors[kind]))
                        point = row["border"].get("pointM")
                        if point:
                            groups.append(("POINTS", [world(point)], (1,.06,.4,1)))
                    if mesh.get("webLines"):
                        groups.append(("LINES",[world(x) for x in mesh["webLines"]],(.05,1,.42,1)))
                    eq=preview_zone["solid"]["history"][-1].get("equilibrated")
                    if eq:
                        delta=np.eye(3)*mesh["host"]["size"][mesh["axes"][2]]*.23
                        cross=[world(eq["pointM"]+sign*axis) for axis in delta for sign in (-1,1)]
                        groups.append(("LINES",cross,(1,1,1,1)))
                    groups.append(("LINES",[world(x) for x in band],(.56,.43,1,.45)))
                    groups.append(("LINES",[world(x) for x in perimeter],(1,.48,.06,1)))
                face=interface_geometry(m, preview_zone, settings)
                if face:
                    groups.append(("TRIS", [world(x) for x in face], (1,.25,.55,.8)))
                if rim:
                    groups.append(("LINES", [world(x) for x in rim], (.08,.85,1,.55)))
                if marker:
                    groups.append(("LINES", [world(x) for x in marker], (1,.85,.01,1)))
            if z.get("criticalCell"):
                ids=m["shells"][z["criticalCell"]-1]["nodes"]
                outline=[world(m["nodes"][ids[i]]["xyz"]) for i in (0,1,1,2,2,3,3,0)]
                groups.append(("LINES",outline,(1,.03,.12,1)))
    if m.get("bearings"):
        areas,arms=[],[]
        for face in m["bearings"]["faces"]:
            for idx in face["cells"]:
                ids=m["shells"][idx]["nodes"]
                areas.extend(world(m["nodes"][ids[i]]["xyz"]) for i in (0,1,2,0,2,3))
        for n in m["nodes"]:
            if "master" in n:
                arms.extend((world(n["xyz"]),world(m["nodes"][n["master"]]["xyz"])))
        groups.extend([("TRIS",areas,(0.,.85,.45,.65)),("LINES",arms,(1.,.12,.82,1))])
    return groups + [
        ("TRIS", faces[0], (0.05, 0.64, 1, 0.24)),
        ("TRIS", faces[1], (0.78, 0.39, 1, 0.26)),
        ("LINES", lines, (0.02, 0.93, 0.83, 1)),
        ("LINES", deformed, (1, 0.31, 0.09, 1)),
        ("POINTS", points, (1.0, 0.93, 0.48, 1)),
        ("POINTS", supports, (1.0, 0.36, 0.1, 1)),
    ]


def draw_overlay():
    ctx = bpy.context
    opts = ctx.scene.lumora_frame
    from . import resize_panel

    from . import fem_panel

    from . import rebar_preview
    from . import floor_guide
    floor_guide.overlay(ctx)
    rebar_preview.draw_overlay(ctx)
    resize_panel.draw_overlay(ctx)
    fem_panel.draw_overlay(ctx)
    if ctx.mode != "OBJECT" or (not opts.overlay and "difference" not in CACHE):
        return
    if CACHE.get("raw") != ctx.scene.get(KEY):
        return
    if "difference" in CACHE and "valid" not in CACHE:
        try:
            state(ctx)
        except ValueError:
            return
    if not CACHE.get("valid"):
        return
    review = frame_review.visible(ctx)
    if not opts.overlay and not review:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader

    host = ctx.active_object.name if opts.preview_steel and ctx.active_object else None
    settings = (opts.view, opts.gain, ctx.scene.unit_settings.scale_length, host, opts.refine_zone, opts.solid_view, opts.overlay, bool(review))
    if CACHE.get("settings") != settings:
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        layers = overlay_geometry(CACHE["data"], settings[2], *settings[:2], host, opts.refine_zone, opts.solid_view) if opts.overlay else []
        batches = [
            (shader, batch_for_shader(shader, kind, {"pos": coords}), color, False)
            for kind, coords, color in layers if coords
        ]
        if review:
            stroke = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
            for kind, coords, color in review["groups"]:
                program = stroke if kind == "LINES" else shader
                batches.append((program, batch_for_shader(program, kind, {"pos": coords}), color, kind == "LINES"))
        CACHE.update(batches=batches, settings=settings)
    depth = gpu.state.depth_test_get()
    mask = gpu.state.depth_mask_get()
    blend = gpu.state.blend_get()
    try:
        gpu.state.depth_test_set("NONE")
        gpu.state.depth_mask_set(False)
        gpu.state.blend_set("ALPHA")
        gpu.state.point_size_set(8)
        for shader, batch, color, thick in CACHE["batches"]:
            shader.bind()
            if thick:
                shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
                shader.uniform_float("lineWidth", 3.0)
            shader.uniform_float("color", color)
            batch.draw(shader)
    finally:
        gpu.state.point_size_set(1)
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
        gpu.state.depth_mask_set(mask)


def draw_spectrum(ui, opts, result):
    from .structural_panel import _line

    modal = result.get("modal") or {}
    box = ui.box()
    box.label(text="Respuesta modal · Pórtico 3D")
    if "coverage" not in modal:
        _line(box, result.get("spectrumPending", "Recalcula el pórtico para revisar la participación XY."))
        return
    periods = modal["periods"]
    _line(box, f"{len(periods)} modos · {modal['method']} · residuo {modal['residual']:.2g}")
    x, y = modal["coverage"]
    _line(box, f"Masa X {x:.2f} % · Y {y:.2f} % · objetivo {modal['target']:g} % por eje")
    _line(box, "Períodos iniciales (s) · " + " / ".join(f"{t:.4g}" for t in periods[:6]))
    if not modal["reached"]:
        _line(box, "Objetivo o convergencia pendiente. Revisa las masas y la malla.", "ERROR")
    if result.get("spectrumPending"):
        _line(box, result["spectrumPending"], "INFO")
    spectrum = result.get("spectrum")
    if not spectrum:
        return
    _line(box, "NEC-SE-DS · 5 % de amortiguamiento · referencia centrada de primer orden")
    box.prop(opts, "spectral_axis", expand=True)
    direction = spectrum["directions"][opts.spectral_axis]
    _line(box, f"Estático {direction['static']:.2f} kN · mínimo {direction['minimumBase']:.2f} kN")
    floors = result["floors"]
    box.prop(opts, "spectral_floor", text=f"Piso (1–{len(floors)})")
    i = opts.spectral_floor - 1
    if i >= len(floors):
        _line(box, "Selecciona un piso del pórtico actual.")
        return
    _line(box, f"Cota {floors[i]['z']:.3f} m · deriva media amplificada")
    for key in ("CQC", "SRSS"):
        case = direction[key]
        _line(box, f"{key} · basal {case['base']:.2f} kN · ajuste ×{case['adjustment']:.3f}")
        _line(box, f"Cortante {case['shears'][i]:.2f} kN · {case['displacements'][i]*1000:.2f} mm · deriva {case['drifts'][i]*100:.3f} %")
    nec = result.get("nec")
    if not nec:
        _line(box, "Recalcula para revisar la torsión accidental y el efecto P-Δ.")
        return
    box.separator()
    box.label(text="Torsión accidental y P-Δ")
    for text in nec["warnings"]:
        _line(box, text, "INFO")
    if not nec["combined"]:
        return
    box.prop(opts, "spectral_method", expand=True)
    method = opts.spectral_method
    axis = opts.spectral_axis
    _line(box, f"Mínimo {100 * nec['minimum']:.0f} % · e perpendicular a {axis.upper()}")
    for sign in ("+", "-"):
        key = axis.upper() + sign
        data = nec["cases"][key]
        row = data["rows"][i]
        c = row[method]
        _line(box, f"{key} · e {row['e']:+.3f} m · Ax {row['Ax']:.3f} · {data['modes']} modos")
        _line(box, f"P {row['P']:.1f} kN · V inicial {c['firstShear']:.1f} kN")
        if c["factor"] is None:
            _line(box, "Estabilidad pendiente · Qi " + ("indefinido" if c["q"] is None else f"{c['q']:.4f}"), "ERROR")
            continue
        _line(box, f"Qi {c['q']:.4f} · fP-Δ ×{c['factor']:.3f} · Mz {c['torque']:.2f} kN·m")
        _line(box, f"Derivas de borde − / + · {100*c['low']:.3f} / {100*c['high']:.3f} %")
    for rule, label in (("independent","Ejes no concurrentes"), ("srss","±√(Ex² + Ey²)")):
        values = nec["combined"][method][rule][i]
        part = values[axis]
        if values["torque"] is None:
            _line(box, label + " · pendiente de estabilidad")
        else:
            _line(box, f"{label} · V{axis} {part['shear']:.2f} kN · Mz {values['torque']:.2f} kN·m")
            _line(box, f"Vuelco {part['moment']:.1f} kN·m · deriva máx. {100*part['drift']:.3f} %")
    design = nec.get("design", {})
    if design.get("pending"):
        _line(box, "Dimensionamiento pendiente · " + design["pending"], "ERROR")
    elif design.get("active"):
        _line(box, f"Diseño CQC · {design['beams']} vigas · {design['columns']} columnas · {design['walls']} muros")
        _line(box, f"Deriva máx. {design['drift']:.3%} · piso {design['level']} {design['axis']} · límite 2 %",
              "ERROR" if design["outside"] else "CHECKMARK")
        if design["excluded"]:
            _line(box, f"{design['excluded']} muros requieren análisis local.", "INFO")
        if design["outside"]:
            box.operator("lumora.steel_resize", text="Corregir derivas NEC").action = "DRIFT"
            _line(box, "Revisa la propuesta en Redimensionar antes de aplicar.")
    else:
        _line(box, "Diseño estático. Para usar CQC activa Dimensionar con espectro, genera y calcula.")
    _line(box, "Envolventes por piso. Revisa el detalle en la memoria y en el ZIP.")


def draw(ui, ctx):
    from .structural_panel import _line, site_fields

    opts = ctx.scene.lumora_frame
    _line(
        ui,
        "Escena completa · ejes ortogonales. Revisa excentricidades, liberaciones, cargas y membranas antes de calcular.",
        "INFO",
    )
    for prop in ("tolerance", "infer", "rigid", "beam", "column", "earthquake"):
        ui.prop(opts, prop)
    ui.prop(opts, "modal_target")
    if opts.earthquake:
        ui.prop(opts, "spectral_design")
    if opts.earthquake:
        site_fields(ui.box(), ctx.scene.lumora_site)
    obj = ctx.active_object
    if obj and obj.type == "MESH":
        box = ui.box()
        kind = bim.current(obj)[0]
        box.label(text=obj.name + " · " + kind)
        box.prop(obj.lumora_frame, "exclude")
        if not obj.lumora_frame.exclude:
            if kind == geo.WALL:
                box.prop(obj.lumora_frame, "shear_wall")
                if obj.lumora_frame.shear_wall:
                    box.prop(obj.lumora_frame, "shell", text="Lámina independiente con vanos")
                    if obj.lumora_frame.shell:
                        box.prop(obj.lumora_frame, "divisions")
                        _line(box, "Usa vanos rectangulares pasantes. Revisa la base del muro y las conexiones en cada planta.")
                    else:
                        _line(box, "Barras de referencia bruta. Para aberturas usa Hormigón armado → Elementos finitos.")
            if kind in (*geo.VERTICAL, geo.FOOTING):
                box.prop(obj.lumora_frame, "support")
            if kind in (geo.BEAM, *geo.VERTICAL):
                box.prop(obj.lumora_member, "fc")
                box.prop(
                    obj.lumora_member,
                    "fixed",
                    text="D en cabeza · kN" if kind in geo.VERTICAL else "D lineal · kN/m",
                )
            if kind in geo.VERTICAL:
                box.prop(obj.lumora_frame, "wx")
                box.prop(obj.lumora_frame, "wy")
            if kind in (geo.BEAM, geo.COLUMN):
                box.label(text="Brazos locales · mm")
                row = box.row(align=True)
                for i, axis in enumerate(("y", "z")):
                    row.prop(obj.lumora_frame, "eccentricity", index=i, text=axis)
                box.label(text="Liberar momento · I inicio / J fin")
                for end in range(2):
                    row = box.row(align=True)
                    for j, axis in enumerate(("My", "Mz")):
                        row.prop(obj.lumora_frame, "releases", index=end * 2 + j, text="IJ"[end] + " · " + axis)
            if kind == geo.SLAB:
                box.prop(obj.lumora_frame, "shell")
                if obj.lumora_frame.shell:
                    box.prop(obj.lumora_frame, "divisions")
                    _line(box, "Carga directa sobre la lámina. Revisa la convergencia al refinar.")
                else:
                    box.prop(obj.lumora_frame, "membrane")
                    box.prop(obj.lumora_frame, "distribution")
                if obj.lumora_frame.shell or obj.lumora_frame.membrane:
                    box.prop(obj.lumora_member, "fc")
                    if opts.rigid:
                        _line(box, "Desactiva el diafragma rígido para estudiar la flexibilidad de la losa.")
                for prop in ("usage", *geo.LOADS):
                    box.prop(obj.lumora_member, prop)
            if obj.lumora_frame.shell and (kind == geo.SLAB or kind == geo.WALL and obj.lumora_frame.shear_wall):
                box.label(text="Predimensionado por cara")
                for key in ("shell_cover","shell_fy","shell_min","shell_pitch"):
                    box.prop(obj.lumora_frame,key)
            if kind in (geo.SLAB, *geo.VERTICAL, geo.BEAM):
                box.prop(obj.lumora_member, "density")
    ui.prop(opts, "refine")
    if opts.refine:
        box = ui.box()
        _line(box, "Activa Lámina en los muros y losas. Refinamiento local disperso. Dos pasos estables en medias y extremos para habilitar el armado.")
        box.prop(opts,"bearings")
        if opts.bearings:
            box.prop(opts,"grading")
            _line(box,"Unión monolítica. Verifica las caras en verde y los brazos rígidos en magenta antes de calcular.")
        for key in ("refine_steps", "refine_limit", "refine_percent"):
            box.prop(opts, key)
        _line(box, "Umbrales absolutos para respuestas pequeñas")
        for key in ("refine_force", "refine_moment", "refine_mm"):
            box.prop(opts, key)
    ui.operator("lumora.frame_generate", text="1 · Generar y revisar", icon="MESH_GRID").solve = False
    try:
        m = state(ctx)
    except ValueError as exc:
        _line(ui, str(exc), "ERROR")
        return
    if not m:
        return
    count = sum(bool(n["support"]) for n in m["nodes"])
    ui.label(text=f"{len(m['nodes'])} nudos · {len(m['bars'])} barras · {count} apoyos")
    ui.label(
        text=f"Eje X · {math.degrees(math.atan2(m['basis'][1], m['basis'][0])):.2f}° · {len(m['slabs'])} losas"
    )
    if m.get("shells"):
        ui.label(text=f"{len(m['shells'])} láminas · ejes locales U/V")
    if m.get("bearings"):
        b=m["bearings"]
        _line(ui,f"{len(b['faces'])} contactos · {b['links']} enlaces rígidos · {len(b['crowns'])} coronaciones")
        if obj:
            for f in b["faces"]:
                if obj.name in (f["slab"],f["support"]):
                    _line(ui,f"{f['slab']} · {f['support']} · {f['area']:.4f} m² · {f['sections']} secciones")
            for c in b["crowns"]:
                if c["name"]==obj.name:
                    _line(ui,f"Reparto en coronación · {c['length']:.3f} m · {c['nodes']} nudos")
    ui.prop(opts, "overlay")
    if opts.overlay:
        _line(
            ui, "Turquesa · ejes. Amarillo · nudos. Naranja · apoyos. Azul y violeta · áreas tributarias."
        )
    for w in m["warnings"][:8]:
        _line(ui, w, "ERROR")
    if len(m["warnings"]) > 8:
        ui.label(text="Más avisos en la memoria")
    ui.operator("lumora.frame_generate", text="2 · Calcular edificio", icon="DRIVER_DISTANCE").solve = True
    res = m.get("result")
    if res:
        ui.label(text=f"D {res['totals'][0]:.1f} kN · L {res['totals'][1]:.1f} kN")
        if "stability" not in CACHE:
            CACHE["stability"] = frame_stability.stories(m)
        stability = CACHE["stability"]
        if any(f["factor"] is None for f in stability):
            ui.label(text="P-Delta fuera del método", icon="ERROR")
        if res["seismic"]:
            for key, d in res["seismic"]["directions"].items():
                levels = [f for f in stability if f["action"] == "E" + key.upper()]
                ui.label(
                    text=f"{key.upper()} · V {d['base']:.1f} kN · Qi máx. {max((f['Qi'] or 0 for f in levels), default=0):.4f}"
                )
                if levels and all(f["factor"] for f in levels):
                    drift = max(f["drift"] for f in levels)
                    ui.label(
                        text=f"Deriva media con P-Delta {drift:.3%}",
                        icon="ERROR" if drift > 0.02 else "INFO",
                    )
        if opts.overlay:
            ui.prop(opts, "view")
            if opts.view != "NONE":
                if opts.view in res["cases"]:
                    ui.prop(opts, "gain")
                else:
                    ui.label(text="Caso sin cargas en el cálculo", icon="INFO")
    if obj:
        if obj.name in m["slabs"]:
            ui.label(text=f"Área repartida · {m['slabs'][obj.name]['area']:.2f} m²")
        for i, n in enumerate(m["nodes"]):
            if n["support"] and (obj.name == n.get("footing") or obj.name in n["members"]):
                ui.label(text=f"N{i + 1} · " + ("Empotrado" if n["support"] == "FIXED" else "Articulado"))
                if res:
                    ui.label(text=f"Reacción Z · D+L · {sum(n['reactions'][2][:2]):.2f} kN")
        for i, b in enumerate(m["bars"]):
            if obj.name != b["name"]:
                continue
            box = ui.box()
            box.label(text=f"B{i + 1} · N{b['i'] + 1} → N{b['j'] + 1} · {b['length']:.2f} m")
            if b["area"]:
                box.label(text=f"Tributación · {b['area']:.2f} m²")
            if res and res.get("memberSpectrum") and res["memberSpectrum"][i]:
                from .frame_design import amplitude
                box.label(text="CQC ± · extremos i / j")
                ends = [amplitude(res["memberSpectrum"][i], x) for x in (0, b["length"])]
                for j, key in enumerate(("N", "Vy", "Vz", "T", "My", "Mz")):
                    unit = "kN" if j < 3 else "kN·m"
                    box.label(text=f"{key} {ends[0][j]:.2f} / {ends[1][j]:.2f} {unit}")
                box.label(text="Estática · primer orden")
            for key, pair in b.get("envelope", {}).items():
                val = max(pair.values(), key=lambda x: abs(x["value"]))
                unit = "kN" if key in ("N", "Vy", "Vz") else "kN·m"
                box.label(text=f"{key} {val['value']:.2f} {unit} · {val['case']}")
    if res:
        _line(
            ui,
            "Envolvente local de primer orden. Viento nodal manual. Revisa P-Δ y combinaciones ortogonales. Verifica con el responsable estructural.",
            "INFO",
        )
        for mode, name in (
            ("html", "Memoria del edificio"),
            ("json", "Datos abiertos · JSON"),
            ("ifc", "IFC4 físico y analítico"),
            ("zip", "ETABS / SAP2000 / OpenSees · ZIP"),
        ):
            ui.operator("lumora.frame_export", text=name, icon="EXPORT").mode = mode
        result = m.get("fem", {}).get("analysis", m)["result"]
        if "fem" in m:
            check = m["fem"]["summary"]
            _line(ui, f"Muros MEF · {check['outside']} fuera de límite · {check['pending']} por revisar")
            if "analysis" not in m["fem"]:
                _line(ui, "Vuelve a calcular los muros MEF antes de comparar.")
            else:
                _line(ui, "La comparación usa los muros MEF. El cálculo base del pórtico permanece separado.")
        if "analysis" in m.get("fem", {}) or "fem" not in m:
            analysis = m.get("fem", {}).get("analysis", m)
            study = analysis["result"].get("refinement")
            if study:
                box = ui.box()
                _line(box, f"Malla · {len(study['history'])-1} pasos · {study['pending']}/{len(study['zones'])} pendientes")
                if study["reason"]:
                    _line(box, study["reason"] + ". Se conserva el último cálculo válido.", "ERROR")
                last = study["history"][-1]
                if "front" in last:
                    _line(box, f"Disperso · {last['dofs']} grados de libertad · frente máximo {last['front']}")
                    _line(box, f"Medias estables {len(study['zones'])-study['meanPending']}/{len(study['zones'])} · controles completos {len(study['zones'])-study['pending']}/{len(study['zones'])}")
                    _line(box, "Los picos locales también deben estabilizarse antes de dimensionar.")
                if study.get("bearings") and (study["pending"] or study.get("solid")) and "fem" not in m:
                    local = box.box()
                    local.label(text="Submodelos sólidos · HEX8", icon="MESH_CUBE")
                    local.prop(opts, "solid_divisions")
                    local.prop(opts, "solid_margin")
                    local.prop(opts, "solid_sweep")
                    if opts.solid_sweep:
                        local.prop(opts,"solid_coupled")
                        if opts.solid_coupled:
                            local.prop(opts,"solid_transition")
                            if opts.solid_transition:
                                local.prop(opts,"solid_joint")
                                if opts.solid_joint:
                                    local.prop(opts,"solid_volume")
                                    if opts.solid_volume:
                                        _line(local, "Compara primero el cálculo externo de la misma revisión.")
                                        local.operator("lumora.frame_compare", text="Importar cálculo de borde", icon="IMPORT")
                        local.prop(opts,"solid_span")
                        local.prop(opts,"solid_radius")
                        local.prop(opts,"solid_force")
                        local.prop(opts,"solid_source")
                        if not opts.solid_source.strip():
                            _line(local,"Hipótesis sin respaldo. El armado queda pendiente.", "INFO")
                    if m.get("comparison"):
                        _line(local, "Una nueva malla requiere repetir el contraste externo.")
                    local.operator("lumora.frame_solids")
                    solid = study.get("solid")
                    if solid:
                        if solid.get("volume"):
                            _line(local, f"Bordes contrastados · {solid['borders']}/{solid['transitions']}")
                            local.operator("lumora.frame_export", text="Expediente local ZIP", icon="EXPORT").mode="junctions"
                        _line(local, f"Último estudio · margen {solid['margin']:g} · hasta {solid['divisions']} divisiones")
                        _line(local, f"Medias {solid['means']}/{solid['count']} · completos {solid['count']-solid['pending']}/{solid['count']}")
                        _line(local, "Selecciona el anfitrión y activa el resaltado. Cian muestra el sólido y amarillo su sección crítica.")
                        if solid.get("margins"):
                            _line(local,"Márgenes · "+ " / ".join(f"{n:g}" for n in solid["margins"])+" espesores")
                            _line(local,f"Radio de vanos {solid['radiusMm']:g} mm · "+(solid["source"] or "Hipótesis"))
                            _line(local,f"Dentro de tolerancia entre cortes · {solid['independent']}/{solid['count']}")
                            _line(local,"Rosa · sección de transmisión de esfuerzos")
                        if solid["pending"]:
                            _line(local, "Armado pendiente de revisión de los sólidos afectados.", "ERROR")
                box.prop(opts,"history_open")
                for i, step in enumerate(study["history"][1:] if opts.history_open else [], 1):
                    use = 10000 / study["percent"]
                    _line(box, f"{i} · {step['nodes']} nudos · Uso de tolerancia global {use*step['translation']:.1f} % · local {use*step['error']:.1f} %")
                if opts.overlay:
                    box.prop(opts, "preview_steel", text="Resaltar zona y armado")
                zones = [z for z in study["zones"] if obj and z["name"]==obj.name]
                if zones:
                    box.prop(opts, "refine_zone")
                    at = min(opts.refine_zone, len(zones))
                    z = zones[at-1]
                    _line(box, f"{at}/{len(zones)} · {z['label']} · {min(z['passes'],2)}/2 pasos estables")
                    if z.get("solid"):
                        detail = z["solid"]
                        _line(box, f"Sólido · {min(detail['passes'],2)}/2 · medias {min(detail['meanPasses'],2)}/2")
                        if detail.get("worstCut"):
                            e=detail["worstCut"]
                            _line(box,f"Cortes {e['start']:g} a {e['end']:g} · {e['field']} {e['case']} · {100*e['error']:.2f} %")
                        if detail.get("transition"):
                            _line(box,"Transmisión · máximos de los tres cortes")
                            for key,label in (("previous","Antes"),("current","Ahora")):
                                metric=detail["transition"].get(key)
                                if metric:
                                    _line(box,f"{label} · variación {100*metric['cut']:.2f} % · salto {metric['jumpKN']:.3f} kN")
                        displayed=detail
                        if detail.get("cuts"):
                            from .frame_solid import variant
                            box.prop(opts,"solid_view")
                            selected,cfg=variant(z,study["solid"],opts.solid_view)
                            displayed=selected["solid"]
                            if opts.solid_view=="SHARP" and not detail.get("sharp"):
                                _line(box,"Sin redondeo de referencia. Se muestra el margen inicial.")
                            _line(box,f"Margen {cfg['margin']:g} · radio de vanos {selected['radiusMm']:g} mm")
                        if displayed["history"]:
                            last=displayed["history"][-1]
                            if last.get("junction"):
                                vol = last["junction"]
                                _line(box,"Losa azul · vigas ámbar · muro o columna verde.")
                                _line(box," + ".join(vol["members"]))
                                _line(box,f"Núcleo {vol['unionM3']:.4f} m³ · solape descontado {vol['overlapM3']:.4f} m³")
                                edge = last["border"]
                                if edge.get("reason"):
                                    _line(box,edge["reason"],"ERROR")
                                if "error" in edge:
                                    _line(box,f"Borde · {edge['source']} · {edge['nodes']} nudos · {edge['cases']} combinaciones")
                                    _line(box,f"Punto rosa · {edge['component']} · {edge['case']}")
                                    _line(box,f"Diferencia máxima · {edge['deltaMm']:.2e} mm · {edge['deltaRad']:.2e} rad")
                                    _line(box,f"Núcleo {edge['coreMm']:.2e} mm · fuerzas de cara {100*edge['transfer']['error']:.2e} %")
                                    _line(box,"El contraste de borde y la convergencia local se evalúan por separado.")
                            eq=last.get("equilibrated")
                            if eq:
                                _line(box,"Sección conjunta · verde. Pico local · cruz blanca.")
                                for rib in last["joints"]:
                                    _line(box,f"{rib['name']} · área neta mín. {rib['minWebM2']:.4f} m² · solape descontado {rib['sharedM3']:.4f} m³")
                                _line(box,f"Cara equilibrada · {eq['nodes']} nudos · {eq['case']}")
                                for label,values,unit in (("F",eq["forceKN"],"kN"),("M",eq["momentKNm"],"kN·m"),("Media",eq["meanKPa"],"kPa")):
                                    _line(box,label+" XYZ · "+" / ".join(f"{v:.2f}" for v in values)+" "+unit)
                                _line(box,f"Pico {eq['component']} · {eq['peakKPa']:.1f} kPa · {eq['peakCase']}")
                                _line(box,f"Residuo {eq['residualKN']:.2e} kN · corrección máx. {eq['correctionKN']:.3f} kN")
                                if last.get("balancedTransfer"):
                                    _line(box,f"Variación equilibrada al refinar · {100*last['balancedTransfer']['error']:.2f} %")
                            layers=last.get("layersMm")
                            if layers:
                                _line(box,f"Capas bajo y sobre la cara · {layers[0]:.2f} / {layers[1]:.2f} mm")
                            cp=displayed["history"][-1].get("coupling")
                            if cp:
                                _line(box,"Violeta · franja exterior. Naranja · borde impuesto.")
                                _line(box,f"Unión · {cp['shells']} láminas · {cp['bars']} barras · {cp['slaves']} nudos HEX8")
                                _line(box,f"Residuo · {cp['forceKN']:.2e} kN · {cp['momentKNm']:.2e} kN·m")
                                _line(box,f"Discontinuidad {cp['gapMm']:.2e} mm · ajuste {cp['correctionMm']:.4f} mm")
                            interface=displayed["history"][-1].get("interface")
                            if interface:
                                _line(box,f"Cara {interface['area']:.4f} m² · {interface['case']} · N {interface['normal']:.2f} kN · V {interface['shear']:.2f} kN")
                                _line(box,f"Salto máximo entre caras · {interface['jump']:.2f} kN")
                        if detail["reason"]:
                            _line(box, detail["reason"], "ERROR")
                        for row in displayed["history"][1:] if opts.history_open else displayed["history"][-1:]:
                            if "control" in row:
                                e = row["control"]
                                _line(box, f"{row['divisions']} divisiones · {row['cells']} hexaedros · {e['field']} {e['case']} · variación {100*e['error']:.2f} %")
                    if z["history"]:
                        e = z["history"][-1]
                        if z.get("criticalCell"):
                            _line(box,f"Extremo actual · L{z['criticalCell']} · contorno rojo")
                        if "meanPasses" in z:
                            _line(box, f"Medias {min(2,z['meanPasses'])}/2 · control completo {min(2,z['passes'])}/2")
                        _line(box, f"{e['metric']} {e['field']} · {e['case']} · {e['before']:.3f} → {e['after']:.3f}")
                    if z["name"] not in study["stable"]:
                        _line(box, "Armado pendiente de convergencia del anfitrión.", "INFO")
                    if z.get("detail"):
                        _line(box, z["detail"], "ERROR")
                    for g in z["groups"]:
                        if g["count"]:
                            _line(box, f"{g['face']} {g['axis']} · +{g['count']} Ø{g['diameter']} · ld {g['ld']} mm · {g['case']}")
                            if g["note"]:
                                _line(box, g["note"], "ERROR")
                else:
                    _line(box, "Selecciona el muro o losa para recorrer las zonas.")
            proposals = analysis["result"].get("surfaceSteel", [])
            if proposals:
                box = ui.box()
                box.label(text=f"Armado de láminas · {len(proposals)} anfitriones")
                if opts.overlay and not study:
                    box.prop(opts,"preview_steel")
                elif not opts.overlay:
                    _line(box,"Activa Ver ejes, nudos y áreas para previsualizar.")
                _line(box,"Selecciona una losa o un muro. Azul − y rosa + según la normal local.")
                for draft in proposals:
                    if not obj or draft["name"] != obj.name:
                        continue
                    _line(box,f"Mínimo total por eje {100*draft['ratio']:.3g} %")
                    _line(box,draft["name"]+" · UV = "+draft["plane"]+" · normal "+{"XY":"+Z","XZ":"−Y","YZ":"+X"}[draft["plane"]])
                    if draft["pending"]:
                        _line(box,draft["pending"],"ERROR")
                    for g in draft["groups"]:
                        _line(box,f"{g['face']} {g['axis']} · Ø{g['diameter']} c/{g['spacing']} mm · {g['required']:.0f} mm²/m · L{g['cell']} · {g['case']}")
                _line(box,"Propuesta de tracción. Revisar compresión, cortante, bordes, anclajes y vanos antes de detallar.")
            combos = frame_benchmark.design_factors(analysis)
            if combos:
                box = ui.box()
                box.label(text=f"Diseño · {len(combos)} combinaciones")
                box.prop(opts, "combination")
                if opts.combination <= len(combos):
                    label = list(combos)[opts.combination-1]
                    _line(box, label + " · " + " ".join(f"{k:+g}{c}" for c,k in combos[label].items()))
                    if analysis.get("shells"):
                        _line(box, "Mayor magnitud por componente · kN·m/m")
                        for i, field in enumerate(("Muu", "Mvv", "Muv"), 3):
                            values = [np.dot(c["resultants"][i], result["cases"][label]) for c in analysis["shells"]]
                            j = int(np.argmax(np.abs(values)))
                            box.label(text=f"{field}  {values[j]:+.3f}  ·  L{j+1}")
                    for item in m.get("comparison", {}).get("design", []):
                        if item["case"] == label:
                            for pair in item["stats"]:
                                names = [m["comparison"]["sources"][j] for j in pair["pair"]]
                                _line(box, " ↔ ".join(names) + f" · {pair['compared']} comparados · {pair['outside']} fuera · {pair['missing']} pendientes")
                else:
                    _line(box, "Selecciona una combinación del listado vigente.")
        draw_spectrum(ui, opts, result)
        if m["input"].get("spectralDesign"):
            from . import resize_panel

            resize_panel.draw(ui, ctx)
        ui.prop(opts, "show_limits")
        if opts.show_limits:
            box = ui.box()
            for field in ("percent", "mm", "mrad", "force", "moment", "line", "bending", "ppm", "ms", "mac", "pp"):
                box.prop(opts, "diff_" + field)
            _line(box, "Margen absoluto + porcentaje del mayor valor absoluto. Para la masa solo se usan puntos porcentuales. Reevalúa sin importar de nuevo.")
        _line(ui, "Importa un JSON por motor de la misma revisión. Guarda el .blend para conservarlos.")
        ui.operator("lumora.frame_compare", icon="IMPORT")
        if "comparison" in m:
            if m["comparison"].get("reports"):
                frame_review.panel(ui, ctx, m["comparison"])
            for line in m["comparison"]["summary"]:
                _line(ui, line)
            if m["comparison"].get("reports"):
                ui.operator("lumora.frame_export", text="Revisar diferencias · HTML", icon="EXPORT").mode = "html"


CLASSES = (
    FrameOptions,
    FramePart,
    LUMORA_OT_frame_generate,
    LUMORA_OT_frame_solids,
    LUMORA_OT_frame_export,
    LUMORA_OT_frame_compare,
    frame_review.LUMORA_OT_frame_differences,
)


def install(enabled):
    global OVERLAY
    if enabled:
        bpy.types.Scene.lumora_frame = PointerProperty(type=FrameOptions)
        bpy.types.Object.lumora_frame = PointerProperty(type=FramePart)
        bpy.app.handlers.depsgraph_update_post.append(invalidate)
        if not bpy.app.background:
            OVERLAY = bpy.types.SpaceView3D.draw_handler_add(draw_overlay, (), "WINDOW", "POST_VIEW")
    else:
        if OVERLAY is not None:
            bpy.types.SpaceView3D.draw_handler_remove(OVERLAY, "WINDOW")
            OVERLAY = None
        if invalidate in bpy.app.handlers.depsgraph_update_post:
            bpy.app.handlers.depsgraph_update_post.remove(invalidate)
        del bpy.types.Scene.lumora_frame, bpy.types.Object.lumora_frame
        CACHE.clear()
