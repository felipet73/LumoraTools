"""Inspectable base hardware in the derived study scene. Positions in metres."""

from math import cos, sin, pi
from .metal_scene import X, Y, Z, material
from .metal_pedestal import layout


def hoop(kit, center, core, d, mat, bend=None, span_y=None):
    # Closed, rounded centreline. Closure, hook and crosstie detailing by engineer.
    bend = bend or 3.5 * d
    half = core / 2 - bend
    half_y = (span_y or core) / 2 - bend
    points, faces = [], []
    steps, facets = 12, 12
    for k, (i, j) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for t in range(steps + 1):
            a = (k + t / steps) * pi / 2
            for m in range(facets):
                phi = 2 * pi * m / facets
                radius = bend + d / 2 * cos(phi)
                points.append((i * half + radius * cos(a), j * half_y + radius * sin(a), d / 2 * sin(phi)))
    for k in range(0, len(points), facets):
        n = (k + facets) % len(points)
        for m in range(facets):
            j = (m + 1) % facets
            faces.append((k + m, k + j, n + j, n + m))
    return kit.part(
        "Estribo · contorno teórico", points, faces, center, mat, "IfcReinforcingBar", 0, smooth=True
    )


def cellular_key(kit, b, top, p, s, h):
    st = b["transfer"].get("stm")
    box = b["key"]["box"]
    wall = box["wall"] / 1000
    inner = s - 2 * wall
    length = h - wall
    center = p - Z * length / 2
    flange = box["flange"] / 1000

    def segment(name, x, y, w, d):
        if box["web"]:
            x, y, w, d = y, x, d, w
        ob = kit.box(
            name,
            center + x * X + y * Y,
            (w, d, length),
            kit.satin if name.startswith("Diafragma") else kit.dark,
        )
        ob["Apoyo"] = b["name"]
        ob["Pared_mm"] = box["wall"]
        ob["Cajon"] = True
        return ob

    for sign in (-1, 1):
        segment("Pared de llave", sign * (s - wall) / 2, 0, wall, s)
        segment("Pared de llave", 0, sign * (s - wall) / 2, inner, wall)
    for x in (-flange, 0, flange):
        segment("Diafragma transversal", x, 0, wall, inner)
    cuts = [-inner / 2, -flange, 0, flange, inner / 2]
    for i, (left, right) in enumerate(zip(cuts, cuts[1:])):
        a = left + (wall / 2 if i else 0)
        z = right - (wall / 2 if i < 3 else 0)
        segment("Diafragma del alma", (a + z) / 2, 0, z - a, wall)
    lid = kit.box("Tapa de llave · CJP", p - Z * (h - wall / 2), (s, s, wall), kit.dark)
    lid["Tapa_cajon"] = True
    lid["Masa_cajon_kg"] = box["kg"]
    if not st:
        return lid
    ring = st["collar"]
    for j, ((x, y), rise, (w, d)) in enumerate(zip(b["centers"], ring["rises"], ring["spans"]), 1):
        loc = top + (x * X + y * Y + (rise - b["hef"]) * Z) / 1000
        ob = hoop(kit, loc, w / 1000, ring["diameter"] / 1000, kit.tie, ring["bend"] / 1000, d / 1000)
        ob.name = f"Collar de reparto · {j}"
        ob["Collar_mm"] = ring["diameter"]
        ob["Anclaje_asociado"] = j
        ob["Apoyo"] = b["name"]
    return lid


def shell(kit, p, side, depth, key):
    if not key:
        return kit.box("Pedestal", p - Z * depth / 2, (side, side, depth), kit.concrete, "IfcFooting")
    points, faces = [], []
    recess = key["pocket"] / 1000
    for size, z in ((side, -depth), (side, 0), (recess, 0), (recess, -(key["height"] + 25) / 1000)):
        points.extend([(i * size / 2, j * size / 2, z) for i, j in ((1, 1), (-1, 1), (-1, -1), (1, -1))])
    for k in (0, 4, 8):
        for i in range(4):
            j = (i + 1) % 4
            faces.append((k + i, k + j, k + j + 4, k + i + 4))
    faces.extend([(3, 2, 1, 0), (12, 13, 14, 15)])
    return kit.part("Pedestal · cajeado", points, faces, p, kit.concrete, "IfcFooting")


def build(kit, b, plate, p, grout, side, depth, pending, shared=False):
    if not hasattr(kit, "tie"):
        kit.tie = material("Estribos · acero azulado", (0.096, 0.25, 0.31), 0.68, 0.31, 0.00018, 860)
        kit.bar = material("Barra · acero laminado", (0.36, 0.20, 0.105), 0.76, 0.36, 0.00014, 780)
        kit.mortar = material("Mortero sin retracción", (0.32, 0.35, 0.37), 0, 0.80, 0.0009, 320)
    key, c = b["key"], b["cage"]
    plate["Barras_anclaje"] = b["count"]
    plate["Control_base"] = b["critical"]
    plate["Utilizacion_base"] = b["peak"]
    plate["Grupos_evaluados"] = b["search"]["tested"]
    plate["Alternativas_en_rango"] = b["search"]["passing"]
    top = p - Z * grout
    concrete = shell(kit, top, side, depth, key)
    concrete["lumora_cover"] = True
    concrete["Apoyo"] = b["name"]
    concrete["Cuantia"] = c["rho"]
    if grout:
        bed = kit.box(
            "Grout · esquema",
            p - Z * grout / 2,
            (b["width"] / 1000, b["height"] / 1000, grout),
            kit.mortar,
            "IfcBuildingElementProxy",
        )
        bed["lumora_cover"] = True
    if "transfer" in b:
        a = b["transfer"]
        plate["TV_reforzado"] = a["ratio"]
        plate["TV_sin_refuerzo"] = a["unreinforced"]
        plate["Estado"] = "Detalle especial pendiente de validación"
        links = a["links"]
        for j in range(links["rows"]):
            loc = top - Z * (links["first"] + j * links["pitch"]) / 1000
            for ring, span in enumerate(links["spans"]):
                link = hoop(kit, loc, span / 1000, links["diameter"] / 1000, kit.tie, links["bend"] / 1000)
                link.name = f"Cerco de llave · {j + 1} · {span:g} mm"
                link["Apoyo"] = b["name"]
                link["Cerco_llave_mm"] = links["diameter"]
                link["Paso_mm"] = links["pitch"]
                link["Caso_TV"] = a["case"]
                if links.get("external"):
                    link["Exterior_horquillas"] = True
                    link["Lado_mm"] = span
                    audit = a["breakout"]
                    link["Longitud_disponible_mm"] = audit["rings"][ring]["back"]
                    link["Longitud_requerida_mm"] = audit["ld"]
                    link["Retorno_desarrollado"] = audit["rings"][ring]["developed"]
                if "sleeve" in links:
                    sleeve = links["sleeve"]
                    radial = (X, Y, -X, -Y)[(j + 2 * ring) % 4]
                    middle = loc + radial * (span / 2000)
                    axis = Z.cross(radial)
                    half = axis * (sleeve["length"] / 2000)
                    # Hollow sleeve around a continuous idealized centreline.
                    vertices = []
                    faces = []
                    for step in range(24):
                        angle = step * pi / 12
                        radius = Z * cos(angle) + radial * sin(angle)
                        for face, diam in (
                            (-half, links["diameter"]),
                            (-half, sleeve["od"]),
                            (half, sleeve["od"]),
                            (half, links["diameter"]),
                        ):
                            vertices.append(face + radius * (diam / 2000))
                        for m in range(4):
                            n = (m + 1) % 4
                            i = step * 4
                            k = ((step + 1) % 24) * 4
                            faces.append((i + m, i + n, k + n, k + m))
                    part = kit.part(
                        "Manguito · cierre alternado",
                        vertices,
                        faces,
                        middle,
                        kit.line,
                        "IfcMechanicalFastener",
                        0.00035,
                    )
                    part["Apoyo"] = b["name"]
                    part["Manguito_mm"] = sleeve["od"]
                    part["Referencia"] = sleeve.get("model", "Ilustrativo")
                    record = a["audit"].get("cycles", {}).get("sleeve", {})
                    if record.get("manufacturer"):
                        part["Fabricante"] = record["manufacturer"]
                        part["Lote"] = record["lot"]
                    part["Longitud_mm"] = sleeve["length"]
                    part["Estado"] = "Pendiente de calificación cíclica"
                    if a["audit"]["minimumKN"] is not None:
                        part["Demanda_rama_kN"] = a["audit"]["minimumKN"]
    if key:
        s = key["side"] / 1000
        h = key["height"] / 1000 + grout
        if "box" in key:
            part = cellular_key(kit, b, top, p, s, h)
        else:
            part = kit.box(
                "Llave maciza · CJP", p - Z * h / 2, (s, s, h), pending if b["peak"] > 1 else kit.line
            )
        part["Apoyo"] = b["name"]
        part["Llave_mm"] = key["side"]
        part["Altura_embebida_mm"] = key["height"]
        part["Corte_kN"] = round(key["direct"] / 1000, 3)
        part["Cajeado_mm"] = key["pocket"]
        if "transfer" in b:
            part["Torsion_kNm"] = key["torque"] / 1e6
            part["Estado"] = "V y Mz · verificar ajuste y macizado"
    extend = c["ld"] / 1000 if shared or "grid" in b.get("foundation", {}).get("pad", {}) else 0
    for x, y in layout(c["stations"], c["stations"], c["span"] / 2000, c["span"] / 2000):
        a = top + float(x) * X + float(y) * Y
        bar = kit.rod(
            "Longitudinal de pedestal",
            a - Z * (depth + extend),
            a - Z * c["cover"] / 1000,
            c["diameter"] / 2000,
            kit.bar,
            16,
            "IfcReinforcingBar",
        )
        bar["Longitudinal_mm"] = c["diameter"]
        bar["Ld_referencia_mm"] = c["ld"]
        bar["Apoyo"] = b["name"]
    for i in range(c["ties"]):
        loc = top - Z * (c["cover"] + c["link"] / 2 + i * c["pitch"]) / 1000
        tie = hoop(kit, loc, c["core"] / 1000, c["link"] / 1000, kit.tie)
        tie["Apoyo"] = b["name"]
        tie["Estribo_mm"] = c["link"]
        tie["Paso_mm"] = c["pitch"]
    return top
