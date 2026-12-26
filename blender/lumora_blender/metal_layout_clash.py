"""Clearances between finite, swept bars and hard reservations in mm."""

from collections import defaultdict
from itertools import product
import numpy as np
from . import metal_layout_breakout as breakout
from .metal_cap_ties import too_close

# The 27 mm floor assumes 20 mm nominal aggregate. The vertical cage has a
# separate 40 mm / 1.5 db floor. Orthogonal tied bars may touch, not overlap.


def obstacles(r):
    anchors, pockets = [], []
    g = r["layout"]
    H, d = g["depth"], g["diameter"]
    for name, support in g["supports"].items():
        x, y = r["ref"][name]["xy"]
        for j, (a, b) in enumerate(support["anchors"]):
            tag = f"{name} · perno {j + 1}"
            base = H - breakout.depth(g)
            # Nominal forged head. Reserve one additional diameter below the embedment.
            anchors.append(dict(id=tag, kind="BOLT", db=d, points=[[x + a, y + b, base], [x + a, y + b, H]]))
            anchors.append(
                dict(
                    id=tag,
                    kind="BOLT",
                    db=breakout.head(g),
                    points=[[x + a, y + b, base - d], [x + a, y + b, base]],
                )
            )
        for j, (a, b, w, l, h) in enumerate(support["keys"]):
            center = np.array([x + a, y + b, H - h / 2])
            half = np.array([w / 2 + 25, l / 2 + 25, h / 2])
            pockets.append((f"{name} · cajeado {j + 1}", center - half, center + half))
    return anchors, pockets


def box_distance(a, b, lo, hi):
    """Exact finite chord/AABB distance. Squared distance is quadratic
    between consecutive crossings of the six face planes."""
    v = b - a
    planes = [np.divide(side - a, v, out=np.zeros_like(a), where=abs(v) > 1e-12) for side in (lo, hi)]
    t = np.sort(np.clip(np.column_stack((np.zeros(len(a)), *planes, np.ones(len(a)))), 0, 1), axis=1)
    left, right = t[:, :-1], t[:, 1:]
    mid = a[:, None] + ((left + right) / 2)[:, :, None] * v[:, None]
    active = (mid < lo) | (mid > hi)
    gradient = v[:, None] * active
    den = (gradient**2).sum(2)
    num = ((np.where(mid < lo, lo, hi) - a[:, None]) * gradient).sum(2)
    nearest = np.clip(np.divide(num, den, out=np.zeros_like(num), where=den > 0), left, right)
    pt = a[:, None] + nearest[:, :, None] * v[:, None]
    return np.linalg.norm(pt - np.clip(pt, lo, hi), axis=2).min(1)


def candidates(a, b, reach):
    """Uniform cells for long bars. Candidate pairs are filtered in bounded batches."""
    grid = defaultdict(list)
    batch = []
    for i, (x, y, pad) in enumerate(zip(a, b, reach)):
        lo = np.floor((np.minimum(x, y) - pad) / 300).astype(int)
        hi = np.floor((np.maximum(x, y) + pad) / 300).astype(int)
        cells = product(*(range(low, high + 1) for low, high in zip(lo, hi)))
        neighbours = set()
        for cell in cells:
            block = grid[cell]
            neighbours.update(block)
            block.append(i)
        batch.extend((j, i) for j in neighbours)
        if len(batch) > 40000:
            yield np.asarray(batch).T
            batch = []
    if batch:
        yield np.asarray(batch).T


def audit(bars, anchors, pockets):
    """One finding per physical pair, penetrations take priority over clearances."""
    if not bars:
        return []
    all_rows = bars + anchors
    lines = [np.array(row["points"], float) for row in all_rows]
    a = np.vstack([p[:-1] for p in lines])
    b = np.vstack([p[1:] for p in lines])
    owners = np.repeat(np.arange(len(lines)), [len(p) - 1 for p in lines])
    radius = np.array([r["db"] / 2 for r in all_rows])[owners]
    # Conservatively enlarge the chord envelope by the maximum arc sagitta.
    pad = np.array([r.get("pad", 0) for r in all_rows])[owners]
    size = radius + pad
    vertical = (abs(a[:, :2] - b[:, :2]) < 1e-6).all(1)
    kinds = np.array([r["kind"] for r in all_rows])[owners]
    hard = owners >= len(bars)
    low, high = np.minimum(a, b), np.maximum(a, b)
    circle = np.zeros((len(lines), 3))
    for idx, row in enumerate(bars):
        if "ringCenter" in row:
            xy, rad = row["ringCenter"], row["radius"]
            pts = lines[idx]
            if (
                rad <= 0
                or np.ptp(pts[:, 2]) > 1e-6
                or not np.allclose(np.linalg.norm(pts[:, :2] - xy, axis=1), rad, atol=1e-6, rtol=0)
            ):
                raise ValueError("Geometría de cerco circular inconsistente.")
            circle[idx] = [*xy, rad]
    circular = circle[owners, 2] > 0
    hit = {}
    for name, lo, hi in pockets:
        # Include 25 mm construction clearance around the reserved opening.
        edge = (size + 25)[:, None]
        ids = np.flatnonzero((~hard) & (high + edge >= lo).all(1) & (low - edge <= hi).all(1))
        if not len(ids):
            continue
        mask = box_distance(a[ids], b[ids], lo, hi) < edge[ids, 0] - 1e-4
        for owner in np.unique(owners[ids[mask]]):
            hit[(bars[owner]["id"], name)] = "Cajeado"
    for i, j in candidates(a, b, size + 35):
        select = (owners[i] != owners[j]) & ~hard[i]
        select &= (np.maximum(low[i] - high[j], low[j] - high[i]) < (size[i] + size[j] + 65)[:, None]).all(1)
        i, j = i[select], j[select]
        if not len(i):
            continue
        physical = size[i] + size[j]
        clear = np.maximum(27, 2 * np.maximum(radius[i], radius[j]))
        # All straight vertical runs require clear space, including U legs.
        parallel = vertical[i] & vertical[j]
        mesh = (kinds[i] == kinds[j]) & np.isin(kinds[i], ["MX", "MY", "LINK", "COLLAR", "TIE_X", "TIE_Y"])
        gap = np.where(parallel, np.maximum(40, 1.5 * clear), np.where(mesh, clear, 0))
        gap = np.where(hard[j], 25, gap)
        crossing = too_close(a[i], b[i], a[j], b[j], physical)
        close = too_close(a[i], b[i], a[j], b[j], physical + gap)
        # A tangent longitudinal touches a circular hoop. The inner chord
        # and its sagitta would incorrectly count both as penetration.
        # Evaluate the exact distance to the full ring and finite vertical.
        for u, v in ((i, j), (j, i)):
            mask = circular[u] & vertical[v]
            if not mask.any():
                continue
            link, bar = u[mask], v[mask]
            geometry = circle[owners[link]]
            dr = np.linalg.norm(a[bar, :2] - geometry[:, :2], axis=1) - geometry[:, 2]
            z = a[link, 2]
            dist = np.hypot(dr, z - np.clip(z, low[bar, 2], high[bar, 2]))
            need = radius[link] + radius[bar] + pad[bar]
            crossing[mask] = dist < need - 1e-6
            close[mask] = dist < need + gap[mask] - 1e-6
        for k in np.flatnonzero(close):
            u, v = owners[i[k]], owners[j[k]]
            pair = (all_rows[u]["id"], all_rows[v]["id"])
            if crossing[k]:
                hit[pair] = "Cruce"
            else:
                hit.setdefault(pair, "Separación")
    return [dict(a=a, b=b, reason=h) for (a, b), h in sorted(hit.items())]
