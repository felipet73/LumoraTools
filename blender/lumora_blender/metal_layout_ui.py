"""Explicit geometry study kept separate from the automated steel search."""

import json
from pathlib import Path
import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Vector
from . import (
    metal_layout as solver,
    metal_layout_proof as proof,
    metal_node_cage as cages,
    metal_space_ui as ui,
    metal_layout_scene,
    metal_layout_breakout as breakout,
    metal_layout_search as search,
)
from .frame_geometry import identity
from .frame_exchange import encode
from .link import LinkError

KEY = "_lumora_support_layout"
VIEW = "lumora_layout_view"
TRIALS = "_lumora_layout_proposals"


def inputs(scene, new=False):
    saved = json.loads(scene[KEY]) if KEY in scene and not new else {}
    if saved:
        names = saved["names"]
    elif not new and ui.KEY in scene:
        names = json.loads(scene[ui.KEY])["names"]
    else:
        names = sorted(o.name for o in bpy.context.selected_objects)
    bars, o = ui.read(scene, names)
    layout = saved["layout"] if saved else solver.template(bars, o)
    if proof.KEY in scene:
        o["layoutProof"] = proof.read(scene[proof.KEY])
        o["layoutPid"] = saved.get("projectId")
        # Bind the test to the saved project before exploring alternatives.
        # Alternative geometry is checked again against the tested jacket.
        if saved and "jackets" in o["layoutProof"]:
            try:
                doc = proof.validate(o["layoutProof"], layout, solver.reference(bars), o, o["layoutPid"])
                o["jacketStudy"] = doc["jackets"]
            except (ValueError, KeyError, TypeError, IndexError):
                pass  # proof.run marks a stale dossier. Never transfer test credit.
    revision = identity("layout/5", encode(bars), encode(o), encode(saved), encode(layout))
    return names, bars, o, layout, revision, saved


def store(scene, names, layout, pid, project, result=None):
    record = dict(names=names, layout=layout, projectId=pid, project=project)
    if result:
        record.update(
            metrics=result["metrics"],
            seismic=result.get("seismic"),
            warnings=result["warnings"],
            source=result["source"],
            reinforcement=result["steel"]["summary"],
            nodes=cages.stats(result),
            closures=result["steel"]["route"].get("closures"),
            breakout=result["steel"]["breakout"],
            mass=result["steel"]["mass"],
            transfer={name: v["transfer"] for name, v in result["supports"].items()},
            unresolved=result["steel"]["issues"][:5],
            worst=[v for v in result["steel"]["controls"] if v["ratio"] > 1][:3],
        )
    scene[KEY] = encode(record)
    if TRIALS in scene:
        del scene[TRIALS]


def calculate(bars, o, layout):
    r = solver.calculate(bars, o, layout, reinforce=True)
    r["source"] = identity("steel/layout/7", encode(bars), encode(o), encode(layout))
    return r


def review(scene, msg, project, pid):
    names, bars, o, layout, revision, saved = inputs(scene)
    if (saved.get("projectId") and saved["projectId"] != pid) or (
        saved.get("project") and saved["project"] != project
    ):
        raise LinkError("CYCLE_PROJECT")
    op = msg["operation"]
    if op == "layoutRead":
        return dict(
            revision=revision,
            layout=layout,
            ref=solver.reference(bars),
            pileD=layout.get("pileDiameter", o["pileD"]),
            canOptimize=True,
            canBreakout=True,
            canNodeCages=True,
            canClosures=True,
            canCoordinate=True,
            canEdgeDesign=True,
            canDirect=True,
            canShaft=True,
            canAngles=True,
            canJoint=True,
            canSurface=True,
            canEmbedded=True,
            canCapFrame=True,
            canPileTie=True,
            canJacketFit=True,
            canContactMesh=True,
            canRibPlan=True,
            transferLimit=(
                min(12, int(o["maxAnchors"]) // 2 * 2) if o["anchorMode"] in ("AUTO", "KEY") else 0
            ),
            project=project,
            saved=bool(saved),
            bound=bool(saved.get("projectId")),
        )
    if revision != msg.get("revision"):
        raise LinkError("LAYOUT_STALE")
    if op == "layoutCloud":
        if not saved or msg.get("geometry") != proof.signature(layout, solver.reference(bars), o):
            raise LinkError("LAYOUT_STALE")
        try:
            base = o.get("layoutProof") or proof.template(layout, solver.reference(bars), o, pid)
            proof.validate(base, layout, solver.reference(bars), o, pid)
            doc = proof.cloud.merge(base, msg["records"], pid)
            raw = encode(doc)
            proof.validate(proof.read(raw), layout, solver.reference(bars), o, pid)
            token = identity("cap/cloud/1", revision, raw)
            if msg.get("confirm") is True:
                if msg.get("token") != token:
                    raise LinkError("LAYOUT_STALE")
                attach(scene, raw, pid)
                return dict(revision=inputs(scene)[4])
            result = calculate(bars, dict(o, layoutProof=doc, layoutPid=pid), layout)
            info = result["seismic"]["proof"]
            if not info["attached"]:
                raise ValueError("El expediente no corresponde a esta geometría.")
            return dict(token=token, preview=info)
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            return dict(issue=str(exc)[:240])
    if op == "layoutProof":
        if not saved or msg.get("confirm") is not True:
            raise LinkError("LAYOUT_STALE")
        try:
            attach(scene, msg["document"], pid)
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            return dict(issue=str(exc)[:240])
        return dict(revision=inputs(scene)[4])
    layout = msg["layout"]
    if op == "layoutSave" and isinstance(layout, dict) and "edgeDesign" in layout:
        return dict(issue="La propuesta de borde requiere revisión. Solo se permite la inspección.")
    try:
        result = calculate(bars, o, layout)
    except ValueError as exc:
        return dict(issue=str(exc)[:240])
    if op == "layoutStudy":
        # Physical centrelines remain in Blender and the local export.
        steel = result["steel"]
        del steel["bars"]
        if "direct" in result:
            result["direct"] = result["direct"]["summary"]
        steel["conflicts"] = steel["conflicts"][:50]
        if "seismic" in result:
            result["proofTemplate"] = proof.template(layout, result["ref"], o, pid)
        return dict(result=result)
    if result["source"] != msg.get("source"):
        raise LinkError("LAYOUT_STALE")
    if op == "layoutOptimize":
        return dict(
            search=search.optimize(
                bars,
                o,
                layout,
                result,
                steps=msg.get("steps", []),
                hardware=msg.get("hardware", False),
                routes=msg.get("routes", False),
                fit=msg.get("fit", False),
                nodes=msg.get("nodes", False),
                closures=msg.get("closures", False),
                coordination=msg.get("coordination", False),
                edges=msg.get("edges", False),
                direct=msg.get("direct", False),
                deviated=msg.get("deviated", False),
                collectors=msg.get("collectors", False),
                tuning=msg.get("tuning", False),
                pathway=msg.get("pathway", False),
                order=msg.get("order"),
            )
        )
    if op in ("layoutView", "layoutRebar"):
        preview(bpy.context, result, op == "layoutRebar")
    elif op == "layoutSave" and msg.get("confirm") is True:
        store(scene, names, layout, pid, project, result)
        revision = inputs(scene)[4]
    else:
        raise LinkError("LAYOUT_STALE")
    return dict(revision=revision)


def preview(ctx, r, reinforced=False):
    from .metal_panel import camera
    from .metal_scene import Kit, material

    source = ctx.scene
    s = bpy.data.scenes.new("Lumora · Encepado y pedestales")
    try:
        s.unit_settings.system = "METRIC"
        s.lumora_struct_view = "STEEL"
        s["lumora_space_view"] = r["source"][:12]
        s[VIEW] = True
        s["Estado"] = "Estudio de fuerzas. Requiere revisión y detallado."
        kit = Kit(s, (0, 0, 0))
        red = material("Compresión", (0.95, 0.2, 0.08))
        blue = material("Tracción", (0.02, 0.62, 0.88))

        def field(origin, g):
            pts = [Vector(p) + Vector(origin) for p in g["nodes"]]
            for e in g["bars"]:
                n = e["kN"]
                obj = kit.rod(
                    "Biela" if n < 0 else "Tirante",
                    pts[e["i"]],
                    pts[e["j"]],
                    0.003 + 0.009 * (abs(n) / max(g["compressionKN"], g["tensionKN"])) ** 0.5,
                    red if n < 0 else blue,
                    8,
                    "IfcVirtualElement",
                    0,
                )
                obj["lumora_stm"] = True
                obj["Axial_kN"] = n
                obj["Caso"] = g["case"]

        def box(name, x, y, z, a, b, c, mat, kind="IfcPlate"):
            return kit.box(name, Vector((x, y, z)) * 0.001, Vector((a, b, c)) * 0.001, mat, kind)

        g = r["layout"]
        cx, cy, w, l, h = g["cap"]
        kit.collection("Encepado · " + r["graph"]["case"])
        cap_obj = box("Encepado", cx, cy, -h / 2, w, l, h, kit.concrete, "IfcFooting")
        cap_obj["lumora_cover"] = True
        cap_obj["layout_id"] = "MF-CAP"
        if direct := r.get("direct"):
            metal_layout_scene.direct_field(kit, direct.get("collectors", direct), red, blue)
            s["Caso_de_transferencia"] = direct["summary"]["case"]
            s["Estado"] = "Transferencia preliminar · tirantes virtuales sin acreditar"
        else:
            field(Vector((cx, cy, -h)) * 0.001, r["graph"])
        audit = r.get("seismic")
        if audit and not reinforced and not direct:
            metal_layout_scene.faces(kit, r)
            s["Caso_de_transferencia"] = r["graph"]["case"]
            s["Estado"] = "Prediseño sísmico. Los perímetros muestran sus propias envolventes."
            safe = material("Contorno de control", (0.04, 0.85, 0.48))
            warn = material("Exceso de punzonamiento", (1, 0.04, 0.02))
            kit.collection("Punzonamiento · envolventes")
            contours = list(audit["punching"].items()) + [
                (f"Pilote {i + 1}", row) for i, row in enumerate(audit["pileHeads"]) if row
            ]
            for label, row in contours:
                for a, b in row["segmentsMM"]:
                    obj = kit.rod(
                        "Punzonamiento · " + label,
                        Vector((cx + a[0], cy + a[1], -h / 2)) * 0.001,
                        Vector((cx + b[0], cy + b[1], -h / 2)) * 0.001,
                        0.024,
                        warn if row["ratio"] > 1 else safe,
                        10,
                        "IfcVirtualElement",
                        0,
                    )
                    obj["lumora_stm"] = True
                    obj["DC_punzonamiento"] = row["ratio"]
                    obj["Caso"] = row["case"]
                    obj["Perímetro_mm"] = row["lengthMM"]
            kit.collection("Reacciones · " + r["graph"]["case"])
        for i, (x, y) in enumerate(g["piles"]):
            p = Vector((x, y, -h)) * 0.001
            shaft = direct.get("pathway", {}).get("shaft") if direct and reinforced else None
            depth = (
                shaft["rows"][i]["modelMM"] + max(75, r["assumptions"]["coverMM"]) if shaft else r["pileD"]
            )
            obj = kit.rod(
                f"Cabeza de pilote {i + 1}",
                p,
                p - Vector((0, 0, depth * 0.001)),
                r["pileD"] * 0.0005,
                kit.concrete,
                32,
                "IfcPile",
            )
            obj["layout_id"] = f"MF-PILE-{i + 1}"
            if shaft:
                obj["Longitud_definida_modelo"] = shaft["rows"][i]["known"]
                obj["Alcance"] = (
                    "Geometría de ensayo de la zona de cabeza"
                    if not shaft["rows"][i]["known"]
                    else "Longitud del modelo"
                )
            if reinforced:
                obj["lumora_cover"] = True
            for key, val in r["piles"][i].items():
                obj[key] = val["value"]
            if audit and audit["cases"]:
                obj["Caso"] = audit["case"]
                info = audit["proof"]
                pile = info["piles"][i]
                soil = info["geotech"]["design"]["piles"][i]
                obj["Área_nodal_requerida_mm2"] = pile["node"]["requiredMM2"]
                nodal_properties(obj, pile["node"])
                obj["Estado_arranque"] = " · ".join(pile["issues"]) or "Comprobar detalle"
                obj["Tracción_de_diseño_kN"] = soil["peakKN"]
                if soil["ratio"] is not None:
                    obj["DC_tracción_geotécnica"] = soil["ratio"]
                obj["Reacción_XYZ_kN"] = audit["reactionsKN"][i]
                obj["Encepado_kN"] = audit["capPileKN"][i]
                for k, (name, row) in enumerate(audit["supports"].items(), 1):
                    obj[f"Apoyo_{k}"] = name
                    obj[f"Cabezas_{k}_kN"] = row["headPileKN"][i]
                    obj[f"Junta_{k}_kN"] = row["jointPileKN"][i]
                starter = audit["starters"].get(f"Pilote {i + 1}")
                if starter:
                    obj["DC_acero_arranques"] = starter["ratio"]
        inserts = {
            (v["owner"], v["index"]): v
            for v in r.get("direct", {}).get("pathway", {}).get("embedded", {}).get("inserts", [])
        }
        H = g["depth"]
        t = g["thickness"]
        grout = r["grout"]
        for name, row in g["supports"].items():
            kit.collection("Apoyo · " + name)
            x, y = r["ref"][name]["xy"]
            dx, dy = row["offset"]
            loc = r["supports"][name]
            ob = box("Pedestal · " + name, x + dx, y + dy, H / 2, *row["size"], H, kit.concrete, "IfcColumn")
            ob["lumora_cover"] = True
            ob["Apoyo"] = name
            ob["layout_id"] = "MF-PED-" + name
            ob["Tracción_MPa"] = loc["tensionMPa"]["value"]
            transfer = loc["transfer"]
            ob["Caso_interacción"] = transfer["case"]
            ob["DC_tracción"] = transfer["tensionRatio"]
            ob["DC_cortante"] = transfer["edgeRatio"]
            ob["DC_mínimo_borde_sin_refuerzo"] = transfer["edgeFloor"]["ratio"]
            plate = box("Placa · " + name, x, y, H + grout + t / 2, *row["plate"], t, kit.dark)
            plate["layout_id"] = "PL-" + name
            for i, (u, v, a, b, k) in enumerate(row["keys"]):
                if insert := inserts.get((name, i + 1)):
                    metal_layout_scene.insert_detail(kit, insert)
                    continue
                ob = box(
                    f"Llave {i + 1} · " + name,
                    x + u,
                    y + v,
                    H + (grout - k) / 2,
                    a,
                    b,
                    k + grout,
                    kit.satin,
                )
                ob["layout_id"] = f"{name} · cajeado {i + 1}"
                for key, val in loc["keys"][i].items():
                    ob[key] = val["value"]
            for i, (u, v) in enumerate(row["anchors"]):
                p = Vector((x + u, y + v, H)) * 0.001
                ob = kit.rod(
                    f"Anclaje {i + 1} · " + name,
                    p - Vector((0, 0, breakout.depth(g) * 0.001)),
                    p + Vector((0, 0, (t + grout + g["diameter"]) * 0.001)),
                    g["diameter"] * 0.0005,
                    kit.line,
                )
                ob["Tracción_kN"] = loc["anchors"][i]["tensionKN"]["value"]
                ob["layout_id"] = f"{name} · perno {i + 1}"
                if audit:
                    report = audit["proof"]["supports"][name]
                    face = report["nodes"][i]
                    ob["Área_nodal_requerida_mm2"] = face["requiredMM2"]
                    ob["Diámetro_zona_propuesta_mm"] = face["proposedMM"]
                    nodal_properties(ob, face)
                    ob["Caso_nodal"] = face["case"]
                    ob["Ensayo_cíclico"] = (
                        " · ".join(report["cycle"]["issues"]) or "Dentro del ensayo declarado"
                    )
                    if face["ratio"] is not None:
                        ob["DC_nudo"] = face["ratio"]
                    if not reinforced:
                        ring = material("Zona nodal por verificar", (1, 0.55, 0.05))
                        center = p - Vector((0, 0, breakout.depth(g) * 0.001))
                        disc = kit.rod(
                            "Zona nodal propuesta · " + ob["layout_id"],
                            center - Vector((0, 0, 0.008)),
                            center + Vector((0, 0, 0.008)),
                            face["proposedMM"] * 0.0005,
                            red if face["outside"] or (face["computed"]["ratio"] or 0) > 1 else ring,
                            24,
                            "IfcVirtualElement",
                            0,
                        )
                        nodal_properties(disc, face)
                        disc["lumora_stm"] = True
                        disc["Área_requerida_mm2"] = face["requiredMM2"]
                        disc["Supera_reparto_uniforme"] = face["symmetricExcess"]
                        disc["Caso"] = face["case"]
                if reinforced:
                    q = p - Vector((0, 0, breakout.depth(g) * 0.001))
                    head = kit.rod(
                        f"Cabeza {i + 1} · " + name,
                        q - Vector((0, 0, g["diameter"] * 0.001)),
                        q,
                        breakout.head(g) * 0.0005,
                        kit.line,
                        16,
                    )
                    head["layout_id"] = ob["layout_id"]
                    head["Diámetro_cabeza_mm"] = breakout.head(g)
                    head["Penetración_encepado_mm"] = g.get("breakout", {}).get("penetration", 0)
                    if name in r["steel"]["breakout"]:
                        row_detail = r["steel"]["breakout"][name]
                        head["DC_extracción"] = row_detail["head"]
                        head["DC_horquillas_apoyo"] = row_detail["pin"]
                        head["DC_junta"] = row_detail["joint"]
                        if name in r["steel"]["route"].get("edge", {}):
                            detail = r["steel"]["supports"][name]["nodeCage"]["pins"][i]
                            head["DC_acero_horquillas"] = detail["steelDC"]
                            head["DC_desarrollo"] = detail["geometryDC"]
                            head["Caso_horquillas"] = detail["case"]
                            head["Revisión"] = (
                                "Verificar apertura de fisura, ciclos y continuidad hasta pilotes"
                            )
            # A local maximum would mix different load cases in this view.
            if not audit:
                field((x * 0.001, y * 0.001, 0), loc["graph"])
        c = Vector((cx, cy, -h / 2)) * 0.001
        cam = kit.camera("01 · Reparto de fuerzas", c + Vector((1, -1, 0.96)) * max(w, l) * 0.00145, c, 43)
        cam.data.clip_end = max(1000.0, max(w, l) * 0.01)
        if reinforced:
            metal_layout_scene.build(kit, r)
            if direct and "collectors" in direct:
                metal_layout_scene.secondary(kit, direct["collectors"])
            if direct and "pathway" in direct:
                metal_layout_scene.reinforced_path(kit, direct["pathway"])
            if direct and "bent" in direct:
                metal_layout_scene.deviations(kit, direct["bent"], r["assumptions"]["fcMPa"])
        ctx.window.scene = s
        camera(ctx, 1)
        s.lumora_space.showSTM = not reinforced
        s.lumora_space.exposeCage = True
        for area in ctx.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.shading.color_type = "MATERIAL"
    except Exception:
        ctx.window.scene = source
        bpy.data.scenes.remove(s)
        raise


class LUMORA_OT_layout(bpy.types.Operator):
    bl_idname = "lumora.support_layout"
    bl_label = "Geometría de cimentación"
    bl_description = "Define la disposición del pedestal, llaves, anclajes y pilotes del apoyo"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(
        items=[
            (x, x, "")
            for x in (
                "NEW",
                "NODES",
                "HOOKS",
                "JOINT",
                "EDGE",
                "DIRECT",
                "DEVIATE",
                "COLLECT",
                "TUNE",
                "PATH",
                "FACES",
                "STUDY",
                "VIEW",
                "REBAR",
                "OPTIMIZE",
                "FIT",
                "COMPARE",
                "ACCEPT",
            )
        ]
    )
    hardware: bpy.props.BoolProperty(
        name="Incluir rediseño de pedestales, placas, llaves y pernos", default=False
    )
    routes: bpy.props.BoolProperty(name="Comparar refuerzo de rotura y anclaje al encepado")
    candidate: bpy.props.IntProperty(default=0, min=0, max=3)

    def invoke(self, ctx, event):
        if self.action == "OPTIMIZE":
            return ctx.window_manager.invoke_props_dialog(self, width=430)
        if self.action == "ACCEPT" or self.action == "NEW" and KEY in ctx.scene:
            return ctx.window_manager.invoke_confirm(self, event)
        return self.execute(ctx)

    def draw(self, ctx):
        if self.action == "OPTIMIZE":
            self.layout.prop(self, "hardware")
            self.layout.label(text="Búsqueda local. Para usar IA abre Fichas y ensayos en Lumora.")
            if self.hardware:
                self.layout.prop(self, "routes")
                self.layout.label(text="Compara filas, perímetro y horquillas opuestas.")
                self.layout.label(text="El acero total incluye placas, llaves, pernos y armado.")
            self.layout.label(text="Las propuestas requieren una nueva revisión geotécnica.")

    def execute(self, ctx):
        scene = ctx.scene
        try:
            if ctx.mode != "OBJECT" or scene.get("lumora_space_view"):
                raise ValueError("Trabaja en modo Objeto en la escena de origen")
            names, bars, o, l, revision, saved = inputs(scene, self.action == "NEW")
            if self.action in (
                "OPTIMIZE",
                "FIT",
                "NODES",
                "HOOKS",
                "JOINT",
                "EDGE",
                "DIRECT",
                "DEVIATE",
                "COLLECT",
                "TUNE",
                "PATH",
            ):
                r = calculate(bars, o, l)
                batch = search.optimize(
                    bars,
                    o,
                    l,
                    r,
                    hardware=self.hardware,
                    routes=self.hardware and self.routes,
                    fit=self.action == "FIT",
                    nodes=self.action
                    in ("NODES", "HOOKS", "JOINT", "EDGE", "DIRECT", "DEVIATE", "COLLECT", "TUNE", "PATH"),
                    closures=self.action
                    in ("HOOKS", "JOINT", "EDGE", "DIRECT", "DEVIATE", "COLLECT", "TUNE", "PATH"),
                    coordination=self.action
                    in ("JOINT", "EDGE", "DIRECT", "DEVIATE", "COLLECT", "TUNE", "PATH"),
                    edges=self.action in ("EDGE", "DIRECT", "DEVIATE", "COLLECT", "TUNE", "PATH"),
                    direct=self.action in ("DIRECT", "DEVIATE", "COLLECT", "TUNE", "PATH"),
                    deviated=self.action == "DEVIATE",
                    collectors=self.action in ("COLLECT", "TUNE", "PATH"),
                    tuning=self.action in ("TUNE", "PATH"),
                    pathway=self.action == "PATH",
                )
                store(scene, names, l, saved.get("projectId"), saved.get("project", ""), r)
                batch["revision"] = inputs(scene)[4]
                scene[TRIALS] = encode(batch)
                return {"FINISHED"}
            if self.action in ("COMPARE", "FACES", "ACCEPT"):
                batch = json.loads(scene.get(TRIALS, "{}"))
                if batch.get("revision") != revision or self.candidate >= len(batch["options"]):
                    raise ValueError("Cambió el estudio. Recalcula las alternativas.")
                if self.action == "ACCEPT" and (
                    batch["options"][self.candidate].get("previewOnly")
                    or "edgeDesign" in batch["options"][self.candidate]["layout"]
                ):
                    raise ValueError(
                        "Alternativa solo para inspección. Hay interferencias o controles de detalle excedidos."
                    )
                l = batch["options"][self.candidate]["layout"]
                r = calculate(bars, o, l)
                if self.action in ("COMPARE", "FACES"):
                    preview(ctx, r, self.action == "COMPARE")
                else:
                    store(scene, names, l, saved.get("projectId"), saved.get("project", ""), r)
                return {"FINISHED"}
            if self.action == "NEW":
                store(scene, names, l, None, "")
            else:
                r = calculate(bars, o, l)
                if self.action in ("VIEW", "REBAR"):
                    preview(ctx, r, self.action == "REBAR")
                else:
                    store(scene, names, l, saved.get("projectId"), saved.get("project", ""), r)
            return {"FINISHED"}
        except ui.ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def list_text(values):
    return " / ".join(" ".join(str(v) for v in row) for row in values)


def parse(text):
    return [[float(v) for v in row.split()] for row in text.split("/")]


class LUMORA_OT_layout_edit(bpy.types.Operator):
    bl_idname = "lumora.edit_support_layout"
    bl_label = "Editar geometría en milímetros"
    bl_description = "Edita las dimensiones y posiciones del apoyo en mm antes de volver a comprobar interferencias"
    bl_options = {"UNDO"}
    support: bpy.props.StringProperty()
    size: bpy.props.FloatVectorProperty(size=2, name="Pedestal X, Y")
    offset: bpy.props.FloatVectorProperty(size=2, name="Desfase X, Y")
    plate: bpy.props.FloatVectorProperty(size=2, name="Placa X, Y")
    anchors: bpy.props.StringProperty(name="Anclajes")
    keys: bpy.props.StringProperty(name="Llaves")
    cap: bpy.props.StringProperty(name="Encepado")
    piles: bpy.props.StringProperty(name="Pilotes")
    depth: bpy.props.FloatProperty(name="Altura de pedestal")
    thickness: bpy.props.FloatProperty(name="Espesor de placa")
    diameter: bpy.props.FloatProperty(name="Diámetro del anclaje")
    area: bpy.props.FloatProperty(name="Área de rosca (mm²)")
    embed: bpy.props.FloatProperty(name="Anclaje efectivo")
    path: bpy.props.EnumProperty(
        name="Refuerzo de rotura",
        items=[
            ("OFF", "Sin alternativa", ""),
            ("CAGE", "Jaula en pedestal", ""),
            ("CAP", "Directa al encepado", ""),
        ],
    )
    head: bpy.props.FloatProperty(name="Diámetro de cabeza (mm)")
    penetration: bpy.props.FloatProperty(name="Penetración en encepado (mm)")
    pairedPins: bpy.props.BoolProperty(name="Horquillas opuestas y cercos dimensionados")

    def invoke(self, ctx, event):
        g = json.loads(ctx.scene[KEY])["layout"]
        if self.support:
            a = g["supports"][self.support]
            self.size, self.offset, self.plate = a["size"], a["offset"], a["plate"]
            self.anchors, self.keys = list_text(a["anchors"]), list_text(a["keys"])
        else:
            self.cap, self.piles = list_text([g["cap"]]), list_text(g["piles"])
            self.path = g.get("breakout", {}).get("mode", "OFF")
            self.head = breakout.head(g)
            self.penetration = g.get("breakout", {}).get("penetration") or 0.21 * g["cap"][4]
            self.pairedPins = g.get("pairedPins", False)
            for k in ("depth", "thickness", "diameter", "area", "embed"):
                setattr(self, k, g[k])
        return ctx.window_manager.invoke_props_dialog(self, width=500)

    def draw(self, ctx):
        col = self.layout.column()
        col.label(text="Separa números con espacios y filas con /")
        if self.support:
            col.label(text=self.support + " · Origen en el eje de la columna")
            for k in ("size", "offset", "plate"):
                col.prop(self, k)
            col.label(text="Anclaje X Y   ·   Llave X Y ancho fondo altura")
            col.prop(self, "anchors")
            col.prop(self, "keys")
        else:
            col.label(text="Centro de la planta · Encepado X Y ancho fondo espesor")
            col.prop(self, "cap")
            col.label(text="Pilotes X Y")
            col.prop(self, "path")
            if self.path == "OFF":
                col.prop(self, "pairedPins")
            else:
                col.prop(self, "head")
                if self.path == "CAP":
                    col.prop(self, "penetration")
                    col.label(text="El anclaje efectivo del pedestal se usa solo como referencia.")
                col.label(text="Incluye horquillas opuestas y cercos de transferencia.")
            for k in ("piles", "depth", "thickness", "diameter", "area", "embed"):
                col.prop(self, k)

    def execute(self, ctx):
        try:
            names, bars, o, g, _, saved = inputs(ctx.scene)
            if self.support:
                g["supports"][self.support] = dict(
                    size=list(self.size),
                    offset=list(self.offset),
                    plate=list(self.plate),
                    anchors=parse(self.anchors),
                    keys=parse(self.keys),
                )
            else:
                g["cap"] = [float(v) for v in self.cap.split()]
                g["piles"] = parse(self.piles)
                g["pairedPins"] = self.pairedPins or self.path != "OFF"
                g.pop("breakout", None)
                if self.path != "OFF":
                    g["breakout"] = dict(
                        mode=self.path,
                        head=self.head,
                        penetration=self.penetration if self.path == "CAP" else 0,
                    )
                for k in ("depth", "thickness", "diameter", "area", "embed"):
                    g[k] = getattr(self, k)
            solver.validate(g, solver.reference(bars), o)
            store(ctx.scene, names, g, saved.get("projectId"), saved.get("project", ""))
            return {"FINISHED"}
        except ui.ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def nodal_properties(obj, node):
    a = node["computed"]
    obj["Área_efectiva_estimada_mm2"] = a["areaMM2"]
    obj["Área_requerida_mismo_caso_mm2"] = a["requiredMM2"]
    obj["Caso_sección_normal"] = a["case"]
    if trial := node.get("trial"):
        obj["Área_propuesta_estimada_mm2"] = trial["areaMM2"]
        if trial["ratio"] is not None:
            obj["DC_zona_propuesta"] = trial["ratio"]
    if a["ratio"] is not None:
        obj["DC_sección_preliminar"] = a["ratio"]


def attach(scene, raw, pid=None):
    names, bars, o, g, _, saved = inputs(scene)
    project = o["cycleProject"].strip()
    pid = pid or saved.get("projectId")
    if (
        not saved
        or saved.get("project") not in (None, "", project)
        or saved.get("projectId") not in (None, pid)
    ):
        raise ValueError("Verifica el estudio guardado y su proyecto.")
    doc = proof.validate(proof.read(raw), g, solver.reference(bars), o, pid)
    if pid and doc["projectId"] is None:
        doc["projectId"] = pid
    result = calculate(bars, dict(o, layoutProof=doc, layoutPid=pid), g)
    if not result["seismic"]["proof"]["attached"]:
        raise ValueError("El expediente no se pudo verificar.")
    previous = scene.get(proof.KEY)
    scene[proof.KEY] = encode(doc)
    try:
        store(scene, names, g, pid, project, result)
    except Exception:
        if previous is None:
            del scene[proof.KEY]
        else:
            scene[proof.KEY] = previous
        raise


class LUMORA_OT_cap_proof(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.import_cap_proof"
    bl_label = "Importar y recalcular expediente"
    bl_description = "Carga un expediente de cimentación y vuelve a calcular el caso con sus datos"
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            path = Path(self.filepath)
            if path.stat().st_size > proof.MAX_BYTES:
                raise ValueError("El expediente supera 2 MB.")
            attach(ctx.scene, path.read_text(encoding="utf-8-sig"))
            self.report({"INFO"}, "Expediente recalculado. Revisa pendientes y guarda el archivo Blender.")
            return {"FINISHED"}
        except ui.ERRORS + (OSError, KeyError, TypeError, IndexError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_layout_export(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.export_support_layout"
    bl_label = "Recalcular y exportar estudio"
    bl_description = "Recalcula la disposición del apoyo y guarda el estudio para revisión"
    blank: bpy.props.BoolProperty(default=False, options={"HIDDEN"})
    dossier: bpy.props.BoolProperty(default=False, options={"HIDDEN"})
    filename_ext = ".json"

    def execute(self, ctx):
        try:
            _, bars, o, g, _, saved = inputs(ctx.scene)
            if self.dossier:
                if not o.get("layoutProof"):
                    raise ValueError("La escena no tiene expediente.")
                data = proof.validate(o["layoutProof"], g, solver.reference(bars), o, saved.get("projectId"))
            elif self.blank:
                data = proof.template(g, solver.reference(bars), o, saved.get("projectId"))
            else:
                data = calculate(bars, o, g)
            Path(self.filepath).write_text(
                json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf8"
            )
            return {"FINISHED"}
        except ui.ERRORS + (OSError,) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


def draw(box, ctx):
    from .structural_panel import _line

    scene = ctx.scene
    col = box.box()
    col.label(text="Cimentación por coordenadas")
    col.operator("lumora.support_layout", text="Preparar desde selección", icon="ADD").action = "NEW"
    if KEY not in scene:
        return
    record = json.loads(scene[KEY])
    col.operator("lumora.edit_support_layout", text="Encepado, pilotes y datos comunes", icon="PREFERENCES")
    for name in record["layout"]["supports"]:
        col.operator("lumora.edit_support_layout", text=name, icon="EDIT").support = name
    row = col.row(align=True)
    row.operator("lumora.support_layout", text="Calcular").action = "STUDY"
    row.operator("lumora.support_layout", text="Vista 3D").action = "VIEW"
    col.operator("lumora.support_layout", text="Generar armado 3D", icon="MOD_WIREFRAME").action = "REBAR"
    col.operator("lumora.export_support_layout", text="Estudio JSON", icon="EXPORT")
    _line(col, "Estudio independiente. Requiere revisión técnica.")
    col.operator(
        "lumora.support_layout", text="Optimizar pilotes y armado", icon="MOD_BUILD"
    ).action = "OPTIMIZE"
    if record["layout"].get("breakout", {}).get("mode") == "CAP":
        col.operator(
            "lumora.support_layout", text="Comparar encepados por punzonamiento", icon="MOD_ARRAY"
        ).action = "FIT"
        row = col.row(align=True)
        col.operator(
            "lumora.support_layout",
            text="Diseñar confinamiento y refuerzo de rotura",
            icon="MOD_WIREFRAME",
        ).action = "NODES"
        col.operator(
            "lumora.support_layout", text="Ganchos, trabas y caras nodales", icon="MOD_CURVE"
        ).action = "HOOKS"
        col.operator(
            "lumora.support_layout", text="Coordinar jaulas y anclajes", icon="MOD_BUILD"
        ).action = "JOINT"
        _line(col, "Ensaya recentrar pedestales y modificar placas y llaves.")
        _line(col, "Con IA · Fichas y ensayos → Coordinar armado con IA")
        col.operator(
            "lumora.support_layout", text="Rediseñar bordes y anclajes", icon="MOD_BUILD"
        ).action = "EDGE"
        _line(col, "Compara el armado centrado. Conserva las referencias de hormigón sin refuerzo.")
        _line(col, "Con IA · Fichas y ensayos → Rediseñar bordes con IA")
        col.operator(
            "lumora.support_layout", text="Transferencia directa a pilotes 3D", icon="MOD_WIREFRAME"
        ).action = "DIRECT"
        col.operator(
            "lumora.support_layout", text="Tirantes desviados y jaulas de pilotes", icon="MOD_CURVE"
        ).action = "DEVIATE"
        box.operator(
            "lumora.support_layout", text="Colectores y tirantes secundarios", icon="NODETREE"
        ).action = "COLLECT"
        box.operator(
            "lumora.support_layout", text="Optimizar colectores, rigidez y armado", icon="MOD_BUILD"
        ).action = "TUNE"
        box.operator(
            "lumora.support_layout", text="Trayectoria reforzada hasta pilotes", icon="MOD_ARRAY"
        ).action = "PATH"
        _line(col, "Con IA · Fichas y ensayos → Diseñar transferencia con IA")
        row.operator("lumora.export_support_layout", text="Plantilla JSON", icon="EXPORT").blank = True
        row.operator("lumora.import_cap_proof", text="Cargar expediente", icon="IMPORT")
        if proof.KEY in scene:
            col.operator(
                "lumora.export_support_layout", text="Exportar expediente con citas", icon="EXPORT"
            ).dossier = True
        _line(col, "IA en Lumora · Fichas y ensayos · Verificar sismo y pilotes.")
    dia = record["layout"].get("pileDiameter")
    if dia is not None:
        _line(col, f"Diámetro de estudio Ø{dia:g} mm. Revalidar el suelo y las capacidades.")
    if "metrics" in record:
        try:
            _, bars, o, g, _, _ = inputs(scene)
            if identity("steel/layout/7", encode(bars), encode(o), encode(g)) != record["source"]:
                raise ValueError("Cambió el modelo")
        except ui.ERRORS:
            _line(col, "Estudio desactualizado. Verifica los perfiles y vuelve a calcular.", "ERROR")
            return
        if audit := record.get("seismic"):
            panel = col.box()
            report = audit["proof"]
            nodes = report["nodes"]
            if transfer := report.get("transfer"):
                _line(
                    panel,
                    f"{transfer['nodes']} nudos · {transfer['cases']} casos · residual máx. {transfer['residualKN']:.2e} kN",
                )
                _line(
                    panel,
                    f"Transferencia D/C {transfer['peak']:.3f} · {transfer['pending']} caras sin justificar",
                )
            if c := report.get("computed"):
                _line(panel, f"Sección normal · {c['calculated']} caras · {c['excess']} excesos preliminares")
                _line(panel, f"Reparto variable · {c['trialExcess']} excesos preliminares")
                _line(panel, "LumoraCloud · Fichas y ensayos → Extraer evidencia con IA")
                for src in report.get("sources", []):
                    _line(
                        panel,
                        f"{src['source']['name']} · v{src['source']['version']} · pág. {', '.join(map(str, src['pages']))}",
                    )
                for name, item in report["supports"].items():
                    worst = max(item["nodes"], key=lambda n: n["computed"]["ratio"] or 0)
                    measured = worst["computed"]
                    _line(
                        panel,
                        f"{name} · {worst['kind']} {worst['index']} · {measured['areaMM2']:.0f} mm² estimados",
                    )

            _line(
                panel,
                "Expediente por proyecto · "
                + (
                    "desactualizado" if report["stale"] else "cargado" if report["attached"] else "sin cargar"
                ),
            )
            _line(
                panel,
                f"Nudos · {nodes['pending']} sin área verificada · {nodes['failed']} excesos · {nodes['symmetricExcess']} requieren reparto desigual",
            )
            _line(
                panel,
                f"{report['cyclicPending']} apoyos sin calificación cíclica · {report['developmentPending']} arranques pendientes",
            )
            for n, v in report["supports"].items():
                _line(
                    panel,
                    f"{n} · {v['cycle']['peakKN']:.1f} kN por perno · máximo nodal {max(q['requiredMM2'] for q in v['nodes'] if q['kind'] == 'Anclaje'):.0f} mm²",
                )
                for issue in v["cycle"]["issues"][:2]:
                    _line(panel, issue, "ERROR")
            for issue in report["geotech"]["issues"][:4]:
                _line(panel, issue, "ERROR")
            if report["geotech"]["peak"] is not None:
                _line(panel, f"D/C geotecnia {report['geotech']['peak']:.3f}")
            design = audit["design"]
            _line(panel, f"Sismo · {audit['cases']} casos · {audit['mechanisms']} mecanismos")
            if audit["cases"]:
                _line(panel, f"Trayectoria 3D · {audit['case']}")
            _line(
                panel,
                f"Tracción de cálculo {design['peakKN']:.1f} kN · servicio {audit['service']['peakKN']:.1f} kN",
            )
            _line(
                panel,
                f"Mínimo del grupo por equilibrio {design['minimumKN']:.1f} kN · {design['outside']} casos requieren tracción",
            )
            if audit["peak"] is not None:
                _line(
                    panel,
                    f"Punzonamiento D/C {audit['peak']:.3f} · {audit['punchFailed']} excesos · {audit['unresolved']} pendientes",
                )
            for name, item in audit["punching"].items():
                _line(panel, f"{name} · {item['kind']} · D/C {item['ratio']:.3f} · {item['case']}")
            for i, item in enumerate(audit["pileHeads"], 1):
                starter = audit["starters"].get(f"Pilote {i}")
                if item:
                    _line(panel, f"Pilote {i} · {item['kind']} · D/C {item['ratio']:.3f}")
                if starter:
                    _line(panel, f"Tracción {starter['tensionKN']:.1f} kN · acero D/C {starter['ratio']:.3f}")
            _line(panel, "Por verificar · " + ", ".join(audit["conditions"]), "ERROR")
        if hooks := record.get("closures"):
            _line(
                col,
                f"{hooks['ends']} ganchos · {hooks['ties']} trabas · {hooks['affected']} piezas en conflicto",
            )
        if stats := record.get("nodes"):
            _line(
                col,
                f"Nudos · {stats['legs']}/{stats['expected']} ramas · {stats['reference']} excesos de referencia sin refuerzo",
            )
            for name, t in stats["supports"].items():
                _line(col, f"{name} · núcleo {t['core']} · hendimiento {t['split']} · D/C {t['peak']:.3f}")
            _line(col, f"Cercos de pilote · D/C {stats['pileDC']:.3f}. Revisar anclajes y cierres.", "ERROR")
        steel = record["reinforcement"]
        col.label(text=f"{steel['bars']} barras · {steel['kg']:.1f} kg")
        _line(
            col,
            f"{steel['clashes']} interferencias · {steel['failed']} de {steel['controls']} controles excedidos. Revisión NEC, AISC y ACI pendiente.",
        )
        if "mass" in record:
            _line(col, f"Armado, placas, llaves y pernos · {record['mass']['total']:.0f} kg")
            for host, row in record.get("breakout", {}).items():
                _line(
                    col,
                    f"{host} · D/C de horquillas {row['pin']:.3f} · zona de llaves {row['shear']:.3f} · junta {row['joint']:.3f}",
                )
                _line(col, f"{row['tieLevels']} cercos en el encepado · detalle y cierre por verificar.")
            if record.get("breakout"):
                _line(col, "Referencia sin refuerzo en pedestal · no se sustituye por el prediseño.")
            for host, route in record["transfer"].items():
                _line(
                    col,
                    f"{host} · {route['case']} · D/C de tracción {route['tensionRatio']:.2f} + cortante {route['edgeRatio']:.2f}",
                )
                if "capReference" in route:
                    _line(
                        col,
                        f"Rotura sin refuerzo en el encepado · D/C {route['capReference']['ratio']:.3f} · {route['capReference']['case']}",
                    )
                if route["edgeFloor"]["ratio"] > 1:
                    _line(
                        col,
                        f"D/C de borde ≥ {route['edgeFloor']['ratio']:.2f} sin acreditar refuerzo. Revisar transferencia.",
                        "ERROR",
                    )
        for v in record["worst"]:
            _line(col, f"{v['owner']} · {v['name']} · {v['ratio']:.2f} · {v['case']}", "ERROR")
        for issue in record["unresolved"]:
            _line(col, issue, "ERROR")
        if TRIALS in scene:
            batch = json.loads(scene[TRIALS])
            for reason in batch["reasons"][:3]:
                _line(col, reason, "ERROR")
            _line(col, f"{batch['tried']} alternativas ensayadas · prediseño")
            if batch.get("options") and batch["options"][0]["summary"].get("routing"):
                _line(col, "Referencia con cierres XY. Los pilotes se conservan. Revisar herrajes y apoyos.")
            elif batch.get("options") and batch["options"][0].get("nodeStudy"):
                _line(col, "Se mantienen pilotes y anclajes. Revalida el expediente al cambiar de armado.")
            elif batch["fixed"]:
                _line(col, "Diámetro fijo por datos geotécnicos del proyecto.")
            if not batch["options"]:
                _line(col, "Sin mejora admisible. " + " ".join(batch["reasons"][:1]))
            for i, option in enumerate(batch["options"]):
                card = col.box()
                d = option["summary"]
                _line(
                    card,
                    f"{i + 1} · {option['move']} · Ø{d['pileD']:g} mm · {option['shifted']} desplazados hasta {option['displacement']:.0f} mm",
                )
                exhausted = d.get("nodes", {}).get("exhausted", [])
                dc = "sin reserva" if exhausted else f"{d['peak']:.3f}"
                if exhausted:
                    _line(card, "Sin reserva para hendimiento · " + ", ".join(exhausted), "ERROR")
                if summary := d.get("routing"):
                    _line(
                        card,
                        f"Interferencias {summary['original']} → {d['clashes']} · {summary['anchors']} pernos desplazados",
                    )
                    _line(
                        card,
                        f"Pedestales centrados · {summary['recentered']} | Placas · {summary['plateChanges']} | Llaves · {summary['keyChanges']}",
                    )
                    _line(
                        card,
                        f"{summary['extra']} trabas extra · {summary['pitchIssues']} intervalos por revisar",
                    )
                    _line(card, f"D/C máxima · {batch['before']['peak']:.3f} → {dc}")
                if edge := d.get("edge"):
                    h = option["layout"]["breakout"]
                    _line(
                        card,
                        f"Cabeza Ø{h['head']:g} mm · penetración {h['penetration']:g} mm · {edge['collars']} cercos de llave",
                    )
                    _line(
                        card,
                        f"D/C de rotura sin refuerzo en encepado · {batch['before']['capPeak']:.3f} → {d['capPeak']:.3f}",
                    )
                    for host, t in edge["rows"].items():
                        _line(
                            card,
                            f"{host} · extracción {t['headDC']:.3f} · horquillas {t['pinDC']:.3f} · borde {t['stemDC']:.3f} · junta {t['jointDC']:.3f}",
                        )
                    _line(
                        card,
                        f"{edge['reference']} excesos sin refuerzo · {edge['pending']} apoyos sin aprobar. Revisar cierres y transferencia.",
                        "ERROR",
                    )
                if dt := d.get("direct"):
                    if ct := dt.get("collectors"):
                        if path := ct.get("pathway"):
                            metal_layout_scene.path_label(card, path)
                        if fit := ct.get("fitStudy"):
                            _line(
                                card,
                                f"{fit['goal']} · {fit['moved']} nudos ajustados · {fit['minDepthMM']:.0f}–{fit['maxDepthMM']:.0f} mm",
                            )
                            _line(
                                card,
                                f"D/C acero {fit['steelDC']:.3f} · {fit['shifted']} trabas reubicadas · {fit['kg']:.1f} kg de secundarios",
                            )
                            _line(
                                card,
                                f"Máxima tracción hacia pilote {fit['maxLegKN']:.1f} kN · 4 hipótesis de rigidez sin validar",
                            )
                            _line(
                                card,
                                "Se mantienen las verificaciones del hormigón y la revisión profesional.",
                            )
                        _line(
                            card,
                            f"{ct['mode']} · {ct['count']} colectores a {ct['depthMM']} mm · D/C {ct['peak']:.3f}",
                        )
                        _line(
                            card,
                            f"{ct['fit']}/{ct['ties']} tirantes secundarios completos · {ct['pairs']} interferencias",
                        )
                        _line(
                            card,
                            f"{ct['angleFailures']} ángulos pendientes · {ct['nodeFailures']} nudos y {ct['strutFailures']} bielas fuera de límite",
                        )
                        _line(
                            card,
                            f"{ct['otherTies']} tracciones adicionales sin detallar · residual {ct['residualKN']:.2e} kN",
                        )
                        _line(
                            card,
                            f"Colector a pilote · tracción máxima por tramo {ct['legKN']:.1f} kN · {ct['strutPending']} bielas por verificar",
                        )
                        for name, v in ct["rows"].items():
                            _line(
                                card, f"{name} · {v['mode']} · {v['fit']}/{v['ties']} · {v['tieKN']:.1f} kN"
                            )
                        _line(card, "Sin acreditar. Referencia directa independiente")
                    if bt := dt.get("bent"):
                        _line(
                            card,
                            f"{bt['mode']} · {bt['routed']}/{bt['requested']} paquetes completos · {bt['pairs']} conflictos de ensayo",
                        )
                        _line(
                            card,
                            f"{bt['bars']} barras · {bt['heads']} cabezas mecánicas · {bt['cages']} espirales",
                        )
                        if "enlarged" in bt:
                            _line(
                                card,
                                f"{bt['enlarged']} radios ampliados · {bt['bendPending']} curvas sobre la referencia",
                            )
                        if bt["peakKN"] is not None:
                            _line(
                                card,
                                f"Desvío máximo {bt['peakKN']:.1f} kN por barra. Justificar el retorno de fuerzas.",
                            )
                        _line(
                            card,
                            "Ver armado para inspeccionar. Sin crédito resistente ni validación cíclica.",
                        )
                    _line(
                        card,
                        f"{dt['mode']} · {dt['nodes']} nudos · {dt['cases']} casos + {dt['increments']} pruebas independientes",
                    )
                    _line(
                        card, f"Residual {dt['residualKN']:.2e} kN · {dt['missing']} orígenes sin vía directa"
                    )
                    for host, t in dt["rows"].items():
                        _line(
                            card,
                            f"{host} · {t['anchors']} anclajes · {t['keys']} llaves · pilotes {t['piles']}",
                        )
                        _line(
                            card, f"Máximos por tramo · As {t['tieMM2']:.0f} mm² · Ac {t['strutMM2']:.0f} mm²"
                        )
                    _line(
                        card,
                        f"Revisar {dt['nodeFailures']} secciones y {dt['angleFailures']} nudos por ángulo",
                    )
                    _line(
                        card,
                        f"Bielas · {dt['strutFailures']} excedidas · {dt['strutPending']} sin sección de extremo",
                    )
                    _line(
                        card,
                        f"Ensayo sin instalar · {dt['blocked']}/{dt['tieCount']} tirantes bloqueados · {dt['pairs']} conflictos",
                        "ERROR",
                    )
                if hooks := d.get("closures"):
                    transfer = d["transferFaces"]
                    _line(
                        card,
                        f"{hooks['ends']} ganchos · {hooks['ties']} trabas · {hooks['affected']} piezas en conflicto",
                    )
                    _line(
                        card,
                        f"Revisar · {hooks['geometry']} dobleces · {hooks['wrap']} enganches · {hooks['cover']} recubrimientos",
                    )
                    _line(
                        card,
                        f"{transfer['faces']} caras · D/C {transfer['peak']:.3f} · {transfer['pending']} sin justificar",
                    )
                if stats := d.get("nodes"):
                    split = "sin reserva" if exhausted else f"{stats['splitDC']:.3f}"
                    _line(
                        card,
                        f"Núcleo D/C {stats['coreDC']:.3f} · hendimiento {split} · pilotes {stats['pileDC']:.3f}",
                    )
                    _line(
                        card,
                        f"Horquillas · {stats['legs']}/{stats['expected']} ramas con desarrollo geométrico",
                    )
                    if option["previewOnly"]:
                        _line(card, "Solo inspección. Revisa el detalle y las interferencias.", "ERROR")
                if option.get("fit"):
                    cap = option["layout"]["cap"]
                    _line(
                        card,
                        f"{cap[2]:g} × {cap[3]:g} mm · {d['volume']:.1f} m³ · {d['punchFailed']} excesos de punzonamiento · {d['liftKN']:.1f} kN",
                    )
                    if option.get("previewOnly"):
                        _line(card, "Solo inspección · revisar geometría y controles.", "ERROR")
                if option.get("route"):
                    path = option["layout"]["breakout"]
                    _line(
                        card,
                        f"{option['route']} · cabeza Ø{path['head']:g} mm · penetración {path['penetration']:g} mm",
                    )
                    _line(
                        card,
                        f"Detalle D/C {d['detailPeak']:.3f} · {d['detailFailed']} excesos · hormigón sin refuerzo como referencia",
                    )
                    if d.get("capPeak") is not None:
                        _line(card, f"Encepado sin refuerzo · D/C {d['capPeak']:.3f}")
                    if option.get("previewOnly"):
                        _line(card, "Solo inspección · revisar cruces o excesos de detalle.", "ERROR")
                if option["hardware"]:
                    _line(card, f"Rediseña pedestales, placas, llaves y {d['anchors']} pernos.", "ERROR")
                _line(
                    card,
                    f"{d['clashes']} interferencias · {d['kg']:.0f} kg · {d['failed']}/{d['controls']} excedidos · D/C {dc}",
                )
                if option.get("pattern"):
                    _line(
                        card,
                        f"{option['pattern']} · {option['transfer']['count']} pernos por apoyo · dos horquillas por perno",
                    )
                if "steelKg" in d:
                    delta = d["steelKg"] - batch["before"]["steelKg"]
                    _line(
                        card,
                        f"Acero total {d['steelKg']:.0f} kg ({delta:+.0f} kg) · Pernos D/C {d['boltPeak']:.2f}",
                    )
                    _line(
                        card,
                        f"Tracción máx. {d['rodKN']:.0f} kN · {d['concretePending']} apoyos con exceso en hormigón",
                    )
                _line(card, d["critical"] + " · revisión pendiente", "ERROR")
                row = card.row(align=True)
                for action, title in (
                    ("COMPARE", "Ver en 3D"),
                    ("FACES", "Bielas y tirantes" if d.get("direct") else "Caras nodales"),
                    ("ACCEPT", "Usar en estudio"),
                ):
                    if action == "FACES" and not d.get("closures"):
                        continue
                    if action == "ACCEPT" and option.get("previewOnly"):
                        continue
                    op = row.operator("lumora.support_layout", text=title)
                    op.action = action
                    op.candidate = i
        a = record["metrics"]
        col.label(text=f"Último cálculo · D/C local {a['peak']:.3f}")
        col.label(
            text="Pilotes · " + (f"D/C {a['pilePeak']:.3f}" if a["pilePeak"] is not None else "pendientes")
        )
        for warning in record["warnings"]:
            _line(col, warning, "ERROR")
