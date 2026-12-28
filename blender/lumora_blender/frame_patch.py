"""Conforming local subdomains cut from orthogonal concrete members.

Only actual cuts receive displacements. Opening faces and physical edges
are traction free. All intersecting parts share a single grid and material
in their intersection. No modification of the global analytical model.
"""

from collections import defaultdict
from itertools import product

import numpy as np

from .frame_hex import BITS
from .frame_surface import cutouts

EPS = 1e-8


def inside(points, part):
    return ((points >= np.subtract(part["lo"], EPS)) & (points <= np.add(part["hi"], EPS))).all(axis=1)


def material(points, part):
    mask = inside(points, part)
    for hole in cutouts(part):
        mask &= ~inside(points, hole)
    return mask


def parts_in(m, zone, margin, fit=False):
    host = next(p for p in m["parts"] if p["name"] == zone["name"])
    u = int(host["kind"] == "IfcWall" and host["size"][1] > host["size"][0])
    v = 2 if host["kind"] == "IfcWall" else 1
    w = 3 - u - v
    t = host["size"][w]
    # Include the junction and a length of support above/below the cut.
    domain = np.array([host["lo"], host["hi"]], dtype=float)
    domain[:, [u, v]] = np.array(zone["bounds"]).reshape(2, 2).T
    domain += np.outer([-1, 1], np.eye(3)[w] * 2 * t + margin * t)
    lo, hi = np.round(domain, 8)
    if fit:
        if zone.get("transition"):
            from . import frame_transition

            frame_transition.protect(m["parts"], host, zone, lo, hi)
        if zone.get("volume"):
            from .frame_volume import extend

            extend(m["parts"], host, zone, lo, hi, margin)
        # Take a complete section of every crossing member. Leave some
        # material beyond the junction, not a prescribed face at the joint.
        for _ in range(len(m["parts"]) + 1):
            before = (tuple(lo), tuple(hi))
            for p in m["parts"]:
                if not np.all(np.minimum(hi, p["hi"]) - np.maximum(lo, p["lo"]) > EPS):
                    continue
                if p.get("shell"):
                    across = [2 if p["kind"] == "IfcSlab" else int(p["size"][0] > p["size"][1])]
                elif p["kind"] in ("IfcColumn", "IfcBeam"):
                    across = [d for d in range(3) if d != p["axis"]]
                else:
                    continue
                for d in across:
                    if p["lo"][d] < lo[d] - EPS:
                        lo[d] = p["lo"][d] - t
                    if p["hi"][d] > hi[d] + EPS:
                        hi[d] = p["hi"][d] + t
            if before == (tuple(lo), tuple(hi)):
                break
        else:
            raise ValueError("No se pudieron ajustar las caras de corte")
    parts = []
    for p in m["parts"]:
        if not np.all(np.minimum(hi, p["hi"]) - np.maximum(lo, p["lo"]) > EPS):
            continue
        if p.get("shell") and p["kind"] == "IfcWall" and p["lo"][2] >= lo[2] - EPS:
            # The base trace would need individual footing constraints, not
            # displacements from an artificial cut in the wall.
            raise ValueError("El recorte alcanza la base del muro · revisa la cimentación")
        if not p.get("shell") and p["kind"] not in ("IfcColumn", "IfcBeam"):
            raise ValueError("Conexión sin representación sólida · " + p["name"])
        parts.append(p)
    if not parts:
        raise ValueError("Zona fuera del volumen físico")
    return host, (u, v, w), (lo, hi), parts


def _grid(domain, parts, zone, axes, step, limit, extra=None, focus=None, maximum=None):
    lo, hi = domain
    edges = [{x, y} for x, y in zip(lo, hi)]
    for axis, bounds in zip(axes[:2], np.array(zone["bounds"]).reshape(2, 2)):
        edges[axis].update(np.round(bounds, 8))
    for part in parts:
        for box in [part, *cutouts(part)]:
            for d in range(3):
                for corner in ("lo", "hi"):
                    x = round(box[corner][d], 8)
                    if lo[d] < x < hi[d]:
                        edges[d].add(x)
    if extra:
        for edge, values in zip(edges, extra):
            edge.update(values)
    lines = []
    for d, edge in enumerate(edges):
        grid = sorted(edge)
        line = [grid[0]]
        for a, b in zip(grid, grid[1:]):
            rate = 1
            if focus is not None:
                low, high = focus[d]
                if b <= low + EPS or a >= high - EPS:
                    rate = 2.25
            size = min(step * rate, maximum) if maximum else step * rate
            n = int(np.ceil((b - a) / size - 1e-8))
            if n > limit or n < 1:
                raise ValueError("Revisa las dimensiones del sólido")
            line.extend(np.linspace(a, b, n + 1)[1:])
        lines.append(np.array(line))
    if np.prod([len(a) for a in lines]) > 12 * limit:
        raise ValueError("Caja de corte demasiado grande para la malla local")
    return lines


def mesh(m, zone, margin, divisions, limit, *, radius=0, surfaces=False):
    host, axes, domain, parts = parts_in(m, zone, margin, surfaces)
    u, v, w = axes
    t = host["size"][w]
    from . import frame_fillet

    arcs = frame_fillet.corners(host, axes, domain, radius)
    extra = frame_fillet.lines(arcs, radius, axes)
    step = t / divisions
    if arcs:
        # Resolve small radii even at the first mesh. Limit the aspect
        # ratio across the shortest arc interval (r/4).
        step = min(step, 3 * radius * np.sqrt(2 / divisions))
    if surfaces and zone.get("transition"):
        from . import frame_transition

        frame_transition.layers(host, axes, zone, arcs, radius, extra, step, domain, parts)
    focus = None
    if zone.get("volume"):
        from .frame_volume import spacing, planes

        focus = spacing(host, zone, axes)
        planes(extra, domain, host, axes, zone, step, parts)
    # The shortest arc interval spans r/4. Retain the 12:1 aspect guard.
    maximum = 3 * radius if arcs and focus is not None else None
    lines = _grid(domain, parts, zone, axes, step, limit, extra, focus, maximum)
    grid = np.stack(np.meshgrid(*lines, indexing="ij"), axis=-1)
    centers = ((grid[1:, 1:, 1:] + grid[:-1, :-1, :-1]) / 2).reshape(-1, 3)
    occupied = np.zeros(len(centers), dtype=bool)
    masks = {}
    fc = np.zeros(len(centers))
    for p in parts:
        mask = material(centers, p)
        if np.any(occupied & mask & (fc != p.get("fc", 28.0))):
            raise ValueError("Confirma la resistencia en la intersección de materiales distintos")
        fc[mask] = p.get("fc", 28.0)
        occupied |= mask
        masks[p["name"]] = mask
    if not occupied.any():
        raise ValueError("Recorte sin material")
    if occupied.sum() > limit:
        raise ValueError(f"Más de {limit} ladrillos en el recorte local")
    ix = np.array(np.unravel_index(np.flatnonzero(occupied), np.subtract(grid.shape[:3], 1))).T
    vertices = ix[:, None, :] + BITS
    unique, inverse = np.unique(
        np.ravel_multi_index(vertices.transpose(2, 0, 1), grid.shape[:3]), return_inverse=True
    )
    cells = inverse.reshape(-1, 8)
    if len(unique) > limit:
        raise ValueError(f"Más de {limit} nudos en el recorte local")
    points = grid.reshape(-1, 3)[unique]
    sizes = np.round(points[cells[:, -1]] - points[cells[:, 0]], 12)
    if np.any(sizes.max(axis=1) > 12 * sizes.min(axis=1)):
        raise ValueError("Malla sólida demasiado esbelta. Revisa las caras próximas.")
    masks = {name: mask[occupied] for name, mask in masks.items()}
    mid = centers[occupied]
    target = masks[zone["name"]].copy()
    for axis, (a, b) in zip((u, v), np.reshape(zone["bounds"], (2, 2))):
        target &= (mid[:, axis] > a) & (mid[:, axis] < b)
    cuts = defaultdict(set)
    for d, side in product(range(3), range(2)):
        probe = mid.copy()
        probe[:, d] = domain[side][d] + (2 * side - 1) * 1e-7
        face = abs(points[cells[:, side * 7], d] - domain[side][d]) < EPS
        for p in parts:
            at = face & masks[p["name"]] & material(probe, p)
            if not at.any():
                continue
            if p.get("shell"):
                normal = 2 if p["kind"] == "IfcSlab" else int(p["size"][0] > p["size"][1])
                if d == normal:
                    raise ValueError("El corte divide el espesor · amplía el margen en " + p["name"])
            if not p.get("shell") and d != p["axis"]:
                raise ValueError("El corte atraviesa una sección lateral · " + p["name"])
            ids = cells[at][:, BITS[:, d] == side]
            cuts[p["name"]].update(ids.ravel())
    grid = dict(
        points=points,
        cells=cells,
        sizes=sizes,
        target=target,
        fc=fc[occupied],
        cuts=cuts,
        axes=axes,
        masks=masks,
        parts=parts,
        host=host,
        lines=lines,
        domain=domain,
        surfaces=surfaces,
        joint=bool(zone.get("joint")),
    )
    if arcs:
        frame_fillet.apply(grid, zone, arcs, radius)
    return grid


class Boundary:
    """Global Q4 and line kinematics sampled at artificial cuts only."""

    def __init__(self, m):
        self.xyz = np.asarray([n["xyz"] for n in m["nodes"]])
        self.motion = np.asarray([n["displacements"] for n in m["nodes"]])
        self.quake = np.asarray([n["earthquake"] for n in m["nodes"]])
        self.shells = defaultdict(list)
        self.bars = defaultdict(list)
        for c in m["shells"]:
            self.shells[c["name"]].append(c)
        for b in m["bars"]:
            self.bars[b["name"]].append(b)

    def interpolate(self, p, points, *, full=False):
        cells = self.shells[p["name"]]
        if cells:
            axes = ["XYZ".index(k) for k in cells[0].get("plane", "XY")]
            ids = np.array([c["nodes"] for c in cells])
            a, b = self.xyz[ids[:, 0]], self.xyz[ids[:, 2]]
        else:
            bars = self.bars[p["name"]]
            if not bars or any(b.get("released") or b.get("offset") for b in bars):
                raise ValueError("Revisa el corte en la barra o sus liberaciones · " + p["name"])
            axes = [p["axis"]]
            ids = np.array([[b["i"], b["j"]] for b in bars])
            a, b = self.xyz[ids[:, 0]], self.xyz[ids[:, 1]]
        # Restrict candidate elements to the vicinity of the cut.
        keep = np.ones(len(ids), dtype=bool)
        for k in axes:
            keep &= (b[:, k] >= points[:, k].min() - EPS) & (a[:, k] <= points[:, k].max() + EPS)
        a, b, ids = a[keep], b[keep], ids[keep]
        values = []
        for pt in points:
            hits = np.ones(len(ids), dtype=bool)
            for k in axes:
                hits &= (a[:, k] <= pt[k] + EPS) & (b[:, k] >= pt[k] - EPS)
            where = np.flatnonzero(hits)
            if not len(where):
                raise ValueError("No se pudo interpolar el corte · " + p["name"])
            i = where[0]
            r = (pt[axes] - a[i, axes]) / (b[i, axes] - a[i, axes])
            weights = [1 - r[0], r[0]]
            if cells:
                x, y = r
                weights = [(1 - x) * (1 - y), x * (1 - y), x * y, (1 - x) * y]
            state = np.einsum("i,ijk->jk", weights, self.motion[ids[i]])
            arm = pt - weights @ self.xyz[ids[i]]
            state[:3] += np.cross(state[3:].T, arm).T
            values.append(state if full else state[:3])
        return np.array(values)

    def impose(self, grid):
        # At a shared cut vertex the shell trace takes precedence over a bar.
        fixed = {}
        for p in sorted(grid["parts"], key=lambda x: bool(x.get("shell"))):
            ids = sorted(grid["cuts"].get(p["name"], ()))
            if ids:
                fixed.update(zip(ids, self.interpolate(p, grid["points"][ids])))
        return np.array(list(fixed), dtype=int), np.array(list(fixed.values()))

    def loads(self, grid):
        cells, sizes = grid["cells"], grid["sizes"]
        points = grid["points"]
        loads = np.zeros((len(points), 3, 9))
        volume = np.prod(sizes, axis=1)
        weights = grid.get("weights", volume[:, None] / 8)
        if grid.get("joint"):
            grid["gravity"] = np.zeros((len(cells),5))
        for p in grid["parts"]:
            name = p["name"]
            mask = grid["masks"][name]
            if not mask.any():
                continue
            faces = self.shells[name]
            if faces:
                t = faces[0]["t"]
                density = np.array(faces[0]["loads"]) / t
                if any(c["loads"] != faces[0]["loads"] for c in faces):
                    raise ValueError("Carga no uniforme · " + name)
            else:
                bars = self.bars[name]
                if not bars or any(
                    b.get("patches") or b.get("released") or b.get("offset") for b in bars
                ):
                    raise ValueError("Carga o conexión de barra sin transferir · " + name)
                density = np.zeros(5)
                density[0] = sum(
                    (b["weight"] + (b["extra"] if b["axis"] != 2 else 0)) * b["length"] for b in bars
                ) / np.prod(p["size"])
            if grid.get("joint"):
                grid["gravity"][mask] += density
            np.add.at(loads[:, 2, :5], cells[mask], -weights[mask, :, None] * density)
            if p["kind"] in ("IfcWall", "IfcColumn"):
                top = mask & (abs(points[cells[:, -1], 2] - p["hi"][2]) < EPS)
                if top.any():
                    share = sizes[top, 0] * sizes[top, 1] / (4 * p["size"][0] * p["size"][1])
                    ids = cells[top][:, BITS[:, 2] == 1]
                    for axis, case, field, sign in (
                        (0, 7, "wx", 1),
                        (1, 8, "wy", 1),
                        (2, 0, "fixed", -1),
                    ):
                        np.add.at(loads[:, axis, case], ids, sign * p.get(field, 0) * share[:, None])
        # Project equivalent nodal inertia to the enclosing brick by shape
        # functions. Forces and first moments are unchanged by subdivision.
        selected = self.inertia_nodes(grid)
        points_q = self.xyz[selected]
        earthquake = self.quake[selected]
        if grid.get("surfaces"):
            from .frame_transfer import distribute

            keep = distribute(grid, points_q, earthquake, loads)
            points_q, earthquake = points_q[keep], earthquake[keep]
        if len(points_q):
            if "nominal" in grid:
                from .frame_fillet import transform

                uv = list(grid["axes"][:2])
                points_q[:, uv] = transform(points_q[:, uv], grid["arcs"], grid["radius"], inverse=True)
            lookup = {tuple(x.round(8)): i for i, x in enumerate(grid.get("nominal", points))}
            brackets = []
            for k, line in enumerate(grid["lines"]):
                right = np.searchsorted(line, points_q[:, k]).clip(1, len(line) - 1)
                brackets.append((line[right - 1], line[right]))
            lo, hi = np.array(brackets).transpose(1, 2, 0)
            r = np.clip((points_q - lo) / (hi - lo), 0, 1)
            for bit in BITS:
                weight = np.prod(np.where(bit, r, 1 - r), axis=1)
                active = weight > 1e-9
                try:
                    ids = [lookup[tuple(x)] for x in np.where(bit, hi, lo)[active].round(8)]
                except KeyError as exc:
                    raise ValueError("Inercia fuera del volumen. Revisa la intersección.") from exc
                for axis in (0, 1):
                    np.add.at(
                        loads[:, axis, 5 + axis],
                        np.array(ids, dtype=int),
                        weight[active] * earthquake[active, axis],
                    )
        return loads

    def inertia_nodes(self, grid):
        selected = inside(self.xyz, dict(lo=grid["domain"][0], hi=grid["domain"][1])) & self.quake.any(
            axis=1
        )
        # A bounding box can also contain inertia on the neighbouring
        # floor outside the actual wall cut. Only transfer nodes on material.
        on_body = np.zeros(len(selected), dtype=bool)
        for p in grid["parts"]:
            on_body |= inside(self.xyz, p)
        selected &= on_body
        return selected
