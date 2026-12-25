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
    closed = bar["kind"] != "PIN" and not bar.get("openEnds")
    if closed:
        path.pop()
    center = sum(path, Vector()) / len(path)
    # A fixed normal to each planar bend avoids twisting at the closing seam.
    normal = Vector((0, 0, 1))
    if bar["kind"] == "PIN":
        normal = (path[-1] - path[0]).cross(normal).normalized()
    faces = []
    verts = []
    n = 12
    for i, p in enumerate(path):
        before = path[i - 1] if closed or i else p
        after = path[(i + 1) % len(path)] if closed or i < len(path) - 1 else p
        tangent = ((p - before).normalized() + (after - p).normalized()).normalized()
        if bar.get("openEnds"):
            # Keep a circular section through the lap's change in elevation.
            normal = (normal - tangent * normal.dot(tangent)).normalized()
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
        "TIE_X": (0.35, 0.32, 0.96),
        "TIE_Y": (0.98, 0.43, 0.68),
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
    if summary := design["route"].get("closures"):
        s["Estado"] = "Detalle para revisión · comprobar cierres y transferencia"
        s["Ganchos"] = summary["ends"]
        s["Trabas"] = summary["ties"]
    if design["route"].get("edge"):
        s["Estado"] = "Refuerzo de borde · solo inspección. Verificar cierres de llave y transferencia"
        s["Apoyos_pendientes"] = len(design["route"]["edge"])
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
        if "edgeDC" in bar:
            ob["DC_ruta_acero"] = bar["edgeDC"]
            ob["Caso_ruta_acero"] = bar["edgeCase"]
            if kind == "COLLAR":
                ob["Llave"] = bar["key"]
                ob["Cierre"] = "Cerco idealizado · pendiente de detallar y justificar"
        if bar.get("capTie"):
            ob["Zona"] = "Confinamiento en encepado"
            ob["Ktr_propuesto_mm"] = design["supports"][host]["confinement"]["ktrMM"]
        if "nodeBand" in bar:
            ob["Zona"] = label
            ob["DC_zona_preliminar"] = bar["bandDC"]
            ob["Cierre"] = "Verificar detalle sísmico"
        if h := bar.get("hooks"):
            ob["Cierre"] = "Dos ganchos de 135° · por verificar"
            ob["Ángulo_mínimo_grados"] = h["angleDeg"]
            ob["Cola_mm"] = h["tailMM"]
            ob["Diámetro_interior_mm"] = h["insideMM"]
            ob["Recubrimiento_mm"] = h["coverMM"]
            ob["Barra_abrazada"] = h["engaged"]
            ob["DC_gancho"] = h["ratio"]
            ob["Revisar_cierre"] = bool(
                bar["conflict"]
                or not h["engaged"]
                or not h["tangent"]
                or h["ratio"] > 1
                or h["coverMM"] + 1e-6 < h["needMM"]
            )
            if "parent" in bar:
                ob["Cerco"] = bar["parent"]
                ob["Capa"] = bar["layer"]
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
    action: bpy.props.EnumProperty(items=[(k, k, "") for k in ("NEXT", "PREV", "ALL", "LAYER")])

    def execute(self, ctx):
        s = ctx.scene
        if ctx.mode != "OBJECT" or "layout_conflicts" not in s:
            return {"CANCELLED"}
        pairs = json.loads(s["layout_conflicts"])
        show = self.action == "ALL"
        layer = self.action == "LAYER"
        if layer and (not ctx.active_object or "Ángulo_mínimo_grados" not in ctx.active_object):
            self.report({"WARNING"}, "Selecciona un cerco o una traba.")
            return {"CANCELLED"}
        if not pairs and not show and not layer:
            return {"CANCELLED"}
        i = s.get("layout_index", -1)
        if show or layer:
            s["layout_index"] = -1
        else:
            i = ((max(0, i) - 1) if self.action == "PREV" else i + 1) % len(pairs)
            s["layout_index"] = i
        if layer:
            ob = ctx.active_object
            ring = ob.get("Cerco", ob.get("layout_id"))
            ids = {ring} | {item.get("layout_id") for item in s.objects if item.get("Cerco") == ring}
        else:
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
    if "Ganchos" in scene:
        _line(
            box,
            f"{scene['Ganchos']} extremos · {scene['Trabas']} trabas. Selecciona un cerco o una traba.",
        )
        row = box.row(align=True)
        row.operator("lumora.layout_pair", text="Aislar capa").action = "LAYER"
        row.operator("lumora.layout_pair", text="Ver todo").action = "ALL"
    if a["clashes"]:
        row = box.row(align=True)
        for key, title in (("PREV", "Anterior"), ("NEXT", "Siguiente"), ("ALL", "Conjunto")):
            row.operator("lumora.layout_pair", text=title).action = key
    _line(
        box,
        "Los controles corresponden al armado generado. Recalcula desde el origen tras cambiar coordenadas.",
    )


def faces(kit, r):
    """Display normal sections on their own governing load cases, not a common load state."""
    from .metal_cap_faces import surface

    proof = r["seismic"]["proof"]
    g = r["layout"]
    origin = Vector((g["cap"][0], g["cap"][1], -g["cap"][4])) * 0.001
    kit.collection("Caras normales · envolventes")
    pending = material("Cara por justificar", (0.96, 0.65, 0.06))
    alert = material("Cara excedida", (0.93, 0.05, 0.06))
    measured = material("Cara con área de proyecto", (0.12, 0.68, 0.91))
    rows = [
        (name + " · " + f["kind"] + " " + str(f["index"]), f)
        for name, support in proof["supports"].items()
        for f in support["nodes"]
    ]
    rows.extend((f"Pilote {i + 1}", item["node"]) for i, item in enumerate(proof["piles"]))
    for name, row in rows:
        q = row["stress"]
        result = row["balance"]
        center = origin + Vector(r["graph"]["nodes"][result["id"] - 1])
        verts, polys = surface(row["computed"], q["normal"])
        failed = row["outside"] or q["ratio"] is None or q["ratio"] > 1 or result["residualKN"] > 1e-5
        title = f"Cara {result['id']} · " + name
        if polys:
            obj = kit.part(
                title,
                [Vector(p) * 0.001 for p in verts],
                polys,
                center,
                alert if failed else measured if q["documented"] else pending,
                "IfcVirtualElement",
                0,
            )
        else:
            obj = kit.box(title, center, Vector((0.03, 0.03, 0.03)), alert, "IfcVirtualElement")
        obj["lumora_stm"] = True
        obj["Cara_nodal"] = result["id"]
        obj["Caso_normal"] = q["case"]
        obj["Equilibrio_kN"] = result["residualKN"]
        obj["Caso_residual"] = result["case"]
        obj["Área_de_cálculo_mm2"] = q["areaMM2"]
        obj["Área_documentada"] = q["documented"]
        obj["Límite_MPa"] = q["limitMPa"]
        obj["Demanda_kN"] = q["demandKN"]
        if q["ratio"] is not None:
            obj["DC_transferencia"] = q["ratio"]
            obj["Esfuerzo_MPa"] = q["stressMPa"]
        obj["Fuente"] = "Biela " + str(q["neighbour"]) if q["neighbour"] else "Resultante"


def direct_field(kit, direct, red, blue):
    """One simultaneous case only. Rejected trial bars never become IFC steel."""
    info = direct["summary"]
    nodes = direct["nodes"]
    pts = [Vector(n["xyz"]) * 0.001 for n in nodes]
    amber = material("Transferencia por verificar", (1, 0.53, 0.06))
    kit.collection("Transferencia 3D · " + info["case"])
    for i, n in enumerate(nodes):
        if n["kind"] == "Peso":
            continue
        pos = pts[i]
        delta = Vector((0, 0, 0.022))
        o = kit.rod(
            n["kind"] + " · " + n["owner"] + f" · {n['index']}",
            pos - delta,
            pos + delta,
            0.044,
            amber,
            12,
            "IfcVirtualElement",
            0,
        )
        o["lumora_stm"] = True
        o["Nudo"] = i + 1
        o["Residual_kN"] = n["balance"]["residualKN"]
        if n["section"]["dc"] is not None:
            o["DC_cara_preliminar"] = n["section"]["dc"]
            o["Caso_cara"] = n["section"]["case"]
        if "angle" in n:
            o["Ángulo_mínimo"] = n["angle"]["deg"]
            o["Caso_ángulo"] = n["angle"]["case"]
    for direct_only in (True, False):
        kit.collection("Anclajes y llaves a pilotes" if direct_only else "Equilibrio del conjunto")
        for v in direct["links"]:
            if v["direct"] != direct_only or abs(v["kN"]) < 1e-7:
                continue
            i, j = v["i"], v["j"]
            t = v["kN"] > 0
            title = ("Tirante" if t else "Biela") + f" {i + 1}–{j + 1}"
            if direct_only:
                title += f" · {nodes[i]['kind']} {nodes[i]['index']} → P{nodes[j]['index']}"
            o = kit.rod(
                title,
                pts[i],
                pts[j],
                0.016 if direct_only else 0.003,
                blue if t else red,
                8,
                "IfcVirtualElement",
                0,
            )
            o["lumora_stm"] = True
            o["Directa"] = direct_only
            o["Caso"] = info["case"]
            o["Axial_kN"] = v["kN"]
            o["As_requerida_mm2"] = v["tieMM2"]
            o["Ac_requerida_mm2"] = v["strutMM2"]
            if "strutDC" in v:
                o["DC_extremo_biela"] = v["strutDC"]
            o["Caso_tracción"] = v["tensionCase"] or "—"
            o["Caso_compresión"] = v["compressionCase"] or "—"
            if trial := v.get("trial"):
                o["Ensayo_sin_instalar"] = (
                    trial.get("reason") or f"{trial['count']} Ø{trial['db']} · ld {trial['developmentMM']} mm"
                )
                o["Conflictos_del_ensayo"] = trial.get("hits", 0)
                o["Desarrollo_cabe"] = trial.get("fit", False)
