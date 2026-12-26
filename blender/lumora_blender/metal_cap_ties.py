"""Inclined tie envelopes and bent bar centrelines in mm. Trial detailing only."""

from math import ceil, cos, pi, sin, sqrt, tan
from collections import defaultdict
from functools import lru_cache
import numpy as np

UP = np.array([0.0, 0.0, 1.0])


@lru_cache(maxsize=128)
def slots(radius, step):
    """Separate lower extensions inside the shaft cage on a triangular grid."""
    if radius < 0:
        return np.empty((0, 2))
    m = ceil(2 * radius / step)
    return np.array(
        [
            (x, y)
            for i in range(-m, m + 1)
            for j in range(-m, m + 1)
            if (x := (i + 0.5 * (j % 2)) * step) ** 2 + (y := j * step * sqrt(3) / 2) ** 2 <= radius**2
        ],
        float,
    )


def schedule(items, shaft, o, *, diameter=None):
    """One bar diameter per head. Never reduce area to fit fewer slots."""
    best = None
    fy = min(420, o["cageFy"])
    for db in (diameter,) if diameter else (16, 20, 22, 25, 28, 32):
        step = db + max(40, 1.5 * db)
        radius = shaft["radius"] - shaft["db"] / 2 - db / 2 - max(40, 1.5 * max(shaft["db"], db))
        grid = slots(radius, step)
        area = pi * db**2 / 4
        counts = [ceil(row["area"] / area) for row in items]
        total = sum(counts)
        ld = ceil(max(300, fy * db / (1.1 * sqrt(o["fc"]) * min(2.5, step / (2 * db)))))
        rank = (
            max(0, total - len(grid)),
            max(
                0,
                total * area + shaft["count"] * pi * shaft["db"] ** 2 / 4 - 0.06 * pi * o["pileD"] ** 2 / 4,
            ),
            total * area,
            ld,
            total,
        )
        if best is None or rank < best[0]:
            best = (
                rank,
                dict(
                    db=db,
                    step=step,
                    ld=ld,
                    top=ceil(ld * 1.3),
                    grid=grid,
                    counts=counts,
                    area=area,
                    radius=db * (3.5 if db <= 25 else 4.5),
                ),
            )
    return best[1]


def arc(p, a, b, r):
    """Tangent circular fillet between two unit directions, at their intersection."""
    angle = np.arccos(np.clip(a @ b, -1.0, 1.0))
    if angle < 1e-7:
        return np.array([p])
    normal = b - a * (a @ b)
    normal /= np.linalg.norm(normal)
    start = p - a * (r * tan(angle / 2))
    return np.array([start + r * (sin(t) * a + (1 - cos(t)) * normal) for t in np.linspace(0, angle, 13)])


def centerline(line, radius):
    start, p, q, end = np.array(line)
    a = (q - p) / np.linalg.norm(q - p)
    b = (end - q) / np.linalg.norm(end - q)
    return np.vstack((start, arc(p, UP, a, radius), arc(q, a, b, radius), end))


def bend(start, target, spec, extent, length, rise=180, turns=None):
    """Vertical leg in shaft, inclined run and full horizontal anchorage.
    Pick a return direction that fits, never clip an unavailable tail.
    """
    r = spec["radius"]
    p = start + UP * max(rise, r + 40)
    q = target
    v = q - p
    if v[2] <= 0 or np.linalg.norm(v) < 2 * r:
        return None
    v /= np.linalg.norm(v)
    lead = r * tan(np.arccos(np.clip(v[2], 0.0, 1.0)) / 2)
    lower = start - UP * spec["ld"]
    if lower[2] < 75 - length:
        return None
    clear = 75 + spec["db"] / 2
    if min(q[2], extent[2] - q[2]) < clear:
        return None
    if np.any(abs(q[:2]) + clear > extent[:2]):
        return None
    theta = np.arctan2(v[1], v[0])
    for turn in turns or (0, pi / 4, -pi / 4, pi / 2, -pi / 2, 3 * pi / 4, -3 * pi / 4):
        d = np.array([cos(theta + turn), sin(theta + turn), 0.0])
        roll = r * tan(np.arccos(np.clip(v @ d, -1.0, 1.0)) / 2)
        end = q + (roll + spec["top"]) * d
        if np.any(abs(end[:2]) + clear > extent[:2]) or lead + roll >= np.linalg.norm(q - p):
            continue
        return np.array([lower, p, q, end]).tolist()


def too_close(a, b, c, d, minimum):
    def dot(x, y):
        return (x * y).sum(1)

    def gap(z, u):
        t = np.clip(dot(z, u) / dot(u, u), 0, 1)
        diff = z - t[:, None] * u
        return dot(diff, diff)

    u, v, z = b - a, d - c, c - a
    d2 = np.minimum.reduce((gap(z, u), gap(z + v, u), gap(-z, v), gap(u - z, v)))
    uu, vv, uv = dot(u, u), dot(v, v), dot(u, v)
    den = uu * vv - uv * uv
    s = np.divide(dot(z, u) * vv - dot(z, v) * uv, den, out=np.zeros(len(u)), where=den > 1e-8)
    t = np.divide(dot(z, u) * uv - dot(z, v) * uu, den, out=np.zeros(len(u)), where=den > 1e-8)
    inside = (s > 0) & (s < 1) & (t > 0) & (t < 1)
    w = z + v * t[:, None] - u * s[:, None]
    d2 = np.where(inside, np.minimum(dot(w, w), d2), d2)
    return d2 < (minimum - 1.0e-4) ** 2


def sagitta(curve, radius):
    """Maximum gap between each rendered chord and the nominal circular bar."""
    pad = np.zeros(len(curve) - 1)
    # Arcs have 12 chords. A vertical first tangent uses a single point.
    for start in [1, 14] if len(curve) == 28 else [len(curve) - 14]:
        part = slice(start, start + 12)
        lengths = np.linalg.norm(np.diff(curve[start : start + 13], axis=0), axis=1)
        pad[part] = radius - np.sqrt(np.maximum(0.0, radius**2 - (lengths / 2) ** 2))
    return pad


def clash(lines, diameters, pairs=None, obstacles=(), *, bend_radii=None):
    """Bar-to-bar clear distance screen for the new bars only. Closest
    approach of finite chord pairs, including parallel and end contacts.
    """
    if not lines:
        return set()
    count = len(lines)
    if obstacles:
        lines = lines + [ob[0] for ob in obstacles]
        diameters = diameters + [ob[1] for ob in obstacles]
    a = np.vstack([line[:-1] for line in lines])
    b = np.vstack([line[1:] for line in lines])
    ids = np.repeat(np.arange(len(lines)), [len(line) - 1 for line in lines])
    dia = np.asarray(diameters)[ids]
    reach = dia / 2 + max(25, max(diameters)) / 2
    lo = np.minimum(a, b) - reach[:, None]
    hi = np.maximum(a, b) + reach[:, None]
    if bend_radii is not None:
        tolerance = np.concatenate(
            [sagitta(curve, radius) for curve, radius in zip(lines[:count], bend_radii)]
            + [np.zeros(len(curve) - 1) for curve in lines[count:]]
        )
        reach += tolerance
    # Spatial hash broad phase. Small boxes for bends, long chords use
    # overlapping cells along their axis rather than the entire cap.
    boxes = defaultdict(list)
    for i, (p, q) in enumerate(zip(a, b)):
        pieces = max(1, ceil(abs(q - p).max() / 200))
        pts = np.linspace(p, q, pieces + 1) if pieces > 1 else (p, q)
        cells = set()
        for x, y in zip(pts, pts[1:]):
            low = np.floor((np.minimum(x, y) - reach[i]) / 250).astype(int)
            h = np.floor((np.maximum(x, y) + reach[i]) / 250).astype(int)
            for u in range(low[0], h[0] + 1):
                for v in range(low[1], h[1] + 1):
                    for w in range(low[2], h[2] + 1):
                        cells.add((u, v, w))
        for cell in cells:
            boxes[cell].append(i)
    bad = set()

    for cell in boxes.values():
        if len(cell) < 2:
            continue
        ii = np.asarray(cell)
        i, j = np.triu_indices(len(ii), 1)
        i, j = ii[i], ii[j]
        hit = (ids[i] < count) & (ids[i] != ids[j]) & (lo[i] <= hi[j]).all(1) & (lo[j] <= hi[i]).all(1)
        if not np.any(hit):
            continue
        i, j = i[hit], j[hit]
        minimum = (dia[i] + dia[j]) / 2 + np.maximum(25, np.maximum(dia[i], dia[j]))
        minimum = np.where(ids[j] < count, minimum, (dia[i] + dia[j]) / 2)
        if bend_radii is not None:
            minimum += tolerance[i] + tolerance[j]
        mask = too_close(a[i], b[i], a[j], b[j], minimum)
        if pairs is not None:
            pairs.update(
                (min(x, y), max(x, y)) for x, y in zip(ids[i[mask]].tolist(), ids[j[mask]].tolist())
            )
        bad.update(ids[i[mask]].tolist())
        bad.update(ids[j[mask & (ids[j] < count)]].tolist())
    return bad


def reinforce(path, choice, o, route=None):
    from .metal_cap_nodes import BAR

    graph = path["diagram"]
    nodes = 1000 * np.asarray(graph["nodes"])
    g = choice["groups"][0]
    shaft = g["shaft"]
    limit = np.array([*np.multiply(500, g["size"]), 1000 * choice["h"]])
    bypile = defaultdict(list)
    rows = []
    for item in graph["demands"]:
        p = item["b"] - graph["firstPile"] + 1
        if p > 0:
            bypile[p].append(item)
    steel = 0.0
    maximum = 0.0
    missing = 0
    bars = []
    lines = []
    layers = defaultdict(int)
    for pid, items in sorted(bypile.items()):
        spec = schedule(items, shaft, o, diameter=BAR if route == "NODAL" else None)
        grid = spec["grid"]
        db = spec["db"]
        count = sum(spec["counts"])
        gross = pi * o["pileD"] ** 2 / 4
        maximum = max(maximum, (spec["area"] * count + pi * shaft["db"] ** 2 * shaft["count"] / 4) / gross)
        for item, n in sorted(zip(items, spec["counts"]), key=lambda e: -e[0]["area"]):
            a, b = item["a"], item["b"]
            ref = f"P{pid} · {a}–{b}"
            row = dict(
                item,
                pile=pid,
                name=ref,
                count=n,
                db=db,
                provided=spec["area"] * n,
                ld=spec["ld"],
                upper=spec["top"],
                radius=spec["radius"],
                lines=[],
                conflicts=[],
            )
            rows.append(row)
            if len(grid) < n:
                missing += n
                continue
            # Allocate outward sectors to avoid crossed lower legs.
            direction = nodes[a, :2] - nodes[b, :2]
            direction = direction / max(1.0e-7, np.linalg.norm(direction))
            transverse = np.array([-direction[1], direction[0]])
            if not transverse.any():
                transverse[0] = 1
            desired = (np.arange(n) - (n - 1) / 2) * spec["step"]
            if np.max(abs(desired)) > 450:
                missing += n
                continue
            # Stagger horizontal tails converging at each shared truss node.
            # The offset is a detailing trial, not extra nodal capacity.
            layer = layers[a]
            layers[a] += 1
            shift = (0, 72, -72, 144, -144)[layer % 5]
            if nodes[a, 2] + shift > limit[2] - 120:
                shift = -abs(shift)
            for offset in desired:
                j = int(np.argmin(np.linalg.norm(grid - direction * 165 - transverse * offset, axis=1)))
                lower = nodes[b] + np.r_[grid[j], 0]
                upper = nodes[a] + np.r_[transverse * offset - direction * 70, shift]
                line = bend(lower, upper, spec, limit, o["pileLength"] * 1000)
                if line is None:
                    missing += 1
                    continue
                grid = np.delete(grid, j, axis=0)
                row["lines"].append(line)
                bars.append((row, len(row["lines"]) - 1))
                points = centerline(line, spec["radius"])
                lines.append(points)
                steel += float(
                    np.linalg.norm(np.diff(points, axis=0), axis=1).sum() * spec["area"] * 7.85e-6
                )
    info = None
    move = set()
    if route:
        from . import metal_cap_route

        pairs, info = metal_cap_route.route(bars, lines, choice, o, route)
        steel = sum(
            float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum() * pi * row["db"] ** 2 / 4 * 7.85e-6)
            for line, (row, _) in zip(lines, bars)
        )
        move = {a for a, b in pairs if b >= len(bars)}
        bad = {i for pair in pairs for i in pair if i < len(bars)}
        pairs = {(a, b) for a, b in pairs if b < len(bars)}
    else:
        pairs = set()
        bad = clash(lines, [row["db"] for row, i in bars], pairs)
    # Greedy independent set, retaining the largest demanded ties first.
    # This is an inspection aid only. No capacity credit for partial detailing.
    adjacency = defaultdict(set)
    for x, y in pairs:
        adjacency[x].add(y)
        adjacency[y].add(x)
    for j in sorted(bad, key=lambda i: (-bars[i][0]["area"], len(adjacency[i]), i)):
        if j not in move:
            move.update(adjacency[j])
    for j in sorted(move):
        row, index = bars[j]
        row.setdefault("move", []).append(index)
    for j in sorted(bad):
        row, index = bars[j]
        row["conflicts"].append(index)
    issues = []
    if missing:
        issues.append(f"Sin espacio para {missing} barras completas con anclaje.")
    if len(rows) != len(graph["demands"]):
        issues.append("Tirantes entre niveles sin arranque directo en pilote.")
    if maximum > 0.06:
        issues.append("Congestión en arranques · cuantía conjunta mayor del 6 %.")
    if bad:
        issues.append(
            f"Separación insuficiente en {len(bad)} barras. Revisar la reubicación de {len(move)}."
        )
    return dict(
        bars=len(bars),
        ties=len(rows),
        unplaced=missing,
        unsupported=len(graph["demands"]) - len(rows),
        conflicts=len(bad),
        relocate=len(move),
        kg=steel,
        rho=maximum,
        issues=issues,
        schedule=rows,
        **(dict(routing=info) if info else {}),
    )
