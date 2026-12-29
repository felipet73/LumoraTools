"""Adaptive MITC4 deck with distributed wheel pressures and elastic bearing patches."""

from bisect import bisect_left, bisect_right
from math import sqrt, radians, tan
import numpy as np
from .road_grade import check
from .road_structure import vehicles
from .road_shell import panel, web, plan

LIMIT = 720
BOUNDS = dict(
    wheelL=(0.08, 1),
    wheelW=(0.08, 0.65),
    dualGap=(0, 0.4),
    padL=(0.08, 1.5),
    padW=(0.08, 1.5),
    bedK=(10000, 1000000000),
    samples=(2, 10),
    passes=(2, 6),
    tol=(0.005, 0.15),
)


def validate(r, fields):
    c = r["shell"]["contact"]
    fields(c, BOUNDS)
    width = c["wheelW"] * (2 if c["dualGap"] else 1) + c["dualGap"]
    p = r["spatial"]
    check(
        all(type(c[k]) is int for k in ("passes", "samples"))
        and width
        <= min(2 * p["edge"], p["track"], 3 - p["track"] if r["structure"]["lanes"] > 1 else p["track"])
        and c["padW"] <= r["foundation"]["width"] / r["structure"]["girders"],
        "Revisa huellas, separación de ruedas, apoyos y número entero de pasos.",
    )


def segments(axis, start, end):
    for i in range(max(0, bisect_right(axis, start) - 1), min(len(axis) - 1, bisect_left(axis, end))):
        a, b = axis[i : i + 2]
        l, h = max(a, start), min(b, end)
        if h > l:
            yield i, l, h, a, b - a


def gauss(axis, lo, hi):
    for i, l, h, a, d in segments(axis, lo, hi):
        for sign in (-1, 1):
            x = (l + h + sign * (h - l) / sqrt(3)) / 2
            yield i, x, (x - a) / d, (h - l) / 2


def footprint(xs, ys, at, y, c, k):
    """Consistent unit pressure. Integrate hats on the clipped tire. k is tan(skew)."""
    L, W = c["wheelL"], c["wheelW"]
    values = {}
    for j, l, h, b, dy in segments(ys, y - W / 2, y + W / 2):
        # Split at each change of the longitudinal clipping limits.
        cuts = [l, h]
        if k:
            for station in xs:
                for u in (-L / 2, L / 2):
                    v = (at + u - station) / k
                    if l < v < h:
                        cuts.append(v)
        cuts.sort()
        for start, end in zip(cuts, cuts[1:]):
            for sign in (-1, 1):
                z = (start + end + sign * (end - start) / sqrt(3)) / 2
                center = at - k * z
                t = (z - b) / dy
                for i, left, right, a, dx in segments(xs, center - L / 2, center + L / 2):
                    s = ((left + right) / 2 - a) / dx
                    f = (right - left) * (end - start) / (2 * L * W)
                    for m, v in ((i, 1 - s), (i + 1, s)):
                        for n, r in ((j, 1 - t), (j + 1, t)):
                            id = (m * len(ys) + n) * 5 + 2
                            values[id] = values.get(id, 0.0) + f * v * r
    return values


def tires(c, center, track, single):
    gap = c["dualGap"]
    split = (c["wheelW"] + gap) / 2
    for sign in (-1, 1):
        y = center + sign * track / 2
        if single or not gap:
            yield y, 0.5
        else:
            yield y - split, 0.25
            yield y + split, 0.25


def centers(a, p, w):
    lo = p["edge"] + p["track"] / 2
    hi = w - lo - 3 * (a["lanes"] - 1)
    return [[start + 3 * j - w / 2 for j in range(a["lanes"])] for start in (lo, (lo + hi) / 2, hi)]


def forces(s, a, p, w, dead, loc, xs, ys, webs):
    c = s["contact"]
    anchors = [x + (z - x) * j / c["samples"] for x, z in zip(loc, loc[1:]) for j in range(c["samples"])] + [
        loc[-1]
    ]
    count = 10 * len(anchors)
    F = np.zeros((len(xs) * len(ys) * 5, 4 + 3 * count))
    k = tan(radians(s["skew"]))
    for i, x in enumerate(xs):
        length = (xs[min(len(xs) - 1, i + 1)] - xs[max(0, i - 1)]) / 2
        for j in webs:
            F[(i * len(ys) + j) * 5 + 2, 0] = dead * length / len(webs)
    for band, lanes in enumerate(centers(a, p, w)):
        for y in lanes:
            j = min(len(ys) - 2, max(0, bisect_left(ys, y) - 1))
            t = (y - ys[j]) / (ys[j + 1] - ys[j])
            for i in range(len(xs)):
                weight = (xs[min(len(xs) - 1, i + 1)] - xs[max(0, i - 1)]) / 2 * a["lane"]
                id = (i * len(ys) + j) * 5 + 2
                F[id, 1 + band] += weight * (1 - t)
                F[id + 5, 1 + band] += weight * t
        cache = {}
        col = 4 + band * count
        for v in vehicles(a):
            for sign in (1, -1):
                for x, _ in v:
                    for anchor in anchors:
                        for u, axle in v:
                            at = anchor + sign * (u - x)
                            single = len(v) == 3 and u == 0
                            if (at, single) not in cache:
                                values = {}
                                if xs[0] - w <= at <= xs[-1] + w:
                                    for lane in lanes:
                                        for y, f in tires(c, lane, p["track"], single):
                                            for id, value in footprint(xs, ys, at, y, c, k).items():
                                                values[id] = values.get(id, 0.0) + value * f
                                cache[at, single] = values
                            for id, value in cache[at, single].items():
                                F[id, col] += value * axle * (1 + a["impact"])
                        col += 1
    return F


def supports(c, xs, ys, loc, webs, K):
    pads = []
    L, W = c["padL"], c["padW"]
    check(
        all(b - a >= 2 * L for a, b in zip(loc, loc[1:])),
        "La longitud de los apoyos supera la luz disponible.",
    )
    for line, station in enumerate(loc):
        x = max(xs[0] + L / 2, min(xs[-1] - L / 2, station))
        for j in webs:
            y = ys[j]
            row = {}
            for i, _, t, dx in gauss(xs, x - L / 2, x + L / 2):
                for b, _, u, dy in gauss(ys, y - W / 2, y + W / 2):
                    ids = [(m * len(ys) + n) * 5 + 2 for m in (i, i + 1) for n in (b, b + 1)]
                    N = np.array([(1 - t) * (1 - u), (1 - t) * u, t * (1 - u), t * u])
                    factor = dx * dy * c["bedK"]
                    K[np.ix_(ids, ids)] += factor * np.outer(N, N)
                    for id, v in zip(ids, N):
                        row[id] = row.get(id, 0.0) + factor * v
            pads.append((line, x, y, row))
    return pads


def block_solve(K, F, ny):
    # Adjacent station coupling only. Eliminate one block column at a time.
    d = ny * 5
    fixed = list(range(0, d, 5)) + [1]
    K[fixed, :] = 0
    K[:, fixed] = 0
    K[fixed, fixed] = 1
    U = F.copy()
    for i in range(0, len(F), d):
        a = slice(i, i + d)
        if i:
            prev = slice(i - d, i)
            K[a, a] -= K[a, prev] @ K[prev, a]
            U[a] -= K[a, prev] @ U[prev]
        inv = np.linalg.inv(K[a, a])
        U[a] = inv @ U[a]
        if i + d < len(F):
            b = slice(i + d, i + 2 * d)
            K[a, b] = inv @ K[a, b]
    for i in range(len(F) - 2 * d, -1, -d):
        U[i : i + d] -= K[i : i + d, i + d : i + 2 * d] @ U[i + d : i + 2 * d]
    return U


def analyze(s, a, p, w, depth, dead, lines, ys):
    c = s["contact"]
    h = a["slab"]
    loc = [x[0] for x in lines] + [lines[-1][-1]]
    xs = [v for line in lines for v in line[:-1]] + [loc[-1]]
    n = a["girders"]
    webs = [ys.index(w * ((j + 0.5) / n - 0.5)) for j in range(n)]
    ny = len(ys)
    nx = len(xs)
    coords = np.array([plan(s, x, y) for x in xs for y in ys])
    K = np.zeros((5 * len(coords), 5 * len(coords)))
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    panels = []
    beams = [[] for line in lines]
    for i in range(nx - 1):
        section = bisect_right(loc, xs[i]) - 1
        for j in range(ny - 1):
            b = i * ny + j
            ids = [b, b + ny, b + ny + 1, b + 1]
            idx = [5 * v + d for v in ids for d in range(5)]
            k, r = panel(coords[ids], E, h)
            K[np.ix_(idx, idx)] += k
            panels.append((idx, r))
            if j in webs:
                idx = idx[:10]
                k, r = web(coords[ids[:2]], E, a["web"], depth - h, depth / 2)
                K[np.ix_(idx, idx)] += k
                beams[section].append((idx, r))
    pads = supports(c, xs, ys, loc, webs, K)
    F = forces(s, a, p, w, dead, loc, xs, ys, webs)
    U = block_solve(K, F, ny)

    def extrema(v):
        mobile = v[..., 4:].reshape(*v.shape[:-1], 3, -1)
        low, high = mobile.min(axis=-1), mobile.max(axis=-1)
        live = v[..., 1:4]
        lo = np.minimum(0, (live + low).min(axis=-1))
        hi = np.maximum(0, (live + high).max(axis=-1))
        base = a["deadFactor"] * v[..., 0]
        pos = np.maximum(0, base + a["liveFactor"] * hi)
        neg = np.maximum(0, -base - a["liveFactor"] * lo)
        swing = np.maximum(0, high.max(axis=-1)) - np.minimum(0, low.min(axis=-1))
        return pos, neg, swing, hi, lo

    results = []
    for group in beams:
        pos, neg, swing, _, _ = extrema(np.array([r @ U[idx] for idx, r in group]))
        peak = np.maximum(pos, neg).max(axis=0)
        results.append(
            dict(
                positive=float(pos[:, :2].max()),
                negative=float(neg[:, :2].max()),
                shear=float(peak[2]),
                torque=float(peak[3]),
                axial=float(peak[4]),
                swing=float(swing[:, :2].max()),
                axialSwing=float(swing[:, 4].max()),
            )
        )
    pos, neg, swing, _, _ = extrema(np.array([r @ U[idx] for idx, r in panels]))
    peak = np.maximum(pos, neg)
    field = (peak[:, :2].max(axis=1) + peak[:, 2]).reshape(nx - 1, ny - 1)
    reactions = np.zeros((len(loc), F.shape[1]))
    pressures = []
    for line, x, y, weights in pads:
        v = sum(f * U[i] for i, f in weights.items())
        reactions[line] += v
        _, _, _, hi, lo = extrema(v)
        area = c["padL"] * c["padW"]
        pressures.append([line, x, y, float((v[0] + lo) / area), float((v[0] + hi) / area)])
    residual = float(abs(F[2::5].sum(axis=0) - reactions.sum(axis=0)).max())
    _, _, _, hi, lo = extrema(reactions)
    report = dict(
        nodes=nx * ny,
        elements=len(panels),
        cases=F.shape[1] - 4,
        balance=residual,
        plate=float(peak[:, :2].max() + peak[:, 2].max()),
        membrane=float(peak[:, 3:].max()),
        plateSwing=float(swing[:, :2].max() + swing[:, 2].max()),
        girders=results,
        bearings=[
            dict(dead=float(r[0]), live=float(hi[i]), minimum=float(r[0] + lo[i]))
            for i, r in enumerate(reactions)
        ],
    )
    offsets = np.cumsum([len(line) - 1 for line in lines])[:-1]
    return report, pressures, list(np.split(field, offsets))


def refine(axis, values, marks, divisor):
    """Split high-response, high-gradient and contact bands, with deterministic ties."""
    peak = max(1e-9, float(max(values)))

    def score(i):
        distance = axis[i + 1] - axis[i]
        gradient = max(abs(values[i] - values[j]) for j in (max(0, i - 1), min(len(values) - 1, i + 1)))
        contact = any(axis[i] - 1e-9 <= x <= axis[i + 1] + 1e-9 for x in marks)
        value = distance * (0.25 + (values[i] + gradient) / peak + (0.55 if contact else 0))
        return (-int(value * 1e6 + 0.5), i)

    chosen = sorted(range(len(values)), key=score)[: (len(values) + divisor - 1) // divisor]
    return sorted(axis + [(axis[i] + axis[i + 1]) / 2 for i in chosen])


def metrics(report, pads, s, h):
    # Relative variation of equivalent fatigue damage with the steel area held fixed.
    g = report["girders"]
    return [
        [report["plate"]],
        [report["membrane"]],
        *[[v[k] for v in g] for k in ("positive", "negative", "shear", "torque", "axial")],
        *[[v[k] for v in report["bearings"]] for k in ("dead", "live", "minimum")],
        [x[3] for x in pads],
        [x[4] for x in pads],
        [report["plateSwing"] ** s["slope"]],
        [(v["swing"] + 0.4 * h * v["axialSwing"]) ** s["slope"] for v in g],
    ]


def relative(a, b):
    den = max(1e-6, *map(abs, a), *map(abs, b))
    return max(abs(x - y) for x, y in zip(a, b)) / den


def run_level(s, a, p, w, depth, dead, lines, ys):
    if s["continuous"] or len(lines) == 1:
        return analyze(s, a, p, w, depth, dead, lines, ys)
    parts = [analyze(s, a, p, w, depth, dead, [line], ys) for line in lines]
    bearings = [dict(dead=0.0, live=0.0, minimum=0.0) for _ in range(len(lines) + 1)]
    pads = []
    fields = []
    items = []
    for i, (part, press, values) in enumerate(parts):
        items.append(part)
        fields.extend(values)
        pads.extend([[j + i, *v] for j, *v in press])
        for j, row in enumerate(part["bearings"]):
            for k, v in row.items():
                bearings[i + j][k] += v
    return (
        dict(
            **{k: sum(t[k] for t in items) for k in ("nodes", "elements", "cases")},
            **{k: max(t[k] for t in items) for k in ("balance", "plate", "membrane", "plateSwing")},
            girders=[t["girders"][0] for t in items],
            bearings=bearings,
        ),
        pads,
        fields,
    )


def adaptive(s, a, p, w, depth, dead, loc):
    c = s["contact"]
    m = s["panels"]
    n = a["girders"]
    lines = [[x + (z - x) * i / m for i in range(m)] + [z] for x, z in zip(loc, loc[1:])]
    ys = [-w / 2, *[w * ((j + 0.5) / n - 0.5) for j in range(n)], w / 2]
    wheels = [y for lanes in centers(a, p, w) for lane in lanes for y, _ in tires(c, lane, p["track"], False)]
    marks = [*wheels, *ys[1:-1]]
    levels = []
    previous = None
    streak = 0
    for step in range(c["passes"] + 1):
        report, pads, field = run_level(s, a, p, w, depth, dead, lines, ys)
        current = metrics(report, pads, s, depth - a["slab"])
        errors = [relative(x, y) for x, y in zip(previous, current)] if previous else [0.0] * len(current)
        previous = current
        error = max(errors)
        streak = streak + 1 if step and error <= c["tol"] and report["balance"] <= 1e-5 else 0
        levels.append(
            dict(
                **{k: report[k] for k in ("nodes", "elements", "balance", "plate", "membrane")},
                negative=max(v["negative"] for v in report["girders"]),
                peak=max(v[4] for v in pads),
                changes=[
                    max(errors[:2]),
                    max(errors[2:7]),
                    max(errors[7:10]),
                    max(errors[10:12]),
                    max(errors[12:]),
                ],
                error=error,
            )
        )
        if streak >= 2:
            reason = 0
            break
        if step == c["passes"]:
            reason = 1
            break
        new_x = [refine(xs, values.max(axis=1), [xs[0], xs[-1]], 3) for xs, values in zip(lines, field)]
        new_y = refine(ys, np.concatenate(field).max(axis=0), marks, 4)
        count = (sum(map(len, new_x)) - (len(lines) - 1) * s["continuous"]) * len(new_y)
        if count > LIMIT:
            reason = 2
            break
        lines, ys = new_x, new_y
    tracks = [[share, y] for lane in centers(a, p, w)[1] for y, share in tires(c, lane, p["track"], False)]
    report["contact"] = dict(
        tracks=tracks,
        levels=levels,
        x=lines,
        y=ys,
        pads=pads,
        reason=reason,
        converged=reason == 0,
        compression=min(x[3] for x in pads) >= -1e-5,
    )
    return report
