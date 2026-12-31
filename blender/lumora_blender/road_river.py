"""Return-period design envelope and links from the drainage graph to a surveyed reach."""

import math
from .road_grade import check
from .road_hydrology import intensity


def validate(w, fields):
    r = w["network"]["river"]
    fields(
        r,
        dict(
            pk=(-1e9, 1e9),
            across=(4, 40),
            along=(4, 60),
            channelN=(0.01, 0.2),
            bankN=(0.01, 0.3),
            width=(0.25, 500),
            depth=(0, 50),
            bend=(-500, 500),
            span=(0.25, 500),
            piers=(0, 200),
            beam=(0.05, 10),
            free=(0, 10),
            tail=(0, 50),
            roadMinutes=(0.1, 14400),
        ),
    )
    step = w["hydro"]["grid"]
    pks = {x["pk"] for x in w["crossings"]}
    if "search" in r:
        from .road_bridge import layouts, validate as validate_search

        validate_search(r, fields)
        if "shell" in r:
            from .road_shell import BOUNDS

            fields(r["shell"], BOUNDS)
            check(type(r["shell"]["pierSteps"]) is int, "Revisa incrementos de pila.")
        options = list(layouts(r, step, pks))
        check(options, "Ninguna luz cabe. Revisa la malla, los cruces, las pilas y la luz máxima.")
    if "foundation" in r:
        from .road_foundation import validate as validate_supports

        validate_supports(r, fields)
    if "structure" in r:
        from .road_structure import validate as validate_structure

        validate_structure(r, fields)
    if "spatial" in r:
        from .road_grillage import validate as validate_spatial

        validate_spatial(r, fields)
    if "shell" in r:
        from .road_shell import validate as validate_shell

        validate_shell(r, fields)
        if "contact" in r["shell"]:
            length = r["shell"]["contact"]["padL"]
            check(
                all(2 * length <= x["bay"] + (x["diameter"] / 2 if x["offsets"] else 0) for x in options),
                "Revisa la longitud de los apoyos respecto a la menor luz del puente.",
            )
    receivers = r.get("receivers")
    check(
        type(r.get("bridge")) is bool
        and type(r.get("reverse")) is bool
        and all(type(r[k]) is int for k in ("along", "across"))
        and max(r["span"], r["width"] + 2 * abs(r["bend"])) < 2 * r["across"] * step
        and r["width"] >= 2 * step
        and ("search" in r or r["span"] - r["piers"] >= step)
        and (not r["bridge"] or all(abs(pk - r["pk"]) > r["span"] / 2 for pk in pks)),
        "Revisa la malla, la luz libre y el PK del puente. Separa los cruces de alcantarilla.",
    )
    check(
        isinstance(receivers, list)
        and all(type(v) in (int, float) and v in pks for v in receivers)
        and len(set(receivers)) == len(receivers),
        "Revisa las descargas que llegan al cauce.",
    )
    cases = r.get("cases")
    check(isinstance(cases, list) and 1 <= len(cases) <= 8, "Indica de uno a ocho eventos.")
    if "search" in r:
        check(
            len(options) * len(cases) <= 48,
            "Reduce las alternativas del puente o los eventos a 48 simulaciones.",
        )
    seen = set()
    for c in cases:
        fields(c, dict(period=(1, 10000), blockage=(0, 100), peak=(0, 10000)))
        pk = c.get("pk")
        check(
            (pk is None or type(pk) in (int, float) and pk in pks)
            and type(c.get("design")) is bool
            and (not c["design"] or c["blockage"] < 100)
            and (c["period"], pk, c["blockage"]) not in seen,
            "Revisa escenarios repetidos y PK. El cierre total solo se comprueba.",
        )
        seen.add((c["period"], pk, c["blockage"]))
        for t in [r["roadMinutes"], *(x["duration"] for x in w["crossings"])]:
            intensity(w["hydro"]["idf"], c["period"], t)
    check(any(c["design"] for c in cases), "Selecciona al menos un evento para dimensionar.")


def design_rain(w, minutes, base):
    river = w["network"]["river"]
    return max(
        [base] + [intensity(w["hydro"]["idf"], c["period"], minutes) for c in river["cases"] if c["design"]]
    )


def blockage(w, x):
    cases = w.get("network", {}).get("river", {}).get("cases", [])
    return max(
        [w["blockage"]] + [c["blockage"] for c in cases if c["design"] and c.get("pk") in (None, x["pk"])]
    )


def section(net, r):
    # Linearly interpolate the road edges at the control section, in local metres.
    pair = {}
    for e in net["channels"]:
        u, v = e["start"], e["end"]
        f = (r["pk"] - u) / (v - u)
        if 0 <= f <= 1:
            pair[e["side"]] = [a + (b - a) * f for a, b in zip(*e["path"])]
    check(len(pair) == 2, "El PK del cauce debe estar dentro del corredor.")
    a, b = pair[0], pair[-1]
    if r["reverse"]:
        a, b = b, a
    length = math.dist(a[:2], b[:2])
    check(length > 0)
    return [round((a[i] + b[i]) / 2, 5) for i in range(2)] + [round(min(a[2], b[2]) + net["height"], 5)], [
        round((b[i] - a[i]) / length, 8) for i in range(2)
    ]


def terrain(grid, center, axis, r, probes=None):
    """Resample the TIN raster in stream coordinates. Optional bathymetric correction."""
    import numpy as np

    m, n = r["along"], r["across"]
    step = grid.step
    u, v = axis
    bed = np.empty((2 * m, 2 * n))
    rough = np.empty_like(bed)
    for i in range(2 * m):
        s = (i - m + 0.5) * step
        for j in range(2 * n):
            t = (j - n + 0.5) * step
            fx = (center[0] + s * u - t * v - grid.x) / step - 0.5
            fy = (center[1] + s * v + t * u - grid.y) / step - 0.5
            x, y = math.floor(fx), math.floor(fy)
            z = 0
            for k in (0, 1):
                for l in (0, 1):
                    check(
                        (x + k, y + l) in grid.z,
                        "El tramo 2D sale del TIN. Reduce la malla o amplía el terreno.",
                    )
                    if probes is not None:
                        probes[x + k, y + l] = grid.z[x + k, y + l]
                    z += grid.z[x + k, y + l] * (1 - abs(fx - x - k)) * (1 - abs(fy - y - l))
            d = abs(t - r["bend"] * math.sin(math.pi * s / (m * step))) / (r["width"] / 2)
            bed[i, j] = round(z - r["depth"] * max(0, 1 - d * d), 4)
            rough[i, j] = r["channelN"] if d < 1 else r["bankN"]
    return bed, rough


def hydrographs(w, works, case, road_rain):
    from .road_drainage import route

    net = works["network"]
    n = w["network"]
    r = n["river"]
    streams = {x["pk"]: x for x in w["crossings"]}
    captures = {(-1 if x["reverse"] else 0, x["pk"]) for x in streams.values() if x["gutter"]}
    rain = lambda t: intensity(w["hydro"]["idf"], case["period"], t)
    road = net["road"] * rain(r["roadMinutes"]) / road_rain / n["reserve"]
    inlets = []
    for a in works["culverts"]:
        pk = a["pk"]
        x = streams[pk]
        block = case["blockage"] if case.get("pk") in (None, pk) else w["blockage"]
        cap = a["outfall"]["rated"] * (100 - block) / (100 - blockage(w, x))
        peak = rain(x["duration"]) * x["runoff"] * a["hydrology"]["area"] / 360
        inlets.append(dict(pk=pk, capacity=cap, peak=peak, blockage=block, spill=0.0))
    dt = n["minutes"] * 60 / 24
    series = []
    for i in range(24):
        f = 1 - abs((i + 0.5) / 12 - 1)
        pending, spills = route(net["channels"], captures, f * road / net["road"], True)
        lost = sum(q for _, q in spills)
        received = 0.0
        passed = sum(q for key, q in pending.items() if key not in captures)
        for a, inlet in zip(works["culverts"], inlets):
            pk = a["pk"]
            x = streams[pk]
            q = pending.get((-1 if x["reverse"] else 0, pk), 0.0) if x["gutter"] else 0.0
            tube = a["outfall"]["downpipe"]
            captured = min(q, tube["capacity"]) if tube else 0.0
            demand = inlet["peak"] * f
            through = min(inlet["capacity"], captured + demand)
            if "search" in r and pk in r["receivers"]:
                through = captured + demand
                inlet.setdefault("supply", []).append(through)
            spill = max(0.0, q + demand - through)
            inlet["spill"] += spill * dt
            lost += spill
            if pk in r["receivers"]:
                received += through
            else:
                passed += through
        total = (road + sum(a["peak"] for a in inlets)) * f
        check(abs(total - lost - received - passed) < 1e-6, "Revisa el balance del sistema de drenaje.")
        series.append([total, passed, lost, received, case["peak"] * f])
    return inlets, series


def simulate(report, w, grid, road_rain):
    from .road_inertia import solve

    works = report["project"]["works"]
    net = works["network"]
    n = w["network"]
    r = n["river"]
    center, axis = section(net, r)
    probes = {}
    bed, rough = terrain(grid, center, axis, r, probes)
    from .road_bridge import Exchange, layouts, rank, score

    streams = {x["pk"]: x for x in w["crossings"]}
    options = layouts(r, grid.step, streams) if "search" in r else [None]
    interval = n["minutes"] * 60 / 24
    rows = []
    winner = 0
    for layout in options:
        trial = []
        for c in r["cases"]:
            inlets, series = hydrographs(w, works, c, road_rain)
            exchange = Exchange(r, bed, grid.step, works["culverts"], inlets, streams) if layout else None
            res = solve(bed, rough, grid.step, center[2], r, series, interval, layout, exchange)
            for inlet in inlets:
                inlet.pop("supply", None)
            res.update(inlets=inlets, period=c["period"], spill=sum(s[2] for s in series) * interval)
            trial.append(res)
        if layout:
            row = score(layout, r, trial, center[2])
            if "foundation" in r:
                from .road_foundation import size

                size(r, row, trial, bed, center[2], grid.step)
            rows.append(row)
            limit = r["search"]["scourLimit"]
            if len(rows) > 1 and rank(rows[winner], limit) <= rank(row, limit):
                continue
            winner = len(rows) - 1
        outcomes = trial
    selected = max(
        range(len(outcomes)),
        key=lambda i: (outcomes[i]["reached"], outcomes[i]["stage"], outcomes[i]["area"]),
    )
    net["river"] = dict(
        samples=[[i, j, z] for (i, j), z in sorted(probes.items())],
        bed=bed.ravel().tolist(),
        center=center,
        axis=axis,
        step=grid.step,
        selected=selected,
        cases=outcomes,
        along=r["along"],
        across=r["across"],
        span=rows[winner]["span"] if rows else r["span"],
        **(dict(search=dict(winner=winner, rows=rows)) if rows else {}),
        beam=r["beam"],
        minutes=n["minutes"],
        free=r["free"],
        bridge=r["bridge"],
    )
    for key, flag in (
        (
            "RIVER_MARGIN",
            any(x["reached"] and x["stage"] > center[2] - r["beam"] - r["free"] for x in outcomes)
            and r["bridge"],
        ),
        ("BRIDGE_STRUCTURE", rows and not rows[winner].get("structure", {}).get("ok", True)),
        ("BRIDGE_FOUNDATION", rows and not rows[winner].get("foundation", {}).get("ok", True)),
        ("BRIDGE_LIMIT", rows and not rows[winner]["ok"]),
        ("RIVER_EDGE", any(x["edge"] for x in outcomes)),
        ("BLOCK_SPILL", any(x["spill"] > 1e-5 for x in outcomes)),
    ):
        if flag:
            report["warnings"].append(key)
