"""Linear interface equilibrium for the CSI and OpenSees bridges (kN, m, rad).

A Q4 membrane is a common substructure. The host supplies the flexibility of
its own frame. Only the *difference* from the surrogate pier is assembled.
Importable from a standalone ZIP. No Blender dependency.
"""


def probes(data):
    targets = [tuple(d) for d in data.get("modal", {}).get("dofs", [])]
    for block in data.get("interfaces", []):
        for dof in block["dofs"]:
            node, axis = divmod(dof, 6)
            support = data["nodes"][node]["support"]
            if support == "FIXED" or (support and axis < 3):
                continue
            if (node, axis) not in targets:
                targets.append((node, axis))
    if len(targets) > 192:
        raise ValueError("Más de 192 cargas unitarias de interfaz. Divide el estudio de referencia.")
    return targets


def couple(data, read):
    """read(label) returns all 6 motions of interface nodes under one base case.

    U = U0 + C q, q = f - dK U. Include reactions of restrained coordinates,
    whose rows and columns in C are zero. Solve all RHS in the same basis.
    """
    import numpy as np

    tests = probes(data)
    ids = sorted({6 * j + k for j, k in tests} |
                 {d for part in data["interfaces"] for d in part["dofs"]})
    lookup = {d: i for i, d in enumerate(ids)}
    n = len(ids)
    C = np.zeros((n, n))
    K = np.zeros_like(C)
    dead = np.zeros(n)

    def response(label):
        values = read(label)
        u = np.array([values[d // 6][d % 6] for d in ids], dtype=float)
        if not np.isfinite(u).all():
            raise ValueError("Respuesta no finita en " + label)
        return u

    for i, (node, axis) in enumerate(tests):
        C[:, lookup[6 * node + axis]] = response(f"LM_FLEX_{i + 1}")
    if not np.allclose(C, C.T, rtol=1e-5, atol=1e-10):
        raise ValueError("Revisa restricciones y ejes. La interfaz no cumple reciprocidad.")
    for block in data["interfaces"]:
        index = [lookup[d] for d in block["dofs"]]
        K[np.ix_(index, index)] += block["delta"]
        dead[index] += block["dead"]

    cases = data["active"]
    base = np.column_stack([response(case) for case in cases] + [C])
    rhs = -K @ base
    if "D" in cases:
        rhs[:, cases.index("D")] += dead
    try:
        q = np.linalg.solve(np.eye(n) + K @ C, rhs)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Interfaz singular. Verifica apoyos y conexiones.") from exc
    motion = base + C @ q
    error = q + K @ motion
    if "D" in cases:
        error[:, cases.index("D")] -= dead
    if not np.isfinite(q).all() or np.max(abs(error)) > 1e-7 * max(1, np.max(abs(q))):
        raise ValueError("Falta equilibrio entre las superficies y el pórtico")
    loads = {}
    for j, case in enumerate(cases):
        vectors = loads[case] = {}
        for i, d in enumerate(ids):
            vectors.setdefault(d // 6, [0.0] * 6)[d % 6] = float(q[i, j])
    extra = dict(interfaceRevision=data["revision"])
    if data.get("modal"):
        idx = [lookup[6 * j + k] for j, k in data["modal"]["dofs"]]
        columns = motion[:, len(cases):][np.ix_(idx, idx)].T
        extra.update(modal=data["modal"], flexibility=columns.tolist())
    return loads, extra, {c: {d: float(motion[i, j]) for i, d in enumerate(ids)}
                          for j, c in enumerate(cases)}


def check_motion(data, rows, expected):
    """Confirm the host actually applied the correction, including load signs."""
    indices = {n["id"]: j for j, n in enumerate(data["nodes"])}
    for row in rows:
        motion = expected[row["case"]]
        for k, value in enumerate(row["displacement"]):
            target = motion.get(6 * indices[row["id"]] + k)
            if target is not None and not abs(value - target) <= 1e-8 + 1e-5 * abs(target):
                raise ValueError("Revisa la segunda solución de la interfaz en " + row["case"])
