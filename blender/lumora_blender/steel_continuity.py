"""Stacked rectangular columns. Grid coordinates in metres, detailing in mm.

One physical bar belongs to the storey where it starts. The analytical section
of each traversed column retains its original reinforcement, including at laps.
"""

from collections import defaultdict
from math import atan2, ceil, degrees, dist, isfinite, sqrt
from . import steel_checks as checks, reinforcement as steel, steel_detail as detail
from .steel_shapes import centrelength

REF = "NEC-SE-HM 3.4.7 · ACI 18.7.4 y 25.5"
JOINT = "NEC-SE-HM 4.3.4 · ACI 18.7.5 y 18.8.3"


def stacks(parts):
    """Connected components, including ambiguous branches that must stay together."""
    columns = [p for p in parts if p["kind"] == "IfcColumn"]
    graph = {p["name"]: set() for p in columns}
    by_name = {p["name"]: p for p in columns}
    for i, p in enumerate(columns):
        for q in columns[:i]:
            if not all(min(p["hi"][k], q["hi"][k]) - max(p["lo"][k], q["lo"][k]) > 1e-6 for k in (0, 1)):
                continue
            # Include small concrete gaps in the component so we can flag them.
            if min(p["hi"][2], q["hi"][2]) + 0.05 >= max(p["lo"][2], q["lo"][2]):
                graph[p["name"]].add(q["name"])
                graph[q["name"]].add(p["name"])
    seen = set()
    for n in sorted(graph):
        if n in seen:
            continue
        todo = [n]
        group = []
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            group.append(by_name[name])
            todo.extend(graph[name])
        yield sorted(group, key=lambda p: (p["lo"][2], p["name"]))


def connected(group, cages):
    for i, p in enumerate(group):
        n = p["name"]
        if n not in cages:
            raise ValueError(n + " · falta jaula")
        c = cages[n]
        if not c["lifts"]:
            raise ValueError(n + " · configura los ganchos sísmicos antes de unir")
        if c["options"]["lap"] or c["options"]["physical"] or (i and c["options"]["starters"]):
            raise ValueError(n + " · conserva empalmes o arranques existentes, revisa su trazado")
        if i:
            lower = group[i - 1]
            if abs(lower["hi"][2] - p["lo"][2]) > 1e-6:
                raise ValueError(n + " · hueco, solape o encuentro ambiguo")
            if any(abs(p[face][k] - lower[face][k]) > 1e-6 for face in ("lo", "hi") for k in (0, 1)):
                raise ValueError(n + " · cambio de eje o sección, requiere transición")
            below = cages[lower["name"]]
            if (
                c["bars"] != below["bars"]
                or c["options"]["tie"] != below["options"]["tie"]
                or c["cover"] != below["cover"]
            ):
                raise ValueError(n + " · barras, estribos o recubrimientos incompatibles")


def offset(c, i):
    _, d, x, y = c["bars"][i]
    if i >= 2 * c["options"]["faces"]:
        return (d if x < c["width"] / 2 else -d), 0
    return 0, (d if y < c["depth"] / 2 else -d)


def continuation(x, y, a, b, d, dx, dy):
    # Same in-contact splice and 1:6 offset as in steel_detail.longitudinal.
    line = [(x + dx, y + dy, a)]
    for j in range(9):
        t = j / 8
        f = 1 - 8 * t * t / 3 if t < 0.25 else 8 * (1 - t) ** 2 / 3 if t > 0.75 else (7 - 8 * t) / 6
        line.append((x + dx * f, y + dy * f, b + 8 * d * t))
    return line


def side(c, i):
    # Walk the perimeter to separate alternate bars into equal areas.
    f = c["options"]["faces"]
    n = c["options"]["side"]
    if i < f:
        return i % 2
    if i < 2 * f:
        return (2 * f + n - 1 - i + f) % 2
    j, right = divmod(i - 2 * f, 2)
    return (f + j if right else len(c["bars"]) - 1 - j) % 2


def scheme(group, cages, beams, stock):
    """Greedy farthest admissible cut, staggered by perimeter group. Fail closed."""
    connected(group, cages)
    names = [p["name"] for p in group]
    first = cages[names[0]]
    if len(names) > 1 and any(not closure(cages[n]) for n in names):
        raise ValueError("Falta confirmar la geometría de los cierres.")
    last = cages[names[-1]]
    d = first["options"]["vertical_d"]
    bottom = group[0]["lo"][2]
    top = round((group[-1]["hi"][2] - bottom) * 1000, 3) - last["cover"]
    start = first["cover"]
    if first["options"]["starters"]:
        leg = detail.starter(*first["bars"][0][2:], d, first)
        start = leg[-1][2] - centrelength(leg)
    if top - start <= stock:
        return dict(names=names, stock=stock, cuts=[], top=top)
    sleeve = first["options"].get("joint", {}).get("coupler")
    if d > 36:
        raise ValueError("Ø fuera del alcance de empalmes")
    # A conservative clearance throughout the offset, even for different directions.
    clear = first["clearance"] - (sleeve["outer"] - d if sleeve else 2 * d)
    if clear < max(40, 1.5 * d, 4 * max(cages[n]["options"]["aggregate"] for n in names) / 3):
        raise ValueError("Falta separación libre para desviar las barras. Revisa un acoplador.")
    cuts = []
    extra = centrelength(continuation(0, 0, 0, 1, d, d, 0)) - 1 - 8 * d
    windows = []
    for p in group:
        n = p["name"]
        c = cages[n]
        z = round((p["lo"][2] - bottom) * 1000, 3)
        lap = 10 * ceil(checks.required_lap(dict(c, splices=1, clearance=clear), p.get("fc", 28)) / 10)
        if sleeve:
            lap = sleeve["length"]
        for a, b in checks.spans(c["length"], checks.intervals(p, 2, beams)):
            margin = max((b - a) / 4, (b - a) / 6, 450, c["width"], c["depth"])
            lo = ceil(z + a + margin)
            hi = int(z + b - margin - lap - (0 if sleeve else 8 * d))
            if lo <= hi:
                windows.append((lo, hi, n, lap))
    origins = [start, start]
    low = start
    while min(origins) + stock < top - 1e-6:
        k = origins.index(min(origins))
        available = []
        both = max(origins) + stock < top - 1e-6
        for lo, hi, n, lap in windows:
            # Leave room for the other group within its own stock limit.
            at = min(hi, int(origins[k] + stock - lap))
            if both:
                reserve = [
                    min(h, int(origins[1 - k] + stock - L)) - lap - 30 * d - 1
                    for l, h, _, L in windows
                    if l <= origins[1 - k] + stock - L
                ]
                if not reserve:
                    continue
                at = min(at, max(reserve))
            if at >= max(lo, low):
                available.append((at, n, lap))
        if not available:
            raise ValueError(
                "Sin traslape B admisible en la mitad central. Aumenta el largo comercial o revisa acopladores."
            )
        at, n, lap = max(available)
        cuts.append([n, k, at, lap])
        origins[k] = at + lap / 2 if sleeve else at - extra
        low = at + lap + 30 * d + 1
    return dict(names=names, stock=stock, cuts=cuts, top=top)


def install(c, run):
    """Rebuild deterministic paths from a compact recipe stored with its host."""
    if (
        c["kind"] != "Columna"
        or not isinstance(run, dict)
        or set(run) != {"names", "cuts", "stock", "base", "top"}
    ):
        raise ValueError("Receta de continuidad no válida")
    names = run["names"]
    index = names.index(c["name"])
    if (
        not 3000 <= run["stock"] <= 24000
        or not isfinite(run["top"])
        or len(run["cuts"]) > 2 * len(names) * 10
    ):
        raise ValueError("Revisa los largos de continuidad")
    z = round((c["origin"][2] - run["base"]) * 1000, 3)
    o = c["options"]
    pieces = []
    joint = o.get("joint", {})
    sleeve = joint.get("coupler")
    if joint:
        c["devices"] = []
    for i, (_, d, x, y) in enumerate(c["bars"]):
        k = side(c, i)
        cuts = [cut for cut in run["cuts"] if cut[1] == k]
        for j, cut in enumerate([None, *cuts]):
            if (cut[0] if cut else names[0]) != c["name"]:
                continue
            if cut and sleeve:
                a = cut[2] - z
                line = [(x, y, a + cut[3] / 2)]
                label = "Continuación mecánica " + ("B" if k else "A")
                c["devices"].append(("Acoplador", sleeve["outer"], [(x, y, a), (x, y, a + cut[3])], d))
            elif cut:
                a = cut[2] - z
                line = continuation(x, y, a, a + cut[3], d, *offset(c, i))
                label = "Empalme vertical " + ("B" if k else "A")
            elif o["starters"]:
                line = detail.starter(x, y, d, c)
                label = "Arranque continuo"
            else:
                line = [(x, y, c["cover"])]
                label = "Vertical continua"
            if j < len(cuts):
                end = cuts[j][2] + cuts[j][3] / (2 if sleeve else 1)
            elif head := joint.get("top"):
                end = run["top"] - head["drop"] - head["thickness"]
                c["devices"].append(("Cabeza de columna", head["outer"],
                                     [(x, y, end-z), (x, y, end-z+head["thickness"])], d))
            else:
                end = run["top"]
            if end - z <= line[-1][2]:
                raise ValueError("Extremo de barra fuera de su tramo")
            line.append((x, y, end - z))
            if centrelength(line) > run["stock"] + 1e-5:
                raise ValueError("Longitud comercial excedida")
            pieces.append((label, d, line))
    c["options"]["stack"] = run
    c["pieces"] = pieces
    c["splices"] = sum(1 for label, _, _ in pieces if label.startswith("Empalme"))
    if len(names) > 1:
        # Half a pitch at a pour interface, full cover only at exterior ends.
        pitch = min(o["start_pitch"], o["end_pitch"], o["pitch"])
        left = o["offset"] if index == 0 else pitch / 2
        right = o["offset"] if index == len(names) - 1 else pitch / 2
        length = c["length"] - left - right
        count = ceil(length / pitch - 1e-9)
        if not 1 <= count < 2000 or length / count < (2 + len({n for n, _ in c["crosses"]})) * o["tie"]:
            raise ValueError("No caben los estribos de continuidad")
        c["stations"] = [left + length * j / count for j in range(count + 1)]
        c["middle"] = length / count
        if c["crosses"]:
            list(detail.cross_levels(c))
    if joint.get("adjust"):
        from .steel_joints import adjust
        adjust(c, joint["adjust"])


def closure(c):
    """Verify both actual hoop returns, including the 180° alternated corner."""
    if not c["lifts"]:
        return False
    d = c["options"]["tie"]
    r = 2.5 * d
    a = c["cover"] + d / 2 + r
    if "joint" in c["options"] and c["kind"] != "Columna":
        # Shifted hoop coordinates are checked relative to their own corners.
        from .steel_joints import beam_closure
        return beam_closure(c)
    for reverse in (False, True):
        x, y = (c["width"] - a, c["depth"] - a) if reverse else (a, a)
        if not any(dist((u, v), (x, y)) < 1e-5 and (D + d) / 2 <= r * 0.99 for _, D, u, v in c["bars"]):
            return False
    for line in (c["ring"], c["ring"][::-1]):
        arc = line[1:12]
        if dist(line[0], line[1]) < max(75, 6 * d) - 1e-5:
            return False
        angle = 0.0
        for p, q in zip(arc, arc[1:]):
            if abs(dist(p, (a, a)) - r) > 1e-5:
                return False
            u, v = p[0] - a, p[1] - a
            m, n = q[0] - a, q[1] - a
            angle += degrees(atan2(u * n - v * m, u * m + v * n))
        if abs(angle) < 135:
            return False
    return True


def construct(group, cages, beams, stock):
    plan = scheme(group, cages, beams, stock)
    plan["base"] = group[0]["lo"][2]
    return plan


def validate(parts, cages):
    if not any("pieces" in c for c in cages.values()):
        return
    beams = [p for p in parts if p["kind"] == "IfcBeam"]
    for group in stacks(parts):
        plans = [cages.get(p["name"], {}).get("options", {}).get("stack") for p in group]
        if not any(plans):
            continue
        joints = [cages.get(p["name"], {}).get("options", {}).get("joint", {}) for p in group]
        if not all(all(j.get(k) == joints[0].get(k) for k in ("coupler", "top")) for j in joints):
            raise ValueError("Faltan dispositivos en la línea. Revisa la continuidad.")
        if not all(run == plans[0] for run in plans) or plans[0] != construct(
            group, cages, beams, plans[0]["stock"]
        ):
            raise ValueError(group[0]["name"] + " · cambió la cadena o un nudo. Regenera la continuidad.")


def confined(c, fc, step, axis, zs):
    o = c["options"]
    size = (c["width"], c["depth"])
    core = [w - 2 * c["cover"] for w in size]
    multiplier = max(0.3 * (size[0] * size[1] / (core[0] * core[1]) - 1), 0.09) * fc / checks.FY
    area = checks.area(o["tie"])
    count = sum(label == "Amarre " + axis for label, _ in c["crosses"]) if zs else 0
    return (2 + count) * area, multiplier * step * core[1 if axis == "X" else 0]


def seam(r, c, upper, fc):
    step = c["length"] - c["stations"][-1] + upper["stations"][0]
    limit = min(100, 6 * c["options"]["vertical_d"], c["width"] / 4, c["depth"] / 4)
    title = "Junta con " + upper["name"]
    r.bound(title + " · paso", JOINT, step, limit)
    for axis in "XY":
        label = "Amarre " + axis
        z1 = [z for k, z in detail.cross_levels(c) if k == label]
        z2 = [z for k, z in detail.cross_levels(upper) if k == label]
        dx = c["length"] - z1[-1] + z2[0] if z1 and z2 else step
        if z1 or z2:
            r.bound(title + " · traba " + axis, JOINT, dx, limit)
        values = [confined(q, fc, max(dx, step), axis, z1 and z2) for q in (c, upper)]
        r.bound(
            title + " · Ash " + axis,
            JOINT,
            min(a for a, _ in values),
            max(b for _, b in values),
            "mm²",
            True,
        )


def splice_checks(r, c, p, cut, beams):
    _, k, start, lap = cut
    a = start - round((p["lo"][2] - c["options"]["stack"]["base"]) * 1000, 3)
    b = a + lap
    fc = p.get("fc", 28)
    d = c["options"]["vertical_d"]
    title = f"Traslape {'AB'[k]} · {a:g} a {b:g}"
    clear = checks.spans(c["length"], checks.intervals(p, 2, beams))
    r.check(
        title + " · zona",
        REF,
        any(x + (y - x) / 4 <= a and b + 8 * d <= y - (y - x) / 4 for x, y in clear),
        "Mitad central libre, transición de 8 Ø fuera del nudo.",
    )
    r.bound(
        title + " · longitud",
        REF,
        lap,
        checks.required_lap(dict(c, clearance=c["clearance"] - 2 * d), fc),
        minimum=True,
    )
    r.bound(
        title + " · acero",
        REF,
        100 * sum(side(c, i) == k for i in range(len(c["bars"]))) / len(c["bars"]),
        50,
        "%",
    )
    step = checks.gap(c, a, b + 8 * d)
    limit = min(100, 6 * d, c["width"] / 4, c["depth"] / 4)
    r.bound(title + " · paso", JOINT, step, limit)
    for axis in "XY":
        zs = [z for name, z in detail.cross_levels(c) if name == "Amarre " + axis]
        pitch = max([step] + [y - x for x, y in zip(zs, zs[1:]) if x < b + 8 * d and y > a])
        available, needed = confined(c, fc, pitch, axis, any(a <= z <= b for z in zs))
        r.bound(title + " · Ash " + axis, JOINT, available, needed, "mm²", True)


def anchor_checks(r, c, p, parts, beams):
    plan = c["options"]["stack"]
    if plan["names"][0] == r.name and not c["options"]["starters"]:
        feet = [
            f
            for f in parts
            if f["kind"] == "IfcFooting" and checks.contact(f, p) and abs(f["hi"][2] - p["lo"][2]) <= 1e-6
        ]
        reason = "Falta una zapata única con malla y arranque comprobables."
        if len(feet) == 1:
            f = feet[0]
            d = c["options"]["vertical_d"]
            need = max(150, 8 * d, 0.24 * checks.FY * d / sqrt(f.get("fc", 28)))
            reason = f"Sin arranque. Requiere ldh ≥ {need:.0f} mm más malla y recubrimiento en {f['name']}."
        r.pending("Anclaje de base", "ACI 18.13 y 25.4.3", reason)
    elif plan["names"][0] == r.name:
        o = c["options"]
        feet = [
            f
            for f in parts
            if f["kind"] == "IfcFooting" and checks.contact(f, p) and abs(f["hi"][2] - p["lo"][2]) <= 1e-6
        ]
        if len(feet) == 1:
            fc = feet[0].get("fc", 28)
            d = o["vertical_d"]
            straight = o["embed"] - (4 if d <= 25 else 5) * d
            r.bound(
                "Arranque · desarrollo en compresión",
                "ACI 25.4.9",
                straight,
                max(200, 0.24 * checks.FY * d / sqrt(fc), 0.043 * checks.FY * d),
                minimum=True,
            )
    if plan["names"][-1] == r.name:
        h = c["length"]
        zones = checks.intervals(p, 2, beams)
        depth = max([0] + [h - x for x, y, _ in zones if x < h <= y + 1e-5])
        available = max(0, depth - c["cover"])
        need = max(300, checks.required_lap(c, p.get("fc", 28)) / 1.3)
        ref = "ACI 25.4 y 18.8"
        head = c["options"].get("joint", {}).get("top")
        if head:
            from .steel_joints import review_head
            review_head(r, "Anclaje superior", c["options"]["vertical_d"], head,
                        available-head["thickness"]-head["drop"], p.get("fc",28), len(c["bars"]))
        elif available < need:
            r.pending(
                "Anclaje superior",
                ref,
                f"Desarrollo recto insuficiente · {available:g} de {need:.0f} mm. Diseña el remate.",
            )
        else:
            r.bound("Anclaje superior recto", ref, available, need, minimum=True)


def audit(parts, cages, rows, demands=None):
    """Record only evidence from the current, regenerated stack recipes."""
    if not any("pieces" in c for c in cages.values()):
        return []
    validate(parts, cages)
    beams = [p for p in parts if p["kind"] == "IfcBeam"]
    active = set()
    stock = {}
    studies = []
    resolved = set()
    for group in stacks(parts):
        base = group[0]["name"]
        run = cages.get(base, {}).get("options", {}).get("stack")
        if not run:
            continue
        names = run["names"]
        local = []
        for i, p in enumerate(group):
            name = p["name"]
            c = cages[name]
            r = checks.Review(name)
            resolved.update([(name, "Empalmes"), (name, "Nudos y arranques")])
            active.add(name)
            for b in beams:
                if checks.contact(p, b):
                    key = b["name"]
                    stock[key] = min(stock.get(key, run["stock"]), run["stock"])
                    active.add(key)
            if demands is not None:
                forces = demands.get(name, {})
                Pu = max(
                    (load[0] for length, loads in forces.values() for load in loads.values()), default=None
                )
                fc = p.get("fc", 28)
                if Pu is None or fc > 70 or Pu * 1000 > 0.3 * fc * c["width"] * c["depth"]:
                    r.pending(
                        "Confinamiento especial",
                        "ACI 18.7.5.4",
                        "Falta demanda axial o excede el alcance de Ash base. Revisa la cuantía adicional y el soporte lateral de cada barra.",
                    )
            if i + 1 < len(group):
                seam(r, c, cages[names[i + 1]], max(p.get("fc", 28), group[i + 1].get("fc", 28)))
            cuts = [cut for cut in run["cuts"] if cut[0] == name]
            for cut in cuts:
                sleeve = c["options"].get("joint", {}).get("coupler")
                if sleeve:
                    from .steel_joints import review_sleeve
                    review_sleeve(r, c, p, cut, beams, sleeve)
                else:
                    splice_checks(r, c, p, cut, beams)
            if not cuts:
                r.check(
                    "Continuidad vertical",
                    REF,
                    True,
                    f"{len(c['bars'])} barras sin corte en esta planta · {base} hasta {names[-1]}.",
                )
            anchor_checks(r, c, p, parts, beams)
            local.extend(r.rows)
        first = cages[base]
        if len(run["cuts"]) > 1:
            r = checks.Review(base)
            space = min(b[2] - a[2] - a[3] for a, b in zip(run["cuts"], run["cuts"][1:]))
            r.check(
                "Alternancia",
                REF,
                space > 30 * first["options"]["vertical_d"],
                f"Separación {space:g} mm · mayor que 30 Ø",
            )
            local.extend(r.rows)
        rows.extend(local)
        from .steel_joints import summary
        studies.append(
            dict(
                hosts=names,
                stock=run["stock"],
                connections=len(names) - 1,
                bars=len(first["bars"]),
                diameter=first["options"]["vertical_d"],
                splices=sum(cages[n]["splices"] for n in names),
                cuts=run["cuts"],
                **summary(names, cages, rows),
                longest=max(centrelength(line) for n in names for _, _, line in cages[n]["pieces"]),
            )
        )
    for name in sorted(active):
        c = cages.get(name)
        if not c:
            continue
        r = checks.Review(name)
        if closure(c):
            resolved.add((name, "Cierre sísmico"))
            r.check(
                "Cierre sísmico · geometría",
                "NEC 1 · ACI 25.3",
                True,
                "Dos retornos de 140° con cola y envoltura de esquina. Confirmar fabricación en taller.",
            )
        if name in stock and not c["options"]["lap"]:
            length = max(centrelength(line) for _, _, line in detail.longitudinal(c))
            if length <= stock[name]:
                resolved.add((name, "Empalmes"))
                r.bound("Barra entera · sin empalme", REF, length, stock[name])
            else:
                for row in rows:
                    if row["host"] == name and row["item"] == "Empalmes":
                        row["detail"] = (
                            f"Longitud al eje con dobleces {length:.1f} mm para barra de {stock[name]} mm. Define el empalme de la viga."
                        )
        rows.extend(r.rows)
    rows[:] = [v for v in rows if v["state"] != "REVISAR" or (v["host"], v["item"]) not in resolved]
    warnings = defaultdict(list)
    for row in rows:
        if row["state"] != "OK":
            warnings[row.get("support", row["host"])].append(row.copy())
    for study in studies:
        study["issues"] = [row for n in study["hosts"] for row in warnings[n]]
    return studies


def footing(p, base, parts, cages):
    if base["options"]["starters"]:
        return base
    feet = [
        f
        for f in parts
        if f["kind"] == "IfcFooting" and checks.contact(f, p) and abs(f["hi"][2] - p["lo"][2]) <= 1e-6
    ]
    if len(feet) != 1:
        return base
    f = feet[0]
    mat = cages.get(f["name"])
    if not mat or mat["options"]["foot_upper"]:
        return base
    d = base["options"]["vertical_d"]
    fc = f.get("fc", 28)
    depth = mat["length"]
    need = max(150, 8 * d, 0.24 * checks.FY * d / sqrt(fc))
    # Keep every bend above the highest surface of the bottom mat.
    top = max(g["z"] + g["d"] / 2 for g in mat["grids"].values())
    embed = int(depth - top - max(25, d, 4 * base["options"]["aggregate"] / 3))
    if embed < max(need, max(200, 0.24 * checks.FY * d / sqrt(fc), 0.043 * checks.FY * d) + 5 * d):
        return base
    for inward in (1, 0):
        try:
            c = steel.layout(p, dict(base["options"], starters=1, inward=inward, embed=embed))
            r = checks.Review(p["name"])
            checks.foundation(r, p, c, parts, cages)
            if all(t["state"] != "FUERA" for t in r.rows):
                return c
        except ValueError:
            continue
    return base


def candidate(parts, group, cages, stock, auto_foot, joint=None):
    connected(group, cages)
    beams = [p for p in parts if p["kind"] == "IfcBeam"]
    common = min(
        min(cages[p["name"]]["options"][k] for k in ("pitch", "start_pitch", "end_pitch")) for p in group
    )
    choices = {}
    for p in group:
        name = p["name"]
        c = cages[name]
        opt = dict(c["options"])
        if joint is None and "joint" in opt:
            raise ValueError("Utiliza Rediseñar nudos para conservar la coordinación con las vigas.")
        opt.pop("stack", None)
        if joint is not None:
            opt.pop("joint", None)
        pitch = int(min(100, 6 * opt["vertical_d"], min(c["depth"], c["width"]) / 4, common))
        if len(group) > 1:
            opt.update(
                pitch=pitch, start_pitch=pitch, end_pitch=pitch, hooked=1, cross=int(len(c["bars"]) > 4)
            )
        item = steel.layout(p, opt)
        if item["bars"] != c["bars"]:
            raise ValueError("Revisa primero la posición de las barras y los cierres")
        choices[name] = item
    base = group[0]["name"]
    if auto_foot:
        choices[base] = footing(group[0], choices[base], parts, cages)
    if joint:
        for c in choices.values():
            c["options"]["joint"] = joint.copy()
    run = construct(group, choices, beams, stock)
    for n, c in choices.items():
        install(c, run)
    return choices


def search(model, cages, stock, auto_foot, selection, locked):
    from . import steel_resize

    before = checks.audit(model, cages)
    parts = model["parts"]
    new = dict(cages)
    skipped = {}
    attempts = 0
    for group in stacks(parts):
        names = [p["name"] for p in group]
        if selection is not None and selection.isdisjoint(names):
            continue
        attempts += 1
        yield 1, attempts, "Continuidad · " + names[0] + " a " + names[-1]
        try:
            for n in names:
                if n in locked:
                    raise ValueError(n + " · " + locked[n])
                if selection is not None and n not in selection:
                    raise ValueError("Selecciona la línea completa, incluida " + n)
            choices = candidate(parts, group, cages, stock, auto_foot)
            # Check physical conditions on the new stack before admitting it to the frame.
            local = []
            for p in group:
                n = p["name"]
                r = checks.Review(n)
                adjacent = [b for b in parts if b["kind"] == "IfcBeam" and checks.contact(p, b)]
                checks.member(r, p, choices[n], adjacent, cages, p.get("fc", 28))
                checks.foundation(r, p, choices[n], parts, cages)
                local.extend(r.rows)
            audit([p for p in parts if p["kind"] != "IfcColumn" or p["name"] in choices], choices, local)
            bad = steel_resize.failures(dict(rows=local)) - steel_resize.failures(before)
            if bad:
                raise ValueError("Revisa " + next(iter(bad))[1])
            new.update(choices)
        except ValueError as exc:
            skipped[names[0]] = str(exc)
    if not attempts:
        raise ValueError("Elige una línea de columnas con su armado.")
    return finish_plan(model, cages, new, stock, auto_foot, before, attempts, skipped)


def finish_plan(model, cages, new, stock, auto_foot, before, attempts, skipped, action="Continuidad de columnas"):
    from . import steel_resize
    history = []
    if sum(detail.count(c) for c in new.values()) > 30000:
        raise ValueError("Más de 30 000 barras.")
    after = checks.audit(model, new)
    if steel_resize.failures(after) - steel_resize.failures(before) or steel_resize.coverage(
        before
    ) - steel_resize.coverage(after):
        raise ValueError("La propuesta introduce fallos o pierde controles. Revisa las jaulas por línea.")
    changed = sorted(n for n in new if new[n] != cages[n])
    studies = after.get("continuity", [])
    current = after["summary"]
    if changed:
        from .steel_ideas import quantities

        history.append(
            dict(
                action=action,
                hosts=changed,
                outside=current["outside"],
                pending=current["pending"],
                maxBiaxial=current["maxBiaxial"],
                continuity=studies,
                steelBefore=quantities(model, cages)["steel"],
                steelAfter=quantities(model, new)["steel"],
            )
        )
    unresolved = [
        dict(host=n, reason=reason, checks=[dict(item="Continuidad", source=REF, detail=reason)])
        for n, reason in skipped.items()
    ]
    by_host = defaultdict(list)
    for study in studies:
        for issue in study["issues"]:
            by_host[issue["host"]].append(issue)
    unresolved.extend(
        dict(host=n, checks=items, reason="Revisa los controles de esta pieza antes de ejecutar.")
        for n, items in sorted(by_host.items())
        if n not in skipped
    )
    result = (
        f"{len(studies)} líneas detalladas · {len(skipped)} omitidas. Revisa anclajes, cruces y ejecución."
    )
    return (
        model,
        new,
        dict(
            history=history,
            attempts=attempts,
            before=before["summary"],
            after=current,
            stop=result,
            changed=changed,
            limits=dict(stock=stock, autoFoot=auto_foot),
            unresolved=unresolved,
        ),
    )


def hook_evidence(beam, support, cages, group, end, reach, far):
    """Check embedded 90° returns against actual cage segments in the joint."""
    import numpy as np
    from .metal_cap_ties import too_close

    c = cages[beam]
    tie = support["options"]["tie"]
    diameter = next(d for label, d, *_ in c["bars"] if label == group)
    gap = far - reach
    note = f"{support['name']} · distancia a cara de núcleo {gap:.1f} mm."
    if gap < tie - 1e-6 or gap > tie + diameter + 1e-6:
        return False, note + " Revisa llegada a cara opuesta y espacio para el cerco."
    if c["options"]["lap"]:
        return False, note + " Verifica los empalmes del extremo."
    # Compare finite centreline segments in building axes, not object origins.
    low = 1000 * np.array(support["origin"])
    high = low + [support["width"], support["depth"], support["length"]]
    segments = []
    for label, d, line in steel.paths(c, (1, 0)):
        if label != group:
            continue
        pts = np.array(line) * 1000
        pts = pts[-9:] if end else pts[:9]
        segments.extend(zip(pts, pts[1:]))
    if not segments:
        return False, note + " Falta el retorno."
    a, b = np.transpose(np.array(segments), (1, 0, 2))
    # Include longitudinal pieces owned by other storeys and crossing beams.
    candidates = set(support["options"]["stack"]["names"])
    for key, q in cages.items():
        if key == beam or q["kind"] not in ("Viga", "Nervio"):
            continue
        start = np.array(q["origin"]) * 1000
        size = np.zeros(3)
        size[[q["u"], q["v"], q["axis"]]] = [q["width"], q["depth"], q["length"]]
        if np.all(start <= high + 0.01) and np.all(start + size >= low - 0.01):
            candidates.add(key)
    for key in sorted(candidates):
        if key not in cages:
            return False, note + " Cadena incompleta."
        points = []
        from itertools import chain
        from .steel_joints import device_paths

        hardware = ((role, d, pts) for role, d, pts, _ in device_paths(cages[key], (1, 0)))
        for label, d, line in chain(steel.paths(cages[key], (1, 0)), hardware):
            pts = 1000 * np.array(line)
            if np.any(pts.max(axis=0) < low - d) or np.any(pts.min(axis=0) > high + d):
                continue
            points.extend((x, y, (diameter + d) / 2) for x, y in zip(pts, pts[1:]))
        if not points:
            continue
        x, y, t = map(np.asarray, zip(*points))
        for i, j in zip(a, b):
            valid = np.all(
                (np.maximum(x, y) + t[:, None] >= np.minimum(i, j))
                & (np.minimum(x, y) - t[:, None] <= np.maximum(i, j)),
                axis=1,
            )
            if (
                valid.any()
                and too_close(
                    np.broadcast_to(i, x[valid].shape),
                    np.broadcast_to(j, y[valid].shape),
                    x[valid],
                    y[valid],
                    t[valid],
                ).any()
            ):
                return False, note + f" Interferencia con {key}. Reubica la patilla."
    return True, note + " Sin solape con barras de la columna ni vigas concurrentes."
