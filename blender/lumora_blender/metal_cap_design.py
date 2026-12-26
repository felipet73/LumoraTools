"""Finite rectangular pile-cap alternatives. Dimensions in m except input mm."""

from itertools import product
from math import ceil, pi
import numpy as np

from . import metal_collective as group, metal_pile_stm as truss

GOALS = ("MARGIN", "VOLUME", "STEEL")


def candidates(data, o):
    """Discrete layouts within the project footprint. Keep D, length, load
    ratings and geotechnical assumptions unchanged. Sample independent
    pitches at the full and most compact positions, never closer than 3D.
    """
    limit = o["sharedEdge"] / 1000
    D = o["pileD"] / 1000
    span = np.ptp(data["positions"], axis=0)
    floor = max(data["ld"] + 0.18, o["footThickness"] / 1000)
    low = ceil(floor * 20 - 1.0e-8) / 20
    high = o["footMaxH"] / 1000
    heights = group.samples(low, high, 5)
    layouts = group.grids(span + 2 * limit, o)
    for h in heights:
        # Existing full punching perimeter must fit before a candidate can pass.
        minimum = max(max(data["sides"]) / 2 + max(0.25, (h - 0.16) / 2), o["footSide"] / 2000)
        by_layout = []
        for grid in sorted(layouts, key=lambda p: (-p[0] * p[1], p)):
            intervals = np.array(grid) - 1
            lo = np.maximum(minimum, (intervals * 3 * D + D + 0.5 - span) / 2)
            lo = np.ceil(20 * lo - 1.0e-8) / 20
            if max(lo) > limit + 1.0e-9:
                continue
            samples = []
            by_layout.append(samples)
            for edge in sorted(set(product(*[(float(e), limit) for e in lo]))):
                room = (span + 2 * np.array(edge) - D - 0.5) / intervals
                for pitch in sorted(set(product(*[(3 * D, float(max(3 * D, p))) for p in room]))):
                    samples.append((h, edge, grid, pitch))
        # Cover different pile counts before spending the remaining budget
        # varying the edge and spreads of any one layout.
        for i in range(max(map(len, by_layout), default=0)):
            for samples in by_layout:
                if i < len(samples):
                    yield samples[i]


def refine(data, o, row):
    """Try intermediate pitches around the leading grid. Keep the project
    boundaries and only use heights with room for the punching perimeter.
    """
    span = np.ptp(data["positions"], axis=0)
    edge = (np.array(row["size"]) - span) / 2
    layout = tuple(row["layout"])
    D = o["pileD"] / 1000
    hi = (np.asarray(row["size"]) - D - 0.5) / (np.asarray(layout) - 1)
    axes = [sorted(set([3 * D, (3 * D + v) / 2, v])) for v in hi]
    for pitch in product(*axes):
        yield row["h"], tuple(float(v) for v in edge), layout, tuple(float(v) for v in pitch)
    for dh in (-0.05, 0.05):
        h = round(row["h"] + dh, 6)
        if max(o["footThickness"] / 1000, data["ld"] + 0.18) <= h <= o["footMaxH"] / 1000:
            minimum = max(max(data["sides"]) / 2 + max(0.25, (h - 0.16) / 2), o["footSide"] / 2000)
            new_edge = tuple(max(float(v), ceil(20 * minimum - 1.0e-8) / 20) for v in edge)
            if max(new_edge) <= o["sharedEdge"] / 1000 + 1.0e-9:
                yield h, new_edge, layout, tuple(row["pitch"])


def section(data, candidate, o):
    h, edge, layout, pitch = candidate
    xy = data["positions"]
    center = (xy.max(0) + xy.min(0)) / 2
    g = dict(data, center=center.tolist(), axis=None, xy=xy - center)
    result = group.trial(g, np.asarray(edge), h, 0, layout, o, pitch)
    if result is None or result[1] is None:
        return
    d, args = result
    if any(v["value"] > 1 for v in d["checks"].values()):
        return
    group.rc.design(g, *args, h, 0, d, o)
    name, critical = max(d["checks"].items(), key=lambda p: p[1]["value"])
    if critical["value"] > 1:
        return
    return dict(
        key="PILE",
        title=group.NAMES["PILE"],
        groups=[d],
        edge=max(edge),
        edges=list(edge),
        beam=0.0,
        volume=float(d["volume"]),
        h=h,
        layout=layout,
        critical=name,
        case=critical["case"],
        peak=critical["value"],
        error="",
    )


def metrics(choice, path, o):
    d = choice["groups"][0]
    # Ignore straight development in *ordering* only. It is dimensioned
    # exactly to ld so it frequently equals 1 regardless of topology.
    node = max(h["node"] for h in path["heads"])
    bearing = max(h["bearing"] for h in path["heads"])
    utilization = max(
        r["ratio"] for r in path["rows"] if r["name"] != "Desarrollo a ambos lados de la junta"
    )
    steel = 0
    graph = path["diagram"]
    points = np.array(graph["nodes"])
    for q in graph["demands"]:
        steel += q["area"] * np.linalg.norm(points[q["a"]] - points[q["b"]]) * 0.00785
    shaft = d["shaft"]
    steel += (
        pi
        / 4
        * shaft["db"] ** 2
        * shaft["count"]
        * d["count"]
        * (o["pileLength"] - 0.075 + shaft["ld"] / 1000)
        * 0.00785
    )
    steel += sum(2 * (d["size"][i] - 0.15) * m["area"] * 0.00785 for i, m in enumerate(d["mesh"]))
    return dict(
        h=choice["h"],
        size=d["size"],
        layout=list(choice["layout"]),
        piles=d["count"],
        pitch=d["pitch"],
        volume=choice["volume"],
        steel=float(steel),
        peak=path["peak"],
        group=choice["peak"],
        bearing=bearing,
        node=node,
        ratio=utilization,
        ties=path["unresolved"],
        failures=sum(r["ratio"] > 1 for r in path["rows"]),
    )


def rank(row, goal):
    if goal not in GOALS:
        raise ValueError("Objetivo de encepado no válido.")
    # No economy objective can override a failed numerical resistance screen.
    criterion = {"MARGIN": row["ratio"], "STEEL": row["steel"], "VOLUME": row["volume"]}[goal]
    return (max(1, row["peak"]), row["failures"], criterion, row["ratio"], row["volume"], row["steel"])


def layout_search(data, bases, original, o, goal):

    if goal not in GOALS:
        raise ValueError("Objetivo de encepado no válido.")
    stats = dict(tested=0, section=0, solved=0, invalid=0, limited=False)
    best = None
    rows = []

    def consider(item):
        nonlocal best
        try:
            path = truss.audit(data, bases, item, item["groups"][0], o, detailing=True)
        except (ValueError, np.linalg.LinAlgError):
            stats["invalid"] += 1
            return
        stats["solved"] += 1
        row = metrics(item, path, o)
        rows.append(row)
        key = rank(row, goal)
        if best is None or key < best[0]:
            best = key, dict(item, pileSTM=path), row
        return row

    before = consider(original) if not original["error"] else None
    seen = set()
    # Bound the dense truss solves and RC checks on large layouts. Retain
    # candidates at every depth, including both limits of the project.
    budget = {}

    def search():
        for candidate in candidates(data, o):
            yield candidate, False
        if best:
            for candidate in refine(data, o, best[2]):
                yield candidate, True

    for candidate, local in search():
        h, edge, layout, pitch = candidate
        checks, solves = budget.get(h, (0, 0))
        if not local and (checks >= 400 or solves >= 18):
            stats["limited"] = True
            continue
        key = h, tuple(round(v, 7) for v in edge), layout, tuple(round(p, 7) for p in pitch)
        if key in seen:
            continue
        seen.add(key)
        stats["tested"] += 1
        item = section(data, candidate, o)
        budget[h] = checks + 1, solves
        if item is None:
            continue
        stats["section"] += 1
        budget[h] = checks + 1, solves + 1
        consider(item)
    if best is None:
        raise ValueError("Ninguna retícula equilibra la transferencia de todos los apoyos.")
    _, out, selected = best
    path = out["pileSTM"]
    out["tested"] = original["tested"] + stats["tested"]
    top = []
    for row in sorted(rows, key=lambda r: rank(r, goal)):
        if row not in top:
            top.append(row)
        if len(top) >= 5:
            break
    path["optimization"] = dict(
        stats,
        goal=goal,
        before=before,
        selected=selected,
        alternatives=top,
        limit=o["footMaxH"],
        edgeLimit=o["sharedEdge"],
    )
    return out


PILE_KEYS = tuple(k for k in group.DEFAULTS if k.startswith(("pile", "block")))


def profiles(o):
    """Only explicit project records can change the design. The fallback
    isolates the effect of diameter with unchanged geotechnical limits."""
    entries = o.get("pileOptions", [])

    if not isinstance(entries, list) or len(entries) > 3:
        raise ValueError("Se admiten hasta tres opciones de pilotes por proyecto.")
    options = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != set(PILE_KEYS) | {"source"}:
            raise ValueError("Completa todos los datos geotécnicos de cada diámetro.")
        source = entry["source"]
        if not isinstance(source, str) or not source.strip() or len(source) > 120:
            raise ValueError("Indica la referencia del informe geotécnico.")
        spec = {k: entry[k] for k in PILE_KEYS}
        group.validate(dict(o, **spec))
        if spec["pileD"] <= o["pileD"] or any(t[0]["pileD"] == spec["pileD"] for t in options):
            raise ValueError("Usa diámetros distintos y mayores que el inicial.")
        options.append((spec, source.strip()))
    if not options:
        for i in range(1, 4):
            d = 50 * (int(o["pileD"] // 50) + i)
            if d <= 2000:
                options.append((dict(pileD=d), None))
    return options


def optimize(data, bases, original, o, goal, route=None):
    from . import metal_cap_ties

    for base in bases:
        study = base.get("transfer", {}).get("pedestalSTM") or {}
        if study.get("fan") and study["issues"]:
            raise ValueError(
                f"Transferencia local pendiente en {base['name']} · {study['issues'][0]}. "
                "Resolver todos los pedestales antes de comparar retículas de pilotes."
            )
    out = layout_search(data, bases, original, o, goal)
    selected = o
    if route:
        reference = out["pileSTM"]["optimization"]
        initial = reference["selected"]
        rows = [dict(diameter=o["pileD"], mode="BASE", metrics=initial)]
        for spec, source in profiles(o):
            alt = dict(o, **spec)
            description = dict(diameter=spec["pileD"], mode="PROJECT" if source else "SCREEN")
            rows.append(description)
            if source:
                description["source"] = source
            start = group.search(data, "PILE", None, alt)
            if start["error"] and "peak" not in start:
                description["error"] = start["error"]
                continue
            try:
                trial = layout_search(data, bases, start, alt, goal)
            except (ValueError, np.linalg.LinAlgError) as exc:
                description["error"] = start["error"] or str(exc)
                continue
            comparison = trial["pileSTM"]["optimization"]["selected"]
            description["metrics"] = comparison
            # A sensitivity run has no independent capacity evidence.
            if source and rank(comparison, goal) < rank(out["pileSTM"]["optimization"]["selected"], goal):
                out, selected = trial, alt
                out["groups"][0]["pileSpec"] = dict(spec, source=source)
        out["pileSTM"]["optimization"].update(
            diameters=rows, diameter=selected["pileD"], baseDiameter=o["pileD"]
        )
    if route == "NODAL":
        return redesign_nodes(data, bases, out, selected)
    path = out["pileSTM"]
    plan = metal_cap_ties.reinforce(path, out, selected, route=route)
    path["rebar"] = plan
    path["issues"].extend(plan["issues"])
    return out


def redesign_nodes(data, bases, choice, o):
    """Recompute the reference on exactly the same cap and soil records."""
    from .metal_cap_ties import reinforce
    from .metal_cap_nodes import BAR, STEPS

    reference = choice["pileSTM"]
    opt = reference["optimization"]
    plan = reinforce(reference, choice, o, route="CLEARANCE")
    old = opt["selected"]
    report = dict(
        accepted=False,
        original=old,
        bars=plan["bars"],
        kg=plan["kg"],
        pairs=plan["routing"]["after"]["pairs"],
        steps=STEPS,
        diameter=BAR,
    )

    def retain(reason):
        report["reason"] = reason
        opt["nodes"] = report
        plan["routing"]["goal"] = "NODAL"
        reference["rebar"] = plan
        reference["issues"].extend([*plan["issues"], reason])
        return choice

    try:
        trial = truss.audit(data, bases, choice, choice["groups"][0], o, detailing=True, nodal=True)
    except (ValueError, np.linalg.LinAlgError) as exc:
        return retain("Se conserva el trazado de referencia. " + str(exc))
    updated = metrics(choice, trial, o)
    if (
        updated["peak"] > old["peak"] + 1.0e-8
        or updated["failures"] > old["failures"]
        or any(updated[k] > max(1, old[k]) + 1.0e-8 for k in ("bearing", "node"))
    ):
        return retain("Se conserva la referencia por empeoramiento de la transferencia.")
    alternative = dict(choice, pileSTM=trial)
    bars = reinforce(trial, alternative, o, route="NODAL")
    after = bars["routing"]["after"]
    if (
        bars["unplaced"]
        or bars["unsupported"]
        or bars["rho"] > 0.06
        or after["pairs"] > report["pairs"]
        or bars["conflicts"] > plan["conflicts"]
        or (after["pairs"] == report["pairs"] and updated["ratio"] >= old["ratio"])
    ):
        return retain(
            "La redistribución no mejora el conjunto o deja barras sin espacio. "
            + bars["routing"].get("reason", "")
        )
    for head, previous in zip(trial["heads"], reference["heads"]):
        head.update(previousBearing=previous["bearing"], previousNode=previous["node"])
    # A clear route is not a strut-and-tie proof. Quantify how far the
    # installed inclined segment would depart from each ideal line of force.
    xyz = np.asarray(trial["diagram"]["nodes"]) * 1000
    offsets, angles = [], []
    for row in bars["schedule"]:
        vector = xyz[row["a"]] - xyz[row["b"]]
        row["deviation"] = []
        for _, lower, upper, _ in row["lines"]:
            leg = np.subtract(upper, lower)
            cosine = (leg @ vector) / (np.linalg.norm(vector) * np.linalg.norm(leg))
            angles.append(float(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))))
            offsets.append(float(np.linalg.norm(xyz[row["a"]] - upper)))
            row["deviation"].append(dict(angle=angles[-1], offset=offsets[-1]))
    report.update(
        accepted=True,
        rounds=bars["routing"]["rounds"],
        maxAngle=max(angles, default=0.0),
        maxOffset=max(offsets, default=0.0),
    )
    trial["optimization"] = dict(
        opt, nodes=report, selected=updated, alternatives=[updated, *opt["alternatives"][:4]]
    )
    trial["rebar"] = bars
    trial["issues"].extend(bars["issues"])
    trial["issues"].append(
        "Validar redistribución, desvíos de barras respecto de los nudos, anclajes y respuesta cíclica."
    )
    return alternative
