"""Pair in-plane shapes using the common seismic mass, without assuming mode order."""

from itertools import permutations

import numpy as np


def _unit(modes, root):
    weighted = np.asarray(modes["shapes"]) * root
    norms = np.linalg.norm(weighted, axis=1)
    if not np.isfinite(norms).all() or np.min(norms) <= 0:
        raise ValueError("Forma modal inválida")
    return weighted / norms[:, None]


def _close(a, b):
    return abs(a - b) <= 0.005 * max(a, b)


def assign(base, other, root, minimum):
    """Maximise total MAC for up to six modes. Penalise neither sign nor scale."""
    a, b = _unit(base, root), _unit(other, root)
    dots = np.clip(a @ b.T, -1.0, 1.0)
    mac = dots**2
    ta, tb = base["periods"], other["periods"]
    size = max(len(a), len(b))
    def score(order):
        pairs = [(i, j) for i, j in enumerate(order[:len(a)]) if j < len(b)]
        return sum(mac[i, j] for i, j in pairs), -sum(abs(ta[i] - tb[j]) for i, j in pairs)
    order = max(permutations(range(size)), key=score)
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
