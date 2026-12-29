"""Finite-width deck coupling and mesh-independent section gauges, in kN and m."""

from math import hypot, radians, tan
import numpy as np
from .road_grade import check
from . import road_quadratic as q9


def trace(boxes, station, center, width, last):
    """Exact section integral of the condensed polynomial shape functions.

    Select one side of each vertical edge. Project all five DOFs through the
    same weights and use their transpose for moments, forces and stiffness.
    """
    weights = {}
    for (a, b), (y, z), ids, T in boxes:
        if not (a <= station < b or station == last == b):
            continue
        lo, hi = max(y, center - width / 2), min(z, center + width / 2)
        if hi <= lo:
            continue
        r = (station - a) / (b - a)
        t = ((lo + hi) * 0.5 - y) / (z - y)
        if len(T) == 9:
            shape = np.outer(q9.basis(r), q9.average((lo - y) / (z - y), (hi - y) / (z - y))).ravel() @ T
        else:
            shape = np.array([(1 - r) * (1 - t), r * (1 - t), r * t, (1 - r) * t]) @ T
        for i, v in zip(ids, shape):
            if v:
                weights[i] = weights.get(i, 0.0) + float(v) * (hi - lo) / width
    check(abs(sum(weights.values()) - 1) < 1e-8, "El ancho de la unión sale del tablero.")
    return weights


def face_springs(boxes, x, y, L, W, width):
    """Project the web footprint on a plane section at each longitudinal station.

    Rigid transverse bearing seat, flexible along the web.  Integrate displacement
    and its first moment over the *web*, then evaluate at quadrature points on
    the *pad*.  The transpose returns both force and eccentric moment.  Do not
    truncate negative interpolation weights (unilateral law acts on displacement).
    """
    parts = [
        (xx, yy, ids, T)
        for xx, yy, ids, T in boxes
        if xx[0] < x + L / 2 and xx[1] > x - L / 2 and yy[0] < y + width / 2 and yy[1] > y - width / 2
    ]
    knots = sorted(
        {x - L / 2, x + L / 2} | {a for xx, *_ in parts for a in xx if x - L / 2 < a < x + L / 2}
    )
    for left, right in zip(knots, knots[1:]):
        for station, dx in q9.gauss(left, right):
            rows = {}
            for (a, b), (u, v), ids, T in parts:
                if not a <= station < b:
                    continue
                for z, dz in q9.gauss(max(u, y - width / 2), min(v, y + width / 2)):
                    shape = q9.shape((station - a) / (b - a), (z - u) / (v - u)) @ T
                    for node, val in zip(ids, shape):
                        if val:
                            mean, slope = rows.get(node, (0.0, 0.0))
                            rows[node] = (
                                mean + val * dz / width,
                                slope + val * dz * 12 * (z - y) / width**3,
                            )
            dofs = [5 * i + 2 for i in sorted(rows)]
            coeff = np.array([rows[i] for i in sorted(rows)])
            check(
                len(dofs) and abs(coeff[:, 0].sum() - 1) < 1e-8 and abs(coeff[:, 1].sum()) < 1e-8,
                "Cobertura incompleta de la cara del apoyo.",
            )
            for dy, weight in q9.gauss(-W / 2, W / 2):
                yield dofs, coeff[:, 0] + dy * coeff[:, 1], dx * weight


def projection(first, second):
    ids = sorted(first.keys() | second.keys())
    P = np.array([[row.get(i, 0.0) for i in ids] for row in (first, second)])
    return ids, P


def moment_weight(x, z, left, right):
    """Integral of a linear couple on the part of a segment inside the gauge."""
    lo = max(x, left)
    hi = min(z, right)
    if hi <= lo:
        return 0.0, 0.0
    return (hi - lo) / (right - left), ((lo + hi) * 0.5 - x) / (z - x)


class Sections:
    def __init__(self, s, loc, ys, width, boxes):
        self.width = width
        self.length = s["contact"]["cut"]
        self.bounds = []
        self.by_web = {}
        self.panel_map = [[] for _ in boxes]
        self.regions = [[] for _ in boxes] if s["contact"].get("order") == 2 else None
        self.gauss = (
            [[s["slope"], s["contact"]["tol"], 0.0, 0.0, 0.0, 0.0] for _ in loc[:-1]]
            if self.regions is not None
            else None
        )
        radius = s["radius"]
        k = tan(radians(s["skew"]))
        # In plan(s,x,y), x is axis station. The exact line metric at
        # offset y differs from unity on a curve. The width follows the
        # transverse ordinate of the physical web (also for skew decks).
        slope = (1 + k * k) / radius if radius else 0.0
        for span, (start, end) in enumerate(zip(loc, loc[1:])):
            for g, y in enumerate(ys[1:-1], 1):
                u = y / radius if radius else 0.0
                dx = self.length / hypot(1 - u, k * u)
                check(dx < end - start, "Reduce la longitud del corte para que quepa en cada vano.")
                for n in range(5):
                    left = start + (end - start - dx) * n / 4
                    right = end if n == 4 else left + dx
                    index = len(self.bounds)
                    self.bounds.append([left, right, y])
                    self.by_web.setdefault((span, g), []).append(index)
                    area = (right - left) * width * (1 - slope * y)
                    total = 0.0
                    for i, ((a, b), (c, d), _, _) in enumerate(boxes):
                        length = min(right, b) - max(left, a)
                        if length <= 0:
                            continue
                        lo, hi = max(c, y - width / 2), min(d, y + width / 2)
                        if hi <= lo:
                            continue
                        weight = length * (hi - lo) * (1 - slope * (lo + hi) * 0.5) / area
                        self.panel_map[i].append((index, weight))
                        if self.regions is not None:
                            self.regions[i].append(
                                q9.region((a, b), (c, d), left, right, y, width, slope, area)
                            )
                        total += weight
                    check(abs(total - 1) < 1e-8, "Cobertura incompleta del corte de losa.")

    def start(self, n):
        self.values = np.zeros((len(self.bounds), 10, n))
        self.coverage = np.zeros(len(self.bounds))

    def panel(self, i, response):
        for j, (index, w) in enumerate(self.panel_map[i]):
            self.values[index, 4:] += (
                w * response if self.regions is None else response[54 + 6 * j : 60 + 6 * j]
            )

    def beam(self, span, g, x, z, left, right, V, T, N):
        for index in self.by_web[span, g]:
            w, t = moment_weight(x, z, *self.bounds[index][:2])
            if not w:
                continue
            self.coverage[index] += w
            r = self.values[index]
            r[0] += w * ((1 - t) * left + t * right)
            r[1] += w * V
            r[2] += w * T
            r[3] += w * N

    def finish(self, extrema, h):
        rows = []
        for box, v, coverage in zip(self.bounds, self.values, self.coverage):
            check(abs(coverage - 1) < 1e-8, "Cobertura incompleta del corte de viga.")
            # Demands of the same load case are integrated together, including
            # the signed axial force and bending at the upper fibre.
            stress = (v[3] + 6 * v[0] / h) / (1000 * self.width * h)
            pos, neg, swing, *_ = extrema(v)
            peak = np.maximum(pos, neg)
            p, n, delta, *_ = extrema(stress)
            rows.append(
                [
                    *box,
                    float(pos[0]),
                    float(neg[0]),
                    *map(float, peak[1:4]),
                    float(max(p, n)),
                    float(delta),
                    float(max(peak[4:6]) + peak[6]),
                    float(max(peak[7:])),
                    float(max(swing[4:6]) + swing[6]),
                ]
            )
            if self.gauss:
                rows[-1].extend([float(swing[2]), float(peak[6]), float(swing[6])])
        return dict(
            width=self.width,
            length=self.length,
            rows=rows,
            **(dict(gauss=self.gauss) if self.gauss else {})
        )
