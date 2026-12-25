"""Section resultants of the rigid foundation. N/mm/MPa for rebar, kN/m for actions.
Whole-width cuts are preliminary envelopes, not a plate or pile-soil FE model.
"""

from math import ceil, floor, pi, sqrt
import numpy as np


def integrate(rect, cuts, k):
    """Integrals of 1, xk, xk², xj and xk*xj on the low side of each cut."""
    j = 1 - k
    x, y = rect[:, k], rect[:, j]
    w, t = rect[:, 2 + k], rect[:, 2 + j]
    left = x - w / 2
    span = np.clip(cuts[:, None] - left, 0, w)
    mid = left + span / 2
    area = span * t
    return np.stack(
        (
            area.sum(1),
            (area * mid).sum(1),
            (area * (mid**2 + span**2 / 12)).sum(1),
            area @ y,
            (area * mid) @ y,
        )
    )


def sections(g, a, state, rect, h, k, cuts):
    """Positive cut moments are bottom tension. Evaluate either side of point loads."""
    ns = g["ns"]
    x = g["xy"][:, k]
    w, b = integrate(rect, cuts, k)[:2]
    mask = (cuts > x[:, None]).astype(float)
    V = -a["load"][ns:] @ mask - 24 * h * a["factor"][ns:, None] * w
    P = -(a["load"][ns:] * x + a["offset"][ns:, :, k]) @ mask - 24 * h * a["factor"][ns:, None] * b
    if "points" in state:
        loc = state["points"][:, k]
        left = (cuts > loc[:, None]).astype(float)
        V += state["N"][ns:] @ left
        P += (state["N"][ns:] * loc) @ left
    else:
        area, m1, m2, mt, mix = integrate(state["rect"], cuts, k)
        q = state["q"][ns:, None]
        along = state["slope"][ns:, k, None]
        across = state["slope"][ns:, 1 - k, None]
        V += q * area + along * m1 + across * mt
        P += q * m1 + along * m2 + across * mix
    return V, V * cuts - P


def envelope(g, a, state, rect, h, d, k):
    half = max(abs(rect[:, k]) + rect[:, 2 + k] / 2)
    # Include changes in load and width, both column faces and cuts at d.
    stations = [np.linspace(-half, half, 33)]
    for sign in (-1, 1):
        stations.append(rect[:, k] + sign * rect[:, k + 2] / 2)
        for delta in (0, d):
            stations.append(g["xy"][:, k] + sign * (g["sides"] / 2 + delta))
        if "points" in state:
            stations.append(state["points"][:, k] + sign * 1.0e-7)
    cuts = np.unique(np.clip(np.concatenate(stations), -half, half))
    clear = (abs(cuts[:, None] - g["xy"][:, k]) - g["sides"] / 2).min(1)
    V, M = sections(g, a, state, rect, h, k, cuts)
    if max(abs(V[:, [-1, 0]]).max(), abs(M[:, [-1, 0]]).max()) > 1.0e-4:
        raise ValueError("Secciones de cimentación sin equilibrio global")
    # Shear at d for footings. Check beam ends separately at their faces.
    # On a deep cap a critical cut at d can fall outside the support polygon.
    # Include face shear for concentrated pile reactions and short projections.
    setback = 0 if "points" in state or clear.max() <= d + 1.0e-8 else d
    V[:, clear < setback - 1.0e-8] = 0
    M[:, clear < -1.0e-8] = 0
    return abs(V).max(1), abs(M).max(1)


def bars(need, width):
    """Minimum steel area available in a single layer of width mm."""
    candidates = []
    for db in (16, 20, 22, 25, 28, 32, 36):
        span = width - 2 * 95 - db
        count = max(2, ceil(need / (pi * db**2 / 4)), 1 + ceil(span / 200))
        count = min(count, 1 + floor(span / (db + max(30, db))))
        if count < 2:
            continue
        steel = count * pi * db**2 / 4
        candidates.append(
            ((max(1, need / steel), steel), dict(count=count, db=db, pitch=span / (count - 1), area=steel))
        )
    return min(candidates, key=lambda v: v[0])[1]


def pile_section(o, N, V, h, check, *, coordinate=False):
    D, fy, fc = o["pileD"], o["cageFy"], o["fc"]
    gross = pi * D**2 / 4
    d = 0.75 * D
    # Screen for head bending using the project's lateral arm and a conservative
    # quarter of longitudinal steel in tension over a 0.6D couple.
    bend = V * o["pileArm"] * 1.0e6
    comp = np.maximum(N, 0) * 1.0e3
    tension = np.maximum(-N, 0) * 1.0e3
    demand = (tension + bend / (0.25 * 0.6 * D)) / (0.9 * fy)
    choices = []
    for db in (16, 20, 25, 28, 32, 36):
        radius = (D - 2 * (75 + 12) - db) / 2
        for n in range(8, 65, 2):
            steel = pi * db**2 * n / 4
            if steel < 0.01 * gross:
                continue
            if steel > 0.06 * gross or 2 * radius * np.sin(pi / n) - db < max(40, 1.5 * db):
                break
            p = comp / (0.65 * 0.8 * (0.85 * fc * (gross - steel) + fy * steel)) + demand / steel
            cb = min(75 + db / 2, radius * np.sin(pi / n))
            ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(cb / db, 2.5))))
            choices.append(
                (
                    (max(1, float(p.max()), ld / (1000 * h - 180)), steel + (90 * n if coordinate else 0)),
                    dict(count=n, db=db, radius=radius, ld=ld),
                    p,
                )
            )
            if p.max() <= 1:
                break
    if not choices:
        raise ValueError("El diámetro del pilote no permite alojar la jaula")
    _, spec, p = min(choices, key=lambda c: c[0])
    check("Desarrollo en encepado", np.full(len(N), spec["ld"] / (1000 * h - 180)))
    check("Fuste · axil y flexión", p.max(1))
    vc = 0.17 * sqrt(fc) * 0.8 * D * d
    pitch = min(150, 6 * spec["db"], d / 2)
    for step in range(int(pitch // 10) * 10, 49, -10):
        vs = 2 * pi * 12**2 / 4 * fy * d / step
        limit = 0.75 * (vc + min(vs, 0.66 * sqrt(fc) * 0.8 * D * d))
        if V.max() * 1000 <= limit:
            break
    check("Fuste · cortante", V.max(1) * 1000 / limit)
    return dict(spec, link=12, step=step)


def design(g, a, state, rect, h, beam, diag, o):
    ns = g["ns"]

    def check(name, values):
        i = int(np.argmax(values))
        diag["checks"][name] = dict(value=float(values[i]), case=g["labels"][i + ns])

    fc, fy = o["fc"], o["cageFy"]
    # 75 cover + up to two layers (36 mm) with allowance for stirrups.
    d = h * 1000 - 160
    diag["mesh"] = []
    for k in (0, 1):
        v, m = envelope(g, a, state, rect, h, d / 1000, k)
        width = diag["size"][1 - k]
        if beam:
            if k == g["axis"]:
                # The pads are bridged only by the grade beam. Use the total
                # section envelope and include its two shear end sections.
                cuts = np.sort(g["xy"][:, k]) + np.array([1, -1]) * rect[0, k + 2] / 2
                v = np.maximum(v, abs(sections(g, a, state, rect, h, k, cuts)[0]).max(1))
                width = beam
            else:
                width = rect[0, k + 2]
        bw = width * 1000
        label = "XY"[k]
        # Include an axial tie for the full absolute horizontal demands.
        axial = abs(a["shear"][ns:, :, k]).sum(1) * 1000
        required = (m * 1.0e6 / (0.8 * d) + axial) / (0.9 * fy)
        minimum = 0.0018 * 420 / fy * bw * h * 1000
        shear = 0.17 * sqrt(fc) * bw * d
        if beam and k == g["axis"]:
            minimum = max(minimum, 1.4 * bw * d / fy, 0.25 * sqrt(fc) * bw * d / fy)
            for step in (200, 150, 125, 100, 75, 50):
                vs = 2 * pi * 16**2 / 4 * fy * d / step
                if v.max() * 1000 <= 0.75 * (shear + vs) and step <= d / 2:
                    break
            shear += min(vs, 0.66 * sqrt(fc) * bw * d)
            diag.update(link=16, step=step)
            pad_width = rect[0, k + 2] * 1000
            diag["padMesh"] = bars(0.0018 * 420 / fy * pad_width * h * 1000, pad_width)
        grid = bars(max(minimum, float(required.max())), bw)
        area = grid["area"]
        block = fy * area / (0.85 * fc * bw)
        phiM = 0.9 * fy * area * max(1, d - block / 2)
        check("Flexión y amarre " + label, m * 1.0e6 / phiM + axial / (0.9 * fy * area))
        check("Cuantía y ductilidad " + label, np.full_like(m, max(minimum / area, block / (0.24 * d))))
        check("Cortante " + label, v * 1000 / (0.75 * shear))
        diag["mesh"].append(dict(grid, M=float(m.max()), V=float(v.max()), width=width))
    # Column punching including unbalanced moment, no favorable soil relief.
    demand = []
    for i, (xy, side) in enumerate(zip(g["xy"], g["sides"])):
        b = side * 1000 + d
        edge = (np.array(diag["size"]) / 2 - abs(xy)).min()
        if beam:
            edge = min(edge, rect[0, 2] / 2)
        check("Perímetro · " + g["names"][i], np.full(len(g["labels"]) - ns, b / (2000 * edge)))
        P = abs(a["load"][ns:, i])
        if "points" in state:
            inside = (abs(state["points"] - xy) <= b / 2000 + o["pileD"] / 2000).all(1)
            P = P + abs(state["N"][ns:, inside]).sum(1)
        M = abs(a["offset"][ns:, i, :]).sum(1)
        stress = P * 1.0e3 / (4 * b * d) + M * 1.0e6 * 0.75 / (b**2 * d)
        demand.append(stress / (0.75 * sqrt(fc) * min(0.33, 0.083 * (2 + 10 * d / b))))
    check("Punzonamiento en pedestales", np.max(demand, axis=0))
    if "points" in state:
        N = state["N"][ns:]
        # Only half the circular perimeter credited near the two free edges.
        bo = 0.5 * pi * (o["pileD"] + d)
        check("Punzonamiento en pilotes", abs(N).max(1) * 1000 / (0.75 * 0.33 * sqrt(fc) * bo * d))
        diag["shaft"] = pile_section(o, N, state["V"][ns:], h, check)
