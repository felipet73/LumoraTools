"""Nested, conforming h-refinement for the independent building shells.

The coarse mesh defines physical strips once. Only the partition is changed
between solves. Keep the last fully solved building on a numerical stop.
"""

from collections import Counter

import numpy as np

from . import frame_geometry as geo, frame_solver, frame_surface_steel as steel
from .frame_surface import cutouts


def _hosts(m):
    out = {}
    for i, c in enumerate(m["shells"], 1):
        out.setdefault(c["name"], []).append((i, c))
    return out


def _axes(c):
    return ["XYZ".index(k) for k in c.get("plane", "XY")]


def _boxes(m, cells):
    u, v = _axes(cells[0][1])
    xy = [n["xyz"] for n in m["nodes"]]
    return np.array(
        [
            [xy[c["nodes"][0]][u], xy[c["nodes"][2]][u], xy[c["nodes"][0]][v], xy[c["nodes"][2]][v]]
            for _, c in cells
        ]
    )


def _overlap(boxes, bounds):
    a, b, c, d = bounds
    return np.maximum(0, np.minimum(b, boxes[:, 1]) - np.maximum(a, boxes[:, 0])) * np.maximum(
        0, np.minimum(d, boxes[:, 3]) - np.maximum(c, boxes[:, 2])
    )


def regions(m):
    parts = {p["name"]: p for p in m["parts"]}
    vertical = {b[end] for b in m["bars"] if b["axis"] == 2 for end in ("i", "j")}
    walls = {i for c in m["shells"] if c.get("plane", "XY") != "XY" for i in c["nodes"]}
    zones = []
    for name, cells in _hosts(m).items():
        part = parts[name]
        u, v = _axes(cells[0][1])
        width = max(0.3, 2 * cells[0][1]["t"])
        boxes = _boxes(m, cells)
        left, bottom = boxes[:, 0].min(), boxes[:, 2].min()
        right, top = boxes[:, 1].max(), boxes[:, 3].max()

        def band(label, bounds, kind, axis=None, gap=0, paired=False, side=None):
            a, b, c, d = bounds
            rect = [float(max(left, a)), float(min(right, b)), float(max(bottom, c)), float(min(top, d))]
            area = float(_overlap(boxes, rect).sum())
            if area > 1e-10:
                zones.append(
                    dict(
                        name=name,
                        label=label,
                        bounds=rect,
                        area=area,
                        kind=kind,
                        axis=axis,
                        gap=float(gap),
                        paired=bool(paired),
                        side=side,
                    )
                )

        for i, h in enumerate(cutouts(part), 1):
            a, b, c, d = h["lo"][u], h["hi"][u], h["lo"][v], h["hi"][v]
            for label, rect, axis in (
                ("Jamba izquierda", (a - width, a, c, d), "V"),
                ("Jamba derecha", (b, b + width, c, d), "V"),
                ("Dintel", (a, b, d, d + width), "U"),
                ("Antepecho", (a, b, c - width, c), "U"),
            ):
                if v == 1:
                    label = {
                        "Jamba izquierda": "Borde U−",
                        "Jamba derecha": "Borde U+",
                        "Dintel": "Borde V+",
                        "Antepecho": "Borde V−",
                    }[label]
                paired = left < a and b < right if axis == "V" else bottom < c and d < top
                band(
                    f"Vano {i} · {label}", rect, "edge", axis, b - a if axis == "V" else d - c, paired, label
                )
        # Incidence counts find convex and re-entrant corners, also on L-shaped floors.
        incidence = Counter(i for _, c in cells for i in c["nodes"])
        for i, count in sorted(incidence.items()):
            n = m["nodes"][i]
            x, y = n["xyz"][u], n["xyz"][v]
            support = n["support"] or i in vertical or (v == 1 and i in walls)
            if not support and count not in (1, 3):
                continue
            label = "Esquina entrante" if count == 3 else ("Esquina" if count == 1 else "")
            if support:
                label = ("Apoyo · " + label).strip(" ·")
            band(
                f"{label} ({x:g}, {y:g})",
                (x - width, x + width, y - width, y + width),
                "support" if support else "corner",
            )
    return zones


def _split(m, zones, plan, tol):
    if m.get("input", {}).get("refinement", {}).get("local"):
        from .frame_local import split

        return split(m, zones, tol)
    for name, cells in _hosts(m).items():
        axes = _axes(cells[0][1])
        boxes = _boxes(m, cells)
        target = np.zeros(len(cells), dtype=bool)
        for z in zones:
            if z["name"] == name:
                target |= _overlap(boxes, z["bounds"]) > 1e-12
        cuts = plan.setdefault(name, {axis: set() for axis in axes})
        for a, b, c, d in boxes[target]:
            # Bisect the long direction first to avoid needle elements.
            axis, lo, hi = (axes[0], a, b) if b - a >= d - c else (axes[1], c, d)
            mid = round(float(lo + hi) / 2, 8)
            if min(mid - lo, hi - mid) <= tol:
                raise ValueError(f"Se alcanzó la tolerancia geométrica en {name}")
            cuts[axis].add(mid)
    return plan


FIELDS = ("Nuu", "Nvv", "Nuv", "Muu", "Mvv", "Muv", "Qu", "Qv", "Tu−", "Tv−", "Tu+", "Tv+")


def _factors(m):
    return {k: v for k, v in m["result"]["cases"].items() if k[0].isdigit()}


def _fields(actions, thickness):
    # Fixed e/2 reference for face tensions, independent of bar selection.
    forces = np.stack(
        [np.maximum(0, steel.tension(actions, k, sign, 500 * thickness)) for sign in (1, -1) for k in (0, 1)],
        axis=1,
    )
    return np.concatenate([actions, forces], axis=1)


def locate(zone, cells, actions, labels):
    """Trace the controlling final extreme to a physical cell, never a mean."""
    if not zone["history"]:
        return
    control = zone["history"][-1]
    if control.get("metric") not in ("Mínimo", "Máximo"):
        return
    field = _fields(actions, cells[0][1]["t"])
    values = field[:, FIELDS.index(control["field"]), labels.index(control["case"])]
    index = values.argmax() if control["metric"] == "Máximo" else values.argmin()
    zone["criticalCell"] = cells[index][0]


def _sample(m, zones):
    stacks = {}
    labels = _factors(m)
    for name, cells in _hosts(m).items():
        boxes = _boxes(m, cells)
        actions = np.asarray([c["resultants"] for _, c in cells]) @ np.array(list(labels.values())).T
        if not np.isfinite(actions).all():
            raise ValueError(f"Esfuerzos no finitos en {name}")
        stacks[name] = (cells, boxes, actions)
    for z in zones:
        cells, boxes, actions = stacks[z["name"]]
        area = _overlap(boxes, z["bounds"])
        if not np.isclose(area.sum(), z["area"], atol=1e-10, rtol=1e-8):
            raise ValueError("Cambió el área de " + z["label"])
        indices = np.flatnonzero(area > 1e-12)
        a = actions[indices]
        field = _fields(a, cells[0][1]["t"])
        mean = np.einsum("i,ijk->jk", area[indices] / z["area"], field)
        yield (np.stack([mean, field.min(axis=0), field.max(axis=0)]), [cells[i] for i in indices], a)


def _difference(old, new, labels, tol, opts):
    # Infinity norm by component, retaining case index and sign, across the
    # same physical strip. Absolute noise thresholds use kN/m or kNm/m.
    delta = np.abs(new - old)
    scale = np.maximum(np.abs(old), np.abs(new)).max(axis=0, keepdims=True)
    floors = np.array([opts["moment"] if 3 <= j <= 5 else opts["force"] for j in range(len(FIELDS))])[
        None, :, None
    ]
    error = delta / np.maximum(scale, floors / tol)
    s, k, j = np.unravel_index(error.argmax(), error.shape)
    return dict(
        error=float(error[s, k, j]),
        threshold=float(max(scale[0, k, j] * tol, floors[0, k, 0])),
        absolute=bool(floors[0, k, 0] >= scale[0, k, j] * tol),
        field=FIELDS[k],
        case=labels[j],
        metric=("Media", "Mínimo", "Máximo")[s],
        before=float(old[s, k, j]),
        after=float(new[s, k, j]),
    )


def _global(old, new, tol, opts):
    a, b = old["result"], new["result"]
    if old.get("bearings"):
        from .frame_bearing import compatible

        compatible(old, new)
    if (
        _factors(old) != _factors(new)
        or [f["z"] for f in a["floors"]] != [f["z"] for f in b["floors"]]
        or not np.allclose(a["totals"], b["totals"], atol=1e-7, rtol=1e-8)
    ):
        raise ValueError("Cambió la carga, los niveles o las combinaciones")
    nodes = {n["id"]: n for n in new["nodes"]}
    if any(n["id"] not in nodes or n["support"] != nodes[n["id"]]["support"] for n in old["nodes"]):
        raise ValueError("Cambió un nudo o su apoyo")

    def translations(n):
        return np.array(n["displacements"][:3])

    x = np.stack([translations(n) for n in old["nodes"]])
    y = np.stack([translations(nodes[n["id"]]) for n in old["nodes"]])
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Traslaciones no finitas")
    diff = np.abs(x - y).max(axis=(0, 1))
    ref = np.maximum(abs(x), abs(y)).max(axis=(0, 1))
    return float(np.max(diff / np.maximum(ref, opts["mm"] * 0.001 / tol)))


def generate(data, plan=None):
    options = data.get("refinement")
    m = geo.generate(
        data["parts"],
        data["tolerance"],
        data["assume"],
        refinement=(plan or {}) if options else None,
        bearings=bool(options and options.get("bearings")),
        grading=options.get("grading", 0) if options else 0,
        node_limit=options["limit"] if options else 400,
    )
    m.update(format="lumora-frame/1", input=data, basis=data["basis"])
    return m


def solve(m, progress=None, *, solid=None):
    data = m["input"]
    opts = dict(dict(force=0.5, moment=0.05, mm=0.001), **data["refinement"])
    tolerance = opts["percent"] / 100
    steps = opts["steps"]
    if not (
        0 < tolerance <= 0.10
        and 2 <= steps <= 32
        and m.get("shells")
        and 0 < opts["force"] <= 2.01
        and 0 < opts["moment"] <= 0.201
        and 0 < opts["mm"] <= 0.0101
    ):
        raise ValueError("Revisa tolerancia, pasos y láminas para refinar")

    def run(model, dynamic=False):
        if progress:
            progress(len(model["nodes"]))
        frame_solver.solve(model, data["site"], data["beam"], data["column"], data["rigid"], design=False, dynamic=dynamic)

    def counts(model):
        return dict(
            nodes=len(model["nodes"]), cells=len(model["shells"]), **model["result"].get("sparse", {})
        )

    if solid:
        from copy import deepcopy

        if "fem" in m or not opts.get("local") or not opts.get("bearings"):
            raise ValueError("Usa láminas independientes con superficies de apoyo y sin el cálculo alternativo de muros")
        existing = m["result"]["refinement"]
        zones = deepcopy(existing["zones"])
        history = existing["history"][:]
        if not any(z["passes"] < 2 or z.get("solid") for z in zones):
            raise ValueError("Sin zonas pendientes para el análisis local")
        # Keep the saved model and its comparison intact on failure. A new
        # mesh is a distinct revision and cannot inherit a comparison.
        m = dict(m, result=dict(m["result"]), warnings=[w for w in m["warnings"]
                 if not w.startswith(("Malla · ", "Sólidos · "))])
        m.pop("revision", None)
        for z in zones:
            z["checkSolid"] = bool(z.pop("solid", None)) or z["passes"] < 2
            z.pop("criticalCell", None)
            z.pop("detail", None)
            z["groups"] = []
    else:
        run(m)
        if opts.get("bearings"):
            # The extra face cuts are mechanical boundaries, not new control zones.
            zones = regions(generate(dict(data, refinement=dict(opts, bearings=False))))
        else:
            zones = regions(m)
        for z in zones:
            z.update(passes=0, meanPasses=0, history=[])
        history = [counts(m)]
    if not zones:
        raise ValueError("No hay zonas de lámina que refinar")
    plan = {}
    prev = list(_sample(m, zones))
    labels = list(_factors(m))
    reason = ""
    for step in range(len(history), steps + 1):
        targets = [z for z in zones if z["passes"] < 2] if solid else zones
        if not targets:
            break
        try:
            candidate = generate(data, _split(m, targets, plan, data["tolerance"]))
            if len(candidate["shells"]) <= len(m["shells"]):
                raise ValueError("Sin nuevas subdivisiones")
            run(candidate)
            translation = _global(m, candidate, tolerance, opts)
            # JSON exports can reorder the keys of the saved combinations.
            candidate_cases = candidate["result"]["cases"]
            if list(_factors(candidate)) != labels:
                candidate["result"]["cases"] = {k: candidate_cases[k] for k in m["result"]["cases"]}
            current = list(_sample(candidate, zones))
            errors = []
            for z, (a, ca, _), (b, cb, _) in zip(zones, prev, current, strict=True):
                # A local bisection may leave equally large neighbours. Check
                # actual replacement of intersecting elements in every region.
                new_ids = {c["id"] for _, c in cb}
                changed = any(c["id"] not in new_ids for _, c in ca)
                if not changed and (not solid or z["passes"] < 2):
                    raise ValueError("Sin subdivisión local en " + z["name"] + " · " + z["label"])
                check = _difference(a, b, labels, tolerance, opts)
                mean = _difference(a[:1], b[:1], labels, tolerance, opts)
                check = dict(max((check, mean), key=lambda e: e["error"]), mean=mean)
                if solid:
                    check["subdivided"] = changed
                errors.append(check)
        except MemoryError:
            reason = "Memoria insuficiente para el siguiente paso"
            break
        except (ValueError, np.linalg.LinAlgError) as exc:
            reason = str(exc)
            break
        for z, e in zip(zones, errors, strict=True):
            z["history"].append(e)
            # Recheck all zones. An untouched zone can lose stability, but
            # never accrues a new pass without an actual subdivision.
            increment = int(e.get("subdivided", True))
            z["meanPasses"] = z["meanPasses"] + increment if max(translation, e["mean"]["error"]) <= tolerance else 0
            # A stable average must never mask a peak or a sign reversal.
            z["passes"] = z["passes"] + increment if max(translation, e["error"]) <= tolerance else 0
            if solid and z["passes"] < 2:
                z["checkSolid"] = True
        k = max(range(len(zones)), key=lambda i: errors[i]["error"])
        history.append(
            dict(
                **counts(candidate),
                translation=translation,
                worst=k,
                means=sum(z["meanPasses"] >= 2 for z in zones),
                verified=sum(z["passes"] >= 2 for z in zones),
                meanError=max(e["mean"]["error"] for e in errors),
                **errors[k],
            )
        )
        m, prev = candidate, current
        if all(z["passes"] >= 2 for z in zones):
            break
    if "refinement" not in m["result"]:
        # Factor and extract modes only on the accepted mesh, never on trial meshes.
        order = list(m["result"]["cases"])
        run(m, dynamic=True)
        m["result"]["cases"] = {k: m["result"]["cases"][k] for k in order}
        m["warnings"] = list(dict.fromkeys(m["warnings"]))
    stable = {
        name
        for name in _hosts(m)
        if any(z["name"] == name for z in zones) and all(z["passes"] >= 2 for z in zones if z["name"] == name)
    }
    pending = sum(z["passes"] < 2 for z in zones)
    if pending:
        reason = reason or "Se alcanzó el máximo de pasos"
        m["warnings"].append(
            f"Malla · {pending} de {len(zones)} zonas pendientes. {reason}. Armado pendiente en los anfitriones afectados."
        )
    result = m["result"]
    result["refinement"] = dict(
        **opts,
        history=history,
        zones=zones,
        reason=reason,
        pending=pending,
        meanPending=sum(z["meanPasses"] < 2 for z in zones),
        stable=sorted(stable),
    )
    if solid:
        from . import frame_solid

        frame_solid.verify(m, solid, progress)
        if len(history) == len(existing["history"]) and solid.get("transition"):
            from . import frame_transition

            frame_transition.compare(existing, result["refinement"])
        stable = set(result["refinement"]["stable"])
    result["surfaceSteel"] = steel.design(m, hosts_allowed=stable)
    for z, (_, cells, actions) in zip(zones, prev, strict=True):
        z["groups"] = []
        locate(z, cells, actions, labels)
        if z["name"] in stable:
            steel.local(m, z, cells, actions, labels)
    return m


def patch(m, z):
    """Visible control area clipped to the actual tessellation, in model axes."""
    cells = _hosts(m)[z["name"]]
    u, v = _axes(cells[0][1])
    x, y, r, s = z["bounds"]
    for (_, c), (a, b, d, e) in zip(cells, _boxes(m, cells), strict=True):
        i, j, k, high = max(x, a), min(y, b), max(r, d), min(s, e)
        if i < j and k < high:
            for p, q in ((i, k), (j, k), (j, high), (i, k), (j, high), (i, high)):
                pos = list(m["nodes"][c["nodes"][0]]["xyz"])
                pos[u], pos[v] = float(p), float(q)
                yield pos
