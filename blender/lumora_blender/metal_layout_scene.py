"""Editable swept reinforcement objects. Origin at the top centre datum of the cap."""

from math import ceil, cos, sin, pi
import json
import bpy
from mathutils import Vector
from .metal_scene import material


def sweep(kit, bar, title, mat, virtual=False):
    kind = "IfcVirtualElement" if virtual else "IfcReinforcingBar"
    path = [Vector(p) * 0.001 for p in bar["points"]]
    if len(path) == 2:
        return kit.rod(title, *path, bar["db"] / 2000, mat, 12, kind, 0)
    closed = bar["kind"] != "PIN" and not bar.get("openEnds")
    if closed:
        path.pop()
    center = sum(path, Vector()) / len(path)
    # A fixed normal to each planar bend avoids twisting at the closing seam.
    normal = Vector((0, 0, 1))
    if bar["kind"] == "BENT":
        normal = (path[1] - path[0]).cross(path[-1] - path[-2]).normalized()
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
    return kit.part(title, verts, faces, center, mat, kind, 0, smooth=True)


def shaft_info(ob, detail):
    ob["Continuidad_virtual"] = True
    if "tiePlayMM" in detail:
        ob["Holgura_traba_mm"] = detail["tiePlayMM"]
    if detail["lateralGapMM"] > 1e-6 and "tiePlayMM" not in detail and not detail.get("returnSeat"):
        ob["Sujeción_pendiente"] = True
        ob.data.materials[0] = material("Sujeción pendiente", (0.97, 0.13, 0.04))
    ob["Z_extremo_mm"] = detail["endZ"]
    ob["Holgura_lateral_mm"] = detail["lateralGapMM"]
    ob["Desarrollo_fuste_mm"] = detail["ldMM"]
    ob["Desarrollo_encepado_mm"] = detail["capLdMM"]
    ob["Revisión_fuste"] = "Propuesta continua sin empalmes. Verificar ejecución y ciclos."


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
    bars = design["bars"]
    if changes := r.get("direct", {}).get("collectors", {}).get("changes"):
        from .metal_collector_fit import shifted

        bars = shifted(bars, changes)
    from .metal_shaft_cage import extend

    path = r.get("direct", {}).get("pathway", {})
    details = path.get("shaft", {}).get("details", {})
    retired = set(path.get("retired", []))
    for bar in bars:
        if bar["id"] in retired:
            continue
        bar = extend(bar, details)
        host, kind = bar["owner"], bar["kind"]
        if last != host:
            kit.collection("Armado · " + host)
            last = host
        label, finish = bands.get(bar.get("nodeBand"), (design["labels"][kind], palette[kind]))
        title = f"{bar['id']} · {label} Ø{bar['db']}"
        ob = sweep(kit, bar, title, alert if bar["conflict"] else finish)
        if "adjustMM" in bar:
            ob["Ajuste_traba_mm"] = bar["adjustMM"]
            ob.data.materials[0] = material("Traba ajustada", (1.0, 0.24, 0.65))
        ob["layout_id"] = bar["id"]
        ob["Apoyo"] = host
        if bar["id"] in details:
            shaft_info(ob, details[bar["id"]])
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
    bl_description = "Identifica las piezas del apoyo que interfieren para revisar sus posiciones"
    action: bpy.props.EnumProperty(
        items=[(k, k, "") for k in ("NEXT", "PREV", "ALL", "LAYER", "PILE", "SECONDARY", "STAGE")]
    )

    stage: bpy.props.IntProperty(default=0, min=0)

    def execute(self, ctx):
        s = ctx.scene
        if ctx.mode != "OBJECT" or "layout_conflicts" not in s:
            return {"CANCELLED"}
        pairs = json.loads(s["layout_conflicts"])
        show = self.action == "ALL"
        secondary = self.action == "SECONDARY"
        if secondary and (
            not ctx.active_object
            or not ctx.active_object.get("Ensayo_virtual")
            or "Colector" not in ctx.active_object
        ):
            self.report({"WARNING"}, "Selecciona una barra cian o una cabeza de un tirante secundario.")
            return {"CANCELLED"}
        pile = self.action == "PILE"
        if pile and (not ctx.active_object or "Jaula_pilote" not in ctx.active_object):
            self.report({"WARNING"}, "Selecciona una espiral, una cabeza o un tirante de prueba.")
            return {"CANCELLED"}
        layer = self.action == "LAYER"
        if layer and (not ctx.active_object or "Ángulo_mínimo_grados" not in ctx.active_object):
            self.report({"WARNING"}, "Selecciona un cerco o una traba.")
            return {"CANCELLED"}
        stage = self.action == "STAGE"
        if stage and ("layout_path" not in s or self.stage >= len(json.loads(s["layout_path"])["stages"])):
            return {"CANCELLED"}
        if not stage and not pairs and not show and not layer and not pile and not secondary:
            return {"CANCELLED"}
        i = s.get("layout_index", -1)
        if stage or show or layer or pile or secondary:
            s["layout_index"] = -1
        else:
            i = ((max(0, i) - 1) if self.action == "PREV" else i + 1) % len(pairs)
            s["layout_index"] = i
        if stage:
            s["layout_stage"] = self.stage
            ids = set(json.loads(s["layout_path"])["stages"][self.stage]["ids"])
        elif secondary:
            support = ctx.active_object["Colector"]
            ids = set()
        elif pile:
            ids = {
                item["layout_id"]
                for item in s.objects
                if item.get("Jaula_pilote") == ctx.active_object["Jaula_pilote"] and "layout_id" in item
            }
        elif layer:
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
            active = ob.get("Colector") == support if secondary else ob.get("layout_id") in ids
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
    if "layout_path" in scene:
        path = json.loads(scene["layout_path"])
        path_label(box, path["summary"])
        _line(box, "Ver por tramo · violeta indica los nuevos arranques virtuales.")
        stages = path["stages"]
        k = scene.get("layout_stage", 0) % len(stages)
        a = stages[k]
        _line(box, f"{k + 1}/{len(stages)} · {a['name']} · D/C {a['dc']:.4f} · {a['case']}")
        row = box.row(align=True)
        for idx, label in [
            ((k - 1) % len(stages), "Anterior"),
            (k, "Aislar"),
            ((k + 1) % len(stages), "Siguiente"),
        ]:
            op = row.operator("lumora.layout_pair", text=label)
            op.action = "STAGE"
            op.stage = idx
        row.operator("lumora.layout_pair", text="Todo").action = "ALL"
        for idx, v in enumerate(stages):
            if v["name"].startswith(
                (
                    "Contacto · ",
                    "Tracción · ",
                    "Marco · ",
                    "Inserto · ",
                    "Junta · ",
                    "Conos · ",
                    "Borde X · ",
                    "Borde Y · ",
                )
            ):
                op = box.operator("lumora.layout_pair", text=v["name"] + " · aislar")
                op.action = "STAGE"
                op.stage = idx
        if shaft := path["summary"].get("shaft"):
            row = box.row(align=True)
            for j, v in enumerate(shaft["rows"]):
                if j and j % 5 == 0:
                    row = box.row(align=True)
                op = row.operator("lumora.layout_pair", text=f"Fuste {j + 1}")
                op.action = "STAGE"
                op.stage = len(stages) - len(shaft["rows"]) + j
            for idx, v in enumerate(stages):
                if v["name"].startswith("Sin traba"):
                    op = box.operator("lumora.layout_pair", text=v["name"] + " · " + str(len(v["ids"])))
                    op.action = "STAGE"
                    op.stage = idx
    if "layout_collectors" in scene:
        t = json.loads(scene["layout_collectors"])
        if junction := t.get("junction"):
            for owner, v in junction["after"].items():
                angle = v["minimum"]
                label = f"{angle:.2f}°" if angle is not None else "sin par"
                _line(box, f"{owner} · junta · {v['below']}/{v['active']} bajo 25° · mínimo {label}")
            for reason in junction["rejected"]:
                _line(box, reason)
        if angular := t.get("angular"):
            _line(
                box, f"Nudos bajo 25° · {angular['before']} → {angular['after']} · rojos en transferencia 3D"
            )
            for reason in angular["rejected"]:
                _line(box, reason)
        if fit := t.get("fitStudy"):
            _line(
                box,
                f"{fit['goal']} · D/C acero {fit['steelDC']:.3f} · {fit['shifted']} trabas ajustadas en rosa · sin aprobar",
            )
            _line(
                box,
                f"Profundidades {fit['minDepthMM']:.0f}–{fit['maxDepthMM']:.0f} mm · comprobar excentricidades y rigidez",
            )
        _line(
            box,
            f"{t['mode']} · {t['fit']}/{t['ties']} tirantes secundarios de ensayo · {t['pairs']} interferencias en lo trazado",
        )
        _line(
            box,
            f"{t['angleFailures']} nudos por ángulo · {t['strutPending']} bielas pendientes · sin acreditar",
        )
        if t["bars"]:
            _line(box, "Selecciona una barra cian o su cabeza naranja para aislar los secundarios del apoyo.")
            ob = bpy.context.active_object
            if ob and "Momento_pendiente_kNm" in ob:
                _line(
                    box,
                    f"{ob['Colector']} · {ob['Nudos']} · Ø{ob['Diámetro_mm']} · {ob['Tracción_kN']:.1f} kN por barra",
                )
                _line(box, f"Momento pendiente del paquete {ob['Momento_pendiente_kNm']:.2f} kN·m")
            row = box.row(align=True)
            row.operator("lumora.layout_pair", text="Aislar secundarios").action = "SECONDARY"
            row.operator("lumora.layout_pair", text="Ver todo").action = "ALL"
    if "layout_bent" in scene:
        t = json.loads(scene["layout_bent"])
        _line(
            box,
            f"Ensayo · {t['routed']}/{t['requested']} rutas completas · {t['pairs']} conflictos · sin instalar",
        )
        _line(
            box,
            "Cian · paquete completo. Ámbar · parcial. Naranja · cabeza mecánica. Violeta · espiral. Selecciona una pieza para aislar la jaula.",
        )
        ob = bpy.context.active_object
        if ob and "Presión_curva_MPa" in ob:
            _line(
                box,
                f"Desvío {ob['Desvío_kN']:.1f} kN · {ob['Presión_curva_MPa']:.1f} MPa · D/C preliminar {ob['DC_curva_preliminar']:.2f}",
            )
            _line(
                box,
                f"{ob['Ajuste_radio']} · radio {ob['Radio_eje_mm']:.0f} mm · objetivo {ob['Radio_a_ensayar_mm']:.0f} mm",
            )
        row = box.row(align=True)
        row.operator("lumora.layout_pair", text="Aislar pilote").action = "PILE"
        row.operator("lumora.layout_pair", text="Ver todo").action = "ALL"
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
    warning = material("Ángulo inferior a 25°", (1.0, 0.025, 0.05))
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
            0.085 if n["kind"] == "Colector" else 0.044,
            warning if n.get("angle", {}).get("deg", 90) < 25 - 1e-7 else amber,
            12,
            "IfcVirtualElement",
            0,
        )
        o["lumora_stm"] = True
        o["Nudo"] = i + 1
        if "radiusMM" in n:
            o["Radio_zona_mm"] = n["radiusMM"]
            o["Colector"] = n["owner"]
            if "offsetMM" in n:
                o["Ajuste_XYZ_mm"] = n["offsetMM"]
                o["Profundidad_mm"] = -n["xyz"][2]
        o["Residual_kN"] = n["balance"]["residualKN"]
        if n["section"]["dc"] is not None:
            o["DC_cara_preliminar"] = n["section"]["dc"]
            o["Caso_cara"] = n["section"]["case"]
        if "angle" in n:
            o["Ángulo_mínimo"] = n["angle"]["deg"]
            o["Caso_ángulo"] = n["angle"]["case"]
            o["Biela_crítica"] = n["angle"]["strut"] + 1
            o["Tirante_crítico"] = n["angle"]["tie"] + 1
    for direct_only in (False,) if "levels" in info else (True, False):
        kit.collection("Anclajes y llaves a pilotes" if direct_only else "Equilibrio del conjunto")
        for number, v in enumerate(direct["links"], 1):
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
                0.016
                if direct_only or v.get("role") == "RING"
                else 0.007
                if v.get("role") in ("FEED", "PILE")
                else 0.003,
                blue if t else red,
                8,
                "IfcVirtualElement",
                0,
            )
            o["lumora_stm"] = True
            o["Directa"] = direct_only
            o["Número_enlace"] = number
            if "role" in v:
                o["Tramo"] = v["role"]
                if "stiffnessKNmm" in v:
                    o["EA_kN"] = v["eaN"] / 1000
                    o["Rigidez_kN_mm"] = v["stiffnessKNmm"]
                if "designKN" in v:
                    o["Envolvente_kN"] = v["designKN"]
                    o["Caso_envolvente"] = v["designCase"] or "—"
                if "seat" in v:
                    seat = v["seat"]
                    o["Tirante_secundario"] = seat.get("reason") or f"{seat['count']} Ø{seat['db']} · ensayo"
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


def deviations(kit, trial, fc):
    """Keep the physical schedule unchanged. Isolate each virtual assembly with its starters."""
    s = kit.scene
    s["Estado"] = "Tirantes desviados virtuales · sin acreditar"
    from .metal_deviated_ties import bend_screen

    s["layout_bent"] = json.dumps(trial["summary"], ensure_ascii=False)
    colors = {
        "BENT": material("Ensayo · Tirantes desviados", (0.04, 0.9, 0.95)),
        "HEAD": material("Ensayo · Cabezas mecánicas", (1, 0.41, 0.025)),
        "HELIX": material("Ensayo · Espirales", (0.65, 0.14, 0.97)),
    }
    partial = material("Ensayo · Paquete parcial", (1.0, 0.68, 0.08))
    alert = material("Ensayo · Conflicto", (1, 0.01, 0.01))
    hits = {v[k] for v in trial["conflicts"] for k in ("a", "b")}
    starters = {tag: b["owner"] for b in trial["bars"] if b["kind"] == "HELIX" for tag in b["starters"]}
    for ob in s.objects:
        if ob.get("layout_id") in starters:
            ob["Jaula_pilote"] = starters[ob["layout_id"]]
    for kind, name in (("BENT", "Tirantes desviados"), ("HEAD", "Cabezas mecánicas"), ("HELIX", "Espirales")):
        kit.collection("Ensayo · " + name)
        for b in trial["bars"]:
            if b["kind"] != kind:
                continue
            ob = sweep(
                kit,
                b,
                b["id"] + " · " + name,
                alert
                if b["id"] in hits
                else partial
                if b.get("incomplete") and kind == "BENT"
                else colors[kind],
                virtual=True,
            )
            ob["layout_id"] = b["id"]
            ob["Ensayo_virtual"] = True
            ob["Diámetro_mm"] = b["db"]
            if kind == "HELIX":
                ob["Jaula_pilote"] = b["owner"]
                ob["Paso_mm"] = b["pitch"]
                ob["Vueltas"] = b["turns"]
                ob["Arranques"] = len(b["starters"])
            else:
                ob["Jaula_pilote"] = f"Pilote {b['pile']}"
                ob["Tramo"] = b["link"]
                ob["Paquete_incompleto"] = b.get("incomplete", False)
                ob["Barras_requeridas"] = b["required"]
                ob["Tracción_kN"] = b["forceKN"]
                ob["Caso"] = b["case"]
                if kind == "HEAD":
                    ob["Espesor_mm"] = b["thickness"]
                    ob["DC_apoyo_local"] = b["bearingDC"]
                    ob["DC_flexión_placa"] = b["bendingDC"]
                    ob["DC_corte_placa"] = b["shearDC"]
                else:
                    bend = bend_screen(b, fc)
                    ob["Radio_inicial_mm"] = b["initialRadius"]
                    ob["Presión_inicial_MPa"] = b["initialPressureMPa"]
                    ob["Ajuste_radio"] = b["resize"]
                    ob["Presión_curva_MPa"] = bend["pressureMPa"]
                    ob["Referencia_curva_MPa"] = bend["referenceMPa"]
                    ob["DC_curva_preliminar"] = bend["ratio"]
                    ob["Radio_a_ensayar_mm"] = bend["radiusMM"]
                    ob["Margen_recto_a_2db_mm"] = bend["straightMarginMM"]
                    ob["Radio_eje_mm"] = b["radius"]
                    ob["Ángulo_desvío"] = b["angle"]
                    ob["Desvío_kN"] = b["deviationKN"]
                    ob["Retorno_superior_kN"] = b["upperKN"]
                    ob["Retorno_inferior_kN"] = b["lowerKN"]
                    ob["Par_superior_kNm"] = b["upperKNm"]
                    ob["Par_inferior_kNm"] = b["lowerKNm"]


def secondary(kit, trial):
    """Only whole trial bundles, never IFC quantities or the approved schedule."""
    kit.scene["layout_collectors"] = json.dumps(trial["summary"], ensure_ascii=False)
    steel = material("Secundarios · ensayo", (0.08, 0.72, 0.88))
    gold = material("Asientos · ensayo", (1.0, 0.48, 0.05))
    for name in trial["summary"]["rows"]:
        kit.collection("Tirantes secundarios · " + name)
        for b in trial["bars"]:
            if b["owner"] != name:
                continue
            v = trial["links"][b["link"] - 1]
            head = b["kind"] == "HEAD"
            ob = sweep(
                kit,
                b,
                ("Cabeza " if head else "Secundario ") + b["id"],
                gold if head else steel,
                virtual=True,
            )
            ob["Ensayo_virtual"] = True
            ob["Colector"] = name
            ob["Nudos"] = f"{v['i'] + 1}–{v['j'] + 1}"
            ob["Caso"] = b["case"]
            ob["Tracción_kN"] = b["forceKN"]
            ob["Diámetro_mm"] = b["db"]
            if "stiffnessKNmm" in v:
                ob["Rigidez_paquete_kN_mm"] = v["stiffnessKNmm"]
                ob["Factor_gobernante"] = str(v["factor"] or "EA uniforme")
            ob["Momento_pendiente_kNm"] = v["seat"]["momentKNm"]
            ob["DC_preliminar"] = b["bearingDC"] if head else v["seat"]["steelDC"]


def path_label(box, info):
    from .structural_panel import _line

    _line(box, f"Trayectoria reforzada · {info['mode']} · {info['cases']} estados")
    _line(box, f"{info['blocks']} bloques · {info['faces']} cortes · {info['failed']} secciones excedidas")
    _line(
        box, f"D/C de arranques {info['before']:.3f} → {info['pileDC']:.3f} · {info['pairs']} interferencias"
    )
    if joint := info.get("junction"):
        _line(box, f"Junta pedestal–encepado · {joint['added']} pasadores de ensayo · {joint['kg']:.1f} kg")
        for v in joint["rows"]:
            _line(
                box, f"{v['name']} · {v['added']} Ø{v['db'] or '—'} · D/C {v['beforeDC']:.3f} → {v['dc']:.3f}"
            )
            _line(
                box, f"Desarrollo {v['developmentDC']:.3f} · control previo con reserva {v['oldCheckDC']:.3f}"
            )
            if v["edgeFloor"] > 1:
                _line(box, f"Borde sin refuerzo · límite inferior D/C {v['edgeFloor']:.2f} > 1", "ERROR")
        _line(box, "Pasadores en turquesa · verificar adherencia, confinamiento y ciclos.")
    if tie := info.get("pileTie"):
        if tie["available"]:
            _line(box, f"Tracción directa · {tie['ties']} tirantes · {tie['pairs']} cruces nuevos")
            _line(
                box, f"Cajón 660 × {tie['postMM']} × {tie['wallMM']} mm · {tie['kg'] / 1000:.1f} t en total"
            )
            _line(
                box,
                f"Ruta D/C {tie['peak']:.3f} · {tie['over']} excesos en {tie['pending']} estados de referencia",
            )
            if "pendingCycles" in tie:
                basis = "proyecto" if tie["projectFit"] else "estudio"
                _line(box, f"Vainas · {tie['minGapMM']:.2f} mm · meta de {basis} {tie['requiredMM']} mm")
                _line(
                    box,
                    f"Holgura pendiente en {tie['pendingFits']} · ciclos pendientes en {tie['pendingCycles']}",
                )
                for a in tie["rows"]:
                    test = a["cyclic"]
                    state = {
                        "NO_TEST": "sin ensayo",
                        "MISMATCH": "incompatible",
                        "EXCEEDED": "insuficiente",
                        "COVERED": "bloque cubierto",
                    }[test["status"]]
                    _line(box, f"{a['pile']} · Δp {test['rangeMPa']:.2f} MPa · {state}")
                    if n := test.get("nonlinear"):
                        if study := n.get("study"):
                            _line(
                                box,
                                f"Nervios · {study['trials']} opciones · {study['originalKg']:.1f} → {study['kg']:.1f} kg",
                            )
                            _line(
                                box,
                                "Espesores (mm) · "
                                + " / ".join(str(v["thicknessMM"]) for v in study["stations"]),
                            )
                            _line(
                                box,
                                "Pasos (mm) · "
                                + " / ".join(str(v["pitchMM"]) for v in study["stations"][1:]),
                            )
                            if "after" in study:
                                b, aft = study["before"], study["after"]
                                _line(
                                    box,
                                    f"Sensibilidad · {b['peakMPa']:.2f} → {aft['peakMPa']:.2f} MPa · pérdida {b['loss']:.2%} → {aft['loss']:.2%}",
                                )
                            if study.get("edgeWarning"):
                                _line(
                                    box,
                                    f"Revisar borde · {study['edgeMPa']:.3f} MPa ≥ {study['thresholdMPa']:.3f} MPa",
                                )
                            if study.get("reason"):
                                _line(box, study["reason"])
                        if n["rings"]:
                            _line(
                                box,
                                f"Deslizamiento {n['slipMM']:.3f} mm · pérdida {n['loss']:.1%} · D/C {n['contactDC']:.3f}",
                            )
                        state = {
                            "SENSITIVITY": "sensibilidad sin calibrar",
                            "UNSTABLE": "sin equilibrio",
                            "COVERED": "bloque cubierto",
                            "EXCEEDED": "límite superado",
                            "MISMATCH": "ficha incompatible",
                            "INCOMPLETE": "historial pendiente",
                        }[n["status"]]
                        _line(box, "Contacto · " + state)
                if "pendingContact" in tie:
                    _line(box, f"Contacto no lineal pendiente en {tie['pendingContact']} apoyos")
                    _line(box, "Ámbar · indicio de fisura. Rojo · exceso de presión.")
                _line(box, "Ensayos por apoyo en el expediente de cimentación")
            _line(box, "Verificar camisas, tolerancias, ciclos y geotecnia")
        else:
            _line(box, "Tracción descartada · " + tie["reason"])
    if frame := info.get("capFrame"):
        if frame["available"]:
            _line(
                box,
                f"Marco directo · {len(frame['rails'])} líneas · {frame['kg'] / 1000:.1f} t · {frame['pairs']} cruces",
            )
            _line(
                box,
                f"Marco D/C {frame['steelDC']:.3f} · cortes {frame['cutDC']:.3f} · pilotes {frame['pileDC']:.3f}",
            )
            _line(
                box,
                f"Pendientes {frame['pending']} · cono sin refuerzo {max(v['capConeDC'] for v in frame['rows']):.3f}",
            )
            _line(box, f"Reservar {frame['outMM']:.0f} mm laterales y {frame['belowMM']:.1f} mm inferiores")
            _line(box, "Ensayo sin llaves · revisar ciclos, contacto y montaje")
        else:
            _line(box, "Marco descartado · " + frame["reason"])
    if em := info.get("embedded"):
        _line(box, f"Llaves distribuidas · {em['levels']} bandas · {em['trials']} pruebas")
        _line(
            box,
            f"Insertos {em['kg']:.1f} kg · D/C local {em['peak']:.3f} · {em['pending']} rutas por resolver",
        )
        _line(box, "Sensibilidad al 75 % de rigidez en una banda. Revisar soldadura, contacto y ciclos.")
        for row in em["rows"]:
            route = "sin equilibrio" if row["pathDC"] is None else f"{row['pathDC']:.3f}"
            _line(box, f"{row['name']} · D/C local {row['dc']:.3f} · ruta {route}")
    if cr := info.get("surface"):
        _line(
            box,
            f"Superficies de rotura · {cr['legs']} ramas y {cr['rods']} barras con cabeza · {cr['kg']:.1f} kg",
        )
        _line(box, f"D/C global de malla {cr['capDC']:.3f} · recepción en pilotes {cr['pileDC']:.3f}")
        _line(
            box, "Marcas blancas al aislar los cruces · rojo indica exceso de acero. Ensayo sin aprobación."
        )
        for row in cr["rows"]:
            _line(box, f"{row['name']} · D/C horquillas {row['anchorDC']:.3f}")
            for axis in row["axes"]:
                ratio = "sin equilibrio" if axis["unbalanced"] else f"D/C {axis['dc']:.3f}"
                _line(box, f"Borde {axis['axis']} · {axis['count']} barras · {ratio}")
                if axis["capacityKN"] > 0:
                    minimum = ceil(axis["demandKN"] / axis["capacityKN"])
                    _line(
                        box,
                        f"Mínimo teórico de {minimum} Ø{axis['db']} sin momentos. Verificar excentricidad y anclaje.",
                    )
    if info["distribution"]:
        dist = info["distribution"]
        _line(
            box, f"Malla {dist['before']:.3f} → {dist['after']:.4f} · verificar redistribución y adherencia."
        )
    else:
        _line(box, "No hay cortes internos libres. Transferencia local sin demostrar.")
    _line(
        box,
        f"Ensayo · sustituye {info['removed']} barras por {info['added']}. Se conserva el metrado original.",
    )
    if cage := info.get("shaft"):
        _line(
            box,
            f"{cage['bars']} barras prolongadas · {cage['rings']} cercos de ensayo · {cage['failed']} zonas excedidas",
        )
        _line(box, "Verde · fuste. Ámbar · transición. Sin crédito de cierre ni continuidad.")
        if ties := cage.get("interior"):
            _line(box, f"Azul · {ties['crossTies']} trabas. Rosa · {ties['closures']} cierres de corona.")
            _line(box, f"{ties['hooks']} retornos de 135° · {ties['loose']} barras pendientes de sujeción")
        for v in cage["rows"]:
            label = "del modelo" if v["known"] else "provisional"
            if "captured" in v:
                _line(box, f"{v['crown']} de corona · {v['captured']} con traba · {v['loose']} pendientes")
            elif "touched" in v:
                _line(
                    box,
                    f"{v['touched']}/{v['bars']} en contacto · {v['restraint']} cercos auxiliares sin crédito",
                )
            _line(
                box,
                f"{v['name']} · {v['count']} Ø{v['diameter']} cada {v['pitchMM']:.1f} mm · {v['bridge']} de transición",
            )
            _line(
                box,
                f"Zona {label} {v['zoneMM']:.0f} mm · desarrollo {v['ldMM']} mm · D/C nudo {v['faceDC']:.3f} · cercos {v['hoopDC']:.3f}",
            )
    _line(
        box,
        f"{info['references']} excesos de referencia. Revisar nudos, fustes, ciclos y suelo. Sin aprobación.",
        "ERROR",
    )


def insert_detail(kit, insert):
    """Alternative metal replaces the single key mesh, never overlays it."""
    name = insert["owner"]
    land = material("Llave distribuida", (0.11, 0.59, 0.88))
    stem = material("Núcleo embebido", (0.28, 0.34, 0.45))
    high = material("Exceso de inserto", (0.98, 0.09, 0.025))
    labels = {"ROOT": "Raíz soldada", "KEY": "Banda de apoyo", "STEM": "Núcleo"}
    for v in insert["pieces"]:
        mat = land if v["kind"] == "KEY" else stem
        ob = kit.box(
            v["id"] + " · " + labels[v["kind"]] + " · " + name,
            Vector(v["xyz"]) * 0.001,
            Vector(v["size"]) * 0.001,
            high if v["dc"] > 1 else mat,
            "IfcVirtualElement",
            bevel=0.0,
        )
        ob["layout_id"] = v["id"]
        ob["Apoyo"] = name
        ob["Inserto_virtual"] = insert["index"]
        ob["Estado"] = "Prediseño · verificar fabricación, contacto y ciclos"
        ob["DC_zona"] = v["dc"]
        ob["DC_acero"] = insert["steelDC"]
        ob["DC_CJP"] = insert["weldDC"]
        ob["DC_contacto_nominal"] = insert["nominalBearingDC"]
        ob["DC_contacto_sensible"] = insert["bearingDC"]
        ob["Caso_inserto"] = insert["case"]
        if "share" in v:
            ob["Fracción_nominal"] = v["share"]
            ob["Fracción_máxima"] = v["peakShare"]
            ob["Cortante_máximo_kN"] = v["peakKN"]


def surface_detail(kit, study, stage):
    high = material("Cruce excedido", (0.92, 0.055, 0.018))
    normal = material("Acero de borde", (0.035, 0.38, 0.94))
    white = material("Intersección con superficie", (1, 0.98, 0.84))
    bars = {v["id"]: v for v in study["bars"]}

    def marks(name, coords, ids, case, dc):
        # One virtual guide mesh for each isolatable cut. No analysis bars.
        if not coords:
            return
        pts, faces = [], []
        for pt in sorted(set(coords)):
            j = len(pts)
            pts.extend(
                (Vector(pt) + Vector(d) * 20) * 0.001
                for d in ((1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
            )
            for k in range(4):
                faces.extend([(j + k, j + (k + 1) % 4, j + tip) for tip in (4, 5)])
        guide = kit.part("Cruces · " + name, pts, faces, (0, 0, 0), white, "IfcVirtualElement", 0)
        guide["layout_id"] = "GUIDE · " + name
        guide["Guía_de_cruces"] = True
        guide.hide_render = True
        guide.hide_viewport = True
        stage(dict(name=name, case=case, dc=dc), sorted(ids) + [guide["layout_id"]])

    by_id = {o["layout_id"]: o for o in kit.scene.objects if "layout_id" in o}
    for row in study["rows"]:
        name = row["name"]
        kit.collection("Superficies de rotura · " + name)
        coords = []
        rods = set()
        for pin in row["pins"]:
            for leg in pin["legs"]:
                uid = leg["id"]
                rods.add(uid)
                coords.extend((*leg["xy"], leg[k]) for k in ("cutMM", "groupMM"))
                by_id[uid]["Estado_horquilla"] = pin["case"]
        critical = max(
            row["pins"],
            key=lambda v: max(v["demandKN"] * leg["share"] / leg["capacityKN"] for leg in v["legs"]),
        )
        marks("Conos · " + name, coords, rods, critical["case"], row["anchorDC"])
        for axis in row["axes"]:
            coords = []
            ids = set()
            k = "XY".index(axis["axis"])
            for trial in row["crossings"]:
                if trial["axis"] != axis["axis"]:
                    continue
                tag = trial["id"]
                mat = high if trial["dc"] > 1 else normal
                for suffix in ("", "A", "B"):
                    uid = tag + suffix
                    ids.add(uid)
                    obj = sweep(kit, bars[uid], "Borde · " + uid, mat, virtual=True)
                    obj["layout_id"] = uid
                    obj["Cruce_virtual"] = True
                    obj["Apoyo"] = name
                    obj["Caso_cruce"] = trial["case"]
                    obj["DC_cruce"] = trial["dc"]
                    obj["Tracción_kN"] = trial["forceKN"]
                    obj["Desarrollo_requerido_mm"] = trial["ldMM"]
                    obj["Estado"] = "Ensayo · verificar cabeza, montaje y ciclos"
                    for entry in trial["marks"]:
                        obj[f"Llave_{entry['key']}_disponible_mm"] = entry["availableMM"]
                        obj[f"Llave_{entry['key']}_fracción"] = entry["share"]
                for entry in trial["marks"]:
                    for cut in entry["cutsMM"]:
                        pt = bars[tag]["points"][0].copy()
                        pt[k] = cut
                        coords.append(tuple(pt))
            marks("Borde " + axis["axis"] + " · " + name, coords, ids, axis["case"], axis["dc"])


def reinforced_path(kit, path):
    from .metal_shaft_cage import extend

    cage = path.get("shaft")
    color = material("Arranques de ensayo", (0.72, 0.18, 0.93))
    scene = kit.scene
    stages = []

    def stage(row, ids=None):
        stages.append(dict(name=row["name"], ids=ids or row["ids"], case=row["case"], dc=row["dc"]))

    for row in path["supports"]:
        for kind in ("Anclaje", "Llave"):
            items = [v for v in row["entries"] if v["kind"] == kind]
            worst = max(items, key=lambda e: e["dc"])
            stage(
                dict(name=row["name"] + " · " + kind, case=worst["case"], dc=worst["dc"]),
                [i for e in items for i in e["ids"]],
            )
        stage(row)
    if junction := path.get("junction"):
        mat = material("Pasador de junta · ensayo", (0.02, 0.94, 0.80))
        by_id = {b["id"]: b for b in junction["bars"]}
        existing = {ob["layout_id"]: ob for ob in scene.objects if "layout_id" in ob}
        for row in junction["rows"]:
            stage(dict(row, name="Junta · " + row["name"]))
            kit.collection("Junta pedestal–encepado · " + row["name"])
            for bar in row["details"]:
                uid = bar["id"]
                if uid in by_id:
                    obj = sweep(kit, by_id[uid], f"Pasador {uid} · Ø{bar['db']}", mat, virtual=True)
                    obj["layout_id"] = uid
                    obj["Apoyo"] = row["name"]
                    obj["Pasador_virtual"] = True
                    obj["Estado"] = "Ensayo · sin crédito para la rotura del hormigón"
                else:
                    obj = existing[uid]
                obj["Caso_junta"] = row["case"]
                obj["Fuerza_junta_XYZ_kN"] = bar["forceKN"]
                obj["Desarrollo_junta_mm"] = bar["ldMM"]
                obj["Disponible_pedestal_mm"] = bar["upMM"]
                obj["Disponible_encepado_mm"] = bar["downMM"]
                obj["DC_desarrollo_junta"] = bar["developmentDC"]
    if study := path.get("surface"):
        surface_detail(kit, study, stage)
    if (tied := path.get("pileTie")) and tied["summary"]["available"]:
        from .metal_tension_scene import draw

        draw(kit, tied, stage)
    if (frame := path.get("capFrame")) and frame["pieces"]:
        info = frame["summary"]
        kit.collection("Marcos directos · alternativa sin llaves")
        steel = material("Montantes de marco", (0.09, 0.38, 0.68))
        shoe = material("Apoyos de contacto", (0.98, 0.55, 0.08))
        high = material("Marco excedido", (0.95, 0.06, 0.02))
        rails = {v["name"]: v for v in info["rails"]}
        ids = []
        for piece in frame["pieces"]:
            row = rails[piece["rail"]]
            mat = shoe if piece["kind"] == "Apoyo" else steel
            ob = kit.box(
                piece["id"] + " · " + piece["kind"],
                Vector(piece["xyz"]) * 0.001,
                Vector(piece["size"]) * 0.001,
                high if row["dc"] > 1 else mat,
                "IfcVirtualElement",
                bevel=0.0,
            )
            ob["Marco_virtual"] = piece["rail"]
            ob["layout_id"] = piece["id"]
            ob["DC_marco"] = row["dc"]
            ob["DC_contacto"] = row["bearingDC"]
            ob["DC_CJP"] = row["weldDC"]
            ob["Caso_marco"] = row["case"]
            ob["Acero_kg"] = piece["kg"]
            ob["Estado"] = "Alternativa sin llaves · pendiente de verificación"
            ob.hide_viewport = True
            ob.hide_render = True
            ids.append(piece["id"])
        plates = ["PL-" + v["name"] for v in info["rows"]]
        plates += (
            ["MF-CAP"]
            + ["MF-PED-" + v["name"] for v in info["rows"]]
            + [f"MF-PILE-{i + 1}" for i in range(len(info["piles"]))]
        )
        stage(dict(name="Marco · conjunto", dc=info["peak"], case=info["case"]), ids + plates)
        for axis in ("X", "Y"):
            row = max((v for k, v in rails.items() if k.startswith(axis)), key=lambda v: v["dc"])
            stage(dict(row, name="Marco · " + axis), [v for v in ids if v.startswith("MF-" + axis)] + plates)
    if em := path.get("embedded"):
        for row in em["rows"]:
            ids = [v["id"] for q in em["inserts"] if q["owner"] == row["name"] for v in q["pieces"]]
            stage(dict(row, name="Inserto · " + row["name"]), ids)
    for face in path["field"]["faces"]:
        stage(face)
    for row in path["piles"]:
        stage(row)
        kit.collection("Arranques de ensayo · " + row["name"])
        for b in path["bars"]:
            if b["owner"] != row["name"]:
                continue
            if cage:
                b = extend(b, cage["details"])
            obj = sweep(kit, b, f"{row['name']} · {b['id']} Ø{b['db']}", color, virtual=True)
            if cage:
                shaft_info(obj, cage["details"][b["id"]])
            obj["layout_id"] = b["id"]
            obj["Arranque_virtual"] = True
            obj["Desarrollo_por_lado_mm"] = b["ld"]
            if "requiredLdMM" in b:
                obj["Desarrollo_requerido_mm"] = b["requiredLdMM"]
                obj["cb_mm"] = b["cbMM"]
            obj["DC_arranques"] = row["steelDC"]
            obj["Caso"] = row["steelCase"]
            obj["Estado"] = "Comprobar continuidad en el fuste y confinamiento"
    if cage:
        amber = material("Cercos de transición", (1.0, 0.52, 0.05))
        lime = material("Cercos de fuste", (0.25, 0.86, 0.32))
        blue = material("Traba de fuste", (0.07, 0.31, 1.0))
        pink = material("Retorno de 135°", (1, 0.12, 0.48))
        for row in cage["rows"]:
            ids = [v["id"] for v in cage["bars"] if v["owner"] == row["name"] and "hooks" in v]
            loose = [
                uid
                for uid in row["ids"]
                if (d := cage["details"].get(uid))
                and d["lateralGapMM"] > 1e-6
                and "tiePlayMM" not in d
                and not d.get("returnSeat")
            ]
            if loose:
                stage(dict(row, name="Sin traba · " + row["name"]), loose)
            if ids:
                stage(dict(row, name="Trabas y cierres · " + row["name"]), ids)
        for row in cage["supports"]:
            stage(dict(row, name="Nudo · " + row["name"]))
        for row in cage["rows"]:
            stage(dict(row, name="Fuste · " + row["name"]))
            kit.collection("Confinamiento de ensayo · " + row["name"])
            for b in cage["bars"]:
                if b["owner"] != row["name"]:
                    continue
                node = b["zone"] == "NODE"
                tie = b["zone"] == "INTERIOR"
                mat = blue if tie else pink if "hooks" in b else amber if node else lime
                ob = sweep(kit, b, f"{row['name']} · {b['id']} Ø{b['db']}", mat, virtual=True)
                ob["layout_id"] = b["id"]
                if tie:
                    ob["Traba_virtual"] = True
                else:
                    ob["Cerco_virtual"] = True
                ob["Apoyo"] = row["name"]
                ob["Zona"] = (
                    "Transición" if node else ("Apoyo radial" if b["zone"] == "RESTRAINT" else "Fuste")
                )
                ob["Diámetro_mm"] = b["db"]
                ob["Paso_máximo_mm"] = row["bridgeMM"] if node else row["pitchMM"]
                if tie:
                    ob["Zona"] = "Traba interior"
                    ob["Alcance"] = "Sujeción geométrica sin aporte resistente"
                elif b["zone"] == "RESTRAINT":
                    ob["Alcance"] = "Apoyo de la corona sin aporte resistente"
                else:
                    ob["DC_cerco"] = row["bridgeDC"] if node else row["shaftDC"]
                ob["DC_nudo"] = row["faceDC"]
                if h := b.get("hooks"):
                    ob["Cierre"] = "Dos ganchos de ensayo. Verificar tolerancias y respuesta cíclica."
                    ob["Retorno_grados"] = h["angleDeg"]
                    ob["Cola_mm"] = h["tailMM"]
                    ob["Diámetro_interior_mm"] = h["insideMM"]
                    ob["Barras_abrazadas"] = ", ".join(b["wraps"])
                    ob["Holgura_mm"] = b["playMM"]
                else:
                    ob["Cierre"] = "Anillo cerrado idealizado. Calificar unión y confinamiento sísmico."
    scene["layout_path"] = json.dumps(dict(summary=path["summary"], stages=stages), ensure_ascii=False)
    scene["layout_stage"] = 0
    scene["Estado"] = "Trayectoria de ensayo sin acreditar · cantidades del modelo original"
