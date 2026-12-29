"""Metric terrain and triangulated CAD evidence. No host dependencies."""
from dataclasses import dataclass
import math
import xml.etree.ElementTree as ET

MAX_FACES = 250_000
MAX_BYTES = 32 * 1024**2
UNITS = {"meter": 1., "millimeter": .001, "centimeter": .01, "kilometer": 1000.,
         "foot": .3048, "USSurveyFoot": 1200 / 3937, "inch": .0254}
NS = "{http://www.landxml.org/schema/LandXML-1.2}"


def require(condition, code="SITE_INVALID"):
    if not condition:
        raise ValueError(code)


def triple(p):
    require(len(p) == 3 and all(type(c) in (int, float) and abs(c) <= 1e9 for c in p))
    return tuple(p)


def local(site, point):
    """Inverse of revit_exchange.shared. Subtract before converting to float32."""
    x, y, z = (a-b for a, b in zip(point, site["origin"]))
    u, v = site["x"], site["y"]
    return (x*u[0]+y*u[1], x*v[0]+y*v[1], z)


def cross(a, b, c):
    u, v, w = (b[i]-a[i] for i in range(3))
    x, y, z = (c[i]-a[i] for i in range(3))
    return v*z-w*y, w*x-u*z, u*y-v*x


@dataclass
class Part:
    key: str
    name: str
    points: list
    faces: list
    terrain: bool = False
    edges: list | None = None
    civil: dict | None = None

    def measure(self):
        edges = set()
        area = plan = volume = 0.
        closed = not self.terrain
        ref = self.points[0]
        for tri in self.faces:
            a, b, c = (self.points[k] for k in tri)
            normal = cross(a, b, c)
            length = math.hypot(*normal)
            require(length > 1e-12 and (not self.terrain or normal[2] > 1e-12))
            area += length / 2
            if self.terrain:
                plan += normal[2] / 2
            else:
                volume += sum((a[i]-ref[i])*normal[i] for i in range(3)) / 6
            for e in zip(tri, tri[1:]+tri[:1]):
                if e in edges:
                    closed = False
                    require(not self.terrain, "SITE_TIN_INVALID")
                edges.add(e)
        closed = closed and abs(volume) > 1e-12 and all((j,i) in edges for i,j in edges)
        return dict(area=area, footprint=plan if self.terrain else None,
                    volume=abs(volume) if closed else None, triangles=len(self.faces),
                    minimum=min(p[2] for p in self.points), maximum=max(p[2] for p in self.points))


def landxml(raw):
    # Only UTF-8 LandXML 1.2. No document type, entities or external resources.
    require(0 < len(raw) <= MAX_BYTES and b"\0" not in raw and b"<!DOCTYPE" not in raw.upper())
    root = ET.fromstring(raw.decode("utf-8-sig"))
    require(root.tag == NS+"LandXML" and root.get("version") == "1.2")
    units = root.findall(NS+"Units/*")
    require(len(units) == 1 and units[0].get("linearUnit") in UNITS, "SITE_UNITS")
    unit = units[0].get("linearUnit")
    factor = UNITS[unit]
    crs = root.find(NS+"CoordinateSystem")
    epsg = int(crs.get("epsgCode") or 0) if crs is not None else 0
    source = root.find(f"{NS}Project/{NS}Feature[@code='Lumora']/{NS}Property[@label='drawingId']")
    parts, keys, count = [], set(), 0
    for surface in root.findall(NS+"Surfaces/"+NS+"Surface"):
        name = (surface.get("name") or "").strip()
        handle = (surface.get("oID") or name).strip()
        require(handle, "SITE_ID")
        key = "TIN/" + handle
        require(name and len(name) <= 240 and key not in keys and len(key) <= 255, "SITE_ID")
        keys.add(key)
        definition = surface.find(NS+"Definition")
        require(definition is not None and definition.get("surfType") == "TIN", "SITE_TIN_INVALID")
        points, ids, faces = [], {}, []
        for p in definition.findall(NS+"Pnts/"+NS+"P"):
            n, e, z = (float(c)*factor for c in (p.text or "").split())
            ident = p.get("id")
            require(ident and ident not in ids)
            ids[ident] = len(points)
            points.append(triple((e, n, z)))
        for f in definition.findall(NS+"Faces/"+NS+"F"):
            if f.get("i") in ("1", "true"):
                continue
            i, j, k = (ids[t] for t in (f.text or "").split())
            normal = cross(points[i], points[j], points[k])[2]
            require(abs(normal) > 1e-12, "SITE_TIN_INVALID")
            faces.append((i, j, k) if normal > 0 else (i, k, j))
            count += 1
            require(count <= MAX_FACES, "SITE_LIMIT")
        require(faces, "SITE_TIN_INVALID")
        # Drop points belonging only to hidden triangles. Never fill a hole.
        used = sorted({i for tri in faces for i in tri})
        remap = {k: j for j, k in enumerate(used)}
        parts.append(Part(key, name, [points[i] for i in used],
                          [tuple(remap[i] for i in tri) for tri in faces], True))
    from . import site_civil

    linear, missing = site_civil.read(root, factor)
    for item in linear:
        require(item.key not in keys, "SITE_ID")
        keys.add(item.key)
        parts.append(item)
    require(parts, "SITE_CIVIL" if missing else "SITE_TIN_INVALID")
    return parts, dict(unit=unit, epsg=epsg, drawing=source.get("value") if source is not None else "",
                       ignored=len(missing), missing=missing[:100])


def _positive(area, dz):
    # Linear elevation differences. A zero crossing splits the triangle
    # exactly, even when the net change would conceal equal cut and fill.
    a, b, c = sorted(dz)
    if c <= 0:
        return 0.
    if a >= 0:
        return area*(a+b+c)/3
    if b <= 0:
        return area*c**3/(3*(c-a)*(c-b))
    # Two positive vertices near a daylight edge. Expand the numerator to
    # avoid subtracting nearly equal volumes when -a >> b,c.
    return area*(b*c*(b+c)-a*(b*b+b*c+c*c))/(3*(b-a)*(c-a))


def _domain(part):
    require(part.terrain)
    elevations = {p[:2]: p[2] for p in part.points}
    require(len(elevations) == len(part.points), "SITE_DOMAIN")
    cells = {tuple(sorted(part.points[k][:2] for k in tri)) for tri in part.faces}
    require(len(cells) == len(part.faces), "SITE_DOMAIN")
    return elevations, cells


def earthwork(before, after):
    """Exact per-cell cut/fill for identical XY triangulations only."""
    z0, cells = _domain(before)
    z1, other = _domain(after)
    require(cells == other, "SITE_DOMAIN")
    cut = fill = footprint = 0.
    for xy in cells:
        a, b, c = xy
        area = abs((b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])) / 2
        dz = [z1[p]-z0[p] for p in xy]
        fill += _positive(area, dz)
        cut += _positive(area, [-d for d in dz])
        footprint += area
    return dict(cut=cut, fill=fill, net=fill-cut, footprint=footprint)
