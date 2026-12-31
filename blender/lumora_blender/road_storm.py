"""Triangular event on the accepted system. Finite volume screening on the survey grid."""

from collections import defaultdict
import math
from . import road_hydrology as hydro
from .road_grade import check
from .road_drainage import route


def rating(w, x, a):
    # The high-water limit and the usable Manning section both limit conveyance.
    from .road_river import blockage

    d = a["diameter"]
    start, end = a["path"]
    length = math.dist(start[:2], end[:2])
    slope = (start[2] - end[2]) / length
    lo, hi = a["flow"], a["capacity"]
    for _ in range(24):
        q = (lo + hi) / 2
        r = hydro.control(
            d,
            q / a["count"] / (1 - blockage(w, x) / 100),
            slope,
            length,
            w["manning"],
            w["inletK"],
            x["tail"],
        )
        if max(r["inletHead"], r["outletHead"]) <= min(a["bury"], x["head"]):
            lo = q
        else:
            hi = q
    return lo


def platform(grid, network):
    """Replace the survey under the proposed road with interpolated design edges."""
    from . import road_geometry as geo

    pairs = defaultdict(dict)
    for edge in network["channels"]:
        for end, point in zip(("start", "end"), edge["path"]):
            pairs[edge[end]][edge["side"]] = [point[0], point[1], point[2] + network["height"]]
    rims = [(pairs[k][0], pairs[k][-1]) for k in sorted(pairs)]
    bed = grid.z.copy()
    for (a, b), (c, d) in zip(rims, rims[1:]):
        for tri in ((a, b, c), (b, c, d)):
            tri = tuple(tri if geo.orient(*tri) > 0 else tri[::-1])
            if geo.orient(*tri) < 1e-8:
                continue
            x, y, u, v = geo.bounds(tri)
            for i in range(
                max(0, math.floor((x - grid.x) / grid.step)),
                min(grid.nx, math.ceil((u - grid.x) / grid.step)),
            ):
                for j in range(
                    max(0, math.floor((y - grid.y) / grid.step)),
                    min(grid.ny, math.ceil((v - grid.y) / grid.step)),
                ):
                    pt = grid.x + (i + 0.5) * grid.step, grid.y + (j + 0.5) * grid.step
                    if (i, j) in bed and all(
                        geo.orient(p, q, pt) >= -1e-7 for p, q in zip(tri, tri[1:] + tri[:1])
                    ):
                        bed[i, j] = round(geo._height(tri, pt), 4)
    return bed


def spread(grid, steps, dt, bed=None):
    # Closed boundary, no infiltration. Conservative lateral exchange from higher
    # water surfaces only. Do not redistribute more than a donor cell holds.
    if bed is None:
        bed = grid.z
    cell = grid.step**2
    water = defaultdict(float)
    peak = defaultdict(float)
    touched = False
    unmapped = 0.0
    radius = grid.step
    for sources in steps:
        for point, q in sources:
            i, j = math.floor((point[0] - grid.x) / radius), math.floor((point[1] - grid.y) / radius)
            if (i, j) not in grid.z:
                unmapped += q * dt
                continue
            water[i, j] += q * dt / cell
        for _ in range(4):
            transfer = defaultdict(float)
            for p, d in water.items():
                if d < 0.00001:
                    continue
                touched |= p in grid.boundary
                i, j = p
                for o in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                    if o not in grid.z:
                        continue
                    diff = bed[p] + d - bed[o] - water.get(o, 0.0)
                    if diff <= 0:
                        continue
                    # Broad-crested free exchange with a positivity limiter per face.
                    flux = min(0.125 * min(d, diff), 1.6 * min(d, diff) ** 1.5 * dt / (4 * radius))
                    transfer[p] -= flux
                    transfer[o] += flux
            for p, d in transfer.items():
                water[p] += d
        for p, d in water.items():
            if d > peak.get(p, 0):
                peak[p] = d
    cells = [[i, j, bed[i, j], v] for (i, j), v in sorted(peak.items()) if v >= 0.01]
    check(len(cells) <= 12000, "El área inundada requiere una celda mayor o dividir el estudio.")
    return dict(
        origin=[grid.x, grid.y],
        step=grid.step,
        wet=cells,
        edge=touched,
        unmapped=unmapped,
        area=len(cells) * cell,
        maxDepth=max(peak.values(), default=0),
        storage=sum(water.values()) * cell,
    )


def simulate(report, spec, site, criteria=None):
    works = report.get("project", {}).get("works", {})
    network = works.get("network")
    if not network or report["issues"]:
        return
    w = spec["works"]
    cfg = w["network"]
    events = []
    series = []
    streams = {x["pk"]: x for x in w["crossings"]}
    captures = {(-1 if x["reverse"] else 0, x["pk"]) for x in w["crossings"] if x["gutter"]}
    for a in works["culverts"]:
        a["outfall"]["rated"] = rating(w, streams[a["pk"]], a)
    dt = cfg["minutes"] * 60 / 24
    for i in range(24):
        # Midpoint integration is exact for the volume of this triangular input.
        factor = (1 - abs((i + 0.5) / 12 - 1)) * cfg["storm"] / cfg["reserve"]
        inputs = network["road"] * factor
        incoming, spill = route(network["channels"], captures, factor, True)
        drained = sum(q for key, q in incoming.items() if key not in captures)
        for a in works["culverts"]:
            pk = a["pk"]
            out = a["outfall"]
            source = (a["flow"] - out["incoming"]) * factor
            inputs += source
            side = -1 if streams[pk]["reverse"] else 0
            q = incoming.get((side, pk), 0) if (side, pk) in captures else 0
            feeder = out["downpipe"]
            if feeder and q > feeder["capacity"]:
                spill.append((feeder["path"][0], q - feeder["capacity"]))
                q = feeder["capacity"]
            amount = q + source
            drained += min(amount, out["rated"])
            if amount > out["rated"]:
                spill.append((a["path"][0], amount - out["rated"]))
        over = sum(q for _, q in spill)
        check(abs(inputs - drained - over) < 1e-6, "Revisa el balance de escorrentía.")
        series.append([dt * (i + 0.5) / 60, inputs, drained, over])
        events.append(spill)
    grid = site["watershed"]
    flood = spread(grid, events, dt, platform(grid, network))
    flood.update(
        series=series,
        volume=sum(s[3] for s in series) * dt,
        inflow=sum(s[1] for s in series) * dt,
        outflow=sum(s[2] for s in series) * dt,
    )
    check(abs(flood["volume"] - flood["storage"] - flood["unmapped"]) < 1e-4)
    network["flood"] = flood
    if "river" in cfg:
        from . import road_river

        rain = road_river.design_rain(w, cfg["river"]["roadMinutes"], criteria["rain"])
        network["roadRain"] = rain
        road_river.simulate(report, w, grid, rain)
    for flag, active in (
        ("FLOOD", flood["volume"] > 1e-6),
        ("FLOOD_EDGE", flood["edge"] or flood["unmapped"] > 0),
    ):
        if active:
            report["warnings"].append(flag)
