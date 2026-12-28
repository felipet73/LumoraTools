"""Local example-based recognition. Only geometric hints cross the bridge.

No script, family file, host ID or connector command is generated here. The
native receiver must independently prove the solid and every relationship.
"""
from functools import lru_cache
from math import cos, sin, pi, isfinite, hypot


def _signature(ring):
    """Scale-independent area, compactness and radial moments of a footprint."""
    import numpy as np
    p = np.asarray(ring, dtype=float)
    center = (p.min(0) + p.max(0)) / 2
    spread = np.ptp(p, axis=0)
    if min(spread) < 1e-7:
        raise ValueError("Degenerate profile")
    q = (p - center) / spread
    nxt = np.roll(q, -1, axis=0)
    area = abs((q[:, 0]*nxt[:, 1] - q[:, 1]*nxt[:, 0]).sum()) / 2
    length = np.linalg.norm(q - nxt, axis=1)
    samples = q[:, None, :] + (nxt - q)[:, None, :] * (np.arange(12) / 12)[None, :, None]
    radii = np.linalg.norm(samples, axis=2)
    weights = length[:, None] / (length.sum() * 12)
    return (float(area), float(length.sum()/4), float((weights*radii).sum()),
            float((weights*radii**4).sum()), float(radii.max()))


@lru_cache(maxsize=1)
def _examples():
    # A small synthetic training set, fitted once. Include bevels and notches
    # so an almost rectangular silhouette need not become a rectangular box.
    rows = []
    for d in (.1, .2, .3, .4, .5):
        rows.append(("BOX", _signature([(0,0),(d,0),(1,0),(1,1),(0,1)])))
        rows.append(("PROFILE", _signature([(0,0),(1,0),(1,d),(d,d),(d,1),(0,1)])))
        rows.append(("PROFILE", _signature([(0,0),(1,0),(1,1-d),(1-d,1),(0,1)])))
    for n in (8, 12, 16, 24, 32, 64):
        rows.append(("ROUND", _signature([(cos(i*2*pi/n), sin(i*2*pi/n)) for i in range(n)])))
    return rows


def classify(vertices, faces):
    """Five nearest profiles. A vote is a preference, never a tolerance."""
    import numpy as np
    if not 4 <= len(faces) <= 100000 or len(vertices) > 300000:
        return None
    p = np.asarray(vertices, dtype=float)
    low, high = p[:, 2].min(), p[:, 2].max()
    if high-low < .003 or not np.isfinite(p).all():
        return None
    base = abs(p[:, 2]-low) < 1e-6
    if not np.all(base | (abs(p[:, 2]-high) < 1e-6)):
        return None
    # Two heights alone also describe wedges. Check correspondence before
    # inferring a footprint, including meshes with split face vertices.
    bottom = {tuple(x) for x in np.round(p[base,:2], 6)}
    top = {tuple(x) for x in np.round(p[~base,:2], 6)}
    if bottom != top:
        return None
    # Recover the perimeter from side triangles, independent of cap diagonals.
    adj = {}
    for tri in np.asarray(faces)[base[np.asarray(faces)].sum(axis=1)==2]:
        a, b = [tuple(x) for x in np.round(p[tri[base[tri]], :2], 6)]
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    if not 3 <= len(adj) <= 4096 or any(len(n) != 2 for n in adj.values()):
        return None
    v = min(adj)
    ring = []
    seen = set()
    while v not in seen:
        seen.add(v)
        ring.append(v)
        v = min(adj[v] - seen, default=v)
    if len(ring)==3 or len(seen) != len(adj):
        return dict(shape="PROFILE", votes=0)  # triangles and nested contours
    p = np.asarray(ring)
    edges = np.roll(p,-1,axis=0) - p
    x, y = edges[np.linalg.norm(edges,axis=1).argmax()]
    if hypot(x,y) < .003:
        return None
    try:
        signature = _signature((p-p[0]) @ np.array([[x,-y],[y,x]]) / hypot(x,y))
    except ValueError:
        return None
    ranking = sorted((sum((x-y)**2 for x,y in zip(signature, sample)), label)
                     for label, sample in _examples())[:5]
    votes = [label for _, label in ranking]
    label = max(votes, key=votes.count)
    return dict(shape=label if votes.count(label)>=3 else "PROFILE", votes=votes.count(label))


def _frame(obj, entity, scale, unit):
    import numpy as np
    from ifcopenshell.util.placement import get_local_placement
    if not entity.ObjectPlacement:
        raise ValueError("Missing placement")
    def matrix(e):
        if not e.ObjectPlacement or not e.ObjectPlacement.is_a("IfcLocalPlacement"):
            raise ValueError("Non-local placement")
        m = get_local_placement(e.ObjectPlacement).copy()
        m[:3, 3] *= unit
        return m
    world = np.asarray(obj.matrix_world, dtype=float).copy()
    world[:3, 3] *= scale
    transform = world @ np.linalg.inv(matrix(entity))
    if not np.allclose(transform[:3,:3].T @ transform[:3,:3], np.eye(3), atol=1e-6):
        raise ValueError("Non-rigid transform")
    return transform, matrix


def host_wall(obj, entity, host, scale, unit):
    """Only a complete straight IFC wall, never the opening bounding box."""
    import numpy as np
    import ifcopenshell.geom
    import ifcopenshell.util.shape as shape
    if not host.is_a("IfcWall") or not host.Representation:
        raise ValueError("Wall required")
    transform, matrix = _frame(obj, entity, scale, unit)
    frame = transform @ matrix(host)
    if not np.allclose(frame[:3, 2], [0,0,1], atol=1e-6):
        raise ValueError("Inclined wall")
    settings = ifcopenshell.geom.settings()
    settings.set("disable-opening-subtractions", True)
    model = ifcopenshell.geom.create_shape(settings, host)
    points = shape.get_vertices(model.geometry)
    lo, hi = points.min(0), points.max(0)
    size = hi-lo
    if min(size)<.03 or min(size[:2])>2 or max(size[:2])>500 or size[2]>100 or abs(shape.get_volume(model.geometry)-np.prod(size))>np.prod(size)*1e-5:
        raise ValueError("Non-rectangular wall")
    axis = int(size[1]>size[0])
    center = (lo+hi)/2
    center[2] = lo[2]
    def end(value):
        center[axis] = value
        return (frame @ np.append(center,1))[:3].tolist()
    return dict(guid=host.GlobalId, start=end(lo[axis]), end=end(hi[axis]),
                thickness=float(size[1-axis]), height=float(size[2]))


def _sizes(port, unit):
    from ifcopenshell.util.element import get_psets
    props = get_psets(port, psets_only=True)
    def value(*names):
        values = {row[k] for row in props.values() for k in names
                  if type(row.get(k)) in (int,float) and isfinite(row[k]) and row[k]>0}
        if len(values)!=1:
            raise ValueError("Missing or conflicting dimension")
        return float(values.pop()) * unit
    if port.PredefinedType == "PIPE":
        d = value("NominalDiameter","Diameter")
        return "DomainPiping", "Round", d, d
    if port.PredefinedType == "DUCT":
        if any("NominalDiameter" in row or "Diameter" in row for row in props.values()):
            d = value("NominalDiameter","Diameter")
            return "DomainHvac", "Round", d, d
        return "DomainHvac","Rectangular",value("Width","NominalWidth"),value("Height","NominalHeight")
    raise ValueError("Unsupported connector")


def design(obj, entity, piece, f, scale):
    from ifcopenshell.util.unit import calculate_unit_scale
    result = classify(piece["vertices"], piece["faces"])
    if not result:
        return None
    result.update(ports=[], incomplete=False)
    if not entity.is_a("IfcDistributionElement"):
        return result
    import numpy as np
    from ifcopenshell.util.system import get_ports
    try:
        ports = get_ports(entity)
        if not ports:
            return result
        if len(ports)>16:
            raise ValueError("Too many ports")
        unit = calculate_unit_scale(f)
        transform, matrix = _frame(obj, entity, scale, unit)
        for port in ports:
            m = transform @ matrix(port)
            domain, shape, w, h = _sizes(port, unit)
            if not (.001 <= w <= 10 and .001 <= h <= 10) or not np.isfinite(m).all():
                raise ValueError("Invalid dimensions")
            # IFC port Z describes placement. Revit checks the outward normal
            # against the actual face before creating a physical connector.
            result["ports"].append(dict(point=m[:3,3].tolist(), normal=m[:3,2].tolist(),
                                        up=m[:3,1].tolist(), domain=domain, shape=shape, width=w, height=h))
    except (ValueError, RuntimeError, AttributeError, TypeError, ArithmeticError):
        result.update(ports=[], incomplete=True)
    return result
