"""Weakly equilibrated Q4 tractions on a horizontal, bonded HEX8 section.

Recover forces on both sides from element virtual work, including body loads.
Never overwrite either extrapolated stress trace. Units kN, m and kPa.
"""

import numpy as np
from .frame_hex import BITS, GAUSS, SIGNS, brick

LOW = np.flatnonzero(BITS[:, 2] == 0)
HIGH = np.flatnonzero(BITS[:, 2] == 1)
SHAPE = (1 + GAUSS[LOW, None, :2] * SIGNS[None, LOW, :2]).prod(axis=2) / 4
MASS = SHAPE.T @ SHAPE / 4
EPS = 1e-8


def project(ids, areas, seed, target):
    """Closest face-node forces in the tributary-area norm on each star.

    ids includes all adjacent faces, even those outside the reporting window.
    target holds nodal forces conjugate to translations on the interface.
    """
    weights = np.zeros(len(target))
    predicted = np.zeros_like(target)
    np.add.at(weights, ids, areas[:, None] / 4)
    np.add.at(predicted, ids, seed)
    if np.any(weights <= 0) or not np.isfinite(weights).all():
        raise ValueError("Área tributaria inválida en la interfaz")
    share = (areas[:, None] / 4) / weights[ids]
    forces = seed + share[:, :, None, None] * (target - predicted)[ids]
    result = np.zeros_like(target)
    np.add.at(result, ids, forces)
    error = float(abs(result - target).max())
    if not error < 1e-7:
        raise ValueError("La recuperación de tensiones no reproduce el trabajo nodal")
    return forces, error


def recover(grid, pairs, U, stress, factors, loads):
    """Use local reactions of the upper/lower bodies, with normal +Z.

    The horizontal chart must be planar. Complete stars prevent spurious
    reactions at the artificial edges of the control window.
    """
    cells = grid["cells"]
    pts = grid["points"]
    ids = np.unique([nodes for _, _, nodes in pairs])
    z = pts[ids[0], 2]
    if np.max(abs(pts[ids, 2] - z)) > EPS:
        raise ValueError("La superficie de transmisión no es horizontal")
    touched = np.zeros(len(pts), bool)
    touched[ids] = True
    active = np.flatnonzero(touched[cells].any(axis=1))
    above = active[abs(pts[cells[active, 0], 2] - z) < EPS]
    below = active[abs(pts[cells[active, -1], 2] - z) < EPS]
    lookup = {tuple(cells[k, HIGH]): k for k in below}
    patch = [(k, lookup[tuple(cells[k, LOW])]) for k in above if tuple(cells[k, LOW]) in lookup]
    if len(patch) < len(pairs) or len(above) + len(below) != len(active):
        raise ValueError("Estrella de nudos incompleta en la interfaz")
    # Only constrain nodes belonging to the window. Outer vertices of the
    # one-face halo retain the initial traction (their stars are incomplete).
    nn = len(ids)
    index = np.full(len(pts), nn, dtype=int)
    index[ids] = np.arange(nn)
    rhs = np.zeros((2, nn + 1, 3, U.shape[-1]))
    body = np.zeros_like(rhs[0])
    density = grid["gravity"]
    for side, (group, face) in enumerate(((above, LOW), (below, HIGH))):
        for i in group:
            nodes = cells[i]
            K = (grid.get("mapped") or {}).get(i)
            if K is None:
                K = brick(tuple(grid["sizes"][i]), float(grid["fc"][i]))
            f = (K[0] @ U[nodes].reshape(24, -1)).reshape(8, 3, -1)[face]
            w = grid["weights"][i, face] if "weights" in grid else np.full(4, grid["sizes"][i].prod() / 8)
            local = -w[:, None] * density[i]
            f[:, 2, :5] -= local
            ix = index[nodes[face]]
            np.add.at(body[:, 2, :5], ix, local)
            np.add.at(rhs[side], ix, f)
    # The jump equals any concentrated action located exactly on the cut.
    # Remove it symmetrically to report the central transfer, and disclose it.
    point = loads[ids] - body[:nn]
    error = rhs[:, :nn].sum(axis=0) - point
    mismatch = float(abs(error).max())
    if not mismatch < 1e-6:
        raise ValueError("Desequilibrio de reacciones nodales en la superficie de transmisión")
    target = (rhs[1, :nn] - rhs[0, :nn]) / 2
    face_ids = cells[np.array([i for i, _ in patch])][:, LOW]
    face_pts = pts[face_ids]
    if np.max(abs(face_pts[:, :, 2] - z)) > EPS:
        raise ValueError("El corte atraviesa el radio del vano")
    area = np.linalg.norm(
        np.cross(face_pts[:, 1] - face_pts[:, 0], face_pts[:, 2] - face_pts[:, 0]), axis=1
    )
    if not (
        np.all(area > 0)
        and np.allclose(
            face_pts[:, 0] + face_pts[:, 3], face_pts[:, 1] + face_pts[:, 2], rtol=0, atol=EPS
        )
    ):
        raise ValueError("Revisa la geometría de la interfaz de transmisión")
    # Linear extrapolation in Z at each of four in-plane Gauss stations.
    # Their mean is a starting field only. Equilibrium determines the correction.
    seed = []
    for i, j in patch:
        initial = 0
        for k, sign in ((i, -1), (j, 1)):
            s = (stress[k] @ U[cells[k]].reshape(24, -1))[:, [5, 4, 2]]
            initial = (
                initial
                + ((1 + 3 * sign * GAUSS[:, 2])[:, None, None] * s).reshape(4, 2, 3, -1).sum(axis=1) / 4
            )
        seed.append(np.einsum("ab,bck->ack", SHAPE.T, initial))
    seed = np.asarray(seed) * area[:, None, None, None] / 4
    loc = index[face_ids]
    valid = loc < nn
    # Condense the unconstrained halo entries into an auxiliary node with
    # their original sum, giving zero correction there.
    if not valid.all():
        target = np.concatenate([target, seed[~valid].sum(axis=0, keepdims=True)])
    forces, fit = project(loc, area, seed, target)
    selected = {i for i, _, _ in pairs}
    window = np.array([i in selected for i, _ in patch])
    if window.sum() != len(pairs) or not valid[window].all():
        raise ValueError("La ventana de transmisión no coincide con la malla")
    coeff = np.array(list(factors.values())).T
    result = forces[window] @ coeff
    force = result.sum(axis=(0, 1))
    area = area[window]
    area_sum = float(area.sum())
    traction = np.einsum("ij,fjcl->ficl", np.linalg.inv(MASS), result) / area[:, None, None, None]
    if not np.isfinite(traction).all():
        raise ValueError("Tensiones no finitas en la cara")
    k = int(abs(force[2]).argmax())
    shape = np.unravel_index(abs(traction).argmax(), traction.shape)
    center = np.average(face_pts[window].mean(axis=1), weights=area, axis=0)
    moment = np.cross((face_pts[window] - center)[:, :, None, :], result.transpose(0, 1, 3, 2)).sum(
        axis=(0, 1)
    )
    return dict(
        case=list(factors)[k],
        forceKN=force[:, k].tolist(),
        momentKNm=moment[k].tolist(),
        centerM=center.tolist(),
        meanKPa=(force[:, k] / area_sum).tolist(),
        peakKPa=float(traction[shape]),
        component=("XZ", "YZ", "ZZ")[shape[2]],
        pointM=face_pts[window][shape[:2]].tolist(),
        peakCase=list(factors)[shape[3]],
        residualKN=mismatch,
        fitKN=fit,
        nodes=nn,
        nodalLoadKN=float(abs(point @ coeff).max()),
        correctionKN=float(abs(force - seed[window].sum(axis=(0, 1)) @ coeff).max()),
    ), force[None]
