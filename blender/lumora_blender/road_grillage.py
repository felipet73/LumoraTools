"""Elastic 3D grillage of a straight, unskewed span, SI units (m, kN).
The in-plane block is solved separately in road_modal. Unknowns w, dw/dx, dw/dy.
"""

from math import sqrt
import numpy as np
from .road_grade import check
from .road_structure import vehicles

BOUNDS = dict(
    panels=(4, 10),
    tolerance=(0.005, 0.4),
    track=(1, 2.6),
    edge=(0.1, 3),
    eccentric=(0, 0.2),
    damping=(0.01, 0.2),
    target=(0.7, 0.999),
    modes=(1, 18),
    steps=(0, 8),
    increment=(0.01, 0.15),
)


def validate(r, fields):
    p = r["spatial"]
    fields(p, BOUNDS)
    check(
        "structure" in r and all(type(p[k]) is int for k in ("panels", "steps", "modes")),
        "Activa el cálculo estructural e indica cantidades enteras de paneles, modos e incrementos.",
    )
    w = r["foundation"]["width"]
    a = r["structure"]
    check(
        (a["lanes"] - 1) * 3 + p["track"] + 2 * p["edge"] <= w and p["panels"] * a["girders"] <= 60,
        "Revisa el ancho disponible para las ruedas. Máximo 60 paneles por vano multiplicados por vigas.",
    )


def bending(EI, l):
    return (EI / l**3) * np.array(
        [
            [12, 6 * l, -12, 6 * l],
            [6 * l, 4 * l * l, -6 * l, 2 * l * l],
            [-12, -6 * l, 12, -6 * l],
            [6 * l, 2 * l * l, -6 * l, 4 * l * l],
        ],
        dtype=float,
    )


def torsion(b, h):
    a, t = max(b, h), min(b, h)
    return a * t**3 * (1 / 3 - 0.21 * (t / a) * (1 - t**4 / (12 * a**4)))


def transverse(a, p, w, shift):
    # Keep wheel eccentricity, including the cantilever outside the first/last girder.
    n = a["girders"]
    pitch = w / n
    wheels = np.zeros(3 * n)
    lanes = np.zeros_like(wheels)

    def load(v, y, force):
        u = y / pitch - 0.5
        j = max(0, min(n - 1, int(u)))
        if u < 0 or u >= n - 1:
            v[3 * j] += force
            v[3 * j + 2] += force * (u - j) * pitch
        else:
            v[3 * j] += force * (1 - (u - j))
            v[3 * (j + 1)] += force * (u - j)

    for lane in range(a["lanes"]):
        center = shift + lane * 3
        load(wheels, center - p["track"] / 2, 0.5)
        load(wheels, center + p["track"] / 2, 0.5)
        load(lanes, center, a["lane"])
    return wheels, lanes


def scenarios(a, p, w, l, m):
    n = a["girders"]
    dx = l / m
    lo = p["edge"] + p["track"] / 2
    hi = w - lo - 3 * (a["lanes"] - 1)
    weights = np.full(m + 1, dx)
    weights[[0, -1]] *= 0.5
    for shift in (lo, (lo + hi) / 2, hi):
        wheels, lanes = transverse(a, p, w, shift)
        uniform = np.outer(weights, lanes).ravel()
        for vehicle in vehicles(a):
            for sign in (1, -1):
                # Linear nodal interpolation. Extrema occur when any axle crosses a node.
                for x, _ in vehicle:
                    for j in range(m + 1):
                        f = uniform.copy()
                        for y, force in vehicle:
                            u = j + sign * (y - x) / dx
                            if u <= 0 or u >= m:
                                continue
                            i = int(u)
                            v = force * (1 + a["impact"]) * wheels
                            f[i * 3 * n : (i + 1) * 3 * n] += v * (1 - (u - i))
                            f[(i + 1) * 3 * n : (i + 2) * 3 * n] += v * (u - i)
                        yield f


def solve(a, p, w, depth, dead, l, m):
    n = a["girders"]
    dx = l / m
    pitch = w / n
    N = 3 * n * (m + 1)
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    G = E / 2.4
    K = np.zeros((N, N))
    elements = []

    def member(i, j, b, h, length, axis):
        d = [i, i + axis, j, j + axis]
        t = [i + 3 - axis, j + 3 - axis]
        B = bending(E * b * h**3 / 12, length)
        r = G * torsion(b, h) / length
        K[np.ix_(d, d)] += B
        K[np.ix_(t, t)] += np.array([[r, -r], [-r, r]])
        if axis == 1:
            elements.append((d, t, B, r))

    for k in range(m + 1):
        for g in range(n):
            i = 3 * (k * n + g)
            if k < m:
                member(i, i + 3 * n, a["web"], depth - a["slab"], dx, 1)
            if g + 1 < n:
                member(i, i + 3, dx * (0.5 if k in (0, m) else 1), a["slab"], pitch, 2)
    # Forks restrain vertical displacement and roll at the two end lines.
    free = [i for i in range(N) if i % 3 == 1 or 3 * n <= i < N - 3 * n]
    rhs = np.column_stack(list(scenarios(a, p, w, l, m)))
    gravity = np.zeros(N)
    gravity[::3] = dead * dx / n
    gravity[: 3 * n] *= 0.5
    gravity[-3 * n :] *= 0.5
    unit = np.zeros((N, len(free)))
    unit[free] = np.linalg.inv(K[np.ix_(free, free)])
    influence = np.zeros((4 * len(elements), len(free)))
    for j, (d, t, B, r) in enumerate(elements):
        influence[4 * j : 4 * j + 3] = B[:3] @ unit[d]
        influence[4 * j + 3] = r * (unit[t[0]] - unit[t[1]])
    # Project the same compliance matrix onto all live load positions.
    permanent = gravity[free, None]
    live = rhs[free]
    u = unit @ (permanent + live)
    design = influence @ (a["deadFactor"] * permanent + a["liveFactor"] * live)
    peaks = np.max(np.abs(design), axis=1).reshape(-1, 4)
    return dict(
        moment=float(peaks[:, 1:3].max()),
        shear=float(peaks[:, 0].max()),
        torque=float(peaks[:, 3].max()),
        deflection=float(np.abs(u[::3]).max() * 1000),
        twist=float(np.abs(u[2::3]).max() * 1000),
        positions=rhs.shape[1],
    )


def envelope(a, p, w, depth, dead, l):
    coarse, fine = [solve(a, p, w, depth, dead, l, m) for m in (p["panels"], 2 * p["panels"])]
    keys = ("moment", "shear", "torque", "deflection", "twist")
    gap = max(
        abs(fine[k] - coarse[k]) / max(fine[k], coarse[k], 1e-6) for k in ("moment", "torque", "deflection")
    )
    return dict(
        **{k: max(fine[k], coarse[k]) for k in keys},
        change=gap,
        positions=fine["positions"],
        panels=p["panels"] * 2,
    )
