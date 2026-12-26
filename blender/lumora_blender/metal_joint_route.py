"""Coordination of reinforcement paths. Dimensions in mm."""

from collections import defaultdict
import numpy as np
from . import metal_hoop_detail as h


def corner(bar, side):
    db = bar["db"]
    path = np.roll(np.array(bar["points"][:-1]), -9 * side, axis=0)
    x = np.array([[1.0, 0], [0.0, 1], [-1.0, 0], [0.0, -1]])[side]
    y = np.array([-x[1], x[0]])
    R = bar["radius"]
    center = path[0, :2] - R * x
    a = h.arc(center, x, y, R, -4, 12)
    b = h.arc(center, x, y, R, 0, 12)
    rise = db + 2 * bar["pad"] + 0.6
    line = np.vstack((a, path[9:, :2], b))
    z = path[0, 2] + rise * np.repeat(np.arange(5) / 4 - 0.5, [13, 9, 9, 9, 13])
    direction = np.r_[-(x + y) / np.sqrt(2), 0]
    return h.hook(np.column_stack((line, z)), db, direction, direction), center, R


def coordinate(r, plan, supports, route, add):
    g = r["layout"]
    modes = g["seismicClosures"]
    rings = defaultdict(list)
    rods = defaultdict(list)
    pile = {t["owner"]: t["nearest"] for t in route["nodePiles"]}
    for b in plan:
        if b["kind"] in ("LONG", "START"):
            rods[b["owner"]].append(b)
        if b["kind"] == "LINK":
            rings[b["owner"], b.get("nodeBand", "STEM")].append(b)
    rows = {name: dict(mode=modes[name], hxMM=0, levels=0) for name in supports}
    for (owner, kind), layers in rings.items():
        name = pile[owner] if kind == "PILE" else owner
        reverse = modes[name] == "YX"
        host = rods[owner]
        pts = np.array([v["points"][0][:2] for v in host])
        if not host:
            raise ValueError("Sin barras para cerrar el cerco.")
        if kind == "PILE":
            center = np.mean(np.array(layers[0]["points"][:-1])[:, :2], axis=0)
            rad = np.linalg.norm(pts - center, axis=1)
            outer = pts[rad > rad.max() - 1]
        lo = max(t["points"][0][2] for t in host)
        hi = min(t["points"][-1][2] for t in host)
        if kind in ("CORE", "STEM"):
            zs = [b["points"][0][2] for b in layers]
            margin = layers[0]["db"] + 1.5
            low = max(lo + margin, min(zs))
            high = min(hi - margin, max(zs))
            if high <= low:
                raise ValueError("Altura insuficiente para los cierres.")
            coordinates = np.linspace(low, high, len(layers))
            if kind == "STEM":
                count = supports[owner]["activeLinks"]
                reach = min(key[4] for key in g["supports"][owner]["keys"])
                cutoff = g["depth"] - reach + margin
                if 1 < count < len(layers) and coordinates[-count] < cutoff < high:
                    coordinates = np.r_[
                        np.linspace(low, cutoff, len(layers) - count + 1)[:-1],
                        np.linspace(cutoff, high, count),
                    ]
            for z, bar in zip(coordinates[:: 1 if kind == "STEM" else -1], layers):
                for p in bar["points"]:
                    p[2] = float(z)
        for i, bar in enumerate(layers):
            if kind == "PILE":
                point = outer[(i * 4 + int(reverse)) % len(outer)]
                line, pivot, radius = h.circular(bar, point, True)
                zone = "HELIX"
            else:
                line, pivot, radius = corner(bar, (i * (1 if kind == "STEM" else -1) + 2 * reverse) % 4)
                zone = "CORNER"
            dist = np.linalg.norm(pts - pivot, axis=1)
            engaged = any(
                dist[j] + (t["db"] + bar["db"]) / 2 <= radius + 1e-4
                and t["points"][0][2] <= line[:, 2].min()
                and t["points"][-1][2] >= line[:, 2].max()
                for j, t in enumerate(host)
            )
            h.measure(bar, line, radius, engaged, zone)
    if set(rows) != set(modes) or any(len(rods[k]) < 4 for k in rows):
        raise ValueError("Falta una jaula longitudinal completa.")
    for owner, row in rows.items():
        weave(r, plan, owner, rods, rings, add, row)
    return rows


def obstacles(r, plan, host, db):
    from .metal_layout_clash import obstacles as hardware

    bolts, pockets = hardware(r)
    corners = np.array([v["points"][0][:2] for v in host])
    lo, hi = corners.min(0) - 220, corners.max(0) + 220
    objs = []
    for b in plan + bolts:
        if b["kind"] in ("TIE_X", "TIE_Y"):
            continue
        points = np.array(b["points"])
        if (points[:, :2].min(0) > hi).any() or (points[:, :2].max(0) < lo).any():
            continue
        objs.append(
            (
                points[:-1],
                points[1:],
                np.full(
                    len(points) - 1,
                    db / 2 + b["db"] / 2 + b.get("pad", 0) + (25 if b["kind"] == "BOLT" else 0),
                ),
            )
        )
    a, b, R = [np.concatenate(v) for v in zip(*objs)]
    return np.minimum(a, b), np.maximum(a, b), R, a[:, :2], b[:, :2], pockets


def forbidden(path, radius, env, db):
    # Project finite chords to plan and reserve a vertical interval around each.
    lo, hi, R, a, b, pockets = env
    limits = R + radius * (1 - np.cos(np.pi / 32)) + 0.05
    l, u = path.min(0), path.max(0)
    candidates = np.flatnonzero(
        ((lo[:, :2] - u < limits[:, None]) & (l - hi[:, :2] < limits[:, None])).all(1)
    )
    c, d = path[:-1], path[1:]
    pairs = []
    for start, stop in ((0, 13), (13, 14), (14, 27)):
        w = np.minimum(c[start:stop], d[start:stop])
        e = np.maximum(c[start:stop], d[start:stop])
        mask = (hi[candidates, :2] + limits[candidates, None] >= w.min(0)).all(1) & (
            lo[candidates, :2] - limits[candidates, None] <= e.max(0)
        ).all(1)
        idx = candidates[mask]
        if len(idx):
            if stop - start == 1:
                pairs.append((idx, np.full(len(idx), start)))
            else:
                z, t = np.nonzero(
                    (
                        (hi[idx, None, :2] + limits[idx, None, None] >= w)
                        & (lo[idx, None, :2] - limits[idx, None, None] <= e)
                    ).all(2)
                )
                pairs.append((idx[z], t + start))
    if not pairs:
        return np.array([]), np.array([])
    i, j = [np.concatenate(v) for v in zip(*pairs)]

    # Distance between planar segments, including crossings.
    def dot(x, y):
        return (x * y).sum(1)

    def gap(x, v):
        f = np.clip(dot(x, v) / np.maximum(1.0e-12, dot(v, v)), 0, 1)
        w = x - f[:, None] * v
        return dot(w, w)

    def cross(x, y):
        return x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0]

    x = a[i] - c[j]
    v = b[i] - a[i]
    w = d[j] - c[j]
    d2 = np.minimum.reduce((gap(x, w), gap(x + v, w), gap(-x, v), gap(w - x, v)))
    inter = (cross(x, w) * cross(x + v, w) < 0) & (cross(x, v) * cross(x - w, v) < 0)
    diff = limits[i] ** 2 - np.where(inter, 0, d2)
    e = np.sqrt(diff[diff > 0])
    q = i[diff > 0]
    low = lo[q, 2] - e
    high = hi[q, 2] + e
    for _, p, t in pockets:
        pad = db / 2 + 26
        if ((np.minimum(c, d) <= t[:2] + pad) & (np.maximum(c, d) >= p[:2] - pad)).all(1).any():
            low = np.append(low, p[2] - pad)
            high = np.append(high, t[2] + pad)
    return low, high


def lanes(sides, axis, rod, db, env, zgrid):
    choices = {}
    direction = np.eye(2)[axis]
    across = np.eye(2)[1 - axis]
    n = len(sides[0])
    for j in range(1, n - 1):
        a, b = sides[0][j], sides[1][j]
        options = []
        for sign in (-1, 1):
            for offset in range(round((rod + db) / 2) + 3, 134, 4):
                # Shift the center of curvature within the hook, keeping the
                # complete cross section of the restrained bar inside.
                gap = (rod + db) / 2 + 1
                radius = max(h.bend(db), (offset + gap) / 2 + (9 if offset > 68 else 2))
                shift = sign * (offset - radius) * across
                if np.linalg.norm(shift) > radius - gap + 0.001:
                    continue
                inset = max(0.0, np.sqrt(max(0, (radius - gap) ** 2 - float(shift @ shift))) - 0.1)
                path = h.cross(
                    a + shift + inset * direction,
                    b + shift - inset * direction,
                    db,
                    sign * (1 - 2 * axis),
                    radius,
                )
                lo, hi = forbidden(path, radius, env, db)
                z0, z1 = np.searchsorted(zgrid, lo), np.searchsorted(zgrid, hi, "right")
                hit = np.bincount(z0, minlength=len(zgrid) + 1) - np.bincount(z1, minlength=len(zgrid) + 1)
                n_hit = hit.cumsum()[:-1]
                cost = (n_hit > 0) * 1000.0 + n_hit * 2.0 + offset * 0.0001
                options.append((path, radius, cost))
        choices[j] = options
    return choices


def weave(r, plan, owner, rods, groups, add, row):
    host = rods[owner]
    rod = host[0]["db"]
    db = 14 if rod > 32 else 12
    env = obstacles(r, plan, host, db)
    zgrid = np.arange(
        np.ceil(host[0]["points"][0][2] + db / 2), np.floor(host[0]["points"][-1][2] - db / 2) + 1, 2.0
    )
    tracks = []
    for axis in range(2):
        sides = h.runs(host, axis)
        if len(sides[0]) * len(zgrid) > 400000:
            raise ValueError("Divide el estudio de las trabas en secciones menores.")
        paths = lanes(sides, axis, rod, db, env, zgrid)
        n = len(sides[0])
        span = np.diff(np.stack(sides)[:, :, 1 - axis], axis=1)
        costs = {k: np.stack([u[2] for u in v]) for k, v in paths.items()}
        # A dynamic program selects a valid subsequence and the elevation
        # with the fewest obstacles. Both end stations remain restrained.
        prev = {0: np.zeros(len(zgrid))}
        choices = {}
        for j in range(1, n):
            pred = j - 1
            jump = (
                j > 1 and span[:, j - 2 : j].sum(1).max() <= 350 and span[:, j - 2 : j].max() - rod <= 150
            )
            left = prev[pred]
            if jump:
                pred = np.where(left < prev[j - 2], j - 1, j - 2)
                left = np.minimum(left, prev[j - 2])
            else:
                pred = np.full(len(zgrid), pred)
            choices[j] = pred
            prev[j] = left + (1 + costs[j].min(0) if j < n - 1 else 0)
        tracks.append((prev[n - 1], n, choices, span, paths, costs))
    first = len(plan)
    # Offset the two orthogonal layers. Reverse their order across the
    # cap interface. Keep a single path across all heights of each band.
    for kind in ("STEM", "CORE"):
        reverse = (row["mode"] == "YX") ^ (kind == "STEM")
        layers = groups[owner, kind]
        row["levels"] += len(layers)
        centers = np.array([np.mean(np.array(b["points"])[:, 2]) for b in layers])
        offsets = np.arange(-55, 56, 2)
        a, b = np.meshgrid(offsets, offsets)
        ok = (a - b >= db + 1) & (a - b <= 32)
        delta = np.column_stack((a[ok], b[ok]))
        if reverse:
            delta = delta[:, ::-1]
        Z = zgrid
        dp = None
        steps = []
        for center in centers:
            idx = np.searchsorted(Z, center + delta)
            allowed = (center + delta >= Z[0]).all(1) & (idx < len(Z)).all(1)
            idx = idx[allowed]
            if not len(idx):
                raise ValueError("Sin espacio para las trabas.")
            z = Z[idx]
            cost = tracks[0][0][idx[:, 0]] + tracks[1][0][idx[:, 1]] + 0.0005 * abs(z - center).sum(1)
            if dp is not None:
                dist = (z[:, None] - Z[steps[-1][0]][None]) * (1 if kind == "STEM" else -1)
                far = (dist.min(2) > db + 28) & (dist.max(2) <= 100)
                far &= (
                    np.abs(z.min(1)[:, None] - Z[steps[-1][0]].max(1)) > db + 1
                    if kind == "STEM"
                    else np.abs(z.max(1)[:, None] - Z[steps[-1][0]].min(1)) > db + 1
                )
                trial = np.where(far, dp[None, :], 1e9)
                last = trial.argmin(1)
                cost += trial.min(1)
            else:
                last = None
            steps.append((idx, last))
            dp = cost
        k = dp.argmin()
        for i in reversed(range(len(steps))):
            idx, last = steps[i]
            for axis, iz in enumerate(idx[k]):
                _, n, choices, span, paths, costs = tracks[axis]
                j = n - 1
                while j:
                    before = choices[j][iz]
                    row["hxMM"] = max(row["hxMM"], float(span[:, before:j].sum(1).max()))
                    j = before
                    if not j:
                        break
                    path, radius, _ = paths[j][costs[j][:, iz].argmin()]
                    points = np.column_stack((path, np.full(len(path), Z[iz])))
                    tie = add(plan, ("TIE_X", "TIE_Y")[axis], owner, db, points, radius)
                    tie.update(layer=i + 1, parent=layers[i]["id"], band=kind, station=int(j))
                    h.measure(tie, points, radius, rod + db <= 2 * radius, "TIE")
            if i:
                k = last[k]

    from .metal_layout_clash import audit, obstacles as hardware

    anchors, openings = hardware(r)
    local = [
        b
        for b in plan[:first]
        if b["kind"] not in ("TIE_X", "TIE_Y")
        and (b["owner"] == owner or b["kind"] in ("MX", "MY", "START") or b.get("nodeBand") == "PILE")
    ] + plan[first:]
    # Resolve residual contacts against the complete, already routed layer.
    pending = {v[k] for v in audit(local, anchors, openings) for k in ("a", "b")}
    byid = {b["id"]: b for b in local}
    layers = defaultdict(list)
    for v in plan[first:]:
        layers[v["band"], v["kind"], v["layer"]].append(v)

    def window(t):
        factor = 1 if t["band"] == "STEM" else -1
        key = (t["band"], t["kind"])
        lo = max(
            (v["points"][0][2] - 100 for v in layers.get((*key, t["layer"] + factor), [])), default=-1e6
        )
        hi = min(
            (v["points"][0][2] + 100 for v in layers.get((*key, t["layer"] - factor), [])), default=1e6
        )
        return lo, hi

    for tie in sorted(plan[first:], key=lambda v: v["station"] % 2, reverse=True):
        loz, hiz = window(tie)
        if tie["id"] not in pending:
            continue
        axis = 0 if tie["kind"] == "TIE_X" else 1
        _, _, _, _, paths, costs = tracks[axis]
        j = tie["station"]
        z0 = tie["points"][0][2]
        center = np.mean(np.array(byid[tie["parent"]]["points"])[:, 2])
        zids = np.where(abs(Z - center) <= 65)[0]
        other = []
        for b in plan[first:]:
            if b is tie or abs(b["points"][0][2] - center) > 115:
                continue
            p = np.array(b["points"])
            extra = 27 if b["kind"] == tie["kind"] else 0
            other.append((p[:-1], p[1:], np.full(len(p) - 1, db + b["pad"] + extra)))
        if not other:
            continue
        a, b, radii = [np.concatenate(q) for q in zip(*other)]
        nearby = (np.minimum(a, b), np.maximum(a, b), radii, a[:, :2], b[:, :2], [])
        best = None
        for k, (path, radius, cost) in enumerate(paths[j]):
            valid = zids[cost[zids] < 1]
            if not len(valid):
                continue
            lo, hi = forbidden(path, radius, nearby, db)
            valid = valid[~((Z[valid, None] >= lo) & (Z[valid, None] <= hi)).any(1)]
            if not len(valid):
                continue
            loss = abs(Z[valid] - z0) + 100 * (
                np.maximum(0.0, Z[valid] - hiz) ** 2 + np.maximum(0.0, loz - Z[valid]) ** 2
            )
            ix = valid[loss.argmin()]
            rank = loss.min() + cost[ix]
            if best is None or rank < best[0]:
                best = rank, radius, np.column_stack((path, np.full(len(path), Z[ix])))
        if best:
            _, radius, points = best
            tie.update(radius=radius, pad=0)
            h.measure(tie, points, radius, True, "TIE")

    # Moving an individual tie can open a strip between two adjacent layers.
    # Sweep all distinct elevations and fill unsupported stations only when
    # a clash-free path exists. The final model is audited independently.
    row.update(extra=0, pitchIssues=0, verticalMM=0.0)
    for axis, (_, n, _, span, paths, _) in enumerate(tracks):
        key = ("TIE_X", "TIE_Y")[axis]
        for band in ("CORE", "STEM"):
            group = groups[owner, band]
            links = [t for t in plan[first:] if t["kind"] == key and t["band"] == band]
            if not links:
                if n > 2:
                    row["pitchIssues"] += 1
                continue

            def gaps():
                zlist = np.array([t["points"][0][2] for t in links])
                times = np.unique(zlist)
                peak = 0.0
                todo = []
                for a in times[:-1]:
                    ids = {0, n - 1}
                    for z in times[times > a]:
                        ids.update(t["station"] for t, hgt in zip(links, zlist) if hgt == z)
                        indices = sorted(ids)
                        lack = [
                            (u, v)
                            for u, v in zip(indices, indices[1:])
                            if v - u > 2
                            or span[:, u:v].sum(1).max() > 350
                            or (v - u == 2 and span[:, u:v].max() - rod > 150)
                        ]
                        if not lack:
                            peak = max(peak, z - a)
                            break
                        if (
                            z - a <= 100
                            and times[-1] - a > 100
                            and not ((times > z) & (times <= a + 100)).any()
                        ):
                            todo.extend((a, u, v) for u, v in lack)
                        if z == times[-1] and z - a > 100:
                            peak = max(peak, z - a)
                    if times[-1] - a > 100 and not ((times > a) & (times <= a + 100)).any():
                        todo.append((a, 0, n - 1))
                return todo, peak

            seen = set()
            for _ in range(min(48, len(links) + 1)):
                gaps_now, peak = gaps()
                issue = next((v for v in gaps_now if v not in seen), None)
                if issue is None:
                    break
                seen.add(issue)
                a, u, v = issue
                other = []
                for b in plan[first:]:
                    if abs(b["points"][0][2] - a - 50) > 100:
                        continue
                    p = np.array(b["points"])
                    other.append(
                        (
                            p[:-1],
                            p[1:],
                            np.full(len(p) - 1, db + b["pad"] + (27 if b["kind"] == key else 0)),
                        )
                    )
                if not other:
                    continue
                aa, bb, rr = [np.concatenate(q) for q in zip(*other)]
                nearby = (np.minimum(aa, bb), np.maximum(aa, bb), rr, aa[:, :2], bb[:, :2], [])
                best = None
                for j in range(u + 1, v):
                    for path, radius, cost in paths[j]:
                        valid = np.where((Z > a) & (Z <= a + 100) & (cost < 1))[0]
                        if not len(valid):
                            continue
                        lo, hi = forbidden(path, radius, nearby, db)
                        valid = valid[~((Z[valid, None] >= lo) & (Z[valid, None] <= hi)).any(1)]
                        if not len(valid):
                            continue
                        ix = valid[np.argmin(abs(Z[valid] - a - 55))]
                        rank = abs(Z[ix] - a - 55) + cost[ix] + 100 * abs(j - (u + v) / 2)
                        if best is None or rank < best[0]:
                            best = rank, j, radius, np.column_stack((path, np.full(len(path), Z[ix])))
                if best:
                    _, j, radius, points = best
                    t = add(plan, key, owner, db, points, radius)
                    i = int(
                        np.argmin([abs(np.mean(np.array(b["points"])[:, 2]) - points[0, 2]) for b in group])
                    )
                    t.update(layer=i + 1, parent=group[i]["id"], station=int(j), band=band, supplement=True)
                    h.measure(t, points, radius, True, "TIE")
                    links.append(t)
                    row["extra"] += 1
            bad, peak = gaps()
            row["pitchIssues"] += len(bad)
            row["verticalMM"] = max(row["verticalMM"], float(peak))
