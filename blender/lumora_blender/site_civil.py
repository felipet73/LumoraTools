"""LandXML 1.2 longitudinal geometry and Lumora Civil feature paths, in metres."""

from bisect import bisect_right
import json
import math

from . import road_geometry
from .site_geometry import NS, Part, require, triple

LIMIT = 250_000
KINDS = {"corridor", "pressure", "pipe", "structure", "accessory", "fitting"}


def label(value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 240, "SITE_ID")
    return value.strip()


def station_index(values, pk):
    require(values[0] - 1e-5 <= pk <= values[-1] + 1e-5)
    i = max(0, min(len(values) - 2, bisect_right(values, pk) - 1))
    return i, max(0, min(1, (pk - values[i]) / (values[i + 1] - values[i])))


def _axis(element, unit):
    def xy(segment, key):
        p = segment.find(NS + key)
        require(p is not None)
        coords = [float(x) * unit for x in (p.text or "").split()]
        require(len(coords) in (2, 3))
        return triple((coords[1], coords[0], coords[2] if len(coords) == 3 else 0))

    samples, stations = [], []
    pk = float(element.get("staStart", 0)) * unit
    require(math.isfinite(pk))
    for segment in element.findall(NS + "CoordGeom/*"):
        if segment.tag == NS + "Feature":
            continue
        require(segment.tag in (NS + "Line", NS + "Curve"))
        a, b = xy(segment, "Start"), xy(segment, "End")
        start = float(segment.get("staStart")) * unit if "staStart" in segment.attrib else pk
        require(abs(start - pk) < 0.001 and (not samples or math.dist(a, samples[-1]) < 0.001))
        if not samples:
            samples.append(a)
            stations.append(start)
        length = math.dist(a[:2], b[:2])
        pieces = [b]
        if segment.tag == NS + "Curve":
            c = xy(segment, "Center")
            radius = math.dist(a[:2], c[:2])
            require(radius > 0 and abs(math.dist(b[:2], c[:2]) - radius) < 0.001)
            require(segment.get("rot") in ("cw", "ccw"))
            direction = 1 if segment.get("rot") == "ccw" else -1
            v, w = [math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, b)]
            turn = direction * ((direction * (w - v)) % math.tau or math.tau)
            length = radius * abs(turn)
            count = min(2000, max(2, math.ceil(max(length, abs(turn) * 60))))
            pieces = [
                (
                    c[0] + radius * math.cos(v + turn * i / count),
                    c[1] + radius * math.sin(v + turn * i / count),
                    a[2] + (b[2] - a[2]) * i / count,
                )
                for i in range(1, count)
            ] + [b]
        if "length" in segment.attrib:
            length = float(segment.get("length")) * unit
        require(0 < length < 1e9 and len(samples) + len(pieces) <= LIMIT and start >= stations[-1] - 0.001)
        for i, p in enumerate(pieces, 1):
            pk = start + length * i / len(pieces)
            require(pk > stations[-1] and math.dist(samples[-1], p) > 1e-8)
            stations.append(pk)
            samples.append(p)
    require(len(samples) > 1)
    return samples, stations


def _profile(element, unit, axis, stations):
    if element.tag == NS + "ProfSurf":
        values = [float(s) * unit for s in element.findtext(NS + "PntList2D", "").split()]
        require(len(values) % 2 == 0)
        raw, z = values[::2], values[1::2]
        kind = {"Lumora.grade": "grade", "Lumora.profile": "profile"}.get(element.get("desc"), "surface")
    else:
        # Unsampled parabolic / circular vertical curves cannot be treated as tangents.
        require(all(p.tag in (NS + "PVI", NS + "Feature") for p in element))
        pairs = [[float(s) * unit for s in (p.text or "").split()] for p in element.findall(NS + "PVI")]
        require(all(len(p) == 2 for p in pairs) and pairs)
        raw, z = zip(*pairs)
        kind = "grade"
    require(len(raw) >= 2 and all(math.isfinite(v) for v in (*raw, *z)))
    require(all(a < b for a, b in zip(raw, raw[1:])))
    pks = sorted(set(raw).union(pk for pk in stations if raw[0] < pk < raw[-1]))
    require(len(pks) <= LIMIT, "SITE_LIMIT")
    points = []
    for pk in pks:
        i, t = station_index(stations, pk)
        j, u = station_index(raw, pk)
        x, y = (a + t * (b - a) for a, b in zip(axis[i][:2], axis[i + 1][:2]))
        points.append(triple((x, y, z[j] + u * (z[j + 1] - z[j]))))
    return kind, points, pks


def _network(item, unit):
    require(isinstance(item, dict) and item.get("kind") in KINDS)
    kind = item["kind"]
    key, name = label(item["id"]), label(item["name"])
    paths = item["paths"]
    require(isinstance(paths, list) and paths and (kind == "corridor" or len(paths) == 1))
    points, edges = [], []
    for path in paths:
        require(isinstance(path, list) and path and len(points) + len(path) <= LIMIT)
        if kind in ("pipe", "pressure", "corridor"):
            require(len(path) >= 2)
        for i, coords in enumerate(path):
            p = triple([v * unit for v in triple(coords)])
            if i:
                require(math.dist(points[-1], p) > 1e-7)
                edges.append((len(points) - 1, len(points)))
            points.append(p)
    diameter = float(item.get("diameter", 0)) * unit
    require(0 <= diameter < 1000)
    codes = item.get("codes", [])
    require(isinstance(codes, list) and len(codes) <= len(paths))
    meta = dict(kind=kind, diameter=diameter, codes=[label(x) if x else "" for x in codes])
    if kind == "corridor" and item.get("sections"):
        meta["sections"] = road_geometry.decode(item["sections"], unit)
    for k in ("parent", "start", "end"):
        if item.get(k):
            meta[k] = label(item[k])
    return Part(
        ("CORRIDOR/" if kind == "corridor" else "NETWORK/") + key, name, points, [], edges=edges, civil=meta
    )


def read(root, unit):
    result, missing = [], []
    total = 0

    def add(part):
        nonlocal total
        total += len(part.points) + sum(
            len(s["top"]) + len(s["datum"]) for s in part.civil.get("sections", [])
        )
        require(total <= LIMIT and len(result) < 2000, "SITE_LIMIT")
        if not part.edges and len(part.points) > 1:
            part.edges = [(i, i + 1) for i in range(len(part.points) - 1)]
        result.append(part)

    for a in root.findall(NS + "Alignments/" + NS + "Alignment"):
        name = label(a.get("name"))
        handle = label(a.get("oID") or name)
        try:
            axis, pk = _axis(a, unit)
        except (ValueError, OverflowError):
            missing.append(name + " · eje discontinuo o curva sin muestrear")
            continue
        add(Part("AXIS/" + handle, name, axis, [], civil=dict(kind="alignment", stations=pk)))
        for section in a.findall(NS + "Profile/*"):
            if section.tag not in (NS + "ProfSurf", NS + "ProfAlign"):
                continue
            title = label(section.get("name"))
            origin = label(section.get("oID")) if section.get("oID") else handle + "/" + title
            try:
                kind, points, pks = _profile(section, unit, axis, pk)
            except (ValueError, OverflowError):
                missing.append(title + " · perfil fuera del eje o curva sin muestrear")
                continue
            add(
                Part(
                    "PROFILE/" + origin,
                    title,
                    points,
                    [],
                    civil=dict(kind=kind, parent="AXIS/" + handle, stations=pks),
                )
            )
    for p in root.findall(f"{NS}Project/{NS}Feature[@code='Lumora.Civil.1']/{NS}Property"):
        if p.get("label") == "warning":
            missing.append((p.get("value") or "")[:240])
        if p.get("label") == "item":
            add(_network(json.loads(p.get("value") or ""), unit))
    if root.find(NS + "PipeNetworks") is not None:
        missing.append("PipeNetworks externo · usa LUMORAOBRALINEAL para conservar las conexiones")
    if root.find(NS + "Roadways") is not None:
        missing.append("Roadways externo · exporta las líneas características desde Civil 3D")
    return result, missing


def summary(part):
    meta = part.civil
    zs = [p[2] for p in part.points]
    out = {k: v for k, v in meta.items() if k not in ("stations", "codes", "sections")}
    out["length"] = math.fsum(math.dist(part.points[i], part.points[j]) for i, j in part.edges)
    if "sections" in meta:
        out["stationsCount"] = len(meta["sections"])
    if "stations" in meta:
        pk = meta["stations"]
        out.update(first=pk[0], last=pk[-1], count=len(pk))
        if meta["kind"] != "alignment":
            stride = max(1, math.ceil((len(pk) - 1) / 128))
            out["profile"] = [[pk[i], zs[i]] for i in range(0, len(pk) - 1, stride)] + [[pk[-1], zs[-1]]]
    if "codes" in meta and meta["codes"]:
        out["lines"] = len(meta["codes"])
    return dict(civil=out, minimum=min(zs), maximum=max(zs))


def color(kind):
    return {
        "alignment": (0.96, 0.63, 0.12, 1),
        "surface": (0.25, 0.67, 0.33, 1),
        "profile": (0.71, 0.69, 0.22, 1),
        "grade": (0.95, 0.21, 0.15, 1),
        "corridor": (0.24, 0.67, 0.73, 1),
        "pressure": (0.08, 0.4, 0.96, 1),
    }.get(kind, (0.6, 0.26, 0.79, 1))


def outline(part, budget):
    """Simplify each run separately. Do not connect the sides of a corridor."""
    runs = []
    for i, j in part.edges:
        if not runs or i != runs[-1][-1]:
            runs.append([i])
        runs[-1].append(j)
    if not runs:
        return [[0]]
    step = max(1, math.ceil(len(part.points) / budget))
    return [run[:-1:step] + [run[-1]] for run in runs[:budget]]


def geometry(part):
    """Editable edges and indicative pipe envelopes. A cross indicates a point fitting."""
    points, diameter = part.points, part.civil.get("diameter", 0)
    if part.civil.get("sections"):
        vertices, faces = road_geometry.mesh(*road_geometry.loft(part.civil["sections"]))
        return points + vertices, part.edges, [tuple(i + len(points) for i in f) for f in faces]
    if len(points) == 1:
        center = points[0]
        size = diameter / 2 or 0.12
        marker = [
            tuple(x + (sign * size if j == i else 0) for j, x in enumerate(center))
            for i in range(3)
            for sign in (-1, 1)
        ]
        return marker, [(0, 1), (2, 3), (4, 5)], []
    if len(points) != 2 or not diameter or part.civil["kind"] not in ("pipe", "pressure", "structure"):
        return points, part.edges, []
    a, b = points
    axis = tuple((y - x) / math.dist(a, b) for x, y in zip(a, b))

    def normal(u, v):
        x, y, z = u
        i, j, k = v
        w = (y * k - z * j, z * i - x * k, x * j - y * i)
        return [c / math.hypot(*w) for c in w]

    side = normal(axis, (0, 0, 1) if abs(axis[2]) < 0.9 else (1, 0, 0))
    up = normal(axis, side)
    n = 16
    vertices = []
    faces = []
    for center in points:
        for i in range(n):
            angle = math.tau * i / n
            vertices.append(
                tuple(
                    c + diameter * 0.5 * (math.cos(angle) * s + math.sin(angle) * t)
                    for c, s, t in zip(center, side, up)
                )
            )
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    return vertices, [], faces
