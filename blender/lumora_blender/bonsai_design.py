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
    return _vote(ring)


def _vote(ring):
    import numpy as np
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


def _section(triangles, z):
    """Intersect a section strictly between vertex elevations. Parallel
    segments on opposite sides of a triangle diagonal must form one edge."""
    import numpy as np
    sides = triangles[(triangles[:,:,2].min(1)<z) & (triangles[:,:,2].max(1)>z)]
    if not 3 <= len(sides) <= 4096:
        return None
    adj = {}
    for tri in sides:
        edge = []
        for i in range(3):
            a, b = tri[i-1], tri[i]
            if (a[2]>z) != (b[2]>z):
                point = a[:2]+(b[:2]-a[:2])*((z-a[2])/(b[2]-a[2]))
                edge.append(tuple(np.round(point, 7)))
        a, b = edge
        adj.setdefault(a,set()).add(b)
        adj.setdefault(b,set()).add(a)
    if any(len(v)!=2 for v in adj.values()):
        return None
    unseen, loops = set(adj), []
    while unseen:
        first = p = min(unseen)
        ring = []
        while p in unseen:
            unseen.remove(p)
            ring.append(p)
            p = min(adj[p] & unseen, default=first)
        if first not in adj[ring[-1]]:
            return None
        # Keep corners, drop only collinear triangulation points.
        pts = np.asarray(ring)
        a, b = pts-np.roll(pts,1,axis=0), np.roll(pts,-1,axis=0)-pts
        keep = abs(a[:,0]*b[:,1]-a[:,1]*b[:,0]) > 2e-7*(np.linalg.norm(a,axis=1)+np.linalg.norm(b,axis=1))
        if keep.sum()<3:
            return None
        loops.append(pts[keep])
    return loops


def complex_profile(vertices, faces):
    """Propose layers or a homothetic transition. Revit recomputes all sections."""
    import numpy as np
    if not 4 <= len(faces) <= 100000 or not 4 <= len(vertices) <= 300000:
        return None
    points = np.asarray(vertices, dtype=float)
    if not np.isfinite(points).all():
        return None
    levels = np.unique(np.round(points[:,2], 6))
    if not 2<=len(levels)<=33 or np.diff(levels).min()<.003:
        return None
    tri = points[np.asarray(faces)]
    normals = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    sides = np.ptp(tri[:,:,2],axis=1)>1e-6
    sloping = np.any(abs(normals[sides,2]) > 1e-6*np.linalg.norm(normals[sides],axis=1))
    if sloping:
        if len(levels)!=2:
            return None
        # Reject wedges and twists. The paired contours must have the same
        # normalized vertices, up to translation and one positive scale.
        caps=[]
        for z in levels:
            p = np.unique(np.round(points[abs(points[:,2]-z)<1e-6,:2], 6),axis=0)
            if not 3<=len(p)<=128 or np.ptp(p,axis=0).min()<.003:
                return None
            caps.append((p-p.mean(axis=0))/np.ptp(p,axis=0).max())
        if caps[0].shape!=caps[1].shape or not np.allclose(caps[0],caps[1],atol=2e-5,rtol=0):
            return None
    votes=[]
    count=0
    for lo, hi in zip(levels,levels[1:]):
        loops = _section(tri,(lo+hi)*.5)
        if not loops or sloping and len(loops)!=1:
            return None
        for ring in loops:
            count+=len(ring)
            if count>512:
                return None
            verdict = _vote(ring)
            if not verdict:
                return None
            votes.append(verdict["votes"])
    return dict(shape="LOFT" if sloping else "STACK", votes=min(votes), bands=len(levels)-1)



def _twist(lower, upper):
    """Angle of the best cyclic, uniform fit. A label never decides how to
    connect the rings. Only the triangle edges in the original IFC do that."""
    import numpy as np
    if len(lower) != len(upper):
        return 0.
    a, b = (r-r.mean(axis=0) for r in (lower, upper))
    a = a[:,0] + 1j*a[:,1]
    b = b[:,0] + 1j*b[:,1]
    fits = [np.vdot(a, np.roll(b, i)) for i in range(len(a))]
    # Circular and square sections have several equivalent alignments.
    best = max(abs(v) for v in fits)
    return min(abs(float(np.angle(v))) for v in fits if abs(v) >= best*(1.-1e-6))


def spatial_profile(vertices, faces):
    """Find one closed contour per elevation, welded across UV/material seams.
    The payload contains only a proposal, never a replacement triangulation."""
    import numpy as np
    if not 8 <= len(faces) <= 100000 or not 6 <= len(vertices) <= 300000:
        return None
    p = np.asarray(vertices, dtype=float)
    triangles = np.asarray(faces)
    if (p.shape != (len(vertices),3) or not np.isfinite(p).all() or
            triangles.shape != (len(faces),3) or triangles.dtype.kind not in 'iu' or
            triangles.min()<0 or triangles.max()>=len(p)):
        return None
    points, ids = np.unique(np.round(p,6), axis=0, return_inverse=True)
    levels, indices = np.unique(points[:,2], return_inverse=True)
    if not 2 <= len(levels) <= 33 or np.diff(levels).min()<.003-1e-8:
        return None
    rings = [{} for _ in levels]
    edges, caps = set(), set()
    sides = [0]*(len(levels)-1)
    for tri in ids.reshape(-1)[triangles].tolist():
        z = [int(indices[i]) for i in tri]
        lo, hi = min(z), max(z)
        if len(set(tri)) != 3 or hi-lo > 1:
            return None
        for k, j in enumerate(tri):
            edge = tri[k-1], j
            if edge in edges:
                return None
            edges.add(edge)
            if lo != hi and z[k-1] == z[k]:
                rings[z[k]].setdefault(edge[0], set()).add(j)
                rings[z[k]].setdefault(j, set()).add(edge[0])
        if lo == hi:
            caps.add(lo)
        else:
            sides[lo] += 1
    if (caps != {0,len(levels)-1} or any((j,i) not in edges for i,j in edges)
            or sum(map(len,rings))>512):
        return None
    votes, profiles = [], []
    for i, adj in enumerate(rings):
        if not 3<=len(adj)<=64 or any(len(n)!=2 for n in adj.values()):
            return None
        if i and sides[i-1]!=len(adj)+len(rings[i-1]):
            return None
        start = node = min(adj)
        order = []
        while node not in order:
            order.append(node)
            node = min(adj[node]-set(order), default=start)
        if len(order)!=len(adj) or start not in adj[order[-1]]:
            return None
        ring = points[order,:2]
        a = ring-ring[0]
        signed = np.sum(a[:,0]*np.roll(a[:,1],-1)-a[:,1]*np.roll(a[:,0],-1))
        if abs(signed)<2e-6 or np.min(np.linalg.norm(np.roll(a,1,axis=0)-a,axis=1))<.003:
            return None
        if signed<0:
            ring = ring[::-1]
        label = _vote(ring)
        if not label:
            return None
        votes.append(label["votes"])
        profiles.append(ring)
    turn = max(_twist(a,b) for a,b in zip(profiles,profiles[1:]))
    if len(levels)==2 and turn<1e-4:
        return None
    return dict(shape="TWIST" if turn>=1e-4 else "CURVED", votes=min(votes),
                bands=len(levels)-1, mapped=True)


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


def nesting_mode(obj):
    if (not getattr(obj,"lm_bonsai_choose",False) or not getattr(obj,"lm_bonsai_native",True)
            or (getattr(obj,"lm_bonsai_angles","AUTO")=="FIXED" and getattr(obj,"lm_bonsai_nesting","AUTO")!="NATIVE_SIZE") or getattr(obj,"lm_bonsai_surface","AUTO")=="MESH"):
        return "AUTO"
    return getattr(obj,"lm_bonsai_nesting","AUTO")


def design(obj, entity, piece, f, scale, adaptive=False, spatial=False, continuous=False, templates=False, angles=False, nesting=False, continuous_nesting=False, native_sizes=False):
    from ifcopenshell.util.unit import calculate_unit_scale
    mode = getattr(obj,"lm_bonsai_surface","AUTO") if getattr(obj,"lm_bonsai_choose",False) else "AUTO"
    result = None
    if continuous and adaptive and mode!="MESH":
        from .bonsai_continuous import recognize, opening
        required = (getattr(obj,"lm_bonsai_choose",False) and getattr(obj,"lm_bonsai_native",True)
                    and (getattr(obj,"lm_bonsai_angles","AUTO")=="REQUIRE" or nesting_mode(obj) in {"ADAPTIVE","STEPS","CONTINUOUS","NATIVE_SIZE"}))
        result=recognize(piece["vertices"],piece["faces"],mode=="AUTO" and not required)
        if result:
            result["native"]=not getattr(obj,"lm_bonsai_choose",False) or bool(getattr(obj,"lm_bonsai_native",True))
            if templates and result["native"]:
                from .bonsai_continuous import template_hint
                result["templateHint"] = template_hint(piece["vertices"], result["sections"])
                if native_sizes and nesting_mode(obj)=="NATIVE_SIZE":
                    result["nesting"]="NATIVE_SIZE"
                if angles and (not getattr(obj,"lm_bonsai_choose",False) or getattr(obj,"lm_bonsai_angles","AUTO")!="FIXED"):
                    from .bonsai_continuous import nonparallel
                    if nonparallel(piece["vertices"],result["sections"]):
                        result["angleControls"] = True
                        if nesting:
                            choice = nesting_mode(obj)
                            if choice in {"ADAPTIVE","STEPS"} or (choice=="CONTINUOUS" and continuous_nesting) or (choice=="AUTO" and
                                    (entity.is_a() in {"IfcDoor","IfcWindow"} or entity.is_a("IfcDistributionElement"))):
                                result["nesting"] = choice
            result["toleranceMM"]=round(float(getattr(obj,"lm_bonsai_fit_mm",10)),2)
            if mode=="SMOOTH" and entity.is_a() in {"IfcDoor","IfcWindow"} and getattr(obj,"lm_bonsai_cut",""):
                result["cut"]=opening(obj.lm_bonsai_cut,scale)
        elif mode=="SMOOTH":
            return None
    if not result:
        result = classify(piece["vertices"], piece["faces"])
    if not result and adaptive:
        result = complex_profile(piece["vertices"], piece["faces"])
    if not result and adaptive and spatial:
        result = spatial_profile(piece["vertices"], piece["faces"])
    if not result:
        return None
    if adaptive:
        result["adaptive"] = True
        result["scalePorts"] = result.get("nesting") not in {"STEPS","CONTINUOUS"} and bool(getattr(obj, "lm_bonsai_scale_ports", True))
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
