"""Displacement-driven local solids for pending shell checks. No feedback to global stiffness."""

import numpy as np

from . import frame_refine as ref, frame_hex, frame_patch


def step(m, boundary, zone, margin, divisions, limit):
    mesh = frame_patch.mesh(m, zone, margin, divisions, limit)
    locked, prescribed = boundary.impose(mesh)
    loads = boundary.loads(mesh)
    U, recovery, stats = frame_hex.solve(
        mesh["points"], mesh["cells"], mesh["sizes"], mesh["fc"], loads, locked, prescribed
    )
    w = mesh["axes"][2]
    host = mesh["host"]
    t = host["size"][w]
    boxes, actions = frame_hex.sections(mesh, U, recovery, mesh["axes"], host["center"][w], t)
    factors = ref._factors(m)
    field = ref._fields(actions @ np.array(list(factors.values())).T, t)
    areas = boxes[:, 2] * boxes[:, 3]
    if not np.isclose(areas.sum(), zone["area"], atol=1e-10, rtol=1e-8):
        raise ValueError("Cambió el área de la zona de control")
    if not np.isfinite(field).all():
        raise ValueError("Esfuerzos sólidos no finitos")
    mean = np.einsum("i,ijk->jk", areas / zone["area"], field)
    sample = np.stack([mean, field.min(axis=0), field.max(axis=0)])
    stats.update(
        divisions=divisions,
        nodes=len(U),
        cells=len(mesh["cells"]),
        fixed=len(locked),
        volume=float(np.prod(mesh["sizes"], axis=1).sum()),
        sections=len(boxes),
    )
    return mesh, U, boxes, field, sample, stats


def bands(zone, boxes, field, t):
    """Same physical gauges on all grids. Do not use them to replace raw peaks."""
    cuts = [
        np.linspace(a, b, max(1, int(np.ceil((b - a) / t - 1e-8))) + 1)
        for a, b in np.reshape(zone["bounds"], (2, 2))
    ]
    uv = boxes[:, [0, 0, 1, 1]].copy()
    uv[:, [1, 3]] += boxes[:, 2:]
    gauges = []
    for a, b in zip(cuts[0], cuts[0][1:]):
        for c, d in zip(cuts[1], cuts[1][1:]):
            area = ref._overlap(uv, (a, b, c, d))
            if area.sum() > 1e-10:
                gauges.append(np.einsum("i,ijk->jk", area / area.sum(), field))
    return np.stack(gauges)


def movement(mesh, U, last, V, opts, tol):
    """Compare at all previous nodes, even with non-nested subdivisions."""
    old = last["points"]
    shape = [len(a) for a in mesh["lines"]]
    lookup = np.full(shape, -1, dtype=int)
    lookup[tuple(np.searchsorted(line, mesh["points"][:, i]) for i, line in enumerate(mesh["lines"]))] = (
        np.arange(len(U))
    )
    start = np.array(
        [
            np.searchsorted(line, old[:, i]).clip(1, len(line) - 1) - 1
            for i, line in enumerate(mesh["lines"])
        ]
    ).T
    r = np.array(
        [
            (old[:, i] - line[start[:, i]]) / np.diff(line)[start[:, i]]
            for i, line in enumerate(mesh["lines"])
        ]
    ).T
    interpolated = np.zeros_like(V)
    for bit in frame_hex.BITS:
        ids = lookup[tuple((start + bit).T)]
        weight = np.prod(np.where(bit, r, 1 - r), axis=1)
        if (weight[ids < 0] > 1e-8).any():
            raise ValueError("El sólido cambió de contorno")
        interpolated += U[ids] * weight[:, None, None]
    norm = np.maximum(abs(V), abs(interpolated)).max(axis=(0, 1))
    return float(
        np.max(abs(interpolated - V).max(axis=(0, 1)) / np.maximum(norm, opts["mm"] * 0.001 / tol))
    )


def compare(m, zone, margin, levels, limit, boundary, progress=None):
    opts = m["result"]["refinement"]
    tol = opts["percent"] / 100
    names = list(ref._factors(m))
    history = []
    passes = mean_passes = band_passes = 0
    reason = ""
    marker = None
    previous = V = old = old_gauges = None
    for level in levels:
        if progress:
            progress()
        try:
            grid, U, boxes, field, sample, stats = step(m, boundary, zone, margin, level, limit)
            t = grid["host"]["size"][grid["axes"][2]]
            gauges = bands(zone, boxes, field, t)
            if history:
                if (
                    stats["cells"] <= history[-1]["cells"]
                    or stats["sections"] <= history[-1]["sections"]
                    or abs(stats["volume"] - history[0]["volume"]) > 1e-8 * stats["volume"]
                    or not np.allclose(stats["loads"], history[0]["loads"], atol=1e-7, rtol=1e-8)
                ):
                    raise ValueError("Sin subdivisión efectiva o cambio de cargas y volumen")
                delta = movement(grid, U, previous, V, opts, tol)
                control = ref._difference(old, sample, names, tol, opts)
                mean = ref._difference(old[:1], sample[:1], names, tol, opts)
                gauge = max(
                    (
                        ref._difference(a[None], b[None], names, tol, opts)
                        for a, b in zip(old_gauges, gauges, strict=True)
                    ),
                    key=lambda e: e["error"],
                )
                stats.update(translation=delta, control=control, mean=mean, gauge=gauge)
                mean_passes = mean_passes + 1 if max(delta, mean["error"]) <= tol else 0
                band_passes = band_passes + 1 if max(delta, gauge["error"]) <= tol else 0
                passes = (
                    passes + 1
                    if max(delta, mean["error"], gauge["error"], control["error"]) <= tol
                    else 0
                )
                marker = None
                if control["metric"] != "Media":
                    values = field[:, ref.FIELDS.index(control["field"]), names.index(control["case"])]
                    j = values.argmax() if control["metric"] == "Máximo" else values.argmin()
                    marker = boxes[j].tolist()
        except (ValueError, np.linalg.LinAlgError, MemoryError, FloatingPointError) as exc:
            reason = str(exc) or "Memoria insuficiente para el sólido"
            break
        previous, V, old, old_gauges = grid, U, sample, gauges
        history.append(stats)
    return dict(
        history=history,
        passes=0 if reason else passes,
        meanPasses=mean_passes,
        bandPasses=band_passes,
        reason=reason,
        marker=marker,
    )


def verify(m, settings, progress):
    """Attach diagnostics before the host design gate. Only called on a new result."""
    margin, end = settings["margin"], settings["divisions"]
    if not 1 <= margin <= 3 or not isinstance(end, int) or not 4 <= end <= 8:
        raise ValueError("Revisa el margen y las divisiones del sólido")
    study = m["result"]["refinement"]
    targets = [z for z in study["zones"] if z.pop("checkSolid", False)]
    boundary = frame_patch.Boundary(m)
    levels = range(2, end + 1)
    limit = min(study["limit"], 32000)
    counter = 0

    def advance():
        nonlocal counter
        counter += 1
        if progress:
            progress(study["limit"] * (1 + counter / (len(targets) * len(levels))))

    blocked = set()
    for z in targets:
        detail = compare(m, z, margin, levels, limit, boundary, advance)
        z["solid"] = detail
        if detail["passes"] < 2:
            blocked.add(z["name"])
    study["stable"] = sorted(set(study["stable"]) - blocked)
    pending = sum(z["solid"]["passes"] < 2 for z in targets)
    study["solid"] = dict(
        margin=margin,
        divisions=end,
        limit=limit,
        count=len(targets),
        pending=pending,
        means=sum(z["solid"]["meanPasses"] >= 2 for z in targets),
        bands=sum(z["solid"]["bandPasses"] >= 2 for z in targets),
    )
    if pending:
        m["warnings"].append(
            f"Sólidos · {pending} de {len(targets)} pendientes. Revisar extremos y cortes antes del armado."
        )


def outline(m, zone, settings):
    """Boundary wireframe of the last solved brick grid and peak section prism."""
    local = zone["solid"]
    if not local["history"]:
        return [], []
    last = local["history"][-1]
    grid = frame_patch.mesh(m, zone, settings["margin"], last["divisions"], settings["limit"])
    # Opposite faces have the same ordering for all axis-aligned bricks.
    cells = grid["cells"]
    rim = set()
    for d in range(3):
        faces = np.vstack([cells[:, frame_hex.BITS[:, d] == side] for side in range(2)])
        unique, counts = np.unique(faces, axis=0, return_counts=True)
        for a, b, c, e in unique[counts == 1]:
            rim.update(((a, b), (a, c), (b, e), (c, e)))
    frame = [grid["points"][i] for edge in sorted(rim) for i in edge]
    marker = []
    if local["marker"]:
        x, y, dx, dy = local["marker"]
        u, v, w = grid["axes"]
        corners = np.empty((8, 3))
        corners[:, u] = x + dx * frame_hex.BITS[:, u]
        corners[:, v] = y + dy * frame_hex.BITS[:, v]
        corners[:, w] = grid["host"]["lo"][w] + grid["host"]["size"][w] * frame_hex.BITS[:, w]
        marker = [corners[i] for a in range(8) for d in (1, 2, 4) if not a & d for i in (a, a + d)]
    return frame, marker
