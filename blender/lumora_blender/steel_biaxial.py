"""Biaxial interaction of symmetric rectangular tied columns at simultaneous Pu.

Plane sections, equivalent rectangular stress block, strain-dependent phi.
For each Pu, sweep the compression normal through a quadrant. Symmetric
reinforcement means the three other quadrants are reflections of this one.
"""

from functools import lru_cache
from math import pi, sqrt

import numpy as np

from .structural_concrete import beta1, FY, ES

REF = "ACI 6.6.4, 21 y 22.2"


def block(w, h, nx, ny, a):
    """Area and first moments about centroid of nx*x+ny*y <= a.

    Integrate the clipped linear height in x exactly. x,y are measured from
    the compressed corner. Array dimensions are load cases × angles.
    """
    # Use elementary rectangular strips at axis-aligned endpoints.
    u = np.maximum(nx, 1.0e-10)
    v = np.maximum(ny, 1.0e-10)
    left = np.clip((a - v * h) / u, 0, w)
    right = np.clip(a / u, 0, w)
    span = right - left
    y0 = np.clip((a - u * left) / v, 0, h)
    y1 = np.clip((a - u * right) / v, 0, h)
    strip = span * (y0 + y1) / 2
    area = h * left + strip
    sx = h * left**2 / 2 + left * strip + span**2 * (y0 + 2 * y1) / 6
    sy = left * h**2 / 2 + span * (y0 * y0 + y0 * y1 + y1 * y1) / 6
    qx, qy = area * w / 2 - sx, area * h / 2 - sy
    x, y = np.clip(a, 0, w), np.clip(a, 0, h)
    return (
        np.where(nx < 1.0e-10, w * y, np.where(ny < 1.0e-10, h * x, area)),
        np.where(nx < 1.0e-10, 0, np.where(ny < 1.0e-10, h * x * (w - x) / 2, qx)),
        np.where(ny < 1.0e-10, 0, np.where(nx < 1.0e-10, w * y * (h - y) / 2, qy)),
    )


@lru_cache(maxsize=512)
def contours(w, h, steel, fc, axials, steps=36):
    """Reduced My,Mx in kN m. Return a validity mask, never extrapolate Pu."""
    angles = np.linspace(0.0, np.pi / 2, steps + 1)
    nx, ny = np.cos(angles), np.sin(angles)
    bars = np.asarray([row[1:] for row in steel], dtype=float)
    x, y = bars[:, 1], bars[:, 2]
    area = np.pi * bars[:, 0] ** 2 / 4
    distance = nx[:, None] * x + ny[:, None] * y
    target = np.array(axials)[:, None] * 1000
    limit = 0.65 * 0.8 * (0.85 * fc * (w * h - sum(area)) + FY * sum(area))
    valid = (target[:, 0] < limit) & (target[:, 0] > -0.9 * FY * sum(area))
    low = np.zeros((len(axials), steps + 1))
    high = low + 20 * (w + h)
    beta = beta1(fc)
    for _ in range(40):
        c = (low + high) / 2
        a = beta * c
        ac, qx, qy = block(w, h, nx, ny, a)
        eps = 0.003 * (1 - distance / c[:, :, None])
        phi = np.clip(0.65 + 0.25 * (-eps.min(axis=2) - FY / ES) / (0.005 - FY / ES), 0.65, 0.90)
        # Deduct displaced concrete over the actual circular segment to avoid
        # jumps in P(c) when the stress block passes a row of bar centres.
        t = np.clip((a[:, :, None] - distance) * 2 / bars[:, 0], -1, 1)
        fraction = (np.arccos(-t) + t * np.sqrt(1 - t * t)) / np.pi
        forces = (np.clip(ES * eps, -FY, FY) - 0.85 * fc * fraction) * area
        P = phi * (0.85 * fc * ac + forces.sum(axis=2))
        low = np.where(P < target, c, low)
        high = np.where(P < target, high, c)
    valid &= (np.abs(P - target) < 0.5).all(axis=1)
    my = phi * (0.85 * fc * qx + forces @ (w / 2 - x)) / 1.0e6
    mx = phi * (0.85 * fc * qy + forces @ (h / 2 - y)) / 1.0e6
    mx[:, 0] = 0
    my[:, -1] = 0
    return my, mx, valid


def utilization(my, mx, Y, X):
    """Intersect the demand ray with consecutive contour segments, not an ellipse."""
    if max(Y, X) <= 1.0e-10:
        return 0.0
    cross = my * X - mx * Y
    hits = np.flatnonzero((cross[:-1] >= 0) & (cross[1:] <= 0))
    ratios = []
    for i in hits:
        den = cross[i] - cross[i + 1]
        if den <= 0:
            continue
        t = cross[i] / den
        cap = (1 - t) * (my[i] * Y + mx[i] * X) + t * (my[i + 1] * Y + mx[i + 1] * X)
        if cap > 0:
            ratios.append(float((Y * Y + X * X) / cap))
    return max(ratios, default=None)


def local_factor(w, h, length, fc, pu):
    # ACI nonsway member curvature check, K=1 and Cm=1. Story sway
    # is magnified separately. beta_dns=1 bounds sustained gravity.
    pc = pi**2 * 0.2 * 4700 * sqrt(fc) * w * h**3 / 12 / (length * 1000) ** 2 / 1000
    if pu >= 0.75 * pc:
        return None
    return 1 / max(1.0e-10, 1 - max(0, pu) / (0.75 * pc))


def evaluate(c, fc, length, loads):
    """Loads keyed by combination with simultaneous Pu, Mx, My. Units kN,m."""
    w, h = c["width"], c["depth"]
    unique = tuple(sorted({p for p, x, y in loads.values()}))
    index = {p: i for i, p in enumerate(unique)}
    steel = tuple(tuple(bar) for bar in c["bars"])
    my, mx, valid = contours(w, h, steel, fc, unique)
    checks = []
    for label, (pu, x, y) in loads.items():
        i = index[pu]
        dx = local_factor(w, h, length, fc, pu)
        dy = local_factor(h, w, length, fc, pu)
        if not valid[i] or dx is None or dy is None:
            return None, label
        X = max(abs(x), pu * (15 + 0.03 * h) / 1000) * dx
        Y = max(abs(y), pu * (15 + 0.03 * w) / 1000) * dy
        ratio = utilization(my[i], mx[i], Y, X)
        if ratio is None:
            return None, label
        checks.append(
            dict(case=label, Pu=pu, Mx=x, My=y, designX=X, designY=Y, deltaX=dx, deltaY=dy, ratio=ratio)
        )
    critical = max(checks, key=lambda r: r["ratio"])
    i = index[critical["Pu"]]
    critical["contour"] = np.column_stack((mx[i], my[i])).tolist()
    return critical, None
