"""Nominal welded diaphragms and hollow X braces for the isolated steel study."""

from mathutils import Matrix, Vector
from .metal_scene import axes, X, Y, Z, material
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


def braces(kit, model, nodes, pending):
    rows = model["braces"]
    if not rows:
        return
    teal = material("HSS · azul petróleo", (0.028, 0.24, 0.26), 0.54, 0.28, 0.0001, 850)
    gusset = material("Cartela · titanio", (0.26, 0.34, 0.42), 0.76, 0.32, 0.0001, 610)
    kit.collection("Cruces PEAC · encuentros indicativos")
    for d in rows:
        a, b = nodes[d["i"]], nodes[d["j"]]
        axis = "XY".index(d["axis"])
        u = (b - a).normalized()
        mid = (a + b) / 2
        horiz = Vector((u.x, u.y, 0)).normalized()
        normal = Z.cross(horiz)
        radius = d["d"] / 2000
        hub = d["hub"] / 1000
        # The central hub and end gussets show reserved space only. Neither is
        # a lateral restraint in the analysis or a fabrication detail.
        if hub > 0.20 * (b - a).length:
            kit.rod("Revisar cruce · " + d["name"], a, b, 0.015, pending, 16, "IfcMember")
            continue
        if not d["side"]:
            kit.rod(
                "Cruce · revisar", mid - normal * radius, mid + normal * radius, hub, gusset, 48, "IfcPlate"
            )
            for sign in (-1, 1):
                plate = mid + sign * normal * radius
                kit.rod(
                    "Tapa de cruce",
                    plate,
                    plate + normal * sign * 0.016,
                    hub * 0.78,
                    kit.dark,
                    48,
                    "IfcPlate",
                )
                kit.rod(
                    "Centro",
                    plate + normal * sign * 0.016,
                    plate + normal * sign * 0.026,
                    hub * 0.42,
                    kit.line,
                    48,
                )
        for node, sign, dimensions in zip((d["i"], d["j"]), (1, -1), d["seats"]):
            corner = nodes[node]
            base, height, seat = (value / 1000 for value in dimensions)
            if seat + hub >= (b - a).length * 0.47:
                kit.rod(
                    "Revisar espacio · " + d["name"],
                    corner,
                    mid - u * sign * hub,
                    0.015,
                    pending,
                    16,
                    "IfcMember",
                )
                continue
            end = corner + u * sign * seat
            _tube(kit, d, end, mid - u * sign * hub, teal if d["peak"] <= 1 else pending)
            R = Matrix((-normal, horiz * sign, Z * sign)).transposed()
            x, z = abs(u[axis]) * seat, u.z * seat
            r = 0.92 * radius
            # Local plane uses distances inwards from the work point.
            profile = [
                (base, height),
                (x + r * u.z, height),
                (x + r * u.z, z - r * abs(u[axis])),
                (x - r * u.z, z + r * abs(u[axis])),
                (base, z + r * abs(u[axis])),
            ]
            kit.extrude("Cartela indicativa", corner, 0.02, profile, gusset, "IfcPlate", R, 0.0015)
            kit.rod("Asiento", end - u * sign * 0.014, end, 1.07 * radius, kit.dark, 48, "IfcPlate")
    return (
        (nodes[rows[0]["i"]] + nodes[rows[0]["j"]]) / 2,
        X if rows[0]["axis"] == "X" else Y,
        rows[0]["length"] / 1000,
    )
