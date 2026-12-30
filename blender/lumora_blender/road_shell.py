"""Horizontal MITC4 shell, eccentric webs and moving-load influence lines. Units m, kN."""

from math import sin, cos, tan, radians, sqrt
import numpy as np
from .road_grillage import bending, torsion
from .road_structure import vehicles
from .road_grade import check

BOUNDS = dict(
    continuous=(0, 1),
    radius=(-50000, 50000),
    skew=(-35, 35),
    panels=(2, 8),
    pierSteps=(0, 2),
    pierStep=(0.05, 0.5),
    slabStep=(0.01, 0.1),
    seatStep=(0.05, 0.3),
    trucks=(1, 50000),
    years=(1, 120),
    growth=(0, 0.08),
    stress=(20, 500),
    cycles=(10000, 100000000),
    slope=(2, 8),
)


def validate(r, fields):
    s = r["shell"]
    fields(s, BOUNDS)
    check("_fatigue" not in s and "_stations" not in s and "_endZone" not in s, "Claves internas de barrido reservadas.")
    check(
        "spatial" in r and all(type(s[k]) is int for k in ("panels", "pierSteps", "continuous", "years")),
        "Activa la parrilla espacial y usa valores enteros en paneles, años y diámetros adicionales.",
    )
    f, a, b = r["foundation"], r["structure"], r["search"]
    if "contact" in s:
        from .road_contact import validate as validate_contact

        validate_contact(r, fields)
    if "review" in s:
        from .road_endurance import validate as validate_review
        validate_review(s, fields)
    w = f["width"]
    length = r["span"] + b["increment"] * (b["sizes"] - 1)
    check(
        (not s["radius"] or abs(s["radius"]) >= max(length, w * 2))
        and b["diameter"] + s["pierSteps"] * s["pierStep"] <= min(w - 0.05, 6)
        and (a["girders"] + 2) * (b["maxPiers"] + 1) * (s["panels"] + 1) <= 200,
        "Revisa radio, diámetro de pilas y malla del tablero (máximo 200 nudos).",
    )


def plan(s, x, y):
    r = s["radius"]
    k = tan(radians(s["skew"]))
    if not r:
        return x + y * k, y
    u = x / r
    return (r - y) * sin(u) + y * k * cos(u), 2 * r * sin(u / 2) ** 2 + y * (cos(u) + k * sin(u))


def panel(xy, E, h):
    # Nodal order u, v, w, dw/dx, dw/dy. Interpolate covariant shear at mid-sides.
    def shape(x, y):
        N = np.array([(1 - x) * (1 - y), (1 + x) * (1 - y), (1 + x) * (1 + y), (1 - x) * (1 + y)]) * 0.25
        d = np.array([[y - 1, 1 - y, 1 + y, -1 - y], [x - 1, -1 - x, 1 + x, 1 - x]]) * 0.25
        return N, d, d @ xy

    def edge(x, y, i):
        N, d, J = shape(x, y)
        v = np.zeros(20)
        v[2::5] = d[i]
        v[3::5] = -N * J[i, 0]
        v[4::5] = -N * J[i, 1]
        return v

    ex, fx, ey, fy = edge(0, -1, 0), edge(0, 1, 0), edge(-1, 0, 1), edge(1, 0, 1)
    C = E / 0.96 * np.array([[1, 0.2, 0], [0.2, 1, 0], [0, 0, 0.4]])
    D = C * (h**3 / 12)
    K = np.zeros((20, 20))
    result = np.zeros((6, 20))
    area = 0.0
    for x in (-1 / sqrt(3), 1 / sqrt(3)):
        for y in (-1 / sqrt(3), 1 / sqrt(3)):
            _, d, J = shape(x, y)
            det = J[0, 0] * J[1, 1] - J[0, 1] * J[1, 0]
            check(det > 1e-9, "Lámina invertida. Revisa radio y esviaje.")
            inv = np.array([[J[1, 1], -J[0, 1]], [-J[1, 0], J[0, 0]]]) / det
            dx, dy = inv @ d

            def gradients(i):
                B = np.zeros((3, 20))
                B[0, i::5] = B[2, i + 1 :: 5] = dx
                B[1, i + 1 :: 5] = B[2, i::5] = dy
                return B

            B = gradients(0)
            R = gradients(3)
            S = inv @ np.array([(1 - y) * ex + (1 + y) * fx, (1 - x) * ey + (1 + x) * fy]) * 0.5
            K += det * (h * B.T @ C @ B + R.T @ D @ R + (5 / 6 * E * h / 2.4) * S.T @ S)
            result[:3] += det * (D @ R)
            result[3:] += det * (h * C @ B)
            area += det
    return K, result / area


def web(xy, E, b, h, offset):
    x, y = xy[1] - xy[0]
    l = sqrt(x * x + y * y)
    x /= l
    y /= l
    R = np.zeros((4, 10))
    R[0, 2] = R[2, 7] = 1
    R[1, 3:5] = R[3, 8:10] = [x, y]
    B = bending(E * b * h**3 / 12, l) @ R
    twist = np.array([0, 0, 0, -y, x, 0, 0, 0, y, -x])
    T = E / 2.4 * torsion(b, h) / l * twist
    axial = np.array([-x, -y, 0, -offset * x, -offset * y, x, y, 0, offset * x, offset * y])
    F = E * b * h / l * axial
    # Left/right moments with a common sign (sagging positive).
    return R.T @ B + np.outer(twist, T) + np.outer(axial, F), np.array([B[1], -B[3], B[0], T, F])


def patterns(a, stations):
    n = len(stations)
    patterns = []
    for v in vehicles(a):
        for sign in (1, -1):
            for x, _ in v:
                for anchor in stations:
                    load = np.zeros(n)
                    for y, force in v:
                        t = anchor + sign * (y - x)
                        if t < stations[0] - 1e-9 or t > stations[-1] + 1e-9:
                            continue
                        j = min(n - 2, max(0, int(np.searchsorted(stations, t)) - 1))
                        k = max(0, min(1, (t - stations[j]) / (stations[j + 1] - stations[j])))
                        load[j] += force * (1 - k)
                        load[j + 1] += force * k
                    patterns.append(load * (1 + a["impact"]))
    return np.array(patterns).T


def analyze(s, a, p, w, depth, dead, loc):
    m = s["panels"]
    n = a["girders"]
    spans = len(loc) - 1
    stations = [loc[j] + (loc[j + 1] - loc[j]) * i / m for j in range(spans) for i in range(m)] + [loc[-1]]
    cuts = [-w / 2, *[w * ((j + 0.5) / n - 0.5) for j in range(n)], w / 2]
    ny = n + 2
    nx = len(stations)
    N = nx * ny * 5
    coords = np.array([plan(s, x, y) for x in stations for y in cuts])
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    h = a["slab"]
    K = np.zeros((N, N))
    panels = []
    beams = []
    for i in range(nx - 1):
        for j in range(ny - 1):
            node = i * ny + j
            ids = [node, node + ny, node + ny + 1, node + 1]
            idx = [5 * k + d for k in ids for d in range(5)]
            k, r = panel(coords[ids], E, h)
            K[np.ix_(idx, idx)] += k
            panels.append((idx, r))
            if j:
                idx = idx[:10]
                k, r = web(coords[ids[:2]], E, a["web"], depth - h, depth / 2)
                K[np.ix_(idx, idx)] += k
                beams.append((i // m, idx, r))
    fixed = set(range(0, 5 * ny, 5)) | {1}
    bearings = [[5 * (i * ny + j) + 2 for j in range(1, ny - 1)] for i in range(0, nx, m)]
    for line in bearings:
        fixed.update(line)
    free = sorted(set(range(N)) - fixed)
    rhs = np.zeros((N, 1 + 3 * (nx + 1)))
    lo = p["edge"] + p["track"] / 2
    hi = w - lo - 3 * (a["lanes"] - 1)

    def load(i, y, col, f):
        j = min(ny - 2, max(0, int(np.searchsorted(cuts, y)) - 1))
        t = (y - cuts[j]) / (cuts[j + 1] - cuts[j])
        rhs[(i * ny + j) * 5 + 2, col] += f * (1 - t)
        rhs[(i * ny + j + 1) * 5 + 2, col] += f * t

    for i in range(nx):
        length = (stations[min(nx - 1, i + 1)] - stations[max(0, i - 1)]) / 2
        for j in range(n):
            load(i, cuts[j + 1], 0, dead * length / n)
        for band, y in enumerate([lo, (lo + hi) / 2, hi]):
            col = 1 + band * (nx + 1)
            for j in range(a["lanes"]):
                pos = y + 3 * j - w / 2
                load(i, pos, col, length * a["lane"])
                for sign in (-1, 1):
                    load(i, pos + sign * p["track"] / 2, col + 1 + i, 0.5)
    u = np.zeros_like(rhs)
    u[free] = np.linalg.solve(K[np.ix_(free, free)], rhs[free])
    reactions = np.array([(rhs[line] - K[line] @ u).sum(axis=0) for line in bearings])
    error = float(np.max(abs(reactions.sum(axis=0) - rhs[2::5].sum(axis=0))))
    moves = patterns(a, stations)
    vehicle = np.zeros((rhs.shape[1], 3 * moves.shape[1]))
    live = vehicle.copy()
    for band in range(3):
        col = 1 + band * (nx + 1)
        window = slice(band * moves.shape[1], (band + 1) * moves.shape[1])
        vehicle[col + 1 : col + nx + 1, window] = moves
        live[col, window] = 1
    live += vehicle
    design = live * a["liveFactor"]
    design[0] = a["deadFactor"]

    def bounds(rows):
        effect = rows @ design
        return max(0.0, float(effect.max())), max(0.0, float(-effect.min()))

    def amplitude(rows):
        # Range along each response line, including the unloaded state.
        effects = rows @ vehicle
        return float(np.max(np.maximum(0, effects.max(axis=1)) - np.minimum(0, effects.min(axis=1))))

    def peak(rows):
        return max(bounds(rows))

    results = []
    for i in range(spans):
        r = np.array([B @ u[idx] for k, idx, B in beams if k == i])
        moments = r[:, :2, :].reshape(-1, rhs.shape[1])
        pos, neg = bounds(moments)
        results.append(
            dict(
                positive=pos,
                negative=neg,
                shear=peak(r[:, 2]),
                torque=peak(r[:, 3]),
                axial=peak(r[:, 4]),
                swing=amplitude(moments),
                axialSwing=amplitude(r[:, 4]),
            )
        )
    slab = np.array([B @ u[idx] for idx, B in panels])
    plate = slab[:, :2].reshape(-1, rhs.shape[1])
    loads = reactions @ live
    return dict(
        nodes=nx * ny,
        elements=(nx - 1) * (ny - 1),
        cases=live.shape[1],
        balance=error,
        plate=peak(plate) + peak(slab[:, 2]),
        membrane=peak(slab[:, 3:].reshape(-1, rhs.shape[1])),
        plateSwing=amplitude(plate) + amplitude(slab[:, 2]),
        girders=results,
        bearings=[
            dict(dead=float(row[0]), live=float(max(0, l.max())), minimum=float(row[0] + min(0, l.min())))
            for row, l in zip(reactions, loads)
        ],
    )


def solve(s, a, p, w, depth, dead, locations):
    if "contact" in s:
        from .road_contact import adaptive

        return adaptive(s, a, p, w, depth, dead, locations)
    if s["continuous"] or len(locations) == 2:
        return analyze(s, a, p, w, depth, dead, locations)
    parts = [analyze(s, a, p, w, depth, dead, [x, y]) for x, y in zip(locations, locations[1:])]
    bearings = [dict(dead=0.0, live=0.0, minimum=0.0) for _ in locations]
    for i, part in enumerate(parts):
        for j, row in enumerate(part["bearings"]):
            for k, v in row.items():
                bearings[i + j][k] += v
    return dict(
        **{k: sum(part[k] for part in parts) for k in ("nodes", "elements", "cases")},
        **{k: max(part[k] for part in parts) for k in ("balance", "plate", "membrane", "plateSwing")},
        girders=[part["girders"][0] for part in parts],
        bearings=bearings,
    )


def fatigue(s, a, depth, report, beams, slab):
    trips = 365 * s["trucks"] * sum((1 + s["growth"]) ** i for i in range(s["years"]))

    def damage(m, axial, h, steel):
        if not steel["count"]:
            return dict(stress=1e6, damage=1e6)
        stress = (m * 1e6 / (0.8 * h * 1000) + axial * 500) / steel["area"]
        return dict(
            stress=stress, damage=min(1e6, trips / s["cycles"] * (stress / s["stress"]) ** s["slope"])
        )

    bars = [
        damage(g["swing"], g["axialSwing"], depth - a["slab"], b["steel"])
        for g, b in zip(report["girders"], beams)
    ]
    deck = damage(report["plateSwing"], 0, a["slab"], slab)
    peak = max(deck["damage"], *(bar["damage"] for bar in bars))
    report.update(
        traffic=trips,
        fatigue=bars,
        deck=deck,
        damage=peak,
        ok=peak <= 1
        and ("contact" not in report or (report["contact"]["converged"] and report["contact"]["compression"]))
        and report["balance"] <= 1e-5
        and all(x["minimum"] >= -1e-5 for x in report["bearings"]),
    )
