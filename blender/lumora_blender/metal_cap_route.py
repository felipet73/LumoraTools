"""Deterministic local placement of full tie runs. Millimetres, not for fabrication."""

from math import cos, sin, pi
import numpy as np
from . import metal_cap_ties as detailing

GOALS = ("CLEARANCE", "COMPACT")


def obstacles(choice, o):
    """Match the endpoints of grid() and piles() in metal_collective_scene."""
    group = choice["groups"][0]
    h = 1000 * choice["h"]
    result = []
    for k, m in enumerate(group["mesh"]):
        depth = 97 + m["db"] / 2 + 38 * k
        limit = group["size"][k] * 500 - 75
        for j in range(m["count"]):
            for z in (depth, h - depth):
                line = np.zeros((2, 3))
                line[:, k] = [-limit, limit]
                line[:, 1 - k] = (j - (m["count"] - 1) / 2) * m["pitch"]
                line[:, 2] = z
                result.append((line, m["db"], "Malla"))
    shaft = group["shaft"]
    for p in group["piles"]:
        for j in range(shaft["count"]):
            theta = 2 * pi * j / shaft["count"]
            x = p["x"] * 1000 + shaft["radius"] * cos(theta)
            y = p["y"] * 1000 + shaft["radius"] * sin(theta)
            result.append(
                (np.array([[x, y, 75 - o["pileLength"] * 1000], [x, y, shaft["ld"]]]), shaft["db"], "Fuste")
            )
    return result


def collision_set(lines, dias, fixed):
    pairs = set()
    detailing.clash(lines, dias, pairs, fixed)
    return pairs


def stats(pairs, n, fixed):
    stuck = {a for a, b in pairs if b >= n}
    return dict(
        pairs=len(pairs),
        affected=len({j for edge in pairs for j in edge if j < n}),
        between=sum(b < n for a, b in pairs),
        fixed=len(stuck),
        mats=sum(b >= n and fixed[b - n][2] == "Malla" for a, b in pairs),
        shafts=sum(b >= n and fixed[b - n][2] == "Fuste" for a, b in pairs),
    )


def aligned_grid(center, radius, step, db, mesh, count):
    """Fit start points through the lower mat openings using staggered rows.
    Starts are local to one shaft. Keep a full grid or return no proposal."""
    best = None
    x, y = mesh[1], mesh[0]
    for angle in (0, pi / 2):
        for dy in (-0.35, 0, 0.35):
            for dx in (-0.35, 0, 0.35):
                grid = detailing.slots(radius + step, step)
                grid = (grid + step * np.array([dx, dy])) @ np.array(
                    [[cos(angle), -sin(angle)], [sin(angle), cos(angle)]]
                )
                grid = grid[np.linalg.norm(grid, axis=1) <= radius + 1.0e-6]
                if len(grid) < count:
                    continue
                quality = np.full(len(grid), 100.0)
                for k, m in enumerate((x, y)):
                    pitch = m["pitch"]
                    delta = grid[:, k] + center[k] + (m["count"] - 1) * pitch / 2
                    quality = np.minimum(
                        quality, abs(delta - pitch * np.rint(delta / pitch)) - (db + m["db"]) / 2
                    )
                order = np.argsort(-quality, kind="stable")
                key = (int(sum(quality >= 0)), float(np.minimum(quality[order[:count]], 0).sum()))
                if best is None or key > best[0]:
                    best = key, grid[order]
    return None if best is None else best[1]


def mat_slots(center, r, db, mesh):
    # Try the centre and the four inside edges of openings that can
    # accommodate a vertical leg. Reject any steps violating the cage.
    axes = []
    for k, m in enumerate(reversed(mesh)):
        pitch = m["pitch"]
        pad = (pitch - m["db"] - db) / 2 - 1
        if pad <= 0:
            return np.empty((0, 2))
        mid = (np.arange(m["count"] - 1) - (m["count"] - 2) / 2) * pitch - center[k]
        coords = (mid[:, None] + np.array([-pad, 0, pad])).ravel()
        axes.append(coords[abs(coords) <= r])
    xy = np.array(np.meshgrid(*axes)).reshape(2, -1).T
    return xy[np.linalg.norm(xy, axis=1) <= r]


def variants(original, row, seed, extent, length, center, available, current):
    """Distribute tails on local levels. Keep the lower extension inside the
    reserved core and the two straight development lengths unchanged."""
    spec = dict(db=row["db"], ld=row["ld"], top=row["upper"], radius=row["radius"])
    points = np.array(original)
    start = np.array(current[0])
    start[2] = 0
    yield current
    for k in range(24):
        j = k + seed
        phi = j * 2.39996323
        target = points[2] + np.array([cos(phi), sin(phi), 0.0]) * [0, 72, 144, 210, 100][j % 5]
        target[2] += ((j * 3) % 11 - 5) * 46
        lower = (
            start
            if k % 4 == 0 or not len(available)
            else center + np.r_[available[(k + j // 4) % len(available)], 0]
        )
        turn = (j % 7 - 3) * pi / 4
        line = detailing.bend(lower, target, spec, extent, length, 200 + (j * 7 % 5) * 78, (turn,))
        if line:
            yield line


def choose(lines, db, others, diam, owners, n, goal):
    """Broad phase against a single local subset. Compare short chords of
    bends for search, then audit every chord independently before accepting."""
    a, b = others
    reach = (db + diam) * 0.5 + np.where(owners < n, np.maximum(25, np.maximum(db, diam)), 0)
    lo = np.minimum(a, b) - reach[:, None]
    hi = np.maximum(a, b) + reach[:, None]
    i, j = np.nonzero(
        np.logical_and.reduce(
            [np.maximum(lines[:, :-1, k], lines[:, 1:, k]).reshape(-1, 1) >= lo[:, k] for k in range(3)]
        )
        & np.logical_and.reduce(
            [np.minimum(lines[:, :-1, k], lines[:, 1:, k]).reshape(-1, 1) <= hi[:, k] for k in range(3)]
        )
    )
    m = lines.shape[1] - 1
    x = lines[:, :-1].reshape(-1, 3)
    y = lines[:, 1:].reshape(-1, 3)
    hits = detailing.too_close(x[i], y[i], a[j], b[j], reach[j])
    clashes = np.unique(np.stack([i[hits] // m, owners[j[hits]]], 1), axis=0)
    count = np.bincount(clashes[:, 0], minlength=len(lines))
    fixed = np.bincount(clashes[clashes[:, 1] >= n, 0], minlength=len(lines))
    lengths = np.linalg.norm(np.diff(lines, axis=1), axis=2).sum(1)
    return np.lexsort((lengths if goal == "COMPACT" else np.arange(len(lines)), fixed, count))[0]


def route(bars, lines, choice, o, goal):
    fixed = obstacles(choice, o)
    if goal == "NODAL":
        from .metal_cap_weave import search as coordinated

        pairs, info = coordinated(bars, lines, choice, o, fixed)
    else:
        pairs, info = search(bars, lines, choice, o, goal, fixed)
    n = len(bars)
    hits = set()
    for a, b in pairs:
        if b < n:
            hits.update(((a, "tieHits"), (b, "tieHits")))
        else:
            hits.add((a, "meshHits" if fixed[b - n][2] == "Malla" else "shaftHits"))
    for idx, key in sorted(hits):
        row, j = bars[idx]
        row.setdefault(key, []).append(j)
    return pairs, info


def search(bars, lines, choice, o, goal, fixed):
    if goal not in GOALS:
        raise ValueError("Objetivo de trazado no válido.")
    n = len(lines)
    db = [r["db"] for r, j in bars]
    original = collision_set(lines, db, fixed)
    before = stats(original, n, fixed)
    info = dict(goal=goal, before=before, after=before, rerouted=0, trials=0)
    if not original:
        return original, info
    g = choice["groups"][0]
    shaft = g["shaft"]
    extent = np.array([*np.multiply(500, g["size"]), choice["h"] * 1000])
    all_d = np.array(db + [d for _, d, _ in fixed])
    sample = [0, 1, 5, 9, 13, 14, 18, 22, 26, 27]

    def coarse(line):
        if len(line) == 28:
            return line[sample]
        # An exactly vertical tangent can have a single vertex in place of an arc.
        return np.vstack((line[0], line[np.linspace(1, len(line) - 2, 8).astype(int)], line[-1]))

    paths = np.array([coarse(line) for line in lines])
    a = np.vstack((paths[:, :-1].reshape(-1, 3), [ob[0][0] for ob in fixed]))
    b = np.vstack((paths[:, 1:].reshape(-1, 3), [ob[0][1] for ob in fixed]))
    ids = np.r_[np.repeat(np.arange(n), 9), np.arange(n, n + len(fixed))]
    lower = paths[:, 0, :2].copy()
    keys = [r["lines"][j] for r, j in bars]
    trial_lines = list(lines)
    attempts = 0
    # Assign a complete, well-separated seed grid per pile before local
    # improvements. The input is retained for the final non-regression test.
    piles = {}
    for idx, (row, _) in enumerate(bars):
        piles.setdefault(row["pile"], []).append(idx)
    for pid, indices in piles.items():
        pile = g["piles"][pid - 1]
        center = np.array([pile["x"] * 1000, pile["y"] * 1000])
        dia = db[indices[0]]
        step = dia + max(40, 1.5 * dia)
        radius = shaft["radius"] - (shaft["db"] + dia) / 2 - max(40, 1.5 * max(shaft["db"], dia))
        grid = aligned_grid(center, radius, step, dia, g["mesh"], len(indices))
        if grid is None:
            continue
        available = grid[: len(indices)]
        proposed = []
        for idx in indices:
            row, _ = bars[idx]
            point = np.array(keys[idx])
            j = int(np.argmin(np.linalg.norm(available + center - point[0, :2], axis=1)))
            lower_start = np.r_[available[j] + center, 0]
            available = np.delete(available, j, axis=0)
            key = detailing.bend(
                lower_start, point[2], dict(row, top=row["upper"]), extent, o["pileLength"] * 1000
            )
            if key is None:
                break
            proposed.append(key)
        if len(proposed) != len(indices):
            continue
        for idx, key in zip(indices, proposed):
            row, _ = bars[idx]
            keys[idx] = key
            trial_lines[idx] = detailing.centerline(key, row["radius"])
            simple = coarse(trial_lines[idx])
            lower[idx] = simple[0, :2]
            a[idx * 9 : idx * 9 + 9] = simple[:-1]
            b[idx * 9 : idx * 9 + 9] = simple[1:]
    degree = np.bincount([i for pair in original for i in pair if i < n], minlength=n)
    for phase in range(4 if goal == "CLEARANCE" else 2):
        for idx in sorted(range(n), key=lambda j: (-degree[j], j)):
            if degree[idx] == 0 and keys[idx] == bars[idx][0]["lines"][bars[idx][1]]:
                continue
            row, j = bars[idx]
            pile = g["piles"][row["pile"] - 1]
            center = np.array([1000 * pile["x"], 1000 * pile["y"], 0.0])
            step = db[idx] + max(40, 1.5 * db[idx])
            r = shaft["radius"] - (shaft["db"] + db[idx]) / 2 - max(40, 1.5 * max(shaft["db"], db[idx]))
            grid = detailing.slots(r, step)
            near = (abs(lower - center[:2]).max(1) <= r + 1) & (np.arange(n) != idx)
            if phase:
                grid = mat_slots(center, r, db[idx], g["mesh"])
                if phase >= 2:
                    # Refine near the current start without reducing the
                    # centre spacing used to dimension the straight leg.
                    offsets = detailing.slots(step * 1.4, step / 7)
                    trial = lower[idx] - center[:2] + offsets
                    trial = trial[np.linalg.norm(trial, axis=1) <= r]
                    grid = np.vstack((grid, trial))
            free = grid[
                (np.linalg.norm(grid[:, None] + center[:2] - lower[near], axis=2) >= step - 1.0e-5).all(1)
            ]
            choices = list(
                variants(
                    bars[idx][0]["lines"][bars[idx][1]],
                    row,
                    idx + phase * 457,
                    extent,
                    o["pileLength"] * 1000,
                    center,
                    free,
                    keys[idx],
                )
            )
            attempts += len(choices) - 1
            if len(choices) < 2:
                continue
            curves = [detailing.centerline(c, row["radius"]) for c in choices]
            test = np.array([coarse(c) for c in curves])
            mask = (
                (ids != idx)
                & (np.minimum(a, b) <= test.max((0, 1)) + 100).all(1)
                & (np.maximum(a, b) >= test.min((0, 1)) - 100).all(1)
            )
            best = choose(test, db[idx], (a[mask], b[mask]), all_d[ids[mask]], ids[mask], n, goal)
            if best:
                trial_lines[idx] = curves[best]
                keys[idx] = choices[best]
                lower[idx] = test[best, 0, :2]
                a[idx * 9 : idx * 9 + 9] = test[best, :-1]
                b[idx * 9 : idx * 9 + 9] = test[best, 1:]
    pairs = collision_set(trial_lines, db, fixed)
    after = stats(pairs, n, fixed)
    info["trials"] = attempts
    if (
        after["pairs"] >= before["pairs"]
        or after["affected"] > before["affected"]
        or after["fixed"] > before["fixed"]
        or after["between"] > before["between"]
    ):
        return original, info
    for i, (row, j) in enumerate(bars):
        if keys[i] != row["lines"][j]:
            info["rerouted"] += 1
            row.setdefault("rerouted", []).append(j)
            row["lines"][j] = keys[i]
    lines[:] = trial_lines
    info["after"] = after
    return pairs, info
