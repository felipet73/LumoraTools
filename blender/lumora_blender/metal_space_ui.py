"""Blender steel space-frame adapter. Derived geometry is isolated from the source."""

from math import ceil
from functools import lru_cache
import json
from pathlib import Path
import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper
from . import (
    metal_cyclic,
    metal_analysis as planar,
    metal_space as space,
    metal_space_report as report,
    metal_space_scene,
)
from .metal_warp import MODES
from .frame_geometry import identity
from .frame_exchange import encode
from .metal_scene import Kit

KEY = "_lumora_space_steel"
ERRORS = planar.ERRORS


WARP = [(key, title, "") for key, title in MODES.items()]


class EndOptions(bpy.types.PropertyGroup):
    noBrace: bpy.props.BoolProperty(
        name="Excluir vano de las cruces",
        description="Excluye el vano bajo esta viga del arriostramiento automático",
    )
    mode: bpy.props.EnumProperty(name="Alabeo", items=[("DEFAULT", "Usar ajuste global", ""), *WARP])
    web: bpy.props.EnumProperty(
        name="Unión al alma",
        items=[
            ("DEFAULT", "Usar ajuste global", ""),
            ("PIN", "Simple", ""),
            ("RIGID", "Rígida por revisar", ""),
            ("MOMENT", "Momento al alma", "Diafragmas soldados y resorte de giro"),
        ],
    )


def expose_cage(self, context):
    for part in self.id_data.objects:
        if part.get("lumora_cover"):
            part.hide_viewport = part.hide_render = self.exposeCage


def hide_mesh(self, context):
    for part in self.id_data.objects:
        if (
            not part.get("lumora_cap_tie")
            and part.get("Apoyo")
            and (part.get("ifc_class") == "IfcReinforcingBar" or part.get("Manguito_mm"))
        ):
            part.hide_viewport = part.hide_render = self.hideRebar


def show_stm(self, context):
    for part in self.id_data.objects:
        if part.get("lumora_stm"):
            part.hide_viewport = part.hide_render = not self.showSTM


def show_pile_path(self, context):
    for part in self.id_data.objects:
        if part.get("lumora_cap_tie"):
            visible = self.showCapTies and (not self.pathPile or self.pathPile == part["P1"])
            if self.tieFilter in ("Cruce_malla", "Cruce_fuste", "Cruce_tirantes"):
                visible = visible and part.get(self.tieFilter, False)
            if self.tieFilter == "MOVE":
                visible = visible and part["Reubicar"]
            if self.tieFilter == "KEEP":
                visible = visible and not part["Reubicar"]
            part.hide_viewport = part.hide_render = not visible
            continue
        if not part.get("lumora_pile_stm"):
            continue
        pid = self.pathPile
        visible = self.showPileSTM and (not pid or pid in (part.get("P1"), part.get("P2")))
        part.hide_viewport = part.hide_render = not visible


class PileOption(bpy.types.PropertyGroup):
    project: bpy.props.StringProperty()
    source: bpy.props.StringProperty(name="Informe y página", maxlen=120)
    pileD: bpy.props.FloatProperty(name="Diámetro (mm)", default=800, min=350, max=2000)
    pileLength: bpy.props.FloatProperty(name="Longitud (m)", min=0, max=100)
    pileArm: bpy.props.FloatProperty(name="Brazo lateral (m)", min=0, max=30)
    pileTie: bpy.props.BoolProperty(name="Pilotes diseñados a tracción")
    pileEfficiency: bpy.props.FloatProperty(name="Eficiencia de grupo", min=0, max=1)
    pileC: bpy.props.FloatProperty(name="Compresión (kN)", min=0)
    pileT: bpy.props.FloatProperty(name="Tracción (kN)", min=0)
    pileV: bpy.props.FloatProperty(name="Lateral (kN)", min=0)
    pileCs: bpy.props.FloatProperty(name="Compresión (kN)", min=0)
    pileTs: bpy.props.FloatProperty(name="Tracción (kN)", min=0)
    pileVs: bpy.props.FloatProperty(name="Lateral (kN)", min=0)
    blockC: bpy.props.FloatProperty(name="Compresión (kN)", min=0)
    blockT: bpy.props.FloatProperty(name="Tracción (kN)", min=0)
    blockV: bpy.props.FloatProperty(name="Lateral (kN)", min=0)


def pile_options(props, project):
    from .metal_cap_design import PILE_KEYS

    return [
        dict(
            source=row.source,
            **{
                k: round(getattr(row, k), 5) if isinstance(getattr(row, k), float) else getattr(row, k)
                for k in PILE_KEYS
            },
        )
        for row in props.pileOptions
        if row.project == project
    ]


class LUMORA_OT_pile_option(bpy.types.Operator):
    bl_idname = "lumora.pile_option"
    bl_label = "Alternativa geotécnica de pilote"
    bl_description = "Indica diámetro y capacidades documentadas en el estudio geotécnico para evaluar otra alternativa"
    bl_options = {"UNDO"}
    index: bpy.props.IntProperty(default=-1)

    def execute(self, context):
        props = context.scene.lumora_space
        project = props.cycleProject.strip()
        if not project:
            return {"CANCELLED"}
        items = props.pileOptions
        if self.index >= 0:
            if self.index >= len(items) or items[self.index].project != project:
                return {"CANCELLED"}
            items.remove(self.index)
        else:
            current = [r.pileD for r in items if r.project == project]
            if len(current) >= 3 or props.pileD >= 2000:
                return {"CANCELLED"}
            item = items.add()
            item.project = project
            item.pileD = min(2000, max([props.pileD, *current]) + 50)
        return {"FINISHED"}


class SpaceOptions(bpy.types.PropertyGroup):
    pileOptions: bpy.props.CollectionProperty(type=PileOption)
    expanded: bpy.props.BoolProperty()
    data: bpy.props.BoolProperty(name="Cargas, estabilidad y pedestal")
    simpleWeb: bpy.props.BoolProperty(
        name="Articular vigas al alma",
        description="Solo secundarios con arriostramiento torsional independiente",
    )
    momentWeb: bpy.props.BoolProperty(
        name="Momento al alma",
        description="Predimensionar con diafragmas soldados y rigidez de giro finita",
    )
    jointK: bpy.props.FloatProperty(
        name="Rigidez de giro (MN·m/rad)",
        min=1,
        max=500,
        default=40,
        description="Rigidez supuesta de cada extremo a momento. Justificar con ensayos o análisis del nudo",
    )
    braceAxes: bpy.props.EnumProperty(
        name="Cruces sísmicas",
        items=[
            ("NONE", "Sin cruces", ""),
            ("X", "Eje X", ""),
            ("Y", "Eje Y", ""),
            ("XY", "Ambos ejes", ""),
        ],
    )
    braceK: bpy.props.FloatProperty(name="K · diagonal completa", min=1, max=3, default=1)
    braceMax: bpy.props.FloatProperty(name="Diámetro máximo (mm)", min=89, max=457, default=457)
    braceDrift: bpy.props.FloatProperty(name="Deriva objetivo (%)", min=0.05, max=2, default=2)
    gussetMax: bpy.props.IntProperty(name="Placa máxima (mm)", min=12, max=100, default=100)
    gussetK: bpy.props.FloatProperty(name="K · cartela", min=1, max=2, default=2)
    showCapacity: bpy.props.BoolProperty(name="Diseño por capacidad · PEAC")
    showBraces: bpy.props.BoolProperty(name="Diagonales por vano")
    beamWarp: bpy.props.EnumProperty(name="Alabeo · vigas", items=WARP)
    columnWarp: bpy.props.EnumProperty(name="Alabeo · columnas", items=WARP)
    twistLimit: bpy.props.FloatProperty(
        name="Giro admisible D+L (°)",
        description="Criterio de servicio del proyecto",
        default=1.0,
        min=0.01,
        max=15,
    )
    arm: bpy.props.FloatProperty(
        name="Brazo en vigas sin rótula (mm)",
        description="Excentricidad en y local de las cargas de gravedad, salvo peso propio",
        default=0,
        min=-1000,
        max=1000,
    )
    showWarp: bpy.props.BoolProperty(name="Torsión y alabeo por perfil")
    showEnds: bpy.props.BoolProperty(name="Ajustar perfil activo")
    windY: bpy.props.FloatProperty(name="WY (kN)", default=6, min=0, max=10000)
    quakeY: bpy.props.FloatProperty(name="EY (kN)", default=12, min=0, max=10000)
    rx: bpy.props.FloatProperty(name="R en X", default=3, min=1, max=8)
    ry: bpy.props.FloatProperty(name="R en Y", default=3, min=1, max=8)
    lb: bpy.props.FloatProperty(name="Lb 3D (m) · 0 = tramo", default=0, min=0, max=100)
    fc: bpy.props.FloatProperty(name="Pedestal · f'c (MPa)", default=28, min=17, max=55)
    pedestal: bpy.props.FloatProperty(name="Lado (mm)", default=1200, min=350, max=3000)
    depth: bpy.props.FloatProperty(name="Altura (mm)", default=600, min=250, max=3000)
    anchorMode: bpy.props.EnumProperty(
        name="Anclajes",
        items=[
            ("FOUR", "4 barras · básico", "Estudio clásico con cuatro anclajes, sin jaula ni llave"),
            ("AUTO", "Optimizar · con y sin llave", "Compara grupos por masa estimada de acero"),
            ("KEY", "Optimizar · con llave", "Todo el corte directo se transfiere a la llave"),
            ("RODS", "Optimizar · sin llave", "Las barras reciben corte y torsión"),
        ],
        default="AUTO",
    )
    maxAnchors: bpy.props.IntProperty(name="Máx. barras de anclaje", min=4, max=16, default=12)
    cover: bpy.props.FloatProperty(name="Recubrimiento (mm)", min=40, max=100, default=50)
    grout: bpy.props.FloatProperty(name="Grout (mm)", min=0, max=75, default=25)
    cageFy: bpy.props.FloatProperty(name="Armadura · fy (MPa)", min=280, max=420, default=420)
    exposeCage: bpy.props.BoolProperty(name="Ocultar hormigón y grout", update=expose_cage)
    resizeAnchors: bpy.props.BoolProperty(
        name="Redimensionar anclajes y horquillas",
        description="Si falla el grupo, evaluar doble U y llave ajustada para corte y torsión. Requiere revisión del detalle especial",
    )
    optimizeSTM: bpy.props.BoolProperty(
        name="Optimizar con bielas y tirantes 3D",
        description="Comparar la llave maciza con un cajón y diafragmas, collares y cuatro bielas por cabeza. Requiere revisión estructural",
    )
    jacket: bpy.props.BoolProperty(name="Reforzar el pie de las columnas", default=False)
    jacketSide: bpy.props.FloatProperty(name="Espesor lateral (mm)", default=55, min=10, max=80)
    jacketHeight: bpy.props.FloatProperty(name="Alto de chapas (mm)", default=900, min=300, max=3000)
    hookReserve: bpy.props.FloatProperty(
        name="Reserva superior U (mm)",
        min=0,
        max=100,
        description="Margen adicional del proyecto sobre el desarrollo teórico. Vuelve a buscar geometrías",
    )
    cycleProject: bpy.props.StringProperty(name="Código de proyecto", maxlen=120)
    customSleeve: bpy.props.StringProperty(name="Modelo de manguito", maxlen=120)
    customBar: bpy.props.EnumProperty(
        name="Ø de barra", items=[(str(i), str(i) + " mm", "") for i in (20, 25, 28, 32)], default="25"
    )
    customOuter: bpy.props.FloatProperty(name="Ø exterior (mm)", min=1, max=96, default=46)
    customLength: bpy.props.FloatProperty(name="Longitud (mm)", min=1, max=960, default=228)
    positionCoupler: bpy.props.BoolProperty(name="Posición · EL25P8 · Ø25")
    optimizeClosures: bpy.props.BoolProperty(name="Optimizar anclajes y cierres")
    sleeveOD: bpy.props.FloatProperty(name="Ø exterior / Ø barra", min=1.1, max=3, default=1.4)
    sleeveLength: bpy.props.FloatProperty(name="Longitud / Ø barra", min=3, max=20, default=6)
    closureBudget: bpy.props.FloatProperty(name="Acero adicional máximo (%)", min=0, max=25, default=2)
    linkResistance: bpy.props.FloatProperty(
        name="Cierre del cerco (kN/rama)",
        min=0,
        max=2000,
        description="Resistencia de diseño acreditada para el cierre bajo inversiones de carga. Cero indica que falta el dato",
    )
    cyclicRange: bpy.props.FloatProperty(
        name="Rango cíclico admisible (kN/perno)",
        min=0,
        max=10000,
        description="Solo con ensayo aplicable al detalle y al protocolo del proyecto. Cero indica que falta el dato",
    )
    stretchLength: bpy.props.FloatProperty(
        name="Longitud libre comprobada (mm)",
        min=0,
        max=3000,
        description="Tramo con deformación libre por perno en la alternativa dúctil. Cero indica que falta el dato",
    )
    roughJoint: bpy.props.BoolProperty(
        name="Junta rugosa verificada",
        description="Junta limpia con rugosidad intencional de unos 6 mm de amplitud total",
    )
    maxRodIn: bpy.props.FloatProperty(name="Perno máximo (pulg)", min=1.5, max=2.5, default=2.5)
    maxBasePlate: bpy.props.FloatProperty(name="Placa especial máx. (mm)", min=100, max=400, default=320)
    maxKeySide: bpy.props.FloatProperty(name="Lado máx. llave (mm)", min=400, max=1200, default=1000)
    foundation: bpy.props.BoolProperty(name="Redimensionar pedestal y zapata")
    allowable: bpy.props.FloatProperty(name="Admisible bruta (kPa)", min=0, max=100000)
    soilUlt: bpy.props.FloatProperty(name="Última bruta (kPa)", min=0, max=1000000)
    soilMu: bpy.props.FloatProperty(name="Fricción base / suelo", min=0, max=1.5)
    slideFS: bpy.props.FloatProperty(name="FS deslizamiento", default=1.5, min=1, max=5)
    liveMax: bpy.props.FloatProperty(name="L máxima / normal", min=0, max=10)
    pedestalLimit: bpy.props.FloatProperty(name="Lado máximo (mm)", default=2000, min=350, max=3000)
    depthLimit: bpy.props.FloatProperty(name="Altura máxima (mm)", default=1200, min=250, max=3000)
    footSide: bpy.props.FloatProperty(name="Lado inicial (mm)", default=2200, min=600, max=8000)
    footThickness: bpy.props.FloatProperty(name="Espesor inicial (mm)", default=500, min=300, max=3000)
    footLimit: bpy.props.FloatProperty(name="Lado máximo (mm)", default=4400, min=600, max=8000)
    footMaxH: bpy.props.FloatProperty(name="Espesor máximo (mm)", default=1500, min=300, max=3000)
    sharedMode: bpy.props.EnumProperty(
        name="Cimentación",
        items=[
            ("OFF", "Solo zapatas aisladas", ""),
            ("AUTO", "Comparar todas", "Priorizar el menor volumen en rango"),
            *((k, v, "") for k, v in space.metal_collective.NAMES.items()),
        ],
        default="OFF",
    )
    sharedAxis: bpy.props.EnumProperty(
        name="Agrupar por",
        items=[("AUTO", "Ambos ejes", ""), ("X", "Pares en X", ""), ("Y", "Pares en Y", "")],
    )
    sharedEdge: bpy.props.FloatProperty(name="Eje a borde máx. (mm)", default=2700, min=500, max=6000)
    sharedBeam: bpy.props.FloatProperty(name="Ancho máx. viga (mm)", default=1000, min=400, max=2000)
    pileD: bpy.props.FloatProperty(name="Diámetro (mm)", default=750, min=350, max=2000)
    pileLength: bpy.props.FloatProperty(name="Longitud (m)", min=0, max=100)
    pileArm: bpy.props.FloatProperty(name="Brazo lateral (m)", min=0, max=30)
    pileTie: bpy.props.BoolProperty(name="Pilotes diseñados a tracción")
    pileEfficiency: bpy.props.FloatProperty(name="Eficiencia de grupo", min=0, max=1)
    pileC: bpy.props.FloatProperty(name="Compresión (kN)", min=0)
    pileT: bpy.props.FloatProperty(name="Tracción (kN)", min=0)
    pileV: bpy.props.FloatProperty(name="Lateral (kN)", min=0)
    pileCs: bpy.props.FloatProperty(name="Compresión (kN)", min=0)
    pileTs: bpy.props.FloatProperty(name="Tracción (kN)", min=0)
    pileVs: bpy.props.FloatProperty(name="Lateral (kN)", min=0)
    blockC: bpy.props.FloatProperty(name="Compresión (kN)", min=0)
    blockT: bpy.props.FloatProperty(name="Tracción (kN)", min=0)
    blockV: bpy.props.FloatProperty(name="Lateral (kN)", min=0)
    compareShared: bpy.props.BoolProperty(name="Ver casos y dimensiones")
    hideRebar: bpy.props.BoolProperty(name="Ocultar armadura física", update=hide_mesh)
    showCapTies: bpy.props.BoolProperty(name="Tirantes inclinados", update=show_pile_path)
    tieFilter: bpy.props.EnumProperty(
        name="Barras",
        items=[
            ("ALL", "Todas", ""),
            ("MOVE", "Por reubicar", "Interferencias pendientes"),
            ("Cruce_tirantes", "Con otros tirantes", "Separación insuficiente"),
            ("Cruce_malla", "Con la malla", "Solape físico"),
            ("Cruce_fuste", "Con el fuste", "Solape con longitudinales"),
            ("KEEP", "Resto del trazado", "Sin el subconjunto por reubicar"),
        ],
        update=show_pile_path,
    )
    showPileSTM: bpy.props.BoolProperty(name="Trayectoria a pilotes", update=show_pile_path)
    pathPile: bpy.props.IntProperty(name="Pilote · 0 para todos", min=0, default=0, update=show_pile_path)
    showSTM: bpy.props.BoolProperty(name="Bielas y tirantes", update=show_stm)
    compareBases: bpy.props.BoolProperty(name="Comparar grupos por apoyo")
    overlay: bpy.props.PointerProperty(type=bpy.types.Object)
    caption: bpy.props.StringProperty()
    step: bpy.props.IntProperty(name="Caso", min=1, default=1, update=metal_space_scene.update_motion)
    factor: bpy.props.FloatProperty(
        name="Amplificación", min=0, max=2000, default=50, update=metal_space_scene.update_motion
    )
    visible: bpy.props.BoolProperty(
        name="Deformada nodal", default=True, update=metal_space_scene.update_motion
    )


def read(scene, names):
    if not 1 <= len(names) <= 48:
        raise ValueError("Selecciona entre 1 y 48 perfiles I de Lumora")
    bars = []
    for name in names:
        obj = scene.objects.get(name)
        if not obj or obj.mode != "OBJECT":
            raise ValueError("Verifica los perfiles en modo Objeto")
        row = planar.inspect_bar(scene, obj)
        a, b = sorted([[round(v, 1) for v in pt] for pt in row.pop("points")])
        normal = row.pop("normal")
        if abs(normal.z) > 1e-5 or max(abs(normal.x), abs(normal.y)) < 0.999999:
            raise ValueError(name + " · Alinea el alma con X o Y")
        settings = obj.lumora_steel_ends
        if settings.mode != "DEFAULT":
            row["warp"] = settings.mode
        if row["kind"] == "BEAM" and settings.web != "DEFAULT":
            row["simpleWeb"] = settings.web == "PIN"
            row["momentWeb"] = settings.web == "MOMENT"
        if row["kind"] == "BEAM" and settings.noBrace:
            row["noBrace"] = True
        bars.append(dict(**row, a=a, b=b, web=0 if abs(normal.y) > 0.99 else 1))
    o = planar.options(scene)
    for key in ("diameter", "rows", "plate", "weld", "station", "prying"):
        o[key] = space.OPTIONS[key]
    for key in ("windY", "quakeY", "rx", "ry", "fc", "depth", "pedestal", "lb"):
        o[key] = round(getattr(scene.lumora_space, key), 5)
    for key in (
        *space.metal_foundation.DEFAULTS,
        *space.metal_collective.DEFAULTS,
        "anchorMode",
        "maxAnchors",
        "cover",
        "grout",
        "cageFy",
        "simpleWeb",
        "beamWarp",
        "columnWarp",
        "twistLimit",
        "arm",
        "momentWeb",
        "jointK",
        "braceAxes",
        "braceK",
        "braceMax",
        "braceDrift",
        "gussetMax",
        "gussetK",
    ):
        value = getattr(scene.lumora_space, key)
        o[key] = round(value, 5) if isinstance(value, float) else value
    if not o.get("site"):
        o["storage"] = False
    else:
        o["quakeY"] = 0.0
        o.update(rx=o["site"]["rx"], ry=o["site"]["ry"])
    project = o["cycleProject"].strip()
    o["cycleRecords"] = metal_cyclic.parse(scene.get(metal_cyclic.storage(project)), project)
    if o["sharedMode"] in ("AUTO", "PILE") and o.get("foundation") and project:
        entries = pile_options(scene.lumora_space, project)
        if entries:
            from .metal_cap_design import profiles

            o["pileOptions"] = entries
            profiles(o)
    return bars, o


@lru_cache(maxsize=1)
def _study(bars, options):
    # Immutable input and a single read-only result. A changed profile, load,
    # pedestal or anchorage option invalidates both preview and export.
    return space.calculate(json.loads(bars), json.loads(options))


def inspect(scene, recalculate=False):
    record = json.loads(scene[KEY])
    bars, o = read(scene, record["names"])
    if identity("space/11", encode(bars), encode(o)) != record["source"]:
        raise ValueError("Estudio 3D desactualizado. Recalcula la selección.")
    if recalculate:
        return _study(encode(bars), encode(o))
    return record["summary"]


def example(ctx, braced=False):
    s = ctx.scene
    kit = Kit(s, s.cursor.location)
    shape = (0.58, 0.32, 0.026, 0.020) if braced else (0.42, 0.22, 0.018, 0.012)
    secondary_shape = (0.26, 0.18, 0.014, 0.010) if braced else (0.26, 0.15, 0.012, 0.009)
    s.lumora_space.braceAxes = "XY" if braced else "NONE"
    s.lumora_space.anchorMode = "AUTO" if braced else "KEY"
    if braced:
        s.lumora_space.pedestal = max(1400, s.lumora_space.pedestal)
    for x in (0, 6):
        for y in (0, 4.5):
            col = kit.profile((x, y, 0), (x, y, 3.2), *shape, kit.dark, "IfcColumn")
            col.lumora_steel_ends.mode = "I"
        secondary = kit.profile((x, 0, 3.2), (x, 4.5, 3.2), *secondary_shape, kit.paint)
        secondary.lumora_steel_ends.web = "MOMENT" if braced else "PIN"
    for y in (0, 4.5):
        shape_x = (0.42, 0.30, 0.024, 0.014) if braced else (0.30, 0.16, 0.014, 0.010)
        beam = kit.profile((0, y, 3.2), (6, y, 3.2), *shape_x, kit.paint)
    ctx.view_layer.update()
    for obj in ctx.selected_objects:
        obj.select_set(False)
    for obj in kit.root.objects:
        obj.select_set(True)
    ctx.view_layer.objects.active = beam
    if s.lumora_space.lb == 0:
        s.lumora_space.lb = 1.5


def preview(ctx, r):
    from .metal_panel import camera

    source = ctx.scene
    s = bpy.data.scenes.new("Lumora · Acero 3D")
    try:
        s.unit_settings.system = "METRIC"
        s.lumora_struct_view = "STEEL"
        s["lumora_space_view"] = report.summary(r)["revision"][:12]
        s["lumora_space_cases"] = len(r["model"]["cases"])
        if "studyLimit" in r["options"]:
            s.name = "Lumora · SIMULACIÓN DE ANCHO"
            s["Simulacion_lado_maximo_mm"] = r["options"]["studyLimit"]
        if "keyStudy" in r["options"]:
            s.name = "Lumora · SIMULACIÓN DE TRANSFERENCIA"
            s["Limite_pedestal_mm"] = r["options"]["pedestalLimit"]
            s["Hormigon_original_MPa"] = r["options"]["keyStudy"]["original"]
            s["Hormigon_simulado_MPa"] = r["options"]["fc"]
            s["Estado"] = "Prediseño pendiente de revisión. No apto para construcción."
        metal_space_scene.build(s, r)
        ctx.window.scene = s
        camera(ctx, 20 if "Apoyo_critico" in s else 1)
    except Exception:
        ctx.window.scene = source
        bpy.data.scenes.remove(s)
        raise


class LUMORA_OT_space_steel(bpy.types.Operator):
    bl_idname = "lumora.space_steel"
    bl_label = "Acero espacial · NEC / AISC"
    bl_description = "Selecciona perfiles de acero y comprueba ejes, apoyos, cargas y uniones antes del cálculo espacial"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[(a, a, "") for a in ("EXAMPLE", "BRACED", "CALCULATE", "PREVIEW", "CLEAR")],
        options={"SKIP_SAVE"},
    )

    def execute(self, ctx):
        scene = ctx.scene
        try:
            if ctx.mode != "OBJECT" or scene.get("lumora_space_view"):
                raise ValueError("Usa la escena original en modo Objeto")
            if self.action == "EXAMPLE":
                example(ctx)
                self.report(
                    {"INFO"},
                    "Ejemplo · vigas Y simples, alabeo fijo al pie. Confirma cargas y arriostramiento.",
                )
            elif self.action == "BRACED":
                example(ctx, True)
                self.report(
                    {"INFO"},
                    "Cruces X/Y y momento al alma en Y · confirma cargas, sistema, pedestal y rigidez",
                )
            elif self.action == "CLEAR":
                scene.pop(KEY, None)
            elif self.action == "PREVIEW":
                preview(ctx, inspect(scene, True))
            else:
                names = sorted(obj.name for obj in ctx.selected_objects)
                bars, o = read(scene, names)
                result = _study(encode(bars), encode(o))
                scene[KEY] = encode(
                    dict(
                        names=names,
                        source=identity("space/11", encode(bars), encode(o)),
                        summary=report.summary(result),
                    )
                )
                self.report({"INFO"}, f"{len(bars)} perfiles · Revisiones pendientes · {result['pending']}")
            return {"FINISHED"}
        except ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_space_pdf(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.space_pdf"
    bl_label = "Memoria de acero 3D"
    bl_description = "Guarda los resultados del análisis espacial de acero para su revisión profesional"
    filename_ext = ".pdf"
    filter_glob: bpy.props.StringProperty(default="*.pdf", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            Path(self.filepath).write_bytes(report.document(inspect(ctx.scene, True)))
            return {"FINISHED"}
        except ERRORS + (OSError,) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def show_capacity(box, cp):
    from .structural_panel import _line
    from .metal_capacity_report import status

    _line(
        box,
        f"{cp['cases']} casos resueltos · {len(cp['failed'])} pendientes",
        "ERROR" if cp["failed"] else "INFO",
    )
    _line(
        box,
        "CP5 y CP7 · C indica compresión esperada y P pospandeo al 30 %. Fuerzas en kN y momentos en kN·m.",
    )
    for g in cp["bays"]:
        row = box.box()
        _line(
            row,
            f"{g['axis']} · {g['name']} · {g['failed']} fuera de rango",
            "ERROR" if g["failed"] else "INFO",
        )
        _line(row, f"Compresión {g['buckling'] / 1000:.1f} · Pospandeo {g['post'] / 1000:.1f}")
        _line(row, f"Unión · T {g['T'] / 1000:.1f} · C {g['C'] / 1000:.1f} · M {g['M'] / 1e6:.1f}")
        for key, title in (("cap", "Tapa"), ("cross", "Cruce")):
            part = g[key]
            _line(row, f"{title} · {part.get('t', '–')} mm · " + status(part))
        for e in g["ends"]:
            _line(
                row,
                f"Nudo {e['node'] + 1} · Cartelas 2 × {e.get('t', '–')} mm · Filete {e.get('leg', '–')} mm · "
                + status(e),
            )
    row = box.box()
    row.label(text="Columnas · Capacidad")
    for c in cp["columns"]:
        _line(
            row,
            f"{c['name']} · Compresión {c['compression'] / 1000:.1f} · Tracción {c['tension'] / 1000:.1f} · H1 {c['h1']:.1%} · {c['case']}",
            "ERROR" if c["peak"] > 1 else "INFO",
        )
    row = box.box()
    _line(row, "Apoyos · NEC 7.5 · Máximos por componente")
    for a in cp["supports"]:
        _line(
            row,
            f"{a['name']} · Compresión {a['down'] / 1000:.1f} · Levantamiento {a['up'] / 1000:.1f} · Vx {a['vx'] / 1000:.1f} · Vy {a['vy'] / 1000:.1f}",
        )


def draw(ui, ctx):
    from .structural_panel import _line

    scene = ctx.scene
    props = scene.lumora_space
    box = ui.box()
    from . import metal_layout_ui

    if scene.get(metal_layout_ui.VIEW):
        box.label(text="Encepado · Estudio por coordenadas")
        if "layout_summary" in scene:
            metal_layout_ui.metal_layout_scene.draw(box, scene)
            if scene.get("layout_index", -1) >= 0:
                return
            box.prop(props, "hideRebar", toggle=True)
        box.prop(props, "exposeCage", text="Ocultar hormigón", toggle=True)
        box.prop(props, "showSTM", toggle=True)
        if props.showSTM:
            _line(box, "Bielas rojas y tirantes azules. Cada campo representa su propio caso crítico.")
        return
    if scene.get("lumora_space_view"):
        box.label(text="Revisión " + scene["lumora_space_view"])
        for i, title in enumerate(
            (
                "Conjunto",
                "Recorte CVSR",
                "Placa base",
                "Unión al alma",
                "Momento al alma",
                "Cruces sísmicas",
                "Cartela soldada",
                "Cruce central",
                "Armadura y anclajes",
                "Llave de cortante",
                "Zapata y horquillas",
                "Bielas y tirantes",
                "Cimentación conjunta",
                "Armadura de cimentación",
                "Reacciones en pilotes",
                "Doble horquilla y cercos de llave",
                "Anclaje crítico · bielas y tirantes 3D",
                "Llave en cajón · sin tapa",
                "Pie reforzado · chapas y CJP",
                "Llave → cercos → encepado",
            ),
            1,
        ):
            if any(x.get("lumora_bridge_camera") == i for x in scene.objects if x.type == "CAMERA"):
                box.operator("lumora.metal", text=title, icon="CAMERA_DATA").view = i
        if scene.camera and scene.camera.get("lumora_bridge_camera") == 20:
            _line(
                box,
                f"Solo simulación · {scene['Apoyo_critico']} · D/C regional {scene['DC_region_D']:.4f}",
                "ERROR",
            )
            _line(
                box,
                "Coral · compresión. Turquesa · tracción. Selecciona una barra para ver su fuerza. Vuelve a Conjunto para revisar las armaduras.",
            )
            return
        if scene.camera and scene.camera.get("lumora_bridge_camera") in (17, 18):
            _line(box, "Vista aislada · vuelve a Conjunto para ver todos los componentes.")
            if scene.camera.get("lumora_bridge_camera") == 17:
                _line(
                    box,
                    "Coral · compresión. Turquesa · tracción. El diagrama muestra el anclaje de mayor tracción por apoyo.",
                )
            else:
                _line(
                    box,
                    "Se oculta la tapa para inspeccionar las paredes y los diafragmas soldados del cajón.",
                )
            return
        if any(ob.get("lumora_cover") for ob in scene.objects):
            box.prop(props, "exposeCage", toggle=True)
        if any(ob.get("Pilote") for ob in scene.objects):
            _line(
                box,
                "Reacciones de un mismo caso · naranja en tracción y azul en compresión. Selecciona el pilote para ver las fuerzas.",
            )
        if scene.get("pile_path_case"):
            box.prop(props, "showPileSTM", toggle=True)
            if scene.get("cap_tie_count"):
                box.prop(props, "showCapTies", toggle=True)
                if props.showCapTies:
                    box.prop(props, "tieFilter")
                    box.label(
                        text=f"{scene['cap_tie_count']} barras · {scene['cap_move_count']} por reubicar"
                    )
            if props.showPileSTM or props.showCapTies:
                box.prop(props, "pathPile")
                if props.pathPile > scene["pile_path_count"]:
                    _line(box, f"Selecciona desde 0 hasta {scene['pile_path_count']}.", "ERROR")
                _line(
                    box,
                    "Caso simultáneo "
                    + scene["pile_path_case"]
                    + " · Coral en compresión y turquesa en tracción. Selecciona una barra para consultar los kN.",
                )
                _line(
                    box,
                    "Las fuerzas de los pilotes originales y el diagrama local pueden pertenecer a otro caso.",
                    "ERROR",
                )
        if any(ob.get("lumora_stm") for ob in scene.objects):
            box.prop(props, "showSTM", toggle=True)
            box.prop(props, "hideRebar", toggle=True)
            if props.showSTM:
                _line(
                    box,
                    "Coral · compresión. Turquesa · tracción. Diagrama analítico del caso indicado en cada barra.",
                )
        box.prop(props, "visible", toggle=True)
        if props.visible:
            box.prop(props, "step", text=f"Caso de {scene['lumora_space_cases']}")
            box.label(text=props.caption)
            box.prop(props, "factor")
        _line(
            box,
            "Las líneas naranjas son vigas sin detalle. La deformada une nudos y solo aparece en el visor. Vuelve con el selector de escenas.",
            "INFO",
        )
        return
    box.prop(
        props,
        "expanded",
        text="Pórtico 3D · Uniones y cruces",
        icon="TRIA_DOWN" if props.expanded else "TRIA_RIGHT",
        emboss=False,
    )
    if not props.expanded:
        return

    def button(group, action, text, icon):
        group.operator("lumora.space_steel", text=text, icon=icon).action = action

    exchange = box.box()
    exchange.label(text="Tekla Structures · ETABS")
    _line(
        exchange,
        "Pega el código de vínculo en el complemento de origen para comparar y sincronizar las barras.",
    )
    exchange.operator("lumora.copy_member_axis", icon="ARROW_LEFTRIGHT")
    exchange.operator("lumora.assign_member", icon="MODIFIER")
    exchange.operator("lumora.member_forces", icon="SPREADSHEET")
    matches = exchange.row(align=True)
    matches.operator("lumora.relay_member", text="Copiar perfil").operation = "profile"
    matches.operator("lumora.relay_member", text="Copiar material").operation = "material"
    exchange.operator("lumora.members_in", text="Importar barras JSON", icon="IMPORT")
    exchange.operator("lumora.members_out", text="Localizar selección en origen", icon="EXPORT")
    _line(exchange, "Solo ejes y perfiles I. La selección de vuelta usa las referencias originales.")
    button(box, "EXAMPLE", "Insertar ejemplo 3D", "ADD")
    button(box, "BRACED", "Ejemplo con cruces X/Y", "MOD_WIREFRAME")
    metal_layout_ui.draw(box, ctx)
    m = scene.lumora_metal
    _line(
        box,
        "Selecciona perfiles I con ejes X, Y y Z. Las cargas de viga y el acero se comparten con el cálculo plano. Confirma Lb y los apoyos.",
        "INFO",
    )
    box.prop(m, "grade", text="Acero")
    box.prop(props, "lb")
    box.prop(props, "momentWeb")
    if not props.momentWeb:
        box.prop(props, "simpleWeb")
    box.prop(props, "jointK")
    box.prop(props, "braceAxes")
    if props.braceAxes != "NONE":
        for key in ("braceK", "braceMax", "braceDrift", "gussetMax", "gussetK"):
            box.prop(props, key)
        _line(
            box,
            "Se coloca una cruz bajo cada viga del eje elegido. Puedes excluir vanos en Ajustar perfil activo. Para sismo automático elige Acero arriostrado en cada eje con cruces.",
            "INFO",
        )
    box.prop(props, "beamWarp")
    box.prop(props, "columnWarp")
    box.prop(props, "arm")
    box.prop(props, "twistLimit")
    if ctx.object and ctx.object.type == "MESH":
        box.prop(props, "showEnds", toggle=True)
        if props.showEnds:
            ends = ctx.object.lumora_steel_ends
            box.label(text=ctx.object.name)
            box.prop(ends, "mode")
            box.prop(ends, "web")
            box.prop(ends, "noBrace")
            _line(
                box,
                "El ajuste individual prevalece. El extremo i es el de menor coordenada. La unión al alma solo afecta a vigas.",
                "INFO",
            )
    _line(
        box,
        "La articulación libera el alabeo. Confirma el arriostramiento independiente y el sistema sísmico en ambos ejes.",
        "INFO",
    )
    box.prop(props, "data", toggle=True)
    if props.data:
        for key in ("dead", "live", "roof", "rain", "hail", "deflection", "kx", "ky"):
            box.prop(m, key)
        box.prop(m, "wind", text="WX (kN)")
        box.prop(props, "windY")
        box.prop(m, "autoQuake")
        if m.autoQuake:
            for key in (
                "zone",
                "soil",
                "region",
                "importance",
                "plan",
                "elevation",
                "systemx",
                "systemy",
                "rx",
                "ry",
                "specific",
                "sax",
                "say",
                "irregular",
            ):
                box.prop(scene.lumora_site, key)
            box.prop(m, "storage")
        else:
            box.prop(m, "quake", text="EX (kN)")
            for key in ("quakeY", "rx", "ry"):
                box.prop(props, key)
    support = box.box()
    support.label(text="Placa base y pedestal")
    for key in ("fc", "pedestal", "depth", "anchorMode"):
        support.prop(props, key)
    if props.anchorMode != "FOUR":
        for key in ("maxAnchors", "grout", "cover", "cageFy"):
            support.prop(props, key)
        _line(
            support,
            "Grupos de 4, 6, 8, 12 o 16 barras. La jaula del pedestal no sustituye la verificación del cono ni del borde.",
        )

    if props.anchorMode != "FOUR" or props.foundation:
        support.prop(props, "foundation", toggle=True)
        if props.foundation:
            if props.anchorMode == "FOUR":
                _line(support, "Selecciona anclajes optimizados para estudiar la cimentación.", "ERROR")
            for key in ("pedestalLimit", "depthLimit"):
                support.prop(props, key)
            pad = support.box()
            pad.label(text="Zapata cuadrada · límites")
            for key in ("footSide", "footLimit", "footThickness", "footMaxH"):
                pad.prop(props, key)
            pad.label(text="Estudio geotécnico")
            for key in ("allowable", "soilMu", "slideFS", "soilUlt", "liveMax"):
                pad.prop(props, key)
            _line(
                pad,
                "Indica presión admisible y fricción. Para comprobar FSIM añade presión última y L máxima / normal. Sin asentamientos.",
                "INFO",
            )
            pad.prop(props, "resizeAnchors", toggle=True)
            if props.resizeAnchors:
                pad.prop(props, "jacket", toggle=True)
                if props.jacket:
                    pad.prop(props, "jacketSide")
                    pad.prop(props, "jacketHeight")
                    _line(
                        pad,
                        "Ensayo con dos chapas por pie. Recalcula masa y rigidez. Revisa las cartelas y la transición.",
                    )
                pad.label(text="Transferencia y anclaje cíclico")
                pad.prop(props, "cycleProject")
                for k in ("hookReserve", "linkResistance", "cyclicRange", "stretchLength", "roughJoint"):
                    pad.prop(props, k)
                _line(
                    pad,
                    "Cierre, rango y longitud en cero quedan pendientes. Introduce datos justificados del proyecto.",
                )
                pad.prop(props, "optimizeClosures", toggle=True)
                if props.optimizeClosures:
                    pad.prop(props, "positionCoupler", toggle=True)
                    if not props.positionCoupler:
                        pad.prop(props, "customSleeve")
                        if props.customSleeve.strip():
                            for k in ("customBar", "customOuter", "customLength"):
                                pad.prop(props, k)
                    if props.positionCoupler:
                        _line(pad, "Envolvente comercial Ø46 × 228 mm · comprobar montaje y barra.")
                    for k in (
                        ("closureBudget",)
                        if props.positionCoupler or props.customSleeve.strip()
                        else ("sleeveOD", "sleeveLength", "closureBudget")
                    ):
                        pad.prop(props, k)
                    _line(
                        pad,
                        "Dimensiones ilustrativas. Verifica el catálogo y la resistencia cíclica del manguito para el diámetro elegido.",
                    )
                pad.operator(
                    "lumora.open_ai", text="Fichas y ensayos · Rediseñar con IA", icon="VIEWZOOM"
                ).cycle_tests = True
                pad.operator("lumora.cycles_template", icon="EXPORT")
                pad.operator("lumora.cycles_load", icon="IMPORT")
                if metal_cyclic.storage(props.cycleProject.strip()) in scene:
                    pad.operator("lumora.cycles_clear", icon="X")
                pad.prop(props, "optimizeSTM", toggle=True)
                if props.optimizeSTM:
                    _line(
                        pad,
                        "Compara masa y espesor con la llave maciza. Las comprobaciones sin refuerzo siguen visibles.",
                    )
                _line(pad, "Detalle especial · llave ajustada para V y Mz. Validar con el especialista.")
                if props.anchorMode == "RODS":
                    _line(pad, "Selecciona anclajes con llave o modo automático.", "ERROR")
                _line(pad, "Ejemplo X/Y · prueba con 16 barras y lado máximo de pedestal de 2400 mm.")
                for k in ("maxRodIn", "maxBasePlate", "maxKeySide"):
                    pad.prop(props, k)
            pad.prop(props, "sharedMode")
            mode = props.sharedMode
            if mode != "OFF":
                pad.prop(props, "sharedEdge")
                if mode in ("AUTO", "BEAM", "COMBINED"):
                    pad.prop(props, "sharedAxis")
                if mode in ("AUTO", "BEAM"):
                    pad.prop(props, "sharedBeam")
                _line(
                    pad,
                    "La comparación usa el espesor inicial y máximo indicados arriba. Comprueba el desarrollo en la cimentación.",
                )
                if mode in ("AUTO", "PILE"):
                    pile = pad.box()
                    pile.label(text="Pilotes · estudio de suelo")
                    for k in ("pileD", "pileLength", "pileArm", "pileEfficiency", "pileTie"):
                        pile.prop(props, k)
                    for title, keys in (
                        ("Admisible por pilote", ("pileCs", "pileVs", "pileTs")),
                        ("Diseño por pilote", ("pileC", "pileV", "pileT")),
                        ("Diseño del bloque", ("blockC", "blockV", "blockT")),
                    ):
                        pile.label(text=title)
                        for k in keys[: 3 if props.pileTie else 2]:
                            pile.prop(props, k)
                    _line(
                        pile,
                        "Capacidades en cabeza para la longitud y diámetro indicados. Verifica el efecto de grupo y el anclaje al encepado.",
                    )
                    project = props.cycleProject.strip()
                    pile.label(text="Diámetros alternativos · IA")
                    if not project:
                        _line(pile, "Configura el código de proyecto para documentar alternativas.")
                    else:
                        options = [(i, r) for i, r in enumerate(props.pileOptions) if r.project == project]
                        if not options:
                            _line(
                                pile,
                                "Sin fichas solo se comparan diámetros con las capacidades iniciales, sin sustituir el pilote.",
                            )
                        for i, opt in options:
                            card = pile.box()
                            card.prop(opt, "source")
                            for k in ("pileD", "pileLength", "pileArm", "pileEfficiency", "pileTie"):
                                card.prop(opt, k)
                            for label, keys in (
                                ("Servicio", ("pileCs", "pileVs", "pileTs")),
                                ("Diseño", ("pileC", "pileV", "pileT")),
                                ("Bloque", ("blockC", "blockV", "blockT")),
                            ):
                                card.label(text=label)
                                for k in keys[: 3 if opt.pileTie else 2]:
                                    card.prop(opt, k)
                            card.operator(
                                "lumora.pile_option", text="Quitar alternativa", icon="REMOVE"
                            ).index = i
                        if len(options) < 3 and props.pileD < 2000:
                            pile.operator(
                                "lumora.pile_option", text="Añadir diámetro documentado", icon="ADD"
                            )
    button(box, "CALCULATE", "Analizar y dimensionar", "DRIVER")
    if KEY not in scene:
        return
    try:
        s = inspect(scene)
    except ERRORS:
        _line(box, "Datos o perfiles modificados. Recalcula la selección.", "ERROR")
        button(box, "CLEAR", "Quitar estudio", "TRASH")
        return
    box.label(text=f"{s['bars']} perfiles · {s['nodes']} nudos · {s['cases']} casos")
    box.label(text=f"Deriva máx. {s['drift']:.3%} · Pendientes {s['pending']}")
    _line(
        box,
        "Prediseño. Revisa la precalificación, las soldaduras críticas y los anclajes antes de fabricar.",
        "ERROR",
    )
    button(box, "PREVIEW", "Ver detalles y deformada", "CAMERA_DATA")
    box.operator("lumora.space_pdf", text="Memoria 3D · PDF", icon="FILE_TICK")
    for reason in s["reviews"]:
        _line(box, reason, "ERROR")
    if s.get("shared"):
        study = s["shared"]
        panel = box.box()
        panel.label(text="Cimentación conjunta")
        if "uplift" in study:
            _line(
                panel,
                f"Levantamiento máximo {study['uplift']:.1f} kN · {study['ultimate']} casos simultáneos de resistencia",
            )
        panel.prop(props, "compareShared", toggle=True)
        for i, row in enumerate(study["alternatives"]):
            tag = "Prediseño · " if i == study["selected"] else ""
            _line(
                panel,
                tag + row["title"] + " · " + (row["error"] or f"{row['volume']:.2f} m³"),
                "ERROR" if row["error"] else "INFO",
            )
            if i != study["selected"] and not props.compareShared:
                continue
            if "h" in row:
                _line(panel, f"{row['tested']} ensayos · h {row['h']:.2f} m · {row['case']}")
                if row["beam"]:
                    _line(panel, f"Viga de {row['beam']:.2f} m de ancho")
            if "pileSTM" in row:
                path = row["pileSTM"]
                if "peak" in path:
                    _line(
                        panel,
                        f"Encepado 3D · {path['cases']} casos · D/C {path['peak']:.3f} · Tirante crítico {path['tieArea']:.0f} mm²",
                    )
                if "optimization" in path:
                    opts = path["optimization"]
                    plan = path["rebar"]
                    _line(
                        panel,
                        f"{opts['solved']} análisis 3D · {plan['bars']} barras inclinadas · {plan['kg']:.0f} kg",
                    )
                    if plan.get("routing"):
                        rt = plan["routing"]
                        _line(
                            panel,
                            f"Trazado Ø{opts['diameter']:g} mm · {rt['before']['pairs']} a {rt['after']['pairs']} interferencias",
                        )
                        for variant in opts["diameters"]:
                            tag = {"BASE": "Inicial", "PROJECT": "Proyecto", "SCREEN": "Simulación"}[
                                variant["mode"]
                            ]
                            result = variant.get("error") or f"D/C {variant['metrics']['peak']:.4f}"
                            _line(panel, f"{tag} Ø{variant['diameter']:g} mm · {result}")
                for warning in path["issues"]:
                    _line(panel, warning, "ERROR")
            for g in row.get("groups", []):
                _line(panel, " / ".join(g["names"]) + f" · {g['size'][0]:.2f} × {g['size'][1]:.2f} m")
                if "qMin" in g:
                    _line(
                        panel,
                        f"Servicio {g['qMin']:.1f} a {g['qMax']:.1f} kPa · Mín. factorizada {g['qUltimateMin']:.1f} kPa",
                    )
                if "count" in g:
                    _line(
                        panel,
                        f"{g['count']} pilotes · {row['layout'][0]} × {row['layout'][1]} · Axil {g['minN']:.1f} a {g['maxN']:.1f} kN · V {g['maxV']:.1f} kN",
                    )
                    _line(panel, f"Tracción máxima · {g['case']}")
                if "shaft" in g:
                    bar = g["shaft"]
                    _line(
                        panel,
                        f"Fuste {bar['count']} Ø{bar['db']} · estribos Ø12 cada {bar['step']} mm · ld {bar['ld']} mm",
                    )
                for k, mesh in enumerate(g.get("mesh", [])):
                    _line(
                        panel,
                        f"{'XY'[k]} por cara · {mesh['count']} Ø{mesh['db']} cada {mesh['pitch']:.1f} mm",
                    )
                if props.compareShared:
                    for label, v in g.get("checks", {}).items():
                        _line(panel, f"{label} · {v['value']:.1%} · {v['case']}")
        _line(
            panel,
            "Las zapatas aisladas se conservan para comparación. Verifica por separado los anclajes y pedestales.",
        )
    if s["capacity"]:
        box.prop(props, "showCapacity", toggle=True)
        if props.showCapacity:
            show_capacity(box, s["capacity"])
    if s["braces"]:
        box.label(text=f"{len(s['braces'])} diagonales · {s['braceKg']:.1f} kg · {s['passes']} iter.")
        box.prop(props, "showBraces", toggle=True)
        if props.showBraces:
            for d in s["braces"]:
                row = box.box()
                _line(
                    row,
                    f"{d['axis']} · {d['name']} · {d['i'] + 1}–{d['j'] + 1} · Ø {d['d']:g} × {d['t']:g} mm",
                    "ERROR" if d["peak"] > 1 else "INFO",
                )
                _line(
                    row,
                    f"Tracción {d['tension'] / 1000:.1f} kN · Compresión {d['compression'] / 1000:.1f} kN",
                )
                _line(row, f"{d['critical']} · {d['peak']:.1%} · Deriva {d['drift']:.3%}")
                if d["share"] is not None:
                    _line(
                        row,
                        f"Línea a {d['line'] / 1000:g} m · Tracción {d['share']:.1%}–{d['shareMax']:.1%}",
                    )
    box.prop(props, "showWarp", toggle=True)
    if props.showWarp:
        for w in s["torsion"]:
            item = box.box()
            _line(item, w["name"] + " · " + w["condition"], "ERROR" if w["peak"] > 1 else "INFO")
            _line(
                item,
                f"T {w['torque'] / 1e6:.4f} kN·m · B {w['bimoment'] / 1e9:.4f} kN·m² · Giro {w['twist']:.4f}°",
            )
            _line(
                item,
                f"Alabeo σ {w['sigmaW']:.2f} MPa · τ {w['tauW']:.2f} MPa · τ SV {w['tauSV']:.2f} MPa",
            )
            _line(item, f"{w['critical']} · {w['peak']:.2%} · {w['case']}")
    for j in s["joints"]:
        if j.get("kind") == "MOMENT" and "error" not in j:
            _line(
                box,
                f"{j['name']} · Momento al alma · Placas {j['plate']} mm · Lengüeta {j['width']} mm · Solape {j['lap']} mm · Filetes {j['weld']} mm",
                "INFO",
            )
            _line(
                box,
                f"Mu {j['mu'] / 1e6:.1f} kN·m · Giro {j['rotation']:.5f} rad · {j['critical']} {j['peak']:.1%}",
            )
            continue
        if j.get("kind") == "WEB" and "error" not in j:
            _line(
                box,
                f"{j['name']} · Alma simple en i y j · Placa {j['width']}×{j['height']}×{j['plate']} mm · {j['rows']} M{j['diameter']} · Filetes {j['weld']} mm · {j['critical']} {j['peak']:.1%}",
                "INFO",
            )
            continue
        _line(
            box,
            j["name"]
            + " · "
            + (
                j["error"]
                if "error" in j
                else f"CVSR a/b/c {j['a']}/{j['b']}/{j['c']} mm · Radio {j['radius']:.1f} mm"
            ),
            "ERROR" if "error" in j else "INFO",
        )
    for p in s["panels"]:
        _line(
            box,
            f"Nudo {p['node'] + 1} · C/V {p['ratio']:.2f} · Placa {p['continuity']} mm · Refuerzo {p['doubler']} mm "
            + " · ".join(p["issues"]),
            "ERROR" if p["issues"] else "INFO",
        )
    box.label(text="Placas base y anclajes")
    if any("search" in b for b in s["bases"]):
        box.prop(props, "compareBases", toggle=True)
    for b in s["bases"]:
        _line(
            box,
            b["name"]
            + " · "
            + (
                b["error"]
                if "error" in b
                else ("Fuera de rango · " if b["peak"] > 1 else "")
                + f"Base {b['width']}×{b['height']}×{b['thickness']} · {b.get('count', 4)}×{b['inches']} pulg · Hef {b['hef']} mm · {b['peak']:.2%} · {b['critical']} · {b['case']}"
            ),
            "ERROR" if b.get("peak", 2) > 1 else "INFO",
        )

        if "search" in b:
            cage = b["cage"]
            key = b["key"]
            search = b["search"]
            _line(
                box,
                f"Llave {key['side']}×{key['side']} mm · embebida {key['height']} mm"
                if key
                else "Corte y torsión por anclajes",
            )
            _line(
                box,
                f"Pedestal · {cage['count']} Ø{cage['diameter']} · {cage['ties']} estribos Ø{cage['link']} cada {cage['pitch']:.1f} mm",
            )
            _line(box, f"Desarrollo recto de referencia {cage['ld']} mm · verificar en zapata")
            _line(
                box,
                ("Búsqueda inicial · " if "transfer" in b else "")
                + f"{search['passing']} de {search['tested']} dentro de límites · {b['kg']:.1f} kg estimados",
            )
            if "foundation" in b:
                f = b["foundation"]
                pad = f["pad"]
                hp = f["hairpins"]
                card = box.box()
                if f.get("resizeNote"):
                    _line(card, f["resizeNote"], "ERROR")
                if b.get("transfer"):
                    a = b["transfer"]
                    if a.get("redesign"):
                        _line(
                            card,
                            "Rediseño comercial · "
                            + ("Margen" if a["redesign"] == "MARGIN" else "Masa")
                            + " · pendiente de revisión",
                        )
                    if a.get("breakout"):
                        check = a["breakout"]
                        _line(
                            card,
                            f"Anclaje · {check['leg']['legs']} ramas · {check['leg']['missed']} casos con cruce insuficiente",
                        )
                        for issue in check["issues"]:
                            _line(card, issue, "ERROR")
                    if "coordination" in a:
                        chosen = a["coordination"]["alternatives"][0]
                        _line(
                            card,
                            f"Cercos exteriores · {chosen['side']:g} × {chosen['depth']:g} mm · {chosen['kg']:.1f} kg",
                        )
                        _line(
                            card,
                            "Verificar fisuración, transferencia a la jaula exterior y cierre cíclico.",
                            "ERROR",
                        )
                    region = a.get("pedestalSTM")
                    if region:
                        _line(
                            card,
                            "Región D · pedestal a cimentación · "
                            + str(region["tested"])
                            + " alternativas",
                        )
                        if "rows" in region:
                            _line(
                                card,
                                f"{region['count']} U Ø{region['db']} · {region['rings']} cercos Ø{region['dt']} cada {region['pitch']} mm por zona · +{region['kg']:.1f} kg",
                            )
                            _line(
                                card,
                                f"{region['control']} · D/C {region['peak']:.5f} · espesor {region['available'] or 0:g} / {region['required']} mm",
                            )
                        for issue in region["issues"]:
                            _line(card, issue, "ERROR")
                    tie = a["links"]
                    _line(card, "Detalle especial · pendiente de validar", "ERROR")
                    _line(
                        card,
                        f"Interacción estimada {a['ratio']:.2%} · T {a['t']:.2%} + V {a['v']:.2%} · {a['case']}",
                    )
                    _line(
                        card,
                        f"Sin refuerzo específico {a['unreinforced']:.1%} · inicial {a['previous']:.1%}",
                    )
                    _line(card, f"Doble U Ø{hp['diameter']} · {a['pinPeak']:.1%} · cabeza Ø{a['head']} mm")
                    _line(
                        card,
                        f"Llave V y Mz · {tie['rows']} niveles × {len(tie['spans'])} cercos Ø{tie['diameter']} cada {tie['pitch']:.1f} mm",
                    )
                    _line(
                        card,
                        f"{a['passing']} de {a['tested']} alternativas condicionadas · {a['kg']:.0f} kg",
                    )
                    audit = a.get("audit")
                    if audit:
                        _line(
                            card, f"U · margen {audit['margin']:.1f} mm · reserva {audit['reserve']:g} mm"
                        )
                        _line(
                            card,
                            f"Perno {audit['rod']} · rango {audit['rangeKN']:.1f} kN · {audit['rangeMPa']:.1f} MPa",
                        )
                        _line(
                            card,
                            f"Junta · V y torsión {audit['jointKN']:.1f} kN · fricción {audit['mu']:g}",
                        )
                        _line(card, f"Cierre de cerco · demanda {audit['legKN']:.1f} kN por rama")
                        for row in audit["rows"]:
                            if props.compareBases or row["ratio"] > 1:
                                _line(
                                    card,
                                    f"{row['name']} · {row['ratio']:.1%} · {row['case']}",
                                    "ERROR" if row["ratio"] > 1 else "INFO",
                                )
                        if "optimization" in a:
                            opt = a["optimization"]
                            initial, selected = opt["lightest"], opt["chosen"]
                            sleeve = a["links"]["sleeve"]
                            _line(
                                card,
                                f"Cierres · {sleeve['count']} manguitos Ø{sleeve['od']} × {sleeve['length']} mm · separación libre {sleeve['clearance']:.1f} mm",
                            )
                            _line(
                                card,
                                f"Demanda por rama de {ceil(initial['closureKN'] * 100) / 100:.2f} a {ceil(selected['closureKN'] * 100) / 100:.2f} kN · +{selected['kg'] - initial['kg']:.1f} kg",
                            )
                        cycles = audit.get("cycles")
                        if cycles:
                            if cycles["stale"]:
                                _line(
                                    card, "Ensayos de otro detalle. Exporta una plantilla nueva.", "ERROR"
                                )
                            for k, title in (("bolt", "Perno"), ("sleeve", "Manguito")):
                                data = cycles[k]
                                _line(card, title + " · " + data["state"])
                                if data.get("product"):
                                    _line(
                                        card, f"{data['product']} · Lote {data['lot']} · {data['report']}"
                                    )
                                    _line(
                                        card,
                                        f"Ciclos {data['testedCycles']} / {data['demandCycles']} · D/C {data['utilization']:.3f} · Deslizamiento/límite {data['slipRatio']:.3f}",
                                    )
                                if data.get("manufacturer"):
                                    _line(card, f"Fabricante · {data['manufacturer']}")
                                for ref in data.get("sources", []):
                                    _line(
                                        card,
                                        f"LumoraCloud · {ref['name']} · v{ref['version']} · pág. {', '.join(map(str, ref['pages']))}",
                                    )
                                for issue in data["issues"]:
                                    _line(card, issue, "INFO")
                        detail = audit.get("jacket")
                        if detail:
                            _line(
                                card,
                                f"Dos chapas de {detail['side']:g} × {detail['height']:g} mm · +{detail['kg']:.1f} kg",
                            )
                            _line(
                                card,
                                f"CJP · sin chapas {detail['bare']['ratio']:.1%} · con chapas {detail['root']['ratio']:.1%} · lateral {detail['seam']['ratio']:.1%}",
                            )
                        if audit.get("minimumKN") is not None:
                            _line(
                                card,
                                f"T + V requiere ≥ {ceil(audit['minimumKN'] * 100) / 100:.2f} kN/rama · 8d = {audit['freeLength']:.1f} mm",
                            )
                        if audit["option"]:
                            alt = audit["option"]
                            _line(
                                card,
                                f"Estudiar 2 chapas laterales de {alt['side']} mm · {alt['ratio']:.1%} · {alt['kgPerM']:.1f} kg/m. Sin aplicar. Verificar entrega de fuerzas y recalcular el pórtico.",
                            )
                        for note in audit["missing"] + audit["evidence"]:
                            _line(card, note, "INFO")
                    if a.get("stmNote"):
                        _line(card, a["stmNote"], "INFO")
                    if a.get("stm"):
                        st = a["stm"]
                        fan = st["fan"]
                        _line(
                            card,
                            f"Cajón de {st['box']['wall']} mm · collar Ø{st['collar']['diameter']} · placa de {st['thickness']} mm",
                        )
                        if st.get("reference"):
                            ref = st["reference"]
                            _line(
                                card,
                                f"Ahorro estimado {ref['kg'] - st['kg']:.1f} kg · placa inicial {ref['thickness']} mm · T + V anterior {ref['ratio']:.2%}",
                            )
                        _line(
                            card, f"Perno {fan['anchor']} · {fan['case']} · residuo {fan['residual']:.2g} N"
                        )
                        if props.compareBases:
                            for label, ratio in st["checks"].items():
                                _line(card, f"{label} {ratio:.2%} · {st['governs'][label]}")
                    if props.compareBases:
                        for v in a["options"]:
                            _line(
                                card,
                                f"{v['count']} × {v['inches']} pulg · hef {v['hef']} · llave {v['key']} · {v['critical']} {v['peak']:.1%}",
                            )
                _line(
                    card,
                    f"Pedestal {cage['side']:g} × {cage['depth']:g} mm · {len(f['history'])} alternativas",
                )
                if f["error"]:
                    _line(card, f["error"], "ERROR")
                if "side" in pad:
                    _line(
                        card,
                        f"Zapata {pad['side']:g} × {pad['side']:g} × {pad['thickness']:g} mm · {pad['tested']} ensayos · {f['volume']:.2f} m³ totales",
                    )
                    _line(
                        card,
                        f"Servicio {pad['qMin']:.1f} a {pad['qMax']:.1f} kPa · Mín. factorizada {pad['uMin']:.1f} kPa · {pad.get('case', '')}",
                    )
                if "pins" in hp:
                    _line(
                        card,
                        f"{len(hp['pins'])} horquillas Ø{hp['diameter']} · desarrollo {hp['ld']} mm · {hp['peak']:.1%}",
                    )
                if "grid" in pad:
                    grid = pad["grid"]
                    _line(
                        card,
                        f"X/Y {grid['count']} Ø{grid['diameter']} cada {grid['pitch']:.1f} mm · {pad['critical']} {pad['peak']:.1%}",
                    )
                    _line(card, "Bielas y tirantes · " + pad["stm"]["case"])
                if props.compareBases:
                    for i, row in enumerate(f["history"]):
                        tag = "Elegido · " if i == f["selected"] else ""
                        _line(
                            card,
                            tag
                            + f"{row['side']:g} × {row['depth']:g} mm · {row.get('volume', 0):.2f} m³ · "
                            + row.get("error", "En rango preliminar"),
                        )
            if not search["passing"]:
                _line(box, "Ningún grupo apto. Se muestra el menor exceso para revisión.", "ERROR")
            if props.compareBases:
                panel = box.box()
                for a in search["alternatives"]:
                    path = f"Llave {a['key']}" if a["key"] else "Sin llave"
                    _line(
                        panel,
                        f"{path} · {a['count']}×{a['inches']} pulg · hef {a['hef']} mm · {a['kg']:.1f} kg · {a['peak']:.2%}",
                        "ERROR" if a["peak"] > 1 else "INFO",
                    )
                for name, ratio in b["checks"].items():
                    if ratio > 1:
                        _line(panel, f"{name} · {ratio:.2%} · {b['governs'][name]}", "ERROR")


class LUMORA_OT_cycles_template(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.cycles_template"
    bl_label = "Plantilla de ensayos cíclicos"
    bl_description = "Genera un archivo de ejemplo para completar con los ensayos reales del proyecto"
    include_records: bpy.props.BoolProperty(name="Incluir registros del detalle vigente", default=False)
    filename_ext = ".json"

    def execute(self, ctx):
        try:
            template = metal_cyclic.template(
                inspect(ctx.scene)["bases"], ctx.scene.lumora_space.cycleProject.strip()
            )
            if self.include_records:
                project = template["project"]
                records = metal_cyclic.parse(ctx.scene.get(metal_cyclic.storage(project)), project)
                for name, entry in template["supports"].items():
                    if name in records and entry["detail"] == records[name]["detail"]:
                        template["supports"][name] = records[name]
            Path(self.filepath).write_text(
                json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return {"FINISHED"}
        except (KeyError, ValueError, TypeError, OSError, RuntimeError) as exc:
            self.report({"WARNING"}, "Calcula el detalle reforzado y revisa la carpeta. " + str(exc))
            return {"CANCELLED"}


class LUMORA_OT_cycles_load(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.cycles_load"
    bl_label = "Cargar ensayos y demanda"
    bl_description = "Carga el historial de demanda y los ensayos del fabricante para revisar los anclajes"
    bl_options = {"UNDO"}
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            path = Path(self.filepath)
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("El límite es 1 MiB.")
            project = ctx.scene.lumora_space.cycleProject.strip()
            records = metal_cyclic.parse(path.read_text(encoding="utf-8-sig"), project)
            current = metal_cyclic.template(
                inspect(ctx.scene)["bases"], ctx.scene.lumora_space.cycleProject.strip()
            )["supports"]
            if not records or any(
                k not in current or v["detail"] != current[k]["detail"] for k, v in records.items()
            ):
                raise ValueError("Revisa los nombres y la versión del detalle.")
            updated = metal_cyclic.parse(ctx.scene.get(metal_cyclic.storage(project)), project)
            bound = metal_cyclic.sources.project_id(updated)
            if bound and metal_cyclic.sources.project_id(records) not in (None, bound):
                raise ValueError("El expediente está vinculado a otro proyecto de LumoraCloud.")
            updated.update(records)
            metal_cyclic.sources.project_id(updated)
            ctx.scene[metal_cyclic.storage(project)] = json.dumps(
                dict(schema=metal_cyclic.SCHEMA, project=project, supports=updated)
            )
            self.report({"INFO"}, "Recalcula el pórtico y revisa cada apoyo.")
            return {"FINISHED"}
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_cycles_clear(bpy.types.Operator):
    bl_idname = "lumora.cycles_clear"
    bl_label = "Quitar ensayos de la escena"
    bl_description = "Retira de la escena los datos de ensayos. Conserva el archivo de origen"
    bl_options = {"UNDO"}

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        ctx.scene.pop(metal_cyclic.storage(ctx.scene.lumora_space.cycleProject.strip()), None)
        return {"FINISHED"}
