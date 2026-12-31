"""Transient 3D review of concurrent signed results, independent of BIM object names."""

from math import cos, pi, sin

from . import frame_benchmark as bench
from .frame_geometry import world


def combinations(study):
    return study["design"] + ([study["service"]] if study.get("service") else [])


def critical(study):
    """Return indices into the explicit case and pair lists, never a mixed envelope."""
    candidates = (
        (ci, pi, pair)
        for ci, combo in enumerate(combinations(study))
        for pi, pair in enumerate(combo["stats"])
        if pair["outside"]
    )
    return max(candidates, key=lambda item: item[2]["score"], default=None)


def compare(model, study, case, pair, kind="all"):
    combo = next((c for c in combinations(study) if c["case"] == case), None)
    if (
        not combo
        or kind not in ("all", *bench.KINDS)
        or not isinstance(pair, list)
        or not all(type(i) is int for i in pair)
        or not any(s["pair"] == pair for s in combo["stats"])
    ):
        raise ValueError("Selecciona una combinación, un par de motores y un resultado disponible.")
    a, b = pair
    # Work with only the requested pair, preserving the original engine indices for the UI.
    points = set()
    rows = bench.combination_matrix(model, study, {case: combo["factors"]})
    selected = ((*r[:-1], [r[-1][a], r[-1][b]]) for r in rows if kind in ("all", r[1]))
    stats = bench._stats(
        dict(sources=[study["sources"][a], study["sources"][b]], limits=study["limits"]),
        selected,
        lambda group, key, station: points.add((group, key, station)),
    )[0, 1]
    stats.update(case=case, pair=pair, kind=kind, locations=len(points))
    return stats, points


def geometry(model, points, scale):
    """Batch each marker style. Apply offsets in the calculation frame before rotation."""
    model = bench.reference(model)
    nodes = model["nodes"]
    lookup = {node["id"]: node for node in nodes}
    bars = {bar["id"]: bar for bar in model["bars"]}
    cells = {cell["id"]: cell for cell in model.get("shells", [])}
    faces = {
        block["id"] + "-" + str(i + 1): nodes[i]
        for block in model["result"].get("interfaces", [])
        for i in block["nodes"]
    }

    def view(xyz):
        return tuple(v / scale for v in world(model, xyz))

    radius = min(0.4, max(0.14, min((bar["length"] for bar in model["bars"]), default=3.0) * 0.095)) / scale
    rings, crosses, lines, stations, surfaces, edges, interfaces = [], [], [], [], [], [], []
    marked = set()
    locations = {}
    for kind, key, x in sorted(points):
        if kind == "section":
            bar = bars[key]
            offset = bar.get("offset", (0, 0, 0))
            a, b = (view([u + d for u, d in zip(nodes[bar[end]]["xyz"], offset)]) for end in ("i", "j"))
            center = tuple(u + (v - u) * x for u, v in zip(a, b))
            if key not in marked:
                lines.extend((a, b))
                marked.add(key)
            stations.append(center)
        elif kind == "shell":
            corners = [view(nodes[i]["xyz"]) for i in cells[key]["nodes"]]
            center = tuple(sum(axis) / len(axis) for axis in zip(*corners))
            for i, corner in enumerate(corners):
                edges.extend((corner, corners[(i + 1) % len(corners)]))
            for i in range(1, len(corners) - 1):
                surfaces.extend((corners[0], corners[i], corners[i + 1]))
        else:
            center = view((lookup if kind in ("reaction", "displacement") else faces)[key]["xyz"])
            if kind == "reaction":
                for axis in (1, 2):
                    for step in range(24):
                        for angle in (step * pi / 12, (step + 1) * pi / 12):
                            p = list(center)
                            p[0] += cos(angle) * radius * 1.6
                            p[axis] += sin(angle) * radius * 1.6
                            rings.append(tuple(p))
            elif kind == "displacement":
                for axis in range(3):
                    for sign in (-1, 1):
                        p = list(center)
                        p[axis] += sign * radius * 1.4
                        crosses.append(tuple(p))
            else:
                interfaces.append(center)
        locations[kind, key, x] = center
    red, pink, orange = (1, 0.025, 0.045, 1), (1, 0.04, 0.86, 1), (1, 0.39, 0.01, 1)
    groups = [
        ("TRIS", surfaces, (*orange[:3], 0.44)),
        ("LINES", edges, orange),
        ("LINES", lines, orange),
        ("POINTS", stations, orange),
        ("POINTS", interfaces, orange),
        ("LINES", rings, red),
        ("LINES", crosses, pink),
    ]
    return [g for g in groups if g[1]], locations
