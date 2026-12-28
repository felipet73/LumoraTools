"""Conforming rectangular Q4 plane stress in the wall's (u, global Z) plane.
kN, m. Condense all in-plane DOFs onto the existing 3D frame by virtual work.
"""

from math import ceil, sqrt
from functools import lru_cache

import numpy as np

from .frame_sparse import add

GAUSS = (-1 / sqrt(3), 1 / sqrt(3))
MAX_NODES = 1050


@lru_cache(maxsize=512)
def element(dx, dz, t, E):
    """Counterclockwise from lower left. Engineering shear strain, 2x2 integration."""
    nu = 0.2
    D = E / (1 - nu**2) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    k = np.zeros((8, 8))
    stresses = []
    for r in GAUSS:
        for s in GAUSS:
            x = np.array([s - 1, 1 - s, 1 + s, -1 - s]) / (2 * dx)
            z = np.array([r - 1, -1 - r, 1 + r, 1 - r]) / (2 * dz)
            B = np.zeros((3, 8))
            B[0, ::2], B[1, 1::2], B[2, ::2], B[2, 1::2] = x, z, z, x
            stresses.append(D @ B)
            k += B.T @ D @ B * t * dx * dz / 4
    return k, np.asarray(stresses)


def divisions(lines, step):
    result = []
    for a, b in zip(lines, lines[1:]):
        if b - a < 0.019999:
            raise ValueError("Líneas de malla a menos de 20 mm. Alinea bordes y niveles.")
        count = max(2, ceil((b - a) / step - 1e-9))
        if len(result) + count > MAX_NODES:
            raise ValueError("Exceso de divisiones en la malla")
        result.extend(a + i * (b - a) / count for i in range(count))
    return [*result, lines[-1]]


def mesh(width, levels, holes, step):
    """Offsets from the lower left. No stair-step approximation of rectangular voids."""
    if not 0.025 <= step <= 2 or len(holes) > 32:
        raise ValueError("Revisa el tamaño de malla o la cantidad de aberturas")
    beams = []
    for i, (a, b, c, d) in enumerate(holes):
        if not (0 < a < b < width and 0 <= c < d < levels[-1]):
            raise ValueError("El vano requiere dos jambas y un dintel dentro del muro")
        for e, f, g, h in holes[:i]:
            if min(b, f) >= max(a, e) and min(d, h) >= max(c, g):
                raise ValueError("Los vanos se solapan o se tocan")
        top = next((z for z in levels if z > c), None)
        if top is None or d >= top:
            raise ValueError("La abertura invade la conexión entre plantas")
        beams.append([a, b, d, top])
    for i, (a, b, z, top) in enumerate(beams):
        if any(i != j and top == t and min(b, f) > max(a, e) for j, (e, f, g, t) in enumerate(beams)):
            raise ValueError("Dinteles superpuestos dentro de una planta")
    xs = divisions(sorted({0, width, *(v for hole in holes for v in hole[:2])}), step)
    zs = divisions(sorted({*levels, *(v for hole in holes for v in hole[2:])}), step)
    nodes = {}
    cells = []
    bands = []

    def node(x, z):
        return nodes.setdefault((x, z), len(nodes))

    if len(xs) * len(zs) > MAX_NODES * 5:
        raise ValueError("Malla demasiado densa. Aumenta el paso en m.")
    for low, high in zip(zs, zs[1:]):
        for left, right in zip(xs, xs[1:]):
            x, z = (left + right) / 2, (low + high) / 2
            if any(a < x < b and c < z < d for a, b, c, d in holes):
                continue
            ratio = (high - low) / (right - left)
            if not 0.1 <= ratio <= 10:
                raise ValueError("Elemento alargado. Revisa el vano y reduce el paso.")
            cells.append([node(left, low), node(right, low), node(right, high), node(left, high)])
            bands.append(next((i for i, (a, b, c, d) in enumerate(beams) if a < x < b and c < z < d), -1))
            if len(nodes) > MAX_NODES:
                raise ValueError("Más de 1050 nodos por muro. Aumenta el paso en m.")
    return np.asarray(list(nodes)), np.array(cells), np.array(bands), beams


def interfaces(nodes, cells, levels, width, seat, slip):
    """C u + S f = R d. Rigid base, distributed floor resultants.
    At each upper level fit mean translation and rotation, leaving warping free.
    At the base the spring modes include the arm down to the footing soffit.
    """
    x, z = nodes.T
    base = np.flatnonzero(z == 0)
    n = 2 * len(base)
    size = n + 3 * (len(levels) - 1)
    C = np.zeros((size, 2 * len(nodes)))
    R = np.zeros((size, 3 * len(levels)))
    S = np.zeros((size, size))
    C[np.arange(n), np.column_stack((2 * base, 2 * base + 1)).ravel()] = 1
    R[:n:2, 0] = 1
    R[1:n:2, 1] = 1
    R[1:n:2, 2] = x[base] - width / 2
    if seat:
        kz, kr, arm = seat
        mode = R[:n, 2] - arm * R[:n, 0]
        S[:n, :n] = np.outer(R[:n, 1], R[:n, 1]) / kz + np.outer(mode, mode) / kr
    for i, level in enumerate(levels[1:]):
        # Consistent tributary lengths along the upper edge just below the slab.
        edges = cells[z[cells[:, 2]] == level][:, [3, 2]]
        ids = np.unique(edges)
        weights = np.zeros(len(x))
        np.add.at(weights, edges, ((x[edges[:, 1]] - x[edges[:, 0]]) / 2)[:, None])
        if len(ids) < 2 or abs(sum(weights) - width) > 1e-6:
            raise ValueError("Falta contacto continuo con la planta superior")
        A = np.column_stack((np.ones(len(ids)), x[ids] - width / 2))
        left = A.T * weights[ids]
        fit = np.linalg.solve(left @ A, left)
        j = n + 3 * i
        C[j, 2 * ids] = weights[ids] / width
        C[j + 1 : j + 3, 2 * ids + 1] = fit
        R[j : j + 3, 3 * i + 3 : 3 * i + 6] = np.eye(3)
        if slip:
            S[j, j] = 1 / slip
    return C, R, S


def condense(K, F, C, R, S):
    """Schur complement via constrained solves. K alone has three rigid modes."""
    n = len(K)
    scale = K.diagonal().max()
    system = np.block([[K / scale, -C.T], [-C, -S * scale]])
    rhs = np.zeros((len(system), R.shape[1] + 1))
    rhs[n:, :-1] = -R
    rhs[:n, -1] = F / scale
    try:
        solution = np.linalg.solve(system, rhs)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Malla desconectada o restricciones incompatibles") from exc
    if not np.isfinite(solution).all() or np.max(abs(system @ solution - rhs)) > 1e-7:
        raise ValueError("Sin equilibrio en la condensación del muro")
    reactions = R.T @ solution[n:] * scale
    stiffness = reactions[:, :-1]
    return (stiffness + stiffness.T) / 2, -reactions[:, -1], solution[:n]


class Panel:
    def __init__(self, model, p, holes, settings):
        self.part = p
        self.name = p["name"]
        self.holes = holes
        a = self.axis = int(p["size"][1] > p["size"][0])
        self.t = p["size"][1 - a]
        width = p["size"][a]
        bars = sorted((b for b in model["bars"] if b["name"] == self.name), key=lambda b: b["start"][2])
        self.ids = [bars[0]["i"], *[b["j"] for b in bars]]
        self.z0 = p["lo"][2]
        self.levels = [round(model["nodes"][i]["xyz"][2] - self.z0, 5) for i in self.ids]
        if self.levels[0] != 0 or abs(self.levels[-1] - p["size"][2]) > 1e-5:
            raise ValueError("Alinea base y coronación con los niveles del modelo")
        self.slab_names = []
        for level in self.levels[1:]:
            slabs = [
                s
                for s in model["parts"]
                if s["kind"] == "IfcSlab"
                and abs(s["level"] - self.z0 - level) < 1e-5
                and all(min(p["hi"][i], s["hi"][i]) - max(p["lo"][i], s["lo"][i]) > 0 for i in range(2))
            ]
            self.slab_names.append([s["name"] for s in slabs])
            if any(c < level and d > level - s["size"][2] + 1e-6 for s in slabs for _, _, c, d in holes):
                raise ValueError("El hueco invade el espesor de la losa")
        # Coincident structure inside a supposed opening invalidates both
        # the clear span and the simple volume subtraction.
        for left, right, bottom, top in holes:
            for other in model["parts"]:
                if other["name"] == self.name:
                    continue
                lo, hi = p["lo"].copy(), p["hi"].copy()
                lo[a] += left
                hi[a] = p["lo"][a] + right
                lo[2] += bottom
                hi[2] = self.z0 + top
                if all(min(hi[i], other["hi"][i]) - max(lo[i], other["lo"][i]) > 1e-5 for i in range(3)):
                    raise ValueError("La abertura intersecta " + other["name"])
        self.nodes, self.cells, self.bands, self.beams = mesh(width, self.levels, holes, settings["step"])
        self.dofs = np.asarray([[2 * i, 2 * i + 1] for i in range(len(self.nodes))])[self.cells].reshape(
            -1, 8
        )
        bottom = self.nodes[self.cells[:, 0]]
        dims = self.nodes[self.cells[:, 2]] - bottom
        centers = bottom + dims / 2
        self.area = dims[:, 0] * dims[:, 1]
        self.volume = p["volume"] - sum((b - a) * (d - c) * self.t for a, b, c, d in holes)
        if self.volume <= 0:
            raise ValueError("Volumen neto de muro inválido")
        # Distribute the net self-weight once. Slab overlap is already removed
        # by frame_geometry._volume. Keep story lumping for seismic mass.
        weight = self.volume * p["density"] * self.area / self.area.sum()
        self.weights = np.zeros(len(self.levels))
        for z, w in zip(centers[:, 1], weight):
            i = int(np.searchsorted(self.levels, z)) - 1
            r = (z - self.levels[i]) / (self.levels[i + 1] - self.levels[i])
            self.weights[i : i + 2] += w * np.array([1 - r, r])
        E = 4700 * sqrt(p["fc"]) * 1000 * settings["modulus"]
        elements = [
            element(round(dx, 9), round(dz, 9), self.t, E * (settings["coupling"] if band >= 0 else 1))
            for (dx, dz), band in zip(dims, self.bands)
        ]
        self.k = np.stack([e[0] for e in elements])
        self.stress = np.stack([e[1] for e in elements])
        self.loads = np.zeros((len(self.cells), 8))
        self.loads[:, 1::2] = -weight[:, None] / 4
        K = np.zeros((2 * len(self.nodes),) * 2)
        F = np.zeros(len(K))
        np.add.at(K, (self.dofs[:, :, None], self.dofs[:, None, :]), self.k)
        np.add.at(F, self.dofs, self.loads)
        seat = None
        from .wall_footing import attached

        self.pad = attached(model, p)
        if settings["soil"]:
            if not self.pad:
                raise ValueError("Define la zapata centrada antes de usar el módulo de balasto")
            dx, dy, h = self.pad["size"]
            kz = dx * dy * settings["soil"]
            seat = kz, kz * self.pad["size"][a] ** 2 / 12, h
        C, R, S = interfaces(self.nodes, self.cells, self.levels, width, seat, settings["joint"])
        self.K, self.f, self.recovery = condense(K, F, C, R, S)
        # theta in the membrane is positive when the right side rises.
        self.global_dof = np.array([6 * i + j for i in self.ids for j in (a, 2, 4 - a)])
        self.sign = np.tile([1, 1, 1 if a else -1], len(self.ids))

    def assemble(self, K, F, weights):
        idx = self.global_dof
        add(K, idx, self.K * np.outer(self.sign, self.sign))
        F[idx, 0] += self.f * self.sign
        weights[self.ids, 0] += self.weights

    def recover(self, model):
        u = np.vstack([model["nodes"][i]["displacements"] for i in self.ids])
        d = (
            u.reshape(len(self.ids), 6, -1)[:, [self.axis, 2, 4 - self.axis]].reshape(len(self.sign), -1)
            * self.sign[:, None]
        )
        motion = self.recovery[:, :-1] @ d
        motion[:, 0] += self.recovery[:, -1]
        force = self.K @ d
        force[:, 0] -= self.f
        return motion, force.reshape(-1, 3, d.shape[1])
