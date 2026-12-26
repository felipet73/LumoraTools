"""Redistribute an equilibrated STM in its self-stress subspace, in kN.

The target footprints and number of bars are search preferences. Only
metal_pile_stm.audit checks the resulting field and deducts the steel that
would actually be installed. No change to loads, soil or resistance factors.
"""

from math import pi
import numpy as np

BAR = 32
STEPS = 240


def allocate(request, groups, budget):
    """Fit integer tension targets by marginal squared error per pile."""
    counts = np.floor(request)
    for mask in groups:
        if not len(mask):
            continue
        # Water filling, bounded even for an infeasible very large demand.
        x = request[mask]
        if counts[mask].sum() > budget:
            lo, hi = 0.0, float(x.max())
            for _ in range(52):
                mid = (lo + hi) / 2
                if np.maximum(x - mid, 0).sum() > budget:
                    lo = mid
                else:
                    hi = mid
            counts[mask] = np.floor(np.maximum(x - hi, 0))
        while counts[mask].sum() < budget:
            j = mask[np.argmax(request[mask] - counts[mask])]
            if counts[j] >= request[j]:
                break
            counts[j] += 1
    return counts


def redistribute(A, forces, axis, u, v, n, options):
    """Projected accelerated gradient. Every iterate must preserve equilibrium.
    Reduce excess projected bearing force, incident force and tensile peaks.
    Refit discrete bar targets from all simultaneous cases, then hold fixed.
    """
    area, fc, fy, budget = options
    if len(u) > 1200 or forces.size > 400000:
        raise ValueError("Se superó el límite de la búsqueda nodal. Divide el estudio.")
    piles = np.arange(n, A.shape[0] // 3)
    cross = (u < n) & (v >= n)
    mask = v[:, None] == piles
    incident = mask | (u[:, None] == piles)
    groups = [np.flatnonzero(m) for m in mask[cross].T]
    bearing = (mask * cross[:, None]) / np.maximum(1.0e-8, abs(axis[:, 2, None]))
    # 12% reserve is a design objective, not a code allowance.
    limits = 0.88 * 0.75 * 0.85 * fc * area / 1000 * np.array([0.4, 0.6])
    cap = 0.75 * fy * pi * BAR**2 / 4000
    projector = np.linalg.pinv(A, rcond=1.0e-10) @ A
    step = 1 / (np.linalg.norm(bearing, 2) ** 2 + np.linalg.norm(incident, 2) ** 2 + 30)
    current = trial = forces
    target = 0.0
    for i in range(STEPS):
        if i % 20 == 19 and i < 110:
            request = np.maximum(trial[:, cross].max(0) / cap, 0)
            # Aim slightly inside each integer bin. The actual envelope
            # is never rounded down, even if this target cannot be reached.
            target = cap * allocate(request, groups, budget) - min(2.0, cap * 0.01)
        footprint = np.maximum(-trial, 0) @ bearing
        resultant = abs(trial) @ incident
        grad = -(np.maximum(footprint - limits[0], 0) @ bearing.T) * (trial < 0)
        grad += (np.maximum(resultant - limits[1], 0) @ incident.T) * np.sign(trial)
        grad[:, cross] += (30 if i >= 19 else 0.5) * np.maximum(trial[:, cross] - target, 0)
        new = trial - step * (grad - grad @ projector)
        trial = new + (i / (i + 3)) * (new - current)
        current = new
    return current


def settings(group, o):
    shaft = group["shaft"]
    gross = pi * o["pileD"] ** 2 / 4
    cage = shaft["count"] * pi * shaft["db"] ** 2 / 4
    # Target 2.4% additional reinforcement, never above the 6% combined screen.
    budget = int(min(0.024 * gross, 0.06 * gross - cage) / (pi * BAR**2 / 4))
    if budget < 1:
        raise ValueError("Sin reserva de sección en el fuste para el ensayo nodal.")
    return gross - cage - budget * pi * BAR**2 / 4, o["fc"], min(420, o["cageFy"]), budget
