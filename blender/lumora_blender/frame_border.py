"""Replay the outer Dirichlet data of a second, independently solved building.

No remote stiffness is inferred from local reactions. Basis cases are combined
only after applying the signed factors of the current building.
"""

import numpy as np

from . import frame_benchmark, frame_exchange, frame_refine, frame_transfer


def reference(model):
    study = model.get("comparison", {})
    if not study.get("reports"):
        return dict(reason="Compara la revisión con OpenSees, ETABS o SAP2000 para verificar el borde")
    if study.get("revision") != frame_exchange.revision(model):
        return dict(reason="La comparación de borde corresponde a otra revisión")
    report = next(
        (r for r in study["reports"] if frame_benchmark.owner(r["source"]) != "Otro"),
        None,
    )
    if not report:
        return dict(reason="Falta una solución independiente identificada")
    basis = model["result"]["basis"]
    active = frame_benchmark.active_cases(model)
    if not active:
        return dict(reason="Faltan casos activos para contrastar el borde")
    ids = {n["id"]: i for i, n in enumerate(model["nodes"])}
    u = np.zeros((len(ids), 6, len(basis)))
    u[:, :, [basis.index(c) for c in active]] = np.nan
    for case, kind, key, _, v in report["observations"]:
        if kind == "displacement" and case in active:
            u[ids[key], :, basis.index(case)] = v
    return dict(source=report["source"], revision=study["revision"], active=active, u=u)


def sample(boundary, p, axes, points, motion):
    """Fit a local bilinear/linear polynomial to verified nodal results.

    Independent of Boundary.interpolate, including member search, orientation
    and rigid offsets. Do not extrapolate through an opening.
    """
    name = p["name"]
    if len(axes) == 2:
        ids = np.array([c["nodes"] for c in boundary.shells[name]])
    else:
        ids = np.array([[b["i"], b["j"]] for b in boundary.bars[name]])
    xyz = boundary.xyz[ids]
    coords = xyz[:, :, axes]
    lo, hi = coords.min(axis=1), coords.max(axis=1)
    values = []
    for point in points:
        x = point[axes]
        found = np.flatnonzero(((lo <= x + 1e-8) & (hi >= x - 1e-8)).all(axis=1))
        if not len(found):
            raise ValueError("Sin celda exterior en " + name)
        j = found[-1]
        local = (coords[j] - x) / (hi[j] - lo[j])
        terms = [np.ones(len(local)), *local.T]
        if len(axes) == 2:
            terms.append(local.prod(axis=1))
        w = np.linalg.solve(np.array(terms), np.eye(len(local))[0])
        data = motion[ids[j]]
        used = abs(w) > 1e-10
        if not np.isfinite(data[used]).all():
            raise ValueError("Faltan desplazamientos o giros de borde en " + name)
        value = np.einsum("i,ijk->jk", w[used], data[used])
        value[:3] += np.cross(value[3:].T, point - w @ xyz[j]).T
        values.append(value)
    return np.array(values)


def trace(boundary, members, edges, xyz, fixed, grid):
    external = boundary.external
    if "reason" in external:
        grid["border"] = dict(external, passed=False)
        return
    record = {key: val for key, val in external.items() if key != "u"}
    grid["border"] = record
    other = {}
    try:
        for p, axes, _ in members:
            keys = sorted(edges[p["name"]])
            if not keys:
                continue
            data = sample(boundary, p, axes, xyz[keys], external["u"])
            for j, value in zip(keys, data):
                if j in other and not np.allclose(other[j], value, atol=1e-10, rtol=1e-7):
                    raise ValueError("Trazas incompatibles en el borde de " + p["name"])
                other[j] = value
        if other.keys() != fixed.keys():
            raise ValueError("Contorno externo incompleto")
    except (ValueError, np.linalg.LinAlgError) as exc:
        record.update(reason=str(exc), passed=False)
        return
    grid["otherTrace"] = other


def check(m, grid, xyz, fixed, u, alternate):
    """Check translations and rotations at every perimeter node and the
    displacement change in the local volume, for every design combination.
    """
    opts = m["result"]["refinement"]
    tol = opts["percent"] / 100
    cases = frame_refine._factors(m)
    coeff = np.array(list(cases.values())).T
    keys = list(fixed)
    a = np.array(list(fixed.values())) @ coeff
    b = np.array([grid["otherTrace"][i] for i in keys]) @ coeff
    length = max(float(np.linalg.norm(np.ptp(xyz[keys], axis=0))) / 2, 1e-8)
    delta = abs(a - b)
    # Compare rotations by the motion they imply at the peripheral radius.
    floor = opts["mm"] / (1000 * tol)
    scales = np.array([floor] * 3 + [floor / length] * 3)[:, None]
    ratio = delta / np.maximum(np.maximum(abs(a), abs(b)), scales)
    j, k, c = np.unravel_index(ratio.argmax(), ratio.shape)
    # Reduce in blocks to bound temporary memory on large runs.
    solid_error = peak = 0.
    for i in range(0, len(u), 1024):
        x = u[i:i+1024] @ coeff
        y = alternate[i:i+1024] @ coeff
        peak = max(peak, float(abs(x-y).max()))
        solid_error = max(solid_error, float((abs(x-y) / np.maximum(np.maximum(abs(x), abs(y)), floor)).max()))
    grid["border"].update(
        nodes=len(keys), cases=len(cases), component=("X","Y","Z","RX","RY","RZ")[k],
        case=list(cases)[c], pointM=xyz[keys[j]].tolist(), radiusM=length,
        deltaMm=float(1000 * delta[:, :3].max()), deltaRad=float(delta[:, 3:].max()),
        boundaryError=float(ratio.max()), coreMm=1000 * peak, coreError=solid_error,
    )


def finish(grid, factors, tol, floor, alternate):
    report = grid["border"]
    change = frame_transfer.difference(grid["balanced"], alternate, list(factors), tol, floor)
    worst = max(report["boundaryError"], report["coreError"], change["error"])
    report.update(transfer=change, error=worst, passed=bool(worst <= tol))
    if not report["passed"]:
        report["reason"] = "Diferencias con el contorno independiente · " + report["source"]
