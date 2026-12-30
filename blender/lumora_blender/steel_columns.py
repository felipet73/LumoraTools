"""Bounded rectangular RC column search for spectral frame designs.

Work in building axes, mm for detailing and kN / m for member forces.
Full-frame acceptance is separate from the local cage shortlist.
"""

from time import monotonic

import numpy as np

from . import frame_geometry as geo, frame_stability, steel_biaxial, steel_capacity as capacity
from . import steel_checks as checks, steel_resize as resize, reinforcement as steel, wall_footing
from .frame_nec import DRIFT_LIMIT
from .steel_detail import count
from .steel_ideas import quantities


def drifts(report):
    values = {("CQC", r["level"], r["axis"]): r["value"] for r in report.get("spectralDrifts", ())}
    for row in report.get("stability", ()):
        if row["action"] in ("EX", "EY"):
            values["Estático", row["level"], row["action"][1].lower()] = row["drift"]
    return values


def drift_rejection(before, after):
    base = drifts(before)
    now = drifts(after)
    if not base or base.keys() != now.keys():
        return "cambió la cobertura de derivas"
    for k, x in now.items():
        if x is None or base[k] is None or not np.isfinite(x) or not np.isfinite(base[k]):
            return "deriva pendiente de estabilidad"
        if x > DRIFT_LIMIT and (base[k] <= DRIFT_LIMIT or x > base[k] + 1e-10):
            return f"deriva {k[0]} excesiva en piso {k[1]} {k[2].upper()}"
    return ""


def layouts(cage, w, h):
    """Enumerate constructible face distributions, without moving splices or starters."""
    o = cage["options"]
    current = checks.area(o["vertical_d"]) * len(cage["bars"])
    choices = []
    for d in sorted({o["vertical_d"], 16, 18, 20, 22, 25, 28, 32}):
        for tie in sorted({o["tie"], 10, 12, 14, 16}):
            if tie < max(10, o["tie"]):
                continue
            inset = max(40, o["cover"]) + max(tie + d / 2, 3 * tie)
            space = d + max(40, 1.5 * d, 4 * o["aggregate"] / 3)
            nx = min(50, 1 + int((w - 2 * inset) / space))
            ny = min(50, 1 + int((h - 2 * inset) / space))
            for faces in range(2, nx + 1):
                for side in range(ny - 1):
                    area = 2 * (faces + side) * checks.area(d)
                    if area > 0.03 * w * h:
                        break
                    if area < 0.01 * w * h or faces + side < 3:
                        continue
                    # Maximum spacing of supported longitudinal bar centres.
                    if max((w - 2 * inset) / (faces - 1), (h - 2 * inset) / (side + 1)) > 350:
                        continue
                    choices.append((abs(area - current), faces, side, d, tie))
    for _, faces, side, d, tie in sorted(choices)[:96]:
        limit = min(100, 6 * d, min(w, h) / 4, o["start_pitch"], o["end_pitch"], o["pitch"])
        for pitch in range(int(limit // 5) * 5, 49, -5):
            yield dict(
                o,
                faces=faces,
                side=side,
                vertical_d=d,
                tie=tie,
                hooked=1,
                cross=1,
                cover=max(o["cover"], 40),
                start_pitch=pitch,
                end_pitch=pitch,
                pitch=pitch,
            )


def kg(cage):
    return sum(row[-1] for row in steel.schedule(cage))


def local_check(cage, fc, ends):
    """Exact end interaction plus the probable moment shear lower bound for screening."""
    worst = 0.0
    for length, loads in ends.values():
        critical, failed = steel_biaxial.evaluate(cage, fc, length, loads)
        if failed or critical["ratio"] > 1:
            # A smaller tie pitch cannot change the longitudinal interaction contour.
            return float("inf")
        worst = max(worst, critical["ratio"])
    if len(ends) == 0:
        return None
    for axis in (0, 1):
        h, w = (cage["width"], cage["depth"]) if axis == 0 else (cage["depth"], cage["width"])
        layers = capacity.layers(cage, axis)
        limit = capacity.shear_limit(cage, axis, fc, layers[-1][0])
        for (bar, end), (length, loads) in ends.items():
            if end != "i":
                continue
            other = ends[bar, "j"][1]
            for case, v in loads.items():
                mi = capacity.strength(w, h, layers, fc, v[0], probable=True)
                mj = capacity.strength(w, h, layers, fc, other[case][0], probable=True)
                if not mi or not mj or (mi + mj) / length > limit:
                    return None
    return worst


def shortlist(model, p, base, ends, counters):
    """Screen independent cages. Always recheck hierarchy, shear and joint forces globally."""
    adj = [q for q in model["parts"] if q["kind"] == geo.BEAM and checks.contact(p, q)]
    name = p["name"]
    c = base[name]
    best = []
    screened = set()
    start = monotonic()
    for opt in layouts(c, c["width"], c["depth"]):
        if monotonic() - start > 0.15:
            yield None
            start = monotonic()
        key = tuple(opt[k] for k in ("faces", "side", "vertical_d", "tie"))
        if key in screened:
            continue
        counters["layouts"] += 1
        try:
            candidate = steel.layout(p, opt)
            review = checks.Review(name)
            checks.member(review, p, candidate, adj, base, p.get("fc", 28))
            checks.foundation(review, p, candidate, model["parts"], base)
            if any(r["state"] == "FUERA" for r in review.rows):
                continue
            ratio = local_check(candidate, p.get("fc", 28), ends)
            if ratio is None:
                continue
        except ValueError:
            continue
        screened.add(key)
        if not np.isfinite(ratio):
            continue
        best.append((kg(candidate), ratio, opt))
    ordered = sorted(best, key=lambda r: r[:2])
    return [o for _, _, o in ordered[:4]]


def dimensions(parts, scope, step, margin, fixed):
    """Least added gross column volume first. Search both transverse axes."""
    choices = [(0, {}, 0)]
    for growth in range(step, max(margin.values(), default=0) + 1, step):
        for x, y in ((growth, 0), (0, growth), (growth, growth)):
            dims = {n: (x, y) for n in scope if n not in fixed and margin[n] >= growth}
            if not dims:
                continue
            added = 0
            for n in dims:
                w, h, L = parts[n]["size"]
                added += L * ((w + x / 1000) * (h + y / 1000) - w * h)
            choices.append((added, dims, growth))
    return sorted(choices, key=lambda row: row[0])


def shape(model, cages, dims, fixed, neighbours):
    if not dims:
        return model, cages
    data = resize.geometry(model, dims, 0, column_steps=dims)
    original = {p["name"]: p for p in model["input"]["parts"]}
    for p in data["parts"]:
        n = p["name"]
        if p == original[n]:
            continue
        if n in fixed:
            raise ValueError(n + " · " + fixed[n])
        if n not in dims and not neighbours:
            raise ValueError(n + " · incluye las vigas contiguas")
    updated = resize.solve(data, model["format"])
    resize.check_topology(model, updated)
    vertical = [p for p in updated["parts"] if p["kind"] in geo.VERTICAL]
    for p in vertical:
        if p["name"] in dims and any(p is not q and wall_footing.overlaps(p, q) for q in vertical):
            raise ValueError(p["name"] + " · solape de piezas verticales")
    # Rebuild flush beam ends and anchorage before recovering section actions.
    _, rebuilt, _ = resize.trial(model, cages, set(dims), max(max(d) for d in dims.values()), 1, 0, updated)
    return updated, rebuilt


def describe(c):
    o = c["options"]
    return dict(
        x=c["width"],
        y=c["depth"],
        bars=len(c["bars"]),
        diameter=o["vertical_d"],
        tie=o["tie"],
        pitch=max(o[k] for k in ("start_pitch", "pitch", "end_pitch")),
        faces=o["faces"],
        side=o["side"],
        kg=round(kg(c), 2),
    )


def trace(model, updated, before, after, cages, new, selected, added):
    def end(report, n):
        r = max(
            (a for a in report["biaxial"] if a["host"] == n),
            key=lambda a: a["ratio"] if a["ratio"] is not None else float("inf"),
        )
        return dict(
            node=r["node"],
            case=r["case"],
            ratio=r["ratio"],
            Pu=r["Pu"],
            Mx=r.get("designX"),
            My=r.get("designY"),
        )

    return dict(
        addedGrossM3=round(added, 5),
        materialsBefore=quantities(model, cages),
        materialsAfter=quantities(updated, new),
        beforeDrift=max(drifts(before).values()),
        afterDrift=max(drifts(after).values()),
        columns=[
            dict(
                host=n,
                before=dict(describe(cages[n]), **end(before, n)),
                after=dict(describe(new[n]), **end(after, n)),
            )
            for n in sorted(selected)
        ],
    )


def optimize(
    model, cages, before, targets, step, max_growth, spent, fixed, neighbours, iteration, attempts
):
    """Compare coordinated section and steel proposals, returning only verified improvements."""
    if (
        model.get("fem")
        or model["input"].get("refinement")
        or any(p.get("openings") for p in model["parts"])
    ):
        return None, attempts, "El modelo local requiere su propia verificación de convergencia."
    scope = {n for n in targets if not any(cages[n]["options"][k] for k in ("starters", "lap", "physical"))}
    if not scope:
        return (
            None,
            attempts,
            "Conserva arranques y empalmes. Revisa la continuidad antes de redistribuir barras.",
        )
    parts = {p["name"]: p for p in model["parts"]}
    margin = {n: max_growth - spent[n] for n in scope}
    best = None
    counters = dict(layouts=0, sections=0)
    detail = "Sin jaula admisible dentro del catálogo y el margen de crecimiento."
    for added, dims, growth in dimensions(parts, scope, step, margin, fixed):
        if best and not best[0][0] and added > best[0][2] + 1e-9:
            break
        dx, dy = next(iter(dims.values()), (0, 0))
        label = f"Columnas · X +{dx} · Y +{dy} mm"
        yield iteration, attempts + 1, label
        try:
            updated, base = shape(model, cages, dims, fixed, neighbours)
            counters["sections"] += 1
            if not updated["result"].get("memberSpectrum"):
                raise ValueError("Falta recuperar el espectro.")
            design = frame_stability.design_model(updated, frame_stability.stories(updated))
            if design is None:
                raise ValueError("Estabilidad fuera del método simplificado.")
            demand = {}
            capacity.check(design, base, checks.Review, demands=demand)
        except (ValueError, np.linalg.LinAlgError) as error:
            detail = str(error)
            continue
        proposals = {}
        for p in updated["parts"]:
            n = p["name"]
            if n not in scope:
                continue
            choices = shortlist(updated, p, base, demand.get(n, {}), counters)
            while True:
                try:
                    next(choices)
                except StopIteration as done:
                    proposals[n] = done.value
                    break
                yield iteration, attempts + 1, label + " · " + n
        if any(not proposals[n] for n in dims):
            continue
        selected = {n for n, items in proposals.items() if items}
        for i in range(max(map(len, proposals.values()), default=0)):
            attempts += 1
            yield iteration, attempts, label + " · verificar conjunto"
            new = dict(base)
            try:
                for p in updated["parts"]:
                    n = p["name"]
                    if n in selected:
                        options = proposals[n]
                        new[n] = steel.layout(p, options[min(i, len(options) - 1)])
                if sum(count(c) for c in new.values()) > 30000:
                    raise ValueError("Más de 30 000 barras")
                report = checks.audit(updated, new)
                why = resize.rejection(before, report)
                if why:
                    detail = why
                    continue
                summary = report["summary"]
                if summary["biaxialOutside"] >= before["summary"]["biaxialOutside"]:
                    continue
                score = (
                    summary["biaxialOutside"],
                    summary["outside"],
                    added,
                    sum(kg(new[n]) for n in scope),
                    summary["maxBiaxial"],
                )
                if best is None or score < best[0]:
                    hosts = sorted(n for n in new if new[n] != cages[n])
                    record = trace(model, updated, before, report, cages, new, selected, added)
                    item = dict(
                        action=label,
                        hosts=hosts,
                        outside=summary["outside"],
                        pending=summary["pending"],
                        maxBiaxial=summary["maxBiaxial"],
                        columns=record,
                    )
                    best = score, updated, new, report, item, {n: growth for n in dims}
                if not summary["biaxialOutside"]:
                    break
            except (ValueError, np.linalg.LinAlgError) as error:
                detail = str(error)
    if best:
        best[4]["columns"].update(counters)
    return best, attempts, detail
