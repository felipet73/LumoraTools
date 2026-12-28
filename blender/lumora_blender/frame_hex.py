"""Local linear elasticity in kN, m. Rectangular HEX8 with Wilson modes.

Three translational DOFs per vertex. Integrate the nine internal displacement
modes and eliminate them at element level. The incompatible modes have zero
mean strain for an affine brick. They greatly reduce parasitic shear in bending.
"""

from functools import lru_cache
from itertools import product

import numpy as np

from .frame_sparse import Assembly, add

BITS = np.array(list(product((0, 1), repeat=3)))
SIGNS = 2 * BITS - 1
GAUSS = SIGNS / np.sqrt(3)
# Normal stresses first, then engineering shear XY, YZ, ZX
PAIRS = ((0, 0), (1, 1), (2, 2), (0, 1), (1, 2), (2, 0))


@lru_cache(maxsize=256)
def brick(size, fc):
    if not (np.isfinite((*size, fc)).all() and min(*size, fc) > 0):
        raise ValueError("Dimensión o resistencia inválida en el sólido")
    E, nu = 4.7e6 * np.sqrt(fc), 0.2
    G = E / (2 * (1 + nu))
    D = np.diag([2 * G] * 3 + [G] * 3)
    D[:3, :3] += 2 * G * nu / (1 - 2 * nu)
    B = np.zeros((8, 6, 33))
    for k, pos in enumerate(GAUSS):
        # Physical gradients of the trilinear functions and (1-xi_i²).
        grad = np.empty((11, 3))
        for i in range(3):
            j, other = (i + 1) % 3, (i + 2) % 3
            grad[:8, i] = (
                SIGNS[:, i]
                * (1 + SIGNS[:, j] * pos[j])
                * (1 + SIGNS[:, other] * pos[other])
                / (4 * size[i])
            )
        grad[8:] = np.diag(-4 * pos / size)
        for row, (i, j) in enumerate(PAIRS):
            B[k, row, i::3] = grad[:, j]
            if i != j:
                B[k, row, j::3] = grad[:, i]
    C = D @ B
    full = (B.transpose(0, 2, 1) @ C).sum(axis=0) * np.prod(size) / 8
    internal = np.linalg.solve(full[24:, 24:], full[24:, :24])
    return full[:24, :24] - full[:24, 24:] @ internal, C[:, :, :24] - C[:, :, 24:] @ internal


def assemble(points, cells, sizes, material, mapped=None):
    K = Assembly(len(points), translations_only=True)
    recover = []
    for nodes, size, fc in zip(cells, sizes, material, strict=True):
        k, stress = (
            mapped[len(recover)] if mapped and len(recover) in mapped else brick(tuple(size), float(fc))
        )
        dof = (nodes[:, None] * 3 + np.arange(3)).ravel()
        add(K, dof, k)
        recover.append(stress)
    return K, recover


def solve(points, cells, sizes, material, loads, fixed, imposed, mapped=None, nominal=None):
    """Dirichlet lifting, free residual and independent six-component balance."""
    K, recover = assemble(points, cells, sizes, material, mapped)
    if not len(fixed) or len(fixed) >= len(points):
        raise ValueError("Sin contorno de corte o sin nudos libres en el sólido")
    free = np.ones(len(points), dtype=bool)
    free[fixed] = False
    lift = np.zeros_like(loads)
    lift[fixed] = imposed
    rhs = loads.reshape(len(K), -1) - K @ lift.reshape(len(K), -1)
    delta = K.solve(
        rhs,
        [{"xyz": p} for p in (points if nominal is None else nominal)],
        np.flatnonzero(free.repeat(3)),
        [],
        brick_sizes=sizes,
    )
    U = delta.reshape(loads.shape) + lift
    internal = (K @ U.reshape(len(K), -1)).reshape(loads.shape)
    reactions = internal - loads
    reactions[free] = 0
    origin = (points.min(axis=0) + points.max(axis=0)) / 2

    def wrench(f):
        moments = np.cross((points - origin)[:, None, :], f.transpose(0, 2, 1))
        return np.vstack([f.sum(axis=0), moments.sum(axis=0).T])

    total = wrench(loads)
    balance = np.max(abs(wrench(reactions) + total) / np.maximum(1, abs(total)))
    if not balance < 1e-6:
        raise ValueError("Desequilibrio de fuerzas o momentos en el submodelo")
    return U, recover, dict(K.stats, balance=float(balance), loads=total.tolist())


def sections(mesh, U, recover, axes, center, thickness):
    """Average Gauss stresses over the footprint and integrate through thickness.

    M is positive for tension on the negative face, W = U × V.
    """
    u, v, w = axes
    sign = -1 if (u, v) == (0, 2) else 1
    index = {tuple(sorted(p)): i for i, p in enumerate(PAIRS)}
    rows = [index[tuple(sorted(p))] for p in ((u, u), (v, v), (u, v), (u, w), (v, w))]
    coords = mesh.get("nominal", mesh["points"])
    columns = []
    group = {}
    reports = []
    for idx in np.flatnonzero(mesh["target"]):
        nodes, dims = mesh["cells"][idx], mesh["sizes"][idx]
        lower = coords[nodes[0]]
        key = tuple(lower[[u, v]])
        if key not in group:
            group[key] = len(reports)
            columns.append(nodes)
            reports.append([*key, dims[u], dims[v]])
    actions = np.zeros((len(reports), 8, U.shape[-1]))
    depth = np.zeros(len(reports))
    for idx in np.flatnonzero(mesh["target"]):
        nodes, dims = mesh["cells"][idx], mesh["sizes"][idx]
        lower = coords[nodes[0]]
        i = group[tuple(lower[[u, v]])]
        depth[i] += dims[w]
        offset = sign * (lower[w] + dims[w] * (1 + GAUSS[:, w]) / 2 - center)
        weights = mesh["jac"][idx] if "jac" in mesh else np.ones(8)
        stresses = (recover[idx] @ U[nodes].reshape(24, -1))[:, rows] * (
            weights * (dims[w] / weights.sum())
        )[:, None, None]
        actions[i, :3] += stresses[:, :3].sum(axis=0)
        actions[i, 3:6] -= np.einsum("i,ijk->jk", offset, stresses[:, :3])
        actions[i, 6:] += sign * stresses[:, 3:].sum(axis=0)
    if not len(reports) or not np.allclose(depth, thickness, rtol=1e-8, atol=1e-9):
        raise ValueError("Sección incompleta en el sólido")
    if "nominal" in mesh:
        face = np.flatnonzero(BITS[:, w] == 0)[[0, 1, 3, 2]]
        mesh["polygons"] = mesh["points"][np.array(columns)[:, face]][:, :, [u, v]]
    return np.array(reports), actions
