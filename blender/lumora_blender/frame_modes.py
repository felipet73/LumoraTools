"""Pair in-plane shapes using the common seismic mass, without assuming mode order."""

import numpy as np


def _unit(modes, root):
    weighted = np.asarray(modes["shapes"]) * root
    norms = np.linalg.norm(weighted, axis=1)
    if not np.isfinite(norms).all() or np.min(norms) <= 0:
        raise ValueError("Forma modal inválida")
    return weighted / norms[:, None]


def _close(a, b):
    return abs(a - b) <= 0.005 * max(a, b)


def _assignment(cost):
    """Minimum-cost perfect matching by shortest augmenting paths, O(n³)."""
    n = len(cost)
    u, v = np.zeros(n + 1), np.zeros(n + 1)
    partner = np.zeros(n + 1, dtype=int)
    previous = np.zeros_like(partner)
    for row in range(1, n + 1):
        partner[0] = row
        slack = np.full(n + 1, np.inf)
        used = np.zeros(n + 1, dtype=bool)
        col = 0
        while partner[col]:
            used[col] = True
            i = partner[col]
            free = np.flatnonzero(~used)
            delta = cost[i - 1, free - 1] - u[i] - v[free]
            better = delta < slack[free]
            slack[free[better]] = delta[better]
            previous[free[better]] = col
            col = free[np.argmin(slack[free])]
            step = slack[col]
            u[partner[used]] += step
            v[used] -= step
            slack[free] -= step
        while col:
            parent = previous[col]
            partner[col] = partner[parent]
            col = parent
    return np.argsort(partner[1:]).tolist()


def assign(base, other, root, minimum):
    """Maximise total MAC independently of sign and scale. Break ties by period."""
    a, b = _unit(base, root), _unit(other, root)
    dots = np.clip(a @ b.T, -1.0, 1.0)
    mac = dots**2
    ta, tb = base["periods"], other["periods"]
    size = max(len(a), len(b))
    cost = np.zeros((size, size))
    distance = abs(np.subtract.outer(ta, tb))
    cost[:len(a), :len(b)] = -mac + 1e-12 * distance / max(1.0, distance.max())
    order = _assignment(cost)
    matched = []
    for i, j in enumerate(order):
        item = dict(index=j + 1 if j < len(b) else None, mac=None, sign=1, state="Pendiente")
        matched.append(item)
        if i >= len(a) or j >= len(b):
            continue
        value = float(mac[i, j])
        item.update(mac=value, sign=1 if dots[i, j] >= 0 else -1,
                    state="Dentro" if value >= minimum else "Revisar")
        # In a repeated eigenspace vectors can rotate arbitrarily. Report the
        # smallest squared principal cosine instead of approving individual modes.
        left = [k for k, t in enumerate(ta) if _close(ta[i], t)]
        right = [k for k, t in enumerate(tb) if _close(tb[j], t)]
        if max(len(left), len(right)) > 1:
            item["state"] = "Grupo por revisar"
            if {order[k] for k in left} == set(right) and len(left) == len(right):
                singular = np.linalg.svd(dots[np.ix_(left, right)], compute_uv=False)
                item["subspace"] = min(1.0, float(min(singular)**2))
    return matched


def review(modal, reports, minimum):
    if not modal or not modal.get("shapes"):
        return []
    root = np.sqrt(modal["spec"]["masses"])
    out = []
    for report in reports:
        if report.get("shapes"):
            out.append(assign(modal, report, root, minimum))
        else:
            out.append([dict(index=None, mac=None, state="Pendiente", sign=1) for _ in modal["periods"]])
    return out


def table(study):
    for source, matches in zip(study["sources"][1:], study.get("matches", [])):
        for i, item in enumerate(matches, 1):
            yield source, i, item
