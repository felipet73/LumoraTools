"""Equivalent extended nodal zones, in mm. Preliminary geometry, not head bearing.

Evaluate each incident strut and external resultant on its own normal section.
A central slice through a finite annular cylinder is a clipped ellipse. This
idealisation cannot establish actual diffusion, confinement or development.
"""

from math import pi, sqrt
import numpy as np


def section(radius, half_height, bore, vertical):
    """Net central section for absolute vertical direction cosine(s)."""
    c = np.clip(np.abs(vertical), 0.0, 1.0)
    if half_height <= 0 or radius <= bore:
        return np.zeros_like(c)
    # In-plane coordinates x,y: c² x²+y² <= R² and |x| sin(theta) <= h.
    x = half_height / np.sqrt(np.maximum(1e-30, 1 - c * c))

    def disk(r):
        if not r:
            return 0
        u = np.minimum(1, c * x / r)
        integral = np.arcsin(u) + u * np.sqrt(1 - u * u)
        return np.where(c < 1e-10, 4 * r * x, 2 * r * r * integral / np.maximum(c, 1e-30))

    return np.maximum(0, disk(radius) - disk(bore))


def directions(pairs, compression, axis, external, labels):
    """A bar has fixed direction, so keep only its peak compression, in kN."""
    items = [[] for _ in range(external.shape[1])]
    for j, (u, v) in enumerate(pairs):
        k = int(compression[:, j].argmax())
        force = float(compression[k, j])
        if force > 1e-7:
            for a, b in ((u, v), (v, u)):
                items[a].append((force, abs(axis[j, 2]), labels[k], int(b) + 1))
    return items, external, labels


def effective(face, members, loads, labels, fc, radius, half_height, bore=0):
    force = np.linalg.norm(loads, axis=1) / 1000
    vertical = np.divide(abs(loads[:, 2]), 1000 * force, out=np.ones_like(force), where=force > 0)
    # Local NEC tests are separate loads, never added to the simultaneous field.
    f = np.r_[force, [v[0] for v in members]]
    c = np.r_[vertical, [v[1] for v in members]]
    areas = section(radius, half_height, bore, c)
    required = f * 1000 / (0.75 * 0.85 * 0.60 * fc)
    k = int(np.argmax(required / np.maximum(1e-12, areas)))
    member = members[k - len(force)] if k >= len(force) else None
    face["computed"] = dict(
        radiusMM=float(radius),
        heightMM=float(2 * half_height),
        boreMM=float(bore),
        areaMM2=float(areas[k]),
        requiredMM2=float(required[k]),
        demandKN=float(f[k]),
        cosine=float(c[k]),
        case=member[2] if member else labels[k],
        neighbour=member[3] if member else None,
        ratio=float(required[k] / areas[k]) if areas[k] > 0 else None,
    )


def joint_radius(s, anchors, diameter):
    # Use the smallest net quarter for all four equivalent corner resultants.
    # Deduct an entire rod hole from each quadrant it touches.
    xy = anchors - s["offset"]
    count = max(
        int(np.all(xy * sign >= -diameter / 2, axis=1).sum())
        for sign in ((1, 1), (1, -1), (-1, 1), (-1, -1))
    )
    return sqrt(max(0, np.prod(s["size"]) / (4 * pi) - count * (diameter / 2) ** 2))


def summary(nodes):
    rows = [f["computed"] for f in nodes if "computed" in f]
    trial = [v.get("trial", v["computed"]) for v in nodes if "computed" in v]
    return dict(
        calculated=len(rows),
        trialExcess=sum(v["ratio"] is None or v["ratio"] > 1 for v in trial),
        critical=max((v["ratio"] or 0 for v in rows), default=0),
        excess=sum(v["ratio"] is None or v["ratio"] > 1 for v in rows),
    )
