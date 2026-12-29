"""Bounded vertical alignment search over Civil sections. Units: m, bank m³, crew h and USD."""

from itertools import product
from math import isfinite
from . import mass_haul as mass, road_geometry as road


def check(value, message="Revisa los parámetros de rasante."):
    if not value:
        raise ValueError(message)


def centre(section):
    for a, b in zip(section["top"], section["top"][1:]):
        if a[0] <= 0 <= b[0] and a[0] < b[0]:
            return road.lerp(a, b, -a[0] / (b[0] - a[0]))[3]
    raise ValueError("Falta la cota Top en el eje de una sección.")


def shifted(s, dz):
    def path(key):
        return [[o, x, y, z + dz] for o, x, y, z in s[key]]

    return dict(s, top=path("top"), datum=path("datum"))


def validate(config, n):
    g = config["grade"]
    check(isinstance(g, dict) and isinstance(config["links"], list) and len(config["links"]) <= 100)
    check(2 <= n <= 100, "Elige una región continua de 2 a 100 tramos.")
    for key, upper in (
        ("step", 5),
        ("limit", 5),
        ("slope", 100),
        ("change", 200),
        ("place", 1e6),
        ("haul", 1e7),
        ("hours", 1e6),
    ):
        check(mass.number(g[key], upper) >= 0.001)
    check(
        g["step"] >= 0.01 and 1 <= g["limit"] / g["step"] <= 10.00001,
        "Usa entre 1 y 10 pasos por sentido, de al menos 0,01 m.",
    )
    for key in ("digUSD", "placeUSD", "haulUSD"):
        mass.number(g[key])
    check(isinstance(g["locked"], list) and all(type(i) is int and 0 < i < n for i in g["locked"]))
    check(isinstance(g["soils"], list) and len(g["soils"]) == n)
    for s in g["soils"]:
        check(
            isinstance(s, dict)
            and isinstance(s["name"], str)
            and s["name"].strip()
            and s["name"].isprintable()
            and len(s["name"]) <= 60,
            "Identifica cada tipo de suelo.",
        )
        check(mass.number(s["dig"], 1e6) >= 0.001, "Revisa el rendimiento de excavación por suelo.")
        mass.number(s["reuse"], 100)
    if "nevi" in g:
        from . import road_nevi

        road_nevi.validate(g)
    window = g.get("window")
    if window is not None:
        check(
            isinstance(window, dict)
            and all(
                isinstance(window[k], str) and 0 < len(window[k]) <= 250
                for k in ("id", "task", "start", "finish", "name")
            )
            and type(window["version"]) is int
            and window["version"] > 0
            and g["hours"] <= mass.number(window["hours"], 1e6),
            "Las horas superan la ventana de Planificación.",
        )


def evaluate(rows, config, urgency=0):
    """Reserve disposal for unsuitable soil before balancing the interchangeable bank volume."""
    g = config["grade"]
    haul_rate = (g["haulUSD"] + urgency) / g["haul"]
    links = [dict(l, rate=l["rate"] + haul_rate) for l in config["links"]]
    factor = 1 + config["swell"] / 100
    # The unmodified configuration is validated by the same solver before the search.
    available, removed, waste = [], [], []
    missing = 0
    for i, (row, soil) in enumerate(zip(rows, g["soils"])):
        cut = round(row["cut"] * mass.SCALE)
        deep = min(cut, round(row.get("deep", 0) * mass.SCALE))
        reject = round((cut - deep) * (1 - soil["reuse"] / 100) + deep * (1 - soil.get("deepReuse", 0) / 100))
        available.append(dict(row, cut=(cut - reject) / mass.SCALE))
        removed.append(reject / mass.SCALE)
        exits = sorted(
            (l for l in links if l["kind"] == "dump" and l["at"] == i),
            key=lambda l: l["fee"] + l["km"] * factor * l["rate"],
        )
        for link in exits:
            capacity = round(link["capacity"] * mass.SCALE)
            sent = min(capacity, reject)
            if not sent:
                continue
            reject -= sent
            link["capacity"] = (capacity - sent) / mass.SCALE
            bank = sent / mass.SCALE
            haul = bank * factor * link["km"]
            waste.append(
                dict(
                    kind="dump",
                    name=link["name"],
                    source=i,
                    target=len(rows),
                    owner=i,
                    bank=bank,
                    haul=haul,
                    km=link["km"],
                    rate=link["rate"],
                    fee=link["fee"],
                    rejected=True,
                    cost=haul * link["rate"] + bank * link["fee"],
                )
            )
        missing += reject
        available[-1]["noDump"] = reject / mass.SCALE
    effective = dict(config, links=links, rate=config["rate"] + haul_rate)
    result = mass.solve(available, effective)
    result["config"] = config
    result["dump"] += sum(m["bank"] for m in waste)
    result["haul"] += sum(m["haul"] for m in waste)
    result["moves"].extend(waste)
    haul = [0.0] * len(rows)
    for m in result["moves"]:
        haul[m["owner"]] += m["haul"]
        p = result["parts"][m["owner"]]
        if m.get("rejected"):
            p["cost"] += m["cost"]
        # The time weight ranks routes only. Report the actual invoice rates.
        if urgency:
            adjustment = urgency / g["haul"]
            m["rate"] -= adjustment
            m["cost"] -= m["haul"] * adjustment
            p["cost"] -= m["haul"] * adjustment
    total_hours = balance = 0
    for i, (p, row, soil) in enumerate(zip(result["parts"], rows, g["soils"])):
        deep = min(row["cut"], row.get("deep", 0))
        digging = (row["cut"] - deep) / soil["dig"] + deep / soil.get("deepDig", 1)
        if "deep" in row:
            p.update(
                {key: row[key] for key in ("deep", "depth", "fillHeight", "reach", "sideCut", "sideFill")}
            )
        placing = p["fill"] / g["place"]
        moving = haul[i] / g["haul"]
        hours = digging + placing + moving
        total_hours += hours
        machine = digging * g["digUSD"] + placing * g["placeUSD"] + moving * g["haulUSD"]
        # Truck cost was already included when choosing routes.
        p["cost"] += (
            (row["cut"] - p["cut"]) * config["cutRate"] + digging * g["digUSD"] + placing * g["placeUSD"]
        )
        balance += removed[i]
        p.update(
            soil=soil["name"],
            noDump=available[i]["noDump"],
            usable=p["cut"],
            rejected=removed[i],
            cut=row["cut"],
            hours=hours,
            machine=machine,
            balance=p["balance"] + balance,
        )
    shortage = sum(abs(p["pending"]) for p in result["parts"])
    pending = missing / mass.SCALE
    result.update(
        cost=sum(p["cost"] for p in result["parts"]),
        hours=total_hours,
        rejected=sum(removed),
        noDump=pending,
        unbalanced=shortage,
    )
    return result


def assess(rows, sections, offsets, config, z0, nevi=None):
    g = config["grade"]
    result = evaluate(rows, config)
    if result["complete"] and not result["noDump"] and result["hours"] > g["hours"] and result["haul"]:

        def rank(plan):
            return (max(0, plan["hours"] - g["hours"]), plan["cost"])

        for urgency in (50, 500, 5000):
            other = evaluate(rows, config, urgency)
            if other["complete"] and not other["noDump"] and rank(other) < rank(result):
                result = other
            if result["hours"] <= g["hours"]:
                break
    if nevi and "project" in nevi:
        from . import road_project

        road_project.price(result, nevi["project"], g["nevi"]["roll"]["alignment"]["project"]["contingency"])
    profile = []
    slopes = []
    for s, dz in zip(sections, offsets):
        z = centre(s) + z0
        if profile:
            prev = profile[-1]
            slopes.append(100 * (z + dz - prev["z"]) / (s["pk"] - prev["pk"]))
        profile.append(dict(pk=s["pk"], base=z, z=z + dz, dz=dz))
    peak = max(map(abs, slopes))
    change = max(abs(a - b) for a, b in zip(slopes, slopes[1:]))
    excess = max(0, peak - g["slope"] - 1e-7) + max(0, change - g["change"] - 1e-7)
    delay = max(0, result["hours"] - g["hours"] - 1e-8)
    incomplete = result["unbalanced"] + result["noDump"]
    complete = result["complete"] and incomplete == 0 and not delay and not excess
    grade = dict(
        profile=profile,
        slope=peak,
        change=change,
        excess=excess,
        delay=delay,
        hours=result["hours"],
        rejected=result["rejected"],
        noDump=result["noDump"],
    )
    result.update(complete=complete, grade=grade)
    faults = 0
    if nevi:
        grade["nevi"] = nevi
        faults = len(set(nevi["issues"]))
        if faults:
            result["complete"] = False
    sight = (nevi or {}).get("sight", {})
    # Prefer a rebuilt candidate over a diagnostic with no usable geometry.
    unavailable = int("sight" in g.get("nevi", {}) and not sight)
    unavailable += int("roll" in g.get("nevi", {}) and not (nevi or {}).get("roll"))
    project = (nevi or {}).get("project", {})
    score = (
        unavailable,
        int(not result["complete"]),
        faults,
        sight.get("blocked", 0) + sight.get("missing", 0),
        excess,
        incomplete,
        delay,
        int(project.get("uncovered", 0) > 0.01),
        round(result["cost"], 7),
        sum(map(abs, offsets)),
    )
    return score, result


def optimise(sections, tin, config, z0, intervals, obstacles=None, *, _layout=None, context=None):
    region = config["region"]
    rows = [r for r in intervals if r["region"] == region]
    n = len(rows)
    validate(config, n)
    # Reject incomplete coverage, gaps, invalid inputs or overlapping regions.
    mass.solve(rows, config)
    src = sections[rows[0]["index"] : rows[-1]["index"] + 2]
    check(tin and len(src) == n + 1 and all(s["region"] == region for s in src))
    g = config["grade"]
    criteria = g.get("nevi", {})
    if _layout is None and "alignment" in criteria.get("roll", {}):
        from . import road_axis

        project = criteria["roll"]["alignment"].get("project")
        if project is not None:
            from . import road_project

            check(context is not None, "Falta el marco del DWG o las redes.")
            context = road_project.prepare(project, context)

        def solve(layout):
            return optimise(sections, tin, config, z0, intervals, obstacles, _layout=layout, context=context)

        result = road_axis.search(solve, src, criteria)
        if project and "network" in project.get("works", {}):
            from .road_storm import simulate

            simulate(result["grade"]["nevi"], project, context, criteria)
        return result
    count = int(g["limit"] / g["step"] + 1e-8)
    free = [i for i in range(1, n) if i not in g["locked"]]
    levels = range(-count, count + 1)
    cache = {(i, 0, 0): r for i, r in enumerate(rows)}
    seen = set()
    best = None
    cap = max(120, min(1500, 16000 // n))
    if "nevi" in g:
        cap = max(50, min(250, 3000 // n))

    horizontal = {} if _layout is None else {"layout": _layout}
    if _layout is not None:
        horizontal["site"] = context
        cap = min(cap, 30)

    def visit(path):
        nonlocal best
        if path in seen or len(seen) >= cap:
            return
        seen.add(path)
        offsets = [round(v * g["step"], 9) for v in path]
        nevi = None
        if "nevi" in g:
            from . import road_nevi

            if horizontal.get("site") and best and best[2]["complete"]:
                # Reject geometrically infeasible trials before clipping the TIN.
                from .road_project import misaligned

                arcs = _layout[1]
                trial = road_nevi.vertical(
                    [s["pk"] for s in src], [centre(s) + dz for s, dz in zip(src, offsets)], g, arcs
                )
                if trial["issues"] or misaligned(trial["curves"], arcs):
                    return
            updated, nevi, _ = road_nevi.analyse(
                src, tin, offsets, g, rows, z0, obstacles=obstacles, horizontal=horizontal
            )
        else:
            updated = []
            for i, (a, b) in enumerate(zip(path, path[1:])):
                if (i, a, b) not in cache:
                    pair = [shifted(src[j], offsets[j]) for j in (i, i + 1)]
                    row = road.quantities(pair, tin)["intervals"][0]
                    check("cut" in row, "No se pudo integrar la rasante en el TIN.")
                    cache[i, a, b] = dict(row, index=rows[i]["index"])
                updated.append(cache[i, a, b])
        score, proposal = assess(updated, src, offsets, config, z0, nevi)
        if best is None or score < best[0]:
            best = (score, path, proposal)

    visit((0,) * (n + 1))
    original = best[2]
    exhaustive = len(levels) ** len(free) <= cap
    if exhaustive:
        for values in product(levels, repeat=len(free)):
            path = [0] * (n + 1)
            for i, v in zip(free, values):
                path[i] = v
            visit(tuple(path))
    else:
        # A vertical curve crossing a horizontal arc may require changing every
        # intermediate elevation together. Try continuous grade lines on both
        # sides of the nearest PVI, anchored at locked points and region ends.
        if horizontal.get("site") and free:
            anchors = sorted({0, n, *g["locked"]})
            for arc in _layout[1]:
                middle = (arc["pc"] + arc["pt"]) / 2
                j = min(free, key=lambda i: abs(src[i]["pk"] - middle))
                lo = max(i for i in anchors if i < j)
                hi = min(i for i in anchors if i > j)
                for amplitude in range(count, 0, -1):
                    weights = [0] * (n + 1)
                    for i in range(lo + 1, hi):
                        end = lo if i <= j else hi
                        weights[i] = (
                            amplitude * (src[i]["pk"] - src[end]["pk"]) / (src[j]["pk"] - src[end]["pk"])
                        )
                    if all(abs(w - round(w)) < 1e-6 for w in weights):
                        for sign in (1, -1):
                            visit(tuple(sign * round(w) for w in weights))
        # Coarse coordinated moves, then local improvements with a bounded evaluation count.
        for step in levels:
            visit(tuple(step if i in free else 0 for i in range(n + 1)))
        while len(seen) < cap:
            seed = best[1]
            for jump in sorted({1, max(1, count // 2), count}, reverse=True):
                for i in free:
                    for sign in (-1, 1):
                        path = list(best[1])
                        path[i] = min(count, max(-count, path[i] + sign * jump))
                        visit(tuple(path))
            if seed == best[1]:
                break
    result = best[2]
    result["grade"].update(
        evaluations=len(seen),
        exhaustive=exhaustive,
        original=dict(cost=original["cost"], hours=original["hours"], complete=original["complete"]),
    )
    return result


def _same_works(a, b):
    if isinstance(a, dict):
        return (
            isinstance(b, dict) and a.keys() == b.keys() and all(_same_works(v, b[k]) for k, v in a.items())
        )
    if isinstance(a, (tuple, list)):
        return (
            isinstance(b, (tuple, list)) and len(a) == len(b) and all(_same_works(x, y) for x, y in zip(a, b))
        )
    if type(a) in (int, float):
        return type(b) in (int, float) and abs(a - b) < 1e-5
    return a == b


def replay(obj, tin, scale, intervals, plan, obstacles=None, diagnostic=False, context=None):
    """Check the requested stations against the linked, intact scene before creating an alternative."""
    import json

    config = plan["config"]
    g = config["grade"]
    rows = [r for r in intervals if r["region"] == config["region"]]
    n = len(rows)
    validate(config, n)
    mass.solve(rows, config)
    src = json.loads(obj.data["Lumora.Civil"])["sections"][rows[0]["index"] : rows[-1]["index"] + 2]
    z0 = json.loads(obj.data["Lumora.Marco"])["origin"][2]
    profile = plan["grade"]["profile"]
    check(len(profile) == len(src) == n + 1)
    offsets = []
    for i, (p, s) in enumerate(zip(profile, src)):
        dz = p["dz"]
        check(
            isfinite(dz)
            and abs(dz) <= g["limit"] + 1e-8
            and abs(dz - round(dz / g["step"]) * g["step"]) < 1e-7
            and (not dz or (0 < i < n and i not in g["locked"]))
            and abs(p["pk"] - s["pk"]) < 1e-6
            and abs(p["base"] - centre(s) - z0) < 1e-5
            and abs(p["z"] - p["base"] - dz) < 1e-6
        )
        offsets.append(dz)
    ground = road.terrain(
        [tuple(v * scale for v in tin.matrix_world @ p.co) for p in tin.data.vertices],
        [tuple(f.vertices) for f in tin.data.polygons],
    )
    nevi = None
    if "nevi" in g:
        from . import road_nevi

        layout = None
        if "alignment" in g["nevi"].get("roll", {}):
            from . import road_axis

            layout = road_axis.layout(src, g["nevi"], plan["grade"]["alignment"]["selected"])
            check(layout, "El nuevo eje ya no cierra. Recalcula las alternativas.")
        project = g["nevi"].get("roll", {}).get("alignment", {}).get("project")
        site = None
        if project is not None:
            from . import road_project

            check(context is not None, "Revisa la ubicación y las redes de la escena.")
            site = road_project.prepare(project, context)
        fresh, nevi, moved = road_nevi.analyse(
            src,
            ground,
            offsets,
            g,
            rows,
            z0,
            build=True,
            obstacles=obstacles,
            horizontal={"layout": layout, "site": site},
        )
        if project and "network" in project.get("works", {}):
            from .road_storm import simulate

            simulate(nevi, project, site, g["nevi"])
        if "roll" in g["nevi"] or "roll" in plan["grade"]["nevi"]:
            from . import road_roll

            road_roll.verify(plan["grade"]["nevi"].get("roll"), nevi.get("roll"))
        if "sight" in g["nevi"]:
            from . import road_sight

            road_sight.verify(plan["grade"]["nevi"]["sight"], nevi["sight"])
        curves = plan["grade"]["nevi"]["curves"]
        check(
            (not nevi["issues"] or diagnostic)
            and moved
            and len(curves) == len(nevi["curves"])
            and all(
                abs(a[k] - b[k]) < 1e-6
                for a, b in zip(curves, nevi["curves"])
                for k in ("index", "start", "end", "g1", "g2", "length")
            ),
            "Revisa las curvas, terreno y restricciones viales.",
        )
    else:
        moved = [shifted(s, d) for s, d in zip(src, offsets)]
        fresh = road.quantities(moved, ground)["intervals"]
    mass.solve(fresh, config)
    _, verified = assess(fresh, src, offsets, config, z0, nevi)
    if nevi and "project" in nevi:
        project = nevi["project"]
        saved = plan["grade"]["nevi"].get("project", {})
        check(
            all(project[k] == saved.get(k) for k in ("source", "frame", "hits"))
            and _same_works(project.get("works"), saved.get("works"))
            and len(project["lots"]) == len(saved.get("lots", []))
            and all(
                x["id"] == y["id"] and x["use"] == y["use"] and abs(x["area"] - y["area"]) < 0.01
                for x, y in zip(project["lots"], saved["lots"])
            )
            and all(
                abs(x["cost"] - y["cost"]) < max(0.01, x["cost"] * 0.0001)
                for x, y in zip(verified["parts"], plan["parts"])
            ),
            "Cambiaron los predios, costos, taludes o redes. Vuelve a calcular el trazado.",
        )
    check(
        (verified["complete"] or diagnostic)
        and abs(verified["cost"] - plan["cost"]) <= max(0.01, plan["cost"] * 0.0001),
        "Verifica el costo, las restricciones y el terreno del archivo.",
    )
    return verified, moved
