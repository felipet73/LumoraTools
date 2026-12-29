"""Residual-driven Q9 cuts and nested vehicle stations. Indices start at zero."""

import numpy as np
from . import road_local as mesh


def errors(before, after, span):
    n = len(after["gauss"])
    size = len(after["rows"]) // n
    values = {}
    for j, (m, tol, *_) in enumerate(after["gauss"]):
        if span and span != j + 1:
            continue
        start = j * size
        a, b = (
            np.array(step["rows"][start : start + size])[:, [6, 14, 9, 12, 13, 15]]
            for step in (before, after)
        )
        a[:, 2:] **= m
        b[:, 2:] **= m
        den = np.maximum(1e-6, np.maximum(a, b).max(axis=0))
        for i, v in enumerate((abs(a - b) / den).max(axis=1)):
            if v > tol:
                values[start + i] = float(v)
    return values


def refine(cells, xs, ys, cuts, residual, budget, visited):
    """Give independent cuts a turn before a second panel on the same cut."""
    candidates = []
    for i, error in residual.items():
        l, r, y = cuts["rows"][i][:3]
        w = cuts["width"]
        for c in cells:
            x, j, d = c
            if d < 2:
                continue
            dx = min(r, mesh.coord(xs, x + d)) - max(l, mesh.coord(xs, x))
            dy = min(y + w / 2, mesh.coord(ys, j + d)) - max(y - w / 2, mesh.coord(ys, j))
            if min(dx, dy) > 1e-10:
                score = error * dx * dy / ((r - l) * w)
                candidates.append((i in visited, -int(score * 1e9 + 0.5), i, c))
    selected = set()
    selected_cuts = set()
    for _, _, i, c in sorted(candidates):
        if len(selected) >= budget:
            break
        if i not in selected_cuts and c not in selected:
            selected.add(c)
            selected_cuts.add(i)
    return (mesh.split(cells, selected) if selected else None), sorted(selected_cuts)


def extremes(values, h, width, samples, opened, factors):
    """Locate the reference axle for each signed peak and moving-load range."""
    result = []
    for v in values:
        sigma = (v[3] + 6 * v[0] / h) / (1000 * width * h)
        indices = []
        for k, row in enumerate((v[2], v[6], sigma, v[4], v[5])):
            n = (len(row) - 4) // (6 if opened else 3)
            service = row[4 : 4 + 3 * n].reshape(3, n)
            live = row[1:4, None]
            ranges = service - live if opened else service
            fields = [ranges]
            if k < 2:
                design = (
                    row[4 + 3 * n :]
                    if opened
                    else factors["deadFactor"] * row[0] + factors["liveFactor"] * (service + live)
                )
                fields.append(design)
            for field in fields:
                # Rounded ranking only, never round a reported force.
                rank = np.floor(field.ravel() * 1e7 + 0.5)
                for sign in (1, -1):
                    i = int(np.argmax(sign * rank))
                    if sign * rank[i] > 0:
                        indices.append(i % samples)
        result.append(indices)
    return result


def insert(lines, peaks, hot, span, continuous, extra):
    """Bisect intervals bracketing critical axle positions. Preserve all prior cases."""
    n = len(lines)
    per = len(peaks) // n
    m = len(lines[0]) - 1
    scores = [0] * (m * n + (1 if continuous else n))
    for i, points in enumerate(peaks):
        j = i // per
        weight = 1 + (3 if not span or j + 1 == span else 0) + (8 if i in hot else 0)
        for k in points:
            scores[(0 if continuous else j * (m + 1)) + k] += weight
    result = []
    for j, line in enumerate(lines):
        off = j * (m + (0 if continuous else 1))

        def priority(i):
            length = line[i + 1] - line[i]
            merit = length * (1 + scores[off + i] + scores[off + i + 1])
            return (-int(merit * 1e8 + 0.5), i)

        selected = sorted(range(m), key=priority)[:extra]
        result.append(sorted(line + [(line[i] + line[i + 1]) / 2 for i in selected]))
    return result


# The original, reproducible Q9 sequence remains capped at 1800. Only embedded
# patches can use the extra budget. Six halvings exhaust the integer lattice.
PATCH_LIMIT = 3200
PATCH_STEPS = 6


def patch(cells, xs, ys, cuts, seeds):
    """Nested physical gauges coupled to the parent by the Q9 edge constraints.

    Resolve the full web width through 1/16 of the parent panel. Localize
    deeper levels on the support end of an end cut or the centre of an
    interior cut. Split overlapping leaves just once, even for several seeds.
    """
    chosen = set()
    active = []
    width = cuts["width"]
    for index in sorted(seeds):
        left, right, center = cuts["rows"][index][:3]
        length = right - left
        found = False
        for cell in cells:
            i, j, d = cell
            if d < 2:
                continue
            x, z = coord_pair(xs, i, d)
            y, t = coord_pair(ys, j, d)
            if min(z, right) - max(x, left) <= 1e-10 or min(t, center + width/2) - max(y, center - width/2) <= 1e-10:
                continue
            if d < mesh.UNIT // 8:
                # Classify by projected centroid, using symmetric transverse bands.
                u = ((x + z) / 2 - left) / length
                along = u if index % 5 == 0 else (1 - u if index % 5 == 4 else abs(2 * u - 1))
                across = abs(y + t - 2 * center) / width
                if max(along, across) >= d * 8 / mesh.UNIT - 1e-10:
                    continue
            chosen.add(cell)
            found = True
        if found:
            active.append(index)
    return (mesh.split(cells, chosen) if chosen else None), active


def coord_pair(axis, start, size):
    return mesh.coord(axis, start), mesh.coord(axis, start + size)
