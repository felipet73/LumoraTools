"""Blender project controls. Storing a reference never relocates existing objects."""

import json
import math

import bpy
from bpy_extras.io_utils import ExportHelper

from .road_visibility import LUMORA_OT_sight_review, LUMORA_OT_sight_obstacle, FLAG, TAG, eligible
from .mass_chart import LUMORA_OT_mass_chart
from .site_civil import station_index
from . import coordination as coord, coordination_check as check, member_sync, site_review

ERRORS = (ValueError, KeyError, IndexError, TypeError, ArithmeticError, RuntimeError, OSError)


class LUMORA_PG_control(bpy.types.PropertyGroup):
    road_tin: bpy.props.PointerProperty(
        type=bpy.types.Object,
        name="Terreno natural",
        poll=lambda self, obj: obj.type == "MESH" and obj.get(site_review.PART, "").startswith("TIN/"),
    )
    road_result: bpy.props.StringProperty(options={"SKIP_SAVE"})
    station: bpy.props.StringProperty(name="PK (m)", description="Ejemplo 1+025,50 o 1025.5")
    expanded: bpy.props.BoolProperty(name="Coordinación 3D")
    source: bpy.props.EnumProperty(
        name="Destino",
        items=[
            ("SITE", "AutoCAD / Civil 3D", "Referencia en Terreno y CAD 3D"),
            ("Tekla", "Tekla", "Vincular por nombre de modelo"),
            ("ETABS", "ETABS", "Vincular por nombre de modelo"),
        ],
    )
    name: bpy.props.StringProperty(name="Referencia", default="Obra", maxlen=120)
    model: bpy.props.StringProperty(
        name="Modelo", maxlen=256, description="Nombre exacto enviado por el complemento o el JSON"
    )
    epsg: bpy.props.IntProperty(
        name="EPSG",
        min=0,
        description="Código horizontal de origen. Cero si se desconoce. Comprueba el datum vertical",
    )
    datum: bpy.props.StringProperty(name="Datum vertical", maxlen=100)
    a: bpy.props.StringProperty(
        name="A", description="Coordenadas de origen X Y Z en metros, separadas por espacios"
    )
    b: bpy.props.StringProperty(
        name="B", description="Coordenadas de origen X Y Z en metros, separadas por espacios"
    )
    c: bpy.props.StringProperty(
        name="C", description="Coordenadas de origen X Y Z en metros, separadas por espacios"
    )
    local_a: bpy.props.StringProperty(name="A", default="0 0 0")
    local_b: bpy.props.StringProperty(name="B", default="10 0 0")
    local_c: bpy.props.StringProperty(name="C", default="0 10 0")
    tolerance: bpy.props.FloatProperty(
        name="Tolerancia de hitos (mm)", default=5, min=0.01, max=10000, precision=2
    )
    target: bpy.props.FloatProperty(
        name="Desnivel objetivo (mm)",
        description="Cota de pieza menos cota del terreno. Positivo por encima",
        precision=2,
    )
    limit: bpy.props.FloatProperty(name="Tolerancia de cota (mm)", default=10, min=0.01, precision=2)
    selected: bpy.props.BoolProperty(
        name="Solo piezas seleccionadas", description="Selecciona las piezas y al final activa el TIN"
    )
    summary: bpy.props.StringProperty(options={"SKIP_SAVE"})


def proposal(scene):
    p = scene.lumora_control
    remote = [coord.parse_point(getattr(p, k)) for k in "abc"]
    here = [coord.parse_point(getattr(p, "local_" + k)) for k in "abc"]
    frame, residuals = coord.fit(remote, here, p.epsg)
    return dict(
        name=p.name.strip(),
        scale=scene.unit_settings.scale_length,
        frame=frame,
        datum=p.datum.strip(),
        native=remote,
        scene=here,
        errors=residuals,
        tolerance=p.tolerance,
    )


class LUMORA_OT_control_action(bpy.types.Operator):
    bl_idname = "lumora.control_action"
    bl_label = "Coordinar por hitos"
    bl_description = (
        "Guarda la transformación para nuevas importaciones. Las barras ya vinculadas mantienen su referencia"
    )
    bl_options = {"UNDO"}
    action: bpy.props.StringProperty(default="save")

    @classmethod
    def description(cls, ctx, properties):
        if properties.action in ("a", "b", "c"):
            return "Usar la posición del cursor 3D para el hito " + properties.action.upper()
        if properties.action == "road":
            return "Medir el corredor y seleccionar las interferencias de la escena sin sustituir objetos"
        if properties.action == "station":
            return "Situar el cursor en la progresiva sobre la geometría actual de Blender"
        if properties.action == "review":
            return "Comparar con la superficie activa. Al revisar todo se seleccionan las piezas con avisos"
        if properties.action == "model":
            return "Tomar la aplicación y el nombre de la comparación actual antes de importar"
        return cls.bl_description

    def execute(self, ctx):
        scene = ctx.scene
        p = scene.lumora_control
        try:
            if self.action in ("a", "b", "c"):
                xyz = " ".join(f"{v * scene.unit_settings.scale_length:.9f}" for v in scene.cursor.location)
                setattr(p, "local_" + self.action, xyz)
                return {"FINISHED"}
            if self.action == "model":
                session = member_sync._session
                if session.get("scene") != scene:
                    raise ValueError("Compara primero en Tekla o ETABS.")
                p.source = session["data"]["source"]
                p.model = session["data"]["model"]
                return {"FINISHED"}
            if self.action == "road":
                from . import road_control

                p.road_result = ""
                result, names = road_control.analyse(ctx)
                p.road_result = json.dumps(
                    dict(result, object=ctx.active_object.name, tin=p.road_tin.name if p.road_tin else "")
                )
                for obj in ctx.view_layer.objects:
                    if obj.visible_get():
                        obj.select_set(obj == ctx.active_object or obj.name in names)
                self.report({"INFO"}, f"{len(result['clashes']['hits'])} interferencias · revisa el panel")
                return {"FINISHED"}
            if self.action == "station":
                position, _, _ = at_station(ctx.active_object, p.station)
                scene.cursor.location = position
                return {"FINISHED"}
            if self.action == "review":
                rows, flagged = check.survey(ctx, p.limit, p.target, p.selected)
                p.summary = f"{len(rows)} puntos · {len(flagged)} piezas por revisar"
                if flagged and not p.selected:
                    for obj in ctx.view_layer.objects:
                        if obj.visible_get():
                            obj.select_set(obj == ctx.active_object or obj.name in flagged)
                self.report({"WARNING" if flagged else "INFO"}, p.summary)
                return {"FINISHED"}
            record = proposal(scene)
            if not record["name"]:
                raise ValueError("Nombra la referencia.")
            if max(record["errors"]) > p.tolerance:
                raise ValueError("Revisa las unidades, los hitos y el datum antes de guardar.")
            if p.source != "SITE":
                for obj in scene.objects:
                    if obj.get("Origen") == p.source and obj.get("Modelo") == p.model.strip():
                        raise ValueError(
                            "Modelo ya colocado. Mantén su referencia o coordínalo en otra escena."
                        )
            coord.remember(scene, record, p.source, p.model)
            self.report(
                {"INFO"},
                "Guardado · "
                + (record["name"] if p.source == "SITE" else p.model)
                + " · Actualiza la comparación",
            )
            return {"FINISHED"}
        except ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_control_csv(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.control_csv"
    bl_label = "Guardar control de cotas"
    bl_description = (
        "Calcula otra vez las cotas y exporta los puntos, el identificador y la revisión del terreno"
    )
    filename_ext = ".csv"
    filter_glob: bpy.props.StringProperty(default="*.csv", options={"HIDDEN"})

    def execute(self, ctx):
        p = ctx.scene.lumora_control
        try:
            rows, _ = check.survey(ctx, p.limit, p.target, p.selected)
            check.write_csv(self.filepath, ctx.scene, ctx.active_object, rows, p.limit, p.target)
            self.report({"INFO"}, f"{len(rows)} controles en CSV")
            return {"FINISHED"}
        except ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_road_csv(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.road_csv"
    bl_label = "Exportar tramos y cruces"
    bl_description = "Recalcular la escena actual y exportar por PK las cantidades y las interferencias"
    filename_ext = ".csv"
    filter_glob: bpy.props.StringProperty(default="*.csv", options={"HIDDEN"})

    def execute(self, ctx):
        from . import road_control

        try:
            result, _ = road_control.analyse(ctx)
            road_control.write_csv(self.filepath, ctx, result)
            return {"FINISHED"}
        except ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_road_factors(bpy.types.Operator):
    bl_idname = "lumora.road_factors"
    bl_label = "Material y transporte"
    bl_description = "Guardar factores de este material para el corredor en este archivo de Blender"
    bl_options = {"UNDO"}
    key: bpy.props.StringProperty(options={"HIDDEN"})
    swell: bpy.props.FloatProperty(
        name="Esponjamiento %",
        default=0,
        min=0,
        max=1000,
        precision=3,
        description="Aumento del volumen en banco al pasar a estado suelto",
    )
    ratio: bpy.props.FloatProperty(
        name="Compactado / banco",
        default=1,
        min=0.0001,
        max=10,
        precision=4,
        description="Volumen compactado por m³ en banco. No es el porcentaje Proctor",
    )
    km: bpy.props.FloatProperty(name="Recorrido cargado (km)", default=0, min=0, max=100000, precision=3)

    def invoke(self, ctx, event):
        from . import road_control

        obj = ctx.active_object
        values = road_control.rules(ctx.scene, obj[site_review.SOURCE], obj[site_review.PART]).get(
            self.key, {}
        )
        self.swell = values.get("swell", 0)
        self.ratio = values.get("ratio", 1)
        self.km = values.get("km", 0)
        return ctx.window_manager.invoke_props_dialog(self, width=370)

    def draw(self, ctx):
        self.layout.label(text=self.key)
        for prop in ("swell", "ratio", "km"):
            self.layout.prop(self, prop)
        self.layout.label(text="Transporte = volumen suelto × km cargados")

    def execute(self, ctx):
        from . import road_control, road_materials

        try:
            obj = ctx.active_object
            source, part = obj[site_review.SOURCE], obj[site_review.PART]
            result, _ = road_control.analyse(ctx)
            if not any(m["key"] == self.key for m in result.get("materials", [])):
                raise ValueError("Vuelve a medir el corredor.")
            rules = road_control.rules(ctx.scene, source, part)
            rules[self.key] = dict(
                swell=round(self.swell, 3), ratio=round(self.ratio, 4), km=round(self.km, 3)
            )
            road_materials.breakdown(json.loads(obj.data["Lumora.Civil"])["sections"], result, rules)
            ctx.scene[road_control.rules_key(source, part)] = json.dumps(rules)
            p = ctx.scene.lumora_control
            p.road_result = json.dumps(
                dict(result, object=obj.name, tin=p.road_tin.name if p.road_tin else "")
            )
            return {"FINISHED"}
        except ERRORS as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


def draw_road(box, ctx, meta):
    p = ctx.scene.lumora_control
    box.label(text=f"{len(meta['sections'])} secciones transversales")
    box.prop(p, "road_tin")
    box.operator("lumora.control_action", text="Medir y seleccionar cruces", icon="VIEWZOOM").action = "road"
    box.operator("lumora.mass_chart", text="Masas y rasante desde JSON", icon="GRAPH")
    box.operator("lumora.sight_review", text="Visuales 3D desde JSON", icon="HIDE_OFF")
    box.operator("lumora.road_csv", text="Tramos y cruces CSV", icon="EXPORT")
    if not p.road_result:
        return
    result = json.loads(p.road_result)
    if result["object"] != ctx.active_object.name or result["tin"] != (p.road_tin.name if p.road_tin else ""):
        return
    box.label(text="Último cálculo · repite tras editar")
    if not result["valid"]:
        box.label(text="Edición local · medición pendiente", icon="ERROR")
    else:
        for k, title in (("volume", "Sólido"), ("cut", "Corte"), ("fill", "Relleno")):
            v = result[k]
            box.label(text=title + " · " + ("Pendiente" if v is None else f"{v:.3f} m³"))
        total = len(result["intervals"])
        box.label(text=f"Sólidos {result['solid']}/{total} · Tierra {result['covered']}/{total}")
        if result["covered"] != total or not total:
            box.label(text="Medición parcial · revisa el CSV", icon="INFO")
        box.label(text=f"Capas · {result['layerSpans']}/{total} tramos")
        if result["layerSpans"] < total:
            box.label(text="Revisa códigos y áreas en Civil 3D", icon="INFO")
        for item in result["materials"]:
            material = box.box()
            material.operator("lumora.road_factors", text=item["code"], icon="PREFERENCES").key = item["key"]
            if not item["configured"]:
                material.label(text="Factores neutros · revisar")
            material.label(text=f"Banco {item['bank']:.3f} m³")
            material.label(text=f"Suelto {item['loose']:.3f} m³")
            material.label(text=f"Compactado {item['compacted']:.3f} m³")
            material.label(text=f"{item['km']:g} km · {item['haul']:.3f} m³·km")
    clashes = result["clashes"]
    box.label(text=f"{len(clashes['hits'])} cruces · {len(clashes['unchecked'])} sin evaluar")
    for hit in clashes["hits"][:5]:
        box.label(text=hit["a"] + " / " + hit["b"], icon="ERROR")


def at_station(obj, text):
    if not obj or obj.type != "MESH" or obj.mode != "OBJECT":
        raise ValueError("Selecciona un perfil en modo Objeto")
    stations = json.loads(obj.data["Lumora.Civil"])["stations"]
    if len(stations) != len(obj.data.vertices) or obj.modifiers or obj.data.shape_keys:
        raise ValueError("Revisa la correspondencia de los vértices")
    value = text.strip().replace(",", ".")
    if "+" in value:
        km, meters = value.split("+")
        if not 0 <= float(meters) < 1000:
            raise ValueError("Progresiva fuera de rango")
        pk = (-1 if km.startswith("-") else 1) * (abs(int(km)) * 1000 + float(meters))
    else:
        pk = stations[0] if not value else float(value)
    i, t = station_index(stations, pk)
    a, b = (obj.matrix_world @ obj.data.vertices[j].co for j in (i, i + 1))
    return (
        a.lerp(b, t),
        pk,
        (b.z - a.z) / math.hypot(b.x - a.x, b.y - a.y) if (a.x, a.y) != (b.x, b.y) else None,
    )


def draw_civil(layout, ctx):
    obj = ctx.active_object
    if not obj or obj.type != "MESH" or "Lumora.Civil" not in obj.data:
        return
    box = layout.box()
    try:
        meta = json.loads(obj.data["Lumora.Civil"])
        label = {
            "alignment": "Eje horizontal",
            "surface": "Terreno",
            "grade": "Rasante",
            "profile": "Perfil",
            "corridor": "Corredor",
            "pressure": "Tubería a presión",
            "pipe": "Colector",
            "structure": "Estructura",
            "fitting": "Accesorio",
            "accessory": "Dispositivo",
        }[meta["kind"]]
        box.label(text=f"Civil 3D · {label} · R{obj.data['Lumora.Revision']}")
        box.label(text=meta["name"])
        if meta.get("parent"):
            box.label(text=meta["parent"])
        if meta.get("diameter"):
            box.label(text=f"Dimensión de referencia · {meta['diameter'] * 1000:.1f} mm")
        if meta.get("start") or meta.get("end"):
            box.label(text=f"{meta.get('start', '?')} → {meta.get('end', '?')}")
        if meta.get("codes"):
            box.label(text=f"{len(meta['codes'])} líneas características")
        if meta.get("sections"):
            draw_road(box, ctx, meta)
        if "stations" not in meta:
            return
        stations = meta["stations"]
        box.label(text=f"{stations[0]:.3f} – {stations[-1]:.3f} m · {len(stations)} PK")
        p = ctx.scene.lumora_control
        box.prop(p, "station")
        position, pk, slope = at_station(obj, p.station)
        scale = ctx.scene.unit_settings.scale_length
        frame = json.loads(obj.data["Lumora.Marco"])
        box.label(text=f"PK {pk:.3f} m · posición actual")
        if meta["kind"] != "alignment":
            box.label(text=f"Cota {position.z * scale + frame['origin'][2]:.3f} m")
            if slope is not None:
                box.label(text=f"Pendiente de tramo {slope * 100:.3f} %")
        box.operator(
            "lumora.control_action", text="Cursor a la progresiva", icon="PIVOT_CURSOR"
        ).action = "station"
    except ERRORS + (AttributeError,):
        box.label(text="Revisa el PK y la geometría actual", icon="INFO")


def draw(layout, ctx):
    draw_civil(layout, ctx)
    scene = ctx.scene
    p = scene.lumora_control
    layout.prop(
        p,
        "expanded",
        text="Coordinación 3D · Hitos y cotas",
        icon="TRIA_DOWN" if p.expanded else "TRIA_RIGHT",
        emboss=False,
    )
    if not p.expanded:
        return
    box = layout.box()
    if eligible(ctx.active_object):
        box.label(text="Visibilidad vial · selección")
        row=box.row(align=True)
        row.operator("lumora.sight_obstacle",text="Incluir",icon="ADD").include=True
        row.operator("lumora.sight_obstacle",text="Retirar",icon="REMOVE").include=False
        if ctx.active_object.get(FLAG):
            box.label(text="Obstáculo incluido",icon="CHECKMARK")
    if ctx.active_object and ctx.active_object.get(TAG):
        obj=ctx.active_object
        box.label(text=f"{obj['Lumora.Estado']} · {obj['Visuales']} visuales")
        for ray in json.loads(obj["Lumora.Rayos"])[:5]:
            box.label(text=f"PK {ray['pk']:.1f} → {ray['to']:.1f}")
            if ray.get("obstacle"):box.label(text=ray["obstacle"])
    box.prop(p, "source")
    if p.source != "SITE":
        box.prop(p, "model")
        box.operator("lumora.control_action", text="Leer modelo del vínculo", icon="LINKED").action = "model"
    box.prop(p, "name")
    box.prop(p, "epsg")
    box.prop(p, "datum")
    box.label(text="Origen · X Y Z en metros")
    for k in "abc":
        box.prop(p, k)
    box.label(text="Blender · X Y Z en metros")
    for k in "abc":
        row = box.row(align=True)
        row.prop(p, "local_" + k)
        row.operator("lumora.control_action", text="", icon="PIVOT_CURSOR").action = k
    box.prop(p, "tolerance")
    try:
        record = proposal(scene)
        co, si = record["frame"]["x"]
        box.label(text=f"Giro a origen {math.degrees(math.atan2(si, co)):.4f}°")
        box.label(text="Error A/B/C en mm")
        box.label(
            text=" · ".join(f"{v:.3f}" for v in record["errors"]),
            icon="ERROR" if max(record["errors"]) > p.tolerance else "CHECKMARK",
        )
    except ERRORS as exc:
        box.label(text=str(exc), icon="ERROR")
    box.operator("lumora.control_action", text="Guardar referencia", icon="CHECKMARK")
    if p.source != "SITE":
        box.operator("lumora.members_in", text="Importar barras JSON", icon="IMPORT")
    box = layout.box()
    box.label(text="Cotas sobre el TIN activo")
    box.prop(p, "selected")
    box.prop(p, "target")
    box.prop(p, "limit")
    box.operator("lumora.control_action", text="Comprobar cotas", icon="VIEWZOOM").action = "review"
    if p.summary:
        box.label(text="Último control")
        box.label(text=p.summary)
    box.operator("lumora.control_csv", text="Exportar control CSV", icon="EXPORT")


CLASSES = (
    LUMORA_PG_control,
    LUMORA_OT_control_action,
    LUMORA_OT_control_csv,
    LUMORA_OT_road_factors,
    LUMORA_OT_road_csv,
    LUMORA_OT_mass_chart,
    LUMORA_OT_sight_obstacle,
    LUMORA_OT_sight_review,
)
