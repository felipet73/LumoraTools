"""Project IDF, conditioned D8 catchments, HDS-5 and HEC-14 preliminary checks (SI)."""

from collections import defaultdict, deque
from heapq import heappush, heappop
import math
from .road_grade import check
from . import road_geometry as geo


def validate(w, fields):
    h = w["hydro"]
    fields(
        h,
        dict(grid=(0.25, 100), snap=(0, 500), footRate=(0, 1e7), headWidth=(0.1, 2), drainDiameter=(0.05, 1)),
    )
    check(
        isinstance(h.get("source"), str)
        and 0 < len(h["source"].strip()) <= 160
        and isinstance(h.get("idf"), list)
        and 2 <= len(h["idf"]) <= 500,
        "Indica la fuente y la tabla IDF del proyecto.",
    )
    periods = defaultdict(list)
    for r in h["idf"]:
        fields(r, dict(period=(1, 10000), minutes=(0.1, 14400), rain=(0.01, 2000)))
        periods[r["period"]].append((r["minutes"], r["rain"]))
    for pairs in periods.values():
        rows = sorted(pairs)
        check(
            len(rows) >= 2 and all(a < c and b >= d for (a, b), (c, d) in zip(rows, rows[1:])),
            "Cada período IDF requiere dos o más duraciones únicas e intensidad no creciente.",
        )
    for x in w["crossings"]:
        fields(x, dict(duration=(0.1, 14400), peak=(30, 14400), drop=(0, 20)))
        if x.get("granular"):
            fields(x, dict(d16=(0.001, 2000), d84=(0.001, 2000)))
        check(
            type(x.get("auto")) is bool
            and type(x.get("granular")) is bool
            and (not x["granular"] or x["d84"] >= x["d16"]),
            "Revisa la cuenca y granulometría del lecho.",
        )
        intensity(h["idf"], x["period"], x["duration"])


def intensity(rows, period, t):
    pairs = sorted((r["minutes"], r["rain"]) for r in rows if r["period"] == period)
    for (a, y), (b, z) in zip(pairs, pairs[1:]):
        if a <= t <= b and a < b:
            return y * (z / y) ** (math.log(t / a) / math.log(b / a))
    raise ValueError("Falta el período o la duración está fuera de la curva IDF. No se extrapola.")


class Watershed:
    """Sample one terrain once, then reuse the drainage tree for every alignment and grade."""

    def __init__(self, tin, step):
        x0, y0, x1, y1 = [round(c, 3) for c in tin.bound]
        self.x, self.y, self.step = x0, y0, step
        nx, ny = math.floor((x1 - x0) / step + 1e-8), math.floor((y1 - y0) / step + 1e-8)
        check(
            nx >= 3 and ny >= 3 and nx * ny <= 160000,
            "Ajusta el paso de cuencas a la extensión del TIN (3 × 3 a 160 000 celdas).",
        )
        self.nx, self.ny = nx, ny
        # Canonicalise the input vertices before interpolation. Blender stores mesh
        # coordinates as floats. Rounding the interpolated level alone can send a
        # half-mm tie down a different D8 branch on a subsequent replay.
        from functools import lru_cache

        @lru_cache(maxsize=2048)
        def vertex(x, y, z):
            return tuple(round(v, 3) for v in (x, y, z))

        z = self.z = {}
        for j in range(ny):
            for i in range(nx):
                x = x0 + step * (i + 0.5)
                y = y0 + step * (j + 0.5)
                for source in tin.query((x - 0.001, y - 0.001, x + 0.001, y + 0.001)):
                    tri = tuple(vertex(*p) for p in source)
                    if geo.orient(*tri) <= 1e-12:
                        continue
                    if min(geo.orient(a, b, (x, y)) for a, b in zip(tri, tri[1:] + tri[:1])) >= -1e-8:
                        level = round(round(geo._height(tri, (x, y)), 8), 3)
                        check(
                            (i, j) not in z or z[i, j] == level, "El TIN contiene elevaciones superpuestas."
                        )
                        z[i, j] = level
        check(z, "Sin cobertura de terreno para la cuenca.")
        self._route()

    def neighbors(self, p):
        i, j = p
        for u in (-1, 0, 1):
            for v in (-1, 0, 1):
                if (u or v) and (i + u, j + v) in self.z:
                    if u and v and ((i + u, j) not in self.z or (i, j + v) not in self.z):
                        continue
                    yield (i + u, j + v), math.hypot(u, v)

    def _route(self):
        # Priority flood from the boundary. The parent breaks ties on filled flats without cycles.
        boundary = self.boundary = set()
        heap = []
        parent = {}
        filled = self.filled = {}
        for i, j in self.z:
            if any(q not in self.z for q in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))):
                boundary.add((i, j))
                filled[i, j] = self.z[i, j]
                heappush(heap, (self.z[i, j], (i, j)))
        while heap:
            h, p = heappop(heap)
            for q, _ in self.neighbors(p):
                if q not in filled:
                    parent[q] = p
                    filled[q] = max(h, self.z[q])
                    heappush(heap, (filled[q], q))
        up = self.up = defaultdict(list)
        down = {}
        self.flat = set()
        for p, h in filled.items():
            choices = [((h - filled[q]) / d, q) for q, d in self.neighbors(p) if h > filled[q]]
            if not choices:
                self.flat.add(p)
            dst = max(choices)[1] if choices else parent.get(p)
            if dst is not None:
                down[p] = dst
                up[dst].append(p)
        self.acc = {p: 1 for p in filled}
        pending = {p: len(v) for p, v in up.items()}
        queue = deque(p for p in filled if p not in pending)
        while queue:
            p = queue.popleft()
            if p in down:
                q = down[p]
                self.acc[q] += self.acc[p]
                pending[q] -= 1
                if pending[q] == 0:
                    queue.append(q)
        self.cache = {}

    def basin(self, point, snap):
        x, y = point[:2]
        s = self.step
        u, v = (x - self.x) / s, (y - self.y) / s
        r = max(s * 0.71, snap)
        candidates = []
        for i in range(max(0, math.floor(u - r / s)), min(self.nx, math.floor(u + r / s) + 1)):
            for j in range(max(0, math.floor(v - r / s)), min(self.ny, math.floor(v + r / s) + 1)):
                dist = math.hypot(i + 0.5 - u, j + 0.5 - v) * s
                if dist <= r and (i, j) in self.acc:
                    candidates.append((self.acc[i, j], -dist, (i, j)))
        if not candidates:
            return None
        count, offset, p = max(candidates)
        if p not in self.cache:
            if len(self.cache) >= 64:
                self.cache.pop(next(iter(self.cache)))
            cells = [p]
            for q in cells:
                cells.extend(self.up.get(q, ()))
            check(count == len(cells), "Error al acumular el drenaje.")
            members = set(cells)
            edges = []
            for i, j in sorted(cells):
                for other, a, b in (
                    ((i, j - 1), (i, j), (i + 1, j)),
                    ((i + 1, j), (i + 1, j), (i + 1, j + 1)),
                    ((i, j + 1), (i + 1, j + 1), (i, j + 1)),
                    ((i - 1, j), (i, j + 1), (i, j)),
                ):
                    if other not in members:
                        edges.append((a, b))
            # Compact integer grid edges. Directed CCW exteriors and CW holes preserve the signed area.
            check(len(edges) <= 12000, "Sube el paso de malla para reducir el contorno de la cuenca.")
            self.cache[p] = dict(
                cells=count,
                area=count * s * s / 10000,
                origin=[self.x, self.y],
                step=s,
                pour=list(p),
                probes=[[*q, self.z[q]] for q in cells[:: max(1, (len(cells) + 63) // 64)]],
                edge=any(q in self.boundary for q in cells),
                flat=sum(q in self.flat for q in cells),
                fill=max(self.filled[q] - self.z[q] for q in cells),
                outline=[[*a, *b] for a, b in edges],
            )
        return dict(self.cache[p], offset=-offset)


def critical(d, q):
    lo, hi = 0.0, math.pi
    for _ in range(50):
        angle = (lo + hi) / 2
        area = d * d * (angle - math.sin(angle) * math.cos(angle)) / 4
        if 9.81 * area**3 < q * q * d * math.sin(angle):
            lo = angle
        else:
            hi = angle
    return d * (1 - math.cos(angle)) / 2, q / area


def control(d, q, s, length, n, k, tail):
    # FHWA HDS-5, A.1/A.3: circular concrete, square-edged headwall. q in m3/s per opening.
    a = math.pi * d * d / 4
    dc, vc = critical(d, q)
    f = q / (a * math.sqrt(d))

    def free(f, depth, speed):
        return depth + speed * speed / 19.62 + d * (0.0098 * (1.811 * f) ** 2 - 0.5 * s)

    def drowned(f):
        return d * (0.0398 * (1.811 * f) ** 2 + 0.67 - 0.5 * s)

    if f <= 1.93:
        hi, regime = free(f, dc, vc), "free"
    elif f >= 2.21:
        hi, regime = drowned(f), "submerged"
    else:
        # Interpolate between the empirical domains, flag the transition for verification.
        t = (f - 1.93) / 0.28
        hi, regime = (
            (1 - t) * free(1.93, *critical(d, 1.93 * a * math.sqrt(d))) + t * drowned(2.21),
            "transition",
        )
    velocity = q / a
    loss = (1 + k) * velocity**2 / 19.62 + length * (n * velocity / (d / 4) ** (2 / 3)) ** 2
    ho = max(tail, (dc + d) / 2) + loss - s * length
    # HDS-5 3.6.3: do not apply the full-barrel approximation below 0.75 D.
    method = "full"
    if ho < 0.75 * d:
        ho = backwater(d, q, s, length, n, k, tail, dc)
        method = "step"
    elif ho < 1.2 * d:
        method = "approx"
    return dict(
        inletHead=hi,
        outletHead=ho,
        critical=dc,
        regime=regime,
        method=method,
        control="inlet" if hi >= ho else "outlet",
    )


def backwater(d, q, s, length, n, k, tail, dc):
    # Upstream standard-step energy balance on the subcritical branch.
    def section(y):
        theta = 2 * math.acos(1 - 2 * y / d)
        area = d * d * (theta - math.sin(theta)) / 8
        velocity = q / area
        return velocity * velocity / 19.62, (n * velocity / (2 * area / (d * theta)) ** (2 / 3)) ** 2

    y = max(tail, dc)
    if y >= d:
        return math.inf
    steps = max(12, min(80, math.ceil(length / d)))
    dx = length / steps
    for _ in range(steps):
        vh, sf = section(y)

        def balance(u):
            v, f = section(u)
            return u + v - y - vh + dx * (s - (f + sf) / 2)

        if balance(dc) >= 0:
            # The subcritical profile cannot reach the inlet. Its limiting
            # specific energy is critical. Entrance losses belong to the inlet curve.
            return dc + section(dc)[0]
        if balance(d) < 0:
            return math.inf
        lo, hi = dc, d
        for _ in range(28):
            m = (lo + hi) / 2
            if balance(m) < 0:
                lo = m
            else:
                hi = m
        y = hi
    return y + (1 + k) * section(y)[0]


def scour(d, q, s, x):
    # HEC-14 (2006), eq. 5.1 and tables 5.1–5.3. Noncohesive bed only.
    if not x["granular"] or x["drop"] > 4 * d:
        return None

    def interp(t, points):
        for (u, a), (v, b) in zip(points, points[1:]):
            if t <= v:
                return a + (b - a) * (t - u) / (v - u)
        return points[-1][1]

    radius = d / 4
    sigma = math.sqrt(x["d84"] / x["d16"])
    result = {}
    for key, a, b, e, slopes, drops in (
        ("depth", 2.27, 0.39, 0.06, [1, 1.03, 1.08, 1.12], [1, 1.22, 1.26, 1.34]),
        ("width", 6.94, 0.53, 0.08, [1, 1.28, 1.28, 1.28], [1, 1.51, 1.54, 1.66]),
        ("length", 17.10, 0.47, 0.10, [1, 1.17, 1.17, 1.17], [1, 0.73, 0.73, 0.73]),
    ):
        cs = interp(100 * s, list(zip((0, 2, 5, 7), slopes)))
        ch = interp(x["drop"] / d, list(zip((0, 1, 2, 4), drops)))
        result[key] = (
            radius
            * cs
            * ch
            * a
            / sigma ** (1 / 3)
            * (q / (math.sqrt(9.81) * radius**2.5)) ** b
            * (x["peak"] / 316) ** e
        )
    return result
