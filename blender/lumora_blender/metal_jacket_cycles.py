"""Reversible jacket-to-concrete contact. N, mm, MPa.

The calculated static envelope is a conservative two-face test requirement.
Only the project can specify cycles and supply a qualifying reversed test.
"""

from math import pi, isclose, atan2, degrees
import numpy as np
from . import metal_cyclic as cycles, metal_jacket_contact as contact, metal_jacket_ribs as design

DETAIL = dict(wallMM=20, ribMM=45, thicknessMM=24, pitchMM=160, firstMM=200)


def template():
    # The optional test represents a *single* fully reversed constant block.
    return dict(gapMM=5, tests={}, contact={})


def validate(config, names):
    if not isinstance(config, dict) or set(config) not in (set(template()), {"gapMM", "tests"}):
        raise ValueError("Revisa la configuración de las camisas.")
    cycles.number(config["gapMM"], 2, 50)
    records = config["tests"]
    if not isinstance(records, dict) or not records.keys() <= set(names):
        raise ValueError("El ensayo de camisa no corresponde a un apoyo.")
    for test in records.values():
        labels = ("report", "protocol", "requiredProtocol", "demandSource", "detailReference")
        counts = ("ribs", "requiredCycles", "testedCycles")
        values = ("pileDMM", "fcMPa", "positiveMPa", "reverseMPa", "rangeMPa", "residualMPa", "slipLimitMM")
        if (
            not isinstance(test, dict)
            or test.keys() - {"schedule"} != set(labels + counts + values + ("slipMM",)) | DETAIL.keys()
        ):
            raise ValueError("Ficha cíclica de camisa incompleta.")
        for k in labels:
            cycles.label(test[k])
        for k in counts:
            if type(test[k]) is not int or not 1 <= test[k] <= 10**8:
                raise ValueError("Revisa ciclos y nervios del ensayo.")
        if "schedule" in test:
            design.validate(test["schedule"], test["ribs"])
        for k in (*values, *DETAIL):
            cycles.number(test[k], 1e-8, 1e5)
        cycles.number(test["slipMM"], 0, 1e5)
        if test["rangeMPa"] > test["positiveMPa"] + test["reverseMPa"]:
            raise ValueError("El rango ensayado supera los extremos del ensayo.")

    contact.validate(config)


def envelope(forces, xy, radius, ribs, cases):
    """Exact same-fibre range of p(theta)=a+b cos(theta)+c sin(theta).
    Include zero and signed self-weight. A negative pressure engages the
    opposite rib face. Never combine the maximum moments of two load cases.
    """
    if radius <= DETAIL["ribMM"] or ribs <= 0 or len(forces) != len(cases) or not len(cases):
        raise ValueError("Geometría o estados de camisa inválidos.")
    inner = radius - DETAIL["ribMM"]
    area = pi * (radius**2 - inner**2)
    inertia = pi * (radius**4 - inner**4) / 4
    coeff = 1.25 / ribs * np.column_stack((forces.sum(1) / area, (forces @ xy) * radius / inertia))
    if not np.isfinite(coeff).all():
        raise ValueError("Solicitación no finita en la camisa.")
    coeff = np.vstack((coeff, np.zeros(3)))
    labels = [*cases, "Descarga"]
    moment = np.hypot(coeff[:, 1], coeff[:, 2])
    pos = coeff[:, 0] + moment
    rev = moment - coeff[:, 0]
    # Maximise over angle analytically, in bounded batches to limit memory.
    best = -1
    for start in range(0, len(coeff), 64):
        delta = coeff[start : start + 64, None, :] - coeff
        sweep = delta[:, :, 0] + np.hypot(delta[:, :, 1], delta[:, :, 2])
        i, j = np.unravel_index(sweep.argmax(), sweep.shape)
        if sweep[i, j] > best:
            best = float(sweep[i, j])
            a, b = start + i, j
    _, dx, dy = coeff[a] - coeff[b]
    theta = atan2(dy, dx)
    direction = np.array([1, np.cos(theta), np.sin(theta)])
    return dict(
        positiveMPa=float(pos.max()),
        reverseMPa=float(rev.max()),
        rangeMPa=best,
        positiveCase=labels[pos.argmax()],
        reverseCase=labels[rev.argmax()],
        fromCase=labels[b],
        toCase=labels[a],
        angleDeg=degrees(theta) % 360,
        fromMPa=float(coeff[b] @ direction),
        toMPa=float(coeff[a] @ direction),
        areaMM2=area,
        states=len(cases),
    )


def check(demand, diameter, fc, ribs, test=None, schedule=None):
    detail = dict(pileDMM=diameter, fcMPa=fc, ribs=ribs, **DETAIL)
    if schedule is not None:
        detail["schedule"] = schedule
    out = dict(**demand, detail=detail, status="NO_TEST", approved=False)
    if not test:
        return out
    out.update(
        report=test["report"], requiredCycles=test["requiredCycles"], testedCycles=test["testedCycles"]
    )
    mismatch = [k for k, v in detail.items() if k != "schedule" and not isclose(test[k], v, rel_tol=1e-8)]
    if test.get("schedule") != schedule:
        mismatch.append("schedule")
    if test["protocol"] != test["requiredProtocol"]:
        mismatch.append("protocol")
    if mismatch:
        return dict(out, status="MISMATCH", mismatch=mismatch)
    # A fully reversed test must bound the demand on BOTH faces. No
    # extrapolation to a different detail or more cycles, no fatigue credit.
    ratios = {k: demand[k] / test[k] for k in ("positiveMPa", "reverseMPa", "rangeMPa")}
    ratios.update(
        cycles=test["requiredCycles"] / test["testedCycles"],
        residual=max(demand["positiveMPa"], demand["reverseMPa"]) / test["residualMPa"],
        slip=test["slipMM"] / test["slipLimitMM"],
    )
    maximum = max(ratios.values())
    return dict(
        out,
        status="COVERED" if maximum <= 1 else "EXCEEDED",
        ratios=ratios,
        dc=maximum,
        control=max(ratios, key=ratios.get),
    )


def review(best, cases, r, cage):
    config = r.get("_jacketStudy", template())
    s = best["summary"]
    for site, row in zip(best["details"], s["rows"], strict=True):
        name = site["name"]
        center = np.array(r["ref"][name]["xy"])
        seat = next(q for q in cage["rows"] if q["name"] == row["pile"])
        fc = min(seat["fcMPa"], r["assumptions"]["fcMPa"])
        pieces = site["pieces"]
        points = np.vstack((site["xy"], [v["xyz"][:2] - center for v in pieces]))
        weight = np.outer(site["deadFactors"], [v["kg"] for v in pieces]) * 9.81
        forces = np.column_stack((np.array(site["tensionsKN"]) * 1000, -weight))
        demand = envelope(forces, points, r["pileD"] / 2, row["ribs"], cases)
        # Static bearing screen is distinct from cyclic test coverage.
        demand["contactDC"] = max(demand["positiveMPa"], demand["reverseMPa"]) / (0.75 * 0.85 * 0.6 * fc)
        study = row.get("ribStudy")
        row["cyclic"] = check(
            demand,
            r["pileD"],
            seat["fcMPa"],
            row["ribs"],
            config["tests"].get(name),
            study["schedule"] if study else None,
        )
        if "contactMesh" in r["layout"]:
            row["cyclic"]["nonlinear"] = contact.screen(
                row,
                site,
                forces,
                points,
                cases,
                r["layout"]["contactMesh"][name],
                config,
                0.75 * 0.85 * 0.6 * fc,
            )
            if study:
                design.review(
                    study,
                    row["cyclic"]["nonlinear"],
                    row,
                    site,
                    forces,
                    points,
                    cases,
                    r["layout"]["contactMesh"][name],
                    seat["fcMPa"],
                    0.75 * 0.85 * 0.6 * fc,
                )
    rows = s["rows"]
    if "contactMesh" in r["layout"]:
        s["pendingContact"] = sum(a["cyclic"]["nonlinear"]["status"] != "COVERED" for a in rows)
    s.update(
        minGapMM=min(v["minGapMM"] for v in rows),
        requiredMM=config["gapMM"],
        pendingFits=sum(v["shortfallMM"] > 0 for v in rows),
        pendingCycles=sum(
            v["cyclic"]["status"] != "COVERED"
            or v["cyclic"]["contactDC"] > 1
            or v["cyclic"].get("nonlinear", {}).get("status", "COVERED") != "COVERED"
            for v in rows
        ),
        projectFit="_jacketStudy" in r,
    )
