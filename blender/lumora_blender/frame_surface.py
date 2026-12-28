"""Conforming orthogonal plates, net outlines and shear walls in the building grid."""

from bisect import bisect_left
from itertools import combinations
from math import isfinite


def cutouts(part):
    """Compute through-void boxes in physical coordinates before overlap deductions."""
    from .frame_geometry import WALL, SLAB

    wall = part["kind"] == WALL
    u = int(wall and part["size"][1] > part["size"][0])
    v = 2 if wall else 1
    holes = []
    for a, b, c, d in part.get("openings" if wall else "voids", []):
        if (
            part["kind"] not in (SLAB, WALL)
            or not part.get("shell")
            or not all(isfinite(x) for x in (a, b, c, d))
            or not (0 <= a < b <= part["size"][u] + 1e-5 and 0 <= c < d <= part["size"][v] + 1e-5)
            or (wall and (a == 0 or b >= part["size"][u] or d >= part["size"][v]))
        ):
            raise ValueError("Revisa los límites del vano pasante · " + part["name"])
        lo, hi = list(part["lo"]), list(part["hi"])
        for k, x, y in ((u, a, b), (v, c, d)):
            lo[k] = round(lo[k] + x, 6)
            hi[k] = min(hi[k], round(part["lo"][k] + y, 6))
        if any(all(lo[k] < h["hi"][k] and hi[k] > h["lo"][k] for k in (u, v)) for h in holes):
            raise ValueError("Vanos superpuestos · " + part["name"])
        holes.append(dict(lo=lo, hi=hi))
    return holes


def _grid(p, nodes, floors):
    from .frame_geometry import WALL

    n = p["shell"]
    if type(n) is not int or not 2 <= n <= 8:
        raise ValueError("Usa entre 2 y 8 divisiones · " + p["name"])
    wall = p["kind"] == WALL
    u = int(wall and p["size"][1] > p["size"][0])
    v = 2 if wall else 1
    w = 3 - u - v
    pos = p["center"][w] if wall else p["level"]
    if wall:
        z = sorted({*p["ends"], *(level for level in floors if p["ends"][0] < level < p["ends"][1])})
        panels = [((p["lo"][u], p["hi"][u]), pair) for pair in zip(z, z[1:])]
    else:
        panels = p["panels"]
    cuts = {u: set(), v: set(), w: {pos}}
    optional = {u: set(), v: set()}
    for panel in panels:
        for k, (a, b) in zip((u, v), panel):
            cuts[k].update((a, b))
            optional[k].update(round(a + (b - a) * j / n, 8) for j in range(1, n))
    if wall:
        cuts[u].add(p["center"][u])
    holes = cutouts(p)
    for hole in holes:
        for k in (u, v):
            for side in ("lo", "hi"):
                x = hole[side][k]
                if min(cuts[k]) < x < max(cuts[k]):
                    cuts[k].add(x)
    for node in nodes:
        xyz = node["xyz"]
        if xyz[w] == pos and all(min(cuts[k]) <= xyz[k] <= max(cuts[k]) for k in (u, v)):
            for k in (u, v):
                cuts[k].add(xyz[k])
    return dict(part=p, axes=(u, v, w), cuts=cuts, optional=optional, holes=holes)


def _conform(grids, tol):
    # Only grids that intersect share cut lines. Propagate to adjoining panels
    # until their edge nodes coincide, avoiding global refinement of every storey.
    links = []
    for a, b in combinations(grids, 2):
        if all(
            max(min(a["cuts"][k]), min(b["cuts"][k])) <= min(max(a["cuts"][k]), max(b["cuts"][k]))
            for k in range(3)
        ):
            links.extend(((a, b), (b, a)))

    def spread():
        changed = True
        while changed:
            changed = False
            for a, b in links:
                for k in b["axes"][:2]:
                    target = b["cuts"][k]
                    lo, hi = min(target), max(target)
                    new = {x for x in a["cuts"][k] if lo < x < hi} - target
                    if new:
                        target.update(new)
                        changed = True

    spread()
    for g in grids:
        for k, values in g["optional"].items():
            for x in sorted(values):
                if all(abs(v - x) > tol for v in g["cuts"][k]):
                    g["cuts"][k].add(x)
    spread()


def mesh(parts, surfaces, bars, nodes, joint, identity, tol, refinement=None, bearings=False, grading=0):
    from .frame_geometry import WALL, SLAB
    from .frame_shell import split_bars

    floors = {n["xyz"][2] for n in nodes}
    floors.update(p["level"] for p in parts if p["kind"] == SLAB)
    floors.update(z for p in parts if p["kind"] == WALL and p.get("shell") for z in p["ends"])
    grids = [_grid(p, nodes, floors) for p in parts if p.get("shell")]
    if bearings:
        from .frame_bearing import boundaries
        boundaries(parts,grids)
    _conform(grids, tol)
    from .frame_local import Partitions
    local=isinstance(refinement,Partitions)
    if bearings and not local:
        if grading:
            from .frame_bearing import grade
            grade(grids,tol,grading)
            _conform(grids,tol)
        # Resolve face lines before the first solve. Keep coarse distant strips
        # short enough for the thinnest common edge in the transverse direction.
        for _ in range(12):
            added=False
            for g in grids:
                u,v,_=g["axes"]
                for i,j in [(u,v),(v,u)]:
                    y=sorted(g["cuts"][j])
                    span=min(b-a for a,b in zip(y,y[1:]))
                    if span<=tol:
                        raise ValueError("Caras o franjas muy próximas en "+g["part"]["name"]+". Revisa la gradación o la tolerancia.")
                    x=sorted(g["cuts"][i])
                    for a,b in zip(x,x[1:]):
                        if b-a>8*span:
                            g["cuts"][i].add(round((a+b)/2,8))
                            added=True
            if not added:
                break
            _conform(grids,tol)
    if refinement and not local:
        # Preserve the original optional divisions even close to a targeted cut.
        for g in grids:
            for axis, values in refinement.get(g["part"]["name"], {}).items():
                g["cuts"][axis].update(values)
        _conform(grids, tol)
    cells, supports, occupied = [], [], set()
    for g in grids:
        p = g["part"]
        u, v, w = g["axes"]
        name = p["name"]
        wall = v == 2
        xs, ys = (sorted(g["cuts"][k]) for k in (u, v))
        pos = next(iter(g["cuts"][w]))
        start = len(cells)
        used = set()

        def point(x, y):
            xyz = [pos] * 3
            xyz[u], xyz[v] = x, y
            return joint(xyz)

        rectangles = refinement[name] if local else (
            (x,a,y,b) for y,b in zip(ys,ys[1:]) for x,a in zip(xs,xs[1:])
            if not any(h["lo"][u] < (x+a)/2 < h["hi"][u] and h["lo"][v] < (y+b)/2 < h["hi"][v]
                       for h in g["holes"])
        )
        for x,a,y,b in rectangles:
            dx, dy = a - x, b - y
            if min(dx, dy) <= tol or max(dx, dy) > 20 * min(dx, dy):
                raise ValueError(
                    "Subdivisión muy estrecha en " + name + ". Ajusta divisiones o alinea los bordes."
                )
            ids = [point(i, j) for i, j in ((x, y), (a, y), (a, b), (x, b))]
            if tuple(ids) in occupied:
                raise ValueError("Láminas superpuestas · " + name)
            occupied.add(tuple(ids))
            used.update(ids)
            for i in ids:
                n = nodes[i]
                n["_plate"] = True
                if name not in n["members"]:
                    n["members"].append(name)
                n["neighbors"].extend(j for j in ids if j != i)
            cells.append(
                dict(
                    id=identity("shell", name, *(nodes[i]["id"] for i in ids)),
                    name=name,
                    nodes=ids,
                    plane="XYZ"[u] + "XYZ"[v],
                    t=p["size"][w],
                    fc=p.get("fc", 28.0),
                    dx=dx,
                    dy=dy,
                )
            )
        area = sum(c["dx"] * c["dy"] for c in cells[start:])
        if not area:
            raise ValueError("Superficie sin material · " + name)
        if wall:
            mass = p["volume"] * p.get("density", 24.0)
            loads = [mass / area, 0.0, 0.0, 0.0, 0.0]
            zlevels = sorted(z for z in floors if ys[0] <= z <= ys[-1])
            # Index each storey once. Refined walls can have thousands
            # of interior points sharing the same nearest mass destinations.
            rows={level:[] for level in zlevels}
            for i in used:
                z=nodes[i]["xyz"][2]
                if z in rows:
                    rows[z].append((nodes[i]["xyz"][u],i))
            for row in rows.values():
                row.sort()
            for i in sorted(used):
                node = nodes[i]
                z = node["xyz"][2]
                if z == ys[0]:
                    supports.append(dict(name=name, base=i, support=p.get("support", "AUTO"), surface=True))
                if z not in zlevels:
                    j = bisect_left(zlevels, z)
                    lower, upper = zlevels[j - 1 : j + 1]
                    targets = []
                    for level in (lower, upper):
                        row=rows[level]
                        x=node["xyz"][u]
                        at=bisect_left(row,(x,))
                        nearest=min(row[max(0,at-1):at+1],key=lambda p:(abs(p[0]-x),p[1]))[1]
                        targets.append([nearest, 1 - abs(level - z) / (upper - lower)])
                    node["wallMassTo"] = targets
            top = point(p["center"][u], ys[-1])
            if top not in used:
                raise ValueError("Falta conexión en la coronación · " + name)
            p["wallTop"] = top
            if p.get("fixed") and not bearings:
                nodes[top]["wallGravity"] = nodes[top].get("wallGravity", 0.0) + p["fixed"]
        else:
            s = surfaces[name]
            loads = [q * s["area"] / area for q in s["loads"]]
        for c in cells[start:]:
            c.update(loads=loads, storage=not wall and surfaces[name]["storage"])
    split_bars(bars, nodes, identity, tol, vertical=True)
    return cells, supports
