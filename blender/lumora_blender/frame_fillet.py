"""Physical fillets on through openings. Distances in metres.

The nominal grid is a chart for the solid. Displace its corner along the
bisector and fade to zero over one radius on the material side. All meshes
subdivide the same inscribed polygon, including the tangencies.
"""

from itertools import product
from functools import lru_cache
import numpy as np
from .frame_surface import cutouts
from .frame_hex import GAUSS, SIGNS, PAIRS

EPS = 1e-8
N = 4
D = np.arange(N + 1) / N
SHIFT = (2 - D - np.sqrt(2 - D * D)) / 2
# Net additional material per corner of the polygonal hole, divided by R².
GAIN = float(((SHIFT[1:] + SHIFT[:-1]) * np.diff(D)).sum())


def corners(host, axes, domain, radius):
    if not np.isfinite(radius) or radius < 0:
        raise ValueError("Radio de vano inválido")
    if not radius:
        return []
    uv = list(axes[:2])
    result = []
    for hole in cutouts(host):
        for sides in product(("lo", "hi"), repeat=2):
            point = np.array([hole[s][k] for s, k in zip(sides, uv)])
            sign = np.array([1 if s == "lo" else -1 for s in sides])
            if any(abs(point[j] - host[s][k]) < EPS for j, (s, k) in enumerate(zip(sides, uv))):
                continue
            if np.any(point + radius <= domain[0][uv] + EPS) or np.any(
                point - radius >= domain[1][uv] - EPS
            ):
                continue
            if np.any(point - radius < domain[0][uv] - EPS) or np.any(
                point + radius > domain[1][uv] + EPS
            ):
                raise ValueError("Un corte atraviesa el redondeo. Cambia el margen")
            if any(
                hole["hi"][k] - hole["lo"][k] < 2 * radius - EPS
                or abs(point[j] - host[s][k]) < radius - EPS
                for j, (s, k) in enumerate(zip(sides, uv))
            ):
                raise ValueError("El radio supera el vano o su ligamento libre")
            if any(np.max(abs(point - other)) < 2 * radius - EPS for other, _ in result):
                raise ValueError("Redondeos superpuestos")
            result.append((point, sign))
    return result


def transform(xy, arcs, radius, inverse=False):
    """Bilinear on each chart rectangle, invert along the unchanged x−y."""
    out = xy.copy()
    for corner, sign in arcs:
        local = (xy - corner) * sign / radius
        touched = np.flatnonzero((abs(local) < 1).all(axis=1))
        q = local[touched]
        if not len(q):
            continue

        def shift(s):
            factors = np.interp(s, np.r_[-1, D], np.r_[0, SHIFT])
            return factors.prod(axis=1) / SHIFT[0]

        if not inverse:
            out[touched] += shift(q)[:, None] * (radius * sign)
        else:
            lo = np.maximum(0, q.min(axis=1))
            hi = np.full(len(q), SHIFT[0])
            if np.any(lo > hi + EPS) or np.any(shift(q - lo[:, None]) < lo - EPS):
                raise ValueError("Punto en el vacío del vano redondeado")
            for _ in range(42):
                mid = (lo + hi) / 2
                low = shift(q - mid[:, None]) > mid
                lo[low] = mid[low]
                hi[~low] = mid[~low]
            out[touched] -= hi[:, None] * (radius * sign)
    return out


def lines(arcs, radius, axes):
    extra = [set() for _ in range(3)]
    for corner, sign in arcs:
        for j, k in enumerate(axes[:2]):
            extra[k].update(np.round(corner[j] + radius * sign[j] * np.r_[-1, D], 10))
    return extra


# Row gradients in natural coordinates.
SHAPE = np.prod(1 + GAUSS[:, None] * SIGNS, axis=2) / 8
DN = SHAPE[:, :, None] * SIGNS / (1 + GAUSS[:, None] * SIGNS)


@lru_cache(maxsize=512)
def mapped(offsets, fc):
    """Non-affine HEX8. Zero mean enhanced strains preserve the affine patch."""
    xyz = np.reshape(offsets, (8, 3))
    J = DN.transpose(0, 2, 1) @ xyz
    jac = np.linalg.det(J)
    if not np.isfinite(jac).all() or jac.min() <= 0 or np.linalg.cond(J).max() > 35:
        raise ValueError("Jacobiano inválido en el redondeo")
    E, nu = 4.7e6 * np.sqrt(fc), 0.2
    G = E / (2 * (1 + nu))
    elastic = np.diag([2 * G] * 3 + [G] * 3)
    elastic[:3, :3] += 2 * G * nu / (1 - 2 * nu)
    grad = np.empty((8, 11, 3))
    inv = np.linalg.inv(J).transpose(0, 2, 1)
    grad[:, :8] = DN @ inv
    modes = (-2 * GAUSS[:, :, None]) * inv
    grad[:, 8:] = modes - np.average(modes, axis=0, weights=jac)
    B = np.zeros((8, 6, 33))
    for row, (i, j) in enumerate(PAIRS):
        B[:, row, i::3] = grad[:, :, j]
        if i != j:
            B[:, row, j::3] = grad[:, :, i]
    C = elastic @ B
    k = np.einsum("i,ijk->jk", jac, B.transpose(0, 2, 1) @ C)
    internal = np.linalg.solve(k[24:, 24:], k[24:, :24])
    return k[:24, :24] - k[:24, 24:] @ internal, C[:, :, :24] - C[:, :, 24:] @ internal, jac


def apply(grid, zone, arcs, radius):
    uv = list(grid["axes"][:2])
    nominal = grid["points"]
    physical = nominal.copy()
    physical[:, uv] = transform(nominal[:, uv], arcs, radius)
    changed = np.any(abs(physical - nominal) > 1e-10, axis=1)
    touched = changed[grid["cells"]].any(axis=1)
    if not touched.any() or any(
        (mask & touched).any() for name, mask in grid["masks"].items() if name != zone["name"]
    ):
        raise ValueError("El redondeo afecta otra pieza o queda fuera del sólido")
    if any(changed[list(ids)].any() for ids in grid["cuts"].values()):
        raise ValueError("El corte desplaza el borde del redondeo")
    blocks = {}
    jac = np.repeat((grid["sizes"].prod(axis=1) / 8)[:, None], 8, axis=1)
    for i in np.flatnonzero(touched):
        pts = physical[grid["cells"][i]]
        k, c, jac[i] = mapped(tuple((pts - pts[0]).round(12).ravel()), float(grid["fc"][i]))
        blocks[i] = (k, c)
    t = grid["host"]["size"][grid["axes"][2]]
    gain = len(arcs) * GAIN * radius**2 * t
    if not np.isclose(jac.sum() - grid["sizes"].prod(axis=1).sum(), gain, atol=1e-10, rtol=1e-7):
        raise ValueError("Volumen del redondeo inconsistente")
    # Include all cells that can intersect a fixed gauge after mapping.
    grid["target"] |= touched & grid["masks"][zone["name"]]
    grid.update(
        nominal=nominal,
        points=physical,
        mapped=blocks,
        jac=jac,
        arcs=arcs,
        radius=radius,
        weights=jac @ SHAPE,
        added=gain,
    )


def overlap(polygons, bounds):
    """Area clipped to the actual fixed gauge (Sutherland–Hodgman)."""
    a, b, c, d = bounds
    lo = polygons.min(axis=1)
    hi = polygons.max(axis=1)
    active = (lo[:, 0] < b) & (hi[:, 0] > a) & (lo[:, 1] < d) & (hi[:, 1] > c)
    out = np.zeros(len(polygons))
    complete = active & (lo[:, 0] >= a) & (hi[:, 0] <= b) & (lo[:, 1] >= c) & (hi[:, 1] <= d)
    p = polygons[complete]
    out[complete] = abs(
        (
            (p[:, 1, 0] - p[:, 3, 0]) * (p[:, 2, 1] - p[:, 0, 1])
            - (p[:, 1, 1] - p[:, 3, 1]) * (p[:, 2, 0] - p[:, 0, 0])
        )
        / 2
    )
    for i in np.flatnonzero(active & ~complete):
        poly = list(polygons[i])
        for k, x, s in ((0, a, 1), (0, b, -1), (1, c, 1), (1, d, -1)):
            if not poly:
                break
            prev = poly[-1]
            clipped = []
            for pt in poly:
                inside = s * (pt[k] - x) >= 0
                if inside != (s * (prev[k] - x) >= 0):
                    clipped.append(prev + (pt - prev) * ((x - prev[k]) / (pt[k] - prev[k])))
                if inside:
                    clipped.append(pt)
                prev = pt
            poly = clipped
        if len(poly) >= 3:
            p = np.array(poly) - poly[0]
            out[i] = abs(p[:-1, 0] @ p[1:, 1] - p[:-1, 1] @ p[1:, 0]) / 2
    return out
