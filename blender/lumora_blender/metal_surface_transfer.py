"""Supplemental reinforcement across projected failure surfaces, mm, MPa and kN.

Trial only. No additive concrete resistance and no replacement of the code
references. Bearing heads are envelopes, not a qualified commercial detail.
"""

from math import ceil, sqrt
import numpy as np
from . import metal_layout_steel as steel, metal_deviated_ties as clearance

DEFAULTS = {"TORSION": "X_FIRST", "SHEAR": "Y_FIRST", "ECONOMY": "COMPACT"}
GOALS = {"X_FIRST": "Prioridad X", "Y_FIRST": "Prioridad Y", "COMPACT": "Menor diámetro"}


def validate(g):
    modes = g.get("surface")
    if (
        "joint" not in g
        or not isinstance(modes, dict)
        or modes.keys() != g["supports"].keys()
        or any(v not in tuple(GOALS) for v in modes.values())
    ):
        raise ValueError("Indica una estrategia de cruce por apoyo y una ruta de junta.")


def development(db, fc, fy):
    # Preliminary headed bar screen per ACI 318-14 §25.4.4 (normal weight, uncoated).
    return ceil(max(150, 8 * db, 0.19 * fy * db / sqrt(min(40, fc))))


def intercept(key, axis, uv, height):
    """Two mirrored breakouts projected 1:1.5 towards the free edges.
    The lateral aperture is 3 times the forward distance. Depth below the
    tip is limited to 1.5 times that distance. At the meeting of the two
    facets a bar crosses only once. Return signed world coordinates.
    """
    du = abs(uv[:, 0] - key[1 - axis])
    under = np.maximum(0, height - key[4] - uv[:, 1])
    distance = key[2 + axis] / 2 + 25 + np.maximum(du, under) / 1.5
    return key[axis] + np.column_stack((-distance, distance))


def free(check, segments, d, head=False):
    if not len(segments):
        return np.zeros(0, dtype=bool)
    solids = check.local(np.array([segments.min((0, 1)), segments.max((0, 1))]), d / 2 + 90)
    # Reject whole strips before testing against thousands of hook chords.
    x, y, *_ = solids
    groups = np.linalg.norm(x - y, axis=1) > 150
    keep = np.ones(len(segments), bool)
    for mask in (groups, ~groups):
        parts = [v[mask] for v in solids]
        if not len(parts[0]):
            continue
        for ids in np.array_split(np.flatnonzero(keep), 1 + int(keep.sum()) // 100):
            if len(ids):
                keep[ids] = check.clear(segments[ids], d / 2, parts, head=head)
    return keep


def lanes(check, host, ref, axis, db, height, cover, ld, span, refine=False):
    """Straight bars with a circular forged head at each end."""
    q = 1 - axis
    center = ref + host["offset"]
    size = np.asarray(host["size"]) / 2
    head = 2.5 * db
    cover = max(cover, 2 * db)
    margin = cover + head / 2
    reach = min(size[axis] - margin - db, span * size[axis])
    if reach <= ld or margin >= min(size[q], height / 2):
        return
    keys = [np.array([*(ref + k[:2]), *k[2:]]) for k in host["keys"]]
    tip = min(height - k[4] for k in keys)
    step = max(5, ceil(size[q] / 200)) if refine else max(10, ceil(size[q] / 100))
    us = (
        np.arange(-int((size[q] - margin) * 0.74 / step), int((size[q] - margin) * 0.74 / step) + 1) * step
        + center[q]
    )
    zs = np.arange(
        max(margin, tip - 220),
        height - margin + 1e-6,
        max(5, ceil(height / 240))
        if refine
        else max(10 if axis and db == 12 and span in (0.76, 0.78) else 15, ceil(height / 120)),
    )
    uv = np.array(np.meshgrid(us, zs)).reshape(2, -1).T
    ends = center[axis] + np.array([-reach, reach])
    cuts = np.stack([intercept(k, axis, uv, height) for k in keys], 1)
    avail = (cuts - ends) * [1, -1]
    # Require reversible development and reserve the whole pocket plus
    # construction clearance. Account for all other keys of this support.
    valid = avail.min(2) >= ld
    mask = valid.any(1)
    for k in keys:
        mask &= (abs(uv[:, 0] - k[q]) >= k[q + 2] / 2 + 50 + db / 2) | (
            uv[:, 1] <= height - k[4] - 25 - db / 2
        )
    idx = np.flatnonzero(mask)
    if not len(idx):
        return
    lines = np.zeros((len(idx), 2, 3))
    lines[:, :, axis] = ends
    lines[:, :, (q, 2)] = uv[idx, None, :]
    ok = free(check, lines, db)
    idx, lines = idx[ok], lines[ok]
    if not len(idx):
        return
    heads = np.repeat(lines, 2, axis=1).reshape(-1, 2, 3)
    heads[::2, 0, axis] -= db
    heads[1::2, 1, axis] += db
    ok = free(check, heads, head, True).reshape(-1, 2).all(1)
    for j in np.flatnonzero(ok):
        i = idx[j]
        yield dict(
            uv=uv[i],
            cuts=cuts[i],
            valid=valid[i],
            line=lines[j],
            heads=heads[2 * j : 2 * j + 2],
            db=db,
            ld=ld,
        )


def distribute(arms):
    """Unit tensile resultant on the given line of action. No compressive ties."""
    out = np.zeros(len(arms))
    ids = np.arange(len(arms))
    A = np.vstack((np.ones(len(arms)), np.asarray(arms).T / 1000))
    while len(ids):
        f = np.linalg.lstsq(A[:, ids], [1, 0, 0], rcond=1e-10)[0]
        if np.min(f) >= -1e-9:
            out[ids] = np.maximum(0, f)
            if np.max(abs(A @ out - [1, 0, 0])) < 1e-8:
                return out
            break
        ids = np.delete(ids, f.argmin())
    return None


def balance(arms, initial):
    """Try smaller peak shares, retaining only exact nonnegative solutions."""
    best = initial
    low = 1 / len(arms)
    high = float(best.max())
    A = np.vstack((np.ones(len(arms)), arms.T / 1000))
    rhs = np.array([1.0, 0, 0])
    for _ in range(6):
        if high - low < 1e-5:
            break
        bound = (low + high) / 2
        ids = np.arange(len(arms))
        w = np.zeros(len(arms))
        while len(ids):
            x = np.linalg.lstsq(A[:, ids], rhs - A @ w, rcond=1e-10)[0]
            at_limit = (x < 0) | (x > bound)
            if not at_limit.any():
                w[ids] = x
                break
            w[ids[at_limit]] = np.clip(x[at_limit], 0, bound)
            ids = ids[~at_limit]
        if abs(A @ w - rhs).max() < 1e-10:
            best = w
            high = bound
        else:
            low = bound
    return best


def arrange(pool, centers, actions, fy, refine=False):
    """Same rod available to multiple wedges. Reserve simultaneous absolute forces."""
    if not pool:
        return None
    db = pool[0]["db"]
    uv = np.array([b["uv"] for b in pool])
    ok = np.stack([v["valid"] for v in pool])
    cap = 0.75 * min(420, fy) * steel.area(db) / 1000
    best = None
    # Several reproducible packings. Keep clear spacing of four diameters
    # between parallel headed bars, and 27 mm clear between heads.
    dist = max(5 * db, 2.5 * db + 27)
    orders = (
        np.argsort(-uv[:, 1], kind="stable"),
        np.arange(len(pool)),
        np.argsort(np.min(np.linalg.norm(uv[:, None] - centers, axis=2), 1), kind="stable"),
    )
    if refine:
        # Start some packings close to the line of action. Prefer outer
        # lanes in others, so that the centroid can resist reversed moments.
        orders += tuple(
            np.argsort(abs(uv[:, 1] - (centers[:, 1].mean() + z)), kind="stable") for z in (0, 75, 150)
        )
    for order in orders:
        ids = []
        remaining = np.ones(len(pool), bool)
        for i in order:
            if remaining[i]:
                ids.append(i)
                remaining &= ((uv - uv[i]) ** 2).sum(1) >= dist**2
                if len(ids) >= 128:
                    break
        weights = np.zeros((len(centers), len(ids)))
        lost = []
        for k, ctr in enumerate(centers):
            if np.max(abs(actions[:, k])) < 1e-8:
                continue
            mask = ok[ids, k]
            w = distribute(uv[ids][mask] - ctr) if mask.any() else None
            if w is None:
                lost.append(k + 1)
            else:
                weights[k, mask] = w
        refined = weights.copy()
        for k, ctr in enumerate(centers):
            if weights[k].sum() > 0:
                mask = ok[ids, k]
                refined[k, mask] = balance(uv[ids][mask] - ctr, weights[k, mask])
        if (abs(actions) @ refined).max() < (abs(actions) @ weights).max():
            weights = refined
        take = weights.max(0) > 0
        if not take.any():
            continue
        weights = weights[:, take]
        group = [pool[i] for i in np.array(ids)[take]]
        dc = abs(actions) @ weights / cap
        score = (len(lost), float(dc.max()), len(group))
        if best is None or score < best[0]:
            best = score, group, weights, dc, lost
    return best


def transverse(check, host, ref, axis, a, H, action, mode, uid, name, cases, refine=False):
    from .metal_reinforced_path import trial_bar

    fc, fy = a["fcMPa"], a["fyMPa"]
    centers = np.array([[ref[1 - axis] + key[1 - axis], H - key[4] / 2] for key in host["keys"]])
    peak = float(abs(action).sum(1).max())
    options = []
    # A finite search. Do not extrapolate the head model to high strength steel.
    sizes = [
        (12, f) for f in ((0.56, 0.66, 0.72, 0.74, 0.76, 0.78) if axis else (0.76, 0.78, 0.80, 0.84, 0.86))
    ]
    if mode != "COMPACT":
        sizes += [(16, 0.72), (16, 0.80), (20, 0.80)]
    pools = {}
    if peak > 1e-8 and fy <= 420:
        for db, span in sizes:
            ld = development(db, fc, fy)
            pool = list(lanes(check, host, ref, axis, db, H, a["coverMM"], ld, span))
            pools.setdefault(db, []).append(pool)
        if refine:
            for db in pools:
                if db == 20:
                    continue
                ld = development(db, fc, fy)
                for span in (0.74, 0.76) if axis else (0.78, 0.84):
                    pools[db].append(list(lanes(check, host, ref, axis, db, H, a["coverMM"], ld, span, True)))
        for db, pool in [
            (d, b) for d, groups in pools.items() for b in groups + [[v for group in groups for v in group]]
        ]:
            sol = arrange(pool, centers, action, fy, refine)
            if sol is None:
                continue
            (missing, dc, n), group, weights, ratios, lost = sol
            mass = (
                steel.area(db)
                * sum(np.linalg.norm(np.diff(v["line"], axis=0)) + 2 * db * 2.5**2 for v in group)
                * steel.DENSITY
            )
            score = (missing, max(1, dc), db if mode == "COMPACT" else mass, dc)
            options.append((score, sol))
    bars = []
    crossings = []
    record = dict(
        axis="XY"[axis],
        demandKN=peak,
        options=len(options),
        case=None,
        dc=None,
        unbalanced=[],
        count=0,
        db=None,
        capacityKN=0.0,
    )
    if not options:
        lost = (np.flatnonzero(abs(action).max(0) > 1e-8) + 1).tolist()
        record.update(unbalanced=lost, dc=None if lost else 0.0)
        return record, bars, crossings, np.zeros(len(cases))
    _, (_, group, weights, ratios, lost) = min(options, key=lambda opt: opt[0])
    db = group[0]["db"]
    capacity = 0.75 * min(fy, 420) * steel.area(db) / 1000
    worst = ratios.max(1)
    # Independent force and moment closure for every load state.
    arms = np.array([v["uv"] for v in group]) - centers[:, None]
    active = np.ones(len(centers), bool)
    active[np.array(lost, dtype=int) - 1] = False
    diff = np.column_stack((weights.sum(1) - active, (weights[:, :, None] * arms).sum(1) / 1000))
    err = float(abs(action[:, :, None] * diff).max())
    if not np.isfinite(err) or err > 1e-6:
        raise ValueError("Desequilibrio en la superficie de borde.")
    record.update(
        residual=err,
        count=len(group),
        db=db,
        dc=float(worst.max()),
        case=cases[int(worst.argmax())],
        unbalanced=lost,
        capacityKN=capacity,
    )
    for i, v in enumerate(group):
        tag = f"{uid}{'XY'[axis]}-{i + 1}"
        rod = trial_bar(tag, "SURFACE", name, db, v["line"], v["ld"])
        ends = v["line"][:, axis]
        marks = []
        for k in np.flatnonzero(weights[:, i]):
            points = v["cuts"][k]
            lengths = (points - ends) * [1, -1]
            if min(lengths) < v["ld"] - 1e-6:
                raise ValueError("Desarrollo insuficiente en el cruce.")
            marks.append(
                dict(
                    key=int(k + 1),
                    share=float(weights[k, i]),
                    cutsMM=points.tolist(),
                    availableMM=lengths.tolist(),
                )
            )
        index = int(np.argmax(ratios[:, i]))
        crossings.append(
            dict(
                id=tag,
                axis="XY"[axis],
                marks=marks,
                state=index,
                case=cases[index],
                dc=float(ratios[index, i]),
                ldMM=v["ld"],
                forceKN=float(capacity * ratios[index, i]),
            )
        )
        bars.append(rod)
        for suffix, line in zip(("A", "B"), v["heads"]):
            bars.append(dict(trial_bar(tag + suffix, "SURFACE_HEAD", name, 2.5 * db, line, 0), seat=tag))
    return record, bars, crossings, worst


def seats(bars):
    return {frozenset((b["id"], b["seat"])) for b in bars if b["kind"] == "SURFACE_HEAD"}


def anchors(r, physical, name, indices, xyz, p, cases):
    """Rebuild individual and union cones from the actual end legs.
    Check tensile equilibrium about the head. Do not pool capacity by group."""
    h = r["layout"]["breakout"]["penetration"]
    fy = min(r["assumptions"]["fyMPa"], 420)
    rows = []
    worst = np.zeros(len(cases))
    for j, idx in enumerate(indices, 1):
        pins = [b for b in physical if b["owner"] == name and b["kind"] == "PIN" and b["anchor"] == j]
        if len(pins) != 2 or abs(xyz[idx, 2] + h) > 1e-6:
            raise ValueError(name + " · falta la geometría de cabeza u horquillas.")
        legs = []
        for b in pins:
            for end, bend in ((0, 1), (-1, -2)):
                foot, top = np.asarray(b["points"])[[end, bend]]
                lengths = np.linalg.norm(xyz[indices, :2] - foot[:2], axis=1)
                d = lengths[j - 1]
                cut = -h + d / 1.5
                group = -h + lengths.min() / 1.5
                ld = b["developmentMM"]
                if (
                    b["conflict"]
                    or np.linalg.norm(foot[:2] - top[:2]) > 1e-6
                    or not foot[2] < group <= cut < 0
                    or min(group - foot[2], top[2] - cut) < ld - 1e-6
                    or 2 * d > h + 1e-6
                ):
                    raise ValueError(name + f" · cruce o desarrollo de horquilla {j} insuficiente.")
                legs.append(
                    dict(
                        id=b["id"],
                        xy=foot[:2].tolist(),
                        cutMM=float(cut),
                        groupMM=float(group),
                        aboveMM=float(top[2] - cut),
                        belowMM=float(group - foot[2]),
                        ldMM=ld,
                        capacityKN=0.75 * fy * steel.area(b["db"]) / 1000,
                    )
                )
        w = distribute(np.array([v["xy"] for v in legs]) - xyz[idx, :2])
        if w is None:
            raise ValueError(name + " · desequilibrio en horquillas.")
        force = np.maximum(0, p[:, idx, 2])
        for frac, item in zip(w, legs):
            item["share"] = float(frac)
            worst = np.maximum(worst, force * frac / item["capacityKN"])
        rows.append(dict(anchor=j, case=cases[int(force.argmax())], demandKN=float(force.max()), legs=legs))
    return rows, worst


def design(r, physical, nodes, blocks, bottom, p, cases, junction, field, piles, cage):
    from . import metal_reinforced_path as path

    xyz = np.array([n["xyz"] for n in nodes])
    if not cases or p.shape != (len(cases), len(nodes), 3) or not np.isfinite(p).all():
        raise ValueError("Revisar acciones de las superficies de rotura.")
    residual = float(abs(path.at(xyz, p, xyz[0])).max())
    if not np.isfinite(residual) or residual > 1e-6:
        raise ValueError("La transferencia al grupo de pilotes no está en equilibrio.")
    # Only compare concurrent states. Preserve simultaneous group reactions,
    # with no arbitrary allocation of an isolated head to its nearest pile.
    receiver = np.column_stack(
        [
            np.maximum(v["byCase"], np.linalg.norm(p[:, i], axis=1) / face["faceKN"])
            for i, v, face in zip(bottom, piles, cage["rows"], strict=True)
        ]
    )
    cap = np.maximum.reduce([np.zeros(len(p)), *[v["byCase"] for v in field["faces"]]])
    check = clearance.Clearance(dict(r, steel=dict(bars=physical)))
    g = r["layout"]
    rows = []
    for i, ((heads, keys, _, _), joint) in enumerate(zip(blocks, junction["rows"], strict=True), 1):
        name = joint["name"]
        host = g["supports"][name]
        if (
            any(nodes[j]["owner"] != name for j in heads + keys)
            or len(keys) != len(host["keys"])
            or len(heads) != len(host["anchors"])
        ):
            raise ValueError("Orden inconsistente de llaves o cabezas.")
        ref = np.asarray(r["ref"][name]["xy"])
        mode = g.get("surface", {}).get(name, DEFAULTS[joint["mode"]])
        pins, axial = anchors(r, physical, name, heads, xyz, p, cases)
        cuts = []
        axes = []
        envelope = np.zeros(len(cases))
        initial = len(check.extra)
        for axis in (1, 0) if mode == "Y_FIRST" else (0, 1):
            view, bars, marks, values = transverse(
                check,
                host,
                ref,
                axis,
                r["assumptions"],
                g["depth"],
                p[:, keys, axis],
                mode,
                f"C{i}-",
                name,
                cases,
                "embedded" in g,
            )
            axes.append(view)
            check.extra.extend(bars)
            cuts.extend(marks)
            envelope = np.maximum(envelope, values)
        trial = check.extra[initial:]
        incomplete = any(row["unbalanced"] for row in axes) or bool(np.max(abs(p[:, heads, :2])) > 1e-6)
        by_case = np.maximum.reduce([axial, envelope, cap, receiver.max(1), np.asarray(joint["after"])])
        state = int(by_case.argmax())
        rows.append(
            dict(
                name=name,
                mode=mode,
                axes=axes,
                anchorDC=float(axial.max()),
                legs=sum(len(v["legs"]) for v in pins),
                rods=len(cuts),
                kg=sum(b["kg"] for b in trial),
                pins=pins,
                crossings=cuts,
                ids=[v["id"] for v in trial],
                unbalanced=incomplete,
                dc=None if incomplete else float(by_case[state]),
                case=cases[state],
                state=state,
                steelDC=float(envelope.max()),
                byCase=by_case.tolist(),
                shear=envelope.tolist(),
                tension=axial.tolist(),
                approved=False,
            )
        )
    summary = dict(
        rows=[
            {
                k: v
                for k, v in row.items()
                if k not in ("byCase", "pins", "crossings", "ids", "shear", "tension")
            }
            for row in rows
        ],
        rods=sum(row["rods"] for row in rows),
        kg=sum(row["kg"] for row in rows),
        legs=sum(row["legs"] for row in rows),
        missing=sum(row["unbalanced"] for row in rows),
        failed=sum(row["dc"] is not None and row["dc"] > 1 for row in rows),
        peak=max((v["dc"] for v in rows if v["dc"] is not None), default=None),
        residual=residual,
        capDC=float(cap.max()),
        pileDC=float(receiver.max()),
        approved=False,
    )
    return dict(summary=summary, rows=rows, bars=check.extra)


def trace(study, checks):
    lookup = {r["name"]: r for r in study["rows"]}
    for item in checks:
        if "state" not in item:
            continue
        row = lookup[item["owner"]]
        i = item["state"]
        item.update(
            crossPinDC=row["tension"][i],
            crossEdgeDC=None if row["unbalanced"] else row["shear"][i],
            crossPathDC=None if row["unbalanced"] else row["byCase"][i],
        )
