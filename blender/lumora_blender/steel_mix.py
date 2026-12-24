"""Bounded per-host optimization. All dimensions, loads, checks and costs are computed locally."""

from copy import deepcopy
from math import isfinite

import numpy as np

from . import frame_geometry as geo, steel_ideas as ideas, steel_resize as resize, reinforcement as steel

WEIGHTS = {"balanced": 0.5, "steel": 0.8, "concrete": 0.2}
PRIORITIES = {"balanced": "Equilibrada", "steel": "Priorizar acero", "concrete": "Priorizar hormigón"}
MAX_ROWS = 24
MAX_ROUNDS = 8


def action(code):
    for kind in ideas.LABELS:
        if code.startswith(kind):
            value = int(code[len(kind) :])
            return (
                dict(strategy=kind, mm=0, boost=value)
                if kind in ("steel", "ties")
                else dict(strategy=kind, mm=value, boost=0)
            )
    raise ValueError("STEEL_INVALID")


def catalog(base, scope, spent, offset=0):
    """Slots are local to this run. Never include host names, coordinates, or free text in the packet."""
    model, cages, report = base
    problems = resize.problems(model, report)
    ids = {name: i for i, name in enumerate(sorted(cages), 1)}
    rows = []
    for name in sorted(scope["targets"] | scope["connected"]):
        grid = name not in scope["bars"] and name not in scope["connected"]
        c = cages[name]
        kind = "mat" if grid else "column" if c["kind"] == "Columna" else "beam"
        available = []
        if name in scope["targets"]:
            available += ["steel1", "steel2"]
            if not grid:
                available += ["ties1", "ties2"]
        remaining = scope["brief"]["maxGrowth"] - spent.get(name, 0)
        if name not in scope["fixed"] and not grid:
            for step in range(10, remaining + 1, 10):
                if name in scope["targets"]:
                    available.append(f"section{step}")
                if name in scope["connected"]:
                    available.extend([f"width{step}", f"depth{step}"])
        if not available:
            continue
        issues = sorted({ideas.issue_type(x["item"]) for x in problems.get(name, [])})
        peak = max(
            (e["ratio"] for e in report["biaxial"] if e["host"] == name and e["ratio"] is not None),
            default=None,
        )
        rows.append((name, dict(slot=ids[name], kind=kind, issues=issues, peak=peak, available=available)))
    if not rows:
        raise ValueError("STEEL_EMPTY")
    # Rotate large scopes, interleaving deficient hosts and connected beams.
    rows.sort(key=lambda r: (not r[1]["issues"], -(r[1]["peak"] or 0)))
    targets = [r for r in rows if r[1]["issues"]]
    neighbours = [r for r in rows if not r[1]["issues"]]
    interleaved = []
    for i in range(max(len(targets), len(neighbours))):
        interleaved.extend(targets[i : i + 1] + neighbours[i : i + 1])
    start = offset % len(rows)
    selected = (interleaved[start:] + interleaved[:start])[:MAX_ROWS]
    links = {n: set() for n, _ in selected}
    for joint in report["joints"]:
        column = joint["host"]
        if column not in links:
            continue
        for beam in joint["beams"]:
            if beam in links:
                links[column].add(ids[beam])
                links[beam].add(ids[column])
    for name, row in selected:
        cage = cages[name]
        row["connectedTo"] = sorted(links[name])
        row["sectionMm"] = None if cage.get("grids") else [round(cage["width"]), round(cage["depth"])]
    return selected


def validate(proposals, rows):
    invalid = ValueError("STEEL_INVALID")
    if not isinstance(proposals, list) or not 2 <= len(proposals) <= 3:
        raise invalid
    mapping = {row["slot"]: (n, row["available"]) for n, row in rows}
    seen = set()
    result = []
    for p in proposals:
        if not isinstance(p, dict) or set(p) != {"moves", "reason"}:
            raise invalid
        reason = p["reason"]
        if (
            not isinstance(reason, str)
            or not reason.strip()
            or len(reason) > 240
            or any(not c.isprintable() or c in "<>" for c in reason)
        ):
            raise invalid
        moves = p["moves"]
        if not isinstance(moves, list) or not 1 <= len(moves) <= MAX_ROWS:
            raise invalid
        codes = {}
        for m in moves:
            if not isinstance(m, dict) or set(m) != {"slots", "option"}:
                raise invalid
            if not isinstance(m["slots"], list) or not 1 <= len(m["slots"]) <= MAX_ROWS:
                raise invalid
            for slot in m["slots"]:
                if type(slot) != int or slot not in mapping:
                    raise invalid
                name, allowed = mapping[slot]
                if name in codes or m["option"] not in allowed:
                    raise invalid
                codes[name] = m["option"]
        key = tuple(sorted(codes.items()))
        if key in seen:
            raise invalid
        seen.add(key)
        result.append((codes, reason))
    return result


def combine(base, scope, codes):
    """Build one compatible frame, then check all members together. Never merge separate analysis results."""
    model, cages, report = base
    actions = {n: action(code) for n, code in codes.items()}
    dimensions = {}
    boosts = {}
    for name, a in actions.items():
        kind, mm = a["strategy"], a["mm"]
        if mm:
            dimensions[name] = (0 if kind == "depth" else mm, 0 if kind == "width" else mm)
        if kind in ("steel", "section"):
            boosts[name] = a["boost"]
    data = (
        resize.geometry(model, dimensions, 0, dimensions=dimensions)
        if dimensions
        else deepcopy(model["input"])
    )
    solved = resize.solve(data, model["format"])
    resize.check_topology(model, solved)
    depths = {n: d for n, (_, d) in dimensions.items() if d and cages[n]["kind"] != "Columna"}
    recipes = ideas.splice_recipes(model, cages, scope["allowed"], depths) if depths else {}
    for n, a in actions.items():
        if a["strategy"] == "ties":
            o = recipes.setdefault(n, dict(cages[n]["options"]))
            for key in ("start_pitch", "end_pitch", "pitch"):
                if o[key] > 50:
                    o[key] = max(50, o[key] - 10 * a["boost"])
    # Regenerate even the unselected beams that followed a previously flush column face.
    initial = {}
    for p, q in zip(model["parts"], solved["parts"], strict=True):
        n = p["name"]
        if n != q["name"]:
            raise ValueError("Cambio de inventario")
        if n not in cages:
            continue
        moved = (p["lo"], p["hi"]) != (q["lo"], q["hi"])
        if moved and n in scope["fixed"]:
            raise ValueError(scope["fixed"][n])
        o = recipes.get(n, cages[n]["options"]).copy()
        if moved and q["kind"] == geo.BEAM and n not in boosts:
            k = q["axis"]
            for side, label in (("lo", "anchor_start"), ("hi", "anchor_end")):
                shift = abs(q[side][k] - p[side][k])
                if o[label] and shift:
                    o[label] = min(1500, o[label] + round(2000 * shift))
        # Section candidates choose a viable layout on the new dimensions below.
        initial[n] = cages[n] if n in boosts and n not in recipes else steel.layout(q, o)
    solved, new, audit = resize.trial(model, initial, set(boosts), 0, 1, 0, solved, boosts=boosts)
    changed = sorted(n for n in new if new[n] != cages[n])
    if set(changed) & scope["locked"].keys():
        raise ValueError("Pieza vinculada o compartida")
    if not all(isfinite(v) for v in audit["summary"].values() if isinstance(v, float)):
        raise ValueError("Resultado numérico fuera de dominio")
    return (
        (solved, new, audit),
        changed,
        resize.rejection(report, audit) if changed else "Sin cambios físicos.",
    )


def rank(report, totals, initial, priority):
    """Safety is lexicographic. Never offset a failure with material savings."""
    w = WEIGHTS[priority]
    cost = w * totals["steel"] / initial["steel"] + (1 - w) * totals["concrete"] / initial["concrete"]
    s = report["summary"]
    return (s["outside"], s["pending"], round(resize.excess(report), 6), cost)


def lighter(codes):
    """One smaller commercial step. No reductions below the starting model."""
    result = {}
    for n, v in codes.items():
        a = action(v)
        if a["mm"] > 10:
            result[n] = a["strategy"] + str(a["mm"] - 10)
        elif a["boost"] == 2:
            result[n] = a["strategy"] + "1"
        else:
            result[n] = v
    return result


def start(base, scope, selection, neighbours, priority, rounds):
    if (
        type(rounds) != int
        or not 1 <= rounds <= MAX_ROUNDS
        or not isinstance(priority, str)
        or priority not in WEIGHTS
    ):
        raise ValueError("STEEL_INVALID")
    amounts = ideas.quantities(*base[:2])
    if min(amounts.values()) <= 0:
        raise ValueError("STEEL_BLOCKED")
    return dict(
        base=base,
        scope=scope,
        selection=selection,
        neighbours=neighbours,
        rows=catalog(base, scope, {}),
        initial=amounts,
        amounts=amounts,
        spent={},
        priority=priority,
        limit=rounds,
        stall=0,
        feedback=[],
        history=[],
        stop="",
    )


def packet(run):
    if run["stop"]:
        raise ValueError("STEEL_STALE")
    return dict(
        brief=run["scope"]["brief"],
        optimization=dict(
            round=len(run["history"]) + 1,
            limit=run["limit"],
            priority=run["priority"],
            members=[row for _, row in run["rows"]],
            amounts=run["amounts"],
            initial=run["initial"],
            previous=run["feedback"],
        ),
    )


def trial(run, codes, reason, local=False):
    case = dict(codes=codes, reason=reason, local=local)
    try:
        result, changed, block = combine(run["base"], run["scope"], codes)
        amounts = ideas.quantities(*result[:2])
        score = rank(result[2], amounts, run["initial"], run["priority"])
        if not all(isfinite(x) for x in score):
            raise ValueError("Valores fuera de dominio.")
        return dict(case, result=result, hosts=changed, block=block, amounts=amounts, rank=score)
    except (ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
        return dict(case, block=str(exc) or "Trazado inviable.")


def feedback(run, case, accepted):
    # Reasons and check details can include BIM names. Return only a finite reason code.
    block = case["block"]
    state = "accepted" if accepted else "alternative"
    if block:
        state = "invalid" if "rank" not in case else "blocked"
        if block.startswith("fallaría"):
            state = "newFailure"
        if "flexocompresión" in block:
            state = "biaxial"
        if block.startswith(("sin reducción", "Sin cambios")):
            state = "noGain"
    metrics = None
    if "rank" in case:
        stats = case["result"][2]["summary"]
        metrics = dict(
            errors=stats["outside"],
            pending=stats["pending"],
            peak=stats["maxBiaxial"],
            excess=case["rank"][2],
            amounts=case["amounts"],
        )
    moves = [
        dict(slot=row["slot"], option=case["codes"][name])
        for name, row in run["rows"]
        if name in case["codes"]
    ]
    return dict(state=state, moves=moves, metrics=metrics)


def advance(run, proposals):
    """One provider turn. Return a new run, so a stale bridge call cannot partially advance it."""
    if run["stop"]:
        raise ValueError("STEEL_STALE")
    options = validate(proposals, run["rows"])
    trials = [trial(run, codes, reason) for codes, reason in options]

    def best():
        return min(
            (i for i, c in enumerate(trials) if not c["block"]),
            key=lambda i: trials[i]["rank"],
            default=None,
        )

    # Bound the total to six solves per round. Try lower increments
    # even after a pass, since the cheapest feasible combination can differ.
    def try_lean(lean):
        if lean and len(trials) < 6 and not any(lean == v["codes"] for v in trials):
            trials.append(trial(run, lean, "Ajuste local para reducir el consumo.", True))

    for codes, _ in options:
        try_lean(lighter(codes))
    best_index = best()
    if best_index is not None and trials[best_index]["rank"][0] == 0:
        codes = trials[best_index]["codes"]
        minimum = {
            n: action(code)["strategy"] + ("10" if action(code)["mm"] else "1") for n, code in codes.items()
        }
        try_lean(minimum)
        # Can a change be omitted altogether without trading away a passed check?
        for name in sorted(codes):
            if len(trials) >= 6:
                break
            lean = trials[best()]["codes"].copy()
            lean.pop(name, None)
            try_lean(lean)
    winner = best()
    previous = [feedback(run, c, i == winner) for i, c in enumerate(trials)]
    record = dict(
        index=len(run["history"]) + 1,
        winner=winner,
        cases=[
            dict(
                actions=c["codes"],
                hosts=c.get("hosts", []),
                reason=c["reason"],
                local=c["local"],
                block=c["block"],
                metrics=previous[i]["metrics"],
            )
            for i, c in enumerate(trials)
        ],
    )
    new = dict(run, history=run["history"] + [record], feedback=previous, spent=run["spent"].copy())
    if winner is None:
        new["stall"] += 1
    else:
        chosen = trials[winner]
        new.update(base=chosen["result"], amounts=chosen["amounts"], stall=0)
        for n, code in chosen["codes"].items():
            new["spent"][n] = new["spent"].get(n, 0) + action(code)["mm"]
    if not new["base"][2]["summary"]["outside"]:
        new["stop"] = "Sin excesos en los controles calculados. Revisar los controles manuales."
    elif record["index"] >= run["limit"]:
        new["stop"] = "Límite de rondas alcanzado."
    elif new["stall"] >= 2 and len(run["scope"]["targets"] | run["scope"]["connected"]) <= MAX_ROWS:
        new["stop"] = "Dos rondas sin mejora admisible. Revisar el sistema resistente."
    else:
        try:
            scope = run["scope"]
            new["scope"] = ideas.scope(
                *new["base"],
                run["selection"],
                scope["locked"],
                scope["fixed"],
                run["neighbours"],
                scope["brief"]["maxGrowth"],
            )
            new["rows"] = catalog(
                new["base"],
                new["scope"],
                new["spent"],
                record["index"] * MAX_ROWS
                if len(new["scope"]["targets"] | new["scope"]["connected"]) > MAX_ROWS
                else 0,
            )
        except ValueError as exc:
            if str(exc) != "STEEL_EMPTY":
                raise
            new["stop"] = "Quedan controles fuera del alcance editable."
    return new, trials, winner
