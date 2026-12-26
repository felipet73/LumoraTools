"""Vertical D-region idealization for a centered square footing. N and mm.

Integrate an affine soil pressure exactly over four quadrants. A compression
fan ends at their centroids. Six horizontal ties equilibrate the fan without
inventing reactions at the perimeter. Only consider full contact.
"""

from itertools import combinations
from math import ceil, atan2, degrees, hypot, pi, sqrt

import numpy as np

QUADRANTS = np.array([(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)])
PAIRS = tuple(combinations(range(4), 2))


def fan(forces, side, z, block, fc):
    """Vectorized vertical equilibrium, forces columns = [N,Mx,My] at soil."""
    N, mx, my = forces.T
    if z <= 0 or side <= 0 or block <= 0 or fc <= 0 or np.any(N <= 0) or not np.isfinite(forces).all():
        raise ValueError("Bielas · datos o compresión inválidos")
    e = np.column_stack((-my, mx)) / N[:, None]
    if np.any(6 * abs(e).sum(1) > side):
        raise ValueError("Bielas · se requiere contacto completo")
    # q=N/L²(1+12(e_x x + e_y y)/L²). In a quadrant the mean coordinates
    # are (+/-L/4,+/-L/4), with variance L²/48 on both axes.
    w = (1 + 3 * (e @ QUADRANTS.T) / side) / 4
    R = w * N[:, None]
    xy = QUADRANTS[None, :, :] * side / 4 + e[:, None, :] / (16 * w[:, :, None])
    delta = xy - e[:, None, :]
    run = np.linalg.norm(delta, axis=2)
    sine = z / np.hypot(run, z)
    C = R / sine
    # Account for the eccentricity of the apex inside the bearing footprint.
    patch = block - 2 * abs(e)
    width = np.maximum(0, patch)
    topArea = width.prod(1)[:, None] / 4
    available = np.maximum(1, topArea) * sine
    bottomArea = side**2 / 4 * sine
    # ACI 318-14 Ch. 23 screens. Bottle-shaped struts without credited
    # transverse steel, CCC at top, CTT at bottom, normal-weight concrete.
    nominal = 0.75 * 0.85 * fc
    checks = {
        "Ápice dentro del pedestal": 2 * abs(e).max(1) / block,
        "Inclinación mínima": 25 / np.degrees(np.arctan2(z, run)).min(1),
        "Compresión en bielas": (C / (nominal * 0.60 * available)).max(1),
        "Nudo superior CCC": (C / (nominal * available)).max(1),
        "Nudos inferiores CTT": (C / (nominal * 0.60 * bottomArea)).max(1),
    }
    ties = []
    total = np.zeros_like(e)
    for i, j in PAIRS:
        force = (xy[:, j] - xy[:, i]) * (R[:, i] * w[:, j] / z)[:, None]
        ties.append(np.linalg.norm(force, axis=1))
        # Bound the reinforcement required across any vertical cut. No
        # cancellation or simultaneous credit for diagonal and grid steel.
        total += abs(force)
    return dict(
        apex=e, xy=xy, R=R, C=C, strength=checks, ties=np.stack(ties, axis=1), demand=total, run=run
    )


def detail(state, i, z, case):
    apex = state["apex"][i].tolist() + [z]
    nodes = [apex] + [p.tolist() + [0.0] for p in state["xy"][i]]
    parts = []
    residual = np.zeros((5, 3))
    residual[1:, 2] = state["R"][i]
    residual[0, 2] = -sum(residual[1:, 2])
    for j, compression in enumerate(state["C"][i]):
        parts.append(
            dict(a=0, b=j + 1, force=-float(compression), angle=degrees(atan2(z, state["run"][i, j])))
        )
    for (a, b), t in zip(PAIRS, state["ties"][i]):
        parts.append(dict(a=a + 1, b=b + 1, force=float(t)))
    for bar in parts:
        a, b = bar["a"], bar["b"]
        line = np.subtract(nodes[b], nodes[a])
        component = bar["force"] * line / np.linalg.norm(line)
        residual[a] += component
        residual[b] -= component
    error = float(abs(residual).max())
    if error > 1.0e-6 * max(1, max(state["R"][i])):
        raise ValueError("Bielas y tirantes sin equilibrio")
    return dict(nodes=nodes, bars=parts, residual=error, case=case, reactions=state["R"][i].tolist())


def hairpins(base, F, labels, fc):
    """Supplemental vertical inverted U at each cast-in anchor. Retain all
    unreinforced concrete checks. Do not use this steel to bypass breakout.
    """
    from .metal_base import contact
    from .metal_pedestal import shift
    from .metal_member import E

    c = base["cage"]
    fy = c["fy"]
    centers = np.array(base["centers"])
    dia = base["diameter"]
    hef = base["hef"]
    pocket = base["key"]["pocket"] if base["key"] else 0
    stiffness = E * base["area"] / hef * min(base["width"], base["height"]) / (4700 * sqrt(fc))
    _, T = contact(base["width"], base["height"], centers, shift(F, base["arm"]), stiffness, pocket)
    candidates = []
    for db in (10, 12, 14, 16, 18, 20, 22, 25, 28, 32):
        radius = (3.5 if db <= 25 else 4.5) * db
        offset = dia / 2 + db / 2 + 10
        crown = c["cover"] + db / 2
        dist = hypot(radius, offset)
        crack = hef - dist / 1.5
        if dist > hef / 2 or crown + radius >= crack or dist < dia + db / 2 + 10:
            continue
        pins = []
        for i, (x, y) in enumerate(centers):
            # Point the loop outward. Its vertical branches straddle the rod.
            axis = 0 if abs(x) == base["x"] else 1
            sign = 1 if (x, y)[axis] > 0 else -1
            center = np.array([x, y])
            center[axis] += sign * offset
            if (
                max(abs(center[axis]), abs(center[1 - axis]) + radius) + db / 2 + 25
                > (c["span"] - c["diameter"]) / 2
            ):
                break
            pair = []
            for s in (-1, 1):
                end = center.copy()
                end[1 - axis] += s * radius
                pair.append(end.tolist())
            pins.append(
                dict(
                    axis=axis,
                    center=center.tolist(),
                    legs=pair,
                    tension=float(max(T[:, i])),
                    case=labels[int(T[:, i].argmax())],
                )
            )
        if len(pins) != len(centers):
            continue
        # Reserve the entire U projection, including the bend, against all
        # adjacent heads and other U bars. No inferred ties to the outer cage.
        mid = np.array([p["center"] for p in pins])
        half = np.array([[0, radius] if p["axis"] == 0 else [radius, 0] for p in pins])
        gaps = np.maximum(0, abs(mid[:, None] - mid[None, :]) - half[:, None] - half[None, :])
        other = np.linalg.norm(gaps, axis=2)
        np.fill_diagonal(other, np.inf)
        rods = np.linalg.norm(np.maximum(0, abs(mid[:, None] - centers[None, :]) - half[:, None]), axis=2)
        np.fill_diagonal(rods, np.inf)
        spacing = min(float(other.min()), 2 * radius)
        if spacing - db < max(25, db) or rods.min() < dia + db / 2 + 25:
            continue
        # Straight length beyond an assumed 1.5:1 breakout plane, no Ktr.
        cb = min(spacing / 2, c["side"] / 2 - float(np.max(abs(mid) + half)))
        ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(cb / db, 2.5))))
        length = ceil(crack + ld)
        capacity = 0.75 * fy * 2 * pi * db**2 / 4
        peak = float(T.max() / capacity)
        kg = len(pins) * (pi * radius + 2 * (length - crown - radius)) * pi * db**2 / 4 * 7.85e-6
        candidates.append(
            dict(
                pins=pins,
                diameter=db,
                radius=radius,
                crown=crown,
                crack=crack,
                ld=ld,
                end=length,
                embed=max(0, length - c["depth"]),
                capacity=capacity,
                peak=peak,
                kg=kg,
                case=labels[int(T.max(1).argmax())],
            )
        )
    if not candidates:
        return dict(error="Sin espacio o desarrollo para las horquillas junto a las cabezas")
    return min(candidates, key=lambda h: (max(1, h["peak"]), h["kg"]))
