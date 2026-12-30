"""Iterative drift correction on copies of the full spatial frame."""

from collections import Counter

import numpy as np

from . import frame_geometry as geo, steel_resize as resize, steel_checks, wall_footing
from .frame_nec import DRIFT_LIMIT


def peak(report):
    return max(
        [report["summary"]["maxSpectralDrift"] or 0] + [r["drift"] or 0 for r in report["stability"]]
    )


def differences(one, two):
    old = {p["name"]: p for p in one["parts"]}
    return {p["name"] for p in two["parts"] if p != old[p["name"]]}


def candidate(model, cages, targets, step, protected, selection):
    data = resize.geometry(model, targets, step)
    parts = {p["name"]: p for p in model["parts"]}
    for p in data["parts"]:
        if p["kind"] == geo.WALL and p["name"] in targets:
            w = parts[p["name"]]
            axis = int(w["size"][1] < w["size"][0])
            for key, sign in (("lo", -1), ("hi", 1)):
                p[key][axis] = round(p[key][axis] + sign * step / 2000, 5)
    changed = differences(model["input"], data)
    for name in sorted(changed):
        if name in protected:
            raise ValueError(name + " · " + protected[name])
        if selection is not None and name not in selection:
            raise ValueError(name + " · el encuentro requiere incluir la pieza en la selección")
    updated = resize.solve(data, model["format"])
    resize.check_topology(model, updated)
    vertical = [p for p in updated["parts"] if p["kind"] in (geo.COLUMN, geo.WALL)]
    new = dict(cages)
    for p in vertical:
        name = p["name"]
        if name not in changed:
            continue
        if any(q is not p and wall_footing.overlaps(p, q) for q in vertical):
            raise ValueError(name + " · interferencia entre piezas verticales")
        if p["kind"] == geo.WALL:
            wall_footing.attached(updated, p)
            if name in cages:
                new[name] = resize.steel.layout(p, cages[name]["options"])
    updated, new, report = resize.trial(model, new, targets, step, 1, 0, updated)
    for name in new:
        if new[name] != cages[name] and (
            name in protected or selection is not None and name not in selection
        ):
            raise ValueError(name + " · cambio de armado fuera del alcance")
    return updated, new, report


def correct(
    model,
    cages,
    step=50,
    max_growth=300,
    selection=None,
    rounds=8,
    neighbours=True,
    locked=None,
    fixed=None,
    interactive=False,
):
    if not 10 <= step <= 100 or not 0 <= max_growth <= 500 or not 1 <= rounds <= 20:
        raise ValueError("Intervalo de corrección no válido")
    if not model["input"].get("spectralDesign") or not model["result"].get("memberSpectrum"):
        raise ValueError("Activa el dimensionamiento espectral, genera y calcula el edificio con sismo.")
    if model.get("fem") or "refinement" in model["input"] or any(p.get("openings") for p in model["parts"]):
        raise ValueError(
            "Conserva el modelo local. La corrección requiere barras y muros macizos sin refinamiento."
        )
    protected = {**(fixed or {}), **(locked or {})}
    if selection is not None and not selection:
        raise ValueError("Selecciona piezas o desmarca Solo selección.")
    parts = {p["name"]: p for p in model["parts"] if p["kind"] in (geo.COLUMN, geo.BEAM, geo.WALL)}
    allowed = (parts.keys() if selection is None else parts.keys() & selection) - protected.keys()
    current, steel_now = model, cages
    report = steel_checks.audit(current, steel_now)
    before = report["summary"]
    if before["unstable"] or before["spectralPending"]:
        raise ValueError("Revisa la estabilidad y la participación modal antes de modificar las secciones.")
    history, attempts, spent = [], 0, Counter()
    stop = "Derivas dentro del límite del 2 % en ambos ejes."
    while peak(report) > DRIFT_LIMIT:
        if len(history) >= rounds:
            stop = "Se alcanzó el límite de iteraciones. Quedan derivas excesivas."
            break
        available = {n for n in allowed if spent[n] + step <= max_growth}
        if not available:
            stop = "Sin margen de crecimiento en las piezas editables del alcance."
            break
        columns, walls, beams = [
            {n for n in available if parts[n]["kind"] == k} for k in (geo.COLUMN, geo.WALL, geo.BEAM)
        ]
        if not neighbours and selection is None:
            beams = set()
        options = [
            (columns, "Columnas"),
            (walls, "Muros"),
            (beams, "Vigas"),
            (columns | walls, "Columnas y muros"),
            (columns | walls | beams, "Conjunto"),
        ]
        best, seen = None, set()
        reasons = []
        for targets, title in options:
            if not targets or frozenset(targets) in seen:
                continue
            seen.add(frozenset(targets))
            attempts += 1
            label = f"{title} +{step} mm"
            yield len(history) + 1, attempts, label
            try:
                updated, new, result = candidate(current, steel_now, targets, step, protected, selection)
                reason = resize.rejection(report, result)
                if reason or peak(result) >= peak(report) - 1e-10:
                    raise ValueError(reason or "no reduce la deriva crítica")
            except (ValueError, np.linalg.LinAlgError) as exc:
                reasons.append(f"{title} · {exc}")
                continue
            volume = sum(np.prod(p["size"]) for p in updated["parts"] if p["name"] in parts)
            # Prefer a compliant, lighter solution. Until then, minimize the worst drift.
            score = (max(DRIFT_LIMIT, peak(result)), volume)
            if best is None or score < best[0]:
                best = score, updated, new, result, targets, label
        if not best:
            stop = "Sin mejora admisible. " + " / ".join(reasons)
            break
        _, current, steel_now, report, targets, label = best
        spent.update({n: step for n in targets})
        s = report["summary"]
        history.append(
            dict(
                action=label + f" · deriva {peak(report):.3%}",
                hosts=sorted(targets),
                outside=s["outside"],
                pending=s["pending"],
                maxBiaxial=s["maxBiaxial"],
                maxSpectralDrift=s["maxSpectralDrift"],
            )
        )
    changed = differences(model["input"], current["input"]) | {n for n in cages if cages[n] != steel_now[n]}
    unresolved = [
        dict(
            host=n,
            reason=protected.get(
                n,
                (
                    stop
                    if any("deriva" in r["item"] for r in rows)
                    else "Revisar armado y resistencia por separado."
                ),
            ),
            checks=rows,
        )
        for n, rows in sorted(resize.problems(current, report).items())
    ]
    return (
        current,
        steel_now,
        dict(
            before=before,
            after=report["summary"],
            attempts=attempts,
            history=history,
            stop=stop,
            unresolved=unresolved,
            changed=sorted(changed),
            limits=dict(
                step=step, growth=max_growth, rounds=rounds, neighbours=neighbours, drift=DRIFT_LIMIT
            ),
        ),
    )
