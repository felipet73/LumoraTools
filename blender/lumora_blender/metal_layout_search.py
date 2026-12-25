"""Bounded, replayable proposals. AI can choose moves, never capacities or pass/fail."""

from copy import deepcopy
from math import pi
import numpy as np
from . import metal_layout as solver
from .metal_anchor_transfer import RODS

MOVES = ("ALIGN", "INSET_X", "INSET_Y", "SPREAD", "KEEP")
LABEL = dict(ALIGN="Alinear", INSET_X="Acercar X", INSET_Y="Acercar Y", SPREAD="Separar", KEEP="Mantener")


def validate_steps(steps):
    if not isinstance(steps, list) or len(steps) > 4:
        raise ValueError("Plan de búsqueda inválido")
    for step in steps:
        if (
            not isinstance(step, dict)
            or set(step) != {"move", "diameterPct", "shiftPct"}
            or step["move"] not in MOVES
            or type(step["diameterPct"]) is not int
            or not 100 <= step["diameterPct"] <= 175
            or type(step["shiftPct"]) is not int
            or not 0 <= step["shiftPct"] <= 50
            or (step["move"] in ("ALIGN","KEEP") and step["shiftPct"] != 0)
        ):
            raise ValueError("La IA propuso un cambio fuera de los límites")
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
    if not rod or o["maxAnchors"] < 8:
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
        "pileD": r["pileD"],
        "uplift": r["metrics"]["uplift"],
        "checksPending": sum(v["ratio"] > 1 for v in steel["controls"] if v["owner"] == "Encepado"),
        "overload": sum(max(0, v["ratio"] - 1) for v in steel["controls"]),
        "issues": len(r["warnings"]),
        "anchors": r["metrics"]["anchors"],
        "mats": [[m["count"], m["db"]] for m in steel["mats"]],
        "moved": steel["route"]["moved"],
        "critical": steel["controls"][0]["name"],
    }


def optimize(bars, o, layout, baseline, *, steps=None, hardware=False):
    """Return only fully recalculated alternatives. Retain the baseline on a tie."""
    supplied = validate_steps([] if steps is None else steps)
    if type(hardware) is not bool:
        raise ValueError("Confirma el alcance de la búsqueda")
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
    queue = [(p, 0) for p in plans]
    if hardware:
        queue += [
            (p, b)
            for p in [*plans[: len(supplied)], ("ALIGN", 140, 0, "Local"), ("ALIGN", 155, 0, "Local")]
            for b in (1, 2)
        ]
    pool = []
    seen = [layout]
    rejected = []

    def rank(a):
        return (a["clashes"], a["failed"], a["peak"], a["overload"], a["kg"])

    for (move, pct, shift, source), base in queue:
        l = deepcopy(layout)
        diameter = before if fixed or pct == 100 else min(2000, max(before, round(before * pct / 5000) * 50))
        l["pileDiameter"] = diameter
        l["piles"] = move_piles(layout["piles"], ref, before, move, shift)
        try:
            if base:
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
                move=LABEL[move],
                displacement=float(delta.max()),
                shifted=int((delta > 0.01).sum()),
                warnings=r["warnings"],
            )
        )
    pool.sort(key=lambda row: rank(row["summary"]))
    choices = pool[:4]
    if len(choices)==4 and all(x["hardware"] for x in choices):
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
