"""Cost and screen integrated corridor alternatives. Geometry and stationing in metres."""

import math

from . import road_geometry as geo
from .road_grade import check
from .site_geometry import local

RATES = ("paving", "ditch", "protection", "utility", "fixed")
NAMES = ("paving", "drainage", "protection", "utilities", "acquisition", "fixed")


def validate(p):
    check(isinstance(p, dict), "Revisa el proyecto vial.")
    for key, a, b in [
        *((key, 0, 1e9) for key in RATES),
        ("contingency", 0, 100),
        ("clearance", 0, 20),
        ("strip", 0, 30),
        ("cohesion", 0, 500),
        ("phi", 0, 60),
        ("gamma", 5, 40),
        ("ru", 0, 0.99),
        ("fs", 1, 5),
        ("slip", 0.1, 100),
        ("maxVelocity", 0.1, 30),
    ]:
        x = p.get(key)
        check(
            type(x) in (float, int) and a <= x <= b,
            "Revisa los costos y parámetros geotécnicos del proyecto.",
        )
    check(
        isinstance(p.get("parcels"), list) and len(p["parcels"]) <= 500 and type(p.get("avoid")) is bool,
        "Revisa la política de redes y los predios.",
    )


def polygon(points):
    # Single outer ring, independent of orientation. Reject self intersections
    # before ear clipping, including hits between non-adjacent edges.
    pts = list(points)
    if pts and pts[-1] == pts[0]:
        pts.pop()
    check(3 <= len(pts) <= 256 and len(set(pts)) == len(pts), "Lindero degenerado o de más de 256 vértices.")
    edges = list(zip(pts, pts[1:] + pts[:1]))
    for i, (a, b) in enumerate(edges):
        for c, d in edges[i + 1 :]:
            if a in (c, d) or b in (c, d) or not geo.overlap(geo.bounds([a, b]), geo.bounds([c, d])):
                continue
            check(
                geo.orient(a, b, c) * geo.orient(a, b, d) > 0
                or geo.orient(c, d, a) * geo.orient(c, d, b) > 0,
                "El lindero se cruza consigo mismo.",
            )
    if sum(geo.orient(pts[0], a, b) for a, b in edges) < 0:
        pts.reverse()
    result = []
    while len(pts) > 2:
        for i, b in enumerate(pts):
            a, c = pts[i - 1], pts[(i + 1) % len(pts)]
            if abs(geo.orient(a, b, c)) < 1e-9:
                pts.pop(i)
                break
            if geo.orient(a, b, c) > 0 and not any(
                x not in (a, b, c)
                and min(geo.orient(a, b, x), geo.orient(b, c, x), geo.orient(c, a, x)) >= -1e-9
                for x in pts
            ):
                result.append((a, b, c))
                pts.pop(i)
                break
        else:
            raise ValueError("No se puede triangular este lindero.")
    check(result, "El predio no tiene superficie.")
    return result


def prepare(p, context):
    validate(p)
    frame, networks = context
    if "works" in p:
        from . import road_works

        road_works.validate(p["works"])
    entries = []
    ids = set()
    for lot in p["parcels"]:
        check(
            isinstance(lot, dict)
            and isinstance(lot.get("id"), str)
            and 0 < len(lot["id"].strip()) <= 80
            and lot["id"] not in ids
            and lot.get("use") in ("acquire", "public", "protected")
            and all(
                type(lot.get(k)) in (float, int) and 0 <= lot[k] <= 1e10 for k in ("price", "improvements")
            ),
            "Identifica los predios sin repetir claves y revisa sus avalúos.",
        )
        ids.add(lot["id"])
        ring = lot.get("ring")
        check(
            isinstance(ring, list)
            and 3 <= len(ring) <= 257
            and all(
                isinstance(x, list)
                and len(x) == 2
                and all(type(n) in (float, int) and abs(n) < 1e9 for n in x)
                for x in ring
            ),
            "Usa polígonos en metros en el sistema del DWG.",
        )
        triangles = polygon([local(frame, (*x, 0))[:2] for x in ring])
        entries.extend((geo.bounds(t), (t, lot)) for t in triangles)
    check(
        not geo.overlaps([(box, x[0]) for box, x in entries]),
        "Hay predios superpuestos. Evita contabilizar dos veces el área.",
    )
    records = []
    for item in networks:
        a, b = item["a"], item["b"]
        r = item["radius"] + p["clearance"]
        x, y, u, v = geo.bounds((a, b))
        records.append(((x - r, y - r, u + r, v + r), item))
    return dict(
        lots=geo.Index(entries) if entries else None,
        pipes=geo.Index(records) if records else None,
        networks=networks,
        frame=frame,
    )


def stability(p, hv, height):
    # Infinite homogeneous slope, static effective stress. Vertical trial depth.
    depth = min(height, p["slip"])
    if depth <= 1e-6:
        return None
    return p["cohesion"] * (1 + hv * hv) / (p["gamma"] * depth * hv) + (1 - p["ru"]) * hv * math.tan(
        math.radians(p["phi"])
    )


def crossing(item, tri, clearance, terrain):
    # Clip the centreline against the expanded footprint, then test vertical
    # overlap over that interval. Bounds are conservative at triangle corners.
    a, b = item["a"], item["b"]
    r = item["radius"] + clearance
    lo, hi = 0.0, 1.0
    for u, w in zip(tri, tri[1:] + tri[:1]):
        pad = r * math.dist(u[:2], w[:2])
        x, y = geo.orient(u, w, a) + pad, geo.orient(u, w, b) + pad
        if max(x, y) < 0:
            return False
        if x < 0:
            lo = max(lo, x / (x - y))
        if y < 0:
            hi = min(hi, x / (x - y))
    if lo > hi:
        return False
    z = [a[2] + t * (b[2] - a[2]) for t in (lo, hi)]
    levels = [q[2] for q in tri] + terrain
    return max(z) + r >= min(levels) and min(z) - r <= max(levels)


def area3(tri):
    a, b, c = tri
    x, y, z = [m - n for m, n in zip(a, b)]
    u, v, w = [m - n for m, n in zip(a, c)]
    return math.hypot(y * w - z * v, z * u - x * w, x * v - y * u) / 2


def misaligned(curves, arcs):
    return any(
        c["start"] < arc["pt"]
        and c["end"] > arc["pc"]
        and not (
            arc["ts"] - 1e-7 <= c["start"] <= arc["pc"] + 1e-7
            and arc["pt"] - 1e-7 <= c["end"] <= arc["st"] + 1e-7
        )
        for c in curves
        for arc in arcs
    )


class Impact:
    def __init__(self, v, report, site, n, z0=0):
        self.v = v
        self.p = v["roll"]["alignment"]["project"]
        self.site = site
        self.r = report
        self.parts = [
            dict(paved=0.0, channel=0.0, slope=0.0, land=0.0, services=0.0, area=0.0, covered=0.0)
            for _ in range(n)
        ]
        self.hits = {}
        self.lots = {}
        self.strips = []
        self.fs = None
        self.critical = None
        self.low = [None, None]
        self.speed = [0.0, 0.0]
        self.previous = [None, None]
        self.flags = set()
        self.works = None
        if "works" in self.p:
            from .road_works import Works

            self.works = Works(self, z0)

    def land(self, tri, i):
        d = self.parts[i]
        d["area"] += abs(geo.orient(*tri)) / 2
        if not self.site["lots"]:
            return
        for clip, lot in self.site["lots"].query(geo.bounds(tri)):
            area = sum(size for _, size in geo._fan(geo._clip(tri, clip)))
            if area < 1e-9:
                continue
            d["covered"] += area
            first = lot["id"] not in self.lots
            record = self.lots.setdefault(lot["id"], dict(id=lot["id"], area=0.0, cost=0.0, use=lot["use"]))
            record["area"] += area
            if lot["use"] == "protected":
                self.flags.add("ROW_PROTECTED")
            if lot["use"] == "acquire":
                cost = area * lot["price"] + (lot["improvements"] if first else 0.0)
                record["cost"] += cost
                d["land"] += cost
                if not lot["price"]:
                    self.r["warnings"].append("ROW_PRICE")

    def surface(self, tri, i, pk, platform, tin, depth):
        self.land(tri, i)
        self.parts[i]["paved" if platform else "slope"] += area3(tri)
        if self.site["pipes"]:
            box = geo.bounds(tri)
            levels = None
            for pipe in self.site["pipes"].query(box):
                if pipe["id"] in self.hits:
                    continue
                if levels is None:
                    levels = [q[2] + depth for q in tri]
                    for ground in tin.query(box):
                        levels.extend(geo._height(ground, q) for q in geo._clip(tri, ground))
                if crossing(pipe, tri, self.p["clearance"], levels):
                    self.hits[pipe["id"]] = dict(id=pipe["id"], pk=pk, index=i)
                    self.parts[i]["services"] += 1
                    if self.p["avoid"]:
                        self.flags.add("UTILITY_CONFLICT")

    def side(self, i, s, a, b, u, w, soil):
        d = self.parts[i]
        if self.works:
            self.works.sample(i, s, a, b, u, w, soil)
        # Reserve the additional right of way outside the daylight line.
        if self.p["strip"]:

            def outer(section, vertex):
                m, n = section["datum"][s], section["datum"][-1 if s == 0 else 0]
                f = self.p["strip"] / (m[0] - n[0]) * (1 if s == -1 else -1)
                return (vertex[0] + (m[1] - n[1]) * f, vertex[1] + (m[2] - n[2]) * f, vertex[2])

            c, e = outer(a, u), outer(b, w)
            for tri in ((u, w, e), (u, e, c)):
                if abs(geo.orient(*tri)) < 1e-9:
                    continue
                tri = tri if geo.orient(*tri) > 0 else tri[::-1]
                self.strips.append((geo.bounds(tri), tri))
                self.land(tri, i)
        for section, point in ((a, u), (b, w)):
            delta = point[2] - section["datum"][s][3]
            hv = soil["cutHV" if delta > 0 else "fillHV"]
            fs = stability(self.p, hv, abs(delta))
            if fs is not None and (self.fs is None or fs < self.fs):
                self.fs = fs
                self.critical = dict(pk=section["pk"], side=s, cut=delta > 0, height=abs(delta), hv=hv)
        # Screen parallel edge channels with actual longitudinal grades.
        x, y = a["top"][s][1:], b["top"][s][1:]
        length = math.dist(x[:2], y[:2])
        check(length > 1e-7, "Revisa las progresivas del borde.")
        d["channel"] += math.dist(x, y)
        if self.works and "network" in self.works.spec:
            return
        grade = (y[2] - x[2]) / length
        v = self.v
        area = v["water"] * (v["bottom"] + v["bank"] * v["water"])
        capacity = self.r["capacity"] * math.sqrt(abs(grade) * 100 / v["ditchGrade"])
        self.low[s] = capacity if self.low[s] is None else min(self.low[s], capacity)
        self.speed[s] = max(self.speed[s], capacity / area)
        if capacity + 1e-8 < self.r["flow"]:
            self.flags.add("SIDE_FLOW")
        if capacity / area > self.p["maxVelocity"] + 1e-6:
            self.flags.add("SIDE_SPEED")
        if self.previous[s] is not None and self.previous[s] < 0 <= grade:
            if not any(abs(o - a["pk"]) <= v["capture"] for o in v["outlets"]):
                self.flags.add("SIDE_OUTLET")
        self.previous[s] = grade

    def _intersects_work(self, patches):
        strips = geo.Index(self.strips)
        return any(
            a > 1e-8 for box, t in patches for s in strips.query(box) for _, a in geo._fan(geo._clip(t, s))
        )

    def finish(self, patches):
        p = self.p
        if geo.overlaps(self.strips) or (self.strips and self._intersects_work(patches)):
            self.flags.add("ROW_OVERLAP")
        if self.works:
            works = self.works.finish()
        elif self.fs is not None and self.fs < p["fs"] - 1e-7:
            self.flags.add("SLOPE_FS")
        scale = self.works.summary.get("network", {}).get("scale", 1) if self.works else 1
        if misaligned(self.r["curves"], self.r["roll"]["curves"]):
            self.flags.add("CURVE_PAIR")
        uncovered = sum(max(0, d["area"] - d["covered"]) for d in self.parts)
        notices = self.r["warnings"]
        if uncovered > 0.01:
            notices.append("ROW_GAP")
        if not self.site["networks"]:
            notices.append("UTILITY_EMPTY")
        if self.hits:
            notices.append("UTILITY_REVIEW")
        if not all(p[k] for k in RATES if k != "fixed"):
            notices.append("PRICE_GAP")
        if "sight" not in self.v:
            notices.append("CHECK_SIGHT")
        for i, d in enumerate(self.parts):
            d["costs"] = dict(
                paving=d["paved"] * p["paving"],
                drainage=d["channel"] * p["ditch"] * scale**2 + d.get("pipes", 0),
                protection=d["slope"] * p["protection"] + d.get("walls", 0) + d.get("stabilization", 0),
                utilities=d["services"] * p["utility"],
                acquisition=d["land"],
                fixed=p["fixed"] if i == 0 else 0.0,
            )
        self.r["issues"].extend(sorted(self.flags))
        self.r["warnings"] = sorted(set(notices))
        self.r["project"] = dict(
            parts=self.parts,
            lots=list(self.lots.values()),
            hits=list(self.hits.values()),
            source=self.site["networks"],
            frame=self.site["frame"],
            fs=self.fs,
            critical=self.critical,
            capacities=self.low,
            velocities=self.speed,
            uncovered=uncovered,
        )
        if self.works:
            self.r["project"]["works"] = works


def price(result, report, percent):
    totals = {k: 0.0 for k in ("earth", *NAMES, "contingency")}
    for part, d in zip(result["parts"], report["parts"]):
        costs = d["costs"]
        costs["earth"] = part["cost"]
        costs["contingency"] = (costs["earth"] + sum(costs[k] for k in NAMES)) * percent / 100
        part["cost"] = sum(costs.values())
        for k in totals:
            totals[k] += costs[k]
    report["costs"] = totals
    result["cost"] = sum(part["cost"] for part in result["parts"])
