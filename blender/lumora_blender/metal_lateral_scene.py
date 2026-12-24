"""Nominal welded diaphragms and hollow X braces for the isolated steel study."""

from mathutils import Matrix, Vector
from .metal_scene import axes, Z, material
from .metal_finish import bead, turned


def moment(kit, m, g, a, b, mat):
    d, bf, tw, tf = [x / 1000 for x in m["section"]]
    t, width, lap, leg, web_leg = [g[k] / 1000 for k in ("plate", "width", "lap", "weld", "webLeg")]
    u = (b - a).normalized()
    start = a + u * g["seats"][0]["offset"] / 1000
    end = b - u * g["seats"][1]["offset"] / 1000
    kit.profile(start, end, d, bf, tf, tw, kit.paint)
    for anchor, along, seat in zip((a, b), (u, -u), g["seats"]):
        normal = Z.cross(along)
        R = Matrix((Z, along, normal)).transposed()
        origin = anchor + along * seat["face"] / 1000
        edge = seat["side"] / 1000
        length = seat["offset"] / 1000 - seat["face"] / 1000
        mouth = seat["width"] / 2000
        kit.box(
            "Transferencia de corte",
            origin + along * length / 2,
            (length, tw, d),
            kit.dark,
            "IfcPlate",
            axes(along),
        )
        for sign in (-1, 1):
            bead(kit, origin + normal * sign * tw / 2 - Z * d / 2, Z, along, normal * sign, d, web_leg)
        # Broad plate between the flanges, taper clear of the column toes, narrow lap.
        half = [
            (0, mouth),
            (edge, mouth),
            (edge + 0.008, mouth - 0.008),
            (length - 0.008, width / 2),
            (length + lap - 0.008, width / 2),
            (length + lap, width / 2 - 0.008),
        ]
        outline = half + [(x, -y) for x, y in reversed(half)]
        for sign in (-1, 1):
            ob = kit.extrude(
                "Diafragma · " + m["name"],
                origin + Z * sign * (d + t) / 2,
                t,
                outline,
                mat,
                "IfcPlate",
                R,
                0.0012,
            )
            ob["Viga"] = m["name"]
            ob["Solape_mm"] = g["lap"]
            ob["Espesor_mm"] = g["plate"]
            ob["K_MNm_rad"] = g["jointK"]
            ob["Demanda_capacidad"] = g["peak"]
            for side in (-1, 1):
                toe = origin + along * length + side * normal * width / 2 + Z * sign * d / 2
                bead(kit, toe, along, side * normal, sign * Z, lap - 0.008, leg)
    return start, u, d


def _tube(kit, d, tail, tip, mat):
    length = (tip - tail).length
    r = d["d"] / 2000
    ri = r - d["t"] / 1000
    ob = turned(
        kit,
        "Diagonal " + d["axis"] + " · " + d["name"],
        tail,
        axes(tip - tail),
        [(0, r, 0), (length, r, 0), (length, ri, 0), (0, ri, 0)],
        mat,
    )
    ob["ifc_class"] = "IfcMember"
    ob["Eje_PEAC"] = d["axis"]
    ob["Nudos"] = f"{d['i'] + 1}–{d['j'] + 1}"
    ob["Diametro_mm"] = d["d"]
    ob["Espesor_mm"] = d["t"]
    ob["Uso"] = d["peak"]
    ob["Control"] = d["critical"]
    ob["Longitud_analitica_mm"] = d["length"]
    for point, direction in ((tail, tip - tail), (tip, tail - tip)):
        R = axes(direction)
        turned(
            kit,
            "Collar de extremo",
            point,
            R,
            [(0, r, 0), (0, 1.07 * r, 0), (0.15 * r, 1.07 * r, 0), (0.17 * r, r, 0)],
            kit.satin,
        )


def plate_info(ob, bay, part):
    ob["Vano_PEAC"] = bay["name"]
    ob["Espesor_mm"] = part["t"]
    ob["Uso"] = part["peak"]
    ob["Control"] = part["critical"]
    ob["Traccion_kN"] = bay["T"] / 1000
    ob["Compresion_kN"] = bay["C"] / 1000
    ob["Flexion_kNm"] = bay["M"] / 1e6


def braces(kit, r, nodes, pending):
    rows = r["model"]["braces"]
    if not rows:
        return
    teal = material("HSS · azul petróleo", (0.028, 0.24, 0.26), 0.54, 0.28, 0.0001, 850)
    gusset = material("Cartela · titanio", (0.26, 0.34, 0.42), 0.76, 0.32, 0.0001, 610)
    kit.collection("Cruces PEAC · cartelas y uniones soldadas")
    views = None
    for d in rows:
        g = r["capacity"]["bays"][d["bay"]]
        cross, cap = g["cross"], g["cap"]
        a, b = nodes[d["i"]], nodes[d["j"]]
        axis = "XY".index(d["axis"])
        u = (b - a).normalized()
        mid = (a + b) / 2
        horiz = Vector((u.x, u.y, 0)).normalized()
        normal = Z.cross(horiz)
        hub = g["hub"] / 1000
        pitch = g["pitch"] / 1000
        width = g["width"] / 1000
        side = g["side"] / 1000
        thick = cap["t"] / 1000
        x, z = abs(u[axis]), u.z
        # No fictitious geometry if the crossing or the end seats do not fit.
        if "error" in cross or any("error" in e for e in g["ends"]):
            kit.rod("Revisar vano · " + d["name"], a, b, 0.015, pending, 16, "IfcMember")
            continue
        if not d["side"]:
            outline = [(hub / x, 0), (0, hub / z), (-hub / x, 0), (0, -hub / z)]
            R = Matrix((-normal, horiz, Z)).transposed()
            for s in (-1, 1):
                ob = kit.extrude(
                    "Cruce · " + d["name"],
                    mid + s * normal * pitch / 2,
                    cross["t"] / 1000,
                    outline,
                    gusset if cross["peak"] <= 1 else pending,
                    "IfcPlate",
                    R,
                    0.002,
                )
                plate_info(ob, g, cross)
                ob["Cruce_MPa"] = cross["vm"]
        for k, (node, sign) in enumerate(((d["i"], 1), (d["j"], -1))):
            part = g["ends"][2 * d["side"] + k]
            origin = nodes[node]
            face, gap, seat, depth, t, leg = [
                part[key] / 1000 for key in ("face", "gap", "seat", "depth", "t", "leg")
            ]
            Xloc, Zloc = horiz * sign, Z * sign
            R = Matrix((-normal, Xloc, Zloc)).transposed()
            profile = [
                (face, gap),
                (x * seat + width * z / 2, z * seat - width * x / 2),
                (x * seat - width * z / 2, z * seat + width * x / 2),
                (face, gap + depth),
            ]
            for s in (-1, 1):
                point = origin + normal * s * pitch / 2
                ob = kit.extrude(
                    "Cartela · " + part["column"],
                    point,
                    t,
                    profile,
                    gusset if part["peak"] <= 1 else pending,
                    "IfcPlate",
                    R,
                    0.0015,
                )
                plate_info(ob, g, part)
                ob["Nudo"] = node + 1
                ob["Filete_mm"] = part["leg"]
                for side_sign in (-1, 1):
                    line = point + Xloc * face + Zloc * gap + normal * side_sign * t / 2
                    bead(kit, line, Zloc, Xloc, normal * side_sign, depth, leg)
            start = origin + sign * u * seat
            end = mid - sign * u * hub
            for point in (start + sign * u * thick / 2, end - sign * u * thick / 2):
                ob = kit.box(
                    "Tapa de transferencia",
                    point,
                    (thick, side, side),
                    kit.satin if cap["peak"] <= 1 else pending,
                    "IfcPlate",
                    axes(u),
                )
                plate_info(ob, g, cap)
            _tube(
                kit,
                d,
                start + sign * u * thick,
                end - sign * u * thick,
                teal if d["peak"] <= 1 else pending,
            )
            if views is None:
                views = (
                    mid,
                    horiz,
                    d["length"] / 1000,
                    origin + Xloc * (seat * x + face) / 2 + Zloc * (gap + depth * 0.47),
                    max(depth, seat),
                )
    return views
