"""Search the drilling envelope without moving reinforcement (mm).
Strategies select a search ceiling, never a project tolerance or resistance.
"""

import numpy as np

GOALS = {"FIT": 5, "BALANCE": 6, "WIDE": 8}
DEFAULTS = {"LIGHT": "FIT", "BALANCED": "BALANCE", "RESERVE": "WIDE"}
DIAMETERS = np.array([0, 24, 26, 28, 30, 32, 34, 36, 40, 45, 50, 52, 54, 56, 60])


def field(bars, center, host, h, radius, section):
    from .metal_pile_tension import channels

    half = np.array(host["plate"]) / 2
    # Bounded grid even on atypically large plates. Reject any position
    # without edge, nut, fillet, column or full-depth cage clearance.
    x, y = np.floor(half - 36).astype(int)
    if min(x, y) < 1:
        raise ValueError("Placa insuficiente para perforaciones.")
    step = max(2, int(np.ceil(max(x, y) / 750)))
    pts = np.mgrid[-x : x + 1 : step, -y : y + 1 : step].reshape(2, -1).T
    pts = pts[np.linalg.norm(pts, axis=1) >= radius + 51]
    if not len(pts):
        raise ValueError("Sin pasos alrededor de la camisa.")
    edge = np.minimum.reduce(
        [
            (half - abs(pts)).min(1) - 12,
            np.linalg.norm(pts, axis=1) - radius - 27,
            np.linalg.norm(np.maximum(abs(pts) - np.array(section) / 2, 0), axis=1) - 15,
        ]
    )
    # Finite lower bound outside the broad phase, even with no nearby bars.
    free = np.minimum(channels(bars, center, pts, h), 85.0)
    valid = (free >= 17) & (edge >= 24)
    return pts[valid], free[valid], edge[valid]


def pattern(grid, goal, minimum):
    pts, free, edge = grid
    usable = np.minimum(2 * (free - 3 - goal), edge)
    size = DIAMETERS[np.maximum(0, np.searchsorted(DIAMETERS, usable, side="right") - 1)]
    order = np.lexsort((np.linalg.norm(pts, axis=1), -usable, -size))
    remaining = order[size[order] > 0]
    keep = []
    while len(remaining) and len(keep) < 48:
        i = remaining[0]
        keep.append(i)
        # At least three diameters and 30 mm BETWEEN nut envelopes.
        pitch = np.maximum(np.maximum(minimum, 3 * size[i]), size[i] + size[remaining] + 30)
        remaining = remaining[np.linalg.norm(pts[remaining] - pts[i], axis=1) >= pitch]
    w = pts[keep]
    if len(w) < 4 or np.linalg.matrix_rank(w - w.mean(0)) < 2:
        return None
    d = size[keep].astype(float)
    return w, d, free[keep] - d / 2 - 3


def choose(grid, strategy, required, evaluate):
    """Compare statically recalculated drillings. Never relax the recorded
    project constraint when assessing a closest, noncompliant trial."""
    goal = max(GOALS[strategy], required)
    tried = []
    candidates = []
    for target in sorted({goal, required, *(k for k in (8, 7, 6, 5, 4, 3) if k < goal)}, reverse=True):
        for minimum in (126, 88):
            candidate = pattern(grid, target, minimum)
            if candidate is None:
                continue
            w, d, gaps = candidate
            try:
                dc = evaluate(w, d)
            except (ValueError, np.linalg.LinAlgError):
                continue
            if not np.isfinite(dc):
                continue
            tried.append(
                dict(targetMM=target, pitchMM=minimum, count=len(d), gapMM=float(gaps.min()), dc=float(dc))
            )
            candidates.append((max(0, dc - 1), -target, len(d), dc, candidate))
            if dc <= 1:
                return candidate, tried
    if not candidates:
        raise ValueError("Sin distribución estable para los tirantes.")
    return min(candidates, key=lambda c: c[:4])[-1], tried


def sleeve_space(bars, center, h, reach, radius, outer):
    """Conservative swept chords clipped to each axial reservation.
    A chord can cross an annulus even if both ends are outside.
    """
    gap = np.inf
    for bar in bars:
        pts = np.array(bar["points"], float)
        pad = bar["db"] / 2 + bar.get("pad", 0)
        if pts[:, 2].min() > -h + pad or pts[:, 2].max() < -h - reach - pad:
            continue
        for start, end in zip(pts[:-1], pts[1:]):
            lo, hi = (start, end) if start[2] <= end[2] else (end, start)
            # All rib elevations treated as occupied for screening.
            for bottom, top, ro in ((-h - reach, -h, radius + 20), (-h - 195, -h - 30, outer)):
                if lo[2] > top + pad or hi[2] < bottom - pad:
                    continue
                v = hi - lo
                a = lo[:2] - center
                b = hi[:2] - center
                if v[2] > 0:
                    if lo[2] < bottom - pad:
                        a = a + v[:2] * ((bottom - pad - lo[2]) / v[2])
                    if hi[2] > top + pad:
                        b = b - v[:2] * ((hi[2] - top - pad) / v[2])
                dx = b - a
                nearest = np.linalg.norm(a + dx * np.clip(-(a @ dx) / max(1e-9, dx @ dx), 0, 1))
                inside = radius - 45 - max(np.linalg.norm(a), np.linalg.norm(b))
                reserve = max(inside, nearest - ro) - pad
                if reserve < 0:
                    raise ValueError("Camisa o corona en conflicto con " + bar["id"])
                gap = min(gap, reserve)
    return float(gap) if np.isfinite(gap) else None
