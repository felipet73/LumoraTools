"""Interior shaft ties. Search in plan, repeat only a verified pitch, then audit the whole assembly."""

from math import cos, pi
import numpy as np

from . import metal_hoop_detail as hook
from .metal_cap_ties import too_close


def routes(rods, xy, clear, db):
    """Hook centres are inset so the actual longitudinal sits in the 135° return.
    Reserve the chord error on both sides and report the residual radial play.
    """
    pts = np.array([v["points"][0][:2] for v in rods])
    radius = hook.bend(db)
    pad = radius * (1 - cos(pi / 32))
    play = 2 * pad + 0.1
    need = (np.array([b["db"] for b in rods]) + db) / 2
    offsets = radius - need - play
    # Keep both tangent extensions separated even on the shortest tie.
    min_span = 2**0.5 * (radius + max(75, 6 * db)) + db + 2 * pad
    for i, a in enumerate(pts):
        if offsets[i] < 0:
            continue
        distance = np.linalg.norm(pts - a, axis=1)
        feasible = np.flatnonzero((distance - offsets[i] - offsets >= min_span) & (offsets >= 0))
        for j in feasible[feasible > i]:
            axis = (pts[j] - a) / distance[j]
            for side in (-1, 1):
                line = hook.cross(a + offsets[i] * axis, pts[j] - offsets[j] * axis, db, side, radius)
                if np.max(np.linalg.norm(line - xy, axis=1)) + db / 2 + pad > clear:
                    continue
                # All starters pass through every layer. Check finite segments and tails.
                u = np.diff(line, axis=0)
                v = pts[:, None] - line[:-1]
                t = np.clip((u * v).sum(2) / (u * u).sum(1), 0, 1)
                if (np.linalg.norm(v - u * t[:, :, None], axis=2) < need[:, None] + pad).any():
                    continue
                yield int(i), int(j), line, play


def clashes(a, b, sep):
    # Bounding boxes keep segment-pair tests small even for a crowded core.
    lo = np.maximum(
        np.minimum(a[:-1], a[1:])[:, None] - np.maximum(b[:-1], b[1:]),
        np.minimum(b[:-1], b[1:]) - np.maximum(a[:-1], a[1:])[:, None],
    )
    i, j = np.where((lo < sep).all(2))
    return bool(len(i) and too_close(a[i], a[i + 1], b[j], b[j + 1], sep).any())


def arrange(options, lanes, sep, goal):
    if not options or not lanes:
        return []
    cache = {}

    def blocked(i, j):
        key = min(i, j), max(i, j)
        if key not in cache:
            cache[key] = clashes(options[i][2], options[j][2], sep)
        return cache[key]

    freq = np.bincount([k for a, b, *_ in options for k in (a, b)])
    length = np.array([np.linalg.norm(np.diff(row[2], axis=0), axis=1).sum() for row in options])
    # Deterministic multi-start matching, prioritising scarce routes and then mass.
    rng = np.random.default_rng(0)
    best = []
    for attempt in range(16):
        rarity = np.array([min(freq[i], freq[j]) for i, j, *_ in options])
        order = np.argsort(
            [rarity + length / 1000, length, -length][attempt % 3]
            if attempt < 3
            else rng.random(len(options))
        )
        reserved = set()
        layers = [[] for _ in range(lanes)]
        trial = []
        for k in order:
            i, j = options[k][:2]
            if i in reserved or j in reserved:
                continue
            for z in sorted(range(lanes), key=lambda v: len(layers[v])):
                if not any(blocked(k, w) for w in layers[z]):
                    trial.append((z, int(k)))
                    layers[z].append(k)
                    reserved.update((i, j))
                    break

        def rank(plan):
            steel = sum(length[k] for z, k in plan)
            return -len(plan), (len(set(z for z, k in plan)) if goal == "FEWER" else 0), steel

        if rank(trial) < rank(best):
            best = trial
    return [(z, options[k]) for z, k in best]


def design(rods, details, xy, head, pitch, count, inner, goal):
    core = [b for b in rods if details[b["id"]]["lateralGapMM"] > 1e-6]
    if len(core) < 2:
        return []
    db = 12 if max(b["db"] for b in rods) > 32 else 10
    r = hook.bend(db)
    sep = db + 27 + 2 * r * (1 - cos(pi / 32)) + 0.1
    lanes = min(2, int(pitch / sep))
    if lanes == 0:
        return []
    clear = inner["radius"] - inner["db"] / 2 - 27 - 2 * inner["pad"]
    # Even a bar just inside the hoop can block a return.
    options = [
        v
        for v in routes(rods, xy, clear, db)
        if all(details[rods[k]["id"]]["lateralGapMM"] > 1e-6 for k in v[:2])
    ]
    plan = arrange(options, lanes, sep, goal)
    result = []
    owner = inner["owner"]
    for k, (lane, (i, j, line, play)) in enumerate(plan):
        ids = [rods[i]["id"], rods[j]["id"]]
        template = dict(
            owner=owner, zone="INTERIOR", kind="LINK", db=db, pad=0.0, wraps=ids, playMM=play, conflict=False
        )
        points = np.column_stack((line, np.zeros(len(line))))
        hook.measure(template, points, r, True, "TIE")
        h = template["hooks"]
        if not h["tangent"] or h["ratio"] > 1:
            raise ValueError(owner + " · revisar los retornos de la traba interior.")
        for uid in ids:
            details[uid].update(tiePlayMM=play)
        for n in range(count):
            points[:, 2] = head - (n + 0.5) * pitch + (lane - (lanes - 1) / 2) * sep
            result.append(dict(template, id=f"T{owner.split()[-1]}-{n + 1}-{k + 1}", points=points.tolist()))
    return result


def closures(restraint, outer, rods, ties, pitch):
    """Test staggered, hooked returns on the supplementary ring, never assume a weld.
    Each template must clear neighbouring layers, all rods, both tails and the cross ties.
    """
    if not restraint or not ties:
        return []
    base = restraint[0]
    z = base["points"][0][2]
    xy = np.array(base["ringCenter"])
    d = base["db"]
    play = 0.6
    r = base["radius"] + play
    margin = outer["radius"] - outer["db"] / 2 - 2 * outer["pad"] - max(27, outer["db"])
    if r + d / 2 + play > margin:
        return []
    local = [np.array(b["points"]) for b in ties if abs(b["points"][0][2] - z) < pitch / 2]
    choices = []
    for rod in rods:
        pt = np.array(rod["points"][0][:2])
        if abs(np.linalg.norm(pt - xy) + (rod["db"] + d) / 2 - base["radius"]) > 1e-6:
            continue
        test = dict(base, radius=r, playMM=play, wraps=[rod["id"]])
        test.pop("ringCenter")
        pts, pivot, R = hook.circular(test, pt, refined=True)
        engaged = np.linalg.norm(pt - pivot) + (d + rod["db"]) / 2 <= R
        hook.measure(test, pts, R, engaged, "HELIX")
        h = test["hooks"]
        if not engaged or not h["tangent"] or h["ratio"] > 1:
            continue
        if pitch - np.ptp(pts[:, 2]) < d + 27 + 2 * test["pad"]:
            return []
        if np.max(np.linalg.norm(pts[:, :2] - xy, axis=1)) + test["pad"] + d / 2 > margin:
            continue
        from .metal_layout_clash import audit

        if audit([test] + rods, [], []):
            continue
        if any(
            clashes(pts, line, 27 + (d + ties[0]["db"]) / 2 + test["pad"] + ties[0]["pad"]) for line in local
        ):
            continue
        choices.append((test, pts))
    if len(choices) < 2:
        return []
    # Alternate acceptable seats, choosing the farthest pair of returns.
    a, b = max(
        ((u, v) for u in choices for v in choices),
        key=lambda pair: np.linalg.norm(pair[0][1][1] - pair[1][1][1]),
    )
    result = []
    for i, ring in enumerate(restraint):
        test, line = (a, b)[i % 2]
        result.append(dict(test, id=ring["id"], points=(line - [0, 0, i * pitch]).tolist()))
    return result
