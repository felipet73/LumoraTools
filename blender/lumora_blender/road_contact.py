"""Adaptive MITC4 and quadratic Q9 deck with distributed wheel pressures and elastic bearing patches."""

from functools import lru_cache
import json
from bisect import bisect_left, bisect_right
from math import sqrt, radians, tan
import numpy as np
from .road_grade import check
from .road_structure import vehicles
from . import road_local as local, road_target as target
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
    if "sweeps" in c:
        check(type(c["sweeps"]) is int and 2 <= c["sweeps"] <= 4, "Usa de 2 a 4 refinamientos del barrido.")
    if "submodel" in c:
        check(
            "focus" in c and type(c["submodel"]) is int and c["submodel"] == 1,
            "Activa el refinamiento dirigido Q9 antes del submodelo local.",
        )
    if "focus" in c:
        check(
            c.get("order") == 2 and type(c["focus"]) is int and 0 <= c["focus"] <= 5,
            "Selecciona Q9 y un vano de 1 a 5, o cero para todos.",
        )
    if "order" in c:
        check(
            "cut" in c and type(c["order"]) is int and c["order"] == 2,
            "Activa cortes físicos para la lámina Q9.",
        )
    if "cut" in c:
        check(
            "local" in c and type(c["cut"]) in (float, int) and 0.1 <= c["cut"] <= 2,
            "Usa malla local y un corte de 0,10 a 2 m.",
        )
    if "local" in c:
        check(
            "sweeps" in c and type(c["local"]) is int and 5 <= c["local"] <= 30,
            "Activa el barrido y refina entre el 5 y el 30 % de los paneles.",
        )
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


def forces(s, a, p, w, dead, loc, xs, ys, webs, mesh=None):
    c = s["contact"]
    anchors = [x + (z - x) * j / c["samples"] for x, z in zip(loc, loc[1:]) for j in range(c["samples"])] + [
        loc[-1]
    ]
    if "_stations" in s:
        anchors = [x for line in s["_stations"] for x in line[:-1]] + [loc[-1]]
    anchors = s.get("_batch", anchors)
    trains = vehicles(a)[:1] if s.get("_fatigue") else vehicles(a)
    count = 2 * sum(map(len, trains)) * len(anchors)
    F = np.zeros((mesh.K.size if mesh else len(xs) * len(ys) * 5, 4 + 3 * count))
    k = tan(radians(s["skew"]))
    if mesh:
        for _, x, z, i, j in mesh.segments:
            for node in (i, j):
                for master, v in mesh.trace[node].items():
                    F[5 * master + 2, 0] += v * dead * (z - x) / (2 * len(webs))
    for i, x in enumerate([] if mesh else xs):
        length = (xs[min(len(xs) - 1, i + 1)] - xs[max(0, i - 1)]) / 2
        for j in webs:
            F[(i * len(ys) + j) * 5 + 2, 0] = dead * length / len(webs)
    for band, lanes in enumerate(centers(a, p, w)):
        for y in lanes:
            if mesh:
                mesh.line(F, y, 1 + band, a["lane"])
                continue
            j = min(len(ys) - 2, max(0, bisect_left(ys, y) - 1))
            t = (y - ys[j]) / (ys[j + 1] - ys[j])
            for i in range(len(xs)):
                weight = (xs[min(len(xs) - 1, i + 1)] - xs[max(0, i - 1)]) / 2 * a["lane"]
                id = (i * len(ys) + j) * 5 + 2
                F[id, 1 + band] += weight * (1 - t)
                F[id + 5, 1 + band] += weight * t
        cache = {}
        col = 4 + band * count
        for v in trains:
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
                                            for id, value in (
                                                mesh.wheel(at, y, c, k, footprint)
                                                if mesh
                                                else footprint(xs, ys, at, y, c, k)
                                            ).items():
                                                values[id] = values.get(id, 0.0) + value * f
                                cache[at, single] = values
                            for id, value in cache[at, single].items():
                                F[id, col] += value * axle * (1 + a["impact"])
                        col += 1
    return F


def supports(c, xs, ys, loc, webs, K, patches=None, mesh=None):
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
            points = []
            if mesh:
                for ids, N, area in mesh.springs(x, y, L, W, gauss):
                    factor = area * c["bedK"]
                    points.append((ids, N, factor))
                    K.add(ids, factor * np.outer(N, N))
                    for id, v in zip(ids, N):
                        row[id] = row.get(id, 0) + factor * v
            for i, _, t, dx in gauss([] if mesh else xs, x - L / 2, x + L / 2):
                for b, _, u, dy in gauss(ys, y - W / 2, y + W / 2):
                    ids = [(m * len(ys) + n) * 5 + 2 for m in (i, i + 1) for n in (b, b + 1)]
                    N = np.array([(1 - t) * (1 - u), (1 - t) * u, t * (1 - u), t * u])
                    factor = dx * dy * c["bedK"]
                    if patches is not None:
                        points.append((ids, N, factor))
                    K[np.ix_(ids, ids)] += factor * np.outer(N, N)
                    for id, v in zip(ids, N):
                        row[id] = row.get(id, 0.0) + factor * v
            if patches is not None:
                patches.append(points)
            pads.append((line, x, y, row))
    return pads


def block_solve(K, F, ny, factored=False):
    if isinstance(K, local.Sparse):
        return K.solve(F)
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
            if not factored:
                K[a, a] -= K[a, prev] @ K[prev, a]
            U[a] -= K[a, prev] @ U[prev]
        if not factored:
            K[a, a] = np.linalg.inv(K[a, a])
        inv = K[a, a]
        U[a] = inv @ U[a]
        if not factored and i + d < len(F):
            b = slice(i + d, i + 2 * d)
            K[a, b] = inv @ K[a, b]
    for i in range(len(F) - 2 * d, -1, -d):
        U[i : i + d] -= K[i : i + d, i + d : i + 2 * d] @ U[i + d : i + 2 * d]
    return U


def combinations(v, a):
    # Return gravity, gravity + lane, loaded service and factored design columns.
    n = (v.shape[-1] - 4) // 3
    out = np.empty((*v.shape[:-1], 4 + 6 * n))
    out[..., 0] = v[..., 0]
    for i in range(3):
        cols = slice(4 + i * n, 4 + (i + 1) * n)
        live = v[..., cols] + v[..., 1 + i, None]
        out[..., 1 + i] = v[..., 0] + v[..., 1 + i]
        out[..., cols] = v[..., 0, None] + live
        out[..., 4 + (i + 3) * n : 4 + (i + 4) * n] = (
            a["deadFactor"] * v[..., 0, None] + a["liveFactor"] * live
        )
    return out


def unilateral(K, U, patches, ny):
    """Release tensile Gauss springs. Use the original factorization as a condensed flexibility operator."""
    # For K=Kdeck+N'kN solve K u = F + N'k min(Nu,0).
    pts = [pt for patch in patches for pt in patch]
    width = max(len(v[0]) for v in pts)
    ids = np.array([i + [i[0]] * (width - len(i)) for i, _, _ in pts])
    N = np.array([list(w) + [0.0] * (width - len(w)) for _, w, _ in pts])
    factors = np.array([v[2] for v in pts])

    def disp(u):
        return sum(u[idx] * b[:, None] for idx, b in zip(ids.T, N.T))

    movement = disp(U)
    live = np.flatnonzero(movement.min(axis=0) < 0)
    residual = 0.0
    iterations = 0
    if len(live):
        # Condense to the released springs. Reuse the band factors for unit responses.
        influence = {}
        for iterations in range(1, 17):
            groups = {}
            for i in live:
                key = tuple(np.flatnonzero(movement[:, i] < -1e-13))
                groups.setdefault(key, []).append(i)
            pending = []
            missing = sorted({int(j) for key in groups for q in key for j in ids[q]} - influence.keys())
            if missing:
                unit = np.zeros((len(U), len(missing)))
                unit[missing, np.arange(len(missing))] = 1
                for j, col in zip(missing, block_solve(K, unit, ny, True).T):
                    influence[j] = col
            for key, cols in groups.items():
                nodes = sorted({int(j) for q in key for j in ids[q]})
                attempt = U[:, cols].copy()
                if nodes:
                    ix = {v: i for i, v in enumerate(nodes)}
                    G = np.column_stack([influence[j] for j in nodes])
                    C = np.zeros((len(nodes), len(nodes)))
                    for q in key:
                        active, shape, _ = pts[q]
                        loc = [ix[j] for j in active]
                        C[np.ix_(loc, loc)] += factors[q] * np.outer(shape, shape)
                    system = np.eye(len(nodes)) - G[nodes] @ C
                    try:
                        local = np.linalg.solve(system, attempt[nodes])
                    except np.linalg.LinAlgError:
                        residual = max(1.0, residual)
                        continue
                    attempt += G @ (C @ local)
                gap = disp(attempt)
                mismatch = np.minimum(gap, 0.0)
                if key:
                    mismatch[list(key)] = np.maximum(gap[list(key)], 0.0)
                errors = (np.abs(mismatch) * factors[:, None]).sum(axis=0)
                for n, i in enumerate(cols):
                    movement[:, i] = gap[:, n]
                    if errors[n] <= 1e-7 or iterations == 16:
                        residual = max(residual, float(errors[n]))
                        U[:, i] = attempt[:, n]
                    else:
                        pending.append(i)
            live = pending
            if not live:
                break
    forces = []
    loss = []
    i = 0
    for patch in patches:
        j = i + len(patch)
        weights = factors[i:j, None]
        forces.append((np.maximum(movement[i:j], 0.0) * weights).sum(axis=0))
        loss.append(float(((movement[i:j] < -1e-11) * weights).sum(axis=0).max() / weights.sum()))
        i = j
    return forces, loss, iterations, residual


def combined_bounds(v, a):
    n = (v.shape[-1] - 4) // 6
    g = v[..., 0]
    service = v[..., 4 : 4 + 3 * n]
    design = v[..., 4 + 3 * n :]
    peak = np.maximum(0, np.maximum(g * a["deadFactor"], design.max(axis=-1)))
    low = np.maximum(0, np.maximum(-g * a["deadFactor"], -design.min(axis=-1)))
    swing = service.reshape(*service.shape[:-1], 3, n) - v[..., 1:4, None]
    return (
        peak,
        low,
        np.maximum(0, swing.max(axis=(-1, -2))) - np.minimum(0, swing.min(axis=(-1, -2))),
        np.maximum(0, service.max(axis=-1) - g),
        np.minimum(0, service.min(axis=-1) - g),
    )


def analyze(s, a, p, w, depth, dead, lines, ys, cells=None):
    c = s["contact"]
    h = a["slab"]
    loc = [x[0] for x in lines] + [lines[-1][-1]]
    xs = [v for line in lines for v in line[:-1]] + [loc[-1]]
    n = a["girders"]
    webs = [ys.index(w * ((j + 0.5) / n - 0.5)) for j in range(n)]
    ny = len(ys)
    nx = len(xs)
    mesh = local.Mesh(cells, xs, ys, s, s.get("_faceGrid")) if cells else None
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    panels = []
    beams = [[] for line in lines]
    if mesh:
        K = mesh.K
        panels, beams = mesh.assemble(E, h, a["web"], depth, loc)
    else:
        coords = np.array([plan(s, x, y) for x in xs for y in ys])
        K = np.zeros((5 * len(coords), 5 * len(coords)))
    for i in range(0 if mesh else nx - 1):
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
    patches = [] if "sweeps" in c else None
    pads = supports(c, xs, ys, loc, webs, K, patches, mesh)
    F = forces(s, a, p, w, dead, loc, xs, ys, webs, mesh)
    samples = patches if "_faceGrid" in s else None
    applied = F[2::5].sum(axis=0)
    # The nested grids can have thousands of RHS. Reuse the sparse load buffer.
    U = K.solve_loads(F) if mesh else block_solve(K, F, ny)
    cases = F.shape[1] - 4
    del F
    advanced = bool(patches)
    loss = []
    iterations = 0
    nonlinear_residual = 0.0
    if advanced:
        # A linear superposition is valid only if every sampled patch stays closed.
        closed = True
        for patch in patches:
            values = np.array([sum(n * U[i] for n, i in zip(shape, ids)) for ids, shape, _ in patch])
            if combinations(values, a).min() < -1e-13:
                closed = False
                break
        if closed:
            loss = [0.0] * len(patches)
            patches = None
    if patches:
        U = combinations(U, a)
        applied = combinations(applied, a)
        forces_at, loss, iterations, nonlinear_residual = unilateral(K, U, patches, ny)

    def extrema(v):
        if patches:
            return combined_bounds(v, a)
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

    sections = mesh.sections if mesh else None
    if sections:
        sections.start(U.shape[1])

    # Peak ranges in each physical end zone, before any cut averaging.
    ends = np.zeros((2, 2)) if "_endZone" in s else None

    def panel_groups():
        if mesh and mesh.order == 2:
            # Keep the point extrema and integrate the signed resultants on each cut separately.
            for i, (idx, r) in enumerate(panels):
                response = r @ U[idx]
                sections.panel(i, response)
                bounds = extrema(response[:54].reshape(9, 6, -1))
                point = sections.gauss[bisect_right(loc, mesh.boxes[i][0][0]) - 1]
                point[2] = max(point[2], float(bounds[0][:, 2].max()), float(bounds[1][:, 2].max()))
                point[4] = max(point[4], float(bounds[2][:, 2].max()))
                if ends is not None:
                    left, right = mesh.boxes[i][0]
                    mid = (left + right) / 2
                    for edge, distance in enumerate((mid - loc[0], loc[-1] - mid)):
                        if distance < s["_endZone"][edge]:
                            ends[edge, 0] = max(ends[edge, 0], float(bounds[2][:, :2].max()))
                            ends[edge, 1] = max(ends[edge, 1], float(bounds[2][:, 2].max()))
                yield tuple(v.max(axis=0, keepdims=True) for v in bounds[:3])
            return
        for i in range(0, len(panels), 32):
            responses = np.array([r @ U[idx] for idx, r in panels[i : i + 32]])
            if sections:
                for j, response in enumerate(responses):
                    sections.panel(i + j, response)
            yield extrema(responses)[:3]

    pos, neg, swing = (np.concatenate(parts) for parts in zip(*panel_groups()))
    peak = np.maximum(pos, neg)
    field = peak[:, :2].max(axis=1) + peak[:, 2]
    if not mesh:
        field = field.reshape(nx - 1, ny - 1)
    reactions = np.zeros((len(loc), U.shape[1]))
    pressures = []
    for index, (line, x, y, weights) in enumerate(pads):
        v = forces_at[index] if patches else sum(f * U[i] for i, f in weights.items())
        reactions[line] += v
        _, _, _, hi, lo = extrema(v)
        area = c["padL"] * c["padW"]
        pressures.append([line, x, y, float((v[0] + lo) / area), float((v[0] + hi) / area)])
        if samples:
            # Same signed service cases and Gaussian stations as the independent solver.
            # Clamp only after the unilateral iteration, never the interpolation weights.
            low, high, span = float("inf"), -float("inf"), 0.
            for ids, shape, _ in samples[index]:
                point = c["bedK"] * sum(t * U[m] for m,t in zip(ids,shape))
                if patches:
                    np.maximum(point,0.,out=point)
                _, _, _, top, bottom = extrema(point)
                low=min(low,float(point[0]+bottom))
                high=max(high,float(point[0]+top))
                span=max(span,float(top-bottom))
            pressures[-1].extend((low,high,span))
    difference = applied - reactions.sum(axis=0)
    residual = float(abs(combinations(difference, a) if advanced and not patches else difference).max())
    _, _, _, hi, lo = extrema(reactions)
    report = dict(
        nodes=mesh.count if mesh else nx * ny,
        elements=len(panels),
        cases=cases,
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
    if ends is not None:
        report["_ranges"] = [[float(swing[:, :2].max()), float(swing[:, 2].max())], *ends.tolist()]
    if advanced:
        report.update(loss=loss, iterations=iterations, residual=nonlinear_residual)
    if mesh:
        report["_local"] = mesh.recover(U, extrema, a["web"], depth - h)
        if "focus" in c:
            report["_peaks"] = target.extremes(
                mesh.sections.values, depth - h, a["web"], (report["cases"] // 30), bool(patches), a
            )
        return report, pressures, [field]
    offsets = np.cumsum([len(line) - 1 for line in lines])[:-1]
    return report, pressures, list(np.split(field, offsets))


def refine(axis, values, marks, divisor, edges=()):
    """Split high-response, high-gradient and contact bands, with deterministic ties."""
    peak = max(1e-9, float(max(values)))

    def score(i):
        distance = axis[i + 1] - axis[i]
        gradient = max(abs(values[i] - values[j]) for j in (max(0, i - 1), min(len(values) - 1, i + 1)))
        contact = any(axis[i] - 1e-9 <= x <= axis[i + 1] + 1e-9 for x in marks)
        edge = any(axis[i] + 0.2 * distance <= z <= axis[i + 1] - 0.2 * distance for z in edges)
        value = distance * (
            (1.0 if edge else 0.0) + 0.25 + (values[i] + gradient) / peak + (0.55 if contact else 0)
        )
        return (-int(value * 1e6 + 0.5), i)

    chosen = sorted(range(len(values)), key=score)[: (len(values) + divisor - 1) // divisor]

    def cut(i):
        mid = (axis[i] + axis[i + 1]) / 2
        options = [x for x in edges if abs(x - mid) <= 0.3 * (axis[i + 1] - axis[i])]
        return min(options, key=lambda x: (round(abs(x - mid), 9), x)) if options else mid

    return sorted(axis + [cut(i) for i in chosen])


def metrics(report, pads, s, h):
    # Relative variation of equivalent fatigue damage with the steel area held fixed.
    g = report["girders"]
    data = [
        [report["plate"]],
        [report["membrane"]],
        *[[v[k] for v in g] for k in ("positive", "negative", "shear", "torque", "axial")],
        *[[v[k] for v in report["bearings"]] for k in ("dead", "live", "minimum")],
        [x[3] for x in pads],
        [x[4] for x in pads],
        [report["plateSwing"] ** s["slope"]],
        [(v["swing"] + 0.4 * h * v["axialSwing"]) ** s["slope"] for v in g],
    ]
    if "_local" in report:
        joints = report["_local"]["joints"]
        data.extend([[v[0] for v in joints], [v[1] ** s["slope"] for v in joints]])
        cuts = report["_local"].get("cuts")
        if cuts:
            data.extend(
                [[r[i] ** (s["slope"] if i in (9, 12) else 1) for r in cuts["rows"]] for i in range(3, 13)]
            )
            if "gauss" in cuts:
                # Normalize each span separately. Keep the original deck-wide checks too.
                n = len(cuts["rows"]) // len(cuts["gauss"])
                for j, gp in enumerate(cuts["gauss"]):
                    rows = cuts["rows"][j * n : (j + 1) * n]
                    data.extend([[v[14] for v in rows], [v[6] for v in rows]])
                    data.extend([[v[i] ** s["slope"] for v in rows] for i in (9, 12, 13, 15)])
                    data.extend([[gp[2]], [gp[3]], [gp[4] ** s["slope"]], [gp[5] ** s["slope"]]])
    return data


def changes(previous, current):
    errors = [relative(x, y) for x, y in zip(previous, current)]
    if len(errors) > 14:
        errors[2] = max(errors[2], errors[14])
        errors[12] = max(errors[12], errors[15])
    if len(errors) > 16:
        errors[0] = max(errors[0], errors[23], errors[24])
        errors[2] = max(errors[2], *errors[16:22])
        errors[12] = max(errors[12], errors[22], errors[25])
    for i in range(26, len(errors), 10):
        errors[0] = max(errors[0], errors[i], errors[i + 6])
        errors[2] = max(errors[2], errors[i + 1], errors[i + 7])
        errors[12] = max(errors[12], *errors[i + 2 : i + 6], *errors[i + 8 : i + 10])
    return errors[:14]


def relative(a, b):
    den = max(1e-6, *map(abs, a), *map(abs, b))
    return max(abs(x - y) for x, y in zip(a, b)) / den


def run_level(s, a, p, w, depth, dead, lines, ys, cells=None):
    if s["continuous"] or len(lines) == 1:
        return analyze(s, a, p, w, depth, dead, lines, ys, cells)
    parts = []
    step = s["panels"] * local.UNIT
    for k, line in enumerate(lines):
        part = [(i - k * step, j, d) for i, j, d in cells if i // step == k] if cells else None
        spec = dict(s, _stations=[s["_stations"][k]]) if "_stations" in s else s
        parts.append(analyze(spec, a, p, w, depth, dead, [line], ys, part))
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
            **(
                dict(
                    loss=[x for t in items for x in t["loss"]],
                    iterations=max(t["iterations"] for t in items),
                    residual=max(t["residual"] for t in items),
                )
                if "loss" in items[0]
                else {}
            ),
            **(dict(_local=local.merge([t["_local"] for t in items])) if cells else {}),
            **(dict(_peaks=[peak for t in items for peak in t["_peaks"]]) if "_peaks" in items[0] else {}),
            bearings=bearings,
        ),
        pads,
        fields,
    )


@lru_cache(maxsize=64)
def _cached_shell(inputs):
    # JSON snapshots isolate trial sizing and fatigue updates from cached FE output.
    return json.dumps(_adaptive(*json.loads(inputs)), allow_nan=False)


def adaptive(s, a, p, w, depth, dead, loc):
    if "sweeps" not in s["contact"]:
        return _adaptive(s, a, p, w, depth, dead, loc)
    return json.loads(
        _cached_shell(json.dumps([s, a, p, w, depth, dead, loc], sort_keys=True, allow_nan=False))
    )


def _adaptive(s, a, p, w, depth, dead, loc):
    c = s["contact"]
    m = s["panels"]
    n = a["girders"]
    lines = [[x + (z - x) * i / m for i in range(m)] + [z] for x, z in zip(loc, loc[1:])]
    ys = [-w / 2, *[w * ((j + 0.5) / n - 0.5) for j in range(n)], w / 2]
    wheels = [y for lanes in centers(a, p, w) for lane in lanes for y, _ in tires(c, lane, p["track"], False)]
    marks = [*wheels, *ys[1:-1]]
    advanced = "sweeps" in c
    edges = []
    if advanced:
        wheels += [
            y for lanes in centers(a, p, w) for lane in lanes for y, _ in tires(c, lane, p["track"], True)
        ]
        edges = [
            y + sign * c[key] / 2
            for group, key in ((ys[1:-1], "padW"), (wheels, "wheelW"))
            for y in group
            for sign in (-1, 1)
        ]
    levels = []
    meshes = []
    cells = local.initial(lines, ys) if "local" in c else None
    history = []
    splits = []
    previous = None
    streak = 0
    focus = c.get("focus")
    if focus and focus > len(lines):
        focus = 0
    guided = None
    backlog = {}
    visited = set()
    seeds = set()
    extra = target.PATCH_STEPS if c.get("submodel") else 0
    for step in range(c["passes"] + 1 + (3 if focus is not None else 0) + extra):
        meshes.append((lines, ys, cells))
        report, pads, field = run_level(s, a, p, w, depth, dead, lines, ys, cells)
        if cells:
            history.append(report["_local"])
        current = metrics(report, pads, s, depth - a["slab"])
        errors = changes(previous, current) if previous else [0.0] * len(current)
        previous = current
        if advanced and step:
            errors[10] = max(errors[10], max(abs(x - y) for x, y in zip(report["loss"], last_loss)))
        last_loss = report.get("loss")
        error = max(errors)
        streak = (
            streak + 1
            if step
            and error <= c["tol"]
            and report["balance"] <= 1e-5
            and report.get("residual", 0.0) <= 1e-7
            else 0
        )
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
        if advanced and (
            report["balance"] > 1e-5
            or report["residual"] > 1e-7
            or report.get("_local", {}).get("equilibrium", 0) > 1e-5
        ):
            reason = 4
            break
        if streak >= 2 and not backlog:
            reason = 0
            break
        if step == c["passes"] and not cells:
            reason = 1
            break
        if cells:
            xs = [x for line in lines for x in line[:-1]] + [loc[-1]]
            refined = None
            if not guided and step < c["passes"]:
                refined = local.refine(cells, np.concatenate(field), c["local"], m, xs, ys, wheels)
                if local.node_count(refined, m, s["continuous"], c.get("order", 1)) > local.LIMIT:
                    refined = None
            if refined is None:
                reason = 1 if step >= c["passes"] else 2
                if focus is None or not step:
                    break
                if guided is None:
                    guided = dict(base=step, span=focus, hot=[], picks=[])
                residual = target.errors(history[-2]["cuts"], history[-1]["cuts"], focus)
                guided["hot"].append(sorted(residual))
                remaining = 3 - (step - guided["base"])
                backlog.update({i: v for i, v in residual.items() if i not in visited})
                room = (local.LIMIT - report["nodes"]) // 16
                if remaining > 0 and room > 0 and (residual or backlog) and not seeds:
                    refined, picks = target.refine(
                        cells, xs, ys, history[-1]["cuts"], {**backlog, **residual},
                        (room + remaining - 1) // remaining, visited,
                    )
                if not refined:
                    if remaining > 0 and room <= 0 and (residual or backlog):
                        reason = 2
                    if not extra or not (seeds or residual or backlog):
                        break
                    # Keep the same physical patch active while verifying convergence,
                    # even when the first updated cut drops below tolerance.
                    seeds.update(residual)
                    seeds.update(backlog)
                    start = guided.get("patch", step)
                    if step - start >= extra:
                        reason = 1
                        break
                    refined, picks = target.patch(cells, xs, ys, history[-1]["cuts"], seeds)
                    if not refined or local.node_count(refined, m, s["continuous"], 2) > target.PATCH_LIMIT:
                        reason = 2
                        break
                    if "patch" not in guided:
                        guided["patch"] = step
                        streak = 0
                guided["picks"].append(picks)
                visited.update(picks)
                for i in picks:
                    backlog.pop(i, None)
            survivors = set(refined)
            splits.append([i for i, cell in enumerate(cells) if cell not in survivors])
            cells = refined
            continue
        new_x = []
        for xs, values in zip(lines, field):
            targets = []
            if advanced:
                for side, sign in ((xs[0], 1), (xs[-1], -1)):
                    offset = c["padL"] if not s["continuous"] or side in (loc[0], loc[-1]) else c["padL"] / 2
                    targets.append(side + sign * offset)
                k = tan(radians(s["skew"]))
                for j in range(c["samples"] + 1):
                    x = xs[0] + (xs[-1] - xs[0]) * j / c["samples"]
                    targets.extend(x - k * y + sign * c["wheelL"] / 2 for y in wheels for sign in (-1, 1))
            new_x.append(refine(xs, values.max(axis=1), [xs[0], xs[-1]], 3, targets))
        new_y = refine(ys, np.concatenate(field).max(axis=0), marks, 4, edges)
        count = (sum(map(len, new_x)) - (len(lines) - 1) * s["continuous"]) * len(new_y)
        if count > LIMIT:
            reason = 2
            break
        lines, ys = new_x, new_y
    detail = None
    if advanced:
        if guided and len(guided["hot"]) == len(history) - guided["base"] - 1:
            guided["hot"].append(sorted(target.errors(history[-2]["cuts"], history[-1]["cuts"], focus)))
        report, pads, detail, reason = sweep(s, a, p, w, depth, dead, meshes, report, pads, reason, guided)
        report.pop("_peaks", None)
    tracks = [[share, y] for lane in centers(a, p, w)[1] for y, share in tires(c, lane, p["track"], False)]
    report["contact"] = dict(
        tracks=tracks,
        levels=levels,
        x=lines,
        y=ys,
        pads=pads,
        reason=reason,
        converged=reason == 0,
        compression=max(detail["loss"]) == 0 if advanced else min(x[3] for x in pads) >= -1e-5,
        **(dict(nonlinear=detail) if advanced else {}),
    )
    if cells:
        report["contact"]["local"] = dict(
            cells=cells,
            splits=splits,
            history=history,
            final=report.pop("_local"),
            **(dict(target=guided) if guided else {}),
        )
    return report


def sweep(s, a, p, w, depth, dead, meshes, report, pads, mesh_reason, guided=None):
    """Hold the final spatial grid fixed while halving vehicle spacing."""
    c = s["contact"]
    h = depth - a["slab"]
    rows = []
    streak = 0
    coupled = []

    def compare(old, new):
        e = changes(old[0], new[0])
        area = max(abs(x - y) for x, y in zip(old[1], new[1]))
        return [max(e[:2]), max(e[2:7]), max(e[7:10]), max(area, *e[10:12]), max(e[12:])]

    def ok(v):
        return (
            v["balance"] <= 1e-5
            and v["residual"] <= 1e-7
            and v.get("_local", {}).get("equilibrium", 0) <= 1e-5
        )

    lines = meshes[-1][0]
    focus = c.get("focus")
    if focus and focus > len(lines):
        focus = 0
    cap = 240 // len(lines)
    normal = c["sweeps"]
    if focus is not None:
        while normal and (c["samples"] << normal) > cap - 2:
            normal -= 1
    hot = {i for row in guided["hot"] for i in row} if guided else set()
    # Keep all previous positions. Only spend the extra station budget if
    # the two directed sweeps have not both reached the prescribed tolerance.
    rounds = 6 if s.get("review", {}).get("transfer") else 2
    for step in range(normal + 1 + (rounds if focus is not None else 0)):
        if step <= normal:
            samples = c["samples"] << step
            if samples > cap and step:
                break
            stations = [
                [line[0] + (line[-1] - line[0]) * i / samples for i in range(samples)] + [line[-1]]
                for line in lines
            ]
        else:
            if step == normal + 1:
                streak = 0
            extra = (24 // len(lines) if step > normal + 2 else
                     min((samples + 1) // 2, (cap - samples + normal + 2 - step) // (normal + 3 - step)))
            stations = target.insert(stations, report["_peaks"], hot, focus, s["continuous"], extra)
            samples += extra
        spec = dict(s, contact=dict(c, samples=samples))
        if step > normal:
            spec["_stations"] = stations
        if step:
            report, pads, _ = run_level(spec, a, p, w, depth, dead, *meshes[-1])
        current = (metrics(report, pads, s, h), report["loss"])
        delta = compare(previous, current) if step else [0.0] * 5
        rows.append(
            dict(
                samples=samples,
                **(dict(stations=stations) if step > normal else {}),
                cases=report["cases"],
                changes=delta,
                balance=report["balance"],
                residual=report["residual"],
                iterations=report["iterations"],
                loss=max(report["loss"]),
                peak=max(t[4] for t in pads),
                negative=max(v["negative"] for v in report["girders"]),
                plate=report["plate"],
                membrane=report["membrane"],
            )
        )
        previous = current
        streak = streak + 1 if step and max(delta) <= c["tol"] and ok(report) else 0
        if not ok(report) or (streak >= 2 and (focus is None or step >= normal + 2)):
            break
    reason = 4 if not ok(report) else mesh_reason or (0 if streak >= 2 else 3)
    if reason == 0:
        # The two final spatial comparisons must also pass at the denser vehicle step.
        for grid in reversed(meshes[-3:-1]):
            trial, areas, _ = run_level(spec, a, p, w, depth, dead, *grid)
            prev = metrics(trial, areas, s, h), trial["loss"]
            error = max(compare(prev, current))
            coupled.append(error)
            if not ok(trial):
                reason = 4
            elif error > c["tol"] and not reason:
                reason = 5
            current = prev
    detail = dict(
        loss=report.pop("loss"), meshReason=mesh_reason, steps=rows, coupled=coupled, sweepOK=streak >= 2
    )
    report.pop("iterations")
    report.pop("residual")
    return report, pads, detail, reason
