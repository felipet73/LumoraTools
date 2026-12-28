"""Orthogonal building topology and conservative slab-to-frame load paths (m, kN).
Coordinates are in the common building axes, not viewport coordinates.
"""

from itertools import combinations
from math import isfinite, prod
from uuid import NAMESPACE_URL, uuid5

from .structural_loads import USES, checked

BEAM, COLUMN, SLAB, FOOTING = "IfcBeam", "IfcColumn", "IfcSlab", "IfcFooting"
WALL = "IfcWall"
VERTICAL = (COLUMN, WALL)
LOADS = ("dead", "live", "roof", "hail", "rain")


def identity(*parts):
    return uuid5(NAMESPACE_URL, "lumora/frame/1/" + "/".join(map(str, parts))).hex


def _volume(parts):
    """Disjoint volume for self-weight. Slab wins over column, then beam."""

    def subtract(piece, other):
        low, high = piece
        a = [max(x, y) for x, y in zip(low, other["lo"])]
        b = [min(x, y) for x, y in zip(high, other["hi"])]
        if any(x >= y for x, y in zip(a, b)):
            yield piece
            return
        low, high = list(low), list(high)
        for k in range(3):
            if low[k] < a[k]:
                upper = high.copy()
                upper[k] = a[k]
                yield low.copy(), upper
                low[k] = a[k]
            if high[k] > b[k]:
                lower = low.copy()
                lower[k] = b[k]
                yield lower, high.copy()
                high[k] = b[k]

    ordered = sorted(parts, key=lambda p: ([SLAB, COLUMN, WALL, BEAM].index(p["kind"]), p["name"]))
    from .frame_surface import cutouts

    previous = []
    for p in ordered:
        boxes = [(p["lo"], p["hi"])]
        if p.get("shell"):
            for hole in cutouts(p):
                boxes = [piece for box in boxes for piece in subtract(box, hole)]
        solid = [dict(lo=a,hi=b,name=p["name"]) for a,b in boxes]
        for other in previous:
            if any(p["hi"][k] <= other["lo"][k] or p["lo"][k] >= other["hi"][k] for k in range(3)):
                continue
            if p["kind"] == SLAB and any(all(lo[k] < other["hi"][k] and hi[k] > other["lo"][k]
                                              for k in range(3)) for lo,hi in boxes):
                raise ValueError("Losas superpuestas · " + other["name"] + " / " + p["name"])
            boxes = [piece for b in boxes for piece in subtract(b, other)]
        previous.extend(solid)
        p["volume"] = sum(prod(y - x for x, y in zip(lo, hi)) for lo, hi in boxes)
        if p["volume"] < 1e-8:
            raise ValueError("Volumen duplicado · " + p["name"])


def _nearest(x, targets, label):
    # Values are eligible only inside the actual bearing face or the user tolerance.
    choices = sorted(set((abs(y - x), y) for y, r in targets if abs(y - x) <= r + 1e-8))
    if len(choices) > 1 and abs(choices[0][0] - choices[1][0]) < 1e-7:
        raise ValueError("Conexión ambigua · " + label)
    return choices[0][1] if choices else x


def _axes(parts, tol):
    beams = [p for p in parts if p["kind"] == BEAM]
    cols = [p for p in parts if p["kind"] in VERTICAL]
    slabs = [p for p in parts if p["kind"] == SLAB]
    for p in parts:
        p["size"] = [round(b - a, 6) for a, b in zip(p["lo"], p["hi"])]
        p["center"] = [round((a + b) / 2, 6) for a, b in zip(p["lo"], p["hi"])]
    # Use the floor top as the analytical level, including downstand beams.
    for p in beams:
        if abs(p["size"][0] - p["size"][1]) < tol:
            raise ValueError("Eje de viga ambiguo · " + p["name"])
        k = int(p["size"][1] > p["size"][0])
        p["axis"] = k
        p["level"] = _nearest(
            p["hi"][2],
            [
                (s["hi"][2], s["size"][2] + tol)
                for s in slabs
                if all(s["lo"][i] - tol <= p["hi"][i] and s["hi"][i] + tol >= p["lo"][i] for i in (0, 1))
            ],
            p["name"],
        )
    # Canonical coordinates prevent chains of near matches from closing large gaps.
    for axis in range(3):
        groups = []
        for p in sorted(cols + beams + slabs, key=lambda a: (0 if a["kind"] in VERTICAL else 1, a["name"])):
            if axis == 2:
                key = "level" if p["kind"] == BEAM else None
                if p["kind"] in VERTICAL:
                    continue
                v = p[key] if key else p["hi"][2]
            else:
                if p["kind"] == SLAB or p.get("axis") == axis:
                    continue
                v = p["center"][axis]
            target = _nearest(v, groups, p["name"])
            if target == v:
                groups.append((v, tol))
            if axis == 2:
                p["level"] = target
            else:
                p["center"][axis] = target
    for p in cols:
        p["axis"] = 2
        p["ends"] = []
        for v in (p["lo"][2], p["hi"][2]):
            levels = [
                (b["level"], tol + max(0, b["level"] - b["lo"][2]) if v <= b["level"] else tol)
                for b in beams
                if all(
                    b["lo"][j] - tol - p["size"][j] / 2
                    <= p["center"][j]
                    <= b["hi"][j] + tol + p["size"][j] / 2
                    for j in (0, 1)
                )
            ]
            levels.extend((s["level"], tol + (s["size"][2] if v <= s["level"] else 0))
                          for s in slabs if s.get("shell") and all(
                              s["lo"][j]-tol <= p["center"][j] <= s["hi"][j]+tol for j in (0,1)))
            p["ends"].append(_nearest(v, levels, p["name"]))
    joints = []
    for p in sorted(cols, key=lambda c: c["ends"][0]):
        p["ends"] = [_nearest(v, joints, p["name"]) for v in p["ends"]]
        joints.extend((v, tol) for v in p["ends"])
    for b in beams:
        k = b["axis"]
        j = 1 - k
        b["center"][2] = b["level"]
        targets = [
            (c["center"][k], c["size"][k] / 2 + tol)
            for c in cols
            if c["ends"][0] <= b["level"] <= c["ends"][1] and c["center"][j] == b["center"][j]
        ]
        targets += [
            (p["center"][k], p["size"][k] / 2 + tol)
            for p in beams
            if p["axis"] == j
            and p["level"] == b["level"]
            and p["lo"][j] - b["size"][j] / 2 - tol <= b["center"][j] <= p["hi"][j] + b["size"][j] / 2 + tol
        ]
        b["ends"] = [_nearest(x[k], targets, b["name"]) for x in (b["lo"], b["hi"])]
    lines = cols + beams
    for k in (0, 1):
        joins = []
        for b in sorted((x for x in beams if x["axis"] == k), key=lambda x: x["ends"][0]):
            b["ends"] = [_nearest(v, joins, b["name"]) for v in b["ends"]]
            joins.extend((v, tol) for v in b["ends"])
    for p in lines:
        if p["ends"][1] - p["ends"][0] <= tol:
            raise ValueError("Barra demasiado corta · " + p["name"])
        p["cuts"] = set(p["ends"])
    for a, b in combinations(lines, 2):
        i, j = a["axis"], b["axis"]
        if any(a["center"][k] != b["center"][k] for k in range(3) if k not in (i, j)):
            continue
        if i == j:
            if min(a["ends"][1], b["ends"][1]) - max(a["ends"][0], b["ends"][0]) > 1e-7:
                raise ValueError("Ejes superpuestos · " + a["name"] + " / " + b["name"])
            continue
        x, y = b["center"][i], a["center"][j]
        if a["ends"][0] <= x <= a["ends"][1] and b["ends"][0] <= y <= b["ends"][1]:
            a["cuts"].add(x)
            b["cuts"].add(y)
    for col in cols:
        for slab in slabs:
            z = slab["level"]
            if (slab.get("shell") and col["ends"][0] < z < col["ends"][1]
                    and all(slab["lo"][k]-tol <= col["center"][k] <= slab["hi"][k]+tol for k in (0,1))):
                col["cuts"].add(z)
    return lines, slabs


def _supports(nodes, cols, feet, tol, assume, warnings):
    used = set()
    unconfirmed = []
    lowest = min(n["xyz"][2] for n in nodes)
    for p in cols:
        node = nodes[p["base"]]
        x, y, z = node["xyz"]
        matches = [
            f
            for f in feet
            if f["lo"][0] - tol <= x <= f["hi"][0] + tol
            and f["lo"][1] - tol <= y <= f["hi"][1] + tol
            and f["lo"][2] - tol <= z <= f["hi"][2] + tol
        ]
        if len(matches) > 1:
            raise ValueError("Dos zapatas en " + p["name"])
        mode = p.get("support", "AUTO")
        if matches:
            f = matches[0]
            used.add(f["name"])
            node["footing"] = f["name"]
            if mode == "AUTO":
                mode = f.get("support", "AUTO")
            if mode == "AUTO":
                mode = "FIXED"
            if not p.get("surface") and max(abs(x - f["center"][0]), abs(y - f["center"][1])) > tol:
                warnings.append(f["name"] + " · apoyo excéntrico, revisar cimentación")
        if mode == "AUTO" and assume and z == lowest:
            mode = "FIXED"
            warnings.append(p["name"] + " · empotramiento inferior supuesto sin zapata")
        if mode == "AUTO" and not p.get("surface") and len(node["members"]) == 1:
            unconfirmed.append(p["name"])
        if mode in ("FIXED", "PIN"):
            if node["support"] and node["support"] != mode:
                raise ValueError("Apoyos incompatibles · " + p["name"])
            node["support"] = mode
    for f in feet:
        if f["name"] not in used:
            raise ValueError("Zapata sin columna · " + f["name"])
    if not any(n["support"] for n in nodes):
        raise ValueError("Sin apoyos. Revisa zapatas o define la base de columnas.")
    pending = [0]
    visited = set()
    while pending:
        i = pending.pop()
        if i in visited:
            continue
        visited.add(i)
        pending.extend(nodes[i]["neighbors"])
    if len(visited) != len(nodes):
        n = next(n for i, n in enumerate(nodes) if i not in visited)
        raise ValueError("Conjunto desconectado · " + n["members"][0])
    if unconfirmed:
        raise ValueError(
            "Base libre sin confirmar · " + unconfirmed[0] + ". Define el apoyo o elige Sin apoyo."
        )
    for n in nodes:
        n.pop("neighbors")
        plate = n.pop("_plate", False)
        if not plate and not n["support"] and len(n["members"]) == 1:
            warnings.append("Extremo libre · " + n["members"][0] + " en " + str(n["xyz"]))


def _panels(slab, bars, tol):
    """Split rectangular bays at complete bearing lines, including T intersections."""
    z = slab["level"]
    edges = [b for b in bars if b["axis"] != 2 and b["start"][2] == z]

    def edge(axis, pos, left, right):
        return sorted(
            (
                b
                for b in edges
                if b["axis"] == axis
                and b["start"][1 - axis] == pos
                and b["end"][axis] > left + 1e-7
                and b["start"][axis] < right - 1e-7
            ),
            key=lambda b: b["start"][axis],
        )

    def full(axis, pos, left, right):
        start = left
        for b in edge(axis, pos, left, right):
            if b["start"][axis] > start + 1e-7:
                return False
            start = b["end"][axis]
        return start >= right - 1e-7

    bounds = []
    for k in (0, 1):
        choices = [
            (b["start"][k], tol + b["b"] / 2)
            for b in edges
            if b["axis"] == 1 - k
            and b["end"][1 - k] > slab["lo"][1 - k]
            and b["start"][1 - k] < slab["hi"][1 - k]
        ]
        bounds.append([_nearest(v[k], choices, slab["name"]) for v in (slab["lo"], slab["hi"])])
    if any(r - l <= tol for l, r in bounds):
        raise ValueError("Contorno ambiguo · " + slab["name"])
    factor = slab["size"][0] * slab["size"][1] / prod(r - l for l, r in bounds)
    todo = [bounds]
    while todo:
        box = todo.pop()
        inside = False
        cut = None
        for k in (0, 1):
            for pos in sorted({b["start"][1 - k] for b in edges if b["axis"] == k}):
                if not box[1 - k][0] < pos < box[1 - k][1]:
                    continue
                if edge(k, pos, *box[k]):
                    inside = True
                if full(k, pos, *box[k]) or (slab.get("voids") and edge(k,pos,*box[k])):
                    cut = (1 - k, pos)
                    break
            if cut:
                break
        if cut:
            j, pos = cut
            for pair in ([box[j][0], pos], [pos, box[j][1]]):
                sub = box.copy()
                sub[j] = pair
                todo.append(sub)
            continue
        if inside:
            raise ValueError("Viga interior parcial en " + slab["name"] + ". Divide la losa en paños.")
        if slab.get("membrane") or slab.get("shell"):
            slab.setdefault("panels", []).append(box)
        if slab.get("shell"):
            continue
        sides = [all(full(k, v, *box[k]) for v in box[1 - k]) for k in (0, 1)]
        spans = [r - l for l, r in box]
        mode = slab.get("distribution", "AUTO")
        if mode == "AUTO":
            if all(sides) and max(spans) / min(spans) <= 2:
                mode = "TWO"
            elif any(sides):
                mode = "Y" if sides[0] and (not sides[1] or spans[0] >= spans[1]) else "X"
        axes = {"Y": [0], "X": [1], "TWO": [0, 1]}.get(mode)
        if not axes or not all(sides[k] for k in axes):
            raise ValueError(slab["name"] + " · faltan vigas opuestas continuas en el paño " + str(box))
        for k in axes:
            left, right = box[k]
            half = spans[1 - k] / 2
            width = min(half, (right - left) / 2)
            for side, v in enumerate(box[1 - k]):
                for b in edge(k, v, left, right):
                    u = max(left, b["start"][k])
                    w = min(right, b["end"][k])
                    cuts = (
                        [u]
                        + sorted({t for t in (left + width, right - width) if u < t < w and mode == "TWO"})
                        + [w]
                    )
                    for x, y in zip(cuts, cuts[1:]):
                        if y - x < 1e-8:
                            continue
                        a, c = [min(t - left, right - t, half) if mode == "TWO" else half for t in (x, y)]
                        poly = [
                            [t, v + (1 - 2 * side) * d] if k == 0 else [v + (1 - 2 * side) * d, t]
                            for t, d in ((x, 0), (y, 0), (y, c), (x, a))
                        ]
                        b["patches"].append(
                            dict(
                                slab=slab["name"],
                                mode=mode,
                                polygon=poly,
                                area=(y - x) * (a + c) * factor / 2,
                                segment=[x - b["start"][k], y - b["start"][k], a * factor, c * factor],
                            )
                        )


def generate(parts, tol=0.01, assume=False, *, refinement=None, node_limit=400, bearings=False, grading=0):
    if not 1 <= node_limit <= 50000:
        raise ValueError("Límite de nudos fuera de rango")
    checked(tol, "tolerancia", 0.0001, 0.10)
    if not 1 <= len(parts) <= 800:
        raise ValueError("Se necesitan de 1 a 800 piezas estructurales")
    if len({p["name"] for p in parts}) != len(parts):
        raise ValueError("Nombres de pieza repetidos")
    parts = [dict(p) for p in sorted(parts, key=lambda p: p["name"])]
    warnings = []
    if any(p.get("openings") and not p.get("shell") for p in parts):
        warnings.append(
            "Vanos físicos · barras, masas, planos y armado de referencia bruta. Analiza el muro neto en Hormigón armado → Elementos finitos."
        )
    for p in parts:
        if p.get("voids") and (not p.get("shell") or p["kind"] != SLAB):
            raise ValueError("Los recortes requieren una losa de lámina")
        if p.get("shell") and p["kind"] not in (SLAB, WALL):
            raise ValueError("Selecciona una losa o un muro para crear láminas")
        if p["kind"] not in (BEAM, *VERTICAL, SLAB, FOOTING):
            raise ValueError("Clase incompatible · " + p["name"])
        if not all(isfinite(v) for v in p["lo"] + p["hi"]) or any(
            y - x < 0.02 for x, y in zip(p["lo"], p["hi"])
        ):
            raise ValueError("Dimensiones no válidas · " + p["name"])
        checked(p.get("density", 24.0), "peso específico", 20, 26)
        checked(p.get("fc", 28.0), "f’c", 21, 55)
        if p.get("fixed", 0) and p["kind"] in (SLAB, FOOTING):
            raise ValueError("Carga directa fuera de alcance · " + p["name"])
        if p["kind"] != SLAB and (any(p.get(k) for k in LOADS) or p.get("usage", "CUSTOM") != "CUSTOM"):
            raise ValueError("Asigna las cargas superficiales a la losa en vez de " + p["name"])
    lines, slabs = _axes(parts, tol)
    if not lines:
        raise ValueError("Sin vigas ni columnas")
    _volume([p for p in parts if p["kind"] != FOOTING])
    nodes = []
    index = {}
    bars = []

    def joint(xyz):
        key = tuple(xyz)
        if key not in index:
            if len(nodes) >= node_limit:
                raise ValueError(f"Máximo de {node_limit} nudos por modelo")
            index[key] = len(nodes)
            nodes.append(
                dict(
                    xyz=xyz,
                    support=None,
                    members=[],
                    neighbors=[],
                    id=identity("node", *(round(v * 1e6) for v in key)),
                )
            )
        return index[key]

    advanced = refinement is not None or any(p.get("shell") and (p["kind"] == WALL or p.get("voids")) for p in parts)
    for p in lines:
        if p.get("shell"):
            p.pop("cuts")
            checked(p.get("fixed",0), "carga directa")
            continue
        k = p["axis"]
        cuts = sorted(p.pop("cuts"))
        for a, c in zip(cuts, cuts[1:]):
            if c - a <= tol:
                raise ValueError("Nudos casi coincidentes · " + p["name"])
            start = p["center"].copy()
            start[k] = a
            end = start.copy()
            end[k] = c
            i, j = joint(start), joint(end)
            for n, o in ((i, j), (j, i)):
                nodes[n]["members"].append(p["name"])
                nodes[n]["neighbors"].append(o)
            if k == 2 and a == cuts[0]:
                p["base"] = i
            b, h = (p["size"][1], p["size"][0]) if k == 2 else (p["size"][1 - k], p["size"][2])
            bars.append(
                dict(
                    i=i,
                    j=j,
                    axis=k,
                    start=start,
                    end=end,
                    name=p["name"],
                    length=c - a,
                    b=b,
                    h=h,
                    patches=[],
                    id=identity("bar", nodes[i]["id"], nodes[j]["id"]),
                    fc=p.get("fc", 28.0),
                    weight=p["volume"] * p.get("density", 24.0) / (cuts[-1] - cuts[0]),
                    extra=checked(p.get("fixed", 0), "carga directa"),
                    top=c == cuts[-1],
                )
            )
            if p["kind"] == WALL:
                bars[-1]["wall"] = True
            if p.get("eccentricity") or p.get("released"):
                if p["kind"] not in (BEAM, COLUMN):
                    raise ValueError("Los brazos y rótulas requieren una viga o columna")
                y, z = p.get("eccentricity", (0, 0))
                if not all(isfinite(v) and abs(v) <= 5 for v in (y, z)):
                    raise ValueError("Revisa la excentricidad en metros")
                if y or z:
                    bars[-1]["offset"] = ([0, y, z], [-y, 0, z], [-z, y, 0])[k]
                releases = p.get("released", [])
                if any(type(d) is not int or d not in (4, 5, 10, 11) for d in releases):
                    raise ValueError("Solo se admiten liberaciones locales My y Mz en I y J")
                active = sorted({d for d in releases if (a == cuts[0] if d < 6 else c == cuts[-1])})
                if active:
                    bars[-1]["released"] = active
    if any(b.get("wall") for b in bars):
        warnings.append(
            "Muros de corte como barras equivalentes centradas con deformación por cortante. Revisar diafragma, torsión, sistema sísmico, R, cimentación y armado con un modelo de superficie."
        )
    surfaces = {}
    for s in slabs:
        s.pop("panels", None)
        _panels(s, bars, tol)
        loads = [checked(s.get(key, 0), key) for key in LOADS]
        loads[0] += s["size"][2] * s.get("density", 24.0)
        name, minimum, point = USES.get(s.get("usage"), ("", 0, 0))
        loads[1] = max(loads[1], minimum)
        if point:
            warnings.append(f"{s['name']} · comprobar {point:g} kN concentrados por separado")
        area = s["volume"]/s["size"][2] if s.get("voids") else s["size"][0]*s["size"][1]
        assigned = sum(t["area"] for b in bars for t in b["patches"] if t["slab"] == s["name"])
        if not s.get("shell") and abs(area - assigned) > 1e-6 * area:
            raise ValueError("Error de reparto · " + s["name"])
        surfaces[s["name"]] = dict(
            area=area, loads=loads, storage=s.get("usage") in ("LIGHT", "HEAVY"), level=s["level"]
        )
    cells, supports = [], []
    if advanced:
        from .frame_surface import mesh as conform
        cells, supports = conform(parts,surfaces,bars,nodes,joint,identity,tol,refinement,bearings,grading)
    elif any(s.get("shell") for s in slabs):
        from .frame_shell import mesh
        cells = mesh(slabs, surfaces, bars, nodes, joint, identity, tol)
    if cells:
        # Reintegrate neighbouring tributary strips on the new beam segments.
        for s in slabs:
            if not s.get("shell"):
                s.pop("panels", None)
                _panels(s, bars, tol)
    _supports(
        nodes,
        [p for p in lines if p["axis"] == 2 and not p.get("shell")] + supports,
        [p for p in parts if p["kind"] == FOOTING],
        tol,
        assume,
        warnings,
    )
    if not slabs:
        warnings.append("Sin losas · revisa las cargas directas" if cells else "Sin losas · solo se consideran cargas de barras")
    for b in bars:
        b["area"] = sum(t["area"] for t in b["patches"])
    model = dict(nodes=nodes, bars=bars, slabs=surfaces, warnings=warnings, parts=parts)
    if cells:
        model["shells"] = cells
        if bearings:
            from .frame_bearing import connect
            connect(model)
    return model


def world(model, xyz):
    x, y, z = xyz
    c, s = model.get("basis", (1.0, 0.0))
    return [c * x - s * y, s * x + c * y, z]
