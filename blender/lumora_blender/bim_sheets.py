"""Live metric sections. Store only the cut definitions in the .blend."""

import json
import math
from xml.sax.saxutils import escape

import bpy
from bpy_extras.io_utils import ExportHelper

KEY = "_lumora_sheet_cuts"
AXES = {"Z": (0, 1, 2), "X": (1, 2, 0), "Y": (0, 2, 1)}
LIMIT = 100000


def cuts(scene):
    settings = json.loads(scene.get(KEY, "[]"))
    if not isinstance(settings, list) or len(settings) > 20:
        raise ValueError("Revisa las definiciones de los planos")
    for c in settings:
        if (
            not isinstance(c, dict)
            or c.get("axis") not in AXES
            or not isinstance(c.get("name"), str)
            or not (isinstance(c.get("at"), (float, int)) and math.isfinite(c["at"]))
        ):
            raise ValueError("Plano incompatible")
    return settings


def intersect(triangle, at):
    # Half-open interval counts a shared vertex only once. Coplanar faces
    # contribute their boundary via adjoining triangles, never the diagonal.
    points = []
    for i, p in enumerate(triangle):
        q = triangle[i - 1]
        if (p[2] > at) == (q[2] > at):
            continue
        t = (at - p[2]) / (q[2] - p[2])
        points.append(tuple(round(p[j] + t * (q[j] - p[j]), 5) for j in (0, 1)))
    if len(points) == 2 and points[0] != points[1]:
        return tuple(sorted(points))


def generate(context, definitions, nodes=None):
    if not definitions:
        return []
    scale = context.scene.unit_settings.scale_length or 1.0
    graph = context.evaluated_depsgraph_get()
    sheets = [dict(c, lines=[]) for c in definitions]
    count = 0
    for obj in context.visible_objects:
        if obj.type not in {"MESH", "CURVE", "FONT", "SURFACE"} or (
            nodes is not None and obj.name not in nodes
        ):
            continue
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh()
        try:
            if not mesh or not mesh.polygons:
                continue
            mesh.calc_loop_triangles()
            world = [tuple((ev.matrix_world @ v.co) * scale) for v in mesh.vertices]
            for sheet in sheets:
                axis, at = AXES[sheet["axis"]], sheet["at"]
                if not min(v[axis[2]] for v in world) <= at < max(v[axis[2]] for v in world):
                    continue
                pts = [tuple(v[i] for i in axis) for v in world]
                edges = set()
                for tri in mesh.loop_triangles:
                    edge = intersect([pts[i] for i in tri.vertices], at)
                    if edge:
                        edges.add(edge)
                        if count + len(edges) > LIMIT:
                            raise ValueError(
                                "Más de 100 000 líneas. Reduce los planos o los objetos visibles"
                            )
                if edges:
                    count += len(edges)
                    sheet["lines"].append(
                        dict(
                            node=nodes[obj.name] if nodes is not None else obj.name,
                            segments=[[*p, *q] for p, q in sorted(edges)],
                        )
                    )
        finally:
            ev.to_mesh_clear()
    return sheets


def embed(doc, context):
    for s in doc.get("scenes", []):
        s.get("extras", {}).pop(KEY, None)
    nodes = {n["name"]: i for i, n in enumerate(doc.get("nodes", [])) if "mesh" in n and n.get("name")}
    sheets = generate(context, cuts(context.scene), nodes)
    if sheets:
        doc["asset"].setdefault("extras", {})["lumoraSheets"] = dict(version=1, units="m", sheets=sheets)


def svg(sheet):
    xs, ys, paths = [], [], []
    for group in sheet["lines"]:
        lines = []
        for x, y, u, v in group["segments"]:
            xs.extend((x, u))
            ys.extend((-y, -v))
            lines.append(f"M{x} {-y}L{u} {-v}")
        paths.append(f'<path d="{" ".join(lines)}"><title>{escape(group["node"])}</title></path>')
    if not xs:
        raise ValueError("El plano no corta elementos visibles")
    left, top = min(xs), min(ys)
    size = max(max(xs) - left, max(ys) - top, 0.01)
    width, height = max(max(xs) - left, size * 0.65), max(ys) - top
    pad = size * 0.05
    label = escape(f"{sheet['name']} · {sheet['axis']} = {sheet['at']:g} m")
    bar = 10 ** math.floor(math.log10(size * 0.25))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{left - pad} {top - 2 * pad} {width + 2 * pad} {height + 4 * pad}">'
        f'<text x="{left}" y="{top - pad}" font-size="{pad * 0.5}">{label}</text>'
        f'<g fill="none" stroke="#173746" stroke-width="{size * 0.0014}">{"".join(paths)}'
        f'<path d="M{left} {top + height + pad}h{bar}" stroke-width="{size * 0.005}"/></g>'
        f'<text x="{left + bar + pad * 0.25}" y="{top + height + pad}" font-size="{pad * 0.48}">{bar:g} m</text></svg>'
    )


class LUMORA_OT_sheet(bpy.types.Operator):
    bl_idname = "lumora.sheet"
    bl_label = "Crear o actualizar plano BIM"
    bl_description = "Configura la vista y la altura del corte para crear o actualizar el plano del modelo"
    bl_options = {"REGISTER", "UNDO"}

    title: bpy.props.StringProperty(name="Nombre", default="Planta 01", maxlen=60)
    axis: bpy.props.EnumProperty(
        name="Vista", items=[("Z", "Planta XY", ""), ("X", "Sección YZ", ""), ("Y", "Sección XZ", "")]
    )
    at: bpy.props.FloatProperty(name="Cota del corte (m)", default=1.2, precision=3)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=390)

    def draw(self, context):
        for prop in ("title", "axis", "at"):
            self.layout.prop(self, prop)
        self.layout.label(text="El mismo nombre actualiza el corte.", icon="INFO")
        self.layout.label(text="Se recalcula con los objetos visibles al exportar GLB.")

    def execute(self, context):
        try:
            key = self.title.strip()
            settings = [c for c in cuts(context.scene) if c["name"] != key]
            if not key or len(settings) >= 20:
                raise ValueError("Escribe un nombre · máximo 20 planos")
            settings.append(dict(name=key, axis=self.axis, at=self.at))
            sheet = generate(context, settings)[-1]
            if not sheet["lines"]:
                raise ValueError("La cota no corta ningún elemento visible")
            context.scene[KEY] = json.dumps(settings)
            self.report({"INFO"}, f"{key} · {len(sheet['lines'])} elementos · publica el GLB en Lumora")
            return {"FINISHED"}
        except ValueError as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_sheet_svg(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.sheet_svg"
    bl_label = "Guardar plano SVG"
    bl_description = "Exporta el plano elegido a un archivo vectorial SVG"
    filename_ext = ".svg"
    filter_glob: bpy.props.StringProperty(default="*.svg", options={"HIDDEN"})
    index: bpy.props.IntProperty(options={"HIDDEN"})

    def execute(self, context):
        try:
            sheet = generate(context, [cuts(context.scene)[self.index]])[0]
            content = svg(sheet)
            with open(self.filepath, "w", encoding="utf-8") as out:
                out.write(content)
            return {"FINISHED"}
        except (OSError, ValueError, IndexError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_sheet_remove(bpy.types.Operator):
    bl_idname = "lumora.sheet_remove"
    bl_label = "Quitar plano"
    bl_description = "Quita la definición del plano elegido sin eliminar las piezas representadas"
    bl_options = {"UNDO"}
    index: bpy.props.IntProperty()

    def execute(self, context):
        settings = cuts(context.scene)
        if not 0 <= self.index < len(settings):
            return {"CANCELLED"}
        settings.pop(self.index)
        context.scene[KEY] = json.dumps(settings)
        return {"FINISHED"}


def draw(layout, scene):
    layout.operator("lumora.sheet", icon="VIEW_ORTHO")
    for i, c in enumerate(cuts(scene)):
        row = layout.row(align=True)
        row.label(text=f"{c['name']} · {c['axis']} {c['at']:g} m")
        row.operator("lumora.sheet_svg", text="SVG").index = i
        row.operator("lumora.sheet_remove", text="", icon="X").index = i
