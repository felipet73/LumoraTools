"""Generate fixed-station Euler–circle–Euler alternatives without moving tangent tie-ins."""

import math

from .road_grade import check
from . import road_roll, road_widen as rw


def validate(p):
    check("truck" in p, "Activa el barrido antes de optimizar el eje.")
    a = p["alignment"]
    check(isinstance(a, dict), "Revisa las restricciones del eje.")
    if "project" in a:
        from . import road_project

        road_project.validate(a["project"])
    for key, low, high in (("jerk", 0.3, 1), ("step", 1, 50), ("shift", 0.01, 50)):
        x = a.get(key)
        check(
            type(x) in (int, float) and low <= x <= high, "Revisa el confort, paso y desplazamiento del eje."
        )


def trace(start, length, radius, turn, side):
    k = side / radius
    a = rw.advance(start, length, 0, k)
    b = rw.advance(a, turn * radius - length, k, k)
    return rw.advance(b, length, k, 0)


def fit(c, length):
    # Preserve arc length between fixed stations and the endpoint chord. For
    # symmetric ramps the displacement is along the heading bisector. Changing
    # the developed length H consumes (H-H0)/2 of each adjoining tangent.
    old = c["spiralIn"]
    check(abs(old - c["spiralOut"]) < 1e-6, "Se requieren transiciones simétricas para cambiar el eje.")
    turn = (c["pt"] - c["pc"] + old) / c["radius"]
    check(0.01 <= turn <= math.pi / 2, "Divide la región en curvas de 0,58 a 90 grados.")
    cosine = math.cos(turn / 2)

    def residual(radius, ramp):
        x, y, _ = trace((0, 0, 0), ramp, radius, turn, 1)
        return math.hypot(x, y) - (radius * turn + ramp) * cosine

    target = residual(c["radius"], old)
    low = (length + 1) / turn
    high = max(c["radius"] * 2, low * 2)
    if residual(low, length) > target or residual(high, length) < target:
        return None
    for _ in range(52):
        mid = (low + high) / 2
        if residual(mid, length) > target:
            high = mid
        else:
            low = mid
    r = (low + high) / 2
    half = (r * turn + length) / 2
    centre = (c["ts"] + c["st"]) / 2
    a = math.sqrt(length * r)
    return dict(
        ts=centre - half,
        pc=centre - half + length,
        pt=centre + half - length,
        st=centre + half,
        radius=r,
        side=c["side"],
        spiralIn=length,
        spiralOut=length,
        Ain=a,
        Aout=a,
    )


def pose(layout, pk):
    for start, end, k0, k1, frame in layout["segments"]:
        if pk <= end + 1e-7:
            d = pk - start
            return rw.advance(frame, d, k0, k0 + (k1 - k0) * d / (end - start))
    raise ValueError("Progresiva fuera del trazado.")


def layout(src, v, option):
    p = v["roll"]
    spec = p["alignment"]
    check(type(option) is int and 0 <= option < 5, "Revisa la alternativa del eje.")
    pks = [s["pk"] for s in src]
    frames = list(map(road_roll.frame, src))
    problems = []
    original = rw.recover(pks, frames, problems)
    check(not problems and original, "Faltan tangencias o curvas circulares reconocibles en el eje.")
    check(len(original) <= 12, "Divide el estudio en regiones de hasta 12 curvas.")
    controls = dict(
        option=option,
        segments=[],
        shift=0.0,
        source=[[c[k] for k in ("ts", "pc", "pt", "st", "radius", "side")] for c in original],
    )
    curves = []
    pk, frame = pks[0], frames[0]

    def add(end, k0=0, k1=0):
        nonlocal frame, pk
        if end > pk:
            controls["segments"].append([pk, end, k0, k1, list(frame)])
            frame = rw.advance(frame, end - pk, k0, k1)
            pk = end

    half = max(-src[0]["top"][0][0], src[0]["top"][-1][0])
    for c in original:
        step = spec["step"]
        # Re-evaluate runoff at the solved radius and widened width.
        length = max(p["minRun"], 1)
        for _ in range(16):
            candidate = fit(c, length)
            if not candidate:
                return None
            radius = candidate["radius"]
            truck = p["truck"]
            table = rw.tabular(radius, v["speed"], truck["roadClass"])
            width = rw.allowance(truck, radius, -src[0]["top"][0][0], src[0]["top"][-1][0], table)
            run = road_roll.design(radius, v, half + width / 2)["run"]
            shortt = (v["speed"] / 3.6) ** 3 / (spec["jerk"] * radius)
            minimum = max(shortt, run, p["minRun"], 30 if width else 0)
            requested = (math.ceil(minimum / step - 1e-9) + option) * step
            if length >= requested:
                break
            length = requested
        else:
            return None
        if candidate["ts"] <= pk or candidate["st"] >= pks[-1]:
            return None
        curves.append(candidate)
        k = c["side"] / radius
        add(candidate["ts"])
        add(candidate["pc"], 0, k)
        add(candidate["pt"], k, k)
        add(candidate["st"], k, 0)
    add(pks[-1])
    if (
        math.dist(frame[:2], frames[-1][:2]) > 0.005
        or abs(math.remainder(frame[2] - frames[-1][2], math.tau)) > 1e-6
    ):
        return None
    # Sample corresponding stations at <=1 m. Include all original survey points.
    n = math.ceil(pks[-1] - pks[0])
    check(1 <= n <= 6000, "Divide el eje en regiones de hasta 6000 m.")
    for s in pks + [pks[0] + i * (pks[-1] - pks[0]) / n for i in range(1, n)]:
        before = rw.point(pks, frames, {"curves": original}, s)
        gap = math.dist(before[:2], pose(controls, s)[:2])
        if gap > spec["shift"] + 1e-6:
            return None
        controls["shift"] = max(controls["shift"], gap)
    return controls, curves


def search(solve, src, v):
    choices = []
    best = None
    for option in range(5):
        trial = layout(src, v, option)
        if trial is None:
            choices.append(dict(option=option, complete=False, issues=["AXIS_FIT"]))
            continue
        result = solve(trial)
        report = result["grade"]["nevi"]
        choices.append(
            dict(
                option=option,
                complete=result["complete"],
                issues=report["issues"],
                cost=result["cost"],
                hours=result["hours"],
                shift=trial[0]["shift"],
                cut=sum(x["cut"] for x in result["parts"]),
                fill=sum(x["fill"] for x in result["parts"]),
                radii=[x["radius"] for x in trial[1]],
                lengths=[x["spiralIn"] for x in trial[1]],
            )
        )
        impacts = report.get("project", {})
        if impacts:
            if "works" in impacts:
                choices[-1]["works"] = {k: impacts["works"][k] for k in ("pipes", "walls", "stabilization")}
            choices[-1].update(
                costs=impacts["costs"],
                fs=impacts["fs"],
                conflicts=len(impacts["hits"]),
                area=sum(x["area"] for x in impacts["lots"] if x["use"] == "acquire"),
                covered=impacts["uncovered"] <= 0.01,
                delta=max(abs(x["dz"]) for x in result["grade"]["profile"]),
                evaluated=result["grade"]["evaluations"],
            )
        rank = (
            not result["complete"],
            len(report["issues"]),
            impacts.get("uncovered", 0) > 0.01,
            result["cost"],
            trial[0]["shift"],
        )
        if best is None or rank < best[0]:
            best = rank, result, option
    check(best, "No cabe una clotoide con estas tangencias y límite de desplazamiento. Revisa la región.")
    result = best[1]
    result["grade"]["alignment"] = dict(selected=best[2], choices=choices)
    return result
