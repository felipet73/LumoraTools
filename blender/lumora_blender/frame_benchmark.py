"""Static solver comparisons. Missing observations never stand for zero loads."""

from itertools import combinations, groupby
from uuid import uuid4

import numpy as np

from .frame_components import reference
from . import frame_modes, frame_seismic
from math import isfinite

# Engineering review thresholds, not code acceptance criteria.
DEFAULTS = {"percent": 1.0, "m": 1e-5, "rad": 1e-5, "kN": 0.01, "kN·m": 0.01, "ratio": 1e-5, "s": 0.001, "mac": 0.90, "pp": 0.5,
            "kN/m": 0.01, "kN·m/m": 0.01}
STATIONS = (0.0, 0.5, 1.0)
FIELDS = {
    "displacement": (("X", "Y", "Z", "RX", "RY", "RZ"), ("m", "rad")),
    "reaction": (("Fx", "Fy", "Fz", "Mx", "My", "Mz"), ("kN", "kN·m")),
    "section": (("N", "Vy", "Vz", "T", "My", "Mz"), ("kN", "kN·m")),
    "shell": (("Nxx", "Nyy", "Nxy", "Mxx", "Myy", "Mxy", "Qx", "Qy"), ("kN/m", "kN·m/m")),
    "wall": (("Fu", "Fz", "M⊥"), ("kN", "kN·m")),
    "slab": (("Fx", "Fy"), ("kN", "kN")),
    "drift": (("ΔX/h", "ΔY/h"), ("ratio", "ratio")),
}


def owner(source):
    if not isinstance(source, str) or not 0 < len(source) <= 80 or not source.strip() or not source.isprintable() or source.strip() == "Blender":
        raise ValueError("Origen desconocido")
    if source == "OpenSees" or source.startswith("OpenSees "):
        return "OpenSees"
    return source if source in ("ETABS", "SAP2000") else "Otro"


def _vector(values, size=6):
    if not isinstance(values, list) or len(values) != size or any(
        type(v) not in (float, int) or not -1e12 < v < 1e12 for v in values
    ):
        raise ValueError(f"Se requieren {size} componentes numéricas finitas")
    return values[:]


def read(model, packet, revision):
    if not isinstance(packet, dict) or packet.get("revision") != revision:
        raise ValueError("La revisión o sus cargas difieren del cálculo actual")
    if packet.get("units") != "kN,m,rad":
        raise ValueError("Se requieren kN, m y rad")
    source = packet.get("source")
    owner(source)
    if model["result"].get("interfaces") and packet.get("interfaceRevision") != revision:
        raise ValueError("Falta la segunda solución de membranas de esta revisión")
    cases = model["result"]["basis"]
    nodes = {n["id"]: n for n in model["nodes"]}
    bars = {b["id"] for b in model["bars"]}
    rows, sections = packet.get("rows"), packet.get("sections", [])
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(nodes) * len(cases):
        raise ValueError("Cantidad de filas incorrecta")
    if not isinstance(sections, list) or len(sections) > 3 * len(bars) * len(cases):
        raise ValueError("Cantidad de estaciones incorrecta")
    if sections and packet.get("convention") != "lumora-local-positive/1":
        raise ValueError("Falta la convención de cara positiva y ejes locales")
    # Store only verified observations, never imported scripts or other payload fields.
    seen, observations = set(), []
    for row in rows:
        key, case = row["id"], row["case"]
        if key not in nodes or case not in cases or (key, case) in seen:
            raise ValueError("Nudo o caso ajeno o repetido")
        seen.add((key, case))
        if "reaction" in row and not nodes[key]["support"]:
            raise ValueError("Reacción en un nudo sin apoyo")
        if not {"reaction", "displacement"}.intersection(row):
            raise ValueError("Faltan resultados")
        for field in ("displacement", "reaction"):
            if field in row:
                observations.append([case, field, key, None, _vector(row[field])])
    seen.clear()
    for row in sections:
        key, case, x = row["id"], row["case"], row["station"]
        if key not in bars or case not in cases or type(x) not in (float, int) or x not in STATIONS:
            raise ValueError("Revisa la barra, el caso y la estación normalizada")
        if (key, case, x) in seen:
            raise ValueError("Estación repetida o discontinua")
        seen.add((key, case, x))
        observations.append([case, "section", key, x, _vector(row["values"])])
    seen.clear()
    cells = {cell["id"] for cell in model.get("shells", [])}
    shells = packet.get("shellResults", [])
    if not isinstance(shells, list) or len(shells) > len(cells)*len(cases):
        raise ValueError("Cantidad de láminas incorrecta")
    mixed = any(c.get("plane","XY") != "XY" for c in model.get("shells", []))
    if shells and packet.get("shellConvention") != ("lumora-uv-minus/1" if mixed else "lumora-xy-bottom/1"):
        raise ValueError("Revisa los ejes y la cara traccionada de la losa")
    for row in shells:
        key, case = row["id"], row["case"]
        if key not in cells or case not in cases or (key, case) in seen:
            raise ValueError("Lámina o caso ajeno o repetido")
        seen.add((key, case))
        observations.append([case, "shell", key, None, _vector(row["values"], 8)])
    report = dict(source=source, observations=observations, count=len(rows))
    if "flexibility" in packet:
        from .frame_solver import modes

        modal = model["result"].get("modal")
        if not modal or len(modal["spec"]["dofs"]) > 192 or packet.get("modal") != modal["spec"]:
            raise ValueError("Revisa las masas, los nudos y los ejes de las cargas unitarias")
        report.update(modes(modal["spec"], packet["flexibility"], modal.get("target", 90)))
        if "spectralSite" in model["result"]:
            from . import frame_nec

            # Use the checked engine flexibility, never accept precomputed
            # design values or replace missing external data with local modes.
            c = np.asarray(packet["flexibility"], dtype=float).T
            report["nec"] = frame_nec.evaluate(model, ((c + c.T) * 0.5).__matmul__)
    return report


def active_cases(model):
    active = set(model["result"].get("active", []))
    if not active:
        # Existing .blend files predate the explicit active case list.
        for n in model["nodes"]:
            for field in ("displacements", "reactions"):
                for row in n.get(field, []):
                    active.update(c for c, x in zip(model["result"]["basis"], row) if x)
        for bar in model["bars"]:
            for row in bar["actions"]:
                active.update(c for c, x in zip(model["result"]["basis"], row) if x)
    return [c for c in model["result"]["basis"] if c in active]


def _section(bar, k, station):
    # The Blender solver records local end actions. The section at midspan
    # follows from the right-hand free body with the actual distributed loads.
    actions = bar["actions"]
    if station == 0:
        return [-row[k] for row in actions[:6]]
    values = [row[k] for row in actions[6:]]
    if station == 1:
        return values
    x = bar["length"] / 2
    values[4] -= x * values[2]
    values[5] += x * values[1]
    if k < 5:
        for a, b, q in bar["intervals"]:
            if b <= x:
                continue
            length = b - max(a, x)
            right = q[1][k]
            left = right + (q[0][k] - right) * length / (b - a)
            force = length * (left + right) / 2
            if bar["axis"] == 2:
                values[0] -= force
            else:
                values[2] -= force
                values[4] += force * (max(a, x) - x) + length**2 * (left + 2 * right) / 6
    return values


def _drifts(model, vectors):
    # Signed, first-order mean drifts at each level. No R, P-Delta or envelopes.
    nodes = model["nodes"]
    base = {n["xyz"][2] for n in nodes if n["support"]}
    if len(base) != 1:
        return
    z0, previous = next(iter(base)), [0.0, 0.0]
    for index, floor in enumerate(model["result"]["floors"], 1):
        ids = [nodes[j]["id"] for j in floor["ids"]]
        height = floor["z"] - z0
        mean = None
        if all(("displacement", n, None) in vectors for n in ids):
            mean = [sum(vectors["displacement", n, None][k] * w
                        for n, w in zip(ids, floor["shares"])) for k in range(2)]
        if mean is not None and previous is not None and height > 0:
            vectors["drift", index, None] = [(x - y) / height for x, y in zip(mean, previous)]
        z0, previous = floor["z"], mean


def _reference(model, case):
    k = model["result"]["basis"].index(case)
    vectors = {}
    for node in model["nodes"]:
        for field in ("displacement", "reaction"):
            if field == "displacement" or node["support"]:
                vectors[field, node["id"], None] = [row[k] for row in node[field + "s"]]
    for bar in model["bars"]:
        if bar.get("wall") and "fem" in model:
            continue
        for x in STATIONS:
            vectors["section", bar["id"], x] = _section(bar, k, x)
    for cell in model.get("shells", []):
        vectors["shell", cell["id"], None] = [v[k] for v in cell["resultants"]]
    return vectors


def _service(dead, live):
    return {key: [x + y for x, y in zip(dead[key], live[key])] for key in dead if key in live}


def surface_actions(model, case, group):
    for block in model["result"].get("interfaces", []):
        values = [group.get(("displacement", model["nodes"][i]["id"], None)) for i in block["nodes"]]
        if any(v is None for v in values):
            continue
        dim = 2 if block["kind"] == "slab" else 6
        motion = np.asarray(values)[:, :dim].ravel()
        forces = np.asarray(block["stiffness"]) @ motion
        if case == "D":
            forces -= block["dead"]
        for i, load in zip(block["nodes"], forces.reshape(-1, dim)):
            if block["kind"] == "wall":
                axis = block["axis"]
                load = load[[axis, 2, 4 - axis]]
            group[block["kind"], block["id"] + "-" + str(i + 1), None] = load.tolist()


def vectors(model, reports, needed=None):
    by_source = []
    active = active_cases(model)
    for report in reports:
        by_case = {}
        for case, kind, key, x, values in report["observations"]:
            if needed is None or case in needed:
                by_case.setdefault(case, {})[kind, key, x] = values
        by_source.append(by_case)
    # Include any additional reported basic cases, without assuming coverage.
    cases = [c for c in model["result"]["basis"] if c in active or any(c in s for s in by_source)]
    service = needed is None and "D" in active and "L" in active
    dead = None
    for case in cases:
        if needed is not None and case not in needed:
            continue
        sets = [_reference(model, case)] + [s.get(case, {}) for s in by_source]
        for group in sets:
            if needed is None:
                _drifts(model, group)
            surface_actions(model, case, group)
        yield case, sets
        if case == "D" and service:
            dead = sets
        if case == "L" and dead:
            yield "Servicio D+L", [_service(d, l) for d, l in zip(dead, sets)]
            dead = None


def _labels(model):
    names = {n["id"]: "N" + str(i) for i, n in enumerate(model["nodes"], 1)}
    names.update({b["id"]: "B" + str(i) + " · " + b["name"] for i, b in enumerate(model["bars"], 1)})
    vertical = {c["id"] for c in model.get("shells",[]) if c.get("plane","XY") != "XY"}
    for i, cell in enumerate(model.get("shells", []), 1):
        names[cell["id"]] = f"L{i} · {cell['name']}"
    for j, part in enumerate(model["result"].get("interfaces", []), 1):
        for i in part["nodes"]:
            names[part["id"] + "-" + str(i+1)] = f"S{j} · {part['name']} · N{i+1}"
    return names, vertical


def _components(labels_by_id, case, key, values):
    names, vertical = labels_by_id
    kind, identifier, station = key
    name = "Piso " + str(identifier) if kind == "drift" else names[identifier]
    labels, units = FIELDS[kind]
    for i, field in enumerate(labels):
        row = [v[i] if v is not None else None for v in values]
        moment = 3 <= i < 6 if kind == "shell" else i >= (2 if kind == "wall" else 3)
        unit = units[int(moment)]
        if kind == "shell" and identifier in vertical:
            field = field.replace("x", "u").replace("y", "v")
        yield case, kind, name, identifier, station, field, unit, row


def matrix(model, study, static=None):
    """Stream component rows for the report. Keep only compact observations in Blender."""
    model = reference(model)
    labels = _labels(model)
    for case, sets in vectors(model, study["reports"]):
        if static is not None and case != SERVICE:
            static[case] = [frame_seismic.static_vector(model, group) for group in sets]
        for key in sets[0]:
            yield from _components(labels, case, key, [s.get(key) for s in sets])

    modal = model["result"].get("modal")
    if modal:
        results = [modal["periods"]]
        for i, report in enumerate(study["reports"]):
            periods = report.get("periods", [])
            if study.get("matches"):
                periods = [periods[item["index"] - 1] if item["state"] == "Dentro" else None
                           for item in study["matches"][i]]
            results.append(periods)
        for i in range(max(map(len, results))):
            row = [v[i] if i < len(v) else None for v in results]
            yield "Modal XY", "period", f"Modo {i + 1}", i + 1, None, "T", "s", row


def evaluate(row, unit, limits):
    for i, j in combinations(range(len(row)), 2):
        a, b = row[i], row[j]
        if a is None or b is None:
            yield i, j, None, None
        else:
            allowed = limits[unit] + limits["percent"] / 100 * max(abs(a), abs(b))
            yield i, j, b - a, allowed


def register(model, packet, revision, limits=None):
    latest = read(model, packet, revision)
    old = model.get("comparison", {})
    reports = [latest]
    if old.get("revision") == revision:
        reports.extend(r for r in old.get("reports", []) if owner(r["source"]) != owner(latest["source"]))
    return assess(model, reports, revision, limits)


def design_factors(model):
    """Only active patterns contribute. An absent result for any of them is unknown."""
    active = active_cases(model)
    r = model["result"]
    return {name: {c: k for c,k in zip(r["basis"], factors) if k and c in active}
            for name, factors in r["cases"].items()
            if name not in r["basis"] and name != "Servicio D+L"}


SERVICE = "Servicio D+L"
KINDS = ("reaction", "displacement", "section", "shell", "wall", "slab")


def combination_factors(model):
    factors = {k: v for k, v in design_factors(model).items() if v}
    if {"D", "L"}.issubset(active_cases(model)):
        factors[SERVICE] = {"D": 1.0, "L": 1.0}
    return factors


def combination_matrix(model, study, factors):
    """Combine signed vectors by ID, station and engine before testing any component.

    Each case stores its vectors once, independently of the number of combinations.
    An absent active summand makes that vector unknown only for the affected engine.
    """
    model = reference(model)
    labels = _labels(model)
    needed = {case for terms in factors.values() for case in terms}
    cases = dict(vectors(model, study["reports"], needed))
    for label, terms in factors.items():
        if not terms:
            continue
        grouped = [(factor, cases[case]) for case, factor in terms.items()]
        for key in grouped[0][1][0]:
            if key[0] not in KINDS:
                continue
            values = []
            for index in range(len(study["sources"])):
                parts = [(k, sets[index].get(key)) for k, sets in grouped]
                if any(v is None for _, v in parts):
                    values.append(None)
                else:
                    values.append([sum(k * v[i] for k, v in parts) for i in range(len(parts[0][1]))])
            yield from _components(labels, label, key, values)


def design_matrix(model, study):
    yield from combination_matrix(model, study, design_factors(reference(model)))


def discrepancy(case, kind, name, key, x, field, unit, a, b, diff, allowed):
    return dict(case=case, kind=kind, name=name, id=key, station=x, field=field,
                unit=unit, a=a, b=b, delta=diff, limit=allowed)


def _stats(study, rows, on_outside=None):
    limits = study["limits"]
    stats = {(i,j):dict(pair=[i,j], compared=0, missing=0, outside=0, byKind={})
             for i,j in combinations(range(len(study["sources"])), 2)}
    for case, kind, name, key, x, field, unit, row in rows:
        for i,j,diff,allowed in evaluate(row, unit, limits):
            item = stats[i,j]
            if kind not in item["byKind"]:
                item["byKind"][kind] = {"compared": 0, "outside": 0, "missing": 0}
            part = item["byKind"][kind]
            if diff is None:
                item["missing"] += 1
                part["missing"] += 1
                continue
            item["compared"] += 1
            part["compared"] += 1
            if abs(diff) > allowed:
                item["outside"] += 1
                part["outside"] += 1
                if on_outside is not None:
                    on_outside(kind, key, x)
            score = abs(diff) / allowed if allowed else (1e99 if diff else 0)
            if score > item.get("score", -1):
                item.update(score=score, worst=discrepancy(
                    case, kind, name, key, x, field, unit, row[i], row[j], diff, allowed))
    return stats


def assess(model, reports, revision, limits=None):
    latest = reports[0]
    limits = dict(DEFAULTS if limits is None else limits)
    limits.setdefault("pp", DEFAULTS["pp"])  # Saved project tolerances before 0.253
    if limits.keys() != DEFAULTS.keys() or not all(
        type(v) in (float, int) and isfinite(v) and 0 <= v <= 1e6 for v in limits.values()
    ):
        raise ValueError("Tolerancias no válidas")
    if limits["pp"] > 100:
        raise ValueError("El margen de participación debe estar entre 0 y 100 puntos porcentuales")
    if limits["mac"] > 1:
        raise ValueError("MAC debe estar entre 0 y 1")
    matches = frame_modes.review(model["result"].get("modal"), reports, limits["mac"])
    study = dict(revision=revision, reports=reports, count=latest["count"], limits=limits, matches=matches,
                 sources=["Blender"] + [r["source"] for r in reports])
    static = {}
    stats = _stats(study, matrix(model, study, static))
    study["evaluation"] = uuid4().hex
    factors = combination_factors(model)
    study["seismic"] = frame_seismic.assess(model, study, static, factors)
    study["design"] = []
    for label, group in groupby(combination_matrix(model, study, factors), key=lambda row: row[0]):
        combo = dict(case=label, factors=factors[label], stats=list(_stats(study, group).values()))
        if label == SERVICE:
            study["service"] = combo
        else:
            study["design"].append(combo)
    summary = [latest["source"] + " · " + str(latest["count"]) + " resultados de nudo y caso"]
    for (i,j), item in stats.items():
        summary.append(f"{study['sources'][i]} ↔ {study['sources'][j]} · {item['compared']} comparados · "
                       f"{item['outside']} fuera · {item['missing']} sin dato")
        if item["outside"]:
            worst = item["worst"]
            summary.append(f"{worst['name']} · {worst['case']} · {worst['field']} · "
                           f"Δ {worst['delta']:.5g} {worst['unit']}")
    for src, rows in zip(study["sources"][1:], matches):
        good = sum(item["state"] == "Dentro" for item in rows)
        summary.append(f"{src} · {good}/{len(rows)} formas XY emparejadas por MAC con Blender")
    if len({n["xyz"][2] for n in model["nodes"] if n["support"]}) != 1:
        summary.append("Sin derivas medias por falta de una base común")
    design = [pair for combo in study["design"] for pair in combo["stats"]]
    if design:
        summary.append(f"Diseño · {len(study['design'])} combinaciones · "
                       f"{sum(p['outside'] for p in design)} fuera · {sum(p['missing'] for p in design)} sin dato")
    groups = [g for pair in study["seismic"] for g in pair["groups"]]
    summary.append(f"Respuesta lateral y modal · {sum(g['outside'] for g in groups)} fuera · "
                   f"{sum(g['missing'] for g in groups)} pendientes")
    study.update(stats=list(stats.values()), summary=summary)
    return study
