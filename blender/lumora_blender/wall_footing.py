"""Isolated concentric pads under a single fixed wall. Contact is a prerequisite.
Gross service pressures (kPa), factored RC actions (kN, m), reinforcement in mm.
"""

from math import ceil, sqrt
from . import reinforcement, steel_topology
from .structural_concrete import FY
from .steel_checks import mats, Review
from .wall_checks import anchorage

SOIL = "NEC-SE-GC 7.2 · servicio"
BASE = "ACI 13, 18.13 y 25.4"
PUNCH = "ACI 22.6 · carga centrada"


def pressure(base, L, B, H, density):
    service = ultimate = 0
    lowest = float("inf")
    critical = None
    for name, (p, v, u, m, n, factor) in base.items():
        avg = p / (L * B) + factor * density * H
        # Envelope either sign of the moment transport from support to soffit.
        delta = 6 * ((abs(m) + abs(v) * H) / L + (abs(n) + abs(u) * H) / B) / (L * B)
        if avg - delta < lowest:
            lowest, critical = avg - delta, name
        if name[0].isdigit():
            ultimate = max(ultimate, avg + delta)
        else:
            service = max(service, avg + delta)
    return dict(service=service, minimum=lowest, minimumCase=critical, ultimate=ultimate)


def actions(p, w, q):
    a = int(p["size"][1] > p["size"][0])
    L, B, H = w["size"][a], w["size"][1 - a], w["size"][2]
    return pressure(q["base"], L, B, H, w["density"])


def check(r, p, c, w, grid, soil, loads):
    """Same checks on the proposed and recollected physical reinforcement."""
    fc = w["fc"]
    r.bound("Anclaje vertical en tracción", BASE, c["options"]["embed"], anchorage(c, fc), minimum=True)
    r.bound("Confinamiento dentro de zapata", BASE, -min(c["levels"]), 300, minimum=True)
    r.bound(
        "Reserva inferior para barras",
        BASE,
        c["options"]["embed"],
        1000 * w["size"][2] - grid["cover"] - grid["options"]["mesh_x"] - grid["options"]["mesh_y"] - 25,
    )
    if soil:
        r.bound("Presión bruta D y D+L", SOIL, loads["service"], soil, "kPa")
    else:
        r.pending("Presión admisible", SOIL, "Ingresar q admisible bruta según estudio de suelos.")
    r.bound("Contacto completo", "Núcleo central", loads["minimum"], 0, "kPa", True)
    r.rows[-1]["detail"] += " · " + loads["minimumCase"]
    if loads["minimum"] < 0:
        r.pending(
            "Contacto parcial",
            SOIL,
            "Recalcular la distribución de presiones antes de dimensionar la zapata.",
        )
        return
    q = loads["ultimate"]
    ds = []
    for k, axis in enumerate("XY"):
        g = grid["grids"].get(axis + " inferior")
        if not g:
            r.check("Malla inferior", BASE, False, "Falta acero en " + axis)
            return
        d = w["size"][2] * 1000 - g["z"]
        ds.append(d)
        span = (w["size"][k] - p["size"][k]) / 2
        steel = g["provided"]
        block = steel * FY / (0.85 * fc * 1000)
        if d <= 0 or block > 0.30 * d or span <= 0:
            r.check("Sección de zapata", BASE, False, "Revisar voladizo, peralte y ductilidad en " + axis)
            return
        r.bound(
            "Flexión en cara " + axis,
            "ACI 13 y 22.3",
            q * span**2 / 2,
            0.90 * steel * FY * (d - block / 2) / 1e6,
            "kN m/m",
        )
        r.bound(
            "Cortante unidireccional " + axis,
            "ACI 22.5",
            q * max(0, span - d / 1000),
            0.75 * 0.17 * sqrt(fc) * d,
            "kN/m",
        )
    l, b = sorted(p["size"][:2], reverse=True)
    d = min(ds) / 1000
    if any(w["size"][i] - p["size"][i] <= d for i in range(2)):
        r.check("Perímetro interior", PUNCH, False, "Se interrumpe el perímetro crítico a d/2")
        return
    u = 2 * (l + b + 2 * d)
    cap = 0.75 * min(0.33, 0.17 * (1 + 2 * b / l), 0.083 * (2 + 40 * d / u)) * sqrt(fc) * u * d * 1000
    demand = q * (w["size"][0] * w["size"][1] - (l + d) * (b + d))
    r.bound("Punzonamiento directo", PUNCH, demand, cap, "kN")
    r.pending(
        "Cimentación y terreno",
        SOIL,
        "Revisar combinaciones de servicio laterales, capacidad sísmica, vuelco, deslizamiento, asentamientos, vigas de amarre y punzonamiento con momento.",
    )


def attached(model, p):
    n = model["nodes"][p["base"]]
    if n["support"] != "FIXED" or n["members"] != [p["name"]] or abs(n["xyz"][2] - p["lo"][2]) > 1e-5:
        raise ValueError("Se requiere un muro continuo con base empotrada individual")
    if not n.get("footing"):
        return None
    w = next(v for v in model["parts"] if v["name"] == n["footing"])
    if (
        any(abs(w["center"][i] - p["center"][i]) > 1e-5 or w["size"][i] <= p["size"][i] for i in range(2))
        or abs(w["hi"][2] - p["lo"][2]) > 1e-5
        or sum(n.get("footing") == w["name"] for n in model["nodes"]) != 1
    ):
        raise ValueError("Zapata compartida, excéntrica o con contacto incompleto")
    return w


def overlaps(w, other):
    return all(min(w["hi"][i], other["hi"][i]) - max(w["lo"][i], other["lo"][i]) > 1e-5 for i in range(3))


def size_pad(p, c, q, name, others):
    """Search by volume on a 200 mm plan grid. No soil data inferred from seismic site class."""
    a = c["u"]
    soil = c["options"]["soil"]
    minimum = ceil((c["options"]["embed"] + 150) / 100)
    sizes = sorted(
        (i * j * k, i / 5, j / 5, k / 10)
        for i in range(ceil(c["width"] / 200) + 6, min(51, ceil(c["width"] / 200) + 19))
        for j in range(9, 31)
        for k in range(minimum, min(minimum + 8, 21))
    )
    x, y, z = p["center"][:2] + [p["lo"][2]]
    for _, L, B, H in sizes:
        loads = pressure(q["base"], L, B, H, p["density"])
        if loads["service"] > soil or loads["minimum"] < 0:
            continue
        xw, yw = (B, L) if a else (L, B)
        w = steel_topology.prism(
            "beam", name, "Cimentación", [x - xw / 2, y - yw / 2, z - H], [x + xw / 2, y + yw / 2, z]
        )
        w.update(kind="IfcFooting", fc=p["fc"], density=p["density"])
        if any(
            overlaps(w, v)
            or (
                v["kind"] == "IfcFooting"
                and all(min(w["hi"][i], v["hi"][i]) - max(w["lo"][i], v["lo"][i]) > -0.05 for i in range(3))
            )
            for v in others
        ):
            continue
        grid = mesh(p, c, w, [xw, yw, H], loads)
        if grid:
            return w, grid
    raise ValueError(
        "Sin zapata aislada viable. Revisar contacto, q admisible, armado, espacio y alternativa combinada."
    )


def mesh(p, c, w, size, loads):
    xw, yw, H = size
    name = w["name"]
    soil = c["options"]["soil"]
    # Concrete and steel are checked again using actual pitch and effective depth.
    for d in (16, 18, 20, 22, 25):
        if 1000 * H <= 75 + 2 * d:
            continue
        options = dict(foot_upper=1, mesh_x=d, mesh_y=d, pitch_x=200, pitch_y=200)
        for key, extent, axis in zip("xy", (xw, yw), (0, 1)):
            moment = loads["ultimate"] * ((extent - p["size"][axis]) / 2) ** 2 / 2
            options["as_bot_" + key] = ceil(moment * 1e6 / (0.90 * FY * 0.85 * (1000 * H - 75 - 2 * d)))
        try:
            grid = reinforcement.layout(w, options)
        except ValueError:
            continue
        r = Review(name)
        mats(r, grid, w["fc"], [p])
        check(r, p, c, dict(w, size=size), grid, soil, loads)
        if all(row["state"] != "FUERA" for row in r.rows):
            return grid
