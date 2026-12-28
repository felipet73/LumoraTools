"""Nested rectangular refinement by face adjacency, with no hanging nodes."""

from collections import defaultdict, deque

import numpy as np


class Partitions(dict):
    """Physical rectangles by host, reconstructed from the last solved mesh."""


def split(model, zones, tol):
    from .frame_refine import _hosts, _boxes, _overlap

    # A bisection intersects two opposite edges. Only neighbours actually
    # sharing one of those edges need the same cut, including perpendicular
    # wall/floor joints. Voids and free edges terminate a propagation path.
    edges = defaultdict(list)
    pairs = []
    cells = model["shells"]
    marked = deque()
    lengths = np.array([(c["dx"], c["dy"]) for c in cells])
    for i, c in enumerate(cells):
        a, b, d, e = c["nodes"]
        keys = (((a, b), (e, d)), ((a, e), (b, d)))
        for axis, path in enumerate(keys):
            for edge in path:
                edges[edge].append((i, axis))
        pairs.append(keys)

    hosts = _hosts(model)
    for name, items in hosts.items():
        boxes = _boxes(model, items)
        for z in zones:
            if z["name"] != name:
                continue
            # Bisect the strip contributing most to the area-weighted
            # squared element size in this fixed physical region. This
            # prioritises coarse material, not tiny slivers crossing an edge.
            candidates = defaultdict(float)
            footprint = _overlap(boxes, z["bounds"])
            inside = np.flatnonzero(footprint > 1e-12)
            for j in inside:
                idx = items[j][0] - 1
                axis = int(lengths[idx, 1] > lengths[idx, 0])
                line = boxes[j, axis * 2]
                candidates[axis, line] += footprint[j] * lengths[idx, axis] ** 2
            axis, line = max(candidates, key=candidates.get)
            for j in inside:
                if boxes[j, axis * 2] == line:
                    marked.append((items[j][0] - 1, axis))
    split_axes = np.zeros_like(lengths, dtype=bool)
    while marked:
        i, axis = marked.popleft()
        if split_axes[i, axis]:
            continue
        if lengths[i, axis] / 2 <= tol + 1e-8:
            raise ValueError("Se alcanzó la tolerancia geométrica en " + cells[i]["name"])
        split_axes[i, axis] = True
        for edge in pairs[i][axis]:
            marked.extend(edges[edge])
        if lengths[i, 1 - axis] > 4 * lengths[i, axis]:
            marked.append((i, 1 - axis))

    result = Partitions()
    for name, items in hosts.items():
        result[name] = []
        for (j, _), (a, b, c, d) in zip(items, _boxes(model, items), strict=True):
            x, y = split_axes[j - 1]
            xs = [a, round((a + b) / 2, 8), b] if x else [a, b]
            ys = [c, round((c + d) / 2, 8), d] if y else [c, d]
            result[name].extend(
                (float(left), float(right), float(low), float(top))
                for low, top in zip(ys, ys[1:])
                for left, right in zip(xs, xs[1:])
            )
    return result
