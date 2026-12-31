"""In-plane mass modes of the spatial frame and 5% response spectra (NEC-SE-DS 2015).

The sparse operator applies sqrt(M) P K^-1 P.T sqrt(M) to narrow blocks.
Only the projection on the growing Krylov space needs a dense eigensolve.
"""

from math import pi

import numpy as np

from . import structural_loads as loads

GRAVITY = 9.80665
RESIDUAL = 1e-6
# Keep whole close-frequency groups at the truncation boundary.
CLOSE = 0.005


def influence(spec):
    mass = np.asarray(spec["masses"], dtype=float)
    axes = np.asarray(spec["dofs"])[:, 1]
    start = np.sqrt(mass)[:, None] * (axes[:, None] == np.arange(2))
    if not np.isfinite(start).all() or np.any(start.sum(axis=0) <= 0):
        raise ValueError("Revisa la masa sísmica en X e Y")
    return start


def select(spec, mu, vectors, target, residuals, method):
    """Take a complete leading prefix. Retain six where available for the reference exchange."""
    loads.checked(target, "objetivo de masa modal", 90, 100)
    if not np.isfinite(residuals).all() or not np.isfinite(vectors).all():
        raise ValueError("Modos sin convergencia numérica")
    start = influence(spec)
    ratios = 100 * (vectors.T @ start) ** 2 / (start**2).sum(axis=0)
    periods = 2 * pi * np.sqrt(mu)
    cumulative = ratios.cumsum(axis=0)
    if np.any(cumulative > 100.00001):
        raise ValueError("La masa modal supera la masa disponible")
    hits = np.flatnonzero((cumulative >= target - 1e-8).all(axis=1))
    count = min(len(mu), max(6, int(hits[0]) + 1)) if len(hits) else len(mu)
    while count < len(mu) and periods[count - 1] - periods[count] <= CLOSE * periods[count - 1]:
        count += 1
    # Never count unconverged modes toward the mass requirement.
    bad = np.flatnonzero(residuals[:count] > RESIDUAL)
    if len(bad):
        count = int(bad[0])
        while count and periods[count - 1] - periods[count] <= CLOSE * periods[count - 1]:
            count -= 1
    if not count:
        return None
    achieved = cumulative[count - 1]
    return dict(
        periods=periods[:count].tolist(),
        shapes=(vectors[:, :count].T / np.sqrt(spec["masses"])).tolist(),
        percentages=ratios[:count].tolist(),
        coverage=achieved.tolist(),
        target=target,
        reached=bool(np.all(achieved >= target - 1e-8) and not len(bad)),
        method=method,
        residual=float(max(residuals[:count])),
    )


def xy_operator(spec, size, apply):
    indices = np.array([6 * i + axis for i, axis in spec["dofs"]])

    def flexibility(loads):
        rhs = np.zeros((size, loads.shape[1]))
        rhs[indices] = loads
        return apply(rhs)[indices]

    return flexibility


def sparse_modes(spec, size, apply, target, *, max_basis=256):
    return projected_modes(spec, xy_operator(spec, size, apply), target, max_basis=max_basis)


def projected_modes(spec, flexibility, target, *, max_basis=256):
    """Block Rayleigh–Ritz with two-pass reorthogonalisation and explicit Ritz residuals."""
    n = len(spec["dofs"])
    root = np.sqrt(spec["masses"])[:, None]
    # Bound the working set for large shell meshes. The mass target remains unchanged.
    budget = min(n, max_basis, max(16, 96 * 1024**2 // (8 * n * 5)))
    width = min(8, budget)
    rng = np.random.default_rng(913)
    block = np.column_stack((influence(spec), rng.standard_normal((n, width - 2))))
    q = np.empty((n, budget))
    aq = np.empty_like(q)
    result = None
    used = 0
    while used < budget:
        # SVD deflates null directions (rigid diaphragms, tied nodes and repeated modes).
        original = np.linalg.norm(block)
        if used:
            for _ in range(2):
                block -= q[:, :used] @ (q[:, :used].T @ block)
        v, s, _ = np.linalg.svd(block, full_matrices=False)
        rank = min(budget - used, int(np.count_nonzero(s > original * 1e-12)))
        if not rank:
            break
        piece = slice(used, used + rank)
        q[:, piece] = v[:, :rank]
        aq[:, piece] = root * flexibility(root * q[:, piece])
        block = aq[:, piece].copy()
        used += rank
        Q, A = q[:, :used], aq[:, :used]
        projected = Q.T @ A
        if not np.isfinite(projected).all() or np.max(abs(projected - projected.T)) > 1e-6 * np.max(
            abs(projected)
        ):
            raise ValueError("El operador modal disperso no cumple reciprocidad")
        eigen, basis = np.linalg.eigh((projected + projected.T) / 2)
        cutoff = 1e-10 * eigen[-1]
        if eigen[-1] <= 0 or eigen[0] < -cutoff:
            raise ValueError("Operador de flexibilidad incompatible con un modelo estable")
        take = np.flatnonzero(eigen > cutoff)[::-1]
        mu, basis = eigen[take], basis[:, take]
        shapes = Q @ basis
        errors = np.linalg.norm(A @ basis - shapes * mu, axis=0) / mu
        trial = select(spec, mu, shapes, target, errors, "Krylov disperso")
        result = None
        if trial:
            result = dict(trial, subspace=used)
            if trial["reached"] and (len(trial["periods"]) < len(mu) or used == n):
                return result
    if not result:
        raise ValueError("Sin modos convergentes dentro del espacio de búsqueda disponible")
    # If the last retained mode lies at the budget boundary, there is no
    # following Ritz value with which to rule out a truncated cluster.
    result["reached"] = bool(result["reached"] and used < budget)
    return result


def correlation(periods):
    """Equal-damping CQC coefficients, xi = 5%. Symmetric for reciprocal frequency ratios."""
    t = np.asarray(periods, dtype=float)
    r = t[:, None] / t
    z2 = 0.05**2
    return 8 * z2 * (1 + r) * r**1.5 / ((1 - r**2) ** 2 + 4 * z2 * r * (1 + r) ** 2)


def combine(values, rho):
    """Each row is a signed response over the modes, before taking a peak."""
    return np.sqrt(np.maximum(0, np.sum((values @ rho) * values, axis=-1)))


def response(modal, floors, base_z, reference, site):
    if not modal["reached"]:
        raise ValueError(
            "Masa o convergencia modal insuficiente. Revisa la malla y los modos significativos."
        )
    spec = modal["spec"]
    periods = np.asarray(modal["periods"])
    phi = np.asarray(modal["shapes"]).T
    mass = np.asarray(spec["masses"])
    dofs = np.asarray(spec["dofs"])
    elevations = np.array([f["z"] - base_z for f in floors])
    heights = np.diff(np.r_[0.0, elevations])
    if np.any(heights <= 0):
        raise ValueError("Alturas de entrepiso inválidas")
    storey = {j: i for i, f in enumerate(floors) for j in f["ids"]}
    indices = np.array([storey[j] for j, axis in dofs])
    acc = []
    for k, t in enumerate(periods):
        sp = loads.spectrum(site["zone"], site["soil"], site["region"], float(t))
        sa = sp["Sa"]
        if k and t < sp["T0"]:
            sa = sp["Z"] * sp["Fa"] * (1 + (sp["eta"] - 1) * t / sp["T0"])
        acc.append(float(sa))
    minimum = 0.85 if site.get("irregular") or min(site["plan"], site["elevation"]) < 1 else 0.80
    methods = {"CQC": correlation(periods), "SRSS": np.eye(len(periods))}
    result = dict(minimum=minimum, Sa=acc, damping=0.05, directions={})
    for axis, direction in enumerate("xy"):
        if site.get("specific") or site["importance"] > 1 or site.get("sa" + direction):
            raise ValueError(
                "Se requiere el espectro completo del sitio. Una ordenada aislada no define la demanda modal."
            )
        pick = dofs[:, 1] == axis
        m = mass[pick]
        levels = indices[pick]
        gamma = m @ phi[pick]
        acceleration = GRAVITY * np.asarray(acc)
        # The eigenvectors are normalised to unit generalised mass.
        force = np.zeros((len(floors), len(periods)))
        np.add.at(force, levels, m[:, None] * phi[pick] * (gamma * acceleration))
        shear = np.cumsum(force[::-1], axis=0)[::-1]
        moment = np.cumsum((shear * heights[:, None])[::-1], axis=0)[::-1]
        total = np.bincount(levels, weights=m, minlength=len(floors))
        displacement = force / total[:, None] * (periods / (2 * pi)) ** 2
        # Differences must be formed mode by mode, not between combined peaks.
        drift = np.diff(displacement, axis=0, prepend=0.0) / heights[:, None]
        static = reference["directions"][direction]["base"]
        r = site["r" + direction]
        reduction = site["importance"] / (r * site["plan"] * site["elevation"])
        out = dict(static=static, minimumBase=minimum * static)
        for name, rho in methods.items():
            elastic = combine(shear, rho)
            base = float(elastic[0])
            if base <= 0:
                raise ValueError("Cortante espectral nulo. Revisa la masa participante.")
            factor = max(reduction, 1 / r, minimum * static / base)
            elastic_drift = combine(drift, rho) * factor
            out[name] = dict(
                elasticBase=base,
                reducedBase=base * reduction,
                adjustment=factor / reduction,
                base=base * factor,
                shears=(elastic * factor).tolist(),
                forces=(combine(force, rho) * factor).tolist(),
                moments=(combine(moment, rho) * factor).tolist(),
                displacements=(combine(displacement, rho) * factor).tolist(),
                elasticDrifts=elastic_drift.tolist(),
                drifts=(0.75 * r * elastic_drift).tolist(),
            )
        result["directions"][direction] = out
    return result
