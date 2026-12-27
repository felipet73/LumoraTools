"""Recognise full-thickness rectangular openings in an evaluated orthogonal wall."""

import numpy as np


def detect(points, triangles, *, slab=False):
    xyz = np.asarray(points)
    extent = np.ptp(xyz, axis=0)
    long = int(extent[1] > extent[0])
    xyz = (xyz - xyz.min(axis=0)).round(5)[:, [0,1,2] if slab else [long, 2, 1 - long]]
    w, h, t = xyz.max(axis=0)
    tri = xyz[np.asarray(triangles)]
    error = ValueError("Se requiere una losa ortogonal de espesor constante con huecos pasantes" if slab
                       else "Se requiere un muro prismático con vanos rectangulares pasantes")
    if not len(tri) or len(tri) > 20000 or min(w, h, t) < 0.02:
        raise error
    norm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    plane = abs(norm).argmax(axis=1)
    if (np.min(np.ptp(tri, axis=1), axis=1) > 0).any() or (np.linalg.norm(norm, axis=1) < 1e-10).any():
        raise error
    faces = tri[plane == 2]
    if not np.isin(faces[:, :, 2], [0, t]).all():
        raise error
    xs, zs = [sorted({0.0, span, *tri[plane == i, 0, i]}) for i, span in enumerate((w, h))]
    if len(xs) * len(zs) > 1024 or len(xs) * len(zs) * len(faces) > 1000000:
        raise ValueError("Simplifica la geometría de la superficie")

    # Probe each interval on both outer skins. Compare surface areas as a
    # second check for missing jambs, internal faces and blind recesses.
    def occupied(pts):
        a, b, c = pts.transpose(1, 0, 2)
        mask = set()
        for i, (x1, x2) in enumerate(zip(xs, xs[1:])):
            for j, (z1, z2) in enumerate(zip(zs, zs[1:])):
                p = [(x1 + x2) / 2, (z1 + z2) / 2]

                def side(u, v):
                    return (v[:, 0] - u[:, 0]) * (p[1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (p[0] - u[:, 0])

                cross = np.stack((side(a, b), side(b, c), side(c, a)))
                if ((cross >= -1e-10).all(axis=0) | (cross <= 1e-10).all(axis=0)).any():
                    mask.add((i, j))
        return mask

    left, right = (occupied(faces[faces[:, 0, 2] == v, :, :2]) for v in (0, t))
    if left != right or not left:
        raise error
    void = {(i, j) for i in range(len(xs) - 1) for j in range(len(zs) - 1)} - left
    if slab:
        # Rectangular complement tiles describe both interior holes and re-entrant edges.
        area = perimeter = 0.
        for i,j in left:
            dx,dy = xs[i+1]-xs[i], zs[j+1]-zs[j]
            area += dx*dy
            for di,dj in ((-1,0),(1,0),(0,-1),(0,1)):
                if (i+di,j+dj) not in left:
                    perimeter += dy if di else dx
        if abs(2*area+t*perimeter-np.linalg.norm(norm, axis=1).sum()/2) > max(area,1.)*1e-5:
            raise error
        return [[float(xs[i]),float(xs[i+1]),float(zs[j]),float(zs[j+1])] for i,j in sorted(void)]
    holes = []
    while void:
        queue = [min(void)]
        group = set()
        while queue:
            i, j = queue.pop()
            if (i, j) in void:
                group.add((i, j))
                void.remove((i, j))
                queue.extend([(i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)])
        ii, jj = zip(*group)
        a, b, c, d = xs[min(ii)], xs[max(ii) + 1], zs[min(jj)], zs[max(jj) + 1]
        if len(group) != (max(ii) - min(ii) + 1) * (max(jj) - min(jj) + 1) or a == 0 or b == w or d == h:
            raise error
        holes.append([float(v) for v in (a, b, c, d)])
    expected = 2 * (w * h + t * (w + h))
    for a, b, c, d in holes:
        expected += 2 * (t * (d - c + (b - a if c else 0)) - (b - a) * (d - c))
    if abs(expected - np.linalg.norm(norm, axis=1).sum() / 2) > 1e-6 * expected:
        raise error
    return holes
