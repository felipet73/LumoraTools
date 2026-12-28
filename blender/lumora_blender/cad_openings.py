"""Host reviewed CAD frames on horizontal wall segments and mesh the actual voids."""
from collections import defaultdict
import math

from .cad_spatial import Index, edges

OPENINGS = {"IfcDoor", "IfcWindow"}
EPS = 1e-5


def as_frame(item):
    """Use a drawn opening's longest edge as its span, or a block's signed local X axis."""
    points = item["points"]
    if item["kind"] == "block":
        angle = item["rotation"]
        sign = -1 if item["scale"][0] < 0 else 1
        shift = 0 if item.get("centered") else sign * item["width"] / 2
        x, y, z = points[0]
        center = x + shift * math.cos(angle), y + shift * math.sin(angle), z
    else:
        a, b = max(edges(points, item["kind"]), key=lambda pair: math.dist(*pair))
        dx, dy = b[0] - a[0], b[1] - a[1]
        if math.hypot(dx, dy) < .001 or any(abs(p[2] - a[2]) > .005 for p in points):
            return False
        angle = math.atan2(dy, dx)
        u, v = math.cos(angle), math.sin(angle)
        xs = [(p[0]-a[0])*u + (p[1]-a[1])*v for p in points]
        ys = [(p[1]-a[1])*u - (p[0]-a[0])*v for p in points]
        x, y = (min(xs) + max(xs))/2, (min(ys) + max(ys))/2
        center = a[0] + u*x - v*y, a[1] + v*x + u*y, a[2]
        item["width"] = max(xs) - min(xs)
    item.update(kind="block", points=[center], rotation=angle, centered=True)
    return True


def resolve(items, tolerance, issues):
    rows = []
    for wall in items:
        if wall["category"] != "IfcWall" or wall["kind"] == "block":
            continue
        for i, (a, b) in enumerate(edges(wall["points"], wall["kind"])):
            length = math.dist(a[:2], b[:2])
            if length < .001 or abs(a[2] - b[2]) > EPS:
                continue
            half_depth = (wall["widths"][i] if "widths" in wall else wall["width"]) / 2
            rows.append((a, b, half_depth, (wall, i, length, a, b, half_depth)))
    index = Index(rows, 2)
    count = 0
    for frame in items:
        if frame["category"] not in OPENINGS:
            continue
        uid = frame["id"]
        if not as_frame(frame):
            issues.append((uid, "span"))
            continue
        x, y, z = frame["points"][0]
        matches = []
        half = frame["width"] / 2
        for wall, i, length, a, b, half_depth in index.near((x, y), tolerance):
            if frame.get("xrefScope") != wall.get("xrefScope"):
                continue
            if frame.get("hostId") and frame["hostId"] != wall["id"]:
                continue
            angle = math.atan2(b[1]-a[1], b[0]-a[0])
            if abs(math.cos(angle - frame["rotation"])) < math.cos(math.radians(5)):
                continue
            u, v = math.cos(angle), math.sin(angle)
            distance = abs((x-a[0])*v - (y-a[1])*u)
            s = (x-a[0])*u + (y-a[1])*v
            sill = (z - a[2]) + (frame["offset"] - wall["offset"])
            top = sill + frame["height"]
            if (distance > half_depth + tolerance or s-half < -EPS or s+half > length+EPS
                    or sill < -EPS or top > wall["height"]+EPS):
                continue
            rect = (max(0., s-half), min(length, s+half), max(0., sill), min(wall["height"], top))
            matches.append((distance, wall, i, length, rect, angle, (a[0]+s*u, a[1]+s*v, z)))
        matches.sort(key=lambda m: m[0])
        if not matches:
            issues.append((uid, "host"))
            continue
        if len(matches) > 1 and matches[1][0] - matches[0][0] < .001:
            issues.append((uid, "ambiguous"))
            continue
        _, wall, i, length, rect, angle, center = matches[0]
        cuts = wall.setdefault("cuts", {}).setdefault(i, [])
        # Reject overlapping frames, including a second copy on a different CAD layer.
        x0, x1, z0, z1 = rect
        if any(min(x1, r) > max(x0, l) + EPS and min(z1, t) > max(z0, b) + EPS
               for l, r, b, t in cuts):
            issues.append((uid, "overlap"))
            continue
        # A full-height shopfront covering the whole segment would leave no mesh.
        area = sum((r-l)*(t-b) for l, r, b, t in cuts) + (x1-x0)*(z1-z0)
        if length * wall["height"] - area <= EPS * (length + wall["height"]):
            issues.append((uid, "empty"))
            continue
        cuts.append(rect)
        frame.update(points=[center], rotation=angle, host=wall["id"])
        wall.setdefault("openings", []).append(uid)
        count += 1
    return count


def cut_segment(length, depth, height, holes):
    """Sweep the remaining wall in X. Join reveals at shared vertices without internal caps."""
    starts, ends = defaultdict(list), defaultdict(list)
    for left, right, bottom, top in holes:
        key = lambda x: 0. if x < EPS else length if length - x < EPS else round(x, 6)
        interval = (0. if bottom < EPS else round(bottom, 6), height if height - top < EPS else round(top, 6))
        starts[key(left)].append(interval)
        ends[key(right)].append(interval)
    xs = sorted({0., length, *starts, *ends})
    strips = [[]]
    active = []
    for x in xs[:-1]:
        for region in ends[x]:
            active.remove(region)
        active.extend(starts[x])
        solid, z = [], 0.
        for bottom, top in sorted(active):
            if bottom - z > EPS:
                solid.append((z, bottom))
            z = max(z, top)
        if height - z > EPS:
            solid.append((z, height))
        strips.append(solid)
    strips.append([])
    vertices, faces = {}, []

    def face(points, flip=False):
        ids = tuple(vertices.setdefault(p, len(vertices)) for p in points)
        faces.append(ids[::-1] if flip else ids)

    # Split both adjoining edges at every change of height, also on the
    # uncut side of each jamb. This keeps the wall manifold after triangulation.
    splits = [sorted({z for bands in strips[i:i+2] for band in bands for z in band})
              for i in range(len(xs))]
    d = depth/2
    for i, x in enumerate(xs):
        for lo, hi in zip(splits[i], splits[i][1:]):
            mid = (lo + hi)/2
            left, right = [any(a < mid < b for a, b in bands) for bands in strips[i:i+2]]
            if left != right:
                face([(x, -d, lo), (x, d, lo), (x, d, hi), (x, -d, hi)], right)
        if i == 0:
            continue
        prev = xs[i-1]
        for low, high in strips[i]:
            for y in (-d, d):
                face([(x, y, z) for z in splits[i] if low <= z <= high] +
                     [(prev, y, z) for z in reversed(splits[i-1]) if low <= z <= high], y > 0)
            for z in (low, high):
                face([(prev, -d, z), (x, -d, z), (x, d, z), (prev, d, z)], z == low)
    return list(vertices), faces
