"""Monolithic horizontal interfaces, kN and metres. No compression-only contact."""

import numpy as np
from .frame_hex import BITS, GAUSS

EPS = 1e-8


def distribute(grid, xyz, forces, loads):
    """Spread the global storey inertia on centred support sections.

    A column axis uses its full cross-section. Each wall ordinate uses a
    line across the thickness with linear interpolation along the wall.
    Verify all six resultants. Other masses retain the global projection.
    """
    keep = np.ones(len(xyz), dtype=bool)
    coords = grid["points"]
    cells = grid["cells"]
    for p in grid["parts"]:
        if p["kind"] not in ("IfcWall", "IfcColumn"):
            continue
        column = p["kind"] == "IfcColumn"
        axis = int(p["size"][1] > p["size"][0])
        normal = 1 - axis
        on = keep & (abs(xyz[:, normal] - p["center"][normal]) < EPS)
        if column:
            on &= abs(xyz[:, axis] - p["center"][axis]) < EPS
        else:
            on &= (xyz[:, axis] >= p["lo"][axis] - EPS) & (xyz[:, axis] <= p["hi"][axis] + EPS)
        for z in np.unique(xyz[on, 2]):
            if z <= p["lo"][2] + EPS or z > p["hi"][2] + EPS:
                continue
            face = grid["masks"][p["name"]] & (abs(coords[cells[:, -1], 2] - z) < EPS)
            if not face.any():
                continue
            nodes = cells[face][:, BITS[:, 2] == 1]
            size = grid["sizes"][face]
            a = coords[nodes[:, 0], axis]
            b = a + size[:, axis]
            if column:
                area = size[:, 0] * size[:, 1]
                if not np.isclose(area.sum(), p["size"][0] * p["size"][1], atol=1e-10, rtol=1e-8):
                    raise ValueError("Sección incompleta · " + p["name"])
            for i in np.flatnonzero(on & (xyz[:, 2] == z)):
                if column:
                    ids = nodes
                    w = np.broadcast_to((area / area.sum() / 4)[:, None], ids.shape)
                else:
                    x = xyz[i, axis]
                    span = (a <= x + EPS) & (x < b - EPS)
                    if not span.any():
                        span = abs(b - x) < EPS
                    if not span.any():
                        continue
                    ids = nodes[span]
                    ratio = ((x - a[span]) / size[span, axis]).clip(0, 1)[:, None]
                    w = (
                        np.where(BITS[BITS[:, 2] == 1, axis], ratio, 1 - ratio)
                        * size[span, normal, None]
                        / (2 * p["size"][normal])
                    )
                if (
                    abs(w.sum() - 1) > EPS
                    or np.max(abs(np.einsum("ij,ijk->k", w, coords[ids]) - xyz[i])) > EPS
                ):
                    raise ValueError("La superficie altera la fuerza o su momento · " + p["name"])
                for k in (0, 1):
                    np.add.at(loads[:, k, 5 + k], ids, w * forces[i, k])
                keep[i] = False
    grid["spread"] = int((~keep).sum())
    return keep


def faces(grid, zone):
    """Pairs with identical four nodes, clipped at the physical reference zone."""
    host = grid["host"]
    slab = host["kind"] == "IfcSlab"
    z = host["lo"][2] if slab else zone["bounds"][2]
    cells = grid["cells"]
    points = grid["points"]
    on = grid["masks"][host["name"]]
    if slab:
        on = on & grid["target"]
    else:
        u = grid["axes"][0]
        mid = points[cells[:, [0, 7]], u].mean(axis=1)
        on = on & (mid > zone["bounds"][0]) & (mid < zone["bounds"][1])
    above = np.flatnonzero(on & (abs(points[cells[:, 0], 2] - z) < EPS))
    below = np.flatnonzero(abs(points[cells[:, 7], 2] - z) < EPS)
    lookup = {tuple(cells[i, BITS[:, 2] == 1]): i for i in below}
    for i in above:
        ids = cells[i, BITS[:, 2] == 0]
        j = lookup.get(tuple(ids))
        if j is not None:
            yield i, j, ids[[0, 1, 3, 2]]


def section(grid, zone, U, recovery, factors):
    """Extrapolate the Gauss stress to each side, retaining signed traction.
    Compare both resultants during refinement. Never sum overlapping members.
    """
    pairs = list(faces(grid, zone))
    if not pairs:
        return None, None
    vectors = []
    names = set()
    areas = []
    for i, j, ids in pairs:
        pts = grid["points"][ids]
        area = np.linalg.norm(np.cross(pts[2] - pts[0], pts[3] - pts[1])) / 2
        areas.append(area)
        names.update(name for name, mask in grid["masks"].items() if mask[j])
        pair = []
        for k, side in ((i, -1), (j, 1)):
            nodes = grid["cells"][k]
            stress = (recovery[k] @ U[nodes].reshape(24, -1))[:, [5, 4, 2]]
            pair.append(area * ((1 + 3 * side * GAUSS[:, 2]) / 8 @ stress.reshape(8, -1)).reshape(3, -1))
        vectors.append(pair)
    forces = np.sum(vectors, axis=0) @ np.array(list(factors.values())).T
    if not np.isfinite(forces).all() or min(areas) <= 0:
        raise ValueError("Interfaz degenerada")
    resultant = forces.mean(axis=0)
    k = int(abs(resultant[2]).argmax())
    return dict(
        area=float(sum(areas)),
        facets=len(pairs),
        members=sorted(names),
        case=list(factors)[k],
        normal=float(resultant[2, k]),
        shear=float(np.linalg.norm(resultant[:2, k])),
        jump=float(abs(forces[0] - forces[1]).max()),
    ), forces


def difference(a, b, names, tol, floor):
    if a is None and b is None:
        return None
    if a is None or b is None:
        raise ValueError("Cambió la superficie de transferencia")
    err = abs(a - b) / np.maximum(np.maximum(abs(a), abs(b)), floor / tol)
    side, i, j = np.unravel_index(err.argmax(), err.shape)
    return dict(
        error=float(err[side, i, j]),
        field="F" + "XYZ"[i],
        case=names[j],
        metric=("Superior", "Inferior")[side],
        before=float(a[side, i, j]),
        after=float(b[side, i, j]),
        threshold=float(max(floor, tol * max(abs(a[side, i, j]), abs(b[side, i, j])))),
    )
