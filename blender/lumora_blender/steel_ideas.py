"""Bounded engineering hypotheses. The provider never supplies geometry or calculated results."""

from copy import deepcopy
from math import isfinite, prod

from . import frame_geometry as geo, reinforcement as steel, steel_checks as checks, steel_resize as resize
from .steel_detail import count

LABELS = {
    "steel": "Refuerzo",
    "section": "Sección",
    "depth": "Peralte de vigas",
    "width": "Ancho de vigas",
    "ties": "Paso de estribos",
}


def title(choice):
    if choice["strategy"] == "layout":
        from .steel_topology import LABEL

        v = choice["layout"]
        return f"{LABEL[v['kind']]} {v['axis']} × {v['count']}"
    if choice["strategy"] == "mix":
        return f"Ronda {choice['round']} · {len(choice['actions'])} piezas"
    label = LABELS[choice["strategy"]]
    if choice["mm"]:
        label += f" +{choice['mm']} mm"
    if choice["boost"]:
        label += " · moderado" if choice["boost"] == 1 else " · alto"
    return label


def rebuild(model, cages, plan=None):
    """Recompute all actions, self-weight, stiffness and checks on independent data."""
    data = deepcopy(plan["data"] if plan else model["input"])
    solved = resize.solve(data, model["format"])
    recipes = plan["recipes"] if plan else {}
    rebuilt = {}
    for p in solved["parts"]:
        n = p["name"]
        if n in cages:
            rebuilt[n] = steel.layout(p, recipes.get(n, cages[n]["options"]))
        elif plan and n in plan.get("additions", ()) and p["kind"] in (geo.COLUMN, geo.BEAM):
            rebuilt[n] = steel.layout(p, recipes[n])
    if rebuilt.keys() != cages.keys() | (recipes.keys() & set(plan.get("additions", ()) if plan else ())):
        raise ValueError("Cambió el inventario del pórtico.")
    return solved, rebuilt, checks.audit(solved, rebuilt)


def quantities(model, cages):
    return dict(
        concrete=round(sum(p.get("volume", prod(p["size"])) for p in model["parts"]), 4),
        steel=round(sum(row[-1] for c in cages.values() for row in steel.schedule(c)), 2),
    )


def issue_type(item):
    for keyword, label in (
        ("biaxial", "biaxial"),
        ("M columna", "moment"),
        ("V columna", "shear"),
        ("cortante", "shear"),
        ("jerarquía", "hierarchy"),
        ("deriva", "drift"),
        ("anclaje", "anchorage"),
        ("ldh", "anchorage"),
        ("traslape", "anchorage"),
    ):
        if keyword.casefold() in item.casefold():
            return label
    return "detail"


def scope(model, cages, report, selection, locked, fixed, neighbours, max_growth):
    if (
        not model.get("result", {}).get("seismic")
        or report["summary"]["unstable"]
        or any(p["name"] not in cages for p in model["parts"] if p["kind"] in (geo.COLUMN, geo.BEAM))
    ):
        raise ValueError("STEEL_BLOCKED")
    issues = resize.problems(model, report)
    allowed = (set(cages) if selection is None else set(cages) & selection) - locked.keys()
    allowed -= {n for n, c in cages.items() if c.get("wall")}
    targets = issues.keys() & allowed
    if not targets:
        raise ValueError("STEEL_EMPTY")
    bars = {n for n in targets if not cages[n].get("grids")}
    columns = {n for n in bars if cages[n]["kind"] == "Columna"}
    connected = set()
    if neighbours:
        for group, joint in resize.groups(targets, issues, report, allowed, True):
            if joint:
                connected.update(group - columns - fixed.keys())
    strategies = ["steel"]
    if bars:
        strategies.append("ties")
    if max_growth >= 10:
        if bars - fixed.keys():
            strategies.append("section")
        if connected:
            strategies.extend(["depth", "width"])

    def bounds(numbers):
        v = [round(x) for x in numbers]
        return [min(v), max(v)] if v else [0, 0]

    stats = report["summary"]
    brief = dict(
        columns=len(columns),
        beams=len(bars - columns),
        mats=len(targets - bars),
        connectedBeams=len(connected),
        errors=stats["outside"],
        pending=stats["pending"],
        maxBiaxial=stats["maxBiaxial"],
        maxQi=stats["maxQi"],
        widthMm=bounds(cages[n]["width"] for n in bars),
        depthMm=bounds(cages[n]["depth"] for n in bars),
        pitchMm=bounds(cages[n]["options"]["pitch"] for n in bars),
        maxGrowth=max_growth,
        strategies=strategies,
        critical=sorted({issue_type(r["item"]) for n in targets for r in issues[n]}),
    )
    return dict(
        brief=brief,
        targets=targets,
        connected=connected,
        bars=bars,
        allowed=allowed,
        locked=locked,
        fixed=fixed,
    )


def validate(proposals, brief):
    seen = set()
    if not isinstance(proposals, list) or not 2 <= len(proposals) <= 3:
        raise ValueError("STEEL_INVALID")
    for choice in proposals:
        if not isinstance(choice, dict) or choice.keys() != {"strategy", "mm", "boost", "reason"}:
            raise ValueError("STEEL_INVALID")
        strategy, mm, boost, reason = (choice[k] for k in ("strategy", "mm", "boost", "reason"))
        if (
            strategy not in brief["strategies"]
            or type(mm) != int
            or type(boost) != int
            or not 0 <= mm <= brief["maxGrowth"]
            or mm % 10
            or not 0 <= boost <= 2
            or not isinstance(reason, str)
            or not reason.strip()
            or len(reason) > 240
            or any(not ch.isprintable() or ch in "<>" for ch in reason)
            or (strategy, mm, boost) in seen
        ):
            raise ValueError("STEEL_INVALID")
        if strategy in ("steel", "ties"):
            if mm or not boost:
                raise ValueError("STEEL_INVALID")
        elif not mm or (strategy != "section" and boost):
            raise ValueError("STEEL_INVALID")
        seen.add((strategy, mm, boost))
    return deepcopy(proposals)


def local(brief):
    choices = []
    for strategy, mm, boost in (
        ("depth", 20, 0),
        ("width", 20, 0),
        ("section", 10, 1),
        ("steel", 0, 1),
        ("ties", 0, 2),
        ("steel", 0, 2),
    ):
        if strategy in brief["strategies"]:
            choices.append(
                dict(
                    strategy=strategy,
                    mm=min(mm, brief["maxGrowth"] // 10 * 10),
                    boost=boost,
                    reason="Alternativa local para contrastar con el estado de partida.",
                )
            )
    return validate(choices[:3], brief)


def deepen(model, cages, scope, mm):
    """Move only the beam soffit. Recenter physical column splices where a clear span shrinks."""
    data = deepcopy(model["input"])
    for p in data["parts"]:
        if p["name"] in scope["connected"]:
            p["lo"][2] = round(p["lo"][2] - mm / 1000, 5)
    updated = resize.solve(data, model["format"])
    return updated, splice_recipes(model, cages, scope["allowed"], {n: mm for n in scope["connected"]})


def splice_recipes(model, cages, allowed, depths):
    beams = [p for p in model["parts"] if p["name"] in depths]
    recipes = {}
    for p in model["parts"]:
        n = p["name"]
        if p["kind"] != geo.COLUMN or n not in allowed:
            continue
        o = cages[n]["options"]
        if not (o["lap"] and o["physical"]):
            continue
        spans = sorted(
            {
                round((q["lo"][2] - p["lo"][2]) * 1000)
                for q in model["parts"]
                if q["kind"] == geo.BEAM and checks.contact(p, q)
            }
        )
        changed = {}
        for q in beams:
            if checks.contact(p, q):
                z = round((q["lo"][2] - p["lo"][2]) * 1000)
                changed[z] = max(changed.get(z, 0), depths[q["name"]])
        opts = o.copy()
        for key in ("lap_at", "lap_next"):
            top = next((z for z in spans if z >= o[key] + o["lap"]), None)
            if o[key] and top in changed:
                opts[key] -= changed[top] // 2
        recipes[n] = opts
    return recipes


def evaluate(model, cages, base, scope, choice):
    """Evaluate one choice from the same baseline as all siblings, including steel-only edits."""
    kind, mm, boost = choice["strategy"], choice["mm"], choice["boost"]
    targets = scope["targets"]
    if kind in ("section", "steel", "width"):
        if kind == "section":
            targets = scope["bars"] - scope["fixed"].keys()
        if kind == "width":
            targets = scope["connected"]
        data = resize.geometry(model, targets, mm, kind == "width") if mm else deepcopy(model["input"])
        solved = resize.solve(data, model["format"])
        solved, new, report = resize.trial(
            model,
            cages,
            targets,
            mm,
            (1, 1.5, 2.8)[boost],
            boost,
            solved,
            kind == "width",
            dense_mesh=kind == "steel" and boost == 2,
        )
    else:
        if kind == "depth":
            solved, recipes = deepen(model, cages, scope, mm)
        else:
            solved = resize.solve(deepcopy(model["input"]), model["format"])
            recipes = {}
            for n in scope["bars"]:
                opts = cages[n]["options"].copy()
                for key in ("start_pitch", "end_pitch", "pitch"):
                    if opts[key] > 50:
                        opts[key] = max(50, opts[key] - 10 * boost)
                recipes[n] = opts
        resize.check_topology(model, solved)
        new = {
            p["name"]: steel.layout(p, recipes.get(p["name"], cages[p["name"]]["options"]))
            for p in solved["parts"]
            if p["name"] in cages
        }
        if sum(count(c) for c in new.values()) > 30000:
            raise ValueError("Más de 30 000 barras")
        report = checks.audit(solved, new)
    for a, b in zip(model["input"]["parts"], solved["input"]["parts"]):
        if a != b and a["name"] in scope["fixed"]:
            raise ValueError(scope["fixed"][a["name"]])
    changed = sorted(n for n in new if new[n] != cages[n])
    if set(changed) & scope["locked"].keys():
        raise ValueError("Se modificaría una pieza vinculada o compartida.")
    reason = resize.rejection(base, report) if changed else "Sin cambios físicos viables."
    if not all(isfinite(v) for v in report["summary"].values() if isinstance(v, float)):
        raise ValueError("Resultado numérico fuera de dominio.")
    return solved, new, report, changed, reason
