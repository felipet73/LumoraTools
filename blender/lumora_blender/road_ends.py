"""Fixed axle positions. Separate end sensitivity study on nested deck strips."""

from math import sqrt
from .road_grillage import torsion
from .road_endurance import endurance
from . import road_local as mesh


def section(fc, cracked, depth, slab, width):
    e = 4700000 * sqrt(fc) * cracked
    height = depth - slab
    return dict(
        ea=e * width * height,
        ei=e * width * height**3 / 12,
        gj=e / 2.4 * torsion(width, height),
        offset=depth / 2,
    )


def grid(loc, pad, count, middle):
    zones = [min(2 * pad, (b - a) / 4) for a, b in ((loc[0], loc[1]), (loc[-2], loc[-1]))]
    lines = []
    for i, (a, b) in enumerate(zip(loc, loc[1:])):
        left = a + zones[0] if i == 0 else a
        right = b - zones[1] if i == len(loc) - 2 else b
        line = [a + (left - a) * j / count for j in range(count)] if i == 0 else []
        line.extend(left + (right - left) * j / middle for j in range(middle))
        if i == len(loc) - 2:
            line.extend(right + (b - right) * j / count for j in range(count))
        lines.append([*line, b])
    return lines, zones


def face_grid(ys, web, divisions):
    # Two quadratic half-web panels. Refine the clear slab from both faces.
    from .road_grade import check

    check(
        2 <= divisions <= 8 and 0 < web < (ys[-1] - ys[0]) / (len(ys) - 2),
        "Revisa las caras de las vigas y sus separaciones.",
    )
    coords = [ys[0]]
    edge = (divisions + 1) // 2
    for i, y in enumerate(ys[1:-1]):
        a = coords[-1]
        m = divisions if i else edge
        coords.extend(a + (y - web / 2 - a) * j / m for j in range(1, m))
        coords.extend((y - web / 2, y, y + web / 2))
    a = coords[-1]
    coords.extend(a + (ys[-1] - a) * j / edge for j in range(1, edge))
    return [*coords, ys[-1]]


def step(spec, a, spatial, width, depth, model, report, count, divisions=None):
    from .road_contact import analyze

    contact = report["contact"]
    final = contact["nonlinear"]["steps"][-1]
    ys = contact["y"]
    loc = [line[0] for line in contact["x"]] + [contact["x"][-1][-1]]
    domains = [loc] if spec["continuous"] else [loc[i : i + 2] for i in range(len(loc) - 1)]
    peaks = []
    pressure = []
    nodes = cases = 0
    balance = residual = loss = equilibrium = 0
    for i, bounds in enumerate(domains):
        lines, zones = grid(bounds, spec["contact"]["padL"], count, (spec["panels"] + 1) // 2)
        state = dict(spec, _endZone=zones)
        if divisions:
            # Keep the final longitudinal grid, including all midside stations.
            lines = [
                [v for l, r in zip(line, line[1:]) for v in (l, (l + r) / 2)] + [line[-1]] for line in lines
            ]
            state["_faceGrid"] = face_grid(ys, a["web"], divisions)
            cells = mesh.initial(lines, state["_faceGrid"])
        else:
            cells = mesh.initial(lines, ys)
            cells = mesh.split(cells, set(cells))
        if "stations" in final:
            state["_stations"] = final["stations"][i : i + len(lines)]
        load, pads, _ = analyze(state, a, spatial, width, depth, model["dead"], lines, ys, cells)
        if divisions:
            pressure.extend(row[1:] for row in pads)
        nodes += load["nodes"]
        cases += load["cases"]
        balance = max(balance, load["balance"])
        residual = max(residual, load["residual"])
        loss = max(loss, max(load["loss"]))
        equilibrium = max(equilibrium, load["_local"]["equilibrium"])
        for m, t in load["_ranges"]:
            life = endurance(spec, report["traffic"], m + t, 0, a["slab"], model["slab"]["area"])
            peaks.append([m, t, life["stress"], life["damage"]])
    return dict(
        divisions=divisions or count,
        **(dict(pressure=pressure) if divisions else {}),
        nodes=nodes,
        cases=cases,
        balance=balance,
        residual=residual,
        loss=loss,
        equilibrium=equilibrium,
        peaks=peaks,
    )


def study(spec, a, spatial, width, depth, model, report, *, transverse=False):
    count = spec["review"]["ends"]
    spans = len(report["contact"]["x"]) if spec["continuous"] else 1
    middle = (spec["panels"] + 1) // 2
    steps = []
    streak = 0

    def valid(t):
        return (
            t["balance"] <= 1e-5 and t["loss"] == 0 and t["residual"] <= 1e-7 and t["equilibrium"] <= 1e-5
        )

    def measures(row):
        yield from (v for zone in row["peaks"] for v in zone)
        yield from (v for pad in row.get("pressure", []) for v in pad[2:])

    last = spec["review"].get("faceEnd", 4)
    for n in range(last - 2, last + 1) if transverse else range(1, count + 1):
        nx = 4 * (middle * spans + 2 * (count if transverse else n)) + 1
        ny = (
            2 * len(face_grid(report["contact"]["y"], a["web"], n)) - 1
            if transverse
            else 4 * (len(report["contact"]["y"]) - 1) + 1
        )
        if nx * ny > (12000 if transverse else 3200):
            break
        current = step(
            spec,
            a,
            spatial,
            width,
            depth,
            model,
            report,
            count if transverse else n,
            n if transverse else None,
        )
        current["change"] = 0
        if steps:
            previous = steps[-1]
            current["change"] = max(
                abs(x - y) / max(1e-12, x, y)
                for x, y in zip(measures(previous), measures(current), strict=True)
            )
            streak = (
                streak + 1
                if valid(current) and valid(previous) and current["change"] <= spec["contact"]["tol"]
                else 0
            )
        steps.append(current)
    limited = len(steps) < (3 if transverse else count)
    result = dict(
        steps=steps,
        limited=limited,
        stable=not limited and streak >= 2,
    )

    if not transverse:
        result["section"] = section(a["fc"], a["cracked"], depth, a["slab"], a["web"])
        if spec["review"].get("transverse"):
            result["transverse"] = (
                dict(steps=[], stable=False, limited=True)
                if limited
                else study(spec, a, spatial, width, depth, model, report, transverse=True)
            )
    return result
