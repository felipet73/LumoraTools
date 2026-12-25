"""Trial base closure plates. Elastic composite action, N and mm."""

import numpy as np
from . import frame_solver, metal_member
from .structural_loads import checked


def geometry(section, length, o):
    d, w, tw, tf = section
    height = checked(o["jacketHeight"], "alto de chapa", 300, min(3000, length - d))
    t = checked(o["jacketSide"], "espesor de chapa", 10, min(80, (w - tw) / 2 - 10))
    h = d - 2 * tf
    return dict(
        section=list(section),
        side=t,
        height=height,
        clear=h,
        kg=2 * t * h * height * 7.85e-6,
        area=2 * t * h,
        ix=t * h**3 / 6,
        iy=h * (w**3 - (w - 2 * t) ** 3) / 12,
    )


def condense(p, length, gj, jacket):
    """Eliminate the internal section at the top of the jacket. Keep the
    original equivalent GJ in both segments, without claiming box restraint.
    """
    E = metal_member.E
    K = np.zeros((18, 18))
    weight = np.zeros(18)
    for i, L in ((0, jacket["height"]), (6, length - jacket["height"])):
        area, ix, iy = p["A"], p["Ix"], p["Iy"]
        if not i:
            area += jacket["area"]
            ix += jacket["ix"]
            iy += jacket["iy"]
        K[i : i + 12, i : i + 12] += frame_solver.local_stiffness(L, E, E * area, gj, ix, iy)
        kg = p["kgm"] * L / 1000 + (0 if i else jacket["kg"])
        weight[[i, i + 6]] -= kg * 9.80665 / 2
    keep = np.r_[:6, 12:18]
    reduce = np.linalg.solve(K[6:12, 6:12], K[6:12, keep]).T
    return K[np.ix_(keep, keep)] - reduce @ K[6:12, keep], weight[keep] - reduce @ weight[6:12]


def seams(F, col, jacket):
    """Screen a single vertical CJP seam with longitudinal shear flow
    plus end force development. Integrate linear stress over the half plate
    tributary to each seam at the base. Add VQ/I once for the change in
    longitudinal force over L and a closed-cell torsional flow.
    """
    d, w, tw, tf = col["section"]
    h, t, L = (jacket[k] for k in ("clear", "side", "height"))
    p = col["cap"]
    A, ix, iy = p["A"] + jacket["area"], p["Ix"] + jacket["ix"], p["Iy"] + jacket["iy"]
    x, y = (1, 0) if col["web"] else (0, 1)
    V, W, N, Mx, My, T = abs(F[:, [x, y, 2, 3 + x, 3 + y, 5]]).T
    area = t * h / 2
    normal = (N + jacket["kg"] * 9.80665 * 1.4) / A + Mx * (w - t) / (2 * iy) + My * h / (4 * ix)
    flow = area * (V * h / (4 * ix) + W * (w - t) / (2 * iy)) + T / (2 * (d - tf) * (w - t))
    demand = area * normal / L + flow
    capacity = t * min(0.75 * 0.6 * 490, 0.75 * 0.6 * 400, 0.9 * 0.6 * 220)
    return demand / capacity, capacity
