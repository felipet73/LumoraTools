"""Local monolithic intersections. Geometry in metres, forces in kN."""

import numpy as np


def extend(parts, host, zone, lo, hi, margin):
    """Keep both jambs and the complete wall end inside every solid cut.

    Only follow a wall which actually bears on this floor, or the host
    wall itself. At a corner column leave a clear length of both beams.
    Place the vertical cuts in clear ligaments outside the connection.
    """
    walls = []
    beams = []
    for p in parts:
        if np.min(np.minimum(hi, p["hi"]) - np.maximum(lo, p["lo"])) <= 1e-8:
            continue
        if p["kind"] == "IfcWall":
            walls.append(p)
        elif p["kind"] == "IfcBeam":
            beams.append(p)
    if not beams:
        raise ValueError("Falta una viga física en el encuentro volumétrico")
    depth = max(p["size"][2] for p in beams)
    if walls:
        from .frame_surface import cutouts

        floor = host["kind"] == "IfcSlab"
        bottom = min(p["lo"][2] for p in beams)
        top = max(p["hi"][2] for p in beams)
        spread = set()
        for wall in walls:
            d = int(wall["size"][1] > wall["size"][0])
            clear = 1.5 * depth + margin * wall["size"][1 - d]
            lo[d] = min(lo[d], wall["lo"][d] - clear)
            hi[d] = max(hi[d], wall["hi"][d] + clear)
            # Include an orthogonal beam stub beyond the outside of the wall.
            spread.add(1-d)
            for hole in cutouts(wall):
                a, b = hole["lo"][2], hole["hi"][2]
                # Keep both ends of the intersected opening. Do not clip
                # the re-entrant corner of a neighbouring opening.
                if not floor and wall is host and a <= zone["bounds"][3] and b >= zone["bounds"][2]:
                    lo[2] = min(lo[2], a - wall["size"][1-d])
                    hi[2] = max(hi[2], b + wall["size"][1-d] / 2)
                if b < bottom:
                    lo[2] = max(lo[2], (bottom + b) / 2)
                if floor and a > top:
                    hi[2] = min(hi[2], (top + a) / 2)
        for d in spread:
            lo[d] -= 1.5 * depth
            hi[d] += 1.5 * depth
    else:
        lo[:2] -= 1.5 * depth
        hi[:2] += 1.5 * depth
    for d, (a, b) in zip(
        (int(host["size"][1] > host["size"][0]), 2) if host["kind"] == "IfcWall" else (0, 1),
        np.reshape(zone["bounds"], (2, 2)),
    ):
        if lo[d] > a + 1e-8 or hi[d] < b - 1e-8:
            raise ValueError("El encuentro no contiene toda la zona de control")
    lo[:] = lo.round(8)
    hi[:] = hi.round(8)


def spacing(host, zone, axes):
    """Grade away from the physical window without dropping material edges."""
    bounds = np.array([host["lo"], host["hi"]], dtype=float)
    bounds[:, list(axes[:2])] = np.array(zone["bounds"]).reshape(2, 2).T
    return bounds.T


def planes(extra, domain, host, axes, zone, step, parts):
    # Keep a material station one thickness past the gauge on all cuts.
    # It prevents the mesh *inside* a support footprint changing as the
    # artificial boundaries move. Never split a small remaining interval.
    from .frame_surface import cutouts

    for d, (a, b) in zip(axes[:2], np.reshape(zone["bounds"], (2, 2))):
        edges = set(extra[d])
        for part in parts:
            for box in (part, *cutouts(part)):
                edges.update((box["lo"][d], box["hi"][d]))
        for x in (a - host["size"][axes[2]], b + host["size"][axes[2]]):
            if domain[0][d] + step < x < domain[1][d] - step:
                if all(abs(y-x) >= 2.25 * step / 12 for y in edges):
                    extra[d].add(round(x, 8))


def describe(grid):
    masks = grid["masks"]
    multiplicity = np.sum(list(masks.values()), axis=0)
    volumes = grid["jac"].sum(axis=1) if "jac" in grid else grid["sizes"].prod(axis=1)
    kinds = {p["kind"] for p in grid["parts"] if masks[p["name"]].any()}
    if not {"IfcBeam", "IfcSlab"} <= kinds or not kinds.intersection(("IfcWall", "IfcColumn")):
        raise ValueError("Falta la unión de losa y viga con muro o columna")
    names = sorted(name for name, mask in masks.items() if mask.any())
    return dict(members=names, overlapM3=float((multiplicity-1) @ volumes),
                unionM3=float(volumes.sum()), sharedCells=int((multiplicity > 1).sum()))


def skin(grid):
    """External triangles only. Shared cells appear once in the overlay."""
    from .frame_hex import BITS

    cells = grid["cells"]
    kinds = ("IfcBeam", "IfcSlab", "IfcWall", "IfcColumn")
    owner = np.full(len(cells), -1, dtype=int)
    for i, kind in enumerate(kinds):
        for p in grid["parts"]:
            if p["kind"] == kind:
                owner[grid["masks"][p["name"]]] = i
    for d in range(3):
        faces = np.vstack([cells[:, BITS[:, d] == side] for side in (0, 1)])
        unique, ids, counts = np.unique(faces, axis=0, return_index=True, return_counts=True)
        for i, kind in enumerate(kinds):
            sel = (counts == 1) & (owner[ids % len(cells)] == i)
            if sel.any():
                quads = unique[sel][:, [0, 1, 3, 0, 3, 2]]
                yield kind, grid["points"][quads.ravel()]
