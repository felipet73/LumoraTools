"""Section lofts and prismatic integration on the intersection of two triangular surfaces."""

import math
from bisect import bisect_right
from dataclasses import dataclass
from . import road_materials
from .site_geometry import require, local, _positive


def decode(source, unit):
    require(isinstance(source, list) and len(source) <= 10000, "SITE_LIMIT")
    result = []
    total = 0
    for item in source:
        require(isinstance(item, dict))
        region = item.get("region")
        require(isinstance(region, str) and 0 < len(region) <= 100)
        pk = item.get("pk")
        require(pk is None or type(pk) in (float, int) and abs(pk) < 1e9)
        section = dict(region=region, pk=None if pk is None else pk * unit)
        if item.get("layers") is not None:
            section["layers"] = road_materials.decode(item["layers"], unit)
            total += len(section["layers"])
        for name in ("top", "datum"):
            path = item[name]
            require(isinstance(path, list) and len(path) <= 1000, "SITE_LIMIT")
            total += len(path)
            require(total <= 250000, "SITE_LIMIT")
            section[name] = []
            for p in path:
                require(
                    isinstance(p, list)
                    and len(p) == 4
                    and all(type(x) in (float, int) and abs(x) < 1e9 for x in p)
                )
                section[name].append([v * unit for v in p])
        result.append(section)
    return result


def place(sections, frame):
    for section in sections:
        for path in ("top", "datum"):
            for p in section[path]:
                p[1:] = local(frame, p[1:])
                require(max(map(abs, p[1:])) <= 100000, "SITE_DISTANCE")


def orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def lerp(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def _pairs(section):
    # Match breaks by transverse offset, not by array index.
    top, datum = section["top"], section["datum"]
    if section["pk"] is None or min(len(top), len(datum)) < 2:
        return []
    if any(b[0] <= a[0] for path in (top, datum) for a, b in zip(path, path[1:])):
        return []
    if any(abs(top[i][0] - datum[i][0]) > 1e-5 for i in (0, -1)):
        return []

    def at(path):
        offsets = [p[0] for p in path]

        def sample(offset):
            i = min(len(path) - 2, max(0, bisect_right(offsets, offset) - 1))
            a, b = path[i : i + 2]
            return lerp(a[1:], b[1:], (offset - a[0]) / (b[0] - a[0]))

        return sample

    high, low = at(top), at(datum)
    result = []
    for d in sorted({p[0] for p in top + datum}):
        if result and d - result[-1][0] < 1e-6:
            continue
        a, b = high(d), low(d)
        if math.dist(a[:2], b[:2]) > 0.001 or a[2] < b[2] - 1e-7:
            return []
        result.append((d, a, a if a[2] - b[2] < 1e-5 else (*a[:2], b[2])))
    # A tapered outer edge is valid. An internal pinch would produce non-manifold solids.
    if len(result) < 2 or not any(h != l for _, h, l in result) or any(h == l for _, h, l in result[1:-1]):
        return []
    # A cross section must progress across the alignment, without folding back.
    start, end = result[0], result[-1]
    if abs(math.dist(start[1][:2], end[1][:2]) - (end[0] - start[0])) > 0.005:
        return []
    if any(abs(orient(start[1], end[1], q[1])) > 0.005 * (end[0] - start[0]) for q in result):
        return []
    return result


def _strip(a, b):
    # Merge two ordered sets of breakpoints. Each station's vertices are shared by both neighbours.
    left, right = a[0], b[0]

    def normalized(path):
        return [(p - path[0]) / (path[-1] - path[0]) for p in path]

    x, y = normalized(left), normalized(right)
    i = j = 0
    while i < len(x) - 1 or j < len(y) - 1:
        v, w = a[1][i], b[1][j]
        if j == len(y) - 1 or (i < len(x) - 1 and x[i + 1] <= y[j + 1]):
            i += 1
            yield v, w, a[1][i]
        else:
            j += 1
            yield v, w, b[1][j]


@dataclass
class Cell:
    index: int
    triangles: list
    area: float
    volume: float


def loft(sections):
    points, rings, cells = [], [], []
    for section in sections:
        offsets, ids = [], []
        for offset, high, low in _pairs(section):
            offsets.append(offset)
            ids.append(len(points))
            points.extend([high, low])
        rings.append((offsets, ids))
    for i, (a, b) in enumerate(zip(sections, sections[1:])):
        if a["region"] != b["region"]:
            continue

        def invalid():
            cells.append(Cell(i, [], 0.0, 0.0))

        if not rings[i][1] or not rings[i + 1][1] or a["pk"] >= b["pk"]:
            invalid()
            continue
        faces = list(_strip(rings[i], rings[i + 1]))
        areas = [orient(*(points[j] for j in face)) / 2 for face in faces]
        # Do not build a folded seam at a reversal or a zero-thickness face.
        if any(all(points[k] == points[k + 1] for k in f) for f in faces):
            invalid()
            continue
        if i and cells and cells[-1].index == i - 1 and cells[-1].triangles:
            previous = rings[i - 1][1][0]
            left, right = rings[i][1][0], rings[i][1][-1]
            if (
                orient(points[left], points[right], points[previous])
                * orient(points[left], points[right], points[rings[i + 1][1][0]])
                >= 0
            ):
                invalid()
                continue
        if max(areas) < -1e-9:
            faces = [tuple(reversed(f)) for f in faces]
            areas = [-x for x in areas]
        if min(areas) <= 1e-9:
            invalid()
            continue
        volume = math.fsum(
            area * sum(points[k][2] - points[k + 1][2] for k in f) / 3 for f, area in zip(faces, areas)
        )
        cells.append(Cell(i, faces, math.fsum(areas), volume))
    return points, cells


def mesh(points, cells):
    faces = []
    boundary = set()
    for cell in cells:
        for tri in cell.triangles:
            faces.extend([tri, tuple(i + 1 for i in reversed(tri))])
            for a, b in zip(tri, tri[1:] + tri[:1]):
                if (b, a) in boundary:
                    boundary.remove((b, a))
                else:
                    require((a, b) not in boundary, "SITE_CIVIL")
                    boundary.add((a, b))
    for a, b in sorted(boundary):
        faces.extend([(b, a, a + 1), (b, a + 1, b + 1)])
    # Weld coincident top/datum endpoints only within a single section.
    faces = [tuple(i - 1 if i % 2 and points[i - 1] == points[i] else i for i in f) for f in faces]
    faces = [f for f in faces if len(set(f)) == 3]
    keep = sorted({i for f in faces for i in f})
    ids = {i: j for j, i in enumerate(keep)}
    return [points[i] for i in keep], [tuple(ids[i] for i in f) for f in faces]


def bounds(poly):
    x, y = zip(*(p[:2] for p in poly))
    return min(x), min(y), max(x), max(y)


def overlap(a, b):
    return a[2] >= b[0] and b[2] >= a[0] and a[3] >= b[1] and b[3] >= a[1]


class Index:
    """AABB tree in plan. Values may use unrelated triangulations."""

    def __init__(self, entries):
        self.bound = (
            min(b[0] for b, _ in entries),
            min(b[1] for b, _ in entries),
            max(b[2] for b, _ in entries),
            max(b[3] for b, _ in entries),
        )
        self.children = []
        self.items = []
        if len(entries) <= 12:
            self.items = entries
        else:
            j = int(self.bound[3] - self.bound[1] > self.bound[2] - self.bound[0])
            entries.sort(key=lambda e: e[0][j] + e[0][j + 2])
            n = len(entries) // 2
            self.children = [Index(entries[:n]), Index(entries[n:])]

    def query(self, box):
        if not overlap(self.bound, box):
            return
        for b, item in self.items:
            if overlap(b, box):
                yield item
        for child in self.children:
            yield from child.query(box)


def terrain(points, faces):
    entries = []
    for face in faces:
        tri = tuple(points[i] for i in face)
        det = orient(*tri)
        require(abs(det) > 1e-12, "SITE_TIN_INVALID")
        entries.append((bounds(tri), tri if det > 0 else tri[::-1]))
    require(entries, "SITE_TIN_INVALID")
    return Index(entries)


def _clip(poly, triangle):
    # Sutherland–Hodgman. Interpolate the design elevation at each new vertex.
    for a, b in zip(triangle, triangle[1:] + triangle[:1]):
        if not poly:
            break
        out = []
        prev = poly[-1]
        d = orient(a, b, prev)
        for p in poly:
            e = orient(a, b, p)
            if (d >= 0) != (e >= 0):
                out.append(lerp(prev, p, d / (d - e)))
            if e >= 0:
                out.append(p)
            prev, d = p, e
        poly = out
    return poly


def _height(triangle, p):
    a, b, c = triangle
    return a[2] + ((b[2] - a[2]) * orient(c, a, p) + (c[2] - a[2]) * orient(a, b, p)) / orient(a, b, c)


def _fan(poly):
    for i in range(1, len(poly) - 1):
        t = poly[0], poly[i], poly[i + 1]
        area = orient(*t) / 2
        if area > 1e-11:
            yield t, area


def integrate(design, tin):
    """Split each common triangle at zero elevation difference. Reject holes and double coverage."""
    area = cut = fill = 0.0
    used = []
    for ground in tin.query(bounds(design)):
        for triangle, size in _fan(_clip(design, ground)):
            used.append((bounds(triangle), triangle))
            dz = [p[2] - _height(ground, p) for p in triangle]
            fill += _positive(size, dz)
            cut += _positive(size, [-v for v in dz])
            area += size
    if not math.isclose(area, orient(*design) / 2, rel_tol=1e-7, abs_tol=1e-8):
        return None
    if overlaps(used):
        return None
    return cut, fill


def overlaps(entries):
    if len(entries) < 2:
        return set()
    tree = Index([(b, i) for i, (b, _) in enumerate(entries)])
    bad = set()
    for i, (box, t) in enumerate(entries):
        for j in tree.query(box):
            if j > i and any(a > 1e-8 for _, a in _fan(_clip(t, entries[j][1]))):
                bad.update((i, j))
    return bad


def _trace(path, tin):
    # Piecewise terrain trace. Clip every transverse segment to each TIN face;
    # keep runs independent at holes. Only the plotted trace is simplified.
    if not tin:
        return []
    hits = set()
    for a, b in zip(path, path[1:]):
        for face in tin.query(bounds((a[1:], b[1:]))):
            u, v = 0.0, 1.0
            for x, y in zip(face, face[1:] + face[:1]):
                d, e = orient(x, y, a[1:]), orient(x, y, b[1:])
                if max(d, e) < 0:
                    v = -1.0
                    break
                if d < 0:
                    u = max(u, d / (d - e))
                elif e < 0:
                    v = min(v, d / (d - e))
            if v - u > 1e-8:
                ends = [lerp(a, b, t) for t in (u, v)]
                hits.add(tuple((round(p[0], 6), round(_height(face, p[1:]), 6)) for p in ends))
    return sorted(hits)


def quantities(sections, tin=None):
    points, cells = loft(sections)
    patches = []
    owners = []
    for cell in cells:
        for face in cell.triangles:
            bottom = tuple(points[i + 1] for i in face)
            patches.append((bounds(bottom), bottom))
            owners.append(cell.index)
    suspect = {owners[i] for i in overlaps(patches)}
    intervals = []
    volume = cut = fill = 0.0
    solid = covered = 0
    for cell in cells:
        row = dict(
            index=cell.index,
            region=sections[cell.index]["region"],
            start=sections[cell.index]["pk"],
            end=sections[cell.index + 1]["pk"],
        )
        intervals.append(row)
        if not cell.triangles or cell.index in suspect:
            row["warning"] = "overlap" if cell.index in suspect else "section"
            continue
        row.update(volume=cell.volume, area=cell.area)
        volume += cell.volume
        solid += 1
        if tin is None:
            row["warning"] = "terrain"
            continue
        totals = [integrate(tuple(points[i + 1] for i in f), tin) for f in cell.triangles]
        if None in totals:
            row["warning"] = "coverage"
            continue
        parts = list(zip(*totals))
        row.update(cut=math.fsum(parts[0]), fill=math.fsum(parts[1]))
        covered += 1
        cut += row["cut"]
        fill += row["fill"]
    return dict(
        volume=volume if solid else None,
        cut=cut if covered else None,
        fill=fill if covered else None,
        covered=covered,
        solid=solid,
        intervals=intervals,
    )


def view(section, tin, z0):
    row = dict(region=section["region"], pk=section["pk"])
    for key in ("top", "datum"):
        row[key] = [[p[0], p[3] + z0] for p in section[key]]
    row["ground"] = [
        [[x, z + z0] for x, z in pair] for pair in _trace(section["datum"] or section["top"], tin)
    ]
    return row
