"""Offline, independent elastic 3D bridge comparison. Run with OpenSeesPy and NumPy."""

import argparse
import json
from math import cos, pi, sin, sqrt, tan
from pathlib import Path

import numpy as np


def inputs(r, row):
    """Use geometry, material and loading only. No Lumora stiffness, response or mesh."""
    model = row["structure"]
    shell = r["shell"]
    step = row["shell"]["contact"]["nonlinear"]["steps"][-1]
    return dict(
        width=r["foundation"]["width"],
        depth=r["beam"],
        span=row["span"],
        offsets=row["offsets"],
        slab=model["slabDepth"],
        web=model["web"],
        structure=r["structure"],
        spatial=r["spatial"],
        shell=shell,
        areas=[model["slab"]["area"], *[b["steel"]["area"] for b in model["beams"]]],
        samples=step["samples"],
        stations=step.get("stations", []),
    )


def coordinate(s, x, y):
    r = s["radius"]
    q = tan(s["skew"] * pi / 180) * y
    if not r:
        return x + q, y
    t = x / r
    return (r - y) * sin(t) + q * cos(t), r - (r - y) * cos(t) + q * sin(t)


def loads(d, xs, ys, marks, anchors, fatigue):
    """Rebuild pressure patches by clipped two-point quadrature in each strip."""
    a, p, s = d["structure"], d["spatial"], d["shell"]
    c, review = s["contact"], s["review"]
    width, n = d["width"], a["girders"]
    dead = (24 * d["slab"] + a["finish"]) * width + 24 * n * d["web"] * (d["depth"] - d["slab"])
    gap = review["gap"] if fatigue else a["rearGap"]
    im = review["dynamic"] if fatigue else a["impact"]
    trucks = [[(0, a["front"]), (a["firstGap"], a["rear"]), (a["firstGap"] + gap, a["rear"])]]
    if not fatigue:
        trucks.append([(0, a["tandem"]), (a["tandemGap"], a["tandem"])])
    lanes = 1 if fatigue else a["lanes"]
    edge = p["edge"] + p["track"] / 2 - width / 2
    count = 2 * sum(map(len, trucks)) * len(anchors)
    result = np.zeros((len(xs) * len(ys), 4 + 3 * count))
    lengths = np.diff(xs, prepend=xs[0], append=xs[-1])
    lengths = (lengths[:-1] + lengths[1:]) / 2
    result[:, 0].reshape(len(xs), -1)[:, marks] = (lengths * dead / len(marks))[:, None]
    k = tan(s["skew"] * pi / 180)
    L, W = c["wheelL"], c["wheelW"]

    def intervals(axis, low, high):
        for j in range(
            max(0, np.searchsorted(axis, low) - 1), min(len(axis) - 1, np.searchsorted(axis, high))
        ):
            lo, hi = max(low, axis[j]), min(high, axis[j + 1])
            if hi > lo:
                yield j, lo, hi

    def pressure(row, x, y, share):
        for j, lo, hi in intervals(ys, y - W / 2, y + W / 2):
            cuts = [lo, hi]
            if k:
                for u in [x - L / 2, x + L / 2]:
                    v = (u - xs) / k
                    cuts.extend(v[(v > lo) & (v < hi)])
            cuts.sort()
            for b, e in zip(cuts, cuts[1:]):
                for z in ((b + e - (e - b) / sqrt(3)) / 2, (b + e + (e - b) / sqrt(3)) / 2):
                    q = (z - ys[j]) / (ys[j + 1] - ys[j])
                    for i, left, right in intervals(xs, x - k * z - L / 2, x - k * z + L / 2):
                        u = ((left + right) / 2 - xs[i]) / (xs[i + 1] - xs[i])
                        weight = share * (right - left) * (e - b) / (2 * L * W)
                        for ix, wx in ((i, 1 - u), (i + 1, u)):
                            for iy, wy in ((j, 1 - q), (j + 1, q)):
                                index = ix * len(ys) + iy
                                row[index] = row.get(index, 0) + weight * wx * wy

    for band, start in enumerate(np.linspace(edge, -edge - 3 * (lanes - 1), 3)):
        centers = [start + 3 * i for i in range(lanes)]
        if not fatigue:
            for y in centers:
                j = np.searchsorted(ys, y) - 1
                q = (y - ys[j]) / (ys[j + 1] - ys[j])
                for iy, share in ((j, 1 - q), (j + 1, q)):
                    result[iy :: len(ys), 1 + band] += lengths * a["lane"] * share
        column = 4 + band * count
        cache = {}
        for train in trucks:
            for sign in (-1, 1):
                for reference, _ in train:
                    for anchor in anchors:
                        for x, force in train:
                            at = anchor + sign * (x - reference)
                            dual = bool(c["dualGap"]) and (len(train) == 2 or x != 0)
                            key = (at, dual)
                            if key not in cache:
                                row = {}
                                split = (W + c["dualGap"]) / 2
                                offsets = [-split, split] if dual else [0]
                                for center in centers:
                                    for side in (-1, 1):
                                        for delta in offsets:
                                            pressure(
                                                row,
                                                at,
                                                center + side * p["track"] / 2 + delta,
                                                0.5 / len(offsets),
                                            )
                                cache[key] = row
                            for i, value in cache[key].items():
                                result[i, column] += value * force * (1 + im)
                        column += 1
    return result


def pad_rule(c, web):
    """Two linear intervals along the seat, two strip centroids across the web.

    N maps six vertical DOFs to the actual pad.  Integrate N' k N exactly,
    including the transverse lever arm even when the seat overhangs a strip.
    """
    rows = []
    for i in range(2):
        for u in (-1, 1):
            x = (1 + u / sqrt(3)) / 2
            for sign in (-1, 1):
                y = sign * c["padW"] / sqrt(12)
                row = np.zeros(6)
                row[2 * i : 2 * i + 4] = np.outer(
                    [1 - x, x], [0.5 - 2 * y / web, 0.5 + 2 * y / web]
                ).ravel()
                rows.append(row)
    return np.array(rows)


def replace_pads(H, columns, c, web, actions):
    """Flexibility correction using the impulse response of the OpenSees model.

    The reference springs kI keep the tangent positive definite. Solve
    u = H(f - (Kpad - kI)u) on the seats only. The corrected load vectors
    drive all shell/beam responses. Retain each pressure for uplift checks.
    """
    N = pad_rule(c, web)
    k = c["bedK"] * c["padW"] * c["padL"]
    size = len(columns)
    change = np.kron(np.eye(size // 6), k * (N.T @ N / len(N) - np.eye(6) / 6))
    mat = np.eye(size) + H[:, columns] @ change
    disp = np.linalg.solve(mat, H)
    corrected = []
    for f in actions:
        q = f.copy()
        q[columns] -= (change @ disp) @ f
        corrected.append(q)
    reaction = (N @ disp.reshape(-1, 6, H.shape[1])).reshape(-1, H.shape[1]) * k / len(N)
    return corrected, reaction


def cut_weights(d, boundaries, xs, ys):
    """Clip each physical gauge to MITC4 cells. Reconstruct the bilinear
    signed stress field at quadrature points from the four Gauss values.
    """
    c = d["shell"]["contact"]
    width = d["web"]
    r = d["shell"]["radius"]
    skew = tan(d["shell"]["skew"] * pi / 180)
    slope = (1 + skew**2) / r if r else 0
    n = d["structure"]["girders"]
    u = 1 / sqrt(3)
    gps = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    bounds = []
    shells = []
    webs = []
    for a, b in zip(boundaries, boundaries[1:]):
        for g in range(n):
            y = d["width"] * ((g + 0.5) / n - 0.5)
            rho = y / r if r else 0.0
            dx = c["cut"] / sqrt((1 - rho) ** 2 + (skew * rho) ** 2)
            if dx >= b - a:
                raise ValueError("El corte debe caber en cada vano.")
            for left in np.linspace(a, b - dx, 5):
                right = left + dx
                bounds.append([float(left), float(right), y])
                W = np.zeros(((len(xs) - 1) * (len(ys) - 1), 4))
                B = np.zeros((len(xs) - 1, n))
                for ix, (x, z) in enumerate(zip(xs, xs[1:])):
                    lo, hi = max(x, left), min(z, right)
                    if hi <= lo:
                        continue
                    B[ix, g] = (hi - lo) / dx
                    for j, (v, w) in enumerate(zip(ys, ys[1:])):
                        low, high = max(v, y - width / 2), min(w, y + width / 2)
                        if high <= low:
                            continue
                        for q in (-u, u):
                            for t in (-u, u):
                                X = (lo + hi + q * (hi - lo)) * 0.5
                                Y = (low + high + t * (high - low)) * 0.5
                                xi = (2 * (X - x) / (z - x) - 1) / u
                                eta = (2 * (Y - v) / (w - v) - 1) / u
                                shape = (1 + gps[:, 0] * xi) * (1 + gps[:, 1] * eta) / 4
                                area = (hi - lo) * (high - low) * (1 - slope * Y) / 4
                                W[ix * (len(ys) - 1) + j] += shape * area / (dx * width * (1 - slope * y))
                if abs(W.sum() - 1) > 1e-8 or abs(B.sum() - 1) > 1e-8:
                    raise ValueError("Cobertura incompleta de un corte físico.")
                shells.append(W.ravel())
                webs.append(B.ravel())
    return bounds, np.array(shells), np.array(webs)


def section_values(d, boundaries, xs, ys, slab, web):
    boxes, W, B = cut_weights(d, boundaries, xs, ys)
    # Only use cells crossed by the strip. Integrate BEFORE taking a peak.
    response = slab.reshape(-1, 3, slab.shape[-1])
    result = []
    for w, b in zip(W, B):
        use = w != 0
        result.append(np.vstack((b @ web[:, 3], np.einsum("i,ijk->jk", w[use], response[use]))))
    return boxes, np.asarray(result)


class GridLimit(ValueError):
    """A finer grid no longer fits the independent solver."""


def solve(d, boundaries, stations, divisions, edge_steps):
    import openseespy.opensees as ops

    a, s = d["structure"], d["shell"]
    c, n = s["contact"], a["girders"]
    w, t, b = d["width"], d["slab"], d["web"]
    h = d["depth"] - t
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    G = E / 2.4
    long, short = max(h, b), min(h, b)
    J = long * short**3 * (1 / 3 - 0.21 * short / long * (1 - (short / long) ** 4 / 12))
    seats = list(boundaries)
    seats[0] += c["padL"] / 2
    seats[-1] -= c["padL"] / 2
    # Two strips per web. The eccentric centroids and their individual Iy/Iz
    # reproduce the total area and inertias. Share the solid section's GJ.
    xseats = [(x - c["padL"] / sqrt(12), x + c["padL"] / sqrt(12)) for x in seats]
    xs = np.array(
        [
            boundaries[0],
            *[
                x
                for i, (l, r) in enumerate(xseats)
                for x in (
                    [l, r]
                    if i == len(seats) - 1
                    else [l, *np.linspace(r, xseats[i + 1][0], divisions, endpoint=False)]
                )
            ],
            boundaries[-1],
        ]
    )
    transfer = s["review"].get("transfer")
    if transfer:
        xseats = np.array([[x - c["padL"] / 2, x, x + c["padL"] / 2] for x in seats])
        xseats[0, 0], xseats[-1, -1] = boundaries[0], boundaries[-1]
        xs = np.array(
            [
                x
                for i, (l, m, r) in enumerate(xseats)
                for x in (
                    [l, m, r]
                    if i == len(seats) - 1
                    else [l, m, *np.linspace(r, xseats[i + 1][0], divisions, endpoint=False)]
                )
            ]
        )
    centers = [(j + 0.5) * w / n - w / 2 for j in range(n)]
    axis = [-w / 2, w / 2, *[y + r * b / 4 for y in centers for r in (-1, 1)]]
    if divisions >= 10:
        axis.extend((y + z) / 2 for y, z in zip(centers, centers[1:]))
    if divisions >= 14:
        axis.extend(centers)
    for k in range(1, edge_steps):
        y = w / 2 - (w / (2 * n) - b / 4) * k / edge_steps
        axis.extend([-y, y])
    ys = np.array(sorted(axis))
    marks = [int(np.searchsorted(ys, y + r * b / 4)) for y in centers for r in (-1, 1)]
    nx, ny = len(xs), len(ys)
    if nx * ny > 2200:
        raise GridLimit("Máximo 2200 nudos por dominio.")
    if min(np.diff(xs)) <= 1e-10 or min(np.diff(ys)) <= 1e-10:
        raise ValueError("Revisa placas, luces y densidad de malla (máximo 2200 nudos por dominio).")
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    ops.section("ElasticMembranePlateSection", 1, E, 0.2, t, 0.0)
    ops.geomTransf(
        "Linear", 1, 0.0, 0.0, 1.0, "-jntOffset", 0.0, 0.0, -d["depth"] / 2, 0.0, 0.0, -d["depth"] / 2
    )

    def node(i, j):
        return int(i * ny + j + 1)

    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            ops.node(node(i, j), *coordinate(s, x, y), 0.0)
    ops.fix(1, 1, 1, 0, 0, 0, 0)
    ops.fix(ny, 1, 0, 0, 0, 0, 0)
    panels, beams, pads = [], [], []
    rotation = []
    tag = 0
    for i in range(nx - 1):
        for j in range(ny - 1):
            tag += 1
            ops.element(
                "ShellMITC4", tag, node(i, j), node(i + 1, j), node(i + 1, j + 1), node(i, j + 1), 1
            )
            panels.append(tag)
            # MITC4 uses the mean direction of its two longitudinal sides.
            tangent = sum(
                (np.subtract(coordinate(s, xs[i + 1], y), coordinate(s, xs[i], y)) for y in ys[j : j + 2]),
                np.zeros(2),
            )
            u, v = tangent / np.linalg.norm(tangent)
            rotation.append(
                [[u * u, v * v, -2 * u * v], [v * v, u * u, 2 * u * v], [u * v, -u * v, u * u - v * v]]
            )
        for j in marks:
            tag += 1
            ops.element(
                "elasticBeamColumn",
                tag,
                node(i, j),
                node(i + 1, j),
                b * h / 2,
                E,
                G,
                J / 2,
                b * h**3 / 24,
                h * (b / 2) ** 3 / 12,
                1,
            )
            beams.append((tag, int(np.searchsorted(boundaries, (xs[i] + xs[i + 1]) / 2) - 1)))
    stiffness = c["bedK"] * c["padL"] * c["padW"] / (6 if transfer else 4)
    ops.uniaxialMaterial("Elastic", 1, stiffness)
    for pos in np.ravel(xseats):
        for j in marks:
            k = node(np.searchsorted(xs, pos), j)
            anchor = nx * ny + k
            ops.node(anchor, *ops.nodeCoord(k))
            ops.fix(anchor, 1, 1, 1, 1, 1, 1)
            tag += 1
            ops.element("zeroLength", tag, k, anchor, "-mat", 1, "-dir", 3)
            pads.append(k)

    anchors = [x for line in stations for x in line[:-1]] + [stations[-1][-1]]
    actions = [loads(d, xs, ys, marks, anchors, q) for q in (False, True)]
    if transfer:
        pads = np.reshape(pads, (len(seats), 3, n, 2)).transpose(0, 2, 1, 3).ravel().tolist()
    active = np.flatnonzero(np.any(actions[0], axis=1) | np.any(actions[1], axis=1))
    if transfer:
        active = np.union1d(active, np.array(pads) - 1)
    if len(active) * (len(beams) * 5 + len(panels) * 12) > 32_000_000:
        ops.wipe()
        raise GridLimit("Reduce las divisiones por vano para el contraste independiente.")
    # One impulse at each active node. Time advances one unit per impulse with the same tangent.
    for j, index in enumerate(active):
        ops.timeSeries("Path", j + 1, "-time", j, j + 1, j + 2, "-values", 0.0, 1.0, 0.0)
        ops.pattern("Plain", j + 1, j + 1)
        ops.load(int(index) + 1, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0)
    ops.constraints("Plain")
    ops.numberer("RCM")
    ops.system("BandSPD")
    ops.algorithm("Linear", "-factorOnce")
    ops.integrator("LoadControl", 1.0)
    ops.analysis("Static")
    reaction = np.empty((len(pads), len(active)))
    web = np.empty((len(beams) // 2, 5, len(active)))
    slab = np.empty((len(panels), 4, 3, len(active)))
    for j in range(len(active)):
        if ops.analyze(1):
            raise ArithmeticError("OpenSees no resolvió la posición unitaria.")
        # ShellMITC4 may cache the section state of the preceding impulse
        # under Linear -factorOnce. Assemble resisting forces at CURRENT U
        # before asking the sections for their Gauss stresses.
        ops.reactions()
        reaction[:, j] = [-stiffness * ops.nodeDisp(k, 3) for k in pads]
        if abs(sum(reaction[:, j]) - 1) > 1e-6:
            raise ArithmeticError("No cierra el equilibrio de la carga unitaria.")
        # Local y is horizontal, local z vertical. Retain common bending signs at the two ends.
        strips = np.asarray([ops.eleResponse(e, "localForce") for e, _ in beams]).reshape(-1, 2, 12)
        f = strips.sum(axis=1)
        f[:, 3] += (strips[:, 1, 2] - strips[:, 0, 2]) * b / 4
        web[:, :, j] = f[:, [4, 10, 2, 3, 0]] * [1, -1, 1, 1, 1]
        slab[:, :, :, j] = np.asarray([ops.eleResponse(e, "stresses") for e in panels]).reshape(-1, 4, 8)[
            :, :, 3:6
        ]
        if j in (0, len(active) - 1):
            # Regression guard against a stale material response in other engines.
            for e in panels:
                ops.eleForce(e)
            direct = np.asarray([ops.eleResponse(e, "stresses") for e in panels]).reshape(-1, 4, 8)[
                :, :, 3:6
            ]
            if not np.allclose(slab[:, :, :, j], direct, rtol=1e-8, atol=1e-11):
                raise ArithmeticError("OpenSees devolvió tensiones de otra carga.")
    ops.wipe()
    for i, transform in enumerate(rotation):
        slab[i] = np.asarray(transform) @ slab[i]
    spans = np.array([i for _, i in beams[::2]])
    if transfer:
        physical, reaction = replace_pads(
            reaction / stiffness,
            np.searchsorted(active, np.array(pads) - 1),
            c,
            b,
            [a0[active] for a0 in actions],
        )
        boxes, sections = section_values(d, boundaries, xs, ys, slab, web)
    result = dict(nodes=nx * ny, panels=len(panels), cases=[], balance=0.0, loss=False)
    for fatigue, matrix in enumerate(actions):
        f = physical[fatigue] if transfer else matrix[active]
        count = (f.shape[1] - 4) // 3
        result["cases"].append(3 * count)
        applied = matrix[active] if transfer else f
        R = reaction @ applied
        result["balance"] = max(result["balance"], float(abs(R.sum(axis=0) - applied.sum(axis=0)).max()))

        def envelope(coeff, forces=f):
            v = coeff @ forces
            moving = v[..., 4:].reshape(*v.shape[:-1], 3, count)
            high, low = moving.max(axis=-1), moving.min(axis=-1)
            upper = np.maximum(0, (high + v[..., 1:4]).max(axis=-1))
            lower = np.minimum(0, (low + v[..., 1:4]).min(axis=-1))
            strength = np.maximum(
                abs(v[..., 0] * a["deadFactor"] + upper * a["liveFactor"]),
                abs(v[..., 0] * a["deadFactor"] + lower * a["liveFactor"]),
            )
            swing = np.maximum(0, high.max(axis=-1)) - np.minimum(0, low.min(axis=-1))
            return strength, swing, upper, lower

        lower = envelope(reaction, applied)[3]
        result["loss"] |= bool(
            min(R[:, 0] + lower) < -1e-5
            or (not fatigue and min(R[:, 0] * a["deadFactor"] + lower * a["liveFactor"]) < -1e-5)
        )
        if not fatigue:
            group = reaction.reshape(len(seats), (8 if transfer else 4) * n, -1).sum(axis=1)
            result["dead"] = (group @ applied[:, 0]).tolist()
            result["live"] = envelope(group, applied)[2].tolist()

        if transfer:
            values = np.concatenate(
                [envelope(sections[j : j + 10])[fatigue] for j in range(0, len(boxes), 10)]
            )
            if not fatigue:
                result["cuts"] = [[*box, float(t), float(xy)] for box, (t, _, _, xy) in zip(boxes, values)]
            else:
                for cut, (t, x, y, xy) in zip(result["cuts"], values):
                    cut.extend([float(t), float(xy), float(max(x, y) + xy)])

        def peaks(source):
            # Bound the number of positions multiplied simultaneously.
            values = [
                envelope(source[i : i + 12])[fatigue].reshape(-1, source.shape[-2]).max(axis=0)
                for i in range(0, len(source), 12)
            ]
            return np.max(values, axis=0)

        values = np.concatenate([envelope(slab[i : i + 12])[fatigue] for i in range(0, len(slab), 12)])
        q = values.max(axis=(0, 1))
        # The sum of the two envelopes can have two different controlling cells.
        controls = []
        for m in [int(np.argmax(q[:2])), 2]:
            index, gp = np.unravel_index(values[:, :, m].argmax(), values.shape[:2])
            ix, iy = divmod(index, ny - 1)
            controls.append(
                dict(
                    x=xs[ix : ix + 2].tolist(),
                    y=ys[iy : iy + 2].tolist(),
                    gauss=int(gp) + 1,
                    component=m,
                    value=float(q[m]),
                )
            )
        result["fatigueCells" if fatigue else "strengthCells"] = controls
        deck = float(max(q[0], q[1]) + q[2])
        parts = [peaks(web[spans == i]) for i in range(len(seats) - 1)]
        result["range" if fatigue else "moment"] = [deck, *[float(max(x[:2])) for x in parts]]
        if fatigue:
            result["axial"] = [0.0, *[float(x[4]) for x in parts]]
        else:
            result["shear"] = [float(x[2]) for x in parts]
            result["torque"] = [float(x[3]) for x in parts]
    return result


def independent(d, divisions, edge_steps=1):
    s = d["shell"]
    marks = [-d["span"] / 2, *d["offsets"], d["span"] / 2]
    if not (
        len(d["areas"]) == len(marks)
        and 1 <= len(marks) - 1 <= 5
        and 1 <= d["samples"] <= (336 if s["review"].get("transfer") else 240) // (len(marks) - 1)
        and 2 <= d["structure"]["girders"] <= 16
        and 1 <= d["structure"]["lanes"] <= 6
        and 1 <= edge_steps <= 12
        and 2 <= divisions <= 32
        and 0 < d["slab"] < d["depth"]
        and 0 < d["web"] < d["width"] / d["structure"]["girders"]
        and all(y - x >= 2 * s["contact"]["padL"] > 0 for x, y in zip(marks, marks[1:]))
    ):
        raise ValueError("Revisa los datos del tablero y el número de divisiones.")
    stations = d["stations"] or [
        np.linspace(x, y, d["samples"] + 1).tolist() for x, y in zip(marks, marks[1:])
    ]
    if len(stations) != len(marks) - 1 or any(
        len(line) != d["samples"] + 1
        or abs(line[0] - marks[i]) > 1e-7
        or abs(line[-1] - marks[i + 1]) > 1e-7
        or min(np.diff(line)) <= 0
        for i, line in enumerate(stations)
    ):
        raise ValueError("Las posiciones no corresponden a las luces.")
    if s["continuous"] or len(stations) == 1:
        out = solve(d, marks, stations, divisions, edge_steps)
    else:
        parts = [
            solve(d, [x, y], [line], divisions, edge_steps)
            for x, y, line in zip(marks, marks[1:], stations)
        ]
        out = dict(
            nodes=sum(p["nodes"] for p in parts),
            panels=sum(p["panels"] for p in parts),
            loss=any(p["loss"] for p in parts),
            balance=max(p["balance"] for p in parts),
            cases=[sum(p["cases"][j] for p in parts) for j in (0, 1)],
        )
        if s["review"].get("transfer"):
            out["cuts"] = [row for p in parts for row in p["cuts"]]
        for k in ("dead", "live"):
            values = np.zeros(len(marks))
            for i, part in enumerate(parts):
                values[i : i + 2] += part[k]
            out[k] = values.tolist()
        for k in ("moment", "range", "axial"):
            out[k] = [max(p[k][0] for p in parts), *[p[k][1] for p in parts]]
        for k, metric in [("fatigueCells", "range"), ("strengthCells", "moment")]:
            out[k] = max(parts, key=lambda p: p[metric][0])[k]
        for k in ("shear", "torque"):
            out[k] = [p[k][0] for p in parts]
    if out["balance"] > 1e-5:
        raise ArithmeticError("Revisa el equilibrio del modelo.")
    # Recompute the stress and yearly damage without the production life routine.
    out["details"] = []
    for i, area in enumerate(d["areas"]):
        if area <= 0:
            raise ValueError("Falta armado resistente. Corrige la sección antes de comparar su vida.")
        lever = 0.8 * 1000 * (d["depth"] - d["slab"] if i else d["slab"])
        stress = (out["range"][i] * 1e6 / lever + out["axial"][i] * 500) * s["review"]["factor"] / area
        daily = (stress / s["stress"]) ** s["slope"] * s["trucks"] * s["review"]["events"] / s["cycles"]
        cumulative, years = 0.0, 120.0
        for year in range(120):
            delta = 365 * daily * (1 + s["growth"]) ** year
            if cumulative < 1 <= cumulative + delta:
                years = year + (1 - cumulative) / delta
            cumulative += delta
            if year + 1 == s["years"]:
                damage = cumulative
        out["details"].append(dict(stress=stress, damage=damage, years=years))
    for cut in out.get("cuts", []):
        stress = cut[7] * 1250 * s["review"]["factor"] / d["slab"] / d["areas"][0]
        cycles = sum(
            365 * s["trucks"] * s["review"]["events"] * (1 + s["growth"]) ** i for i in range(s["years"])
        )
        cut.append(cycles * (stress / s["stress"]) ** s["slope"] / s["cycles"])
    return out


def refine_cuts(d, divisions, edges, refine):
    """Retain the last two independent grids and bound overhang refinement.

    Stop early only with two successful increments, including the point peak.
    Keep the two previous valid grids if the next one exceeds the solver budget.
    """
    tol = d["shell"]["contact"]["tol"]
    first = edges - 2 if edges > 2 else 1
    previous = independent(d, divisions, first)
    streak = 0
    last = None
    while True:
        try:
            current = independent(d, divisions, edges)
        except GridLimit:
            if last is None:
                raise
            print("Se alcanzó el límite de la malla exterior. Verificación pendiente.")
            return last, previous, edges - 2
        if not refine:
            return previous, current, edges

        def delta(x, y):
            return abs(x - y) / max(x, y, 1e-12)

        errors = [
            max(delta(a, b) for a, b in zip(old[3:], new[3:], strict=True))
            for old, new in zip(previous["cuts"], current["cuts"], strict=True)
        ]
        peak = delta(previous["details"][0]["damage"], current["details"][0]["damage"])
        twist = max(
            delta(previous[k][1]["value"], current[k][1]["value"])
            for k in ("strengthCells", "fatigueCells")
        )
        closed = not previous["loss"] and not current["loss"]
        streak = streak + 1 if closed and max(max(errors), peak, twist) <= tol else 0
        print(
            f"Voladizo {edges} · cambio máximo en cortes {max(errors):.3%} · "
            f"{sum(e>tol for e in errors)}/{len(errors)} por revisar · "
            f"daño puntual {peak:.3%} · torsión puntual {twist:.3%} · incrementos estables {streak}/2",
            flush=True,
        )
        if streak == 2 or edges == 12 or not closed:
            if streak < 2:
                print("Verificación externa pendiente. Revisar refinamiento y contacto.")
            return previous, current, edges
        last = previous
        previous = current
        edges += 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--alternative", type=int, default=1, help="Alternativa desde 1 en Lumora Masas")
    parser.add_argument("--divisions", type=int, default=10)
    parser.add_argument("--edges", type=int, default=6, help="Subdivisiones de cada voladizo exterior")
    parser.add_argument(
        "--refine-cuts",
        action="store_true",
        help="Refinar el voladizo hasta dos incrementos estables o 12 subdivisiones",
    )
    args = parser.parse_args()
    data = json.loads(args.source.read_text(encoding="utf-8-sig"))
    if args.output.exists():
        parser.error("El resultado ya existe. Elige un archivo nuevo.")
    if data.get("format") == "lumora-bridge-input-1":
        d = data["input"]
    else:
        cfg, model = data["config"], data
        for key in "grade nevi roll alignment project works network river".split():
            if key not in ("roll", "alignment"):
                model = model[key]
            cfg = cfg[key]
        if args.alternative < 1:
            parser.error("Selecciona una alternativa desde 1")
        d = inputs(cfg, model["search"]["rows"][args.alternative - 1])
    if "review" not in d["shell"]:
        parser.error("Activa el control de resistencia y vida a fatiga y vuelve a calcular.")
    import openseespy.opensees as ops

    if args.edges not in (2, 4, 6, 8, 10, 12):
        parser.error("Usa 2, 4, 6, 8, 10 o 12 divisiones del voladizo")
    if args.refine_cuts and not d["shell"]["review"].get("transfer"):
        parser.error("Activa transferencia y cortes equivalentes en el caso de entrada.")
    prior, result, edges = refine_cuts(d, args.divisions, args.edges, args.refine_cuts)
    out = dict(
        format="lumora-bridge-opensees-2",
        engine=ops.version(),
        input=d,
        divisions=args.divisions,
        edges=edges,
        prior=prior,
        result=result,
    )
    for name, current, previous in zip(
        ["Losa", *["Vano " + str(i + 1) for i in range(len(d["offsets"]) + 1)]],
        result["details"],
        prior["details"],
    ):
        change = abs(current["damage"] - previous["damage"]) / max(
            1e-12, current["damage"], previous["damage"]
        )
        print(
            f"{name}: D = {current['damage']:.5f}, cambio por malla = {change:.2%}",
            "· revisar" if change > d["shell"]["contact"]["tol"] or current["damage"] > 1 else "",
        )
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(json.dumps(out, ensure_ascii=False, allow_nan=False, indent=2))
    print("OpenSees", ops.version(), result["nodes"], "nodes", result["cases"], "cases")


if __name__ == "__main__":
    main()
