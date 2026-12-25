"""Physical centre lines in mm for preliminary seismic closure studies.

The optional detail never increases the resistance assigned to a node or bar.
Unresolved wrapping, cover, spacing and collisions require redesign.
"""

from math import pi, sin
from collections import defaultdict
import numpy as np

STRATEGIES = ("XY", "YX")
BASIS = "NEC-SE-HM · ACI 318-14 §§18, 25 · geometría preliminar"


ROUTING = ("FIXED", "LANES", "CENTER")


def validate(g):
    if "coordination" in g:
        rows = g["coordination"]
        if (
            "seismicClosures" not in g
            or not isinstance(rows, dict)
            or rows.keys() != g["supports"].keys()
            or any(m not in ROUTING for m in rows.values())
        ):
            raise ValueError("Indica una estrategia de coordinación por apoyo con sus cierres.")
    if "seismicClosures" not in g:
        return
    modes = g["seismicClosures"]
    if (
        "nodeCages" not in g
        or not isinstance(modes, dict)
        or modes.keys() != g["supports"].keys()
        or any(v not in STRATEGIES for v in modes.values())
    ):
        raise ValueError("Indica el orden de trabas XY o YX de cada jaula del nudo.")


def bend(db):
    # Centreline radius. Screen inside diameters of 4, 6 or 8 bar diameters.
    return db * (2.5 if db <= 16 else 3.5 if db <= 25 else 4.5)


def arc(center, x, y, radius, initial, steps):
    a = (initial + np.arange(steps + 1)) * pi / 16
    return center + radius * (np.cos(a[:, None]) * x + np.sin(a[:, None]) * y)


def hook(points, db, u, v):
    # Both end tangents are directed into the cage.
    tail = max(75, 6 * db)
    return np.vstack((points[0] + u * tail, points, points[-1] + v * tail))


def rectangle(bar, side, rods):
    """Make a lap in elevation at a longitudinal on a straight side.
    Keep all four original corner bends and add two independent returns.
    """
    db = bar["db"]
    path = np.array(bar["points"][:-1])
    if len(path) != 36:
        raise ValueError("Se requiere contorno rectangular con cuatro dobleces.")
    ring = np.roll(path, -9 * side, axis=0)
    x = np.array([[1.0, 0], [0, 1], [-1, 0], [0, -1]])[side]
    y = np.array([-x[1], x[0]])
    mid = (ring[0, :2] + ring[-1, :2]) / 2
    available = float(np.linalg.norm(ring[0, :2] - mid))
    # Prefer the central longitudinal. Offset the two ends in elevation,
    # tapering back to the unmodified part of the hoop on the straight.
    station = min(rods, key=lambda point: abs((point - mid) @ y) + abs((point - mid) @ x))
    offset = float((station - mid) @ y)
    if available <= abs(offset) + db:
        raise ValueError("Sin desarrollo recto para el cierre junto a la barra central.")
    mid += offset * y
    R = max(bend(db), float((mid - station) @ x))
    pivot = mid - x * R
    rise = db + 2 * max(bar["pad"], R * (1 - np.cos(pi / 32))) + 2
    z = ring[0, 2]
    a = arc(pivot, x, y, R, -12, 12)
    b = arc(pivot, x, y, R, 0, 12)
    line = np.vstack(
        (
            np.column_stack((a, np.full(13, z - rise / 2))),
            ring,
            np.column_stack((b, np.full(13, z + rise / 2))),
        )
    )
    return hook(line, db, np.r_[(-x + y) / np.sqrt(2), 0], np.r_[(-x - y) / np.sqrt(2), 0]), pivot, R


def circular(bar, point, refined=False):
    path = np.array(bar["points"])
    center = path[:-1, :2].mean(0)
    r = bar["radius"]
    db = bar["db"]
    R = bend(db)
    if r <= R:
        raise ValueError("El radio de la cabeza no permite cerrar el cerco.")
    x = point - center
    x = x / np.linalg.norm(x)
    y = np.array([-x[1], x[0]])
    pivot = center + (r - R) * x
    if refined:
        bar["pad"] = max(R * (1 - np.cos(pi / 32)), r * (1 - np.cos(pi / 96)))
    rise = db + 2 * bar["pad"] + (0.8 if refined else 2)
    z = path[0, 2]
    a = arc(pivot, x, y, R, -12, 12)
    b = arc(pivot, x, y, R, 0, 12)
    # Spread the elevation change over the circular return.
    ring = arc(center, x, y, r, 0, 32)
    if refined:
        alpha = np.linspace(0, 2 * pi, 97)[:, None]
        ring = center + r * (np.cos(alpha) * x + np.sin(alpha) * y)
    line = np.vstack(
        (
            np.column_stack((a, np.full(13, z - rise / 2))),
            np.column_stack((ring[1:-1], np.linspace(z - rise / 2, z + rise / 2, len(ring))[1:-1])),
            np.column_stack((b, np.full(13, z + rise / 2))),
        )
    )
    return hook(line, db, np.r_[(-x + y) / np.sqrt(2), 0], np.r_[(-x - y) / np.sqrt(2), 0]), pivot, R


def cross(a, b, db, sign, radius):
    u = b - a
    u = u / np.linalg.norm(u)
    v = np.array([-u[1], u[0]]) * sign
    ends = np.vstack((arc(a, v, u, radius, -12, 12), arc(b, v, u, radius, 0, 12)))
    return hook(ends, db, (u - v) / np.sqrt(2), (-u - v) / np.sqrt(2))


def measure(b, points, r, engaged, zone):
    db = b["db"]
    pts = np.asarray(points)
    lengths = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    # Verify measured curvature, total turning and tangency on both returns.
    tangent = True
    radii = []
    angles = []
    for path in (pts, pts[::-1]):
        v = np.diff(path[1:14], axis=0)
        chords = np.linalg.norm(v, axis=1)
        unit = v / chords[:, None]
        turns = np.arccos(np.clip((unit[1:] * unit[:-1]).sum(1), -1, 1))
        # Verify the extension is tangent to the bend, pointing toward
        # the interior rather than back along the outgoing chord.
        into = (path[1] - path[0]) / max(np.linalg.norm(path[1] - path[0]), 1e-6)
        if abs(float(into @ unit[0]) - float(np.cos(pi / 32))) > 1e-5:
            tangent = False
        radii.append(float((chords[:-1] / (2 * np.sin(turns / 2))).min()))
        angles.append(float(np.rad2deg(turns.sum() + turns.mean())))
    tail = float(min(lengths[0], lengths[-1]))
    actual = min(radii)
    angle = min(angles)
    dc = max(max(6 * db, 75) / max(tail, 1e-6), bend(db) / max(actual, 1e-6), 135 / max(angle, 1e-6))
    b.update(
        points=pts.tolist(),
        openEnds=True,
        hooks=dict(
            zone=zone,
            tailMM=tail,
            minTailMM=max(6 * db, 75),
            insideMM=2 * actual - db,
            minInsideMM=2 * bend(db) - db,
            angleDeg=angle,
            ratio=round(dc, 9),
            tangent=tangent,
            engaged=bool(engaged),
        ),
    )
    # Recover arc lengths on real bends, including the two hook returns.
    corrected = lengths.sum() + 24 * (pi / 16 - 2 * sin(pi / 32)) * r
    if zone == "CORNER":
        corrected += 24 * (pi / 16 - 2 * sin(pi / 32)) * b["radius"]
    if zone == "RECT":
        corrected += 32 * (pi / 16 - 2 * sin(pi / 32)) * b["radius"]
    elif zone == "HELIX":
        corrected += 96 * (pi / 48 - 2 * sin(pi / 96)) * b["radius"]
    elif zone == "ROUND":
        corrected += 32 * (pi / 16 - 2 * sin(pi / 32)) * b["radius"]
    b["pad"] = float(max(b["pad"], r * (1 - np.cos(pi / 32))))
    b.update(lengthMM=float(corrected), kg=float(corrected * pi * db**2 / 4 * 7.85e-6))


def runs(rods, axis):
    """Pair actual longitudinal bars on opposite faces, without inventing missing bars."""
    p = np.array([b["points"][0][:2] for b in rods])
    sides = []
    for x in (p[:, axis].min(), p[:, axis].max()):
        side = p[abs(p[:, axis] - x) < 1e-4]
        sides.append(side[np.argsort(side[:, 1 - axis])])
    if len(sides[0]) != len(sides[1]) or len(sides[0]) < 2:
        raise ValueError("Revisa las caras opuestas de la jaula.")

    return sides


def blockers(r, plan):
    from .metal_layout_clash import obstacles

    bolts, pockets = obstacles(r)
    columns = []
    for b in plan + bolts:
        if b["kind"] not in ("BOLT", "LONG", "PIN", "START"):
            continue
        p = b["points"]
        for j in [0, -1] if b["kind"] == "PIN" else [0]:
            columns.append(
                [
                    *p[j][:2],
                    min(p[0][2], p[1][2]),
                    max(p[0][2], p[1][2]),
                    b["db"] / 2,
                    25 if b["kind"] == "BOLT" else 0,
                ]
            )
    return np.array(columns), pockets


def route_axis(sides, axis, heights, rod, db, reservations, reverse):
    """Score alternative tangents against actual vertical reservations.
    A shortest path selects bars to restrain on both faces. All chords
    including the returns are independently audited in 3D afterwards.
    """
    posts, pockets = reservations
    along = 1 - axis
    span = np.diff(np.stack(sides)[:, :, along], axis=1)
    n = len(sides[0])
    heights = np.array(heights)
    reach = posts[:, 4] + db / 2 + 1
    hits = (heights[:, None] >= posts[:, 2] - reach) & (heights[:, None] <= posts[:, 3] + reach)
    choices = {}
    for j in range(1, n - 1):
        a, b = sides[0][j], sides[1][j]
        trials = []
        for radius in (bend(db), bend(db) + 16, bend(db) + 32):
            for sign in (-1, 1) if reverse else (1, -1):
                xy = cross(a, b, db, sign, radius)
                # Fast projection for ranking only. Avoid pairing a vertical
                # obstruction with another elevation of the same column.
                start, end = xy[13], xy[14]
                v = end - start
                t = np.clip((posts[:, :2] - start) @ v / (v @ v), 0, 1)
                dist = np.linalg.norm(posts[:, :2] - start - t[:, None] * v, axis=1)
                cost = hits @ ((dist < reach) * 12.0 + (dist < reach + posts[:, 5]) * 3.0)
                for _, lo, hi in pockets:
                    if (
                        min(start[axis], end[axis]) <= hi[axis]
                        and max(start[axis], end[axis]) >= lo[axis]
                        and lo[along] - 34 <= start[along] <= hi[along] + 34
                    ):
                        cost += 20 * ((heights >= lo[2] - 34) & (heights <= hi[2] + 34))
                # Penalise return tips through neighbouring longitudinal bars.
                for face in sides:
                    tip = xy[0 if face is sides[0] else -1]
                    if np.linalg.norm(face - tip, axis=1).min() < (db + rod) / 2 + 2:
                        cost += 12
                trials.append((cost + 0.002 * radius, xy, radius))
        choices[j] = trials
    results = []
    for layer in range(len(heights)):
        # One intervening longitudinal maximum. Check clear spacing either
        # side of an unsupported bar and centre spacing between restraints.
        path = {0: (0, [], 0.0)}
        for j in range(1, n):
            trial = min(choices[j], key=lambda v: v[0][layer]) if j < n - 1 else None
            picks = []
            for i in range(max(0, j - 2), j):
                gaps = span[:, i:j]
                hx = float(gaps.sum(1).max())
                if j - i == 2 and (hx > 350 or gaps.max() - rod > 150):
                    continue
                penalty, items, previous = path[i]
                picks.append(
                    (
                        penalty + (1 + trial[0][layer] if trial else 0),
                        items + ([(trial[1], trial[2])] if trial else []),
                        max(hx, previous),
                    )
                )
            path[j] = min(picks, key=lambda v: v[0])
        results.append(path[n - 1][1:])
    return results


def detail(r, plan, supports, route, add):
    if "coordination" in r["layout"]:
        from .metal_joint_route import coordinate

        return coordinate(r, plan, supports, route, add)
    modes = r["layout"]["seismicClosures"]
    rings = defaultdict(list)
    rods = defaultdict(list)
    pile = {t["owner"]: t["nearest"] for t in route["nodePiles"]}
    for b in plan:
        if b["kind"] in ("LONG", "START"):
            rods[b["owner"]].append(b)
        if b["kind"] == "LINK":
            rings[b["owner"], b.get("nodeBand", "STEM")].append(b)
    ties = {}
    rows = {}
    for name, spec in supports.items():
        axes = [runs(rods[name], k) for k in range(2)]
        ties[name] = axes
        rows[name] = dict(mode=modes[name], hxMM=0, levels=0)
    reservations = blockers(r, plan)
    for (owner, kind), layers in rings.items():
        name = pile[owner] if kind == "PILE" else owner
        reverse = modes[name] == "YX"
        host = rods[owner]
        pts = np.array([v["points"][0][:2] for v in host])
        if kind == "PILE":
            center = np.mean(np.array(layers[0]["points"][:-1])[:, :2], axis=0)
            rad = np.linalg.norm(pts - center, axis=1)
            outer = pts[rad > rad.max() - 1]
        if kind in ("CORE", "STEM"):
            db = 16 if host[0]["db"] > 32 else 12
            routes = []
            for axis, sides in enumerate(ties[owner]):
                heights = []
                for v in layers:
                    z = v["points"][0][2]
                    # Keep both orthogonal bars below the top cover.
                    if kind == "STEM":
                        z = min(z, r["layout"]["depth"] - r["assumptions"]["coverMM"] - db - 3)
                    heights.append(z + (1 if (axis == 0) ^ reverse else -1) * (db / 2 + 2))
                routes.append(
                    (heights, route_axis(sides, axis, heights, host[0]["db"], db, reservations, reverse))
                )
        for i, bar in enumerate(layers):
            z = bar["points"][0][2]
            if kind == "PILE":
                k = (i + len(outer) // 2 * (i % 2) + int(reverse)) % len(outer)
                point = outer[k]
                line, pivot, radius = circular(bar, point)
            else:
                line, pivot, radius = rectangle(bar, (i + 2 * reverse) % 4, pts)
            if kind in ("CORE", "STEM"):
                # End returns must wrap the height actually occupied by the
                # longitudinal. Keep the common top and the bottom embedment.
                margin = bar["db"] / 2
                lo = max(min(t["points"][0][2], t["points"][-1][2]) for t in host)
                hi = min(max(t["points"][0][2], t["points"][-1][2]) for t in host)
                line[:, 2] += max(0, lo + margin - line[:, 2].min()) - max(
                    0, line[:, 2].max() - (hi - margin)
                )
            dist = np.linalg.norm(pts - pivot, axis=1)
            engaged = any(
                dist[j] + (t["db"] + bar["db"]) / 2 <= radius + 1e-4
                and min(t["points"][0][2], t["points"][-1][2]) <= line[:, 2].min()
                and max(t["points"][0][2], t["points"][-1][2]) >= line[:, 2].max()
                for j, t in enumerate(host)
            )
            measure(bar, line, radius, engaged, "ROUND" if kind == "PILE" else "RECT")
            if kind not in ("CORE", "STEM"):
                continue
            rows[name]["levels"] += 1
            for axis, (heights, options) in enumerate(routes):
                selected, gap = options[i]
                rows[name]["hxMM"] = max(gap, rows[name]["hxMM"])
                for xy, rad in selected:
                    points = np.column_stack((xy, np.full(len(xy), heights[i])))
                    tie = add(plan, ("TIE_X", "TIE_Y")[axis], name, db, points, rad)
                    tie.update(layer=i + 1, parent=bar["id"], band=kind)
                    measure(tie, points, rad, host[0]["db"] + db <= 2 * rad, "TIE")
    return rows


def verify(r, plan, route, issues, tests):
    """Report failures independently of the ordinary strength checks."""
    rows = route["hookRows"]
    for row in rows.values():
        row.update(
            hoops=0, ties=0, geometry=0, wrap=0, cover=0, affected=0, weight=0.0, dc=row["hxMM"] / 350
        )
    g = r["layout"]
    cap = g["cap"]
    cover = r["assumptions"]["coverMM"]
    nearest = {t["owner"]: t["nearest"] for t in route["nodePiles"]}
    for bar in plan:
        if "hooks" not in bar:
            continue
        owner = bar["owner"]
        name = nearest[owner] if bar.get("nodeBand") == "PILE" else owner
        check = bar["hooks"]
        s = rows[name]
        s["ties" if check["zone"] == "TIE" else "hoops"] += 1
        s["dc"] = max(s["dc"], check["ratio"])
        s["geometry"] += int(check["ratio"] > 1 or not check["tangent"])
        s["wrap"] += int(not check["engaged"])
        s["affected"] += int(bar["conflict"])
        s["weight"] += bar["kg"]
        p = np.array(bar["points"])
        rr = bar["db"] / 2
        if bar.get("nodeBand") or bar.get("band") == "CORE":
            clear = min(
                cap[4] + p[:, 2].min(),
                -p[:, 2].max(),
                (np.array(cap[2:4]) / 2 - abs(p[:, :2] - cap[:2])).min(),
            )
            need = max(75, cover)
        else:
            m = g["supports"][name]
            xy = np.add(r["ref"][name]["xy"], m["offset"])
            clear = min(g["depth"] - p[:, 2].max(), (np.array(m["size"]) / 2 - abs(p[:, :2] - xy)).min())
            need = cover
        check.update(coverMM=float(clear - rr), needMM=need)
        s["cover"] += int(clear - rr < need - 1e-6)
    for name, s in rows.items():
        tests[name + " · doblez, extensión y separación transversal"] = dict(
            ratio=s["dc"], case="Detalle", basis=BASIS
        )
        if "pitchIssues" in s:
            if s["pitchIssues"] or s["verticalMM"] > 100:
                issues.append(f"{name} · revisar continuidad de las trabas en altura.")
            tests[name + " · paso vertical de trabas"] = dict(
                ratio=s["verticalMM"] / 100, case="Detalle", basis=BASIS
            )
        if s["geometry"] or s["wrap"] or s["cover"] or s["dc"] > 1:
            issues.append(
                f"{name} · {s['geometry']} dobleces o colas, {s['wrap']} enganches y {s['cover']} recubrimientos por corregir. hx {s['hxMM']:.1f} mm."
            )
    total = {
        k: sum(s[k] for s in rows.values())
        for k in ("hoops", "ties", "geometry", "wrap", "cover", "affected", "weight")
    }
    total.update(ends=2 * (total["hoops"] + total["ties"]), peak=max(s["dc"] for s in rows.values()))
    total["blocked"] = any(total[k] for k in ("geometry", "wrap", "cover", "affected")) or total["peak"] > 1
    if "coordination" in g:
        total["blocked"] |= any(t["pitchIssues"] or t["verticalMM"] > 100 for t in rows.values()) or bool(
            issues
        )
    route["closures"] = total
