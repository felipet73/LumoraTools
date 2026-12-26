"""Model only the selected alternative. Sizes in metres, bar data in mm."""

from math import cos, sin, pi, ceil
import bpy
from mathutils import Vector
from .metal_scene import X, Y, Z, material


def rebar(ob, name):
    ob["Apoyo"] = name
    ob["Cimentacion_conjunta"] = True
    return ob


def grid(kit, center, axis, span, h, mesh, name, layer=None):
    along, across = (X, Y) if axis == 0 else (Y, X)
    radius = mesh["db"] / 2000
    reach = along * (span / 2 - 0.075)
    for face in (0, 1):
        depth = 0.097 + radius + (axis if layer is None else layer) * 0.038
        z = depth if face == 0 else h - depth
        for i in range(mesh["count"]):
            p = center + Z * z + across * ((i - (mesh["count"] - 1) / 2) * mesh["pitch"] / 1000)
            ob = kit.rod(
                ("Inferior " if face == 0 else "Superior ") + "XY"[axis],
                p - reach,
                p + reach,
                radius,
                kit.tie,
                12,
                "IfcReinforcingBar",
            )
            rebar(ob, name)["Diametro_mm"] = mesh["db"]


def links(kit, p, width, h, axis, length, step, name):
    # Closed centerline outlines. Hooks and development require final detailing.
    a, b = (X, Y) if axis == 0 else (Y, X)
    count = ceil(length / step)
    for j in range(count):
        middle = p + a * (length * ((j + 0.5) / count - 0.5)) + Z * h / 2
        corners = [
            middle + i * b * (width / 2 - 0.083) + k * Z * (h / 2 - 0.083)
            for i, k in ((1, 1), (-1, 1), (-1, -1), (1, -1))
        ]
        for u, v in zip(corners, corners[1:] + corners[:1]):
            ob = kit.rod("Estribo de viga", u, v, 0.008, kit.bar, 10, "IfcReinforcingBar")
            rebar(ob, name)["Estribo_viga_mm"] = 16


def hoops(kit, center, length, diameter, step, name):
    points, faces = [], []
    count = ceil((length - 0.16) / step)
    sides, facets = 32, 6
    for i in range(count + 1):
        z = -0.08 - (length - 0.16) * i / count
        start = len(points)
        for j in range(sides):
            theta = 2 * pi * j / sides
            for k in range(facets):
                phi = 2 * pi * k / facets
                r = diameter / 2 - 0.081 + 0.006 * cos(phi)
                points.append((r * cos(theta), r * sin(theta), z + 0.006 * sin(phi)))
                s = start + j * facets
                t = start + (j + 1) % sides * facets
                n = (k + 1) % facets
                faces.append((s + k, t + k, t + n, s + n))
    ob = kit.part(
        "Confinamiento de fuste", points, faces, center, kit.tie, "IfcReinforcingBar", 0, smooth=True
    )
    rebar(ob, name)["Aros"] = count + 1
    return ob


def piles(kit, p, g, study, name):
    length, D = study["length"], study["pileD"] / 1000
    cage = g["shaft"]
    tension = material("Pilotes · tracción", (0.82, 0.18, 0.048), 0.18, 0.40)
    compression = material("Pilotes · compresión", (0.035, 0.28, 0.39), 0.20, 0.41)
    template = None
    for i, pile in enumerate(g["piles"], 1):
        center = p + X * pile["x"] + Y * pile["y"]
        axial = pile["axial"]
        ob = kit.rod(
            f"P{i} · {axial:+.1f} kN",
            center - Z * length,
            center,
            D / 2,
            tension if axial < 0 else compression,
            48,
            "IfcPile",
            0.01,
        )
        ob["lumora_cover"] = True
        ob["Pilote"] = i
        ob["Diametro_mm"] = study["pileD"]
        ob["Longitud_m"] = length
        if "pileSpec" in g:
            ob["Informe_geotecnico"] = g["pileSpec"]["source"]
        ob["Caso"] = g["case"]
        ob["Axial_kN"] = axial
        ob["Corte_kN"] = pile["lateral"]
        ob["Minimo_kN"] = pile["minN"]
        ob["Maximo_kN"] = pile["maxN"]
        ob["Caso_minimo"] = pile["case"]
        ob["Corte_maximo_kN"] = pile["maxV"]
        for j in range(cage["count"]):
            a = 2 * pi * j / cage["count"]
            loc = center + (X * cos(a) + Y * sin(a)) * cage["radius"] / 1000
            bar = kit.rod(
                f"Fuste P{i}",
                loc - Z * (length - 0.075),
                loc + Z * cage["ld"] / 1000,
                cage["db"] / 2000,
                kit.bar,
                12,
                "IfcReinforcingBar",
            )
            rebar(bar, name)["Desarrollo_mm"] = cage["ld"]
        if template is None:
            template = hoops(kit, center, length, D, cage["step"] / 1000, name)
        else:
            ob = template.copy()
            kit.group.objects.link(ob)
            ob.location = kit.origin + center / kit.scale


def build(kit, study, choice, target, level):
    h = choice["h"]
    bottom = level - study["top"] - h
    for g in choice["groups"]:
        name = " · ".join(g["names"])
        kit.collection(choice["title"] + " · " + name)
        x, y = g["center"]
        p = Vector((x - target.x, y - target.y, bottom))
        for i, (cx, cy, w, length) in enumerate(g["rectangles"]):
            beam = i == 2
            ob = kit.box(
                "Viga de cimentación" if beam else "Cimentación · " + name,
                p + cx * X + cy * Y + h / 2 * Z,
                (w, length, h),
                kit.concrete,
                "IfcBeam" if beam else ("IfcSlab" if choice["key"] == "MAT" else "IfcFooting"),
            )
            ob["lumora_cover"] = True
            ob["Sistema"] = choice["title"]
            ob["Apoyos"] = name
            ob["Estado"] = "Prediseño · verificar anclajes y suelo"
        if choice["beam"]:
            k = 0 if choice["key"].endswith("X") else 1
            grid(kit, p, k, g["size"][k], h, g["mesh"][k], name, 0)
            links(kit, p, choice["beam"], h, k, g["rectangles"][2][k + 2], g["step"] / 1000, name)
            for cx, cy, w, length in g["rectangles"][:2]:
                loc = p + cx * X + cy * Y
                grid(kit, loc, 1 - k, w, h, g["mesh"][1 - k], name, 1)
                grid(kit, loc, k, w, h, g["padMesh"], name, 2)
        else:
            for k, m in enumerate(g["mesh"]):
                grid(kit, p, k, g["size"][k], h, m, name)
        if "piles" in g:
            piles(kit, p, g, study, name)
            if choice.get("pileSTM", {}).get("diagram"):
                path_model(kit, p, choice["pileSTM"])
                if "rebar" in choice["pileSTM"]:
                    inclined_bars(kit, p, choice["pileSTM"]["rebar"], name)
    origin = Vector(
        (
            sum(g["center"][0] for g in choice["groups"]) / len(choice["groups"]) - target.x,
            sum(g["center"][1] for g in choice["groups"]) / len(choice["groups"]) - target.y,
            bottom,
        )
    )
    size = max(
        max(g["size"]) + 2 * max(abs(g["center"][k] - origin[k] - target[k]) for k in range(2))
        for g in choice["groups"]
    )
    look = origin + Z * h * 0.8
    kit.camera("13 · Cimentación conjunta", look + Vector((0.85, -1.28, 0.87)) * size, look, 38)
    kit.camera("14 · Parrillas y arranques", look + Vector((0.55, -1.12, 0.49)) * size * 1.16, look, 35)
    if choice["layout"]:
        length = study["length"]
        look = origin - Z * (length * 0.32)
        kit.camera(
            "15 · Reacciones en pilotes",
            look + Vector((0.78, -1.23, 0.4)) * max(size, length + 6) * 1.41,
            look,
            34,
        )
        lamp = bpy.data.lights.new("Relleno · cimentación", "AREA")
        lamp.size = size
        lamp.energy = 35 * size**2
        ob = bpy.data.objects.new("Luz de fustes", lamp)
        kit.scene.collection.objects.link(ob)
        ob.location = look + Vector((0.58, -0.95, -0.05)) * size
        ob.rotation_euler = (look - ob.location).to_track_quat("-Z", "Y").to_euler()
        return bottom - length
    return bottom


def path_model(kit, origin, study):
    from .metal_foundation_scene import joint

    graph = study["diagram"]
    start = graph["firstPile"]
    nodes = [origin + Vector(q) for q in graph["nodes"]]
    kit.collection("Transferencia 3D · " + study["case"])
    kit.scene["pile_path_case"] = study["case"]
    kit.scene["pile_path_count"] = study["piles"]

    def mark(ob, a, b):
        ob.hide_render = ob.hide_viewport = True
        ob["lumora_pile_stm"] = True
        ob["Caso"] = study["case"]
        ob["P1"] = max(0, a - start + 1)
        ob["P2"] = max(0, b - start + 1)
        ob["Estado"] = "Esfuerzo teórico · pendiente de validar y detallar"

    for head in study["heads"]:
        a = start + head["pile"] - 1
        ob = joint(kit, nodes[a], 0.067)
        mark(ob, a, a)
        ob.name = f"Cabeza P{head['pile']} · caso simultáneo"
        ob["Axil_kN"] = head["axial"]
        ob["Corte_kN"] = head["lateral"]
        ob["DC_nudo_max"] = head["node"]
        ob["Caso_nudo"] = head["nodeCase"]
        ob["DC_huella_max"] = head["bearing"]
        ob["Caso_huella"] = head["case"]
        if "previousNode" in head:
            ob["DC_nudo_inicial"] = head["previousNode"]
            ob["DC_huella_inicial"] = head["previousBearing"]
            ob["Redistribucion_nodal"] = True
    for bar in graph["bars"]:
        a, b, f = bar["a"], bar["b"], bar["force"]
        label = "Biela" if f < 0 else "Tirante"
        radius = min(0.035, 0.005 + abs(f) ** 0.5 * 0.0007)
        ob = kit.rod(
            f"{label} · {a}–{b} · {f:+.1f} kN",
            nodes[a],
            nodes[b],
            radius,
            kit.strut if f < 0 else kit.tension,
            12,
            "IfcBuildingElementProxy",
            0,
        )
        mark(ob, a, b)
        ob["Axial_kN"] = f
        ob["Acero_requerido_mm2"] = bar["area"]
        ob["Acero_envolvente_mm2"] = bar["maximum"]
        ob["Caso_traccion"] = bar["critical"]


def inclined_bars(kit, origin, plan, name):
    from .metal_cap_ties import centerline

    kit.collection("Tirantes inclinados · propuesta de armado")
    kit.scene["cap_tie_count"] = plan["bars"]
    kit.scene["cap_move_count"] = plan["relocate"]
    alert = material("Tirante · reubicar", (1, 0.15, 0.025), 0.28)
    for row in plan["schedule"]:
        for j, line in enumerate(row["lines"]):
            spine = [Vector(p) * 0.001 for p in centerline(line, row["radius"])]
            # Parallel transport along the bends keeps the swept section circular.
            points = []
            faces = []
            n = 10
            u = None
            for k, p in enumerate(spine):
                axis = (spine[min(k + 1, len(spine) - 1)] - spine[max(0, k - 1)]).normalized()
                u = (axis.orthogonal() if u is None else u - axis * u.dot(axis)).normalized()
                v = axis.cross(u)
                for i in range(n):
                    t = 2 * pi * i / n
                    points.append(p + (cos(t) * u + sin(t) * v) * (row["db"] / 2000))
                    if k:
                        a, b = k * n + i, k * n + (i + 1) % n
                        faces.append((a - n, b - n, b, a))
            faces.extend((tuple(reversed(range(n))), tuple(range(len(points) - n, len(points)))))
            move = j in row.get("move", [])
            ob = kit.part(
                f"Tirante {row['name']} · {j + 1}",
                points,
                faces,
                origin,
                alert if move else kit.tie,
                "IfcReinforcingBar",
                0,
                smooth=True,
            )
            rebar(ob, name)
            ob.hide_viewport = ob.hide_render = True
            ob["lumora_cap_tie"] = True
            ob["P1"] = row["pile"]
            ob["Conflicto"] = j in row["conflicts"]
            ob["Reubicar"] = move
            ob["Trazado_modificado"] = j in row.get("rerouted", [])
            ob["Cruce_malla"] = j in row.get("meshHits", [])
            ob["Cruce_fuste"] = j in row.get("shaftHits", [])
            ob["Cruce_tirantes"] = j in row.get("tieHits", [])
            ob["Caso"] = row["case"]
            ob["As_tirante_mm2"] = row["area"]
            ob["Diametro_mm"] = row["db"]
            ob["Radio_eje_mm"] = row["radius"]
            if "deviation" in row:
                ob["Desvio_eje_grados"] = row["deviation"][j]["angle"]
                ob["Desfase_nudo_mm"] = row["deviation"][j]["offset"]
            ob["Ld_inferior_mm"] = row["ld"]
            ob["Ld_superior_mm"] = row["upper"]
            ob["Estado"] = "Ensayo de armado · sin crédito resistente"
