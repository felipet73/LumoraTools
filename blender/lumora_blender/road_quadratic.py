"""Nine-node Mindlin plate in natural coordinates [0,1]². SI, five DOFs per node."""

from math import sqrt
import numpy as np
from .road_grade import check

G = ((1 - sqrt(0.6)) / 2, 0.5, (1 + sqrt(0.6)) / 2)
W = (5 / 18, 4 / 9, 5 / 18)


def basis(t):
    return (1 - 3 * t + 2 * t * t, 4 * t * (1 - t), t * (2 * t - 1))


def shape(x, y):
    return np.outer(basis(x), basis(y)).ravel()


def gauss(a, b):
    for t, w in zip(G, W):
        yield a + (b - a) * t, w * (b - a)


def average(a, b):
    # Exact mean of the three Lagrange functions over a clipped interval.
    d = (b - a) ** 2 / 12
    u, v, w = basis((a + b) / 2)
    return u + 2 * d, v - 4 * d, w + 2 * d


def tire(xs, ys, at, y, c, k):
    length, width = c["wheelL"], c["wheelW"]
    a, b = xs
    u, v = ys
    lo, hi = max(u, y - width / 2), min(v, y + width / 2)
    if hi <= lo:
        return None
    cuts = [lo, hi]
    if k:
        cuts.extend(z for x in xs for q in (-length / 2, length / 2) if lo < (z := (at + q - x) / k) < hi)
    cuts.sort()
    load = np.zeros(9)
    for l, h in zip(cuts, cuts[1:]):
        for z, w in gauss(l, h):
            center = at - k * z
            x1, x2 = max(a, center - length / 2), min(b, center + length / 2)
            if x2 > x1:
                load += np.outer(
                    average((x1 - a) / (b - a), (x2 - a) / (b - a)), basis((z - u) / (v - u))
                ).ravel() * (w * (x2 - x1) / (length * width))
    return load


def interpolation(x, y):
    def axis(t):
        return np.array(basis(t)).T, np.array([4 * t - 3, 4 - 8 * t, 4 * t - 1]).T

    a, da = axis(x)
    b, db = axis(y)

    def product(p, q):
        return (p[:, :, None] * q[:, None, :]).reshape(-1, 9)

    return product(a, b), np.stack([product(da, b), product(a, db)], axis=1)


GX, GY = np.repeat(G, 3), np.tile(G, 3)
GW = np.outer(W, W).ravel()
N, D = interpolation(GX, GY)


def resultants(xy, E, h, d):
    jac = d @ xy
    a, b = jac[:, 0, :].T
    c, f = jac[:, 1, :].T
    det = a * f - b * c
    check(np.all(det > 1e-9), "Lámina Q9 invertida en un punto de Gauss.")
    inv = np.array([[f, -b], [-c, a]]).transpose(2, 0, 1) / det[:, None, None]
    grad = inv @ d
    strain = np.zeros((9, 6, 45))
    for r, z in ((0, 3), (3, 0)):
        strain[:, r, z::5] = strain[:, r + 2, z + 1 :: 5] = grad[:, 0]
        strain[:, r + 1, z + 1 :: 5] = strain[:, r + 2, z::5] = grad[:, 1]
    C = E / 0.96 * np.array([[1, 0.2, 0], [0.2, 1, 0], [0, 0, 0.4]])
    response = np.empty_like(strain)
    response[:, :3] = (C * (h**3 / 12)) @ strain[:, :3]
    response[:, 3:] = (C * h) @ strain[:, 3:]
    return response, strain, inv, det


def panel(xy, E, h, regions):
    response, strain, inv, det = resultants(xy, E, h, D)
    # Tie each covariant transverse shear at the two Gauss stations along
    # its derivative direction, retaining quadratic variation across it.
    shear = np.zeros((9, 2, 45))
    for i, t in enumerate((GX, GY)):
        for sign in (-1, 1):
            q = np.full(9, (1 + sign / sqrt(3)) / 2)
            n, d = interpolation(q, GY) if i == 0 else interpolation(GX, q)
            w = (0.5 + sign * sqrt(3) * (t - 0.5))[:, None]
            shear[:, i, 2::5] += w * d[:, i]
            tangent = d[:, i] @ xy
            for j in range(2):
                shear[:, i, 3 + j :: 5] -= w * n * tangent[:, j, None]
    shear = inv @ shear
    weight = (det * GW)[:, None, None]
    K = strain.reshape(-1, 45).T @ (response * weight).reshape(-1, 45)
    K += (5 * E * h / 14.4) * shear.reshape(-1, 45).T @ (shear * weight).reshape(-1, 45)
    # Use a separate 3x3 rule on the part of this panel inside each cut.
    rows = [response.reshape(54, 45)]
    for x, y, w in regions:
        _, d = interpolation(x, y)
        r = resultants(xy, E, h, d)[0]
        rows.append((r * w[:, None, None]).sum(axis=0))
    return K, np.vstack(rows)


def region(xs, ys, left, right, y, width, slope, area):
    a, b = xs
    u, v = ys
    lo, hi = max(a, left), min(b, right)
    low, high = max(u, y - width / 2), min(v, y + width / 2)
    z = low + GY * (high - low)
    return (
        (lo + GX * (hi - lo) - a) / (b - a),
        (z - u) / (v - u),
        GW * (hi - lo) * (high - low) * (1 - slope * z) / area,
    )
