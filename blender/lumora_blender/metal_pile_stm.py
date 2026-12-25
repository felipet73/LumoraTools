"""Trial space truss from the actual lower nodes of the pedestal to pile heads.
m, kN. Only simultaneous ULS reactions. No automatic credit for diagonal steel.
"""

from math import ceil, pi, sqrt
import numpy as np

from . import metal_pedestal_stm as pedestal


def resolve(xyz, links, external, *, nodal=None, axial_rigidity=None):
    """Minimum sum L*N²/EA among equilibrated axial fields (default equal EA).
    No fixed nodes or artificial restraints. Reject incompatible free bodies.
    """
    xyz = np.asarray(xyz, float)
    P = np.asarray(external, float)
    pairs = np.asarray(links, int)
    if (
        P.ndim != 3
        or not len(P)
        or P.shape[1:] != xyz.shape
        or xyz.shape[1] != 3
        or not np.isfinite(P).all()
        or not np.isfinite(xyz).all()
    ):
        raise ValueError("Cargas o nudos no válidos en el encepado.")
    u, v = pairs.T
    delta = xyz[v] - xyz[u]
    length = np.linalg.norm(delta, axis=1)
    if length.min() < 1.0e-6:
        raise ValueError("Nudos coincidentes en el encepado.")
    axis = delta / length[:, None]
    A = np.zeros((len(xyz), 3, len(pairs)))
    idx = np.arange(len(pairs))
    A[u, :, idx] = axis
    A[v, :, idx] = -axis
    A = A.reshape(-1, len(pairs))
    b = -P.reshape(len(P), -1).T
    compliance = length
    if axial_rigidity is not None:
        ea = np.asarray(axial_rigidity, float)
        if nodal is not None or ea.shape != length.shape or not np.isfinite(ea).all() or np.any(ea <= 0):
            raise ValueError("Se requiere una rigidez axial positiva por tramo y un único campo compatible.")
        compliance = length / ea
    sol, _, rank, _ = np.linalg.lstsq(A / np.sqrt(compliance), b, rcond=1.0e-10)
    if rank < 3 * len(xyz) - 6:
        raise ValueError("La topología del encepado presenta un mecanismo.")
    forces = sol.T / np.sqrt(compliance)
    if nodal is not None:
        from .metal_cap_nodes import redistribute

        n, options = nodal
        forces = redistribute(A, forces, axis, u, v, n, options)
    errors = np.max(abs(A @ forces.T - b), axis=0)
    errors = np.maximum(errors, abs(P.sum(1)).max(1))
    moments = np.cross(xyz, P).sum(1)
    errors = np.maximum(errors, abs(moments).max(1) / max(1.0, float(np.ptp(xyz, axis=0).max())))
    if not np.isfinite(errors).all() or errors.max() > 1.0e-5:
        raise ValueError("No hay equilibrio en los nudos o resultantes del encepado.")
    return forces, axis, errors


def topology(nodes, n):
    """Local fans, in-plane neighbours and a triangulated pile grid."""
    pairs = set()
    m = len(nodes)
    for i, p in enumerate(nodes):
        for lo, hi, count in ((0, n, 6 if i < n else 4), (n, m, 4 if i < n else 8)):
            dist = np.linalg.norm(nodes[lo:hi] - p, axis=1)
            bound = np.sort(dist)[min(len(dist), count + int(lo <= i < hi)) - 1]
            for j in np.flatnonzero(dist <= bound + 1.0e-8) + lo:
                if i != j:
                    pairs.add((min(i, int(j)), max(i, int(j))))
    links = np.array(sorted(pairs), int)
    u, v = links.T
    span = nodes[v] - nodes[u]
    # Discard shallow fans instead of crediting them as struts. Other
    # inter-layer members remain explicit pending steel demands.
    return links[
        (u >= n) | (v < n) | (abs(span[:, 2]) >= np.sin(np.deg2rad(25)) * np.linalg.norm(span, axis=1))
    ]


def ends(data, bases, group, h):
    from .metal_collective import actions, pile_vectors

    sl = slice(data["ns"], None)
    xy = data["positions"] - group["center"]
    F = data["F"][sl]
    gamma = data["gamma"][sl]
    volume = np.prod(group["size"]) * h
    state = actions(xy, F, gamma, data["ped"], h + data["top"], 24 * volume)
    points = np.array([[p["x"], p["y"]] for p in group["piles"]])
    N, shear, _ = pile_vectors(points, state)
    V = np.linalg.norm(shear, axis=2)
    nodes = []
    loads = []
    for i, b in enumerate(bases):
        c = b["cage"]
        study = b["transfer"]["pedestalSTM"]
        if study["issues"] or study["socket"] >= 1000 * h:
            raise ValueError("Resolver primero la región D de " + b["name"])
        z = study["z"]
        local = F[:, i] * np.array([1e3] * 3 + [1e6] * 3)
        if study.get("fan"):
            from .metal_key_fan import cap_boundary

            pos, nodal = cap_boundary(b, local)
            pos /= 1000
            nodal /= 1000
        else:
            q = pedestal.equilibrium(
                local,
                z + b["grout"] + b["thickness"],
                study["r"],
                c["depth"] + study["socket"] - z,
                study["a"],
            )
            ids = [4, 5, 6, 7, 12, 13, 14, 15]
            pos = q["nodes"][ids] / 1000
            nodal = -q["forces"][:, ids, :] / 1000
        pos[:, :2] += xy[i]
        pos[:, 2] = h - study["socket"] / 1000
        nodal[:, :, 2] -= gamma[:, None] * data["ped"][i] / len(pos)
        loads.append(nodal)
        nodes.append(pos)
    # Uniform cap self-weight at centroids of a rectangular partition.
    # Each patch is independent of the reaction of the pile below it.
    nx, ny = [len(np.unique(axis)) for axis in points.T]
    if nx * ny != len(points):
        raise ValueError("Se necesita retícula rectangular de pilotes.")
    w, d = group["size"]
    z_weight = float(np.mean([p[0, 2] for p in nodes]))
    patches = np.array(
        [
            [(i + 0.5) * w / nx - w / 2, (j + 0.5) * d / ny - d / 2, z_weight]
            for i in range(nx)
            for j in range(ny)
        ]
    )
    body = np.zeros((len(F), len(points), 3))
    body[:, :, 2] = -24 * volume * gamma[:, None] / len(points)
    nodes.extend([patches, np.column_stack((points, np.zeros(len(points))))])
    loads.extend([body, np.dstack((shear, N))])
    return np.vstack(nodes), np.concatenate(loads, axis=1), N, V


def audit(data, bases, choice, group, o, *, detailing=False, nodal=False):
    labels = data["labels"][data["ns"] :]
    piles = group["count"]
    if sum(16 if b["transfer"]["pedestalSTM"].get("fan") else 8 for b in bases) + 2 * piles > 240:
        raise ValueError("Dividir el modelo para verificar la región de más de 240 nudos.")
    nodes, loads, N, V = ends(data, bases, group, choice["h"])
    n = len(nodes) - piles
    pairs = topology(nodes, n)
    u, v = pairs.T
    if nodal:
        from .metal_cap_nodes import settings, BAR

        force, axis, residual = resolve(nodes, pairs, loads, nodal=(n, settings(group, o)))
    else:
        force, axis, residual = resolve(nodes, pairs, loads)
    fy = min(420, o["cageFy"])
    fc = o["fc"]
    shaft = group["shaft"]
    db = shaft["db"]
    area = shaft["count"] * pi * db**2 / 4
    head = np.full(piles, pi * o["pileD"] ** 2 / 4 - area)
    tension = np.maximum(force, 0)
    ties = tension * 1000 / (0.75 * fy)
    inclined = abs(axis[:, 2]) > 1.0e-6
    # For a detailing trial deduct even the reserved legs that may prove
    # impossible to place. Neither type of bar increases the concrete area.
    if detailing:
        from .metal_cap_ties import schedule

        envelope = ties.max(0)
        for j in range(piles):
            items = [dict(area=q) for q in envelope[inclined & (v == n + j)] if q > 1.0e-5]
            if items:
                spec = schedule(items, shaft, o, diameter=BAR if nodal else None)
                head[j] -= spec["area"] * sum(spec["counts"])
    if min(head) <= 0:
        raise ValueError("La armadura ocupa toda la sección de una cabeza.")
    rows = []
    issues = []

    def check(name, values):
        if not np.isfinite(values).all() or np.min(values) < 0:
            raise ValueError("Comprobación de pilote inválida.")
        i, j = np.unravel_index(int(values.argmax()), values.shape)
        value = float(values[i, j])
        rows.append(dict(name=name, case=labels[i], pile=int(j + 1), ratio=value))
        if value > 1:
            issues.append(name + " · P" + str(j + 1))

    # No roughening credit at the pile joint. Do not count compression
    # as friction. One steel area must carry simultaneous uplift and shear.
    check("Arranques · levantamiento y fricción", (np.maximum(-N, 0) + V / 0.6) * 1000 / (0.75 * fy * area))
    check("Cortante en la junta del pilote", V * 1000 / (0.75 * min(0.2 * fc, 5.5) * head))
    check("Apoyo directo en hormigón", np.maximum(N, 0) * 1000 / (0.65 * 0.85 * fc * head))
    spacing = shaft["radius"] * np.sin(pi / shaft["count"])
    cb = min(75 + db / 2, spacing)
    ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(2.5, cb / db))))
    available = min(shaft["ld"], choice["h"] * 1000 - 180, o["pileLength"] * 1000 - 75)
    if available <= 0:
        raise ValueError("Sin desarrollo disponible en la cabeza de pilote.")
    check("Desarrollo a ambos lados de la junta", np.full(N.shape, ld / available))
    rows[-1].update(pile=None, case="Geometría")
    # Tributary nodal area and sum of required compressive footprints.
    # Use the projected area on the horizontal bearing plane.
    diagonal = (u < n) & (v >= n)
    compression = np.maximum(-force, 0)
    areas = np.zeros_like(N)
    incident = np.zeros_like(N)
    for j in range(piles):
        at = diagonal & (v == n + j)
        areas[:, j] = (compression[:, at] / abs(axis[at, 2])).sum(1) * 1000 / (0.75 * 0.85 * 0.40 * fc)
        incident[:, j] = abs(force[:, (u == n + j) | (v == n + j)]).sum(1)
    check("Huellas de bielas en cabeza", areas / head)
    check("Nudo de pilote con tirantes", incident * 1000 / (0.75 * 0.85 * 0.60 * fc * head))
    angle = np.degrees(np.arcsin(np.clip(abs(axis[:, 2]), 0, 1)))
    active = (compression.max(0) > 1.0e-5) & diagonal
    minimum = float(angle[active].min()) if active.any() else None
    if minimum is not None and minimum < 25:
        issues.append("Replantear bielas con inclinación inferior a 25°.")
    # Horizontal mats do not provide inclined reinforcement. The envelope
    # indicates the required steel, never installed or credited resistance.
    missing = int(np.count_nonzero(inclined & (ties.max(0) > 1.0e-5)))
    if missing:
        issues.append("Detallar y anclar los tirantes fuera de las mallas horizontales.")
    # X and Y cut envelopes for horizontal ties. Each simultaneous cut uses
    # one direction and layer, not a sum of independently enveloped bars.
    for k in range(2):
        for upper in (True, False):
            mask = (~inclined) & ((v < n) if upper else (u >= n))
            cuts = np.unique(nodes[:, k])
            at = (cuts[:-1] + cuts[1:]) / 2
            x, y = nodes[u[mask], k, None], nodes[v[mask], k, None]
            crossed = (np.minimum(x, y) < at) & (np.maximum(x, y) > at)
            need = (ties[:, mask] * abs(axis[mask, k])) @ crossed
            ratio = need / group["mesh"][k]["area"]
            i = int(ratio.max(1).argmax())
            label = "Malla " + "XY"[k] + (" superior" if upper else " inferior")
            rows.append(dict(name=label, ratio=float(ratio.max()), case=labels[i], pile=None))
            if ratio.max() > 1:
                issues.append(label + " insuficiente.")
    i, e = np.unravel_index((ties * inclined).argmax(), ties.shape)
    heads = []
    for j in range(piles):
        critical = int(areas[:, j].argmax())
        heads.append(
            dict(
                pile=j + 1,
                case=labels[critical],
                bearing=float(areas[critical, j] / head[j]),
                node=float(incident[:, j].max() * 1000 / (0.75 * 0.85 * 0.60 * fc * head[j])),
                nodeCase=labels[int(incident[:, j].argmax())],
                axial=float(N[i, j]),
                lateral=float(V[i, j]),
            )
        )
    diagram = dict(
        nodes=nodes.tolist(),
        firstPile=n,
        loads=loads[i].tolist(),
        bars=[
            dict(
                a=int(a),
                b=int(b),
                force=float(force[i, j]),
                area=float(ties[i, j]),
                maximum=float(ties[:, j].max()),
                critical=labels[int(ties[:, j].argmax())],
            )
            for j, (a, b) in enumerate(pairs)
            if abs(force[i, j]) > 1.0e-5
        ],
    )
    if detailing:
        # A diagonal in compression in the displayed case can still need steel
        # in a different case. Keep the full tensile envelope independently.
        diagram["demands"] = [
            dict(
                a=int(u[j]),
                b=int(v[j]),
                area=float(ties[:, j].max()),
                case=labels[int(ties[:, j].argmax())],
            )
            for j in np.flatnonzero(inclined & (ties.max(0) > 1.0e-5))
        ]
    return dict(
        rows=rows,
        issues=issues,
        heads=heads,
        piles=piles,
        cases=len(labels),
        case=labels[i],
        residual=float(residual.max()),
        peak=max(row["ratio"] for row in rows),
        required=ld,
        available=available,
        angle=minimum,
        unresolved=missing,
        tieArea=float(ties[i, e]),
        tie=[int(u[e]), int(v[e])],
        diagram=diagram,
    )
