"""Horizontal frame block of the bridge, lumped diaphragm masses and CQC spectrum."""

from math import pi, sqrt
import numpy as np
from .road_grillage import bending
from .road_grade import check


def combine(omega, zeta, values):
    ratio = omega[:, None] / omega[None, :]
    rho = (
        8
        * zeta**2
        * (1 + ratio)
        * ratio**1.5
        / ((1 - ratio**2) ** 2 + 4 * zeta**2 * ratio * (1 + ratio) ** 2)
    )
    return np.sqrt(np.maximum(0, np.sum((rho @ values) * values, axis=0)))


def modal(a, p, f, h, locations, supports, quake):
    w = f["width"]
    n = len(locations)
    N = 3 * n
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    area = w * a["slab"] + a["girders"] * a["web"] * (h - a["slab"])
    pitch = w / a["girders"]
    inertia = a["slab"] * w**3 / 12 + sum(
        a["web"] * (h - a["slab"]) * (a["web"] ** 2 / 12 + (pitch * (j + 0.5) - w / 2) ** 2)
        for j in range(a["girders"])
    )
    K = np.zeros((N, N))
    mass = np.zeros(N)
    springs = []
    for i, (s, node) in enumerate(zip(supports, quake["nodes"])):
        # ux, uy and yaw of the diaphragm at each bearing line.
        j = 3 * i
        b = s["stem"]
        H = s["height"]
        iy = b * w**3 / 12 if s["side"] else pi * b**4 / 64
        count = s["count"]
        kz = a["kv"] * count * f["efficiency"]
        lever = (3 * s["diameter"]) ** 2 * ((count / 2) ** 2 - 1) / 12
        ky = 1 / (
            1 / a["bearing"]
            + H**3 / (3 * E * iy)
            + 1 / (a["kh"] * count * f["efficiency"])
            + (H + s["capDepth"]) ** 2 / (kz * lever)
        )
        kx = node["stiffness"]
        offset = w * p["eccentric"]
        spring = np.array(
            [[kx, 0, -offset * kx], [0, ky, 0], [-offset * kx, 0, kx * (offset**2 + w * w / 12)]]
        )
        springs.append(spring)
        K[j : j + 3, j : j + 3] += spring
        m = node["weight"] / 9.81
        mass[j : j + 3] = [m, m, m * w**2 / 12]
        if not i:
            continue
        l = locations[i] - locations[i - 1]
        idx = [j - 3, j]
        K[np.ix_(idx, idx)] += E * area / l * np.array([[1, -1], [-1, 1]])
        idx = [j - 2, j - 1, j + 1, j + 2]
        K[np.ix_(idx, idx)] += bending(E * inertia, l)
    inv = 1 / np.sqrt(mass)
    eig, V = np.linalg.eigh(inv[:, None] * K * inv[None, :])
    check(eig[0] > 0, "Mecanismo en el tablero. Revisa apoyos y rigideces.")
    k = min(N, p["modes"])
    omega = np.sqrt(eig[:k])
    modes = inv[:, None] * V[:, :k]
    periods = 2 * pi / omega
    spectrum = 9.81 * a["sa"] * np.minimum(1.0, a["corner"] / periods)
    directions = []
    participation = []
    for axis in range(2):
        gamma = mass[axis::3] @ modes[axis::3]
        effective = gamma**2 / mass[axis::3].sum()
        participation.append(effective)
        u = (modes * (gamma * spectrum / eig[:k])).T
        reactions = np.hstack([u[:, 3 * i : 3 * i + 3] @ spring.T for i, spring in enumerate(springs)])
        force = combine(omega, p["damping"], reactions).reshape(n, 3)
        drift = combine(omega, p["damping"], u).reshape(n, 3)
        base = combine(omega, p["damping"], reactions[:, axis::3].sum(axis=1, keepdims=True))[0]
        directions.append((force, drift, base))

    def pair(x, y):
        return float(max(x + 0.3 * y, y + 0.3 * x))

    nodes = []
    for i in range(n):
        nodes.append(
            dict(
                force=pair(*(np.linalg.norm(frc[i, :2]) for frc, _, _ in directions)),
                yaw=pair(*(frc[i, 2] for frc, _, _ in directions)),
                drift=1000 * pair(*(np.linalg.norm(u[i, :2]) + w / 2 * u[i, 2] for _, u, _ in directions)),
            )
        )
    return dict(
        modes=[dict(period=float(t), x=float(x), y=float(y)) for t, x, y in zip(periods, *participation)],
        massX=float(participation[0].sum()),
        massY=float(participation[1].sum()),
        baseX=float(directions[0][2]),
        baseY=float(directions[1][2]),
        nodes=nodes,
    )
