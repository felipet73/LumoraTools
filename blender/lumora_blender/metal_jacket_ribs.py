"""Discrete per-station jacket design. N, mm, MPa. Preliminary screening only."""

from math import pi
import numpy as np
from . import metal_jacket_contact as contact

DEFAULTS = {"LIGHT": "ECONOMY", "BALANCED": "BALANCE", "RESERVE": "DAMAGE"}
GOALS = {*DEFAULTS.values(), "UNIFORM"}
STOCK = (12, 14, 16, 18, 20, 22, 24)
CLEAR = 60  # Study assumption, not a code minimum.


def uniform(n):
    return dict(depthMM=[200 + 160 * i for i in range(n)], thicknessMM=[24] * n)


def validate(plan, n):
    if (
        not isinstance(plan, dict)
        or plan.keys() != {"depthMM", "thicknessMM"}
        or any(
            not isinstance(v, list)
            or len(v) != n
            or any(type(a) not in (int, float) or not 0 < a <= 1e5 for a in v)
            for v in plan.values()
        )
    ):
        raise ValueError("Revisa las cotas y espesores del ensayo de nervios.")
    z, t = plan["depthMM"], plan["thicknessMM"]
    if any(b - a <= (u + v) / 2 for a, b, u, v in zip(z, z[1:], t, t[1:])):
        raise ValueError("Nervios superpuestos en el ensayo.")


def stiffness(t, k):
    return 1 / (1 / k + contact.flexibility(45, t))


def distribution(radius, t, pitches, k):
    """Pressure coefficients for axial load and resultant moment at outer
    radius. Solve separate equilibrium chains from the annular integrals.
    """
    spring = stiffness(t, k)
    D = np.diff(np.eye(len(t)), axis=0)
    K = 200000 * D.T @ (D / np.asarray(pitches)[:, None])

    def unit(power, scale):
        steel = scale * ((radius + 20) ** power - radius**power)
        concrete = scale * (radius**power - (radius - 45) ** power)
        return spring * np.linalg.solve(K * steel + np.diag(spring * concrete), np.eye(len(t))[0])

    return unit(2, pi), radius * unit(4, pi / 4)


def pressure(radius, t, pitches, k, axial, moment):
    a, b = distribution(radius, t, pitches, k)
    return np.outer(abs(axial), a) + np.outer(moment, b)


def checks(p, t, fy, fu, fc):
    return (
        p / (0.75 * 0.85 * 0.6 * fc),
        3 * p * 45**2 / (0.9 * fy * np.square(t)),
        p * 45 / t / (0.75 * 0.6 * min(fu, 490)),
    )


def choose(goal, radius, n, fc, fy, fu, T, w):
    """Bounded coordinate search, two starts. Keep the sleeve envelope,
    first station, projection and number of ribs. Do not tune concrete.
    """
    if goal not in GOALS:
        raise ValueError("Objetivo de nervios desconocido.")
    p = contact.sensitivity(fc)
    N = T.sum(1)
    M = np.linalg.norm(T @ w, axis=1)
    mean = (
        1.25
        * (
            N / (pi * (radius**2 - (radius - 45) ** 2))
            + 4 * M * radius / (pi * (radius**4 - (radius - 45) ** 4))
        )
        / n
    )
    baseline = (24,) * n + (160,) * (n - 1)
    scores = {}

    def score(x):
        if x in scores:
            return scores[x]
        t = np.asarray(x[:n])
        pitch = np.asarray(x[n:])
        if np.any(pitch < (t[:-1] + t[1:]) / 2 + CLEAR):
            return (np.inf, np.inf)
        peaks = pressure(radius, t, pitch, p["stiffnessMPaMM"], N, M).max(axis=0)
        dc = max(float(v.max()) for v in checks(np.maximum(mean.max(), peaks), t, fy, fu, fc))
        ratio = peaks / p["crackMPa"]
        spread = float(np.std(ratio))
        excess = float(np.square(np.maximum(0, ratio - 1)).sum())
        mass = float(t.mean() / 24)
        variance, damage, weight = {
            "DAMAGE": (0.1, 3, 0.025),
            "BALANCE": (0.85, 1, 0.04),
            "ECONOMY": (0.1, 0.6, 0.55),
            "UNIFORM": (0, 0, 0),
        }[goal]
        scores[x] = (
            max(0.0, dc - 1),
            float(ratio.max() + variance * spread + damage * excess + weight * mass),
        )
        return scores[x]

    score(baseline)
    if goal != "UNIFORM":
        for seed in (baseline, (12,) * n + (72,) * (n - 1)):
            x = seed
            for _ in range(5):
                start = x
                for idx in range(len(x)):
                    # Include the minimum clear step for the two actual plates.
                    i = idx - n
                    values = (
                        STOCK if idx < n else (CLEAR + (x[i] + x[i + 1]) // 2, 80, 84, 96, 112, 128, 144, 160)
                    )
                    x = min([x] + [x[:idx] + (v,) + x[idx + 1 :] for v in values], key=score)
                if start == x:
                    break
    best = min(scores, key=scores.get)
    # Do not replace a stock detail with an overstressed alternative.
    if scores[best][0] > 0:
        best = baseline
    return dict(depthMM=np.cumsum([200, *best[n:]]).tolist(), thicknessMM=list(best[:n])), len(scores)


def place(data, plan, h, goal, trials, fc):
    rings = [v for v in data["pieces"] if v["kind"] == "Nervio"]
    n = len(rings)
    validate(plan, n)
    t = np.array(plan["thicknessMM"])
    z = np.array(plan["depthMM"])
    gaps = np.diff(z) - (t[:-1] + t[1:]) / 2
    if gaps.min() < CLEAR or z[0] != 200 or z[-1] > 200 + 160 * (n - 1) or any(v not in STOCK for v in t):
        raise ValueError("El detalle excede la reserva de la camisa o la separación libre.")
    original = sum(v["kg"] * 24 / v["height"] for v in rings)
    for q, d, b in zip(rings, z, t, strict=True):
        q["xyz"][2] = float(-h - d)
        q["kg"] *= float(b) / q["height"]
        q["height"] = int(b)
    data["routing"]["ribStudy"] = dict(
        goal=goal,
        trials=trials,
        schedule=plan,
        changed=plan != uniform(n),
        gapMM=float(min(gaps)),
        kg=sum(v["kg"] for v in rings),
        originalKg=original,
        stations=stations(plan, contact.sensitivity(fc)["stiffnessMPaMM"]),
    )


def stations(plan, k):
    z = plan["depthMM"]
    t = plan["thicknessMM"]
    return [
        dict(depthMM=d, thicknessMM=t[i], pitchMM=d - z[i - 1] if i else 0, effectiveMPaMM=float(v))
        for i, (d, v) in enumerate(zip(z, stiffness(t, k), strict=True))
    ]


def metrics(result):
    return dict(
        peakMPa=max(result["peakMPa"], result["reverseMPa"]),
        **{k: result[k] for k in ("rangeMPa", "cracked", "loss", "setMM", "slipMM")},
    )


def improves(before, after):
    return all(after[k] <= v + 1e-8 for k, v in before.items()) and any(
        after[k] < v - 1e-8 for k, v in before.items()
    )


def compare(detail, plan, mesh, forces, points, cases, demand, fc, limit):
    model = contact.Sleeve(
        detail["pileDMM"] / 2, detail["ribs"], contact.MESH[mesh], dict(detail, schedule=plan)
    )
    history = [dict(low=demand["fromCase"], high=demand["toCase"], cycles=3)]
    result, _ = contact.analyse(
        model, model.target(forces, points), cases, contact.sensitivity(fc), history, limit
    )
    return metrics(result)


def optimise(data, goal, radius, fc, fy, fu, T, gamma, h, cases, mesh):
    from .metal_jacket_cycles import DETAIL, envelope

    n = data["count"]
    w = data["w"]
    plan, trials = choose(goal, radius, n, fc, fy, fu, T, w)
    base = uniform(n)
    detail = dict(DETAIL, pileDMM=2 * radius, ribs=n)
    # All rib self-weight is coaxial. Include it with its actual sign.
    pts = np.vstack((w, [v["xyz"][:2] - data["center"] for v in data["pieces"]]))

    def loads():
        return np.column_stack((T, -9.81 * np.outer(gamma, [v["kg"] for v in data["pieces"]])))

    demand = envelope(loads(), pts, radius, n, cases)

    def screen(candidate):
        place(data, candidate, h, goal, trials, fc)
        return compare(detail, candidate, mesh, loads(), pts, cases, demand, fc, 0.75 * 0.85 * 0.6 * fc)

    try:
        before = screen(base)
        if plan != base:
            after = screen(plan)
            if improves(before, after):
                return
            # If the affected region spread, move the downstream group away
            # from the last originally damaged station and retest the history.
            cut = before["cracked"]
            if 0 < cut < n:
                z = plan["depthMM"]
                for step in (128, 160):
                    delta = step - z[cut] + z[cut - 1]
                    if delta <= 0:
                        continue
                    trials += 1
                    shifted = dict(plan, depthMM=z[:cut] + [v + delta for v in z[cut:]])
                    after = screen(shifted)
                    if improves(before, after):
                        return
        reason = "Sin mejora simultánea admisible en los indicadores del contacto."
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
        reason = "No se pudo contrastar la alternativa. " + str(exc)
    place(data, base, h, goal, trials, fc)
    if goal != "UNIFORM":
        data["routing"]["ribStudy"]["reason"] = reason


def review(study, report, row, site, forces, points, cases, mesh, fc, limit):
    """Final frame and weights supersede the preliminary sizing forces.
    Compare both layouts under a common *illustrative* material model.
    Never transfer a qualification between geometries.
    """
    report["study"] = info = dict(study)
    cyclic = row["cyclic"]
    plan = study["schedule"]
    detail = cyclic["detail"]
    if not report.get("rings"):
        return
    params = site["contact"]["parameters"]
    k = params["stiffnessMPaMM"]
    info["stations"] = stations(plan, k)
    # Radial Gauss stations do not sample the extreme fibre. An elastic
    # first-crack indicator at the *continuous* outer radius protects
    # against an artificial "zero damage" due to angular/radial sampling.
    edge = pressure(
        detail["pileDMM"] / 2,
        plan["thicknessMM"],
        np.diff(plan["depthMM"]),
        k,
        forces.sum(1),
        np.linalg.norm(forces @ points, axis=1),
    ).max(axis=0)
    for station, v in zip(info["stations"], edge, strict=True):
        station["edgeMPa"] = float(v)
    info.update(
        edgeMPa=float(edge.max()),
        thresholdMPa=params["crackMPa"],
        edgeWarning=bool(edge.max() >= params["crackMPa"] and not report["cracked"]),
    )
    if info["edgeWarning"] and report["status"] == "COVERED":
        report.update(
            status="INCOMPLETE", reason="Refinar el contacto en el borde antes de aceptar el bloque."
        )
    try:
        if report["sensitivity"]:
            after = metrics(report)
        else:
            after = compare(detail, plan, mesh, forces, points, cases, cyclic, fc, limit)
        ref = forces.copy()
        for j, v in enumerate(site["pieces"], start=len(site["xy"])):
            if v["kind"] == "Nervio":
                ref[:, j] *= 24 / v["height"]
        before = compare(detail, uniform(row["ribs"]), mesh, ref, points, cases, cyclic, fc, limit)
        info.update(before=before, after=after)
        if info["changed"] and not improves(before, after):
            info["reason"] = "La mejora no se confirmó con las cargas finales. Revisar el detalle."
            report["status"] = "EXCEEDED"
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
        info["reason"] = str(exc)
        report["status"] = "UNSTABLE"
    # Check individual plates and weld roots against actual nonlinear peaks too.
    peaks = np.array([v["peakMPa"] for v in report["rings"]])
    _, rib, weld = checks(np.maximum(peaks, edge), np.array(plan["thicknessMM"]), info["fy"], info["fu"], fc)
    info.update(ribDC=float(rib.max()), weldDC=float(weld.max()))
    if max(info["ribDC"], info["weldDC"]) > 1:
        report.update(status="EXCEEDED", reason="El nervio o la soldadura supera el límite preliminar.")
