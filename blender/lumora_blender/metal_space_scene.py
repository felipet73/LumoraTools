"""Independent design study. Never cut, translate or replace source members."""

from math import sqrt
import json
import bpy
from mathutils import Matrix, Vector
from .metal_scene import Kit, X, Y, Z, axes, material
from . import metal_lateral_scene as lateral
from .metal_finish import fastener, perforated, bead


def cut(kit, m, g, a, b):
    d, w, tw, tf = [x / 1000 for x in m["section"]]
    u = (b - a).normalized()
    start = a + u * g["offsets"][0] / 1000
    end = b - u * g["offsets"][1] / 1000
    length = (end - start).length
    center = (start + end) / 2
    kit.box("Alma · " + m["name"], center, (length, tw, d - 2 * tf), kit.dark, "IfcBeam", axes(u))
    # Sample a circular arc at each end of both sides of each flange.
    first = [(0, w / 2)]
    for i in range(33):
        dx = g["b"] * (i / 32 - 0.5)
        depth = sqrt(max(0, g["radius"] ** 2 - dx**2)) - g["radius"] + g["c"]
        first.append(((g["sh"] + dx) / 1000, w / 2 - depth / 1000))
    side = first + [(length - x, y) for x, y in reversed(first)]
    outline = side + [(x, -y) for x, y in reversed(side)]
    rot = Matrix((Z, u, Z.cross(u))).transposed()
    for sign in (-1, 1):
        ob = kit.extrude(
            "CVSR · " + m["name"],
            start + Z * sign * (d - tf) / 2,
            tf,
            outline,
            kit.paint,
            "IfcBeam",
            rot,
            0.001,
        )
        for key in ("a", "b", "c", "radius", "protected"):
            ob[key + "_mm"] = g[key]
    for point, direction in ((start, u), (end, -u)):
        t = g["plate"] / 1000
        kit.box(
            "Respaldo de alma",
            point + direction * 0.05 + Z.cross(direction) * (tw + t) / 2,
            (0.10, t, g["plateDepth"] / 1000),
            kit.line,
            "IfcPlate",
            axes(direction),
        )


def tab(kit, m, g, a, b, steel):
    u = (b - a).normalized()
    n = Z.cross(u)
    d, bf, w, tf = [x / 1000 for x in m["section"]]
    t, H, W, hole, leg, dia = [
        g[key] / 1000 for key in ("plate", "height", "width", "hole", "weld", "diameter")
    ]
    i = a + u * g["faces"][0] / 1000
    j = b - u * g["faces"][1] / 1000
    length = (j - i).length - 2 * g["gap"] / 1000
    mid = (i + j) / 2
    R = Matrix((-n, u, Z)).transposed()
    zs = [z / 1000 for z in g["zs"]]
    offset = length / 2 - g["edge"] / 1000
    web = perforated(
        kit,
        "Alma perforada · " + m["name"],
        mid,
        R,
        length,
        d - 2 * tf,
        w,
        [-offset, offset],
        zs,
        hole,
        kit.dark,
    )
    web["ifc_class"] = "IfcBeam"
    for side in (-1, 1):
        kit.box(
            "Ala · " + m["name"],
            mid + Z * side * (d - tf) / 2,
            (length, bf, tf),
            kit.paint,
            "IfcBeam",
            axes(u),
        )
    for face, sign in ((i, 1), (j, -1)):
        start = face + n * (w + t) / 2
        plate = perforated(
            kit,
            "Placa simple · " + m["name"],
            start + u * sign * W / 2,
            R,
            W,
            H,
            t,
            [sign * (g["e"] / 1000 - W / 2)],
            zs,
            hole,
            steel,
        )
        plate["Viga"] = m["name"]
        plate["Control"] = g["critical"]
        plate["Demanda_capacidad"] = g["peak"]
        for z in zs:
            fastener(kit, face + sign * u * g["e"] / 1000 + n * t / 2 + Z * z, n, dia, w + t)
        for side in (-1, 1):
            bead(kit, start + n * side * t / 2 - Z * H / 2, Z, n * side, u * sign, H, leg)
    return i + u * g["e"] / 1000 + n * (w / 2 + t), u, n, d


def build(scene, r):
    kit = Kit(scene, (0, 0, 0))
    nodes = [Vector(n) / 1000 for n in r["model"]["nodes"]]
    target = sum(nodes, Vector((0, 0, 0))) / len(nodes)
    nodes = [p - target for p in nodes]
    steel = material("Placa · óxido rojo", (0.38, 0.077, 0.02), 0.53, 0.35, 0.00016, 680)
    pending = material("Pendiente de revisión", (0.84, 0.31, 0.035), 0.48, 0.36)
    tab_view = moment_view = None
    joints = {g["name"]: g for g in r["joints"]}
    columns = {m["name"]: m for m in r["members"] if m["kind"] == "COLUMN"}
    top = {m["j"] for m in columns.values()} - {m["i"] for m in columns.values()}
    ends = {}
    for m in r["members"]:
        if m["kind"] == "BEAM":
            for node in (m["i"], m["j"]):
                ends[node] = max(ends.get(node, 0), m["section"][0] / 2000)
    kit.collection("Perfiles y recortes · naranja pendiente")
    jacket_view = None
    for m in r["members"]:
        a, b = nodes[m["i"]], nodes[m["j"]]
        d, w, tw, tf = [x / 1000 for x in m["section"]]
        if m["kind"] == "BEAM":
            g = joints[m["name"]]
            if "error" not in g:
                if g.get("kind") == "MOMENT":
                    view = lateral.moment(kit, m, g, a, b, steel)
                    if moment_view is None:
                        moment_view = view
                elif g.get("kind") == "WEB":
                    view = tab(kit, m, g, a, b, steel)
                    if tab_view is None:
                        tab_view = view
                else:
                    cut(kit, m, g, a, b)
            else:
                # Keep unresolved connections as axes, not intersecting solids.
                kit.rod("Sin detalle · " + m["name"], a, b, 0.019, pending, 16, "IfcBeam")
        else:
            if m["j"] in top:
                b = b + Z * (ends.get(m["j"], 0) + 0.30)
            obj = kit.profile(a, b, d, w, tf, tw, pending if m["peak"] > 1 else kit.dark, "IfcColumn")
            if r["capacity"]:
                cp = next((c for c in r["capacity"]["columns"] if c["name"] == m["name"]), None)
                if cp:
                    obj["H1_PEAC"] = cp["h1"]
                    obj["Caso_H1"] = cp["case"]
                    obj["Compresion_kN"] = cp["compression"] / 1000
                    obj["Traccion_kN"] = cp["tension"] / 1000
            if m["web"]:
                obj.rotation_euler = (
                    Matrix.Rotation(1.570796326795, 3, "Z") @ obj.rotation_euler.to_matrix()
                ).to_euler()
            if m.get("jacket"):
                detail = m["jacket"]
                v = Y if m["web"] else X
                n = Z.cross(v)
                t, H, g = detail["side"] / 1000, detail["height"] / 1000, 0.006
                c = a + Z * H / 2
                if jacket_view is None:
                    jacket_view = (c, v, n, H)
                # The two root gaps are filled by distinct weld solids.
                for sign in (-1, 1):
                    mid = c + sign * n * (w - t) / 2
                    plate = kit.box(
                        "Chapa lateral · " + m["name"],
                        mid,
                        (d - 2 * tf - 2 * g, t, H),
                        steel,
                        "IfcPlate",
                        axes(v),
                    )
                    plate["Apoyo"], plate["Chapa_lateral_mm"] = m["name"], detail["side"]
                    for edge in (-1, 1):
                        weld = kit.box(
                            "CJP longitudinal",
                            mid + edge * v * (d - 2 * tf - g) / 2,
                            (g, t, H),
                            kit.line,
                            "IfcDiscreteAccessory",
                            axes(v),
                            0.0005,
                        )
                        weld["Apoyo"], weld["CJP_lateral_mm"] = m["name"], detail["side"]
    kit.collection("Nudos · refuerzo y continuidad")
    for panel in r["panels"]:
        col = columns[panel["column"]]
        d, w, tw, tf = [x / 1000 for x in col["section"]]
        t = panel["continuity"] / 1000
        db = panel["doubler"] / 1000
        p = nodes[panel["node"]]
        v = Y if col["web"] else X
        R = axes(v)
        h = ends[panel["node"]]
        if not panel["issues"]:
            for side in (-1, 1):
                normal = Z.cross(v) * side
                if db:
                    kit.box(
                        "Refuerzo de panel",
                        p + normal * (tw + db) / 2,
                        (d - 2 * tf, db, 2 * h - 2 * t),
                        steel,
                        "IfcPlate",
                        R,
                    )
                for f in (-1, 1):
                    kit.box(
                        "Continuidad",
                        p + normal * (w + tw) / 4 + Z * f * (h - t / 2),
                        (d - 2 * tf, (w - tw) / 2, t),
                        kit.line,
                        "IfcPlate",
                        R,
                    )
    study = r.get("shared")
    choice = study["alternatives"][study["selected"]] if study and study["selected"] is not None else None
    anchor_view = cage_view = key_view = pad_view = transfer_view = None
    fan_view = key_path_view = None
    for base in r["bases"]:
        if "error" in base:
            continue
        review = (
            base["name"] in study["local"]
            if choice
            else base["peak"] > 1 or base.get("foundation", {}).get("error")
        )
        kit.collection("Base · " + base["name"] + (" · revisar" if review else ""))
        p = nodes[base["node"]]
        if anchor_view is None:
            anchor_view = p
        thick = base["thickness"] / 1000
        d = base["diameter"] / 1000
        centers = base.get("centers") or [(i * base["x"], j * base["y"]) for i in (-1, 1) for j in (-1, 1)]
        xs = sorted({v[0] / 1000 for v in centers})
        ys = sorted({v[1] / 1000 for v in centers})
        plate = perforated(
            kit,
            "Placa base",
            p - Z * thick / 2,
            Matrix((Z, X, Y)).transposed(),
            base["width"] / 1000,
            base["height"] / 1000,
            thick,
            xs,
            ys,
            base["hole"] / 1000,
            pending if review else steel,
            perimeter=True,
        )
        side = base.get("cage", {}).get("side", r["options"]["pedestal"]) / 1000
        depth = base.get("cage", {}).get("depth", r["options"]["depth"]) / 1000
        grout = base.get("grout", 0) / 1000
        if "cage" in base:
            from . import metal_pedestal_scene

            top = metal_pedestal_scene.build(
                kit, base, plate, p - Z * thick, grout, side, depth, pending, shared=bool(choice)
            )
            if base.get("transfer", {}).get("stm") and fan_view is None:
                fan_view = top, base
            region = base.get("transfer", {}).get("pedestalSTM") or {}
            if region.get("fan") and (not key_path_view or region["peak"] > key_path_view[0]):
                reach = depth + region["socket"] / 1000
                key_path_view = (
                    region["peak"],
                    top - Z * (reach + region["fan"]["contact"] / 1000) / 2,
                    max(side, reach),
                    base["name"],
                )
            if "transfer" in base and transfer_view is None:
                transfer_view = top, side, depth
            if "foundation" in base:
                from . import metal_foundation_scene

                view = metal_foundation_scene.build(kit, base, top, pending, shared=bool(choice))
                if view and pad_view is None:
                    pad_view = view
                kit.collection("Pernos · " + base["name"])
            if cage_view is None:
                cage_view = (top - Z * depth / 2, max(side, depth))
            if key_view is None and base["key"]:
                key_view = (top - Z * base["key"]["height"] / 2000, side, depth)
        else:
            kit.box(
                "Pedestal", p - Z * (thick + depth / 2), (side, side, depth), kit.concrete, "IfcFooting"
            )
        for k, (x, y) in enumerate(centers, 1):
            grip = thick + grout + base["hef"] / 1000
            rod = fastener(
                kit,
                p + (X * x + Y * y) / 1000 - Z * grip / 2,
                Z,
                d,
                grip,
                head=base.get("transfer", {}).get("head", 0) / 1000,
            )
            if "transfer" in base:
                pin = base["foundation"]["hairpins"]["pins"][2 * (k - 1)]
                rod["Cabeza_mm"] = base["transfer"]["head"]
                rod["Traccion_kN"] = 2 * pin["tension"] / 1000
                rod["Caso"] = pin["case"]
                record = base["transfer"]["audit"].get("cycles", {}).get("bolt", {})
                if record.get("manufacturer"):
                    rod["Fabricante"] = record["manufacturer"]
                    rod["Referencia"] = record["product"]
                    rod["Lote"] = record["lot"]
                rod["Numero"] = k
                rod["Apoyo"] = base["name"]
            rod["Anclaje"] = base["name"]
            rod["Hef_mm"] = base["hef"]
            rod["Grado"] = "F1554 Gr. 55"
    brace_view = lateral.braces(kit, r, nodes, pending)
    # Separate wire shape keys retain the same topology at all load steps.
    kit.collection("Análisis · deformada nodal")
    wire = bpy.data.meshes.new("Ejes desplazados")
    wire.from_pydata(nodes, [(m["i"], m["j"]) for m in [*r["members"], *r["model"]["braces"]]], [])
    obj = bpy.data.objects.new("Deformada · solo visor", wire)
    kit.group.objects.link(obj)
    obj.hide_render = True
    obj.show_in_front = True
    obj.display_type = "WIRE"
    obj.color = (0.15, 0.95, 1, 1)
    obj["lumora_motion"] = json.dumps(
        [dict(case=c["case"], u=[v[:3] for v in c["motion"]]) for c in r["model"]["cases"]]
    )
    obj["lumora_nodes"] = json.dumps([list(p) for p in nodes])
    if hasattr(obj, "lumora_frame"):
        obj.lumora_frame.exclude = True
    scene.lumora_space.overlay = obj
    scene.lumora_space.step = (
        max(
            range(len(r["model"]["cases"])),
            key=lambda i: max(abs(v[j]) for v in r["model"]["cases"][i]["motion"] for j in (0, 1)),
        )
        + 1
    )
    update_motion(scene.lumora_space, None)
    kit.collection("Iluminación")
    scene.world = bpy.data.worlds.new("Acero · estudio")
    scene.world.color = (0.12, 0.17, 0.24)
    ground = material("Piso de estudio", (0.055, 0.076, 0.096), 0.15, 0.55, 0.001, 155)
    floor = (
        min(n.z for n in nodes)
        - 0.025
        - max(
            (
                b.get("thickness", 0)
                + b.get("grout", 0)
                + b.get("cage", {}).get("depth", r["options"]["depth"])
                + (
                    b["foundation"]["pad"]["thickness"]
                    if "grid" in b.get("foundation", {}).get("pad", {})
                    else 0
                )
                for b in r["bases"]
            ),
            default=0,
        )
        / 1000
    )
    if choice:
        from . import metal_collective_scene

        floor = (
            metal_collective_scene.build(kit, study, choice, target, nodes[r["bases"][0]["node"]].z) - 0.025
        )
        kit.collection("Piso de estudio")
    kit.box("Piso de estudio", (0, 0, floor), (150, 150, 0.05), ground, "IfcSite")
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.sample_clamp_indirect = 3
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.view_settings.look = "AgX - Medium High Contrast"
    span = max(p.length for p in nodes) + 1
    for i, loc in enumerate(((1, -1, 1.65), (-1, -0.5, 0.7), (0.2, 1, 1))):
        light = bpy.data.lights.new("Panel", "AREA")
        light.size = span * (0.45 if i == 1 else 1.2)
        light.energy = (85 if i == 0 else 36) * span**2
        light.color = ((1, 0.91, 0.8), (0.70, 0.85, 1), (0.91, 0.95, 1))[i]
        lamp = bpy.data.objects.new("Panel", light)
        scene.collection.objects.link(lamp)
        lamp.location = Vector(loc) * span
        lamp.rotation_euler = (-lamp.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = kit.camera("01 · Conjunto", Vector((1.6, -2.3, 1.1)) * span, (0, 0, -0.25), 37)
    if r["panels"]:
        panel = r["panels"][0]
        p = nodes[panel["node"]]
        col = columns[panel["column"]]
        v = Y if col["web"] else X
        beam = next(m for m in r["members"] if m["name"] == panel["beams"][0])
        if beam["j"] == panel["node"]:
            v = -v
        size = max(col["section"][0], beam["section"][0]) / 1000
        kit.camera("02 · CVSR", p + (v * 2.5 - Z.cross(v) * 3 + Z * 1.6) * size, p + v * size, 48)
    if moment_view:
        p, u, d = moment_view
        eye = p + u * 0.96 + Z.cross(u) * 0.83 + Z * 0.56
        kit.camera("05 · Momento al alma", eye, p + u * 0.075, 49)
        lamp = bpy.data.lights.new("Diafragma", "AREA")
        lamp.size = 0.85
        lamp.energy = 18
        obj = bpy.data.objects.new("Diafragma · luz", lamp)
        scene.collection.objects.link(obj)
        obj.location = eye
        obj.rotation_euler = (p - eye).to_track_quat("-Z", "Y").to_euler()
    if brace_view:
        p, u, length, corner, size = brace_view
        n = Z.cross(u)
        if n.dot(p) < 0:
            n = -n
        kit.camera("07 · Cartela", corner + (2.6 * n + 1.52 * u + 0.68 * Z) * size, corner, 48)
        kit.camera("08 · Cruce", p + (2.52 * n + 0.89 * u + 0.59 * Z) * size, p, 55)
        kit.camera("06 · Cruces", p + length * (1.36 * n + 0.12 * u + 0.08 * Z), p, 42)
    if tab_view:
        p, u, n, d = tab_view
        eye = p + (1.65 * n + 1.9 * u + 0.45 * Z) * d
        kit.camera("04 · Unión al alma", eye, p, 57)
        lamp = bpy.data.lights.new("Relleno de unión", "AREA")
        lamp.size = 1.8 * d
        lamp.energy = 42 * d * d
        obj = bpy.data.objects.new("Relleno de unión", lamp)
        scene.collection.objects.link(obj)
        obj.location = eye + Z * d * 0.6
        obj.rotation_euler = (p - obj.location).to_track_quat("-Z", "Y").to_euler()
    if fan_view:
        top, base = fan_view
        fan = base["transfer"]["stm"]["fan"]
        foot = top + Vector(fan["nodes"][0]) / 1000
        rise = (fan["nodes"][1][2] - fan["nodes"][0][2]) / 1000
        p = foot + Z * rise * 0.34
        kit.camera(
            "17 · Abanico de anclaje", p + Vector((1.55, -2.25, 1.1)) * max(0.72, 1.65 * rise), p, 48
        )
        size = base["key"]["side"] / 1000
        p = top - Z * base["key"]["height"] / 2000
        eye = p + Vector((0.35, -0.42, -3.85)) * size
        kit.camera("18 · Cajón abierto", eye, p, 49)
        light = bpy.data.lights.new("Cajón", "AREA")
        light.size = size * 0.8
        light.energy = size**2 * 42
        lamp = bpy.data.objects.new("Cajón · relleno", light)
        scene.collection.objects.link(lamp)
        lamp.location = eye
        lamp.rotation_euler = (p - eye).to_track_quat("-Z", "Y").to_euler()
    if jacket_view:
        c, v, n, H = jacket_view
        kit.camera("19 · Pie reforzado", c + (0.95 * v - 1.62 * n + 0.5 * Z) * max(0.96, H), c, 38)
    if key_path_view:
        peak, p, size, support = key_path_view
        scene["Apoyo_critico"] = support
        scene["DC_region_D"] = peak
        kit.camera("20 · Transferencia de la llave", p + Vector((1.45, -2.35, 1.20)) * size, p, 44)
    if transfer_view:
        top, side, depth = transfer_view
        p = top - Z * depth * 0.56
        eye = p + Vector((0.98, -1.65, 0.13)) * side
        kit.camera("16 · Doble horquilla y cercos", eye, p, 48)
        light = bpy.data.lights.new("Detalle · anclaje", "AREA")
        light.size = side * 0.85
        light.energy = side**2 * 50
        lamp = bpy.data.objects.new("Detalle · relleno", light)
        scene.collection.objects.link(lamp)
        lamp.location = eye
        lamp.rotation_euler = (p - eye).to_track_quat("-Z", "Y").to_euler()
    if cage_view:
        p, size = cage_view
        kit.camera("09 · Armadura y anclajes", p + Vector((1.16, -1.8, 0.52)) * size, p, 46)
    if key_view:
        p, side, depth = key_view
        eye = p + Vector((0.17 * side, -0.30 * side, -0.42 * depth))
        kit.camera("10 · Llave de cortante", eye, p, 48)
        lamp = bpy.data.lights.new("Llave", "AREA")
        lamp.size = 0.24
        lamp.energy = 4
        obj = bpy.data.objects.new("Inspección · luz", lamp)
        scene.collection.objects.link(obj)
        obj.location = eye
        obj.rotation_euler = (p - eye).to_track_quat("-Z", "Y").to_euler()
    if pad_view:
        p, size = pad_view
        kit.camera("11 · Zapata y horquillas", p + Vector((0.97, -1.45, 0.81)) * size, p, 42)
        kit.camera(
            "12 · Bielas y tirantes", p + Vector((0.45, -1.44, 0.71)) * size, p - Z * 0.09 * size, 48
        )
    if anchor_view is not None:
        p = anchor_view
        kit.camera("03 · Placa base", p + Vector((0.86, -0.97, 0.67)), p, 56)


def update_motion(opts, ctx):
    obj = opts.overlay
    if not obj or "lumora_motion" not in obj or obj.type != "MESH" or obj.mode != "OBJECT":
        return
    cases = json.loads(obj["lumora_motion"])
    if opts.step > len(cases):
        opts.step = len(cases)
        return
    case = cases[opts.step - 1]
    for vertex, p, u in zip(obj.data.vertices, json.loads(obj["lumora_nodes"]), case["u"]):
        vertex.co = Vector(p) + Vector(u) * (opts.factor / 1000)
    obj.data.update()
    obj.hide_viewport = not opts.visible
    opts.caption = case["case"]
