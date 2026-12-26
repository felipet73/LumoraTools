"""Coordinated bent bars for a redistributed strut and tie model (mm).

Reserve vertical slots in actual mesh openings. A blocked bar can displace
one neighbour. Keep the original detail available until all final centrelines
have been independently checked by the same auditor as the reference.
"""

import numpy as np
from . import metal_cap_route as cr, metal_cap_ties as t
from .metal_cap_nodes import BAR


def pack(center, r, db, mesh, seed=35):
    """Independent slots with minimum longitudinal spacing inside a cage."""
    step = db + max(40, 1.5 * db)
    slots = cr.mat_slots(center, r, db, mesh)
    # For a wide opening its centre and inside edges can all lie outside
    # the cage. Also try a local staggered grid strictly clear of both mats.
    if any(m["pitch"] > 2 * step for m in mesh):
        grid = t.slots(r, step / 2)
        for axis, m in enumerate(reversed(mesh)):
            offset = grid[:, axis] + center[axis] + (m["count"] - 1) * m["pitch"] / 2
            near = np.clip(np.rint(offset / m["pitch"]), 0, m["count"] - 1)
            grid = grid[abs(offset - near * m["pitch"]) >= (db + m["db"]) / 2 + 1]
        slots = np.vstack((slots, grid))
    if len(slots) > 512:
        slots = slots[np.linspace(0, len(slots) - 1, 512, dtype=int)]
    dist = np.linalg.norm(slots[:, None] - slots, axis=2)
    allow = dist >= step
    rng = np.random.default_rng(1)
    best = []
    for it in range(seed):
        av = np.arange(len(slots))
        order = []
        while len(av):
            idx = av[np.argmin((~allow[av][:, av]).sum(1) + rng.random(len(av)) * ((it % 6) + 1))]
            order.append(idx)
            av = av[allow[idx, av]]
        if len(order) > len(best):
            best = order
    return slots[best]


def chords(p, q, r, theta):
    N = len(q)
    z = np.array([0.0, 0.0, 1.0])
    v = q - p
    lengths = np.linalg.norm(v, axis=1)
    v /= np.maximum(lengths, 1.0e-12)[:, None]
    az = np.arctan2(v[:, 1], v[:, 0]) + theta
    w = np.column_stack((np.cos(az), np.sin(az), np.zeros(N)))

    def arc(a, b, x):
        ca = np.clip((a * b).sum(1), -1.0, 1.0)
        ang = np.arccos(ca)
        tangent = r * np.tan(ang / 2)
        normal = b - a * ca[:, None]
        normal /= np.maximum(1e-12, np.linalg.norm(normal, axis=1))[:, None]
        start = x - a * tangent[:, None]
        alpha = ang[:, None, None] * np.linspace(0.0, 1.0, 13)[None, :, None]
        return start[:, None, :] + r * (
            np.sin(alpha) * a[:, None, :] + (1 - np.cos(alpha)) * normal[:, None, :]
        ), tangent

    arc1, lead = arc(z[None, :], v, p)
    arc2, roll = arc(v, w, q)
    return np.concatenate((arc1, arc2), 1), w, roll, (lengths > np.maximum(2 * r, lead + roll))


def valid(samples, others, dia, db, arcs=False):
    """Cull against fixed steel using both straight legs, diagonal and 24 bend chords."""
    a, b = others
    pad = (dia + db) / 2
    extra = np.array([t.sagitta(c, 4.5 * BAR) for c in samples]) if arcs else None
    broad = pad + extra.max() if arcs else pad
    lo = np.minimum(a, b) - broad[:, None]
    hi = np.maximum(a, b) + broad[:, None]
    mask = (lo <= samples.max((0, 1))).all(1) & (hi >= samples.min((0, 1))).all(1)
    lo, hi = lo[mask], hi[mask]
    a, b, pad = a[mask], b[mask], pad[mask]
    active = np.arange(len(samples))
    for left, right in [(13, 14), (26, 27), (0, 1), (1, 13), (14, 26)]:
        if len(active) == 0:
            break
        v = samples[active, left : right + 1, :]
        x, y = v[:, :-1], v[:, 1:]
        i, j = np.nonzero(
            np.logical_and.reduce(
                [
                    (np.maximum(x[:, :, k], y[:, :, k]).reshape(-1, 1) >= lo[:, k])
                    & (np.minimum(x[:, :, k], y[:, :, k]).reshape(-1, 1) <= hi[:, k])
                    for k in range(3)
                ]
            )
        )
        gap = pad[j]
        if arcs:
            gap += extra[active, left:right].ravel()[i]
        hit = t.too_close(x.reshape(-1, 3)[i], y.reshape(-1, 3)[i], a[j], b[j], gap)
        keep = np.ones(len(active), bool)
        keep[i[hit] // (right - left)] = False
        active = active[keep]
    return active


def candidates(center, target, row, extent, rng, sel, N):
    r = row["radius"]
    db = row["db"]
    which = rng.integers(0, len(sel), N)
    foot = np.column_stack((sel[which] + center[:2], np.zeros(N)))
    p = foot.copy()
    p[:, 2] = rng.uniform(205, 1110, N)
    q = np.tile(target, (N, 1))
    az = rng.uniform(-np.pi, np.pi, N)
    rad = rng.uniform(0, 373, N)
    q[:, :2] += np.column_stack((np.cos(az), np.sin(az))) * rad[:, None]
    q[:, 2] += rng.uniform(-385, 415, N)
    ang = rng.uniform(-2.25, 2.25, N)
    pts, w, roll, ok = chords(p, q, r, ang)
    end = q + (roll + row["upper"])[:, None] * w
    clear = 75 + db / 2
    ok &= (abs(end[:, :2]) <= extent[:2] - clear).all(1) & (abs(q[:, :2]) <= extent[:2] - clear).all(1)
    ok &= (q[:, 2] < extent[2] - 180) & (q[:, 2] > p[:, 2])
    foot[:, 2] = -row["ld"]
    samples = np.concatenate((foot[:, None, :], pts, end[:, None, :]), 1)
    take = np.flatnonzero(ok)
    ideal = target[:2] - center[:2]
    ideal *= 190 / max(np.linalg.norm(ideal), 1.0)
    score = (
        rad * 0.55
        + abs(q[:, 2] - target[2]) * 0.2
        + np.linalg.norm(sel[which] - ideal, axis=1) * 1.6
        + abs(ang) * 20
        + (p[:, 2] - 220) * 0.08
    )
    return samples[take], np.stack((foot, p, q, end), axis=1)[take], score[take]


def hits(test, poses, db):
    # Coarse bend checks during exploration only. Include the whole
    # vertical leg when comparing occupied slots.
    sample = [0, 1, 5, 9, 13, 14, 18, 22, 26, 27]
    mask = np.flatnonzero(
        (poses.max(1) + 65 >= test.min((0, 1))).all(1) & (poses.min(1) - 65 <= test.max((0, 1))).all(1)
    )
    if not len(mask):
        return np.zeros((len(test), len(poses)), bool)
    lines = test[:, sample]
    a = poses[mask][:, sample[:-1]].reshape(-1, 3)
    b = poses[mask][:, sample[1:]].reshape(-1, 3)
    margin = db + max(db, 25) + 0.5
    lo = np.minimum(a, b) - margin
    hi = np.maximum(a, b) + margin
    x = lines[:, :-1].reshape(-1, 3)
    y = lines[:, 1:].reshape(-1, 3)
    i, j = np.nonzero(
        (np.maximum(x[:, 2], y[:, 2])[:, None] >= lo[:, 2])
        & (np.minimum(x[:, 2], y[:, 2])[:, None] <= hi[:, 2])
    )
    for k in (0, 1):
        keep = (np.maximum(x[i, k], y[i, k]) >= lo[j, k]) & (np.minimum(x[i, k], y[i, k]) <= hi[j, k])
        i, j = i[keep], j[keep]
    close = t.too_close(x[i], y[i], a[j], b[j], np.full(len(i), margin))
    bad = np.zeros((len(test), len(poses)), bool)
    bad[i[close] // 9, mask[j[close] // 9]] = True
    return bad


def audit(curves, fixed):
    pairs = set()
    t.clash(curves, [BAR] * len(curves), pairs, fixed, bend_radii=[4.5 * BAR] * len(curves))
    return pairs


def search(bars, lines, choice, o, fixed):
    db = BAR
    size = len(bars)
    before_pairs = audit(lines, fixed)
    before = cr.stats(before_pairs, size, fixed)
    info = dict(goal="NODAL", before=before, after=before, rerouted=0, trials=0, rounds=0)
    if not size or not before_pairs:
        return before_pairs, info
    graph = choice["pileSTM"]["diagram"]
    nodes = np.asarray(graph["nodes"]) * 1000
    g = choice["groups"][0]
    shaft = g["shaft"]
    extent = np.array([*np.multiply(500, g["size"]), 1000 * choice["h"]])
    a = np.array([line[0] for line, _, _ in fixed])
    b = np.array([line[1] for line, _, _ in fixed])
    dia = np.array([dia for _, dia, _ in fixed], float)
    rng = np.random.default_rng(0)
    free = {}
    order = sorted(range(size), key=lambda i: (bars[i][0]["b"], bars[i][0]["a"], bars[i][1]))
    schedule = [bars[i][0] for i in order]
    radius = shaft["radius"] - (shaft["db"] + db) / 2 - max(40, 1.5 * max(shaft["db"], db))
    for pid in sorted({row["b"] for row in schedule}):
        grid = pack(nodes[pid, :2], radius, db, g["mesh"])
        if len(grid) < sum(row["b"] == pid for row in schedule):
            info["reason"] = "Huecos insuficientes en la malla del pilote P" + str(
                pid - graph["firstPile"] + 1
            )
            return before_pairs, info
        free[pid] = grid
    sz = size
    nb = 320
    loops = 144
    poses = np.full((sz, 28, 3), 1.0e7)
    keys = np.zeros((sz, 4, 3))
    todo = list(np.argsort([-np.linalg.norm(nodes[r["a"]] - nodes[r["b"]]) for r in schedule]))
    weight = np.ones(sz)
    count = 0
    best = sz
    stored = None
    for phase in range(loops):
        if not todo:
            break
        for idx in todo.copy():
            if count >= 1000000:
                break
            row = schedule[idx]
            pid = row["b"]
            center = nodes[pid]
            target = nodes[row["a"]]
            grid = free[pid]
            vacant = np.linalg.norm((grid + center[:2])[:, None, :] - poses[:, 0, :2], axis=2).min(1) > 1
            sel = grid[vacant] if vacant.any() and (phase == 0 or phase % 3 != 0) else grid
            N = nb if not phase else nb * 3
            count += N
            samples, options, score = candidates(center, target, row, extent, rng, sel, N)
            good = valid(samples, (a, b), dia, db) if len(samples) else []
            if not len(good):
                continue
            if len(good) > 160:
                good = rng.choice(good, 160, False)
            bad = hits(samples[good], poses, db)
            cost = bad @ weight
            j = np.argmin(cost + score[good] * 0.0007)
            weight[idx] += 0.55
            if cost[j] > 0 and phase == 0:
                continue
            conflicts = np.flatnonzero(bad[j])
            if len(conflicts) > 1:
                continue
            if cost[j] > weight[idx] + 1:
                continue
            poses[conflicts] = 1.0e7
            poses[idx] = samples[good[j]]
            keys[idx] = options[good[j]]
            todo.remove(idx)
            todo.extend(conflicts)
        rng.shuffle(todo)
        info["rounds"] = phase + 1
        if len(todo) < best:
            best = len(todo)
            stored = (keys.copy(), list(todo))
        if count >= 1000000:
            break

    info["trials"] = count
    if stored is None:
        return before_pairs, info
    keys, blocked = stored
    # Never omit an unplaced bar. Reinstate its full baseline path and
    # count all residual conflicts, including any displaced neighbours.
    updated = [row["lines"][j] for row, j in bars]
    for i, idx in enumerate(order):
        if i not in blocked:
            updated[idx] = keys[i].tolist()
    curves = [t.centerline(line, row["radius"]) for line, (row, _) in zip(updated, bars)]
    pairs = audit(curves, fixed)
    if pairs:
        info["trials"] += polish(updated, curves, bars, pairs, fixed, extent, nodes)
        pairs = audit(curves, fixed)
    # A blocked tie still has its complete baseline path. Try a short
    # chain of exchanges on that same pile, never removing a tie to win.
    if pairs and blocked and all(len(c) == 28 for c in curves):
        retry = np.array(updated, dtype=float)
        active = {i for pair in pairs for i in pair if i < size}
        targets = sorted(order[i] for i in blocked if order[i] in active)
        if targets:
            info["trials"] += repack(
                retry, np.array(curves), targets, [row for row, _ in bars], free, nodes, extent, a, b, dia
            )
            alt = [t.centerline(line, row["radius"]) for line, (row, _) in zip(retry, bars)]
            check = audit(alt, fixed)
            prior = cr.stats(pairs, size, fixed)
            post = cr.stats(check, size, fixed)
            if post["pairs"] < prior["pairs"] and all(post[k] <= prior[k] for k in prior):
                pairs, curves, updated = check, alt, retry.tolist()
    after = cr.stats(pairs, size, fixed)
    if after["pairs"] >= before["pairs"] or any(
        after[key] > before[key] for key in ("affected", "fixed", "between")
    ):
        return before_pairs, info
    for line, (row, j) in zip(updated, bars):
        if line != row["lines"][j]:
            info["rerouted"] += 1
            row.setdefault("rerouted", []).append(j)
            row["lines"][j] = line
    lines[:] = curves
    info["after"] = after
    return pairs, info


def polish(updated, curves, bars, pairs, fixed, extent, nodes):
    """Correct close calls caused by coarse bend chords. Keep both tangent
    lengths and the original start slot. Test every segment of each neighbour."""
    trials = 0
    for i in sorted({i for pair in pairs for i in pair if i < len(bars)})[:24]:
        row, _ = bars[i]
        lower, p, q, end = np.array(updated[i])
        dir0 = np.arctan2(*(q - p)[1::-1])
        turn = np.arctan2(*(end - q)[1::-1]) - dir0
        spec = dict(row, top=row["upper"])
        variants = []
        for s in (1, 3, 6, 12, 24, 48):
            for sign in (1, -1):
                for angle in (0.0, sign * s * 0.002):
                    target = q + np.array([0.0, 0.0, sign * s])
                    if not -385 <= target[2] - nodes[row["a"], 2] <= 415 or target[2] >= extent[2] - 180:
                        continue
                    line = t.bend(
                        np.r_[lower[:2], 0], target, spec, extent, row["ld"] + 75, p[2], (turn + angle,)
                    )
                    if line:
                        variants.append(line)
        if not variants:
            continue
        trials += len(variants)
        proposals = np.array([t.centerline(line, row["radius"]) for line in variants])
        obstacles = fixed + [(curve, 3 * BAR, "Bar") for j, curve in enumerate(curves) if i != j]
        a = np.vstack([curve[:-1] for curve, _, _ in obstacles])
        b = np.vstack([curve[1:] for curve, _, _ in obstacles])
        diam = np.repeat([d for _, d, _ in obstacles], [len(c) - 1 for c, _, _ in obstacles])
        # Reserve both arc deviations during polishing. Final audit uses
        # the exact sagitta of each chord, with no inflation on straight legs.
        diam = diam + 2 * np.concatenate(
            [
                t.sagitta(c, 4.5 * BAR) if label == "Bar" else np.zeros(len(c) - 1)
                for c, _, label in obstacles
            ]
        )
        good = valid(proposals, (a, b), diam, BAR, arcs=True)
        if len(good):
            updated[i] = variants[good[0]]
            curves[i] = proposals[good[0]]
    return trials


def repack(keys, poses, blocked, schedule, free, nodes, extent, a, b, dia):
    """Repack up to five ties on one shaft with bounded backtracking.

    Each proposal can displace up to two neighbours in the same grid.
    Restore all displaced poses on failure and commit keys on success only.
    The caller rechecks the complete layout including unsuccessful ties.
    """
    rng = np.random.default_rng(200)
    db = BAR
    trials = 0
    for i in blocked:
        poses[i] = 1e7

    def propose(i, choices):
        nonlocal trials
        row = schedule[i]
        center = nodes[row["b"]]
        grid = free[row["b"]]
        solutions = {}
        for batch in range(5):
            vacant = np.linalg.norm((grid + center[:2])[:, None, :] - poses[:, 0, :2], axis=2).min(1) > 1
            if not vacant.any() and not choices:
                break
            sel = grid if choices and (not vacant.any() or batch % 2 == 0) else grid[vacant]
            samples, options, score = candidates(center, nodes[row["a"]], row, extent, rng, sel, 640)
            trials += 640
            if not len(samples):
                continue
            good = valid(samples, (a, b), dia, db)
            if not len(good):
                continue
            bad = hits(samples[good], poses, db)
            for j in np.argsort(score[good]):
                k = good[j]
                who = np.flatnonzero(bad[j])
                if not len(who):
                    return {None: (score[k], options[k], samples[k])}
                group = tuple(who)
                if (
                    choices
                    and len(who) <= 2
                    and all(schedule[w]["b"] == row["b"] for w in who)
                    and (group not in solutions or score[k] < solutions[group][0])
                ):
                    solutions[group] = (score[k], options[k], samples[k])
        return solutions

    def dfs(todo, level, used):
        if not todo:
            return True
        if level == 0 or len(todo) > level or trials >= limit:
            return False
        i = todo[0]
        options = propose(i, level > len(todo))
        pairs = sorted(options.items(), key=lambda x: (len(x[0] or ()), x[1][0]))
        for pair, (_, key, sample) in pairs:
            conflicts = list(pair or ())
            if any(j in used for j in conflicts):
                continue
            old = poses[conflicts].copy()
            poses[i] = sample
            poses[conflicts] = 1e7
            if dfs(todo[1:] + conflicts, level - 1, used | {i}):
                keys[i] = key
                return True
            poses[i] = 1e7
            poses[conflicts] = old
        return False

    for i in blocked[:4]:
        limit = trials + 125000
        dfs([i], 5, set())
    return trials
