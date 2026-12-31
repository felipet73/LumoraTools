"""Story stability for the solved linear frame. kN, m, unfactored basic actions.

NEC-SE-DS 6.3.8 and ACI 318S-14 6.6.4. The reference solution used for
external comparison is immutable. Magnifiers act only on lateral responses.
"""

from math import isfinite

import numpy as np


def magnifiers(q, qu):
    if not all(isfinite(x) and x >= 0 for x in (q, qu)):
        return None
    # Include NEC's two boundary values in the amplification interval.
    if q > 0.30 or qu > 1 / 3:
        return None
    return max(1 / (1 - q) if q >= 0.10 else 1.0, 1 / (1 - qu) if qu > 0.05 else 1.0)


def gravity_above(model, floors):
    """Cumulative unfactored actions for both static and spectral stability."""
    nodes = model["nodes"]
    # The solver already assigns dead weight (including nodal extras and
    # half-column weights) to each level. Reintegrate live and roof actions
    # on the horizontal members, including models saved before version 0.64.
    gravity = {f["z"]: np.array([f["dead"], 0.0, 0.0, 0.0, 0.0]) for f in floors}
    for cell in model.get("shells", []):
        if cell.get("plane","XY") == "XY":
            z = nodes[cell["nodes"][0]]["xyz"][2]
            if z in gravity:
                gravity[z][1:] += np.asarray(cell["loads"][1:])*cell["dx"]*cell["dy"]
    for b in model["bars"]:
        if b["axis"] == 2 or b["end"][2] not in gravity:
            continue
        for a, z, q in b["intervals"]:
            gravity[b["end"][2]][1:] += (z - a) * np.asarray(q)[:, 1:].mean(axis=0)
    return np.cumsum([gravity[f["z"]] for f in floors][::-1], axis=0)[::-1]


def stories(model):
    result = model.get("result", {})
    floors = result.get("floors", [])
    if not floors:
        return []
    nodes = model["nodes"]
    rows = []
    base = min(n["xyz"][2] for n in nodes)
    cumulative = gravity_above(model, floors)
    for k, key in enumerate(("EX", "EY", "WX", "WY")):
        if k < 2 and not result["seismic"]:
            continue
        axis = k % 2
        source = "wind" if k >= 2 else "earthquake"
        loads = [sum(nodes[j][source][axis] for j in f["ids"]) for f in floors]
        if not any(nodes[j][source][axis] for f in floors for j in f["ids"]):
            continue
        cases = {
            label: np.asarray(case)
            for label, case in result["cases"].items()
            if label[0].isdigit() and case[k + 5]
        }
        if not cases:
            continue
        prev = 0.0
        last = base
        for i, f in enumerate(floors):
            h = f["z"] - last
            u = sum(nodes[j]["displacements"][axis][5 + k] * s for j, s in zip(f["ids"], f["shares"]))
            delta = abs(u - prev)
            last, prev = f["z"], u
            v = abs(sum(loads[i:]))
            p = float(sum(cumulative[i][:3]))
            pu, case = max((float(cumulative[i] @ a[:5]), label) for label, a in cases.items())
            valid = v > 1.0e-9 and h > 0
            q = p * delta / (v * h) if valid and k < 2 else None
            qu = pu * delta / (v * h) if valid else None
            factor = magnifiers(q or 0.0, qu) if valid else None
            drift = f["xy"[axis]]["drift"] * factor if k < 2 and factor else None
            rows.append(
                dict(
                    level=i + 1,
                    z=f["z"],
                    action=key,
                    height=h,
                    P=p,
                    Pu=pu,
                    case=case,
                    V=v,
                    delta=delta,
                    Qi=q,
                    Qaci=qu,
                    factor=factor,
                    drift=drift,
                )
            )
    return rows


def design_model(model, rows):
    """Envelope the magnifier for each action over all stories, preserving equilibrium."""
    from .frame_design import augment

    if not rows:
        return augment(model)
    factors = np.ones(9)
    for r in rows:
        if r["factor"] is None:
            return None
        j = model["result"]["basis"].index(r["action"])
        factors[j] = max(factors[j], r["factor"])
    return augment(dict(
        model, bars=[dict(b, actions=(np.asarray(b["actions"]) * factors).tolist()) for b in model["bars"]]
    ))
