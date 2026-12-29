"""Crossfall about the centreline. Signed offsets increase to the right of increasing station."""

import json
import math
from pathlib import Path

from .road_grade import centre, check
from .road_geometry import lerp

TABLE = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
CAP = {"urban": 4, "suburban": 6, "plain": 8, "mountain": 10}
FACTOR = {2: 1, 3: 1.2, 4: 1.5, 6: 2}


def validate(v):
    p = v["roll"]
    check(
        isinstance(p, dict)
        and v["speed"] in range(40, 91, 10)
        and type(p.get("lanes")) is int
        and p["lanes"] in FACTOR
        and isinstance(p.get("zone"), str)
        and p["zone"] in CAP
        and type(p.get("ice")) is bool
        and type(p.get("crown")) in (int, float)
        and 1.5 <= p["crown"] <= 3
        and type(p.get("minRun")) in (int, float)
        and 0 <= p["minRun"] <= 2000,
        "Peraltes · Selecciona 40–90 km/h, zona, carriles sin mediana, bombeo y transición.",
    )
    if "alignment" in p:
        from . import road_axis

        road_axis.validate(p)
    if "truck" in p:
        from . import road_widen

        road_widen.validate(v)


def design(radius, v, half):
    p = v["roll"]
    i = v["speed"] // 10 - 4
    cap = CAP[p["zone"]]
    f = TABLE["friction"][i]
    q = v["speed"] ** 2 / 127
    minimum = max(TABLE["radii"][str(cap)][i], q / (cap / 100 + f))
    crown = p["crown"]
    # SN = normal crown, SI = reverse crown. Take the next tighter tabulated radius.
    if cap == 4:
        # No urban distribution in 05..07. Project rule, bounded by table 03.
        e = -crown if q / radius + crown / 100 <= f else cap
    else:
        values = TABLE["tenths"][str(cap)][i]
        value = next((x for r, x in zip(TABLE["radius"], values) if r <= radius + 1e-4), cap * 10)
        e = -crown if value == 0 else max(crown, value / 10)
    run = 0
    if e > 0:
        row = str(2 * math.ceil(e / 2))
        run = max(p["minRun"], TABLE["run"][row][i] * max(FACTOR[p["lanes"]], half / 3.65))
    return dict(
        radius=radius,
        minimum=minimum,
        e=e,
        run=run,
        f=q / radius - e / 100,
        limit=f,
        speedLimit=math.sqrt(127 * radius * (f + e / 100)),
    )


def frame(s):
    a, b = s["top"][0], s["top"][-1]
    w = b[0] - a[0]
    check(a[0] < -0.1 and b[0] > 0.1, "El eje debe estar entre ambos bordes de la calzada.")
    _, x, y, _ = lerp(a, b, -a[0] / w)
    dx, dy = (b[1] - a[1]) / w, (b[2] - a[2]) / w
    check(abs(math.hypot(dx, dy) - 1) < 0.001, "Revisa los offsets y unidades de la sección.")
    return x, y, math.atan2(dy, dx)


def plan(src, v, r, layout=None):
    p = v["roll"]
    frames = list(map(frame, src))
    problems = r["issues"]
    arcs = []
    left, right = -src[0]["top"][0][0], src[0]["top"][-1][0]
    half = max(left, right)
    if abs(left + right - p["lanes"] * 3.65) > 0.01:
        r["warnings"].append("ROLL_WIDTH")
    for s, (x, y, t) in zip(src, frames):
        for key in ("top", "datum"):
            path = s[key]
            check(
                abs(path[0][0] + left) < 0.001
                and path[0][0] >= s["top"][0][0] - 1e-8
                and path[-1][0] <= s["top"][-1][0] + 1e-8
                and all(b[0] > a[0] for a, b in zip(path, path[1:]))
                and abs(path[-1][0] - right) < 0.001
                and all(
                    math.hypot(u - x - d * math.cos(t), w - y - d * math.sin(t)) < 0.002
                    for d, u, w, _ in path
                ),
                "Peraltes · Usa calzada sin mediana con ancho constante y bordes Top y Datum coincidentes.",
            )
    if "truck" in p:
        from . import road_widen

        b = r["roll"] = dict(
            left=left, right=right, cap=CAP[p["zone"]], crown=p["crown"], stations=[], drain=[]
        )
        return road_widen.design(src, frames, v, r, b, design, layout)
    for j, ((x, y, t), (u, w, h)) in enumerate(zip(frames, frames[1:])):
        a, b = src[j]["pk"], src[j + 1]["pk"]
        turn = math.remainder(h - t, math.tau)
        length = b - a
        # Verify the integrated chord against both normals. Never infer a straight
        # or circular interval from an ambiguous mixed tangent/spiral sample.
        mid = t + turn / 2
        d = length if abs(turn) < 1e-7 else length * 2 * math.sin(turn / 2) / turn
        if (
            abs(turn) > math.pi / 2
            or math.hypot(u - x + d * math.sin(mid), w - y - d * math.cos(mid)) > 0.005
        ):
            problems.append("ROLL_AXIS")
        if abs(turn) < 1e-7:
            continue
        radius = length / abs(turn)
        side = 1 if turn > 0 else -1
        if arcs and arcs[-1]["pt"] == a and arcs[-1]["side"] == side:
            arc = arcs[-1]
            if abs(radius - arc["radius"]) > max(0.01, radius * 0.001):
                problems.append("ROLL_AXIS")
            arc.update(pt=b, radius=min(radius, arc["radius"]))
        else:
            arcs.append(dict(pc=a, pt=b, side=side, radius=radius))
    knots = set()
    last = None
    for c in arcs:
        c.update(design(c["radius"], v, half))
        if c["radius"] + 1e-6 < c["minimum"] or abs(c["f"]) > c["limit"] + 1e-8:
            problems.append("ROLL_RADIUS")
        run = c["run"]
        tangent = run * p["crown"] / abs(c["e"])
        c.update(
            begin=c["pc"] - run - tangent,
            end=c["pt"] + run + tangent,
            zeroIn=c["pc"] - run,
            zeroOut=c["pt"] + run,
        )
        if c["begin"] < src[0]["pk"] - 1e-6 or c["end"] > src[-1]["pk"] + 1e-6:
            problems.append("ROLL_LENGTH")
        if last is not None and c["begin"] < last - 1e-6:
            problems.append("ROLL_OVERLAP")
        last = c["end"]
        if run:
            knots.update(
                [
                    c["begin"],
                    c["zeroIn"],
                    c["zeroIn"] + tangent,
                    c["zeroOut"] - tangent,
                    c["zeroOut"],
                    c["end"],
                ]
            )
            if v["speed"] == 80 and 4 < c["e"] <= 6:
                r["warnings"].append("ROLL_80")
        # Chord error at outside edge <= 20 mm.
        span = c["pt"] - c["pc"]
        n = math.ceil(span / c["radius"] * math.sqrt((c["radius"] + half) / 0.16))
        check(n <= 2000, "Subdivide el arco horizontal.")
        knots.update(c["pc"] + span * j / n for j in range(1, n))
    usable = not any(x in problems for x in ("ROLL_LENGTH", "ROLL_OVERLAP", "ROLL_AXIS"))
    r["roll"] = dict(
        curves=arcs,
        stations=[],
        drain=[],
        cap=CAP[p["zone"]],
        applied=usable,
        left=left,
        right=right,
        crown=p["crown"],
    )
    if not arcs:
        r["warnings"].append("ROLL_STRAIGHT")
    return knots if usable else set()


def slopes(report, pk):
    p = report["crown"]
    for c in report["curves"]:
        if c["run"] and c["begin"] - 1e-6 <= pk <= c["end"] + 1e-6:
            outside = max(
                -p,
                c["e"]
                * min(
                    1,
                    (pk - c["zeroIn"]) / c.get("inLength", c["run"]),
                    (c["zeroOut"] - pk) / c.get("outLength", c["run"]),
                ),
            )
            inside = -max(p, outside)
            return (inside, outside) if c["side"] > 0 else (outside, inside)
    return -p, -p


def bend(s, a, b, ratio, report):
    """Circular interpolation in plan. Replace the pavement crossfall, keep vertical layer thickness."""
    x, y, t = frame(a)
    turn = math.remainder(frame(b)[2] - t, math.tau)
    if "widths" in report:
        from . import road_widen

        x, y, t = road_widen.point([a["pk"], b["pk"]], [(x, y, t), frame(b)], report, s["pk"])
    elif abs(turn) >= 1e-7:
        radius = (b["pk"] - a["pk"]) / turn
        x += radius * (math.cos(t + turn * ratio) - math.cos(t))
        y += radius * (math.sin(t + turn * ratio) - math.sin(t))
        t += turn * ratio
    else:
        x, y, t = frame(s)
    z = centre(s)
    l, r = slopes(report, s["pk"])

    def rebuild(path):
        out = []
        for o, _, _, h in path:
            if out and out[-1][0] < 0 < o:
                out.append(
                    list(
                        lerp(
                            out[-1],
                            [o, x + o * math.cos(t), y + o * math.sin(t), h],
                            -out[-1][0] / (o - out[-1][0]),
                        )
                    )
                )
            out.append([o, x + o * math.cos(t), y + o * math.sin(t), h])
        return out

    if "widths" in report:
        new_left, new_right = road_widen.widths(report, s["pk"])
        report["widths"].append([new_left, new_right])
    top = rebuild(s["top"])
    for key in ("datum", "top"):
        s[key] = rebuild(s[key])
        for pt in s[key]:
            o = pt[0]
            u, w = next(
                (u, w) for u, w in zip(top, top[1:]) if u[0] - 1e-8 <= o <= w[0] + 1e-8 and w[0] > u[0]
            )
            original = lerp(u, w, (o - u[0]) / (w[0] - u[0]))[3]
            if "widths" in report:
                o *= new_left / report["left"] if o < 0 else new_right / report["right"]
                pt[:3] = [o, x + o * math.cos(t), y + o * math.sin(t)]
            pt[3] += z - original + abs(o) * (l if o < 0 else r) / 100


def drainage(moved, r, v, z0):
    report = r["roll"]
    if not report["applied"]:
        return
    rows = report["stations"]
    for s in moved:
        z = centre(s)
        rows.append([s["pk"], *slopes(report, s["pk"]), z + z0, s["top"][0][3] + z0, s["top"][-1][3] + z0])
    critical = set()
    previous = [None, None]
    for j, (a, b) in enumerate(zip(rows, rows[1:])):
        length = b[0] - a[0]
        grade = 100 * (b[3] - a[3]) / length
        # Vertical grade is linear between knots, including on a parabola.
        curve = next((c for c in r["curves"] if c["start"] < (a[0] + b[0]) / 2 < c["end"]), None)
        change = (curve["g2"] - curve["g1"]) * length / curve["length"] if curve else 0
        for i, width in enumerate((report["left"], report["right"])):
            start, end = a[i + 1], b[i + 1]
            w0, w1 = (
                (report["widths"][j][i], report["widths"][j + 1][i]) if "widths" in report else (width, width)
            )
            dw = (w1 - w0) / length
            extra0 = w0 * (end - start) / length + start * dw
            extra1 = w1 * (end - start) / length + end * dw
            for pk, cross, g, extra in [
                (a[0], start, grade - change / 2, extra0),
                (b[0], end, grade + change / 2, extra1),
            ]:
                if v["roll"]["ice"] and math.hypot(cross, max(abs(g), abs(g + extra))) > 10 + 1e-6:
                    r["issues"].append("ROLL_ICE")
                if abs(cross) < 1e-5 and min(abs(g), abs(g + extra)) < 0.5 - 1e-6:
                    critical.add(pk)
                if abs(cross) < 1e-5 and g * (g + extra) <= 0:
                    critical.add(pk)
            first, last = grade - change / 2 + extra0, grade + change / 2 + extra1
            low = None
            if previous[i] is not None and previous[i] < -1e-7 and first >= -1e-7:
                low = 0
            elif first < 0 < last:
                low = -first / (last - first)
            if low is not None and start + (end - start) * low <= 0:
                pk = a[0] + low * length
                if not any(
                    abs(pk - x) <= v["capture"] and rows[0][0] <= x <= rows[-1][0] for x in v["outlets"]
                ):
                    critical.add(pk)
            previous[i] = last
    if critical:
        report["drain"] = sorted(critical)
        r["issues"].append("ROLL_DRAIN")


def verify(old, new):
    def same(x, y):
        if type(y) is dict:
            return type(x) is dict and x.keys() == y.keys() and all(same(x[k], z) for k, z in y.items())
        if type(y) is list:
            return type(x) is list and len(x) == len(y) and all(same(a, b) for a, b in zip(x, y))
        if type(y) in (int, float):
            return type(x) in (int, float) and abs(x - y) < 1e-6
        return x is y

    check(same(old, new), "Cambió el peralte o la geometría de la calzada. Vuelve a optimizar.")
