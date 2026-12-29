"""Longitudinal routing, collector/culvert coupling and outlet works in SI."""

import math
from collections import defaultdict
from .road_grade import check, centre

ROCK = ((0.125, 4, 3.5), (0.15, 4, 3.3), (0.25, 5, 2.4), (0.35, 6, 2.2), (0.5, 7, 2), (0.55, 8, 2))
DROPS = (0.15, 0.2, 0.25, 0.3, 0.375, 0.45, 0.6, 0.75, 0.9, 1.2)


def validate(w, fields):
    n = w["network"]
    check("hydro" in w and w["crossings"], "Define cruces y curvas IDF para la red de drenaje.")
    fields(
        n,
        dict(
            reserve=(1, 4),
            storm=(1, 8),
            minutes=(1, 360),
            freeboard=(0.01, 2),
            scales=(1, 5),
            dropRate=(0.01, 1e6),
            rockRate=(0.01, 1e6),
            slabRate=(0.01, 1e6),
            slab=(0.08, 2),
            trigger=(0.1, 12),
        ),
    )
    if "river" in n:
        from .road_river import validate as validate_river

        validate_river(w, fields)
    check(
        type(n["scales"]) is int and n["storm"] >= n["reserve"],
        "El evento debe ser igual o mayor que el factor de diseño.",
    )


def capacity(b, y, z, n, s):
    area = y * (b + z * y)
    return area * (area / (b + 2 * y * math.hypot(1, z))) ** (2 / 3) * math.sqrt(s) / n if area > 0 else 0.0


def route(edges, collectors, factor=1, limited=False):
    # Edges are in descending elevation order. A sag can receive from both directions.
    incoming = defaultdict(float)
    excess = []
    for e in edges:
        a = (e["side"], e["start"])
        dest = (e["side"], e["end"])
        q = e["local"] * factor + (0 if a in collectors else incoming.pop(a, 0))
        out = min(q, e["capacity"]) if limited else q
        if q > out:
            excess.append((e["path"][1], q - out))
        if not limited:
            e["flow"] = q
        incoming[dest] += out
    return incoming, excess


def channels(work, scale):
    imp = work.impact
    v = imp.v
    w = work.spec
    n = w["network"]
    b = v["bottom"] * scale
    y = v["water"] * scale
    z = v["bank"]
    rim = y + n["freeboard"]
    width = b + 2 * z * rim
    pks = sorted(work.sections)
    if len(pks) < 2:
        return
    edges = []
    total = imp.r["flow"] * n["reserve"]

    def point(sec, side):
        pt = sec["top"][side][1:]
        other = sec["top"][-1 if not side else 0][1:]
        f = width / 2 / math.dist(pt[:2], other[:2])
        return [pt[i] + (pt[i] - other[i]) * f for i in range(2)] + [pt[2] - rim]

    def share(sec):
        left, right = sec["top"][0][3], sec["top"][-1][3]
        mid = centre(sec)
        if left >= mid > right:
            return 0.0
        if right >= mid > left:
            return 1.0
        return 0.5

    for lo, hi in zip(pks, pks[1:]):
        a, index, _ = work.sections[lo]
        c = work.sections[hi][0]
        fraction = (share(a) + share(c)) / 2
        for side, portion in ((0, fraction), (-1, 1 - fraction)):
            p, r = point(a, side), point(c, side)
            start, end = lo, hi
            if p[2] < r[2]:
                p, r, start, end = r, p, hi, lo
            length = math.dist(p[:2], r[:2])
            if length < 1e-7:
                return
            slope = (p[2] - r[2]) / length
            edges.append(
                dict(
                    start=start,
                    end=end,
                    side=side,
                    index=index,
                    path=[p, r],
                    slope=slope,
                    local=total * (hi - lo) / (pks[-1] - pks[0]) * portion,
                    capacity=capacity(b, y, z, v["roughness"], slope),
                )
            )
    edges.sort(key=lambda e: -e["path"][0][2])
    captures = {(-1 if x["reverse"] else 0, x["pk"]) for x in w["crossings"] if x["gutter"]}
    received, _ = route(edges, captures)
    for e in edges:
        q = e["flow"]
        if q > e["capacity"] + 1e-9:
            return
        low, high = 0.0, y
        for _ in range(20):
            mid = (low + high) / 2
            if capacity(b, mid, z, v["roughness"], e["slope"]) < q:
                low = mid
            else:
                high = mid
        e.update(speed=q / (high * (b + z * high)))
        if e["speed"] > imp.p["maxVelocity"] + 1e-6:
            return
    terminal = []
    for (side, pk), q in received.items():
        if (side, pk) in captures or not q:
            continue
        if pk not in (pks[0], pks[-1]) and not any(abs(o - pk) <= v["capture"] for o in v["outlets"]):
            return
        terminal.append(dict(pk=pk, side=side, flow=q))
    return dict(
        scale=scale, bottom=b, height=rim, bank=z, channels=edges, terminal=terminal, road=total
    ), received


def feeder(n, w, q, a, end, head, limit):
    # Gravity collector, available drop to the controlling headwater. Full bore Manning
    # screen including inlet/exit losses, plus a velocity cap.
    length = math.dist(a, end)
    available = a[2] - end[2] - head
    if available <= 0 or length < 1e-6:
        return
    for d in DROPS:
        area = math.pi * d * d / 4
        cap = area * min(
            limit,
            math.sqrt(
                available / ((1 + w["inletK"]) / 19.62 + length * (w["manning"] / (d / 4) ** (2 / 3)) ** 2)
            ),
        )
        if cap >= q:
            return dict(
                diameter=d, capacity=cap, path=[a, end], length=length, cost=n["dropRate"] * d * length
            )


def riprap(d, q, tail):
    # FHWA HEC-14 10.4 (SI). d is the adjusted rise from 10.5 for supercritical flow.
    return 0.2 * d * (q / (math.sqrt(9.81) * d**2.5)) ** (4 / 3) * d / max(0.4 * d, min(tail, d))


def protection(n, x, a):
    d = a["diameter"]
    count = a["count"]
    q = a["flow"] / count
    supercritical = a["depth"] < a["hydrology"]["critical"] and a["hydrology"]["control"] == "inlet"
    required = riprap((d + a["depth"]) / 2 if supercritical else d, q, x["tail"])
    selected = next((k for k in ROCK if k[0] >= required), None)
    if not selected:
        return
    stone, k, m = selected
    span = count * (d + 2 * a["thickness"] + 0.3) - 0.3
    length = k * d
    width = span + 2 * d
    thickness = m * stone
    rock = (width + length / 3) * length * thickness
    # Rectangular equivalent jet at the toe, including ideal free fall. Screen only.
    velocity = math.hypot(a["velocity"], math.sqrt(19.62 * x["drop"]))
    y = q / (velocity * d)
    fr = velocity / math.sqrt(9.81 * y)
    conjugate = y * (math.sqrt(1 + 8 * fr * fr) - 1) / 2 if fr > 1 else y
    pool = 220 * y * math.tanh((fr - 1) / 22) if velocity >= n["trigger"] and fr > 1 else 0.0
    slab = pool * span * n["slab"]
    cost = rock * n["rockRate"] + slab * n["slabRate"]
    return dict(
        required=required,
        d50=stone,
        length=length,
        width=width,
        thickness=thickness,
        rock=rock,
        froude=fr,
        conjugate=conjugate,
        pool=pool,
        slab=slab,
        span=span,
        lining=n["slab"],
        drop=x["drop"],
        tailOK=x["tail"] + x["drop"] >= conjugate,
        cost=cost,
    )


def option(w, x, item, feed):
    n = w["network"]
    apron = protection(n, x, item)
    if not apron:
        return False
    q, start, limit = feed
    tube = feeder(n, w, q, start, item["path"][0], item["head"], limit) if q else None
    if q and not tube:
        return False
    item["outfall"] = dict(incoming=q, downpipe=tube, apron=apron)
    item["cost"] += apron["cost"] + (tube["cost"] if tube else 0)
    return True


def design(work):
    from .road_works import culvert

    imp = work.impact
    w = work.spec
    n = w["network"]
    best = None
    for k in range(n["scales"]):
        result = channels(work, 1 + 0.25 * k)
        if not result:
            continue
        network, received = result
        proposals = {}
        for x in w["crossings"]:
            pk = x["pk"]
            if pk not in work.sections:
                break
            section, i, ends = work.sections[pk]
            side = -1 if x["reverse"] else 0
            q = received.get((side, pk), 0) if x["gutter"] else 0
            a = next(
                (e["path"][1] for e in network["channels"] if e["side"] == side and e["end"] == pk), None
            )
            proposal = culvert(
                w,
                x,
                section,
                ends,
                work.z0,
                q,
                imp.p["maxVelocity"],
                imp.site,
                imp.p,
                feed=(q, a, imp.p["maxVelocity"]),
            )
            if not proposal:
                break
            proposals[pk] = proposal
        else:
            cost = (
                sum(r["cost"] for r in proposals.values())
                + sum(d["channel"] for d in imp.parts) * imp.p["ditch"] * network["scale"] ** 2
            )
            if not best or cost < best[0]:
                best = cost, network, proposals
    if not best:
        imp.flags.add("NETWORK_SIZE")
        return {}
    _, network, proposals = best
    work.summary["network"] = network
    for side in (0, -1):
        edges = [e for e in network["channels"] if e["side"] == side]
        imp.low[side] = min(e["capacity"] for e in edges)
        imp.speed[side] = max(e["speed"] for e in edges)
    if network["terminal"]:
        imp.r["warnings"].append("END_DRAIN")
    if any(a["outfall"]["apron"]["pool"] and not a["outfall"]["apron"]["tailOK"] for a in proposals.values()):
        imp.r["warnings"].append("JUMP_TAIL")
    imp.r["warnings"].append("CHECK_OUTLET_WORKS")
    return proposals
