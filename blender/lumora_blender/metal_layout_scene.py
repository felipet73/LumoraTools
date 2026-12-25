"""Editable swept reinforcement objects. Origin at the top centre datum of the cap."""

from math import cos, sin, pi
import json
import bpy
from mathutils import Vector
from .metal_scene import material


def sweep(kit, bar, title, mat):
    path = [Vector(p) * 0.001 for p in bar["points"]]
    if len(path) == 2:
        return kit.rod(title, *path, bar["db"] / 2000, mat, 12, "IfcReinforcingBar", 0)
    closed = bar["kind"] != "PIN"
    if closed:
        path.pop()
    center = sum(path, Vector()) / len(path)
    # A fixed normal to each planar bend avoids twisting at the closing seam.
    normal = Vector((0, 0, 1))
    if not closed:
        normal = (path[-1] - path[0]).cross(normal).normalized()
    faces = []
    verts = []
    n = 12
    for i, p in enumerate(path):
        before = path[i - 1] if closed or i else p
        after = path[(i + 1) % len(path)] if closed or i < len(path) - 1 else p
        tangent = ((p - before).normalized() + (after - p).normalized()).normalized()
        across = tangent.cross(normal)
        for j in range(n):
            t = 2 * pi * j / n
            verts.append(p - center + (normal * cos(t) + across * sin(t)) * (bar["db"] / 2000))
            if i or closed:
                a, b = i * n + j, i * n + (j + 1) % n
                count = n * len(path)
                faces.append(((a - n) % count, (b - n) % count, b, a))
    if not closed:
        faces.extend([tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))])
    return kit.part(title, verts, faces, center, mat, "IfcReinforcingBar", 0, smooth=True)


def build(kit, r):
    design = r["steel"]
    s = kit.scene
    s.name = "Lumora · Armado por coordenadas"
    s["Estado"] = "Prediseño · revisar interferencias y controles antes de detallar"
    s["layout_conflicts"] = json.dumps(design["conflicts"], ensure_ascii=False)
    s["layout_summary"] = json.dumps(design["summary"])
    s["layout_index"] = -1
    colors = {
        "LONG": (0.16, 0.53, 0.98),
        "PIN": (0.98, 0.62, 0.12),
        "LINK": (0.16, 0.79, 0.74),
        "COLLAR": (0.8, 0.44, 0.99),
        "START": (0.26, 0.78, 0.38),
        "MX": (0.37, 0.52, 0.68),
        "MY": (0.54, 0.66, 0.74),
    }
    palette = {key: material(design["labels"][key], color, 0.48, 0.36) for key, color in colors.items()}
    bands = (
        {
            "CORE": ("Confinamiento de nudo", material("Núcleo de nudo", (0.04, 0.64, 0.92))),
            "SPLIT": ("Hendimiento de cabezas", material("Hendimiento de cabezas", (0.98, 0.29, 0.08))),
            "PILE": ("Cerco de arranques", material("Cerco de arranques", (0.68, 0.91, 0.15))),
        }
        if "nodeCages" in r["layout"]
        else {}
    )
    alert = material("Revisar interferencia", (1, 0.04, 0.015), 0.22)
    affected = {p["b"] for p in design["conflicts"]}
    for ob in list(s.objects):
        if ob.get("layout_id") in affected:
            ob.data.materials[0] = alert
    last = None
    for bar in design["bars"]:
        host, kind = bar["owner"], bar["kind"]
        if last != host:
            kit.collection("Armado · " + host)
            last = host
        label, finish = bands.get(bar.get("nodeBand"), (design["labels"][kind], palette[kind]))
        title = f"{bar['id']} · {label} Ø{bar['db']}"
        ob = sweep(kit, bar, title, alert if bar["conflict"] else finish)
        ob["layout_id"] = bar["id"]
        ob["Apoyo"] = host
        ob["Tipo_armadura"] = label
        ob["Diametro_mm"] = bar["db"]
        ob["Radio_eje_mm"] = bar["radius"]
        ob["Longitud_mm"] = bar["lengthMM"]
        ob["Acero_kg"] = bar["kg"]
        ob["Interferencia"] = bar["conflict"]
        if bar.get("capTie"):
            ob["Zona"] = "Confinamiento en encepado"
            ob["Ktr_propuesto_mm"] = design["supports"][host]["confinement"]["ktrMM"]
        if "nodeBand" in bar:
            ob["Zona"] = label
            ob["DC_zona_preliminar"] = bar["bandDC"]
            ob["Cierre"] = "Verificar detalle sísmico"
        if "cut" in bar:
            cut = bar["cut"]
            ob["Cruce_cono_mm"] = cut["cutMM"]
            ob["Cruce_grupo_mm"] = cut["groupCutMM"]
            ob["Ramas_par"] = cut["legs"]
            ob["DC_acero_par"] = cut["steelDC"]
            ob["DC_geometría_par"] = cut["geometryDC"]
        if "key" in bar:
            ob["Llave"] = bar["key"]
        if "anchor" in bar:
            ob["Perno"] = bar["anchor"]
            if "developmentMM" in bar:
                ob["Desarrollo_requerido_mm"] = bar["developmentMM"]
        if "face" in bar:
            ob["Cara"] = bar["face"]


class LUMORA_OT_layout_pair(bpy.types.Operator):
    bl_idname = "lumora.layout_pair"
    bl_label = "Localizar interferencia de armado"
    action: bpy.props.EnumProperty(items=[(k, k, "") for k in ("NEXT", "PREV", "ALL")])

    def execute(self, ctx):
        s = ctx.scene
        if ctx.mode != "OBJECT" or "layout_conflicts" not in s:
            return {"CANCELLED"}
        pairs = json.loads(s["layout_conflicts"])
        show = self.action == "ALL"
        if not pairs and not show:
            return {"CANCELLED"}
        i = s.get("layout_index", -1)
        if show:
            s["layout_index"] = -1
        else:
            i = ((max(0, i) - 1) if self.action == "PREV" else i + 1) % len(pairs)
            s["layout_index"] = i
        ids = set() if show else {pairs[i]["a"], pairs[i]["b"]}
        selected = []
        for ob in s.objects:
            if ob.type != "MESH":
                continue
            if show:
                if "layout_before" in ob:
                    ob.hide_viewport = bool(ob["layout_before"])
                    del ob["layout_before"]
                continue
            if "layout_before" not in ob:
                ob["layout_before"] = ob.hide_viewport
            active = ob.get("layout_id") in ids
            ob.hide_viewport = not active
            if active:
                selected.append(ob)
        ctx.view_layer.update()
        if not show:
            for ob in ctx.selected_objects:
                ob.select_set(False)
            for ob in selected:
                ob.select_set(True)
            if selected:
                ctx.view_layer.objects.active = selected[0]
        if not bpy.app.background:
            for area in ctx.screen.areas:
                if area.type != "VIEW_3D":
                    continue
                region = next(r for r in area.regions if r.type == "WINDOW")
                with ctx.temp_override(area=area, region=region):
                    if show:
                        area.spaces.active.region_3d.view_perspective = "CAMERA"
                    else:
                        area.spaces.active.region_3d.view_perspective = "PERSP"
                        bpy.ops.view3d.view_selected(use_all_regions=False)
        return {"FINISHED"}


def draw(box, scene):
    from .structural_panel import _line

    a = json.loads(scene["layout_summary"])
    box.label(text=f"{a['bars']} barras · {a['kg']:.1f} kg · Prediseño")
    _line(
        box,
        "Rojo · revisar. Azul · longitudinales. Verde · pilotes. Turquesa · cercos. Oro · horquillas. Violeta · llaves.",
    )
    box.label(text=f"{a['clashes']} interferencias · {a['failed']} controles excedidos")
    i = scene.get("layout_index", -1)
    if i >= 0:
        p = json.loads(scene["layout_conflicts"])[i]
        _line(box, f"{i + 1}/{a['clashes']} · {p['reason']} · {p['a']} / {p['b']}")
    if a["clashes"]:
        row = box.row(align=True)
        for key, title in (("PREV", "Anterior"), ("NEXT", "Siguiente"), ("ALL", "Conjunto")):
            row.operator("lumora.layout_pair", text=title).action = key
    _line(
        box,
        "Los controles corresponden al armado generado. Recalcula desde el origen tras cambiar coordenadas.",
    )
