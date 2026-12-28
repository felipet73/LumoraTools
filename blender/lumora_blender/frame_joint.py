"""Geometric beam/slab union in the local shell/frame band. SI, kN and m."""

import numpy as np
from . import frame_solver
from .frame_surface import cutouts

EPS = 1e-8


def web(beam, slabs, mid):
    """Residual beam in the section normal to X or Y. Slab owns the overlap.

    Longitudinal material and opening edges are breakpoints of the band.
    Split the section by elevation, then subtract intervals of real concrete.
    """
    d = beam["axis"]
    if not beam["lo"][d] < mid[d] < beam["hi"][d]:
        return None
    w = 1 - d
    a, c = beam["lo"][w], beam["lo"][2]
    b, e = beam["hi"][w], beam["hi"][2]
    cuts = []
    for slab in slabs:
        if not slab["lo"][d] < mid[d] < slab["hi"][d]:
            continue
        lo = max(c, slab["lo"][2])
        hi = min(e, slab["hi"][2])
        if hi <= lo + EPS:
            continue
        spans = [(max(a, slab["lo"][w]), min(b, slab["hi"][w]))]
        for hole in cutouts(slab):
            if hole["lo"][d] < mid[d] < hole["hi"][d]:
                spans = remove(spans, hole["lo"][w], hole["hi"][w])
        for x, y in spans:
            if y > x + EPS:
                if abs(slab.get("fc", 28) - beam.get("fc", 28)) > EPS:
                    raise ValueError("Distinta resistencia en la sección losa–viga · " + beam["name"])
                cuts.append((x, y, lo, hi))
    if not cuts:
        return None
    zs = sorted({c, e, *[v for rect in cuts for v in rect[2:]]})
    pieces = []
    for low, high in zip(zs, zs[1:]):
        spans = [(a, b)]
        for x, y, start, end in cuts:
            if start <= low and high <= end:
                spans = remove(spans, x, y)
        for x, y in spans:
            if y > x + EPS and high > low + EPS:
                pieces.append((x, y, low, high))
    if not pieces:
        raise ValueError("Viga totalmente contenida en losa · revisa el eje de " + beam["name"])
    dims = np.array([[r - l, t - bot] for l, r, bot, t in pieces])
    points = np.array([[(r + l) / 2, (t + bot) / 2] for l, r, bot, t in pieces])
    areas = dims.prod(axis=1)
    area = areas.sum()
    centroid = np.average(points, weights=areas, axis=0)
    delta = points - centroid
    cov = (delta.T * areas) @ delta + np.diag(areas @ (dims**2) / 12)
    # Local y of a +Y beam is -X. I_yz enters the curvature tensor with a minus.
    tensor = np.array([[cov[1, 1], (2 * d - 1) * cov[0, 1]], [(2 * d - 1) * cov[0, 1], cov[0, 0]]])
    width, depth = np.sort(dims, axis=1).T
    ratio = width / depth
    # Saint-Venant approximation by rectangular components (no torsional
    # interaction between the strips). Flexural product is kept exactly.
    J = np.sum(depth * width**3 * (1 / 3 - 0.21 * ratio * (1 - ratio**4 / 12)))
    offset = np.zeros(3)
    offset[[w, 2]] = centroid - mid[[w, 2]]
    return dict(
        area=float(area),
        shared=float((b - a) * (e - c) - area),
        offset=offset,
        tensor=tensor,
        J=float(J),
        pieces=pieces,
    )


def stiffness(bar, factor, section):
    """Principal bending with translation of both end sections to the rib centroid."""
    from .frame_coupling import trace

    A = section["area"]
    E = 4700 * np.sqrt(bar["fc"]) * 1000
    inertia, basis = np.linalg.eigh(section["tensor"])
    if min(inertia) <= 0 or A <= 0 or section["J"] <= 0:
        raise ValueError("Sección neta de viga degenerada")
    if np.linalg.det(basis) < 0:
        basis[:, 1] *= -1
    Q = np.eye(3)
    Q[1:, 1:] = basis.T
    arm = np.eye(6)
    arm[:3] = trace(section["offset"])
    T = np.kron(np.eye(4), Q @ frame_solver.AXES[bar["axis"]]) @ np.kron(np.eye(2), arm)
    k = frame_solver.local_stiffness(bar["length"], E, E * A, E * section["J"] / 2.4, *inertia, factor, A)
    return T.T @ k @ T


def remove(spans, a, b):
    result = []
    for lo, hi in spans:
        if lo < min(hi, a):
            result.append((lo, min(hi, a)))
        if max(lo, b) < hi:
            result.append((max(lo, b), hi))
    return result


def outline(beam, slabs, pair, inner):
    """Net rib centre line and sectional rectangles at the core boundary."""
    section = web(beam, slabs, pair.mean(axis=0))
    if not section:
        return []
    d = beam["axis"]
    points = list(pair + section["offset"])
    for station in pair[:, d]:
        if min(abs(station - inner[:, d])) > EPS:
            continue
        for a, b, c, e in section["pieces"]:
            corners = np.empty((4, 3))
            corners[:, d] = station
            corners[:, 1 - d] = [a, b, b, a]
            corners[:, 2] = [c, c, e, e]
            points.extend(corners[[0, 1, 1, 2, 2, 3, 3, 0]])
    return points
