"""Recover planar stations from a triangulated solid, without assuming a world Z axis.
The receiver validates the proposal against the original indexed geometry.
"""
from collections import defaultdict


def _cycle(edges):
    links = defaultdict(set)
    for a, b in edges:
        links[a].add(b)
        links[b].add(a)
    if not 6 <= len(links) <= 64 or any(len(row) != 2 for row in links.values()):
        return None
    start = node = min(links)
    order = []
    while node not in order:
        order.append(node)
        node = min(links[node] - set(order), default=start)
    return order if start in links[order[-1]] and len(order)==len(links) else None


def opening(source, scale):
    """Sample one explicit closed wire. Do not modify the user's curve."""
    import bpy
    obj = bpy.data.objects.get(source)
    if not obj or obj.type not in {"MESH", "CURVE"}:
        raise ValueError("Vano")
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        if not mesh or len(mesh.edges)>64:
            raise ValueError("Vano")
        order = _cycle(tuple(e.vertices) for e in mesh.edges)
        if not order or len(order)!=len(mesh.vertices):
            raise ValueError("Vano")
        return [[round(x * scale,7) for x in evaluated.matrix_world @ mesh.vertices[i].co] for i in order]
    finally:
        evaluated.to_mesh_clear()


def recognize(vertices, faces, automatic=True):
    import numpy as np
    if not 20<=len(faces)<=4096 or not 12<=len(vertices)<=12288:
        return None
    xyz, tri = np.asarray(vertices,dtype=float), np.asarray(faces)
    if (xyz.shape!=(len(vertices),3) or tri.shape!=(len(faces),3) or not np.isfinite(xyz).all()
            or tri.dtype.kind not in "iu" or tri.min()<0 or tri.max()>=len(xyz)):
        return None
    _, raw, weld = np.unique(np.round(xyz,6),axis=0,return_index=True,return_inverse=True)
    p, t = xyz[raw], weld.reshape(-1)[tri]
    normals = np.cross(p[t[:,1]]-p[t[:,0]],p[t[:,2]]-p[t[:,0]])
    length = np.linalg.norm(normals,axis=1)
    if min(length)<1e-10:
        return None
    normals /= length[:,None]
    edge, touching = {}, defaultdict(set)
    for i, row in enumerate(t.tolist()):
        for k, a in enumerate(row):
            pair = a,row[k-1]
            if pair in edge:
                return None
            edge[pair] = i
            touching[a].add(i)
    if any((b,a) not in edge for a,b in edge):
        return None

    # Connected coplanar face groups are cap candidates. Lateral facets
    # alone cannot supply an ordered loop with six distinct vertices.
    graph = defaultdict(set)
    for (a,b),i in edge.items():
        j=edge[b,a]
        if np.dot(normals[i],normals[j])>1-2e-8:
            graph[i].add(j)
    remaining=set(range(len(t)))
    caps=[]
    while remaining:
        group=set()
        stack=[remaining.pop()]
        while stack:
            i=stack.pop()
            group.add(i)
            for j in graph[i] & remaining:
                remaining.remove(j)
                stack.append(j)
        if len(group)<4:
            continue
        boundary=[(int(a),int(row[k-1])) for i in group for row in [t[i]]
                  for k,a in enumerate(row) if edge[row[k-1],a] not in group]
        loop=_cycle(boundary)
        if loop:
            caps.append((loop,group))
    # Straight generators can also produce long planar side strips. A cap
    # must meet one complete band, and its opposite must be uniquely reachable.
    caps=[(ring,group) for ring,group in caps
          if len(set().union(*(touching[i] for i in ring))-group)==2*len(ring)]
    caps.sort(key=lambda cap:tuple(p[cap[0]].mean(0)[::-1]))
    matches=[]
    for index,(ring,group) in enumerate(caps):
        ends={frozenset(other):last for other,last in caps[index+1:] if len(other)==len(ring)}
        if not ends:
            continue
        match=_trace_sections(p,t,raw,edge,touching,automatic,ring,set(group),ends)
        if match:
            if matches:
                return None
            matches.append(match)
    return matches[0] if matches else None


def _trace_sections(p,t,raw,edge,touching,automatic,ring,used,ends):
    import numpy as np
    from .bonsai_design import _vote
    count=len(ring)
    if automatic and count<12:
        return None
    rings, votes, seen = [], [], set()
    while True:
        if (len(rings)>=33 or (len(rings)+1)*count>512 or len(ring)!=count or seen.intersection(ring)):
            return None
        seen.update(ring)
        points = p[ring]
        local = points-points.mean(0)
        _,_,frame = np.linalg.svd(local,full_matrices=False)
        if np.max(abs(local@frame[2]))>1e-5:
            return None
        label = _vote(local @ frame[:2].T)
        if not label or automatic and label["shape"]!="ROUND":
            return None
        votes.append(label["votes"])
        rings.append([int(raw[i]) for i in ring])
        last=ends.get(frozenset(ring))
        if last:
            break
        sides=set().union(*(touching[a] for a in ring))-used
        if len(sides)!=2*count:
            return None
        used |= sides
        # Walk the entire band, independent of which diagonal was used.
        nxt=set(t[list(sides)].flatten().tolist())-set(ring)
        if len(nxt)!=count or seen & nxt:
            return None
        above=_cycle((a,b) for a in nxt for b in nxt if a<b and (a,b) in edge and
                     ((edge[a,b] in sides) != (edge[b,a] in sides)))
        if not above:
            return None
        options=[]
        for seq in (above,above[::-1]):
            for k in range(count):
                candidate=seq[k:]+seq[:k]
                if all((a,b) in edge for a,b in zip(ring,candidate)):
                    options.append((np.sum((points-p[candidate])**2),candidate))
        if not options:
            return None
        ring=min(options)[1]
    if len(rings)<2 or used & last or used|last!=set(range(len(t))):
        return None
    return dict(shape="SMOOTH",votes=min(votes),bands=len(rings)-1,sections=rings)


def template_hint(vertices, sections):
    """Classify ring frames for template search. Never send a local file name.

    Transport the first normal by the shortest rotation between stations.
    This separates a change of slope from an in-plane spin and removes
    translation, scale, mesh numbering and the choice of the initial seam.
    """
    import numpy as np
    from itertools import product

    xyz = np.asarray(vertices, dtype=float)
    previous = None
    tilt = twist = bend = 0.
    for section in sections:
        q = xyz[section]
        q = q - q.mean(0)
        n = np.cross(q, np.roll(q, -1, axis=0)).sum(0)
        norm = np.linalg.norm(n)
        if not np.isfinite(norm) or norm < 1e-12:
            raise ValueError("Sección sin área")
        n /= norm
        tilt = max(tilt, np.sqrt(max(0., 1.-np.max(abs(n))**2)))
        if previous is not None:
            old, normal = previous
            dot = float(normal @ n)
            if dot <= 0:
                raise ValueError("Secciones invertidas")
            axis = np.cross(normal, n)
            bend += np.linalg.norm(axis)
            moved = old + np.cross(axis, old) + np.cross(axis, np.cross(axis, old))/(1.+dot)
            # Best rotation on the new plane, using all corresponding radii.
            twist += abs(np.arctan2(np.cross(moved, q).sum(0) @ n, (moved*q).sum()))
        previous = q, n

    # Five nearest synthetic examples, with a band for numerical noise.
    values = (0., .002, .005, .03, .08, .25, .6, 1.)
    signature = min(1., max(tilt, bend)), min(1., twist)
    samples = sorted(((signature[0]-a)**2+(signature[1]-b)**2,
                      ("AXIAL", "TWISTED", "TILTED", "BOTH")[2*(a>.01)+(b>.01)])
                     for a, b in product(values, repeat=2))
    votes = [tag for _, tag in samples[:5]]
    return max(votes, key=votes.count)


def nonparallel(vertices, sections):
    """Inspect every station, including bends with two parallel end caps."""
    import numpy as np
    points = np.asarray(vertices, dtype=float)
    normals = []
    for station in sections:
        local = points[station]
        local = local - local.mean(0)
        n = np.cross(local, np.roll(local, -1, axis=0)).sum(0)
        length = np.linalg.norm(n)
        if not np.isfinite(length) or length < 1e-12:
            return False
        normals.append(n / length)
    return any(np.linalg.norm(np.cross(normals[0], n)) > 1e-4 for n in normals[1:])
