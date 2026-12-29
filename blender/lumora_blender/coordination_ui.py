"""Blender project controls. Storing a reference never relocates existing objects."""

import json
import math

import bpy
from bpy_extras.io_utils import ExportHelper

from . import coordination as coord, coordination_check as check, member_sync, site_review

ERRORS = (ValueError, KeyError, IndexError, TypeError, ArithmeticError, RuntimeError, OSError)


class LUMORA_PG_control(bpy.types.PropertyGroup):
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


def draw(layout, ctx):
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


CLASSES = (LUMORA_PG_control, LUMORA_OT_control_action, LUMORA_OT_control_csv)
