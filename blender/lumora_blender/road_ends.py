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


def step(spec, a, spatial, width, depth, model, report, count):
    from .road_contact import analyze

    contact = report["contact"]
    final = contact["nonlinear"]["steps"][-1]
    ys = contact["y"]
    loc = [line[0] for line in contact["x"]] + [contact["x"][-1][-1]]
    domains = [loc] if spec["continuous"] else [loc[i : i + 2] for i in range(len(loc) - 1)]
    peaks = []
    nodes = cases = 0
    balance = residual = loss = equilibrium = 0
    for i, bounds in enumerate(domains):
        lines, zones = grid(bounds, spec["contact"]["padL"], count, (spec["panels"] + 1) // 2)
        cells = mesh.initial(lines, ys)
        state = dict(spec, _endZone=zones)
        if "stations" in final:
            state["_stations"] = final["stations"][i : i + len(lines)]
        load, _, _ = analyze(
            state, a, spatial, width, depth, model["dead"], lines, ys, mesh.split(cells, set(cells))
        )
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
        divisions=count,
        nodes=nodes,
        cases=cases,
        balance=balance,
        residual=residual,
        loss=loss,
        equilibrium=equilibrium,
        peaks=peaks,
    )


def study(spec, a, spatial, width, depth, model, report):
    count = spec["review"]["ends"]
    spans = len(report["contact"]["x"]) if spec["continuous"] else 1
    middle = (spec["panels"] + 1) // 2
    steps = []
    streak = 0

    def valid(t):
        return (
            t["balance"] <= 1e-5 and t["loss"] == 0 and t["residual"] <= 1e-7 and t["equilibrium"] <= 1e-5
        )

    for n in range(1, count + 1):
        if (4 * (middle * spans + 2 * n) + 1) * (4 * (len(report["contact"]["y"]) - 1) + 1) > 3200:
            break
        current = step(spec, a, spatial, width, depth, model, report, n)
        current["change"] = 0
        if steps:
            previous = steps[-1]
            current["change"] = max(
                abs(x - y) / max(1e-12, x, y)
                for left, right in zip(previous["peaks"], current["peaks"], strict=True)
                for x, y in zip(left, right, strict=True)
            )
            streak = (
                streak + 1
                if valid(current) and valid(previous) and current["change"] <= spec["contact"]["tol"]
                else 0
            )
        steps.append(current)
    limited = len(steps) < count
    return dict(
        section=section(a["fc"], a["cracked"], depth, a["slab"], a["web"]),
        steps=steps,
        limited=limited,
        stable=not limited and streak >= 2,
    )
