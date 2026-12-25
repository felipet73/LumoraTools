"""Physical U bars and footing mesh. Analytical members are separate and hidden."""

from math import cos, sin, pi
from mathutils import Vector

from .metal_scene import X, Y, Z, material
from .metal_foundation import COVER


def loop(kit, top, h, pin, mat):
    x, y = pin["center"]
    A, B = (X, Y) if pin["axis"] == 0 else (Y, X)
    r = h["radius"]
    bend = h["crown"] + r
    facets = 16
    path = [(0, h["end"])] + [(pi * i / 24, bend) for i in range(25)] + [(pi, h["end"])]
    points, faces = [], []
    for angle, depth in path:
        radial = -B * cos(angle) + Z * sin(angle)
        for j in range(facets):
            t = 2 * pi * j / facets
            p = radial * r - Z * depth + (radial * cos(t) + A * sin(t)) * h["diameter"] / 2
            points.append(p / 1000)
    for k in range(0, len(points) - facets, facets):
        for i in range(facets):
            j = (i + 1) % facets
            faces.append((k + i, k + j, k + j + facets, k + i + facets))
    faces.extend([tuple(range(facets)), tuple(range(len(points) - facets, len(points)))])
    return kit.part(
        "Horquilla de anclaje",
        points,
        faces,
        top + (X * x + Y * y) / 1000,
        mat,
        "IfcReinforcingBar",
        0,
        smooth=True,
    )


def joint(kit, loc, r):
    # Closed sphere, Z axis. The joint is a diagram marker, not fabricated steel.
    n = 24
    points = [(0, 0, -r)]
    faces = []
    for j in range(1, 12):
        angle = pi * (j / 12 - 0.5)
        for i in range(n):
            t = 2 * pi * i / n
            points.append((r * cos(t) * cos(angle), r * sin(t) * cos(angle), r * sin(angle)))
            k = 1 + (j - 1) * n
            a, b = k + i, k + (i + 1) % n
            faces.append((a, b, b - n, a - n) if j > 1 else (0, a, b))
            if j == 11:
                faces.append((a, b, k + n))
    points.append((0, 0, r))
    return kit.part("Zona nodal", points, faces, loc, kit.satin, "IfcBuildingElementProxy", 0, smooth=True)


def build(kit, base, top, pending, shared=False):
    if not hasattr(kit, "hairpin"):
        kit.hairpin = material(
            "Horquillas · latón de identificación", (0.85, 0.42, 0.065), 0.62, 0.27, 0.00013, 710
        )
        kit.strut = material("Compresión · coral", (0.97, 0.105, 0.036), 0.18, 0.28)
        kit.tension = material("Tracción · turquesa", (0.015, 0.62, 0.77), 0.22, 0.28)
    f = base["foundation"]
    hp, pad = f["hairpins"], f["pad"]
    if "pins" in hp and (shared or not hp["embed"] or "grid" in pad):
        for i, pin in enumerate(hp["pins"], 1):
            ob = loop(kit, top, hp, pin, pending if hp["peak"] > 1 else kit.hairpin)
            ob["Horquilla_mm"] = hp["diameter"]
            ob["Anclaje_asociado"] = pin.get("anchor", i)
            ob["Utilizacion"] = pin["tension"] / hp["capacity"]
            ob["Apoyo"] = base["name"]
            ob["Traccion_kN"] = pin["tension"] / 1000
            ob["Caso"] = pin["case"]
            ob["Ld_mm"] = hp["ld"]
    if base.get("transfer", {}).get("stm"):
        fan = base["transfer"]["stm"]["fan"]
        nodes = [top + Vector(q) / 1000 for q in fan["nodes"]]
        for i, node in enumerate(nodes):
            ob = joint(kit, node, 0.035 if not i else 0.023)
            ob["Nudo"] = i
            ob["Apoyo"] = base["name"]
            ob["Caso"] = fan["case"]
            ob["Anclaje_asociado"] = fan["anchor"]
            ob["Fz_kN"] = fan["tension"] / 1000 * (1 if i == 0 else -0.25 if i > 4 else 0)
            ob["Abanico_3D"] = True
            ob.hide_viewport = ob.hide_render = True
        for bar in fan["bars"]:
            i, j = bar["a"], bar["b"]
            compression = bar["force"] < 0
            ob = kit.rod(
                ("Biela" if compression else "Tirante") + f" {i}–{j} · {bar['force'] / 1000:+.1f} kN",
                nodes[i],
                nodes[j],
                0.014 if compression else 0.009,
                kit.strut if compression else kit.tension,
                24,
                "IfcBuildingElementProxy",
            )
            ob["Apoyo"] = base["name"]
            ob["Caso"] = fan["case"]
            ob["Anclaje_asociado"] = fan["anchor"]
            ob["Axial_kN"] = bar["force"] / 1000
            ob["Abanico_3D"] = True
            ob.hide_viewport = ob.hide_render = True
    if shared or "grid" not in pad:
        return
    kit.collection("Zapata · " + base["name"] + (" · revisar" if f["error"] else ""))
    L, h = pad["side"] / 1000, pad["thickness"] / 1000
    bottom = top - Z * (base["cage"]["depth"] / 1000 + h)
    footing = kit.box("Zapata aislada", bottom + Z * h / 2, (L, L, h), kit.concrete, "IfcFooting")
    footing["lumora_cover"] = True
    footing["Apoyo"] = base["name"]
    footing["Estado"] = f["error"] or "Prediseño para revisión"
    footing["Presion_max_kPa"] = pad["qMax"]
    grid = pad["grid"]
    r = grid["diameter"] / 2000
    reach = L / 2 - COVER / 1000
    for layer, (axis, other) in enumerate(((X, Y), (Y, X))):
        for i in range(grid["count"]):
            p = (
                bottom
                + Z * (COVER / 1000 + (1 + 2 * layer) * r)
                + other * (i * grid["pitch"] / 1000 - reach + r)
            )
            ob = kit.rod(
                "Parrilla · " + "XY"[layer],
                p - axis * reach,
                p + axis * reach,
                r,
                kit.tie,
                16,
                "IfcReinforcingBar",
            )
            ob["Parrilla_mm"] = grid["diameter"]
            ob["Apoyo"] = base["name"]
    kit.collection("Modelo analítico · " + base["name"])
    stm = pad["stm"]
    origin = bottom + Z * (h - grid["lever"] / 1000)
    nodes = [origin + Vector(node) / 1000 for node in stm["nodes"]]
    for i, node in enumerate(nodes):
        force = stm["reactions"][i - 1] if i else -sum(stm["reactions"])
        ob = joint(kit, node, L * (0.024 if i else 0.032))
        ob["lumora_stm"] = True
        ob["Apoyo"] = base["name"]
        ob["Nudo"] = i
        ob["Tipo_nudo"] = "CTT" if i else "CCC"
        ob["Fz_kN"] = force / 1000
        ob["Caso"] = stm["case"]
        ob.name = f"Nudo {i} · {force / 1000:+.1f} kN · " + base["name"]
        ob.hide_viewport = ob.hide_render = True
    for bar in stm["bars"]:
        i, j = bar["a"], bar["b"]
        comp = bar["force"] < 0
        ob = kit.rod(
            ("Biela " if comp else "Tirante ") + f"{i}–{j} · {bar['force'] / 1000:+.1f} kN",
            nodes[i],
            nodes[j],
            L * (0.014 if comp else 0.009),
            kit.strut if comp else kit.tension,
            24,
            "IfcBuildingElementProxy",
        )
        ob["lumora_stm"] = True
        ob["Apoyo"] = base["name"]
        ob["Caso"] = stm["case"]
        ob["Axial_kN"] = bar["force"] / 1000
        ob.hide_viewport = ob.hide_render = True
    return bottom + Z * (0.68 * h), max(L, 1.55 * h)
