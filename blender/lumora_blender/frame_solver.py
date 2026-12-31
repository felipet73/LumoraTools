"""Linear elastic space frames, Euler–Bernoulli bending, axial and Saint-Venant torsion.
Node DOF order X Y Z RX RY RZ. kN, m, rad. One solve for all basic load cases.
"""

import math

import numpy as np

from .frame_sparse import Assembly, add

from .structural_loads import checked, seismic
from . import frame_components, frame_spectrum

SPARSE_MASS_NODES = 24
CASES = ("D", "L", "Lr", "S", "R", "EX", "EY", "WX", "WY")
# Local x follows the member. Local y is horizontal, z is up for beams.
AXES = np.array([np.eye(3), [[0, 1, 0], [-1, 0, 0], [0, 0, 1]], [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]])
GAUSS_X, GAUSS_W = np.polynomial.legendre.leggauss(3)


def stiffness(bar, factor):
    L, b, h = bar["length"], bar["b"], bar["h"]
    E = 4700 * math.sqrt(bar["fc"]) * 1000
    width, depth = sorted((b, h))
    J = depth * width**3 * (1 / 3 - 0.21 * width / depth * (1 - (width / depth) ** 4 / 12))
    k = local_stiffness(
        L,
        E,
        E * b * h,
        E * J / (2 * 1.2),
        b * h**3 / 12,
        h * b**3 / 12,
        factor,
        b * h if bar.get("wall") or bar.get("transverseShear") else 0,
    )
    return k, np.kron(np.eye(4), AXES[bar["axis"]])


def local_stiffness(L, E, ea, gj, iy, iz, factor=1.0, shear_area=0):
    """12-DOF beam matrix in consistent units, local x along the member."""
    k = np.zeros((12, 12))
    for i, c in [(0, ea / L), (3, gj / L)]:
        k[np.ix_([i, i + 6], [i, i + 6])] = [[c, -c], [-c, c]]
    for i, j, s, I in [(1, 5, 1, iz), (2, 4, -1, iy)]:
        idx = [i, j, i + 6, j + 6]
        u = s * 6 * L
        # Solid rectangular section, Timoshenko shear area 5A/6, Poisson ratio 0.2.
        phi = 12 * I * factor * 2.4 / ((5 / 6) * shear_area * L**2) if shear_area else 0
        d, v = (4 + phi) * L**2, (2 - phi) * L**2
        k[np.ix_(idx, idx)] = (
            E
            * I
            * factor
            / (L**3 * (1 + phi))
            * np.array([[12, u, -12, u], [u, d, -u, v], [-12, -u, 12, -u], [u, v, -u, d]])
        )
    return k


def segments(bar, slabs):
    """Nonnegative downward q(x) in each open interval. Sum coincident strips."""
    L = bar["length"]
    cuts = sorted({0.0, L} | {x for p in bar["patches"] for x in p["segment"][:2]})
    for a, c in zip(cuts, cuts[1:]):
        if c - a < 1e-9:
            continue
        q = np.zeros((2, len(CASES) + 1))  # Last column is 25% of storage live load for seismic weight only
        q[:, 0] = bar["weight"] + (bar["extra"] if bar["axis"] != 2 else 0.0)
        for patch in bar["patches"]:
            left, right, w0, w1 = patch["segment"]
            if not left <= (a + c) / 2 <= right:
                continue
            slab = slabs[patch["slab"]]
            for i, x in enumerate((a, c)):
                width = w0 + (w1 - w0) * (x - left) / (right - left)
                q[i, :5] += np.array(slab["loads"]) * width
                if slab["storage"]:
                    q[i, -1] += 0.25 * slab["loads"][1] * width
        yield a, c, q


def equivalent(bar, slabs):
    """Integrate cubic interpolation functions times linear load exactly."""
    L = bar["length"]
    forces = np.zeros((12, len(CASES)))
    weights = np.zeros((2, 2))
    intervals = []
    for a, c, q in segments(bar, slabs):
        intervals.append([a, c, q[:, :5].tolist()])
        for point, weight in zip(GAUSS_X, GAUSS_W):
            t = (point + 1) / 2
            r = (a + (c - a) * t) / L
            p = (q[0] * (1 - t) + q[1] * t) * weight * (c - a) / 2
            weights += np.outer([1 - r, r], p[[0, -1]])
            if bar["axis"] == 2:
                forces[[0, 6]] -= np.outer([1 - r, r], p[:-1])
            else:
                funcs = [
                    (1 - r) ** 2 * (1 + 2 * r),
                    -L * r * (1 - r) ** 2,
                    r * r * (3 - 2 * r),
                    L * r * r * (1 - r),
                ]
                forces[[2, 4, 8, 10]] -= np.outer(funcs, p[:-1])
    bar["intervals"] = intervals
    return forces, weights


def combinations(active):
    """Gravity and equivalent static earthquake. Enumerate alternatives, not a sum of roof actions."""
    d, l, lr, s, r, x, y, wx, wy = np.eye(len(CASES))
    output = {
        "D": d,
        "Servicio D+L": d + l,
        "1": 1.4 * d,
        "2": 1.2 * d + 1.6 * l,
        "3L": 1.2 * d + l,
        "0.9D": 0.9 * d,
    }
    for name, row in [("Lr", lr), ("S", s), ("R", r)]:
        if name in active:
            output["2 " + name] = 1.2 * d + 1.6 * l + 0.5 * row
            output["3L " + name] = 1.2 * d + l + 1.6 * row
    for name, row in [("EX", x), ("EY", y)]:
        if name not in active:
            continue
        output[name] = row
        for sign, suffix in [(1, "+"), (-1, "−")]:
            output["5 " + name + suffix] = 1.2 * d + l + 0.2 * s + sign * row
            output["7 " + name + suffix] = 0.9 * d + sign * row
    for name, row in [("WX", wx), ("WY", wy)]:
        if name not in active:
            continue
        output[name] = row
        for sign, suffix in [(1, "+"), (-1, "−")]:
            w = sign * row
            output["6 " + name + suffix] = 0.9 * d + w
            for roof, action in [("", 0.0), ("Lr", lr), ("S", s), ("R", r)]:
                if roof and roof not in active:
                    continue
                output[("3 " + name + suffix + " " + roof).strip()] = 1.2 * d + 1.6 * action + 0.5 * w
                output[("4 " + name + suffix + " " + roof).strip()] = 1.2 * d + l + 0.5 * action + w
    return output


def _lateral(nodes, weights, site, F):
    base = min(n["xyz"][2] for n in nodes)
    levels = {}
    for i, node in enumerate(nodes):
        z = node["xyz"][2]
        if node["support"]:
            if site and abs(z - base) > 1e-5:
                raise ValueError("Sismo requiere una base común para los apoyos")
            continue
        if node.get("wallMassTo"):
            continue
        if z <= base and site:
            raise ValueError("Revisa cota del nudo " + str(i + 1))
        levels.setdefault(z, []).append(i)
    floors = []
    for z, ids in sorted(levels.items()):
        dead, storage = weights[ids].sum(axis=0)
        if dead <= 0:
            raise ValueError("Piso sin peso sísmico")
        shares = weights[ids].sum(axis=1) / (dead + storage)
        xy = np.array([nodes[i]["xyz"][:2] for i in ids])
        floors.append(
            dict(
                z=z,
                ids=ids,
                dead=float(dead),
                storageWeight=float(storage),
                center=(shares @ xy).tolist(),
                shares=shares.tolist(),
            )
        )
    if not site:
        return floors, None
    reference = seismic(
        [
            dict(
                height=f["z"] - base,
                dead=f["dead"],
                live=4 * f["storageWeight"],
                storage=True,
                kx=0.0,
                ky=0.0,
            )
            for f in floors
        ],
        site,
    )
    # The shear-building routine supplies only the equivalent force distribution.
    # The actual drifts and warnings come from the spatial stiffness solution below.
    reference = {key: reference[key] for key in ("basis", "weight", "directions")}
    reference["scope"] = "Fuerzas estáticas con Ta. Ver desplazamientos y derivas espaciales en floors."
    for k, d in enumerate(reference["directions"].values()):
        for f, row in zip(floors, d["rows"]):
            F[np.array(f["ids"]) * 6 + k, 5 + k] = row["force"] * np.asarray(f["shares"])
    return floors, reference


def _solve(K, F, nodes, floors, rigid, *, reuse=False):
    """Enforce supports and optional in-plane rigid-body kinematics by projection."""
    free = np.ones(len(K), dtype=bool)
    for i, n in enumerate(nodes):
        if n["support"]:
            free[6 * i : 6 * i + (6 if n["support"] == "FIXED" else 3)] = False
    groups = []
    if rigid:
        for floor in floors:
            ids = floor["ids"]
            if len(ids) < 2:
                continue
            for i in ids:
                free[6 * i : 6 * i + 2] = False
            groups.append(floor)
    idx = np.flatnonzero(free)
    if isinstance(K, Assembly):
        return K.solve(F, nodes, idx, groups, reuse=reuse)
    if groups:
        P = np.zeros((len(K), len(idx) + 3 * len(groups)))
        P[idx, np.arange(len(idx))] = 1.0
        for g, f in enumerate(groups):
            j = len(idx) + 3 * g
            for i in f["ids"]:
                dx, dy = np.array(nodes[i]["xyz"][:2]) - f["center"]
                P[6 * i : 6 * i + 2, j : j + 3] = [[1, 0, -dy], [0, 1, dx]]
        k = P.T @ K @ P
        rhs = P.T @ F
    else:
        k = K[np.ix_(idx, idx)]
        rhs = F[idx]
    if not len(k):
        return np.zeros_like(F)
    scale = np.sqrt(k.diagonal())
    error = "Modelo inestable o mal condicionado. Revisa apoyos, conectividad y dimensiones."
    if np.any(scale <= 0):
        raise ValueError(error)
    k /= np.outer(scale, scale)
    try:
        # Positive factorization also rejects near mechanisms after diagonal scaling.
        factor = np.linalg.cholesky(k)
        if factor.diagonal().min() < 1e-5:
            raise ValueError(error)
        u = np.linalg.solve(k, rhs / scale[:, None]) / scale[:, None]
    except np.linalg.LinAlgError as exc:
        raise ValueError(error) from exc
    U = np.zeros_like(F)
    if groups:
        U = P @ u
    else:
        U[idx] = u
    if not np.isfinite(U).all():
        raise ValueError(error)
    return U


def modal_spec(floors):
    """In-plane lumped masses in kN·s²/m, ordered like the unit load cases."""
    dofs, masses = [], []
    for floor in floors:
        weight = floor["dead"] + floor["storageWeight"]
        for j, share in zip(floor["ids"], floor["shares"]):
            if share <= 0:
                continue
            dofs.extend([[j, 0], [j, 1]])
            masses.extend([weight * share / 9.80665] * 2)
    if not dofs:
        return None
    return dict(method="lumora-flex-xy/1", dofs=dofs, masses=masses)


def periods(spec, columns):
    return modes(spec, columns)["periods"]


def modes(spec, columns, target=90):
    """Eigenvalues of sqrt(M) C sqrt(M) are 1/omega² for flexibility C.

    This eliminates massless coordinates statically. Rigid diaphragm constraints
    make C semidefinite. Ignore only numerical null modes, never take abs(lambda).
    """
    root = np.sqrt(spec["masses"])
    size = len(root)
    if (not isinstance(columns, list) or len(columns) != size or
            any(not isinstance(c, list) or len(c) != size or
                any(type(v) not in (float, int) or not -1e9 < v < 1e9 for v in c) for c in columns)):
        raise ValueError("Matriz de flexibilidad incompleta o no finita")
    matrix = np.array(columns, dtype=float).T * np.outer(root, root)
    if np.max(abs(matrix - matrix.T)) > 1e-6 * np.max(abs(matrix)):
        raise ValueError("La flexibilidad no cumple reciprocidad")
    try:
        values, vectors = np.linalg.eigh((matrix + matrix.T) / 2)
    except np.linalg.LinAlgError as exc:
        raise ValueError("No se pudo resolver la flexibilidad") from exc
    cutoff = 1e-10 * values[-1]
    if not np.isfinite(values).all() or values[-1] <= 0 or values[0] < -cutoff:
        raise ValueError("Flexibilidad incompatible con una estructura estable")
    indices = np.flatnonzero(values > cutoff)[::-1]
    if "dofs" not in spec:  # Standalone periods() without directional data.
        return dict(periods=(2 * math.pi * np.sqrt(values[indices])).tolist(),
                    shapes=(vectors[:, indices].T / root).tolist())
    mu, q = values[indices], vectors[:, indices]
    residuals = np.linalg.norm(matrix @ q - q * mu, axis=0) / mu
    selected = frame_spectrum.select(spec, mu, q, target, residuals, "Flexibilidad directa")
    if not selected:
        raise ValueError("No se recuperaron modos convergentes")
    return selected


def _balance(nodes, F, reaction):
    err = np.zeros((6, len(CASES)))
    scale = np.zeros_like(err)
    for i, n in enumerate(nodes):
        for matrix in (F, reaction):
            v = matrix[i * 6 : i * 6 + 6].copy()
            arm = np.array(n["xyz"]) - nodes[0]["xyz"]
            v[3:] += np.cross(arm, v[:3].T).T
            err += v
            scale += abs(v)
    if np.max(abs(err) / np.maximum(1.0, scale)) > 1e-6:
        raise ValueError("El equilibrio de fuerzas o momentos supera la tolerancia")
    return np.max(abs(err), axis=1).tolist()


def cuts(bar, case):
    """Signed internal resultants on the positive local face, at ends and true moment extrema."""
    end = np.asarray(bar["actions"]) @ case
    N, Vy, Vz, T, My, Mz = -end[:6]

    def row(x):
        return [float(v) for v in (x, N, Vy, Vz, T, My, Mz)]

    out = [row(0)]
    column = bar["axis"] == 2
    for a, c, q in bar["intervals"]:
        length = c - a
        q0, q1 = np.asarray(q) @ case[:5]
        slope = (q1 - q0) / length
        if not column and Vz * (Vz + length * (q0 + q1) / 2) < 0:
            # Gravity is non-negative across each interval in all active combinations.
            x = -2 * Vz / (q0 + math.sqrt(max(0, q0 * q0 - 2 * slope * Vz)))
            out.append(
                [
                    float(v)
                    for v in (
                        a + x,
                        N,
                        Vy,
                        0,
                        T,
                        My + Vz * x + q0 * x * x / 2 + slope * x**3 / 6,
                        Mz - Vy * x,
                    )
                ]
            )
        Mz -= Vy * length
        My += Vz * length
        if column:
            N += length * (q0 + q1) / 2
        else:
            My += q0 * length**2 / 2 + slope * length**3 / 6
            Vz += length * (q0 + q1) / 2
        out.append(row(c))
    if np.max(abs(end[6:] - out[-1][1:])) > 1e-6 * max(1.0, np.max(abs(end))):
        raise ValueError("Desequilibrio en barra · " + bar["name"])
    return out


def _envelopes(bar, cases):
    result = {}
    for label, case in cases.items():
        if label in CASES or label == "Servicio D+L":
            continue
        for x, *values in cuts(bar, case):
            for field, v in zip(("N", "Vy", "Vz", "T", "My", "Mz"), values):
                current = result.setdefault(field, {})
                for key, sign in (("min", -1), ("max", 1)):
                    if key not in current or sign * v > sign * current[key]["value"]:
                        current[key] = dict(value=v, x=x, case=label)
    return result


def solve(model, site=None, beam_factor=1.0, column_factor=1.0, rigid=False, *, panels=None, design=True, dynamic=True):
    """Populate the reviewed topology with signed, fully superposable basic responses."""
    nodes = model["nodes"]
    bars = model["bars"]
    for factor in (beam_factor, column_factor):
        checked(factor, "factor de inercia", 0.05, 1.0)
    sparse = bool(model.get("bearings")) or len(nodes) > 300 or model.get("input", {}).get("refinement", {}).get("local")
    sparse = sparse or sum(not n["support"] and not n.get("wallMassTo") for n in nodes) > SPARSE_MASS_NODES
    K = Assembly(len(nodes)) if sparse else np.zeros((6 * len(nodes), 6 * len(nodes)))
    F = np.zeros((len(K), len(CASES)))
    weights = np.zeros((len(nodes), 2))
    elements = []
    interfaces = []
    corrections = {}
    for bar in bars:
        i, j = bar["i"], bar["j"]
        dof = np.r_[i * 6 : i * 6 + 6, j * 6 : j * 6 + 6]
        k, t = stiffness(bar, column_factor if bar["axis"] == 2 else beam_factor)
        fe, weight = equivalent(bar, model["slabs"])
        if panels and bar["name"] in panels:
            # The condensed membrane owns in-plane bending, axial stiffness
            # and body loads. Keep only the weak axis and torsion of the line.
            panel = panels[bar["name"]]
            gross = k.copy()
            remove = [0, 2 - panel.axis, 4 + panel.axis]
            remove += [v + 6 for v in remove]
            k[remove, :] = 0
            k[:, remove] = 0
            k *= panel.volume / panel.part["volume"]
            corrections.setdefault(bar["name"], []).append((dof, t.T @ (k - gross) @ t))
            fe.fill(0)
            weight.fill(0)
            bar["intervals"] = [[0.0, bar["length"], [[0.0] * 5, [0.0] * 5]]]
        k, t, fe = frame_components.member(bar, k, t, fe)
        weights[[i, j]] += weight
        if bar["axis"] == 2 and bar["top"]:
            F[6 * j + 2, 0] -= bar["extra"]
            weights[j, 0] += bar["extra"]
        add(K, dof, t.T @ k @ t)
        F[dof] += t.T @ fe
        elements.append((dof, k, t, fe))
    for p in model["parts"]:
        if "wallTop" in p and model.get("bearings"):
            for node, share in p["crown"]:
                for k, key in enumerate(("wx","wy")):
                    F[6*node+k,7+k] += share*checked(p.get(key,0.0),"viento en coronación",-1e6,1e6)
            continue
        if "wallTop" in p:
            top = p["wallTop"]
        elif "base" in p:
            top = next(b["j"] for b in bars if b["name"] == p["name"] and b["top"])
        else:
            continue
        for k, key in enumerate(("wx", "wy")):
            F[6 * top + k, 7 + k] += checked(p.get(key, 0.0), "viento nodal", -1e6, 1e6)
    if panels:
        for panel in panels.values():
            panel.assemble(K, F, weights)
            interfaces.append(frame_components.wall(panel, corrections[panel.name]))
    from . import frame_shell

    shells = frame_shell.assemble(model.get("shells", []), K, F, weights)
    # Cell gravity remains at the actual corners. Only the equivalent lateral
    # mass is tributary to structural storeys, never to rows of a wall mesh.
    for i, node in enumerate(nodes):
        if node.get("wallGravity"):
            F[6*i+2,0] -= node["wallGravity"]
            weights[i,0] += node["wallGravity"]
        if node.get("wallMassTo"):
            for dest, share in node["wallMassTo"]:
                weights[dest] += weights[i]*share
            weights[i] = 0
    membranes = list(frame_components.slabs(model, K))
    if (membranes or any(c.get("plane","XY") == "XY" for c in model.get("shells", []))) and rigid:
        model["warnings"].append("El diafragma rígido restringe la deformación horizontal de las losas. Desactívalo para estudiar su flexibilidad.")
    interfaces.extend(membranes)
    floors, reference = _lateral(nodes, weights, site, F)
    if not np.any(F[:, 7:]):
        model["warnings"].append("Sin fuerzas nodales de viento")
    if not site:
        model["warnings"].append("Sin sismo en el análisis del pórtico")
    elif site.get("irregular") or min(site["plan"], site["elevation"]) < 1:
        model["warnings"].append("Irregularidad · se requiere revisión dinámica y torsional")
    if model.get("bearings"):
        from .frame_bearing import spread
        nodal_wind=F[:,7:].copy()
        spread(model,F)
    else:
        nodal_wind=F[:,7:]
    spec = modal_spec(floors) if dynamic else None
    target = model.get("input", {}).get("modalTarget", 90)
    modal = None
    if spec and len(spec["dofs"]) > 48 and isinstance(K, Assembly):
        U, apply = _solve(K, F, nodes, floors, rigid, reuse=True)
        try:
            modal = dict(spec=spec, **frame_spectrum.sparse_modes(spec, len(K), apply, target))
        except (ValueError, np.linalg.LinAlgError, MemoryError) as exc:
            model["warnings"].append("Modos pendientes · " + str(exc))
        flexibility = frame_spectrum.xy_operator(spec, len(K), apply)
        indices = [6 * j + axis for j, axis in spec["dofs"]]

        def solve_xy(loads):
            rhs = np.zeros((len(K), loads.shape[1]))
            rhs[indices] = loads
            return apply(rhs)
    elif spec:
        indices = [6 * j + axis for j, axis in spec["dofs"]]
        probes = np.zeros((len(K), len(indices)))
        probes[indices, np.arange(len(indices))] = 1.0
        response = _solve(K, np.column_stack((F, probes)), nodes, floors, rigid)
        U = response[:, :len(CASES)]
        solve_xy = response[:, len(CASES):].__matmul__
        try:
            matrix = response[indices, len(CASES):]
            flexibility = matrix.__matmul__
            modal = dict(spec=spec, **modes(spec, matrix.T.tolist(), target))
        except ValueError as exc:
            model["warnings"].append("Períodos pendientes · " + str(exc))
    else:
        U = _solve(K, F, nodes, floors, rigid)
    for cell, dofs, average in shells:
        cell["resultants"] = (average @ U[dofs]).tolist()
    reactions = K @ U - F
    active = [case for i, case in enumerate(CASES) if np.any(F[:, i])]
    cases = combinations(active)
    for i, node in enumerate(nodes):
        idx = slice(6 * i, 6 * i + 6)
        node["displacements"] = U[idx].tolist()
        node["wind"] = [float(nodal_wind[6 * i, 0]), float(nodal_wind[6 * i + 1, 1])]
        node["earthquake"] = [float(F[6 * i, 5]), float(F[6 * i + 1, 6])]
        if node["support"]:
            node["reactions"] = reactions[idx].tolist()
        else:
            reactions[idx] = 0.0
    balance = _balance(nodes, F, reactions)
    for bar, (dof, k, t, fe) in zip(bars, elements):
        bar["actions"] = (k @ (t @ U[dof]) - fe).tolist()
        bar["envelope"] = _envelopes(bar, cases)
    if reference:
        for k, axis in enumerate(("x", "y")):
            prev = 0.0
            z0 = min(n["xyz"][2] for n in nodes)
            for floor in floors:
                delta = U[np.array(floor["ids"]) * 6 + k, k + 5]
                mean = float(delta @ floor["shares"])
                floor[axis] = dict(
                    displacement=mean,
                    edge=float(max(abs(delta))),
                    drift=0.75 * site["r" + axis] * abs(mean - prev) / (floor["z"] - z0),
                )
                prev = mean
                z0 = floor["z"]
                if floor[axis]["drift"] > 0.02:
                    model["warnings"].append(f"Deriva media >2 % · {axis.upper()} · cota {z0:g}")
    model["result"] = dict(
        active=active,
        interfaces=interfaces,
        modal=modal,
        basis=list(CASES),
        cases={k: v.tolist() for k, v in cases.items()},
        balance=balance,
        totals=(-F[2::6].sum(axis=0)).tolist(),
        floors=floors,
        seismic=reference,
        rigid=rigid,
        beamFactor=beam_factor,
        columnFactor=column_factor,
    )
    if isinstance(K, Assembly):
        model["result"]["sparse"] = K.stats
    if dynamic and site:
        result = model["result"]
        try:
            if not modal:
                raise ValueError("No hay modos convergentes con masa XY")
            result["spectrum"] = frame_spectrum.response(
                modal, floors, min(n["xyz"][2] for n in nodes), reference, site
            )
        except ValueError as exc:
            result["spectrumPending"] = str(exc)
            model["warnings"].append("Espectro pendiente · " + str(exc))
        else:
            from . import frame_nec

            result["spectralSite"] = dict(site)
            result["nec"] = frame_nec.evaluate(model, flexibility, (solve_xy, elements, set(panels or ())))
            model["warnings"].extend(result["nec"]["warnings"])
            del flexibility
    if design and model.get("shells") and model.get("input",{}).get("refinement"):
        model["warnings"].append("Armado de láminas pendiente. Este cálculo alternativo requiere su propia verificación de convergencia.")
    elif design and model.get("shells"):
        from . import frame_surface_steel

        model["result"]["surfaceSteel"] = frame_surface_steel.design(model)
    return model
