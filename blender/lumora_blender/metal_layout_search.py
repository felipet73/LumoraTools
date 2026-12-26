"""Bounded, replayable proposals. AI can choose moves, never capacities or pass/fail."""

from copy import deepcopy
from math import ceil, pi, sqrt
import numpy as np
from . import metal_jacket_contact as contact
from . import metal_node_cage as cages, metal_hoop_detail as hooks
from . import metal_layout as solver, metal_layout_breakout as breakout
from .metal_anchor_transfer import RODS
from . import (
    metal_edge_route as edge,
    metal_direct_stm as direct_stm,
    metal_deviated_ties as bent,
    metal_collectors as collector_stm,
    metal_collector_fit as adaptive,
    metal_reinforced_path as reinforced,
)

MOVES = ("ALIGN", "INSET_X", "INSET_Y", "SPREAD", "KEEP")
LABEL = dict(ALIGN="Alinear", INSET_X="Acercar X", INSET_Y="Acercar Y", SPREAD="Separar", KEEP="Mantener")


PATTERNS = ("PERIMETER", "ROWS_X", "ROWS_Y")
GOALS = ("EDGE", "BALANCED", "STEEL")
DESIGN_LABEL = dict(PERIMETER="Perímetro", ROWS_X="Filas X", ROWS_Y="Filas Y")


def anchor_points(pattern, n, x, y):
    if pattern == "ROWS_Y":
        return [[sign * x, float(v)] for v in np.linspace(-y, y, n // 2) for sign in (-1, 1)]
    perimeter = pattern == "PERIMETER"
    points = [[float(u), sign * y] for u in np.linspace(-x, x, n // 2 - perimeter) for sign in (-1, 1)]
    if perimeter:
        points.extend([[-x, 0], [x, 0]])
    return points


def transfer_candidate(l, baseline, o, pattern, n, goal):
    """Seed discrete trials, never replace contact, steel or breakout checks.
    Use full reactions to scale key area. Torque and effective bearing are
    recomputed by the solver for each support after moving the keys.
    """
    if n > o["maxAnchors"] or o["anchorMode"] not in ("AUTO", "KEY"):
        raise ValueError("Revisa el número de anclajes y el permiso de usar llaves.")
    stock = [(inch * 25.4, tpi) for inch, tpi in RODS if inch <= o["maxRodIn"]]
    if not stock:
        raise ValueError("Sin pernos disponibles dentro del límite del proyecto.")
    d, tpi = stock[-2 if goal != "EDGE" and len(stock) > 1 else -1]
    H = o["depthLimit"]
    # Search proportions, not prescribed dimensions. Slightly shorter
    # pedestals and a smaller blank in the low-mass trial.
    depth = H if goal != "STEEL" else 5 * round(0.96 * H / 5)
    fraction = 0.16 if pattern == "PERIMETER" else 0.185
    t = min(350, o["maxBasePlate"], 5 * round(H * fraction / 5))
    embed = min(depth - d - 75, max(6 * d, 5 * round(0.517 * H / 5)))
    l.update(
        denseRings=True,
        pairedPins=True,
        depth=depth,
        thickness=t,
        diameter=d,
        area=pi / 4 * (d - 0.9743 * 25.4 / tpi) ** 2,
        embed=embed,
    )
    cap = np.array(l["cap"])
    for name, s in l["supports"].items():
        if len(s["anchors"]) > n or len(s["keys"]) > 2:
            raise ValueError("La propuesta reduciría el grupo de anclajes o requiere más de dos llaves.")
        center = np.add(baseline["ref"][name]["xy"], s["offset"])
        available = np.minimum(o["pedestalLimit"], cap[2:4] - 2 * abs(center - cap[:2]))
        dual = len(s["keys"]) == 2
        full = dual or any(s["offset"]) or goal == "EDGE"
        ratio = 1 if full else 0.95
        s["size"] = (5 * np.floor(available * ratio / 5)).tolist()
        x = 5 * round(available[0] * 0.29 / 5)
        y = 5 * round(available[1] * (0.29 if goal == "EDGE" else 0.27) / 5)
        s["plate"] = [2 * x + 4 * d, 2 * y + 4 * d]
        s["anchors"] = anchor_points(pattern, n, x, y)
        q = baseline["supports"][name]["transfer"]["shearL1KN"] * 1000
        area = q / (0.65 * 0.85 * o["fc"] * len(s["keys"]))
        if dual:
            side = min(o["maxKeySide"], max(100, 5 * round(0.85 * sqrt(area) / 5)))
            shift = 5 * ceil((side / 2 + 110) / 5)
            height = max(100, 5 * ceil(area * 1.36 / (side * 5)))
            vector = (0, shift) if pattern == "ROWS_Y" else (shift, 0)
            s["keys"] = [[sign * vector[0], sign * vector[1], side, side, height] for sign in (-1, 1)]
        else:
            factor = 1.115 if goal != "STEEL" else 1.07
            side = min(o["maxKeySide"], max(100, 5 * round(factor * sqrt(area) / 5)))
            height = max(100, 5 * ceil(area * 1.035 / (side * 5)))
            s["keys"] = [[0, 0, side, side, height]]


def validate_steps(steps, hardware=False, routes=False):
    if not isinstance(steps, list) or len(steps) > 4:
        raise ValueError("Plan de búsqueda inválido")
    for step in steps:
        if (
            not isinstance(step, dict)
            or set(step) - {"transfer"} != {"move", "diameterPct", "shiftPct"}
            or step["move"] not in MOVES
            or type(step["diameterPct"]) is not int
            or not 100 <= step["diameterPct"] <= 175
            or type(step["shiftPct"]) is not int
            or not 0 <= step["shiftPct"] <= 50
            or (step["move"] in ("ALIGN", "KEEP") and step["shiftPct"] != 0)
        ):
            raise ValueError("La IA propuso un cambio fuera de los límites")
        if routes and "transfer" not in step:
            raise ValueError("Falta la vía de transferencia.")
        if "transfer" in step:
            trial = step["transfer"]
            if (
                not hardware
                or not isinstance(trial, dict)
                or set(trial)
                != ({"pattern", "count", "goal", "route"} if routes else {"pattern", "count", "goal"})
                or (routes and trial["route"] not in breakout.ROUTES)
                or trial["pattern"] not in PATTERNS
                or type(trial["count"]) is not int
                or trial["count"] not in (8, 10, 12)
                or trial["goal"] not in GOALS
            ):
                raise ValueError("El cambio de anclajes requiere autorización y parámetros válidos.")
    return steps


def move_piles(points, reference, diameter, mode, shift):
    xy = np.array(points, float)
    supports = np.array([v["xy"] for v in reference.values()])
    center = supports.mean(0)
    if mode == "KEEP":
        return xy.tolist()
    # Only snap piles close to a support or to the common centre.
    targets = np.vstack([supports, center])
    distance = np.linalg.norm(xy[:, None] - targets, axis=2)
    for i, row in enumerate(distance):
        j = int(row.argmin())
        if row[j] <= diameter / 2 and np.count_nonzero(distance[:, j] <= diameter / 2) == 1:
            xy[i] = targets[j]
    if mode in ("INSET_X", "INSET_Y"):
        k = int(mode == "INSET_Y")
        xy[:, k] += (center[k] - xy[:, k]) * shift / 100
    if mode == "SPREAD":
        xy += (xy - center) * shift / 100
    return xy.round(3).tolist()


def base_candidate(l, ref, o, compact):
    """Optional new steel hardware and pedestal. Preserve offsets and key count."""
    rod = [(inch * 25.4, tpi) for inch, tpi in RODS if inch <= o["maxRodIn"] and inch * 25.4 >= l["diameter"]]
    if not rod or o["maxAnchors"] < 8 or o["anchorMode"] not in ("AUTO", "KEY"):
        raise ValueError("Faltan opciones comerciales dentro del límite del proyecto")
    d, tpi = rod[-1]
    H = o["depthLimit"]
    l.update(
        denseRings=True,
        depth=H,
        thickness=min(o["maxBasePlate"], max(l["thickness"], round(H / 4))),
        diameter=d,
        area=pi / 4 * (d - 0.9743 * 25.4 / tpi) ** 2,
        embed=min(H - d - 75, max(l["embed"], round(0.68 * H))),
    )
    cap = np.array(l["cap"])
    for name, s in l["supports"].items():
        center = np.add(ref[name]["xy"], s["offset"])
        size = np.minimum(o["pedestalLimit"], cap[2:4] - 2 * abs(center - cap[:2]))
        if any(np.asarray(s["size"]) > size) or len(s["anchors"]) > 8 or len(s["keys"]) > 2:
            raise ValueError("Conservar el grupo de anclajes y llaves existente")
        s["size"] = size.tolist()
        w = min(size)
        x, y = round(w * 0.265), round(w * 0.27)
        s["plate"] = [2 * x + 4 * d, 2 * y + 4 * d]
        s["anchors"] = [[float(u), v] for u in np.linspace(-x, x, 4) for v in (-y, y)]
        side = min(o["maxKeySide"], round(w * (0.125 if compact else 0.135)))
        depth = round(H * (0.39 if compact else 0.46))
        if len(s["keys"]) == 2:
            s["keys"] = [[sign * round(w * 0.12), 0, side, side, depth] for sign in (-1, 1)]
        else:
            size = min(o["maxKeySide"], side + round(0.035 * w))
            s["keys"] = [[0, 0, size, size, depth]]


def summarize(r):
    steel = r["steel"]
    return {
        **steel["summary"],
        **(
            dict(
                punchPeak=r["seismic"]["peak"],
                punchFailed=r["seismic"]["punchFailed"],
                liftKN=r["seismic"]["design"]["peakKN"],
                minLiftKN=r["seismic"]["design"]["minimumKN"],
                volume=float(np.prod(r["layout"]["cap"][2:]) / 1e9),
            )
            if "seismic" in r
            else {}
        ),
        **(
            dict(
                capPeak=max(
                    (
                        v["transfer"]["capReference"]["ratio"]
                        for v in r["supports"].values()
                        if "capReference" in v["transfer"]
                    ),
                    default=None,
                ),
                detailFailed=sum(row["exceeded"] for row in steel["breakout"].values()),
                detailPeak=max(row["peak"] for row in steel["breakout"].values()),
                pinPeak=max(row["pin"] for row in steel["breakout"].values()),
                jointPeak=max(row["joint"] for row in steel["breakout"].values()),
                shearPeak=max(row["shear"] for row in steel["breakout"].values()),
            )
            if steel.get("breakout")
            else {}
        ),
        "pileD": r["pileD"],
        "uplift": r["metrics"]["uplift"],
        "checksPending": sum(v["ratio"] > 1 for v in steel["controls"] if v["owner"] == "Encepado"),
        "overload": sum(max(0, v["ratio"] - 1) for v in steel["controls"]),
        "issues": len(r["warnings"]),
        "anchors": r["metrics"]["anchors"],
        "steelKg": steel["mass"]["total"],
        "rodKN": max(v["transfer"]["rodKN"] for v in r["supports"].values()),
        "edgeFloor": max(v["transfer"]["edgeFloor"]["ratio"] for v in r["supports"].values()),
        "edgePeak": max(
            v["checks"]["Hormigón · interacción y borde"]["ratio"] for v in r["supports"].values()
        ),
        "boltPeak": max(v["checks"]["Pernos · tracción y corte"]["ratio"] for v in r["supports"].values()),
        "concretePending": sum(
            v["checks"]["Hormigón · interacción y borde"]["ratio"] > 1 for v in r["supports"].values()
        ),
        "mats": [[m["count"], m["db"]] for m in steel["mats"]],
        "moved": steel["route"]["moved"],
        "critical": steel["controls"][0]["name"],
    }


def reinforced_candidate(l, baseline, o, trial):
    """Proportions are seeds, not standard dimensions or capacities.
    Use separate keys to carry torsion, leave space for the opposed U legs
    and scale key dimensions to full support demand.
    """
    pattern, n, goal = trial["pattern"], trial["count"], trial["goal"]
    transfer_candidate(l, baseline, o, pattern, n, "EDGE")
    H, d = l["depth"], l["diameter"]
    l["thickness"] = min(o["maxBasePlate"], 350, 5 * round(H * (0.18 if goal != "STEEL" else 0.175) / 5))
    l["embed"] = min(H - d - 75, max(6 * d, 5 * round(0.67 * H / 5)))
    for name, s in l["supports"].items():
        a, b = s["size"]
        x = 5 * round(0.2625 * a / 5)
        y = 5 * round((0.285 if goal == "STEEL" else 0.2875) * b / 5)
        s["plate"] = [2 * x + 4 * d, 2 * y + 4 * d]
        pts = anchor_points(pattern, n, x, y)
        if pattern == "PERIMETER" and n == 12:
            pts = [
                [float(u), float(v)]
                for u in np.linspace(-x, x, 4)
                for v in (-y, -0.4 * y, 0.4 * y, y)
                if abs(u) == x or abs(v) == y
            ]
        s["anchors"] = pts
        demand = baseline["supports"][name]["transfer"]["shearL1KN"] * 1000
        area = demand / (2 * 0.65 * 0.85 * o["fc"])
        w = min(o["maxKeySide"], max(100, 5 * round(0.65 * sqrt(area) / 5)))
        b = min(o["maxKeySide"], max(100, 5 * round(1.04 * sqrt(area) / 5)))
        h = max(100, 5 * round((1.22 if goal == "EDGE" else 1.18) * area / w / 5))
        shift = w / 2 + 5 * ceil(1.65 * d / 5)
        s["keys"] = [[i * shift, 0, w, b, h] for i in (-1, 1)]
        if pattern == "ROWS_Y":
            s["keys"] = [[0, i * shift, b, w, h] for i in (-1, 1)]
    breakout.propose(l, baseline, o, trial["route"])


def compare_routes(bars, o, layout, baseline, supplied):
    """Different load paths are explicit studies, never automatic upgrades."""
    old = summarize(baseline)
    fixed = solver.has_ratings(o)
    queue = [(step, "IA") for step in supplied]
    n = min(12, int(o["maxAnchors"]) // 2 * 2)
    for route, goal in (
        ("CAP", "BALANCED"),
        ("CAGE", "BALANCED"),
        ("DEEP", "BALANCED"),
        ("CAP", "STEEL"),
        ("CAP", "EDGE"),
    ):
        if n >= 8:
            queue.append(
                (
                    dict(
                        move="KEEP",
                        diameterPct=100,
                        shiftPct=0,
                        transfer=dict(pattern="PERIMETER", count=n, goal=goal, route=route),
                    ),
                    "Local",
                )
            )
    seen = []
    pool = []
    reasons = []
    for step, source in queue:
        l = deepcopy(layout)
        before = old["pileD"]
        if fixed and step["diameterPct"] != 100:
            reasons.append("El estudio geotécnico fija el diámetro de los pilotes.")
            continue
        l["pileDiameter"] = (
            min(2000, max(before, round(before * step["diameterPct"] / 5000) * 50))
            if step["diameterPct"] != 100
            else before
        )
        l["piles"] = move_piles(layout["piles"], baseline["ref"], before, step["move"], step["shiftPct"])
        trial = step["transfer"]
        try:
            reinforced_candidate(l, baseline, o, trial)
            if l in seen:
                continue
            seen.append(l)
            r = solver.calculate(bars, o, l, reinforce=True)
            summary = summarize(r)
        except (ValueError, np.linalg.LinAlgError) as exc:
            reasons.append(str(exc)[:180])
            continue
        if (
            len(r["steel"]["breakout"]) != len(baseline["ref"])
            or r["metrics"]["residualKN"] > 1e-5
            or summary["incomplete"] > old["incomplete"]
            or any("perímetro" not in issue for issue in r["steel"]["issues"])
            or summary["uplift"]
            and not old["uplift"]
            or summary["checksPending"] - summary.get("punchFailed", 0) > old["checksPending"]
            or (r["metrics"]["pilePeak"] is None and baseline["metrics"]["pilePeak"] is not None)
        ):
            reasons.append("Armado, equilibrio o comprobación de cimentación incompletos.")
            continue
        delta = np.linalg.norm(np.subtract(l["piles"], layout["piles"]), axis=1)
        pool.append(
            dict(
                layout=l,
                summary=summary,
                hardware=True,
                source=source,
                pattern=DESIGN_LABEL[trial["pattern"]],
                transfer=trial,
                route=breakout.TITLES[trial["route"]],
                move=LABEL[step["move"]],
                displacement=float(delta.max()),
                shifted=int((delta > 0.01).sum()),
                previewOnly=bool(summary["clashes"] or summary["detailFailed"] or summary["checksPending"]),
                warnings=r["warnings"],
            )
        )
    # Allow an initial CAP study to reach the detailed comparison even
    # if the original cap has newly detected edge punching failures.
    seed = next((row for row in pool if row["transfer"]["route"] == "CAP"), None)
    if seed and seed["summary"].get("punchFailed"):
        base = dict(
            layout=seed["layout"],
            ref=baseline["ref"],
            pileD=seed["summary"]["pileD"],
            assumptions=baseline["assumptions"],
        )
        trial = fit_cap(base, "BOTH")
        if trial not in seen:
            seen.append(trial)
            try:
                r = solver.calculate(bars, o, trial, reinforce=True)
                s = summarize(r)
                if not inspection_only(r, s) and (not s["uplift"] or old["uplift"]):
                    pool.append(
                        dict(
                            seed,
                            layout=trial,
                            summary=s,
                            fit="BOTH",
                            source="Local",
                            move=seed["move"] + " y ampliar ambos ejes",
                            warnings=r["warnings"],
                            previewOnly=False,
                        )
                    )
            except (ValueError, np.linalg.LinAlgError) as exc:
                reasons.append(str(exc)[:180])
    pool.sort(
        key=lambda item: (
            item["previewOnly"],
            item["summary"]["clashes"],
            item["summary"]["detailFailed"],
            item["summary"]["detailPeak"],
            item["summary"]["steelKg"],
        )
    )
    # Include the best of each family even when some are preview-only.
    choices = []
    for row in pool:
        if not any(v["route"] == row["route"] for v in choices):
            choices.append(row)
    for row in sorted(pool, key=lambda p: p["source"] != "IA"):
        if len(choices) < 4 and row not in choices:
            choices.append(row)
    return dict(
        before=old, options=choices, tried=len(seen), fixed=fixed, reasons=list(dict.fromkeys(reasons))[:4]
    )


FITS = {"BOTH": "Ambos ejes", "X": "Eje X", "Y": "Eje Y", "HEADS": "Cabezas de pilote"}


def fit_cap(r, fit):
    """Provide d/2 plus detailing clearance beyond the relevant faces.
    Extend only, preserving every support, pile, anchor and cover.
    """
    layout = deepcopy(r["layout"])
    cap = layout["cap"]
    refs = r["ref"]
    axes = np.array([v["xy"] for v in refs.values()])
    center = (axes.min(0) + axes.max(0)) / 2
    d = cap[4] - max(75, r["assumptions"]["coverMM"]) - 60
    half = abs(np.subtract(layout["piles"], center)).max(0) + r["pileD"] / 2
    if fit != "HEADS":
        for name, ref in refs.items():
            s = layout["supports"][name]
            half = np.maximum(half, abs(np.add(ref["xy"], s["offset"]) - center) + np.array(s["size"]) / 2)
    for k, key in enumerate(("X", "Y")):
        if fit in ("BOTH", "HEADS", key):
            span = half[k] + d / 2 + 15
            if span + abs(cap[k] - center[k]) > cap[k + 2] / 2:
                span = max(span, cap[k + 2] / 2 + abs(cap[k] - center[k]))
                cap[k] = float(center[k])
                cap[k + 2] = 100 * ceil(span / 50)
    return layout


def inspection_only(r, s):
    evidence = r["seismic"]["proof"]
    return bool(
        evidence["nodes"]["failed"]
        or (evidence["geotech"]["peak"] or 0) > 1
        or s["clashes"]
        or s["incomplete"]
        or s.get("detailFailed")
        or s["checksPending"]
        or len(r["steel"]["breakout"]) != len(r["ref"])
        or r["seismic"]["unresolved"]
        or not r["seismic"]["cases"]
        or r["metrics"]["residualKN"] > 1e-5
        or (r["metrics"]["pilePeak"] or 0) > 1
    )


def compare_caps(bars, o, baseline, steps):
    if (
        not baseline.get("seismic")
        or not isinstance(steps, list)
        or len(steps) > 4
        or any(
            not isinstance(p, dict)
            or set(p) != {"fit"}
            or not isinstance(p["fit"], str)
            or p["fit"] not in FITS
            for p in steps
        )
    ):
        raise ValueError("Requiere anclajes embebidos y ejes de ensayo válidos.")
    proposals = [p["fit"] for p in steps]
    if len(set(proposals)) != len(proposals):
        raise ValueError("Ensayos de encepado duplicados.")
    original = baseline["layout"]["cap"]
    seen = {tuple(original)}
    options = []
    reasons = []
    for fit in dict.fromkeys([*proposals, *FITS]):
        layout = fit_cap(baseline, fit)
        cap = layout["cap"]
        if tuple(cap) in seen:
            continue
        seen.add(tuple(cap))
        try:
            r = solver.calculate(bars, o, layout, reinforce=True)
            s = summarize(r)
        except (ValueError, np.linalg.LinAlgError) as exc:
            reasons.append(str(exc)[:180])
            continue
        blocked = inspection_only(r, s)
        options.append(
            dict(
                layout=layout,
                fit=fit,
                move=FITS[fit],
                source="IA" if fit in proposals else "Local",
                hardware=False,
                shifted=0,
                displacement=0,
                previewOnly=blocked,
                summary=s,
                warnings=r["warnings"],
            )
        )
    options.sort(
        key=lambda p: (
            p["previewOnly"],
            p["summary"]["clashes"],
            p["summary"]["failed"],
            p["summary"]["steelKg"],
            p["summary"]["volume"],
        )
    )
    if not options and not reasons:
        reasons.append("El contorno ya tiene espacio para estos perímetros.")
    return dict(before=summarize(baseline), options=options, tried=len(seen) - 1, fixed=True, reasons=reasons)


def distribute(trial, strategies):
    """Bounded trial moves in the local axes. Keep counts and column/pile coordinates."""
    trial["coordination"] = strategies
    d = trial["diameter"]
    for name, method in strategies.items():
        if method == "FIXED":
            continue
        s = trial["supports"][name]
        if method == "CENTER":
            s["offset"] = [0, 0]
        # Use the larger anchor extent as the long side. Reserve two
        # tangential corridors. Revalidate plate, drilling and edge distances.
        group = np.array(s["anchors"], float)
        far = np.max(abs(group), axis=0)
        short = int(np.argmin(far))
        long = 1 - short
        for a in s["anchors"]:
            if abs(a[short]) >= far[short] - 1.0e-6:
                a[short] += float(np.sign(a[short])) * round(0.55 * d / 5) * 5
            inward = round(d / 8) if abs(a[long]) >= far[long] - 1.0e-6 else round(0.32 * d / 5) * 5
            a[long] = float(np.sign(a[long])) * max(0, abs(a[long]) - inward)
        s["plate"] = np.maximum(s["plate"], 2 * np.max(abs(np.array(s["anchors"])), axis=0) + 4 * d).tolist()
        for key in s["keys"]:
            key[short] += float(np.sign(key[short])) * round(0.47 * d / 5) * 5
            key[4] = min(trial["depth"] - 75, max(key[4], 5 * round(0.525 * trial["depth"] / 5)))


def changes(g, trial, route, base):
    before, after = g["supports"], trial["supports"]
    rows = route["hookRows"].values()
    return dict(
        original=base,
        extra=sum(q["extra"] for q in rows),
        pitchIssues=sum(q["pitchIssues"] for q in rows),
        verticalMM=max(q["verticalMM"] for q in rows),
        recentered=sum(s["offset"] != before[n]["offset"] for n, s in after.items()),
        plateChanges=sum(s["plate"] != before[n]["plate"] for n, s in after.items()),
        anchors=sum(x != y for n, s in after.items() for x, y in zip(s["anchors"], before[n]["anchors"])),
        keyChanges=sum(x != y for n, s in after.items() for x, y in zip(s["keys"], before[n]["keys"])),
    )


def compare_nodes(
    bars,
    o,
    baseline,
    steps,
    order,
    closures,
    coordination=False,
    edges=False,
    direct=False,
    deviated=False,
    collectors=False,
    tuning=False,
    pathway=False,
):
    g = baseline["layout"]
    names = list(baseline["ref"])
    if g.get("breakout", {}).get("mode") != "CAP" or not baseline.get("seismic", {}).get("proof"):
        raise ValueError("Primero calcula la conexión directa al encepado.")
    if not isinstance(steps, list) or len(steps) > 1:
        raise ValueError("Se admite una combinación de estrategias por estudio.")
    if steps:
        if (
            not isinstance(order, list)
            or not all(isinstance(k, str) for k in order)
            or len(order) != len(names)
            or set(order) != set(names)
        ):
            raise ValueError("Confirma el orden de los apoyos para el diseño de nudos.")
        names = order
    assignments = []
    expected = (
        {"cages"} | ({"closures"} if closures else set()) | ({"coordination"} if coordination else set())
    )
    if edges:
        expected |= {"head", "collars"}
    if direct:
        expected.add("fan")
    if deviated:
        expected.add("route")
    if collectors:
        expected.add("collectors")
    if tuning:
        expected.add("tuning")
    if pathway:
        expected.add("pathway")
    for step in steps:
        if (
            not isinstance(step, dict)
            or (
                set(step) != expected
                and not (
                    pathway
                    and set(step)
                    in (
                        expected
                        | {
                            "shaft",
                            "angleGoal",
                            "joint",
                            "surface",
                            "embedded",
                            "capFrame",
                            "pileTie",
                            "jacketFit",
                            "contactMesh",
                        },
                        expected
                        | {
                            "shaft",
                            "angleGoal",
                            "joint",
                            "surface",
                            "embedded",
                            "capFrame",
                            "pileTie",
                            "jacketFit",
                            "contactMesh",
                            "ribPlan",
                        },
                        expected | {"shaft"},
                        expected | {"shaft", "angleGoal"},
                        expected | {"shaft", "angleGoal", "joint"},
                        expected | {"shaft", "angleGoal", "joint", "surface"},
                        expected | {"shaft", "angleGoal", "joint", "surface", "embedded"},
                        expected | {"shaft", "angleGoal", "joint", "surface", "embedded", "capFrame"},
                        expected
                        | {"shaft", "angleGoal", "joint", "surface", "embedded", "capFrame", "pileTie"},
                        expected
                        | {
                            "shaft",
                            "angleGoal",
                            "joint",
                            "surface",
                            "embedded",
                            "capFrame",
                            "pileTie",
                            "jacketFit",
                        },
                    )
                )
            )
            or (
                "ribPlan" in step
                and (
                    not isinstance(step["ribPlan"], list)
                    or len(step["ribPlan"]) != len(names)
                    or any(
                        not isinstance(v, str) or v not in reinforced.lift.ribs.GOALS for v in step["ribPlan"]
                    )
                )
            )
            or (
                "contactMesh" in step
                and (
                    not isinstance(step["contactMesh"], list)
                    or len(step["contactMesh"]) != len(names)
                    or any(not isinstance(v, str) or v not in contact.MESH for v in step["contactMesh"])
                )
            )
            or (
                "jacketFit" in step
                and (
                    not isinstance(step["jacketFit"], list)
                    or len(step["jacketFit"]) != len(names)
                    or any(
                        not isinstance(v, str) or v not in reinforced.lift.fit.GOALS
                        for v in step["jacketFit"]
                    )
                )
            )
            or (
                "pileTie" in step
                and (
                    not isinstance(step["pileTie"], list)
                    or len(step["pileTie"]) != len(names)
                    or any(not isinstance(v, str) or v not in reinforced.lift.MODES for v in step["pileTie"])
                )
            )
            or (
                "capFrame" in step
                and (
                    not isinstance(step["capFrame"], list)
                    or len(step["capFrame"]) != len(names)
                    or any(
                        not isinstance(v, str) or v not in reinforced.frames.SHARES for v in step["capFrame"]
                    )
                )
            )
            or (
                "embedded" in step
                and (
                    not isinstance(step["embedded"], list)
                    or len(step["embedded"]) != len(names)
                    or any(
                        not isinstance(v, str) or v not in reinforced.embedded.LEVELS
                        for v in step["embedded"]
                    )
                )
            )
            or (
                "surface" in step
                and (
                    not isinstance(step["surface"], list)
                    or len(step["surface"]) != len(names)
                    or any(k not in tuple(reinforced.surface.GOALS) for k in step["surface"])
                )
            )
            or (
                "joint" in step
                and (
                    not isinstance(step["joint"], list)
                    or len(step["joint"]) != len(names)
                    or any(k not in tuple(reinforced.joint.GOALS) for k in step["joint"])
                )
            )
            or ("angleGoal" in step and step["angleGoal"] not in ("COMBINED", "ANCHORS", "KEYS"))
            or (
                "shaft" in step
                and (
                    not isinstance(step["shaft"], list)
                    or len(step["shaft"]) != len(g["piles"])
                    or any(v not in tuple(reinforced.shaft.GOALS) for v in step["shaft"])
                )
            )
            or (
                pathway
                and (
                    not isinstance(step["pathway"], list)
                    or len(step["pathway"]) != len(g["piles"])
                    or any(v not in tuple(reinforced.MODES) for v in step["pathway"])
                )
            )
            or (
                collectors
                and (
                    not isinstance(step["collectors"], list)
                    or len(step["collectors"]) != len(names)
                    or any(v not in tuple(collector_stm.PLANS) for v in step["collectors"])
                )
            )
            or (
                tuning
                and (
                    not isinstance(step["tuning"], list)
                    or len(step["tuning"]) != len(names)
                    or any(v not in tuple(adaptive.OPTIONS) for v in step["tuning"])
                )
            )
            or (deviated and step["route"] not in tuple(bent.ROUTES))
            or (direct and step["fan"] not in tuple(direct_stm.FANS))
            or (
                edges
                and (
                    step["head"] not in tuple(edge.OPTIONS)
                    or not isinstance(step["collars"], list)
                    or len(step["collars"]) != len(names)
                    or any(t not in tuple(edge.LAYERS) for t in step["collars"])
                )
            )
            or (
                coordination
                and (
                    not isinstance(step["coordination"], list)
                    or len(step["coordination"]) != len(names)
                    or any(t not in hooks.ROUTING for t in step["coordination"])
                )
            )
            or (
                closures
                and (
                    not isinstance(step["closures"], list)
                    or len(step["closures"]) != len(names)
                    or any(v not in hooks.STRATEGIES for v in step["closures"])
                )
            )
            or not isinstance(step["cages"], list)
            or len(step["cages"]) != len(names)
            or any(not isinstance(v, str) or v not in cages.MODES for v in step["cages"])
        ):
            raise ValueError("Se requiere exactamente una estrategia de confinamiento por apoyo.")
        assignments.append(
            (
                tuple(step["cages"]),
                tuple(step.get("closures", [])),
                tuple(step.get("coordination", [])),
                step.get("head"),
                tuple(step.get("collars", [])),
                (
                    step["fan"],
                    tuple(step["collectors"]),
                    tuple(step["tuning"]),
                    tuple(step.get("pathway", [])),
                    tuple(step.get("shaft", [])),
                    step.get("angleGoal", "COMBINED"),
                    tuple(step.get("joint", [])),
                    tuple(step.get("surface", [])),
                    tuple(step.get("embedded", [])),
                    tuple(step.get("capFrame", [])),
                    tuple(step.get("pileTie", [])),
                    tuple(step.get("jacketFit", [])),
                    tuple(step.get("contactMesh", [])),
                    tuple(step.get("ribPlan", [])),
                )
                if tuning
                else (step["fan"], tuple(step["collectors"]))
                if collectors
                else (step["fan"], step["route"])
                if deviated
                else step.get("fan"),
            )
        )
    before = summarize(baseline)
    if edges:
        # Compare the same fully routed frame against the three hardware schedules.
        # A pre-coordinated layout must never receive a second offset.
        fixed = "coordination" in g
        uniform = ("FIXED" if fixed else "CENTER",) * len(names)
        ref = deepcopy(g)
        if not fixed:
            ref["nodeCages"] = dict.fromkeys(names, "LIGHT")
            ref["seismicClosures"] = dict.fromkeys(names, "XY")
            distribute(ref, dict(zip(names, uniform)))
            reference = solver.calculate(bars, o, ref, reinforce=True)
        else:
            reference = baseline
        before = summarize(reference)
        before.update(
            headMM=ref["breakout"]["head"],
            penetrationMM=ref["breakout"]["penetration"],
            collarCount=sum(b["kind"] == "COLLAR" for b in reference["steel"]["bars"]),
        )
        proposals = dict.fromkeys(
            [
                *assignments,
                *[
                    (
                        tuple(ref["nodeCages"][n] for n in names),
                        tuple(ref["seismicClosures"][n] for n in names),
                        uniform,
                        "DEEP" if direct else h,
                        ("PLUS_ONE" if h == "SEAT" else "PLUS_TWO",) * len(names),
                        (
                            "FOCUS",
                            ("BOX",) * len(names),
                            (h,) * len(names),
                            ({"LIGHT": "ECONOMY", "BALANCED": "COMPACT", "RESERVE": "RESERVE"}[h],)
                            * len(g["piles"])
                            if pathway
                            else (),
                            (),
                            "COMBINED",
                            (),
                            (),
                            (),
                            (),
                            (),
                            (),
                            (),
                            (),
                        )
                        if tuning
                        else ("FOCUS", (h,) * len(names))
                        if collectors
                        else (h, {"FOCUS": "RADIAL", "WIDE": "CW", "SPREAD": "CCW"}[h])
                        if deviated
                        else h
                        if direct
                        else None,
                    )
                    for h in (
                        adaptive.OPTIONS
                        if tuning
                        else collector_stm.PLANS
                        if collectors
                        else direct_stm.FANS
                        if direct
                        else edge.OPTIONS
                    )
                ],
            ]
        )
    elif coordination:
        # Compare like for like against fully modelled hooks, never the ideal loops.
        ref = deepcopy(g)
        ref["nodeCages"] = dict.fromkeys(names, "LIGHT")
        ref["seismicClosures"] = dict.fromkeys(names, "XY")
        ref.pop("coordination", None)
        before = summarize(solver.calculate(bars, o, ref, reinforce=True))
        proposals = dict.fromkeys(
            [
                *assignments,
                *[
                    (("LIGHT",) * len(names), ("XY",) * len(names), (method,) * len(names), None, (), None)
                    for method in hooks.ROUTING
                ],
            ]
        )
    else:
        proposals = dict.fromkeys(
            [
                *assignments,
                *[
                    (
                        (mode,) * len(names),
                        (hooks.STRATEGIES[i % 2],) * len(names) if closures else (),
                        (),
                        None,
                        (),
                        None,
                    )
                    for i, mode in enumerate(cages.MODES)
                ],
            ]
        )
    options = []
    reasons = []
    for proposal in proposals:
        combo, axes, strategies, head, collars, fan = proposal
        trial = deepcopy(g)
        trial["nodeCages"] = dict(zip(names, combo))
        if closures:
            trial["seismicClosures"] = dict(zip(names, axes))
        if strategies:
            distribute(trial, dict(zip(names, strategies)))
        if edges:
            if fixed and strategies != uniform:
                reasons.append("El armado ya está coordinado. Conserva las posiciones de los anclajes.")
                continue
            edge.propose(trial, head, dict(zip(names, collars)))
            if direct:
                if deviated:
                    fan, trial["tieRoute"] = fan
                if tuning:
                    if pathway:
                        trial["pathway"] = list(fan[3])
                        trial["angleGoal"] = fan[5]
                        trial["joint"] = dict(
                            zip(names, fan[6] or [reinforced.joint.DEFAULTS[v] for v in fan[2]], strict=True)
                        )
                        trial["surface"] = dict(
                            zip(
                                names,
                                fan[7] or [reinforced.surface.DEFAULTS[trial["joint"][n]] for n in names],
                                strict=True,
                            )
                        )
                        hardware = reinforced.embedded
                        if fan[8]:
                            trial["embedded"] = dict(zip(names, fan[8], strict=True))
                        else:
                            # Older/small models retain the original path if a
                            # distributed key cannot fit every pocket.
                            limits = [hardware.available(trial["supports"][n]["keys"]) for n in names]
                            trial.pop("embedded", None)
                            if min(limits) >= 2:
                                labels = {v: k for k, v in hardware.LEVELS.items()}
                                trial["embedded"] = {
                                    n: labels[min(limit, hardware.LEVELS[hardware.DEFAULTS[mode]])]
                                    for n, limit, mode in zip(names, limits, fan[2], strict=True)
                                }
                        trial.pop("capFrame", None)
                        trial.pop("pileTie", None)
                        trial.pop("jacketFit", None)
                        trial.pop("contactMesh", None)
                        trial.pop("ribPlan", None)
                        if "embedded" in trial:
                            trial["capFrame"] = dict(
                                zip(
                                    names,
                                    fan[9] or [reinforced.frames.DEFAULTS[v] for v in fan[2]],
                                    strict=True,
                                )
                            )
                            trial["pileTie"] = dict(
                                zip(
                                    names,
                                    fan[10] or [reinforced.lift.DEFAULTS[v] for v in fan[2]],
                                    strict=True,
                                )
                            )
                            trial["jacketFit"] = dict(
                                zip(
                                    names,
                                    fan[11] or [reinforced.lift.fit.DEFAULTS[v] for v in fan[2]],
                                    strict=True,
                                )
                            )
                            trial["contactMesh"] = dict(
                                zip(names, fan[12] or [contact.DEFAULTS[v] for v in fan[2]], strict=True)
                            )
                            trial["ribPlan"] = dict(
                                zip(
                                    names,
                                    fan[13] or [reinforced.lift.ribs.DEFAULTS[v] for v in fan[2]],
                                    strict=True,
                                )
                            )
                        if fan[4]:
                            trial["shaft"] = list(fan[4])
                        else:
                            trial.pop("shaft", None)
                    trial["tuning"] = dict(zip(names, fan[2]))
                    fan = fan[:2]
                if collectors:
                    fan, plans = fan
                    trial["collectors"] = dict(zip(names, plans))
                trial["directFan"] = fan
                direct_stm.size_keys(trial, reference)
        source = "IA" if proposal in assignments else "Local"
        title = cages.MODES[combo[0]] if len(set(combo)) == 1 else "Combinación por apoyo"
        if edges:
            title = edge.OPTIONS[head][0] + " · " + title
        try:
            result = solver.calculate(bars, o, trial, reinforce=True)
            summary = summarize(result)
            stats = cages.stats(result)
            if not stats:
                raise ValueError("Faltan jaulas de apoyo.")
            summary["nodes"] = stats
            if "seismicClosures" in trial:
                route = result["steel"]["route"]
                transfer = result["seismic"]["proof"]["transfer"]
                summary.update(closures=route["closures"], hookRows=route["hookRows"], transferFaces=transfer)
                stats["blocked"] |= bool(
                    route["closures"]["blocked"] or transfer["imbalance"] or transfer["failed"]
                )
                title += " · " + (" / ".join(sorted(set(trial["seismicClosures"].values()))))
            if strategies:
                summary["routing"] = changes(g, trial, route, before["clashes"])
                title = (
                    (
                        {
                            "FIXED": "Herrajes originales",
                            "LANES": "Redistribución",
                            "CENTER": "Pedestales centrados",
                        }[strategies[0]]
                        if len(set(strategies)) == 1
                        else "Coordinación por apoyo"
                    )
                    + " · "
                    + title
                )
            if edges:
                summary["edge"] = edge.summary(result)
                edge.screen(reference, result, stats)
            if direct:
                summary["direct"] = result["direct"]["summary"]
                title += " · " + summary["direct"]["mode"]
                if collectors:
                    title += " · Colectores · " + summary["direct"]["collectors"]["mode"]
                if tuning:
                    title += " · " + summary["direct"]["collectors"]["fitStudy"]["goal"]
                if pathway:
                    title += " · Trayectoria · " + summary["direct"]["collectors"]["pathway"]["mode"]
                if deviated:
                    title += " · " + summary["direct"]["bent"]["mode"]
        except (ValueError, np.linalg.LinAlgError) as exc:
            reasons.append(title + " · " + str(exc)[:180])
            continue
        options.append(
            dict(
                layout=trial,
                nodeStudy=True,
                move=title,
                source=source,
                hardware=False,
                shifted=0,
                displacement=0,
                previewOnly=pathway
                or coordination
                or inspection_only(result, summary)
                or stats["blocked"]
                or summary["failed"] > stats["reference"]
                or bool(result["seismic"]["proof"]["computed"]["excess"])
                or bool(baseline["seismic"]["proof"]["nodes"]["failed"])
                or (baseline["seismic"]["proof"]["geotech"]["peak"] or 0) > 1,
                summary=summary,
                warnings=result["warnings"],
            )
        )
    options.sort(
        key=lambda v: (
            v["previewOnly"],
            v["summary"]["clashes"],
            v["summary"]["failed"],
            reinforced.rank(v["summary"]["direct"]["collectors"]) if pathway else (),
            adaptive.rank(v["summary"]["direct"]["collectors"]) if tuning else (),
            collector_stm.rank(v["summary"]["direct"]["collectors"]) if collectors else (),
            bent.rank(v["summary"]["direct"]["bent"]) if deviated else (),
            direct_stm.rank(v["summary"]["direct"]) if direct else (),
            v["summary"]["edge"]["peak"] if edges else 0,
            v["summary"]["capPeak"] if edges else 0,
            v["summary"]["steelKg"],
        )
    )
    return dict(before=before, options=options, tried=len(proposals), fixed=True, reasons=reasons)


def optimize(
    bars,
    o,
    layout,
    baseline,
    *,
    steps=None,
    hardware=False,
    routes=False,
    fit=False,
    nodes=False,
    closures=False,
    coordination=False,
    edges=False,
    direct=False,
    deviated=False,
    collectors=False,
    tuning=False,
    pathway=False,
    order=None,
):
    """Return only fully recalculated alternatives. Retain the baseline on a tie."""
    if type(pathway) is not bool or (pathway and tuning is not True):
        raise ValueError("La trayectoria requiere el ajuste de colectores.")
    if type(tuning) is not bool or (tuning and collectors is not True):
        raise ValueError("El ajuste requiere un estudio de colectores.")
    if type(collectors) is not bool or (collectors and (direct is not True or deviated)):
        raise ValueError("Requiere transferencia directa sin superponer otros tirantes.")
    if type(deviated) is not bool or (deviated and direct is not True):
        raise ValueError("Los tirantes desviados requieren transferencia directa.")
    if type(direct) is not bool or (direct and edges is not True):
        raise ValueError("La transferencia directa requiere verificar los bordes.")
    if type(edges) is not bool or (edges and coordination is not True):
        raise ValueError("Activa la coordinación antes de rediseñar los bordes.")
    if type(coordination) is not bool or (coordination and closures is not True):
        raise ValueError("La coordinación requiere cierres sísmicos.")
    if type(closures) is not bool or (closures and nodes is not True):
        raise ValueError("Activa primero el diseño de nudos.")
    if type(nodes) is not bool or (nodes and any(v is not False for v in (hardware, routes, fit))):
        raise ValueError("El diseño de nudos no se combina con otros cambios.")
    if nodes:
        return compare_nodes(
            bars,
            o,
            baseline,
            [] if steps is None else steps,
            order,
            closures,
            coordination,
            edges,
            direct,
            deviated,
            collectors,
            tuning,
            pathway,
        )
    if type(fit) is not bool or (fit and (hardware is not False or routes is not False)):
        raise ValueError("No combinar el estudio del encepado con otros cambios.")
    if fit:
        return compare_caps(bars, o, baseline, [] if steps is None else steps)
    supplied = validate_steps([] if steps is None else steps, hardware, routes)
    if type(hardware) is not bool or type(routes) is not bool or (routes and not hardware):
        raise ValueError("Confirma el alcance de la búsqueda")
    if routes:
        return compare_routes(bars, o, layout, baseline, supplied)
    old = summarize(baseline)
    ref = baseline["ref"]
    before = old["pileD"]
    fixed = solver.has_ratings(o)
    plans = [(a["move"], a["diameterPct"], a["shiftPct"], "IA") for a in supplied]
    plans += [
        ("ALIGN", 100, 0, "Local"),
        ("ALIGN", 140, 0, "Local"),
        ("INSET_X", 140, 45, "Local"),
        ("INSET_Y", 140, 50, "Local"),
        ("KEEP", 140, 0, "Local"),
        ("ALIGN", 155, 0, "Local"),
    ]
    queue = [(p, None) for i, p in enumerate(plans) if i >= len(supplied) or "transfer" not in supplied[i]]
    if hardware:
        # Older clients send only pile moves. As before, also pair those
        # moves with local hardware when the user enabled connection design.
        for step, p in zip(supplied, plans):
            if "transfer" in step:
                queue.append((p, step["transfer"]))
            elif o["maxAnchors"] >= 8:
                queue.append(
                    (
                        p,
                        dict(pattern="PERIMETER", count=min(12, int(o["maxAnchors"]) // 2 * 2), goal="EDGE"),
                    )
                )
        # Start from the current pile diameter when the group already has
        # clear routes. Otherwise reuse the wider aligned trial.
        align = ("ALIGN", 140 if old["clashes"] else 100, 0, "Local")
        count = min(12, int(o["maxAnchors"]) // 2 * 2)
        if count >= 8:
            for goal in GOALS:
                queue.append((align, dict(pattern="PERIMETER", count=count, goal=goal)))
            for pattern in ("ROWS_X", "ROWS_Y"):
                queue.append((align, dict(pattern=pattern, count=min(10, count), goal="BALANCED")))
        if not layout.get("pairedPins"):
            queue.extend((align, base) for base in (1, 2))
    pool = []
    seen = [layout]
    rejected = []

    def rank(a):
        return (a["clashes"], a["failed"], a["peak"], a["overload"], a["steelKg"])

    for (move, pct, shift, source), base in queue:
        l = deepcopy(layout)
        diameter = before if fixed or pct == 100 else min(2000, max(before, round(before * pct / 5000) * 50))
        l["pileDiameter"] = diameter
        l["piles"] = move_piles(layout["piles"], ref, before, move, shift)
        try:
            if isinstance(base, dict):
                transfer_candidate(l, baseline, o, base["pattern"], base["count"], base["goal"])
            elif base:
                base_candidate(l, ref, o, base == 2)
            if l in seen:
                continue
            seen.append(l)
            r = solver.calculate(bars, o, l, reinforce=True)
        except (ValueError, np.linalg.LinAlgError) as exc:
            rejected.append(str(exc)[:180])
            continue
        a = summarize(r)
        # Do not solve a clash by omitting reinforcement, exceeding further
        # limits, losing geotechnical checks or introducing uplift.
        if (
            a["incomplete"] > old["incomplete"]
            or a["clashes"] > old["clashes"]
            or a["concretePending"] > old["concretePending"]
            or any(
                v["checks"][check]["ratio"]
                > max(1, baseline["supports"][name]["checks"][check]["ratio"]) + 1e-6
                for name, v in r["supports"].items()
                for check in (
                    "Hormigón · interacción y borde",
                    "Hormigón · cono y extracción",
                    "Pernos · tracción y corte",
                )
            )
            or a["failed"] > old["failed"]
            or a["overload"] > old["overload"] + 1e-6
            or a["peak"] > old["peak"] + 1e-6
            or a["uplift"]
            and not old["uplift"]
            or a["checksPending"] > old["checksPending"]
            or (r["metrics"]["pilePeak"] is None and baseline["metrics"]["pilePeak"] is not None)
            or any("perímetro" not in issue for issue in r["steel"]["issues"])
            or rank(a) >= rank(old)
        ):
            rejected.append("Sin mejora admisible en interferencias y controles")
            continue
        delta = np.linalg.norm(np.subtract(l["piles"], layout["piles"]), axis=1)
        pool.append(
            dict(
                layout=l,
                summary=a,
                hardware=bool(base),
                source=source,
                pattern=DESIGN_LABEL[base["pattern"]] if isinstance(base, dict) else "",
                transfer=base if isinstance(base, dict) else None,
                move=LABEL[move],
                displacement=float(delta.max()),
                shifted=int((delta > 0.01).sum()),
                warnings=r["warnings"],
            )
        )
    pool.sort(key=lambda row: rank(row["summary"]))
    choices = pool[:4]
    if choices:
        # Compare a low-mass option with the same number of outstanding
        # checks and clashes. Never trade a higher failure count for steel.
        best = rank(choices[0]["summary"])[:2]
        lean = min(
            (row for row in pool if rank(row["summary"])[:2] == best),
            key=lambda row: row["summary"]["steelKg"],
        )
        if lean not in choices[:3]:
            if lean in choices:
                choices.remove(lean)
            else:
                choices.pop()
            choices.insert(2, lean)
    if len(choices) == 4 and all(x["hardware"] for x in choices):
        simple = next((x for x in pool if not x["hardware"]), None)
        if simple:
            choices[-1] = simple
    return dict(
        before=old,
        options=choices,
        tried=len(seen) - 1,
        fixed=fixed,
        reasons=list(dict.fromkeys(rejected))[:4],
    )
