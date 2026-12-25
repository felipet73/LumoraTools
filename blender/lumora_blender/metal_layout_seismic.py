"""Embedded anchors to piles. Internal N, mm, MPa. Reports kN, kN m.

Concurrent frame reactions and independent NEC 7.5 component tests must
never be added together. Only the former enter the project demands.
"""

from math import pi, sqrt
import numpy as np


def seismic_rows(labels):
    return [
        i
        for i, case in enumerate(labels)
        if case.startswith(("CP5 ", "CP7 ", "5 EX", "5 EY", "7 EX", "7 EY"))
    ]


def boundary(xy):
    """Outward support lines of the convex hull of pile centres."""

    def chain(points):
        out = []
        for p in points:
            while len(out) > 1:
                a, b = out[-2:]
                if (b[0] - a[0]) * (p[1] - a[1]) > (p[0] - a[0]) * (b[1] - a[1]):
                    break
                out.pop()
            out.append(p)
        return out[:-1]

    ordered = sorted(set(map(tuple, xy)))
    hull = np.array(chain(ordered) + chain(ordered[::-1]), float)
    if len(hull) < 3:
        raise ValueError("El polígono de apoyo requiere pilotes no alineados.")
    edges = np.roll(hull, -1, axis=0) - hull
    normals = edges[:, ::-1] * [1, -1]
    return normals / np.linalg.norm(normals, axis=1)[:, None]


def minimum_tension(xy, axial):
    """Equilibrium lower bound independent of the equal-spring distribution.

    About an extreme row, compression has non-negative lever. Each unit
    of tension can oppose at most the full projected width. A positive
    bound rules out equilibrium on compression-only vertical piles.
    """
    x = np.asarray(xy, float)
    u = boundary(x)
    proj = x @ u.T
    levers = proj.max(0) - proj
    deficit = -(axial @ levers) / levers.max(0)
    return np.maximum.reduce([np.zeros(len(axial)), -axial.sum(1), deficit.max(1)])


def lift(xy, reactions, labels, o, service=False):
    N = reactions[:, :, 2] / 1000
    t = np.maximum(-N, 0)
    total = t.sum(1)
    i, j = map(int, np.unravel_index(t.argmax(), t.shape))
    b = int(total.argmax())
    minimum = minimum_tension(xy, N)
    k = int(minimum.argmax())
    missing = []
    rating = o["pileTs" if service else "pileT"]
    if t[i, j] > 1e-6:
        if not o["pileTie"]:
            missing.append("Autorización de pilotes a tracción")
        if not rating:
            missing.append("Tracción admisible por pilote" if service else "Tracción de diseño por pilote")
        if not o["pileEfficiency"]:
            missing.append("Eficiencia del grupo")
        if not service and not o["blockT"]:
            missing.append("Tracción del bloque")
    capacity = rating * o["pileEfficiency"] if o["pileTie"] else 0
    block = o["blockT"] if o["pileTie"] and not service else 0
    return dict(
        peakKN=float(t[i, j]),
        pile=j + 1,
        case=labels[i],
        totalKN=float(total[b]),
        totalCase=labels[b],
        simultaneousKN=t[b].tolist(),
        minimumKN=float(minimum[k]),
        minimumCase=labels[k],
        outside=int((minimum > 1e-6).sum()),
        affected=int((t.max(0) > 1e-6).sum()),
        ratio=float(t[i, j] / capacity) if capacity else None,
        blockRatio=float(total[b] / block) if block else None,
        missing=missing,
    )


def resultant(xyz, loads):
    """Opposite wrench at cap bottom centre from all point loads."""
    return -np.concatenate((loads.sum(1), np.cross(xyz, loads).sum(1)), axis=1)


def perimeter(center, size, cap, d):
    """Retain only shear-resisting segments at d/2. No free-edge credit.

    Return exact centroid and full second moment matrix for straight
    segments. Off-diagonal terms matter at corners.
    """
    xy = np.asarray(center, float)
    half = (np.asarray(size) + d) / 2
    a, b = xy - half, xy + half
    lo, hi = -np.array(cap[2:4]) / 2, np.array(cap[2:4]) / 2
    left, right = np.maximum(a, lo), np.minimum(b, hi)
    portions = []
    for k in (0, 1):
        for x in (a[k], b[k]):
            if lo[k] < x < hi[k]:
                p, q = left.copy(), right.copy()
                p[k] = q[k] = x
                portions.append((p, q))
    if len(portions) < 2 or np.any(right <= left):
        raise ValueError("Contorno abierto sin suficientes caras resistentes.")
    lines = np.array(portions)
    delta = lines[:, 1] - lines[:, 0]
    length = np.linalg.norm(delta, axis=1)
    mid = lines.mean(1)
    centroid = np.average(mid, axis=0, weights=length)
    arm = mid - centroid
    inertia = (arm.T * length) @ arm + (delta.T * length) @ delta / 12
    if np.linalg.cond(inertia) > 1e10:
        raise ValueError("Contorno de punzonamiento sin rigidez biaxial.")
    kind = {4: "Interior", 3: "Borde", 2: "Esquina"}[len(lines)]
    if len(lines) == 2 and abs(np.linalg.det(delta)) < 1e-6:
        raise ValueError("Dos caras opuestas. Evaluar cortante unidireccional.")
    return dict(
        kind=kind,
        lines=lines,
        center=centroid,
        J=inertia,
        bo=float(length.sum()),
        low=left,
        high=right,
        alpha={4: 40, 3: 30, 2: 20}[len(lines)],
    )


def stress(section, resultants, d):
    # Full unbalanced moment assigned to shear as a conservative screen.
    # Integrate the linear shear flow over b0. Extremes lie at endpoints.
    xy = section["lines"].reshape(-1, 2) - section["center"]
    first = np.column_stack((-resultants[:, 4], resultants[:, 3]))
    gradients = np.linalg.solve(section["J"], first.T).T
    return (resultants[:, 2:3] / section["bo"] + gradients @ xy.T) / d


def punch(section, xyz, loads, d, fc, size, labels):
    # All point loads in the same signed case, referenced to the centroid
    # at the supplied cut level. The local upward reaction retains its sign.
    rel = np.array(xyz, dtype=float, copy=True)
    rel[:, :2] -= section["center"]
    actions = resultant(rel, loads)
    values = stress(section, actions, d)
    i, j = map(int, np.unravel_index(abs(values).argmax(), values.shape))
    bo = section["bo"]
    beta = max(size) / min(size)
    vc = 0.75 * sqrt(fc) * min(0.33, 0.17 * (1 + 2 / beta), 0.083 * (2 + section["alpha"] * d / bo))
    peak = float(abs(values[i, j]))
    return dict(
        kind=section["kind"],
        lengthMM=bo,
        depthMM=d,
        centroidMM=section["center"].tolist(),
        segmentsMM=section["lines"].tolist(),
        case=labels[i],
        ratio=peak / vc,
        stressMPa=peak,
        capacityMPa=vc,
        verticalKN=float(actions[i, 2] / 1000),
        mxKNm=float(actions[i, 3] / 1e6),
        myKNm=float(actions[i, 4] / 1e6),
    )


def punching(r, labels, gamma, reactions, discrete, tests, issues, check):
    """ACI 318-14 13.4 / 22.6 preliminary two-way shear screen.

    Cap coordinates relative to its plan centre. Pile reactions in the
    transition strip are linearly interpolated across one diameter.
    """
    g = r["layout"]
    cap = g["cap"]
    h = cap[4]
    d = h - max(75, r["assumptions"]["coverMM"]) - 60
    fc = r["assumptions"]["fcMPa"]
    D = r["pileD"]
    piles = np.subtract(g["piles"], cap[:2])
    xyz, loads = discrete
    report = r["seismic"]
    report["punching"] = {}
    report["pileHeads"] = []
    zones = []
    start = len(issues)

    def record(tag, section, forces, points, size):
        for prev, low, high in zones:
            if np.all(np.minimum(section["high"], high) > np.maximum(section["low"], low)):
                issues.append(f"{prev} y {tag} · comprobar perímetro conjunto de punzonamiento.")
        zones.append((tag, section["low"], section["high"]))
        row = punch(section, points, forces, d, fc, size, labels)
        check(tests, "Punzonamiento · " + tag, row["ratio"], labels, "ACI 13.4 y 22.6 · " + row["kind"])
        tests["Punzonamiento · " + tag]["case"] = row["case"]
        return row

    cursor = 0
    for name, ref in r["ref"].items():
        s = g["supports"][name]
        sl = slice(cursor, cursor + len(s["anchors"]) + 4)
        cursor = sl.stop
        center = np.add(ref["xy"], s["offset"]) - cap[:2]
        try:
            profile = perimeter(center, s["size"], cap, d)
        except ValueError as exc:
            issues.append(name + " · perímetro de punzonamiento. " + str(exc))
            continue
        # Distance only to resisting faces, not to a free concrete edge.
        half = (np.array(s["size"]) + d) / 2
        dist = np.full(len(piles), np.inf)
        for p, q in profile["lines"]:
            k = int(np.argmin(abs(p - q)))
            sign = np.sign(p[k] - center[k])
            dist = np.minimum(dist, half[k] - sign * (piles[:, k] - center[k]))
        fraction = np.clip(0.5 + dist / D, 0, 1)
        low, high = profile["low"], profile["high"]
        weight = np.zeros((len(labels), 1, 3))
        weight[:, 0, 2] = -24e-6 * gamma * h * np.prod(high - low)
        points = np.vstack(
            (xyz[sl], np.column_stack((piles, np.zeros(len(piles)))), [*((low + high) / 2), h / 2])
        )
        points[:, 2] -= h / 2
        forces = np.concatenate((loads[:, sl], reactions * fraction[None, :, None], weight), axis=1)
        report["punching"][name] = record(name, profile, forces, points, s["size"])
    # Equivalent square of equal bearing area. No deduction of favourable
    # downward loads for the separate pile head demand.
    zones.clear()
    size = [D * sqrt(pi) / 2] * 2
    for j, p in enumerate(piles):
        tag = f"Pilote {j + 1}"
        try:
            profile = perimeter(p, size, cap, d)
        except ValueError as exc:
            issues.append(tag + " · perímetro de punzonamiento. " + str(exc))
            report["pileHeads"].append(None)
            continue
        report["pileHeads"].append(
            record(tag, profile, reactions[:, j : j + 1], np.array([[*p, -h / 2]]), size)
        )

    rows = [p for p in [*report["punching"].values(), *report["pileHeads"]] if p]
    report.update(
        peak=max((p["ratio"] for p in rows), default=None),
        punchFailed=sum(p["ratio"] > 1 for p in rows),
        unresolved=len(issues) - start,
    )
    if report["unresolved"]:
        report["conditions"].append("Revisar contornos abiertos o conjuntos")


def critical(labels, reactions):
    indices = seismic_rows(labels)
    return indices[int(np.argmin(reactions[indices, :, 2].min(1)))] if indices else None


def audit(r, paths, local, discrete, reactions, labels, gamma, o, wrench):
    """Reconstruct all concurrent load cases from the head and joint nodes.
    Project each local component test separately, without adding unrelated
    extrema or treating a unit contribution as a global combination.
    """
    g = r["layout"]
    cap = g["cap"]
    h = cap[4]
    piles = np.subtract(g["piles"], cap[:2])
    nd = r["cases"]
    active = seismic_rows(labels[:nd])
    indices = active or list(range(nd))
    i = critical(labels[:nd], reactions) if active else 0
    xyz, loads = discrete
    total = resultant(xyz, loads)
    total[:, 2] += gamma[:nd] * 24e-6 * np.prod(cap[2:])
    recovered = wrench(total, piles, 0)
    residual = float(np.max(abs(recovered - reactions[:nd])) / 1000)
    if not np.isfinite(residual) or residual > 1e-5:
        raise ValueError("No se equilibran las fuerzas de las cabezas, la junta y los pilotes.")
    rows = {}
    cursor = 0
    for name, ref in r["ref"].items():
        n = len(g["supports"][name]["anchors"])
        a = slice(cursor, cursor + n)
        b = slice(cursor + n, cursor + n + 4)
        cursor = b.stop
        heads = wrench(resultant(xyz[a], loads[:, a]), piles, 0)
        joint = wrench(resultant(xyz[b], loads[:, b]), piles, 0)
        tension = loads[:, a, 2].sum(1)
        j = indices[int(tension[indices].argmax())]
        row = dict(
            headKN=float(tension[j] / 1000),
            case=labels[j],
            headPileKN=(heads[i, :, 2] / 1000).tolist(),
            jointPileKN=(joint[i, :, 2] / 1000).tolist(),
            tests=0,
        )
        extra, names = local[name]
        if len(names) > nd:
            # Independent increments. Do not add support dead weight or
            # credit any beneficial action from another pedestal.
            pts = xyz[a.start : b.stop]
            load = np.concatenate((paths[name]["loads"][nd:], -paths[name]["joint"][nd:]), axis=1)
            delta = wrench(resultant(pts, load), piles, 0)
            expected = extra[nd:].copy()
            expected[:, 3:] += np.cross([*(np.subtract(ref["xy"], cap[:2])), 0], expected[:, :3])
            direct = wrench(expected, piles, h + g["depth"] + g["thickness"] + r["grout"])
            err = float(abs(delta - direct).max() / 1000)
            if not np.isfinite(err) or err > 1e-5:
                raise ValueError(name + " · la transferencia local a pilotes no está equilibrada.")
            t, k = map(int, np.unravel_index(delta[:, :, 2].argmin(), delta[:, :, 2].shape))
            row.update(
                tests=len(delta),
                incrementKN=float(max(0, -delta[t, k, 2]) / 1000),
                incrementPile=k + 1,
                incrementCase=names[nd + t],
                residualKN=err,
                incrementalReactionsKN=(delta[t] / 1000).tolist(),
            )
        rows[name] = row
    cap_weight = np.zeros((1, 6))
    cap_weight[0, 2] = gamma[i] * 24e-6 * np.prod(cap[2:])
    design = lift(piles, reactions[:nd], labels[:nd], o)
    service = lift(piles, reactions[nd:], labels[nd:], o, True)
    conditions = list(dict.fromkeys(design["missing"] + service["missing"]))
    for key, title in (
        ("pileArm", "Brazo lateral de los pilotes"),
        ("pileLength", "Longitud de los pilotes"),
        ("liveMax", "Sobrecarga máxima de servicio"),
    ):
        if not o.get(key):
            conditions.append(title)
    if not active:
        conditions.append("Faltan combinaciones sísmicas")
    if r["metrics"]["pilePeak"] is None:
        conditions.append("Interacción del grupo y sus capacidades geotécnicas")
    elif r["metrics"]["pilePeak"] > 1:
        conditions.append("Se excede la capacidad geotécnica")
    conditions.extend(
        [
            "Nudos y desarrollo del tirante a ambos lados de la junta",
            "Verificación cíclica de anclajes y suelo",
        ]
    )
    return dict(
        supports=rows,
        case=labels[i],
        cases=len(active),
        conditions=conditions,
        starters={},
        mechanisms=sum(labels[j].startswith("CP") for j in active),
        residualKN=residual,
        capPileKN=(wrench(cap_weight, piles, 0)[0, :, 2] / 1000).tolist(),
        reactionsKN=(recovered[i] / 1000).tolist(),
        design=design,
        service=service,
    )
