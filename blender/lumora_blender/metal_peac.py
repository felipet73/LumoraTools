"""Capacity mechanisms for concentric X braces. N, mm, MPa, LRFD.
NEC-SE-AC 6.2, 7.5 and 8.2. AISC 341-10 F2.3, NIST GCR 13-917-24 §4.4.
"""

from itertools import product
from math import pi

import numpy as np

from . import metal_brace as tube, metal_member as steel


def demands(d):
    """Keep the NEC connection force separate from the expected frame force."""
    fy = tube.RY * tube.FY
    fe = pi**2 * steel.E / d["slender"] ** 2
    fcre = fy * 0.658 ** (fy / fe) if fy / fe <= 2.25 else 0.877 * fe
    peak = min(d["expectedT"], 1.14 * fcre * d["area"])
    d.update(
        buckling=peak,
        post=0.30 * peak,
        transferT=max(d["expectedT"], d["tension"]),
        transferC=max(d["expectedC"], 1.1 * peak, d["compression"]),
    )


def mechanism(rows, nodes, fixed, axis, sign, post):
    """Place the balanced pairs of end forces on the bare frame.
    The floor collector injects the change in story shear, split equally at
    the two ends of each bay. Do not balance away the forces at fixed feet.
    """
    out = np.zeros((len(nodes), 6))
    for a, b in zip(rows[::2], rows[1::2]):
        if a["axis"] != "XY"[axis]:
            continue
        V = 0.0
        for d in (a, b):
            i, j = d["i"], d["j"]
            u = np.subtract(nodes[j], nodes[i]) / d["length"]
            force = d["expectedT"] if u[axis] * sign > 0 else -d["post" if post else "buckling"]
            out[i, :3] += force * u
            out[j, :3] -= force * u
            V += force * u[axis]
        for d in (a, b):
            out[d["j"], axis] += V / 2
            if d["i"] not in fixed:
                out[d["i"], axis] -= V / 2
    return out.ravel()


def patterns(model, F):
    rows = model["braces"]
    nodes = model["nodes"]
    axes = sorted({"XY".index(d["axis"]) for d in rows})
    for d in rows:
        demands(d)
        # Retain brace dead load when the truss stiffness is removed.
        for i in (d["i"], d["j"]):
            F[6 * i + 2, 0] -= d["kg"] * 9.80665 / 2
    # NEC-SE-CG combinations 5 and 7 with mechanism forces in place of E.
    D, L, _, S = np.eye(F.shape[1])[:4]
    gravity = [("5", 1.2 * D + L + 0.2 * S), ("7", 0.9 * D)]
    loads = {}
    for axis, sign, post in product(axes, (-1, 1), (False, True)):
        key = "XY"[axis] + ("+" if sign > 0 else "-") + ("P" if post else "C")
        loads[key] = mechanism(rows, nodes, model["fixed"], axis, sign, post)
    patterns = list(loads.items())
    # Include simultaneous full mechanisms for columns shared by both systems.
    for x, y in product([k for k in loads if k.startswith("X")], [k for k in loads if k.startswith("Y")]):
        for a, b in ((1, 1), (1, 0.3), (0.3, 1)):
            label = ("" if a == 1 else "0.3") + x + " " + ("" if b == 1 else "0.3") + y
            patterns.append((label, a * loads[x] + b * loads[y]))
    for g, coef in gravity:
        for label, e in patterns:
            yield f"CP{g} {label}", coef, F @ coef + e


def column(m, e, o):
    """Concurrent strength states, separate from the elastic design envelope."""
    cap = m["cap"]
    d, b, w, t = m["section"]
    fy = steel.GRADES[o["grade"]][0]
    H = 0.0
    C = T = 0.0
    case = ccase = tcase = ""
    forces = []
    for label, x, n, mx, my, v, h, tor in e["actions"]:
        if not label.startswith("CP"):
            continue
        if n > C:
            C, ccase = n, label
        if -n > T:
            T, tcase = -n, label
        p = abs(n) / (cap["phiPc"] if n >= 0 else cap["phiPt"])
        f = abs(mx) / cap["phiM"] + abs(my) / m["weak"]
        usage = p + 8 * f / 9 if p >= 0.2 else p / 2 + f
        if usage > H or not case:
            H = usage
            case = label
            forces = [n, mx, my, v, h, tor]
    if not case:
        return None
    # NEC 6.2 axial check with K = 1, in addition to specified end conditions.
    ref = steel.capacities(m["section"], m["length"], dict(o, kx=1, ky=1))
    checks = {
        "H1 biaxial": H,
        "Compresión K=1": C / ref["phiPc"],
        "Tracción": T / ref["phiPt"],
        **steel.seismic_limits((d, b, w, t), cap["A"], fy, C),
    }
    governing = max(checks, key=checks.get)
    return dict(
        name=m["name"],
        node=m["i"],
        case=case,
        actions=forces,
        compression=C,
        tension=T,
        pc=ref["phiPc"],
        pt=ref["phiPt"],
        h1=H,
        peak=max(checks.values()),
        critical=governing,
        governingCase=case
        if governing == "H1 biaxial"
        else tcase
        if governing == "Tracción"
        else ccase or "Geometría",
    )


def support(col, entry, rows, nodes, o):
    """Additional 7.5 component envelope, NOT a simultaneous model reaction.
    Sum column actions and direct brace actions once. Use absolute component
    bounds rather than allowing brace and column extremes to cancel.
    """
    d, b, w, t = col["section"]
    fy = steel.GRADES[o["grade"]][0]
    ry = 1.3 if o["grade"] == "A36" else 1.1
    Z = [col["cap"]["Zx"], (2 * t * b * b + (d - 2 * t) * w * w) / 4]
    if col["web"]:
        Z.reverse()
    # At i the local actions map to global XYZ via the member basis.
    local = np.array([[n, h, v, tor, mx, -my] for _, x, n, mx, my, v, h, tor in entry["actions"] if x == 0])
    R = entry["T"][:3, :3]
    actions = np.hstack((local[:, :3] @ R, local[:, 3:] @ R))
    colmax = np.abs(actions).max(0)
    shear = [min(colmax[k], 2 * ry * fy * Z[k] / col["length"]) for k in range(2)]
    flex = [min(colmax[3 + k], 1.1 * ry * fy * Z[1 - k]) for k in range(2)]
    # Retain the full computed column actions, even above the plastic minimum.
    direct = np.zeros(6)
    down = max(0.0, float(actions[:, 2].max()))
    up = max(0.0, float(-actions[:, 2].min()))
    for row in rows:
        if row["i"] != col["i"]:
            continue
        u = np.abs(np.subtract(nodes[row["j"]], nodes[row["i"]]) / row["length"])
        direct[:2] += u[:2] * max(row["transferT"], row["transferC"])
        down += row["transferC"] * u[2]
        up += row["transferT"] * u[2]
        # Any buckling plane of the round tube. Project the bending vector,
        # perpendicular to its axis, onto each global moment component.
        direct[3:] += row["expectedM"] * np.sqrt(np.maximum(0, 1 - u * u))
    bounds = colmax + direct
    # Symmetric rectangular four-rod base. All independent signs for shear,
    # bending and torque, with both extreme axial signs.
    cases = []
    for z in (down, -up):
        for signs in product((-1, 1), repeat=5):
            a = bounds.copy()
            a[2] = z
            a[[0, 1, 3, 4, 5]] *= signs
            cases.append((f"NEC 7.5 · {len(cases) + 1}", a.tolist()))
    info = dict(
        name=col["name"],
        node=col["i"],
        down=down,
        up=up,
        vx=float(bounds[0]),
        vy=float(bounds[1]),
        mx=float(bounds[3]),
        my=float(bounds[4]),
        mz=float(bounds[5]),
        columnShear=shear,
        columnMoment=flex,
    )
    return cases, info
