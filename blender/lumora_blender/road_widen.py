"""Recover a tangent–Euler spiral–circle–Euler spiral–tangent from Civil sections."""

from bisect import bisect_right
import json
import math
from pathlib import Path

from .road_grade import check

TABLE = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
# Gauss-Legendre on a single interval with <= pi/2 radians of deflection.
NODES = [
    (x * s, w)
    for x, w in (
        (0.1834346424956498, 0.362683783378362),
        (0.525532409916329, 0.3137066458778873),
        (0.7966664774136267, 0.2223810344533745),
        (0.9602898564975363, 0.1012285362903763),
    )
    for s in (-1, 1)
]


def validate(v):
    p = v["roll"]
    truck = p["truck"]
    check(
        p["lanes"] == 2 and isinstance(truck, dict) and truck.get("roadClass") in ("C1", "C2", "C3"),
        "El barrido requiere dos carriles, uno por sentido, y carretera C1, C2 o C3.",
    )
    for key, lo, hi in (
        ("width", 1, 4),
        ("base", 2, 14),
        ("nose", 0, 4),
        ("tail", 0, 6),
        ("margin", 0, 1),
        ("steer", 5, 65),
        ("minimum", 0, 6),
    ):
        x = truck.get(key)
        check(type(x) in (int, float) and lo <= x <= hi, "Revisa las dimensiones y holguras del camión.")
    check(truck["base"] + truck["nose"] + truck["tail"] <= 20, "Usa un camión rígido de hasta 20 m.")

    if "trailer" in truck:
        a = truck["trailer"]
        check(isinstance(a, dict) and a.get("kind") in ("semi", "drawbar"), "Revisa el tipo de remolque.")
        for key, low, high in (
            ("base", 2, 15),
            ("width", 1, 4),
            ("nose", 0, 4),
            ("tail", 0, 6),
            ("hitch", -1.5, 5),
            ("joint", 5, 85),
        ):
            check(
                type(a.get(key)) in (int, float) and low <= a[key] <= high,
                "Revisa las medidas de la articulación.",
            )
        if a["kind"] == "drawbar":
            check(a["hitch"] >= truck["tail"], "Sitúa el enganche detrás del camión.")
        else:
            check(a["hitch"] <= truck["tail"], "Sitúa la quinta rueda dentro del tractor.")


def allowance(truck, radius, left, right, table):
    inside = max(radius - max(left, right), truck["base"] + truck["width"] / 2 + 1e-6)
    rear2 = inside**2 - truck["base"] ** 2
    rear = math.sqrt(rear2)
    outside = math.hypot(rear + truck["width"] / 2, truck["base"] + truck["nose"])
    need = outside - rear + truck["width"] / 2 + 2 * truck["margin"]
    if "trailer" in truck:
        a = truck["trailer"]
        axle2 = rear2 + a["hitch"] ** 2 - a["base"] ** 2
        if axle2 <= 0:
            return 7.0
        # Front axle follows the lane centre. Reserve space for inward
        # offtracking as well as the larger swing of either trailer end.
        axle = math.sqrt(axle2)
        corner = math.hypot(axle + a["width"] / 2, max(a["base"] + a["nose"], a["tail"]))
        need = max(need, 2 * (truck["margin"] + max(inside - axle + a["width"] / 2, corner - inside)))
    return max(table or 0, truck["minimum"], math.ceil(20 * (need - min(left, right))) / 10)


def tabular(radius, speed, road_class):
    # Table 2A.204-09. An empty cell is different from a specified zero.
    if speed not in TABLE["speed"] or radius > 1500.0001:
        return None
    col = TABLE["speed"].index(speed)
    for r, row in zip(TABLE["radius"], TABLE[road_class]):
        if r <= radius + 0.0001:
            return row[col] / 10 if col < len(row) else None
    return None


def advance(pose, length, k0, k1):
    x, y, t = pose
    dx = dy = 0.0
    for xi, w in NODES:
        s = (1 + xi) / 2
        angle = t + length * s * (k0 + (k1 - k0) * s / 2)
        dx -= w * math.sin(angle)
        dy += w * math.cos(angle)
    return x + length * dx / 2, y + length * dy / 2, t + length * (k0 + k1) / 2


def curvature(c, pk):
    if c is None:
        return 0.0
    scale = 1.0
    if pk < c["pc"] and c["spiralIn"]:
        scale = (pk - c["ts"]) / c["spiralIn"]
    if pk > c["pt"] and c["spiralOut"]:
        scale = (c["st"] - pk) / c["spiralOut"]
    return max(0.0, scale) * c["side"] / c["radius"]


def recover(pks, frames, issues):
    # A full circular interval gives the peak curvature. A complete entrance
    # ramp has half the deflection of a circular arc of the same length.
    turns = [math.remainder(b[2] - a[2], math.tau) for a, b in zip(frames, frames[1:])]
    ks = [angle / (b - a) for angle, a, b in zip(turns, pks, pks[1:])]
    arcs = []
    j = 0
    while j < len(ks):
        if abs(turns[j]) < 1e-7:
            predicted = advance(frames[j], pks[j + 1] - pks[j], 0, 0)
            if math.dist(predicted[:2], frames[j + 1][:2]) > 0.005:
                issues.append("ROLL_AXIS")
            j += 1
            continue
        i = j
        while j < len(ks) and abs(turns[j]) >= 1e-7 and ks[j] * ks[i] > 0:
            j += 1
        k = max(map(abs, ks[i:j]))
        circle = [n for n in range(i, j) if abs(abs(ks[n]) - k) < max(1e-9, k * 1e-5)]
        first, last = circle[0], circle[-1] + 1
        a, b = pks[first] - pks[i], pks[j] - pks[last]
        c = dict(
            pc=pks[first],
            pt=pks[last],
            radius=1 / k,
            side=1 if ks[i] > 0 else -1,
            ts=pks[i],
            st=pks[j],
            spiralIn=a,
            spiralOut=b,
            Ain=math.sqrt(a / k),
            Aout=math.sqrt(b / k),
        )
        if bool(a) != bool(b):
            issues.append("TRUCK_SPIRAL")
        for n in range(i, j):
            predicted = advance(
                frames[n], pks[n + 1] - pks[n], curvature(c, pks[n]), curvature(c, pks[n + 1])
            )
            if (
                abs(turns[n]) > math.pi / 2
                or math.dist(predicted[:2], frames[n + 1][:2]) > 0.005
                or abs(math.remainder(predicted[2] - frames[n + 1][2], math.tau)) > 1e-6
            ):
                issues.append("ROLL_AXIS")
        arcs.append(c)
    return arcs


def widths(b, pk):
    left, right = b["left"], b["right"]
    for c in b["curves"]:
        if c["begin"] <= pk <= c["end"] and c["width"] > 0:
            ratio = min(1, (pk - c["wideStart"]) / c["inLength"], (c["wideEnd"] - pk) / c["outLength"])
            extra = max(0, ratio) * c["width"]
            if c["spiralIn"]:
                return left + extra / 2, right + extra / 2
            return left + (extra if c["side"] > 0 else 0), right + (extra if c["side"] < 0 else 0)
    return left, right


def design(src, frames, v, r, b, peralte, layout=None):
    p = v["roll"]
    truck = p["truck"]
    issues = r["issues"]
    pks = [s["pk"] for s in src]
    if layout is not None:
        b["alignment"], arcs = layout
    else:
        arcs = recover(pks, frames, issues)
    b.update(curves=arcs, widths=[], sweeps=[])
    knots = set()
    last = pks[0]
    half = max(b["left"], b["right"])
    if not arcs:
        r["warnings"].append("ROLL_STRAIGHT")
    for c in arcs:
        radius = c["radius"]
        table = tabular(radius, v["speed"], truck["roadClass"])
        if table is None:
            if not truck["minimum"]:
                issues.append("TRUCK_TABLE")
            else:
                r["warnings"].append("TRUCK_MANUAL")
        # Reserve a conservative steady-state swept width, then check the actual path.
        inside = radius - half
        if inside <= truck["base"] + truck["width"] / 2:
            issues.append("ROLL_RADIUS")
        width = allowance(truck, radius, b["left"], b["right"], table)
        c.update(width=width, table=table)
        c.update(peralte(radius, v, half + (width / 2 if c["spiralIn"] else width)))
        if radius + 1e-6 < c["minimum"] or abs(c["f"]) > c["limit"] + 1e-8:
            issues.append("ROLL_RADIUS")
        if v["speed"] == 80 and 4 < c["e"] <= 6:
            r["warnings"].append("ROLL_80")
        if width > 6:
            issues.append("TRUCK_SPACE")
        run = c["run"]
        if c["spiralIn"] and min(c["spiralIn"], c["spiralOut"]) + 1e-6 < run:
            issues.append("TRUCK_SHORT")
        nominal = max(30 if width else 0, run)
        a = c["spiralIn"] or nominal
        d = c["spiralOut"] or nominal
        # Keep crossfall proportional to curvature through an existing spiral.
        factor = p["crown"] / c["e"] if run else 0
        si = c["pc"] - a
        so = c["pt"] + d
        c.update(
            inLength=a,
            outLength=d,
            wideStart=si,
            wideEnd=so,
            zeroIn=si,
            zeroOut=so,
            begin=si - factor * a,
            end=so + factor * d,
        )
        if c["begin"] < pks[0] - 1e-6 or c["end"] > pks[-1] + 1e-6:
            issues.append("ROLL_LENGTH")
        if c["begin"] < last - 1e-6 and last != pks[0]:
            issues.append("ROLL_OVERLAP")
        last = c["end"]
        knots.update([c["begin"], si, si + a * factor, so - d * factor, so, c["end"]])
        for start, end in ((si, c["pc"]), (c["pc"], c["pt"]), (c["pt"], so)):
            step = min(5, math.sqrt(0.08 * radius * radius / (radius + half + width)))
            count = max(1, math.ceil((end - start) / step))
            check(count <= 2000, "Subdivide el tramo de clotoides.")
            knots.update(start + (end - start) * j / count for j in range(count + 1))
    b["applied"] = not any(
        k in issues
        for k in ("ROLL_AXIS", "ROLL_OVERLAP", "ROLL_LENGTH", "TRUCK_SPIRAL", "ROLL_RADIUS", "TRUCK_SPACE")
    )
    if not b["applied"]:
        return ()
    check(len(knots) <= 2000, "Divide la región para comprobar el barrido.")
    b["sweeps"] = sweep(pks, frames, b, truck)
    r["warnings"].append("TRUCK_END")
    for s in b["sweeps"]:
        if "trailer" in truck and s["joint"] > truck["trailer"]["joint"] + 1e-6:
            issues.append("TRUCK_JOINT")
        if s["gap"] < truck["margin"] - 1e-6:
            issues.append("TRUCK_SPACE")
        if s["angle"] > truck["steer"] + 1e-6:
            issues.append("TRUCK_STEER")

    return knots


def point(pks, frames, b, pk):
    if "alignment" in b:
        from .road_axis import pose

        return pose(b["alignment"], pk)
    i = max(0, min(len(pks) - 2, bisect_right(pks, pk) - 1))
    a, h = pks[i : i + 2]
    arc = next((c for c in b["curves"] if c["ts"] <= a and h <= c["st"]), None)
    return advance(frames[i], pk - a, curvature(arc, a), curvature(arc, pk))


def sweep(pks, frames, b, t):
    """Coupled bicycle model driven at front axle, both lanes, independent of the vertical search."""
    start, end = pks[0], pks[-1]
    n = math.ceil((end - start) / 0.5)
    check(2 <= n <= 12000, "El barrido requiere una región de 1 a 6000 m.")
    step = (end - start) / n
    path = []
    for j in range(n + 1):
        pk = start + step * j
        x, y, a = point(pks, frames, b, pk)
        l, h = widths(b, pk)
        path.append((x, y, math.cos(a), math.sin(a), -l, (h - l) / 2, h))
    trailer = t.get("trailer")
    base = t["base"]
    body = base + t["nose"] + t["tail"]
    count = math.ceil(body)
    edge = [t["nose"] - i * body / count for i in range(count + 1)]
    result = []
    for direction in (1, -1):
        lane = 5 if direction == 1 else 4
        angle = 0.0
        critical = turn_pk = start
        gap = math.inf
        first = True
        track = []
        joint = 0.0
        rear_track = []
        joint_pk = start
        for j in range(n + 1) if direction > 0 else range(n, -1, -1):
            x, y, u, v, *_ = path[j]
            pk = start + step * j
            shift = (path[j][lane] + path[j][lane + 1]) / 2
            x += shift * u
            y += shift * v
            if first:
                theta = math.atan2(direction * u, -direction * v)
                first = False
            else:
                dx, dy = x - prev_x, y - prev_y
                course = math.atan2(dy, dx)
                dist = math.hypot(dx, dy)
                half = theta + dist * math.sin(course - theta) / (2 * base)
                steer = abs(math.degrees(math.remainder(course - half, math.tau)))
                if steer > angle:
                    angle, turn_pk = steer, pk
                theta += dist * math.sin(course - half) / base
            prev_x, prev_y = x, y
            ux, uy = math.cos(theta), math.sin(theta)
            low = math.inf
            bodies = [(x, y, ux, uy, t, edge)]
            if trailer:
                hx = x - ux * (base + trailer["hitch"])
                hy = y - uy * (base + trailer["hitch"])
                if j == (0 if direction == 1 else n):
                    phi = theta
                    span = trailer["base"] + trailer["nose"] + trailer["tail"]
                    steps = math.ceil(span)
                    rear_edge = [trailer["nose"] - k * span / steps for k in range(steps + 1)]
                else:
                    dhx, dhy = hx - old_hx, hy - old_hy
                    heading = math.atan2(dhy, dhx)
                    ratio = math.hypot(dhx, dhy) / trailer["base"]
                    mid = phi + ratio * math.sin(heading - phi) / 2
                    phi += ratio * math.sin(heading - mid)
                old_hx, old_hy = hx, hy
                vx, vy = math.cos(phi), math.sin(phi)
                bend = abs(math.degrees(math.remainder(theta - phi, math.tau)))
                if bend > joint:
                    joint, joint_pk = bend, pk
                bodies.append((hx, hy, vx, vy, trailer, rear_edge))
                if j % 4 == 0 or j == n:
                    rear_track.append([pk, hx - vx * trailer["base"], hy - vy * trailer["base"], bend])
            for bx, by, fx, fy, unit, samples in bodies:
                for d in samples:
                    for offset in (-unit["width"] / 2, unit["width"] / 2):
                        px = bx + fx * d - fy * offset
                        py = by + fy * d + fx * offset
                        # Orthogonal projection onto the nearest local transverse section.
                        f = j + ((py - path[j][1]) * u - (px - path[j][0]) * v) / step
                        for _ in range(2):
                            ix = max(0, min(n, round(f)))
                            a = path[ix]
                            f = ix + ((py - a[1]) * a[2] - (px - a[0]) * a[3]) / step
                        if not 0 <= f <= n:
                            continue
                        ix = min(n - 1, int(f))
                        a, w = path[ix : ix + 2]
                        k = f - ix
                        radial = (px - a[0]) * a[2] + (py - a[1]) * a[3]
                        radial += k * ((px - w[0]) * w[2] + (py - w[1]) * w[3] - radial)
                        lower = a[lane] + k * (w[lane] - a[lane])
                        upper = a[lane + 1] + k * (w[lane + 1] - a[lane + 1])
                        low = min(low, radial - lower, upper - radial)
            if low < gap:
                gap, critical = low, pk
                boxes = [
                    [
                        [bx + fx * d - fy * o, by + fy * d + fx * o]
                        for d, o in (
                            (ds[0], -unit["width"] / 2),
                            (ds[0], unit["width"] / 2),
                            (ds[-1], unit["width"] / 2),
                            (ds[-1], -unit["width"] / 2),
                        )
                    ]
                    for bx, by, fx, fy, unit, ds in bodies
                ]
            if j % 4 == 0 or j == n:
                track.append([pk, shift, low, x, y])
        check(math.isfinite(gap) and all(math.isfinite(p[2]) for p in track), "Revisa el gálibo del tramo.")
        result.append(
            dict(
                direction=direction,
                angle=angle,
                turnPk=turn_pk,
                pk=critical,
                gap=gap,
                partial=True,
                track=track,
                footprint=boxes[0],
            )
        )
        if trailer:
            result[-1].update(joint=joint, jointPk=joint_pk, rearTrack=rear_track, rearFootprint=boxes[1])
    return result
