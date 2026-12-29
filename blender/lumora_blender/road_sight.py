"""Stopping sight along sampled Civil 3D sections, in the local metric frame."""

from bisect import bisect_right
from math import ceil, isfinite
from . import road_geometry as road
from .road_grade import check

MAX_INTERVALS = 400


def validate(v):
    check(isinstance(v, dict), "Revisa la configuración de visibilidad.")
    for name, lo, hi in (("spacing", 0.5, 20), ("lane", 0, 20), ("eye", 0.5, 4), ("target", 0.05, 3)):
        x = v.get(name)
        check(type(x) in (int, float) and lo <= x <= hi, "Revisa visibilidad 3D · " + name)


def lane_point(section, offset):
    top = section["top"]
    for a, b in zip(top, top[1:]):
        if a[0] <= offset <= b[0] and b[0] > a[0]:
            return road.lerp(a[1:], b[1:], (offset - a[0]) / (b[0] - a[0]))
    raise ValueError(f"Carril fuera de Top en PK {section['pk']:.3f}. Ajusta la separación al eje.")


def span(a, b, tri):
    """Clip a plan chord to a CCW facet. Height along the interval is linear."""
    u, v = 0.0, 1.0
    for x, y in zip(tri, tri[1:] + tri[:1]):
        d, e = road.orient(x, y, a), road.orient(x, y, b)
        if max(d, e) < -1e-9:
            return None
        if d < -1e-9:
            u = max(u, d / (d - e))
        if e < -1e-9:
            v = min(v, d / (d - e))
    if v <= u + 1e-10:
        return None
    return u, v


def first_contact(a, b, tri, u, v):
    def clearance(t):
        p = road.lerp(a, b, t)
        return p[2] - road._height(tri, p)

    x, y = clearance(u), clearance(v)
    if x <= 0:
        return u
    if y <= 0:
        return u + (v - u) * x / (x - y)
    return None


def surface_hit(a, b, design, tin):
    """Only test natural ground OUTSIDE the future cut/fill footprint."""
    box = road.bounds((a, b))
    footprint = []
    first = (2.0, "")
    for tri, label in design.query(box):
        portion = span(a, b, tri)
        if portion:
            footprint.append(portion)
            t = first_contact(a, b, tri, *portion)
            if t is not None:
                first = min(first, (t, label))
    gaps = []
    end = 0.0
    for u, v in sorted(footprint) + [(1.0, 1.0)]:
        if u > end + 1e-8:
            gaps.append((end, u))
        end = max(end, v)
    if not gaps:
        return first, True
    outside = []
    for tri in tin.query(box):
        portion = span(a, b, tri)
        if portion:
            outside.append((*portion, tri))
    outside.sort(key=lambda item: item[0])
    covered = True
    for lo, hi in gaps:
        last = lo
        for u, v, tri in outside:
            u, v = max(lo, u), min(hi, v)
            if v <= u + 1e-10:
                continue
            if u > last + 1e-8:
                covered = False
            last = max(last, v)
            t = first_contact(a, b, tri, u, v)
            if t is not None:
                first = min(first, (t, "TIN"))
        if last < hi - 1e-8:
            covered = False
    return first, covered


def analyse(sections, facets, tin, criteria, distance, obstacles=None):
    validate(criteria)
    pks = [s["pk"] for s in sections]
    length = pks[-1] - pks[0]
    n = ceil(length / criteria["spacing"])
    check(0 < n <= MAX_INTERVALS, "Amplía el paso de visibilidad o divide la región. Máximo 400 intervalos.")
    design = road.Index([(road.bounds(tri), (tri, label)) for tri, label in facets])
    rays = []
    blocked = missing = partial = 0
    for sign in (1, -1):
        points = [lane_point(s, sign * criteria["lane"]) for s in sections]

        def position(pk, height):
            j = max(0, min(len(pks) - 2, bisect_right(pks, pk) - 1))
            x, y, z = road.lerp(points[j], points[j + 1], (pk - pks[j]) / (pks[j + 1] - pks[j]))
            return x, y, z + height

        for i in range(n):
            pk = (pks[0] if sign == 1 else pks[-1]) + sign * length * i / n
            target = min(pks[-1], max(pks[0], pk + sign * distance))
            a, b = position(pk, criteria["eye"]), position(target, criteria["target"])
            hit, covered = surface_hit(a, b, design, tin)
            if obstacles:
                other = obstacles.cast(a, b)
                if other and other[0] < hit[0]:
                    hit = other
            short = abs(pk - target) < distance - 1e-6
            record = dict(pk=pk, to=target, a=a, b=b, partial=short, covered=covered)
            if hit[0] <= 1:
                point = road.lerp(a, b, hit[0])
                record.update(hit=point, obstacle=hit[1])
                blocked += 1
            if not covered:
                missing += 1
            if short:
                partial += 1
            rays.append(record)
    return dict(
        rays=rays,
        blocked=blocked,
        missing=missing,
        partial=partial,
        objects=obstacles.count if obstacles else 0,
        stamp=obstacles.stamp if obstacles else "",
    )


def verify(original, current):
    """Compare against a fresh local calculation, including non-corridor mesh edits."""
    check(
        original.get("stamp") == current["stamp"] and len(original["rays"]) == len(current["rays"]),
        "Cambiaron los obstáculos o las visuales. Recalcula en Lumora.",
    )
    for a, b in zip(original["rays"], current["rays"]):
        for key in ("pk", "to"):
            check(abs(a[key] - b[key]) < 1e-5, "Cambiaron las progresivas. Recalcula la rasante.")
        for key in ("obstacle", "covered", "partial"):
            check(a.get(key) == b.get(key), "Cambió la visibilidad. Recalcula la rasante.")
        for key in ("a", "b", "hit"):
            x, y = a.get(key, ()), b.get(key, ())
            check(
                len(x) == len(y) and all(isfinite(u) and abs(u - v) < 1e-4 for u, v in zip(x, y)),
                "Las visuales no corresponden a la escena actual.",
            )
