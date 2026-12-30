"""Spatial section demands. Keep signed modal ordinates until after section recovery."""

from itertools import product
import numpy as np

from . import frame_stability
from .frame_nec import SIGNS, DRIFT_LIMIT


def drifts(result):
    rows = result.get("nec", {}).get("combined", {}).get("CQC", {}).get("srss", [])
    return [(i, a, row[a]["drift"]) for i, row in enumerate(rows, 1) for a in "xy"]


def coefficients(actions, rho):
    """Eight products per segment suffice because modal inertia acts at nodes."""
    weighted = actions @ rho
    var = (weighted * actions).sum(axis=-1)
    cross = (weighted[:, [2, 1]] * actions[:, [4, 5]]).sum(axis=-1)
    return np.column_stack((var, cross))


def amplitude(data, x):
    # In local axes My(x)=My(0)+x Vz, Mz(x)=Mz(0)-x Vy.
    var = np.array(data["coeff"])
    var[:, 4] += x * x * var[:, 2] + 2 * x * var[:, 6]
    var[:, 5] += x * x * var[:, 1] - 2 * x * var[:, 7]
    return orthogonal(var[:, :6])


def orthogonal(var):
    return np.sqrt(np.maximum(var[:2].max(axis=0), 0) + np.maximum(var[2:].max(axis=0), 0))


def recover(model, nec, peaks, solve_xy, elements, panels):
    result = model["result"]
    bars = model["bars"]
    floors = result["floors"]
    gravity = frame_stability.gravity_above(model, floors)
    factors = [v[:5] for k, v in result["cases"].items() if k[0].isdigit() and (v[5] or v[6])]
    if not factors or not bars or "5 EX+" not in result["cases"] or "7 EX+" not in result["cases"]:
        raise ValueError("Faltan las combinaciones sísmicas o las barras")
    pu = (gravity @ np.array(factors).T).max(axis=1)
    upper = {(b["name"], b["i"]): i for i, b in enumerate(bars) if b.get("wall")}
    walls = [(i, upper.get((b["name"], b["j"]))) for i, b in enumerate(bars) if b.get("wall")]
    coeff, jumps, magnifiers = [], [], {}
    for key in SIGNS:
        scale2 = 1.0
        for i, row in enumerate(nec["cases"][key]["rows"]):
            q = row["CQC"]
            if q["factor"] is None:
                raise ValueError(f"{key} · revisa la estabilidad del piso {i+1}")
            qu = float(pu[i] * q["firstDrift"] / q["firstShear"])
            mag = frame_stability.magnifiers(q["q"], qu)
            if mag is None:
                raise ValueError(f"{key} · índice ACI fuera de rango en piso {i+1}")
            scale2 = max(mag, scale2)
        magnifiers[key] = scale2
        loads, rho, scale = peaks[key]["modal"]
        actions = np.empty((len(bars), 6, len(rho)))
        for start in range(0, len(rho), 16):
            sl = slice(start, start + 16)
            u = solve_xy(loads[:, sl] * (scale * scale2))
            for i, (dof, k, t, _) in enumerate(elements):
                actions[i, :, sl] = -k[:6] @ (t @ u[dof])
        coeff.append(coefficients(actions, rho))
        shear = actions[:, 1:3].copy()
        for i, j in walls:
            if j is not None:
                shear[i] -= actions[j, 1:3]
        jumps.append(((shear @ rho) * shear).sum(axis=-1))
    if not np.isfinite(coeff).all() or not np.isfinite(jumps).all():
        raise ValueError("Respuesta modal no finita")
    table = [dict(coeff=c.tolist()) for c in np.stack(coeff, axis=1)]
    transfer = orthogonal(np.asarray(jumps))
    for i, _ in walls:
        table[i]["jump"] = transfer[i].tolist()
    # Plane-stress membranes are designed separately. Their weak-axis line
    # cannot represent the in-plane pier forces at an opening.
    excluded = panels | {p["name"] for p in model["parts"] if p.get("openings")}
    for i, b in enumerate(bars):
        if b["name"] in excluded:
            table[i] = None

    def count(kind):
        return len(
            {
                b["name"]
                for b in bars
                if b["name"] not in excluded
                and ("walls" if b.get("wall") else "columns" if b["axis"] == 2 else "beams") == kind
            }
        )

    rows = nec["combined"]["CQC"]["srss"]
    values = [(r[a]["drift"], i, a.upper()) for i, r in enumerate(rows, 1) for a in "xy"]
    peak, level, axis = max(values)
    return (
        dict(
            active=bool(model.get("input", {}).get("spectralDesign")),
            beams=count("beams"),
            columns=count("columns"),
            walls=count("walls"),
            excluded=len(excluded),
            segments=sum(c is not None for c in table),
            factors=magnifiers,
            drift=peak,
            level=level,
            axis=axis,
            limit=DRIFT_LIMIT,
            outside=sum(v > DRIFT_LIMIT for v, _, _ in values),
        ),
        table,
    )


def seismic(v):
    return bool(v[5] or v[6] or (len(v) > 9 and v[9]))


def augment(model):
    """Add conservative section bounds to the design copy only, never to solver basis/exports."""
    if not model.get("input", {}).get("spectralDesign"):
        return model
    result = model.get("result", {})
    table = result.get("memberSpectrum")
    if not table or len(table) != len(model["bars"]):
        return model
    cases = {key: list(v) + [0] * 6 for key, v in result["cases"].items()}
    for group in ("5", "7"):
        gravity = cases[group + " EX+"][:5]
        # All eight axial/biaxial corners. Both signs of each shear
        # are covered independently of axial force. Bounds are not histories.
        for p, y, z in product((-1, 1), repeat=3):
            tag = "".join("+" if sign > 0 else "-" for sign in (p, y, z))
            cases[f"{group} CQC {tag}"] = gravity + [0] * 4 + [p, z, y, p, y, z]
    return dict(
        model,
        result=dict(result, cases=cases),
        bars=[dict(b, spectral=data) for b, data in zip(model["bars"], table)],
    )


def stations(result, bars):
    """Inspection samples only. Strength checks independently recover the physical section."""
    return [
        None if not data else [amplitude(data, b["length"] * t).tolist() for t in (0, 0.5, 1)]
        for b, data in zip(bars, result.get("memberSpectrum", ()))
    ]


def correction(model):
    change = model.get("resize", {})
    before = change.get("before", {}).get("maxSpectralDrift")
    after = change.get("after", {})
    if before is None or after.get("maxSpectralDrift") is None:
        return None
    return dict(
        before=before,
        after=after["maxSpectralDrift"],
        attempts=change["attempts"],
        missing=after["missing"],
        pending=after["pending"],
        outside=after["outside"],
        steps=[h["action"] for h in change["history"]],
        columnStudies=[h["columns"] for h in change["history"] if "columns" in h],
        stop=change["stop"],
    )
