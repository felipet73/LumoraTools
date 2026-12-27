"""Independent rigid-block transfer trial, mm, kN, kN m.

Resolve all six resultants at each interface on actual crossing locations.
This is an equilibrium and reinforcement screen, not a constitutive model,
a substitute for nodal STM detailing or an alternative capacity approval.
"""

from math import pi
import numpy as np

from . import metal_layout_steel as steel, metal_layout_clash as clash
from . import metal_collector_fit as fit, metal_deviated_ties as clearance

from . import metal_pile_tension as lift
from . import metal_cap_frames as frames
from . import metal_embedded_keys as embedded
from . import metal_shaft_cage as shaft, metal_joint_transfer as joint, metal_surface_transfer as surface

MODES = {"ECONOMY": "Menor área", "COMPACT": "Menos arranques", "RESERVE": "Reserva de sección"}
MU = 0.60


def at(points, forces, origin):
    """Concurrent wrench about origin, with positions in mm."""
    moment = np.cross((np.asarray(points) - origin) / 1000, forces)
    return np.column_stack((forces.sum(1), moment.sum(1)))


def redistribute(a, forces, faces, fy):
    """Alternating projections onto a static steel bound and the original
    equilibrium equations. Retain equilibrated iterates only. No claim of
    elastic compatibility or of ductility under cyclic redistribution.
    """
    n = np.array([v["axis"] for v in faces for b in v["bars"]])
    dirs = np.eye(3)[n]
    cap = np.array([0.75 * min(420, fy) * steel.area(b["db"]) / 1000 for v in faces for b in v["bars"]])

    def norm(f):
        normal = (f * dirs).sum(2)
        shear = f - normal[:, :, None] * dirs
        v = np.linalg.norm(shear, axis=2)
        return normal, shear, v, (np.maximum(normal, 0) + v / MU) / cap

    orig = forces.T.reshape(len(forces.T), -1, 3)
    best = orig.copy()
    peak = norm(orig)[-1].max(1)
    before = peak.copy()
    proj = np.linalg.pinv(a, rcond=1e-10)
    for _ in range(60):
        ids = np.flatnonzero(peak > 0.95)
        if len(ids) == 0:
            break
        trial = best[ids]
        normal, shear, v, dc = norm(trial)
        # Reduce excess on each station, with a small target margin. Apply
        # the null-space part of the change only, so no unbalanced loads.
        excess = np.maximum(0, 1 - 0.93 / np.maximum(dc, 1e-10))
        change = -excess[:, :, None] * (np.maximum(0, normal)[:, :, None] * dirs + shear)
        delta = change.reshape(len(ids), -1).T
        proposal = trial + (delta - proj @ (a @ delta)).T.reshape(trial.shape)
        updated = norm(proposal)[-1].max(1)
        improve = updated < peak[ids] - 1e-9
        if not improve.any():
            break
        best[ids[improve]] = proposal[improve]
        peak[ids[improve]] = updated[improve]
    return best.reshape(len(best), -1).T, dict(
        before=float(before.max()), after=float(peak.max()), changed=int((peak < before).sum())
    )


def block_field(centers, loads, faces, fy=None):
    """Area-weighted compatible spring distribution, rigid bodies in 3D.
    A positive force acts on the first block and its opposite on the second.
    No artificial reactions on an unrestrained cap.
    """
    m = len(centers)
    count = sum(len(v["bars"]) for v in faces)
    if count == 0:
        if m != 1 or np.max(abs(loads)) > 1e-6:
            raise ValueError("Falta continuidad de armadura entre bloques.")
        return [], float(np.max(abs(loads))), None
    mat = np.zeros((m, 6, count, 3))
    weight = []
    cursor = 0
    free = True
    for face in faces:
        end = cursor + len(face["bars"])
        for k, cell in enumerate(face["ends"]):
            if cell is None:
                free = False
                continue
            arm = (np.array(face["xyz"]) - centers[cell]) / 1000
            unit = np.eye(3) * (1 - 2 * k)
            mat[cell, :3, cursor:end] = unit[:, None, :]
            mat[cell, 3:, cursor:end] = np.cross(arm[:, None, :], unit).transpose(2, 0, 1)
        weight.extend(steel.area(b["db"]) for b in face["bars"])
        cursor = end
    a = mat.reshape(6 * m, -1)
    rhs = -loads.reshape(len(loads), -1).T
    w = np.repeat(np.sqrt(weight), 3)
    aw = a * w
    u, _, rank, _ = np.linalg.lstsq(aw @ aw.T, rhs, rcond=1e-11)
    forces = w[:, None] * (aw.T @ u)
    change = None
    if fy:
        forces, change = redistribute(a, forces, faces, fy)
    error = float(abs(a @ forces - rhs).max())
    if rank < 6 * (m - int(free)) or not np.isfinite(error) or error > 1e-6:
        raise ValueError("La trayectoria reforzada tiene un mecanismo o un desequilibrio.")
    return (
        np.split(
            forces.T.reshape(len(loads), -1, 3), np.cumsum([len(v["bars"]) for v in faces])[:-1], axis=1
        ),
        error,
        change,
    )


def review(face, force, cases, r):
    """Resolve the normal force and the full tangential vector per location.
    No favorable clamping. Concrete compression and shear are gross screens.
    """
    ax = face["axis"]
    fc, fy = (r["assumptions"][k] for k in ("fcMPa", "fyMPa"))
    n = face["sign"] * force[:, :, ax]
    v = np.linalg.norm(np.delete(force, ax, axis=2), axis=2)
    demand = np.maximum(n, 0) + v / MU
    area = np.array([steel.area(b["db"]) for b in face["bars"]])
    cap = 0.75 * min(fy, 420) * area / 1000
    ratios = demand / cap
    i, j = np.unravel_index(ratios.argmax(), ratios.shape)
    shear = v.sum(1) * 1000 / (0.75 * min(0.2 * fc, 5.5) * face["gross"])
    bearing = np.maximum(-n, 0).sum(1) * 1000 / (0.75 * 0.85 * 0.60 * fc * face["gross"])
    tension = np.maximum(n, 0).sum(1)
    ref = demand.sum(1)
    loc = face["xyz"]
    wrench = at(loc, force, np.array(face["origin"]))
    critical = int(np.maximum.reduce([ratios.max(1), shear, bearing]).argmax())
    return dict(
        byCase=np.maximum.reduce([ratios.max(1), shear, bearing]).tolist(),
        name=face["name"],
        axis=int(ax),
        ends=face["ends"],
        xyz=np.asarray(loc).tolist(),
        origin=face["origin"],
        sign=face["sign"],
        ids=[b["id"] for b in face["bars"]],
        bar=face["bars"][j]["id"],
        areaMM2=float(area.sum()),
        requiredMM2=float(ref.max() * 1000 / (0.75 * min(fy, 420))),
        shearDC=float(shear.max()),
        bearingDC=float(bearing.max()),
        steelDC=float(ratios[i, j]),
        dc=float(max(shear.max(), bearing.max(), ratios[i, j])),
        case=cases[critical],
        tensionKN=float(tension.max()),
        shearKN=float(v.sum(1).max()),
        steelCase=cases[i],
        steelKN=float(max(n[i, j], 0)),
        frictionKN=float(v[i, j] / MU),
        capacityKN=float(cap[j]),
        net=wrench[critical].tolist(),
        forces=force[critical].tolist(),
        grossMM2=face["gross"],
    )


def divisions(r, axis):
    """Only cut in clear corridors, never through a support or a shaft."""
    g = r["layout"]
    half = g["cap"][axis + 2] / 2
    mid = g["cap"][axis]
    regions = []
    for name, host in g["supports"].items():
        center = r["ref"][name]["xy"][axis] + host["offset"][axis]
        w = host["size"][axis] / 2
        regions.append((center - w, center + w))
    radius = r["pileD"] / 2
    regions.extend((p[axis] - radius, p[axis] + radius) for p in g["piles"])
    cuts = [mid - half]
    high = None
    for a, b in sorted(regions):
        if high is not None and a > high + 1:
            cuts.append((high + a) / 2)
        high = b if high is None else max(b, high)
    if len(cuts) > 6:
        cuts = [cuts[i] for i in np.linspace(0, len(cuts) - 1, 6).round().astype(int)]
    return cuts + [mid + half]


def cap_field(r, xyz, p, gravity, cases, bars):
    g = r["layout"]
    h = g["cap"][4]
    bound = [divisions(r, j) for j in range(2)]
    shape = tuple(len(v) - 1 for v in bound)
    nx, ny = shape
    loads = np.zeros((len(cases), nx * ny, 6))
    centers = []
    faces = []
    index = np.array([np.searchsorted(b[1:-1], xyz[:, j], side="right") for j, b in enumerate(bound)])
    cells = index[0] * ny + index[1]
    cells[gravity] = -1
    for i, j in np.ndindex(shape):
        cell = i * ny + j
        lo = np.array([bound[0][i], bound[1][j]])
        hi = np.array([bound[0][i + 1], bound[1][j + 1]])
        pos = np.r_[(lo + hi) / 2, -h / 2]
        centers.append(pos)
        ids = cells == cell
        loads[:, cell] = at(xyz[ids], p[:, ids], pos)
        loads[:, cell, :3] += p[:, gravity] * np.prod(hi - lo) / np.prod(g["cap"][2:4])
        for k in range(2):
            if (i, j)[k] == shape[k] - 1:
                continue
            cross = 1 - k
            mesh = next(m for m in r["steel"]["mats"] if m["axis"] == "XY"[k])
            row = []
            pts = []
            for b in bars:
                if b["kind"] != "M" + "XY"[k] or b["conflict"]:
                    continue
                loc = b["points"][0].copy()
                if not lo[cross] <= loc[cross] < hi[cross]:
                    continue
                a, z = sorted(pt[k] for pt in b["points"])
                ld = (
                    b["ld"]
                    if "ld" in b
                    else next(f["ld"] for f in mesh["faces"] if abs(f["z"] - loc[2]) < 1e-4)
                )
                if min(hi[k] - a, z - hi[k]) + 1e-6 < ld:
                    continue
                loc[k] = float(hi[k])
                row.append(b)
                pts.append(loc)
            if not row:
                raise ValueError("Sin malla desarrollada a ambos lados del corte " + "XY"[k] + ".")
            center = pos.copy()
            center[k] = hi[k]
            faces.append(
                dict(
                    name=f"{'XY'[k]} · {cell + 1}–{cell + (ny if k == 0 else 1) + 1}",
                    ends=[cell, cell + (ny if k == 0 else 1)],
                    sign=1,
                    axis=k,
                    bars=row,
                    xyz=pts,
                    origin=center.tolist(),
                    gross=float((hi[cross] - lo[cross]) * h),
                )
            )
    forces, error, change = block_field(centers, loads, faces, r["assumptions"]["fyMPa"])
    reviews = [review(t, f, cases, r) for t, f in zip(faces, forces)]
    return dict(
        redistribution=change,
        faces=reviews,
        residual=error,
        centers=np.array(centers).tolist(),
        cells=cells.tolist(),
        cuts=bound,
        peak=max((f["dc"] for f in reviews), default=None),
    )


def horizontal(r, origin, bars, name, gross, wrench, cases, sign):
    if not bars or any(b["conflict"] for b in bars):
        raise ValueError(name + " · faltan barras continuas en la interfaz.")
    loc = [[*b["points"][0][:2], origin[2]] for b in bars]
    face = dict(name=name, ends=[0, None], sign=sign, axis=2, bars=bars, xyz=loc, origin=origin, gross=gross)
    forces, error, _ = block_field([np.array(origin)], wrench[:, None, :], [face])
    row = review(face, forces[0], cases, r)
    row.update(residual=error)
    return row


def clear_mask(check, paths, d):
    """The path remains valid along the full finite segment, including its ends."""
    low, high = paths.min((0, 1)), paths.max((0, 1))
    solids = check.local(np.array([low, high]), d / 2 + 70)
    return np.hstack(
        [check.clear(items, d / 2, solids) for items in np.array_split(paths, 1 + len(paths) // 90)]
    )


def trial_bar(uid, kind, name, d, path, ld):
    length = float(np.linalg.norm(np.subtract(*path)))
    return dict(
        id=uid,
        kind=kind,
        owner=name,
        db=d,
        points=path.tolist(),
        ld=ld,
        kg=length * steel.area(d) * steel.DENSITY,
        lengthMM=length,
        conflict=False,
    )


def add_starters(r, rows, index, target, mode, check):
    """Additional straight dowels in concentric diametrically opposed pairs.
    Keep the original cap-side development and reserve the full trial length
    below the shaft interface. The foundation drawing may show only a stub.
    """
    data = r["assumptions"]
    fy, fc = data["fyMPa"], data["fcMPa"]
    name = f"Pilote {index + 1}"
    cap = r["layout"]["cap"][4]
    center = np.array(r["layout"]["piles"][index])
    original = np.array([b["points"][0][:2] for b in rows]) - center
    existing = np.array([b["db"] for b in rows])
    cover = max(75, data["coverMM"])
    room = r["pileD"] / 2 - cover - r["seismic"]["starters"][name]["link"]
    # Preserve the cb implicit in each initial length, without claiming Ktr.
    minimum = 2 * fy * existing**2 / (1.1 * np.sqrt(fc) * np.array([b["points"][-1][2] + cap for b in rows]))
    alternatives = []
    choices = [(20, 66), (20, 70), (18, 60), (22, 75), (25, 82), (28, 92)]
    if mode == "COMPACT":
        choices = [(25, 82), (22, 75), (20, 70), (20, 66), (18, 60)]
    for d, pitch in choices:
        ld = steel.development(d, fy, fc, pitch / 2)
        if ld > cap - cover or (r["pileLength"] > 0 and ld + cover > r["pileLength"]):
            continue
        # Keep the search bounded on larger shafts.
        rad = np.arange(int(pitch / 2) + 1, room - d / 2, max(2, round(room / 220)))
        theta = np.radians(np.arange(180))
        if not len(rad):
            continue
        # Prune rings in radial bands already occupied by the primary cage.
        offsets = np.column_stack((np.cos(theta), np.sin(theta)))
        v = (rad[:, None, None] * offsets).reshape(-1, 2)
        gap = np.maximum.reduce(
            [
                minimum,
                (d + existing) / 2 + np.maximum(41, 1.5 * np.maximum(d, existing)),
                np.full_like(minimum, pitch),
            ]
        )
        good = np.ones(len(v), bool)
        for loc, distance in zip(original, gap):
            good &= ((v - loc) ** 2).sum(1) >= distance**2
            good &= ((v + loc) ** 2).sum(1) >= distance**2
        v = v[good]
        if not len(v):
            continue
        options = np.tile(np.c_[np.vstack((v, -v)) + center, np.zeros(2 * len(v))][:, None], (1, 2, 1))
        options[:, :, 2] = [-cap - ld, -cap + ld]
        ok = clear_mask(check, options, d).reshape(2, -1).all(0)
        v = v[ok]
        options = options.reshape(2, -1, 2, 3)[:, ok]
        if not len(v):
            continue
        mid = np.array([[[*center, -cap - ld], [*center, -cap + ld]]])
        central = (np.linalg.norm(original, axis=1) >= gap).all() and clear_mask(check, mid, d)[0]
        if central:
            mask = np.linalg.norm(v, axis=1) >= pitch
            options = options[:, mask]
            v = v[mask]
        need = max(0, int(np.ceil((target / steel.area(d) - int(central)) / 2)))
        best = []
        theta = np.arctan2(v[:, 1], v[:, 0])
        density = (
            (np.minimum(((v[:, None, :] - v) ** 2).sum(2), ((v[:, None, :] + v) ** 2).sum(2)) < pitch**2).sum(
                1
            )
            if len(v) < 1800
            else 0
        )
        for phase in np.linspace(0, pi, 18, endpoint=False) if need else ():
            pick = []
            keep = np.ones(len(v), bool)
            for i in np.argsort(
                density * 0.4 - np.linalg.norm(v, axis=1) + 12 * np.sin(10 * theta + phase * 2)
            ):
                if not keep[i]:
                    continue
                pick.append(i)
                if len(pick) >= need:
                    break
                keep &= (((v - v[i]) ** 2).sum(1) >= pitch**2) & (((v + v[i]) ** 2).sum(1) >= pitch**2)
            if len(pick) > len(best):
                best = pick
            if len(best) >= need:
                break
        lines = options[:, best].reshape(-1, 2, 3)
        if central:
            lines = np.vstack((lines, mid))
        added = [
            trial_bar(f"D{index + 1}-{k + 1}", "START", name, d, line, ld) for k, line in enumerate(lines)
        ]
        provided = len(added) * steel.area(d)
        goals = (len(added), provided) if mode == "COMPACT" else (provided, len(added))
        alternatives.append(((max(0, target - provided), *goals), added))
        if provided >= target and (mode == "COMPACT" or provided <= target * 1.02):
            break
    return min(alternatives, key=lambda v: v[0])[1] if alternatives else []


def check_development(r, existing, added):
    """Recheck cb against the assembled cage. Ktr = 0. The modeled length
    outside the cap remains conditional on the actual shaft and splice."""
    if not added:
        return
    cap = r["layout"]["cap"]
    cover = max(75, r["assumptions"]["coverMM"])
    vertical = steel.verticals(existing + added)[:, :2]
    for i, b in enumerate(added, len(vertical) - len(added)):
        d = b["db"]
        xy = vertical[i]
        center = r["layout"]["piles"][int(b["owner"].split()[-1]) - 1]
        edge = min(
            np.min(np.array(cap[2:4]) / 2 - abs(xy - cap[:2])), r["pileD"] / 2 - np.linalg.norm(xy - center)
        )
        distance = np.linalg.norm(vertical - xy, axis=1)
        distance[i] = np.inf
        cb = min(edge, distance.min() / 2)
        if cb <= 0 or edge < cover + d / 2:
            raise ValueError(b["owner"] + " · recubrimiento insuficiente en la trayectoria.")
        ld = steel.development(d, r["assumptions"]["fyMPa"], r["assumptions"]["fcMPa"], cb)
        lengths = [-cap[4] - b["points"][0][2], b["points"][1][2] + cap[4]]
        if (
            min(lengths) < ld
            or lengths[1] + cover > cap[4]
            or (r["pileLength"] > 0 and lengths[0] + cover > r["pileLength"])
        ):
            raise ValueError(b["owner"] + " · desarrollo insuficiente con el armado definitivo.")
        b.update(cbMM=float(cb), requiredLdMM=ld)


def validate(g):
    if "ribPlan" in g and "pileTie" not in g:
        raise ValueError("La optimización requiere camisas de pilote.")
    if "contactMesh" in g:
        from .metal_jacket_contact import MESH

        plan = g["contactMesh"]
        if (
            "jacketFit" not in g
            or not isinstance(plan, dict)
            or plan.keys() != g["supports"].keys()
            or any(not isinstance(v, str) or v not in MESH for v in plan.values())
        ):
            raise ValueError("Revisa la discretización del contacto por apoyo.")
    if "jacketFit" in g and "pileTie" not in g:
        raise ValueError("La holgura requiere tirantes de camisa.")
    if "pileTie" in g:
        lift.validate(g)
    if "capFrame" in g:
        frames.validate(g)
    if "embedded" in g:
        embedded.validate(g)
    if "surface" in g:
        surface.validate(g)
    if "joint" in g:
        joint.validate(g)
    if "angleGoal" in g:
        from .metal_collector_angles import TARGETS

        if g["angleGoal"] not in tuple(TARGETS):
            raise ValueError("Objetivo angular inválido.")
    if "shaft" in g:
        shaft.validate(g)
    plans = g.get("pathway")
    if (
        "tuning" not in g
        or not isinstance(plans, list)
        or len(plans) != len(g["piles"])
        or any(item not in tuple(MODES) for item in plans)
    ):
        raise ValueError("Indica una estrategia de armado por pilote y ajusta antes los colectores.")


def starter_trial(r, rows, index, w, cases, mode, check):
    name = f"Pilote {index + 1}"
    center = [*r["layout"]["piles"][index], -r["layout"]["cap"][4]]
    gross = steel.area(r["pileD"])

    def evaluate(group):
        return horizontal(r, center, group, name, gross, w, cases, 1)

    initial = evaluate(rows)
    spec = r["seismic"]["starters"][name]
    target = initial["requiredMM2"] * (1.08 if mode == "RESERVE" else 1)
    result = initial
    omit = []
    new = []
    if initial["steelDC"] > 1 or target > initial["areaMM2"]:
        # Retain the outer cage. Any replacement of the interior is virtual.
        inside = spec.get("inner")
        inner = (
            sorted(rows, key=lambda b: np.linalg.norm(np.subtract(b["points"][0][:2], center[:2])))[
                : inside["count"]
            ]
            if inside
            else []
        )
        if inside and any(b["db"] != inside["db"] for b in inner):
            raise ValueError(name + " · no se pudo identificar el núcleo original.")
        outer = [b for b in rows if b not in inner]
        if not outer:
            raise ValueError(name + " · falta la corona de arranques.")
        missing = max(0, target - sum(steel.area(b["db"]) for b in outer))
        extra = add_starters(r, outer, index, missing, mode, check)
        if extra:
            trial = evaluate(outer + extra)
            if trial["steelDC"] < initial["steelDC"]:
                result = trial
                omit = [v["id"] for v in inner]
                new = extra
    result.update(
        before=initial["steelDC"],
        removed=omit,
        added=len(new),
        mode=MODES[mode],
        db=new[0]["db"] if new else 0,
        ldMM=new[0]["ld"] if new else None,
        shaftPending=True,
        goalMM2=target,
        shortMM2=max(0, target - result["areaMM2"]),
    )
    return result, new


def pickup(r, bars, blocks, xyz, p, cases, nodes):
    rows = []
    for a, k, c, b in blocks:
        name = nodes[a[0]]["owner"]
        host = r["layout"]["supports"][name]
        edge = r["steel"]["route"]["edge"][name]
        origin = [*np.add(r["ref"][name]["xy"], host["offset"]), 0]
        # The embedded anchors enter below the joint. Do not apply them again
        # on the pedestal. Contact, key forces and stem weight cross z=0.
        ids = k + c + b
        wrench = at(xyz[ids], p[:, ids], np.array(origin))
        local = [v for v in bars if v["owner"] == name]
        longs = [v for v in local if v["kind"] == "LONG" and v["points"][0][2] < 0 < v["points"][-1][2]]
        row = horizontal(r, origin, longs, name, float(np.prod(host["size"])), wrench, cases, -1)
        feed = []
        for loc in a + k:
            idx = nodes[loc]["index"]
            pin = loc in a
            group = [
                v
                for v in local
                if (
                    v["kind"] == "PIN" and v["anchor"] == idx
                    if pin
                    else v["kind"] == "COLLAR" and v["key"] == idx
                )
            ]
            if not group or any(v["conflict"] for v in group) or (pin and len(group) != 2):
                raise ValueError(name + " · falta el refuerzo físico de entrada.")
            if pin:
                cut = group[0]["cut"]
                demand = np.maximum(0, p[:, loc, 2])
                capacity = cut["capacityKN"]
                geometry = cut["geometryDC"]
            else:
                collar = edge["collars"][idx - 1]
                if collar["count"] != len(group):
                    raise ValueError(name + " · comprobar todos los cercos activos de la llave.")
                demand = np.abs(p[:, loc, :2]).sum(1)
                capacity = collar["capacityKN"]
                geometry = 0
            i = int(demand.argmax())
            feed.append(
                dict(
                    node=loc,
                    kind=nodes[loc]["kind"],
                    index=idx,
                    ids=[v["id"] for v in group],
                    dc=float(max(geometry, demand[i] / capacity)),
                    case=cases[i],
                    byCase=np.maximum(geometry, demand / capacity).tolist(),
                    capacityKN=capacity,
                    demandKN=float(demand[i]),
                    geometryDC=geometry,
                )
            )
        checks = {
            label: v for label, v in r["supports"][name]["checks"].items() if label not in edge["references"]
        }
        row.update(
            entries=feed,
            limits=edge["limits"],
            hardware=checks,
            transferDC=max(
                row["dc"], edge["peak"], max(v["dc"] for v in feed), max(v["ratio"] for v in checks.values())
            ),
        )
        rows.append(row)
    return rows


def trace_references(r, supports, field, piles, cases):
    """Follow the actual load state of each exceeded reference. A local
    increment and a simultaneous state must never be mixed by suffix."""
    trace = []
    for row in supports:
        owner = row["name"]
        for label, reference in r["steel"]["route"]["edge"][owner]["references"].items():
            if reference["ratio"] <= 1:
                continue
            name = reference["case"]
            scoped = owner + " · " + name
            candidates = [i for i, key in enumerate(cases) if key in (name, scoped)]
            item = dict(owner=owner, control=label, case=name, reference=reference["ratio"], resolved=False)
            if len(candidates) == 1:
                i = candidates[0]
                entry = max(row["entries"], key=lambda e: e["byCase"][i])
                pile = max(piles, key=lambda e: e["byCase"][i])
                face = max(field["faces"], key=lambda e: e["byCase"][i], default=None)
                item.update(
                    state=i,
                    entry=entry["kind"] + " " + str(entry["index"]),
                    entryDC=entry["byCase"][i],
                    jointDC=row["byCase"][i],
                    cut=face["name"] if face else None,
                    cutDC=face["byCase"][i] if face else None,
                    pile=pile["name"],
                    pileDC=pile["byCase"][i],
                )
            trace.append(item)
    return trace


def design(r, nodes, blocks, bottom, gravity, P, cases, trial):
    g = r["layout"]
    validate(g)
    xyz = np.array([n["xyz"] for n in nodes])
    p = P / 1000
    bars = fit.shifted(r["steel"]["bars"], trial["changes"])
    if len(set(b["id"] for b in bars)) != len(bars) or not np.isfinite(p).all():
        raise ValueError("Verifica cargas e identificadores de la trayectoria.")
    supports = pickup(r, bars, blocks, xyz, p, cases, nodes)
    field = cap_field(r, xyz, p, gravity, cases, bars)
    new = []
    retired = set()
    piles = []
    for i, ind in enumerate(bottom):
        name = f"Pilote {i + 1}"
        rows = [b for b in bars if b["kind"] == "START" and b["owner"] == name]
        # The secondary trials occupy space, but are not added to the
        # capacity of this independent load path.
        core = r["seismic"]["starters"][name].get("inner")
        omit = set()
        if core:
            omit = {
                b["id"]
                for b in sorted(
                    rows, key=lambda b: np.linalg.norm(np.subtract(b["points"][0][:2], xyz[ind, :2]))
                )[: core["count"]]
            }
        keep = [b for b in bars if b["id"] not in retired | omit]
        check = clearance.Clearance(dict(r, steel=dict(bars=keep + trial["bars"] + new)))
        wrench = at(xyz[[ind]], p[:, [ind]], xyz[ind])
        row, extra = starter_trial(r, rows, i, wrench, cases, g["pathway"][i], check)
        new.extend(extra)
        retired.update(row["removed"])
        piles.append(row)
    actual = [b for b in bars if b["id"] not in retired]
    check_development(r, actual, new)
    base = actual + trial["bars"] + new
    cage = shaft.design(r, piles, base, p[:, bottom], cases)
    all_bars = [shaft.extend(b, cage["details"]) for b in base] + cage["bars"]
    junction = joint.design(r, all_bars, supports, nodes, blocks, p, cases)
    all_bars.extend(junction["bars"])
    cracks = surface.design(r, all_bars, nodes, blocks, bottom, p, cases, junction, field, piles, cage)
    frame_bars = list(all_bars)
    all_bars.extend(cracks["bars"])
    inserts = embedded.design(r, nodes, blocks, p, cases, cracks) if "embedded" in g else None
    if len(set(b["id"] for b in all_bars)) != len(all_bars):
        raise ValueError("Identificadores de armado repetidos.")
    seats = {frozenset([v["id"][:-1], v["id"]]) for v in trial["bars"] if v["kind"] == "HEAD"}
    seats.update(surface.seats(cracks["bars"]))
    hits = [v for v in clash.audit(all_bars, *clash.obstacles(r)) if frozenset([v["a"], v["b"]]) not in seats]
    if hits:
        raise ValueError(
            f"Trayectoria descartada por {len(hits)} interferencias. {hits[0]['a']} / {hits[0]['b']}"
        )
    baseline = max(v["before"] for v in piles)
    pile = max(v["steelDC"] for v in piles)
    worst = max(supports + piles + field["faces"], key=lambda v: v.get("transferDC", v["dc"]))
    peak = worst.get("transferDC", worst["dc"])
    proof = r["seismic"]["proof"]

    def pack(v):
        keys = "name dc case transferDC limits steelDC before added db ldMM shortMM2 mode steelCase"
        return {k: v[k] for k in keys.split() if k in v}

    tag = set(g["pathway"])
    from . import metal_collector_angles

    trace = trace_references(r, supports, field, piles, cases)
    metal_collector_angles.trace(trace, trial, P)
    surface.trace(cracks, trace)
    if inserts:
        embedded.trace(inserts, trace)
    frame = (
        frames.design(r, frame_bars, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, trace)
        if "capFrame" in g
        else None
    )
    tied = (
        lift.design(
            r, frame_bars, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, trace, frame
        )
        if "pileTie" in g
        else None
    )
    by_owner = {v["name"]: v for v in junction["rows"]}
    for item in trace:
        if "state" in item:
            index = item["state"]
            section = by_owner[item["owner"]]
            item.update(jointBefore=section["before"][index], jointTrial=section["after"][index])
            forces = np.linalg.norm(p[index, bottom], axis=1)
            ratios = forces / np.array([v["faceKN"] for v in cage["rows"]])
            j = int(ratios.argmax())
            item.update(nodePile=piles[j]["name"], nodeDC=float(ratios[j]))
    for f in [*supports, *piles, *field["faces"]]:
        f.pop("byCase")
        for v in f.get("entries", []):
            v.pop("byCase")
    summary = dict(
        checks=trace,
        mode=MODES[next(iter(tag))] if len(tag) == 1 else "Mixto",
        cases=len(cases),
        blocks=len(field["centers"]),
        faces=len(field["faces"]),
        anchors=sum(len(a) for a, *_ in blocks),
        keys=sum(len(k) for _, k, *_ in blocks),
        before=baseline,
        pileDC=pile,
        peak=peak,
        critical=worst["name"],
        added=len(new),
        removed=len(retired),
        pairs=len(hits),
        kg=sum(v["kg"] for v in new),
        removedKg=sum(v["kg"] for v in bars if v["id"] in retired),
        capDC=field["peak"],
        distribution=field["redistribution"],
        residual=max(field["residual"], *(v["residual"] for v in supports + piles)),
        failed=sum(v.get("transferDC", v["dc"]) > 1 for v in supports + piles + field["faces"]),
        references=len(trace),
        supportDC=max(v["transferDC"] for v in supports),
        supports=list(map(pack, supports)),
        piles=list(map(pack, piles)),
        pendingFaces=proof["transfer"]["pending"],
        pendingShafts=cage["summary"]["pending"],
        shaft=cage["summary"],
        junction=junction["summary"],
        surface=cracks["summary"],
        **({"pileTie": tied["summary"]} if tied else {}),
        **({"capFrame": frame["summary"]} if frame else {}),
        **({"embedded": inserts["summary"]} if inserts else {}),
        approved=False,
    )
    return dict(
        summary=summary,
        field=field,
        supports=supports,
        piles=piles,
        bars=new,
        retired=sorted(retired),
        shaft=cage,
        junction=junction,
        surface=cracks,
        **({"pileTie": tied} if tied else {}),
        **({"capFrame": frame} if frame else {}),
        **({"embedded": inserts} if inserts else {}),
    )


def rank(q):
    info = q["pathway"]
    return (
        info["failed"],
        info["shaft"]["failed"],
        info["junction"]["failed"],
        info.get("embedded", {}).get("failed", 0),
        info["surface"]["missing"],
        info["surface"]["failed"],
        sum(bool(v["limits"]) for v in info["supports"]),
        q["blocked"],
        info["surface"]["peak"] if info["surface"]["peak"] is not None else float("inf"),
        info["peak"],
        info["junction"]["dc"],
        info["kg"] + info["shaft"]["kg"] + info["junction"]["kg"] + info["surface"]["kg"],
    )
