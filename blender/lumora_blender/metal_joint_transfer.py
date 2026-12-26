"""Pedestal to pile cap. Trial vertical dowels in mm, kN and kN m.
One rigid cut per support. It does not replace concrete breakout checks.
"""

from math import ceil
import numpy as np
from . import metal_layout_steel as steel
from . import metal_deviated_ties as clearance

GOALS = {"TORSION": "Brazo torsional", "SHEAR": "Reserva de corte", "ECONOMY": "Menor masa"}
DEFAULTS = {"BALANCED": "TORSION", "LIGHT": "ECONOMY", "RESERVE": "SHEAR"}


def validate(g):
    modes = g["joint"]
    if (
        not isinstance(modes, dict)
        or modes.keys() != g["supports"].keys()
        or any(v not in tuple(GOALS) for v in modes.values())
    ):
        raise ValueError("Indica una prioridad de transferencia por junta.")


def goal(g, name):
    return g["joint"][name] if "joint" in g else DEFAULTS[g["tuning"][name]]


def geometry(r, name, origin, rows, vertical):
    """Available straight development on both sides. No Ktr or clamping credit."""
    g = r["layout"]
    half = np.array(g["supports"][name]["size"]) / 2
    cap = g["cap"]
    a = r["assumptions"]
    details = []
    for b in rows:
        d = b["db"]
        pts = np.asarray(b["points"])
        if (
            pts.shape != (2, 3)
            or not np.isfinite(pts).all()
            or np.linalg.norm(pts[0, :2] - pts[1, :2]) > 1e-6
            or not pts[0, 2] < 0 < pts[1, 2]
            or b["conflict"]
        ):
            raise ValueError(name + " · se requiere una barra recta y continua en la junta.")
        xy = pts[0, :2]
        dist = np.linalg.norm(vertical - xy, axis=1)
        if len(dist) < 2 or dist.min() > 1e-6:
            raise ValueError(name + " · faltan ejes del armado en la junta.")
        edge = min(np.min(half - abs(xy - origin[:2])), np.min(np.array(cap[2:4]) / 2 - abs(xy - cap[:2])))
        cb = min(edge, np.partition(dist, 1)[1] / 2)
        if cb <= 0 or edge < a["coverMM"] + d / 2 - 1e-6:
            raise ValueError(name + " · recubrimiento lateral insuficiente en la junta.")
        ld = steel.development(d, a["fyMPa"], a["fcMPa"], cb)
        details.append(
            dict(
                id=b["id"],
                db=d,
                ldMM=ld,
                cbMM=float(cb),
                upMM=float(pts[1, 2]),
                downMM=float(-pts[0, 2]),
                developmentDC=float(ld / min(-pts[0, 2], pts[1, 2])),
            )
        )
    return details


def screen(r, name, origin, rows, wrench, cases):
    from . import metal_reinforced_path as path

    g = r["layout"]
    host = g["supports"][name]
    # Net contact. Reserve all shaft holes and reinforcement from the concrete area.
    net = float(
        np.prod(host["size"])
        - len(host["anchors"]) * steel.area(g["diameter"])
        - sum(steel.area(v["db"]) for v in rows)
    )
    if net <= 0:
        raise ValueError(name + " · la junta no tiene área neta de contacto.")
    if len(rows) < 3 or len({b["id"] for b in rows}) != len(rows):
        raise ValueError(name + " · faltan puntos independientes de transferencia.")
    xy = np.array([b["points"][0][:2] for b in rows])
    loc = np.column_stack((xy, np.zeros(len(xy))))
    face = dict(
        name=name, ends=[0, None], sign=-1, axis=2, bars=rows, xyz=loc, origin=origin.tolist(), gross=net
    )
    fields, error, _ = path.block_field([origin], wrench[:, None, :], [face])
    force = fields[0]
    # Complete six-component residual, including eccentric shear and torsion.
    balance = path.at(loc, force, origin) + wrench
    if not np.isfinite(balance).all() or abs(balance).max() > 1e-6:
        raise ValueError(name + " · desequilibrio de fuerzas o momentos en la junta.")
    row = path.review(face, force, cases, r)
    # Local compression screen by quadrant. Use equal tributaries of the net area.
    # This is not a nonlinear contact solution or an increase of nodal capacity.
    sector = (xy[:, 0] >= origin[0]).astype(int) + 2 * (xy[:, 1] >= origin[1])
    pressure = np.column_stack([np.maximum(0, force[:, sector == k, 2]).sum(1) for k in range(4)])
    concrete = pressure.max(1) * 1000 / (0.75 * 0.85 * 0.6 * r["assumptions"]["fcMPa"] * net / 4)
    ratios = np.maximum(row["byCase"], concrete)
    index = int(ratios.argmax())
    return dict(
        dc=float(ratios[index]),
        byCase=ratios,
        case=cases[index],
        state=index,
        areaMM2=row["areaMM2"],
        netMM2=net,
        compressionDC=float(concrete.max()),
        frictionDC=row["shearDC"],
        steelDC=row["steelDC"],
        residual=float(max(error, abs(balance).max())),
        wrench=wrench[index].tolist(),
        forces=force[index].tolist(),
        ids=row["ids"],
        bar=row["bar"],
        steelCase=row["steelCase"],
    )


def proposals(r, name, number, origin, vertical, check):
    """Centrosymmetric pairs in the available footprint. No assumed welds or couplers."""
    from . import metal_reinforced_path as path

    g = r["layout"]
    a = r["assumptions"]
    cap = g["cap"]
    half = np.minimum(
        np.array(g["supports"][name]["size"]) / 2, np.array(cap[2:4]) / 2 - abs(origin[:2] - cap[:2])
    )
    cover = max(75, a["coverMM"])
    for db in (16, 20, 25):
        ld = steel.development(db, a["fyMPa"], a["fcMPa"], 2.5 * db)
        reach = 10 * ceil(1.1 * ld / 10)
        limit = half - cover - db / 2
        if min(g["depth"], cap[4]) - cover < reach or min(limit) <= 0:
            continue
        step = max(20, ceil(max(limit) / 48))
        grid = (
            np.mgrid[0 : int(limit[0] // step) + 1, -int(limit[1] // step) : int(limit[1] // step) + 1]
            .reshape(2, -1)
            .T
            * step
        )
        grid = grid[(grid[:, 0] > 0) | (grid[:, 1] > 0)]
        loc = origin[:2] + np.array([1, -1])[:, None] * grid[:, None, :]
        # Do not diminish existing development spacing below its capped cb.
        minimum = 5 * np.maximum(db, vertical[:, 2])
        keep = np.linalg.norm(grid, axis=1) >= 2.5 * db
        for k in range(0, len(vertical), 128):
            chunk = vertical[k : k + 128]
            keep &= ~(np.linalg.norm(loc[:, :, None] - chunk[:, :2], axis=3) < minimum[k : k + 128]).any(
                (1, 2)
            )
        loc = loc[keep]
        if not len(loc):
            continue
        ls = np.repeat(loc.reshape(-1, 2)[:, None, :], 2, axis=1)
        lines = np.concatenate(
            [ls, np.broadcast_to(np.array([-reach, reach])[None, :, None], (*ls.shape[:2], 1))], axis=2
        )
        free = path.clear_mask(check, lines, db).reshape(-1, 2).all(1)
        # Preserve concrete cover next to key recesses, not just the erection gap.
        for _, lo, hi in check.pockets:
            gap = path.clash.box_distance(lines[:, 0], lines[:, 1], lo, hi)
            free &= (gap >= cover + db / 2).reshape(-1, 2).all(1)
        candidates = lines.reshape(-1, 2, 2, 3)[free]
        if not len(candidates):
            continue
        arms = candidates[:, 0, 0, :2] - origin[:2]
        # Prefer the longest torsional arms, in opposed pairs.
        weight = np.linalg.norm(arms, axis=1)
        order = np.argsort(-weight, kind="stable")
        selected = []
        added = []
        for k in order:
            points = candidates[k][:, 0, :2]
            if selected and np.min(np.linalg.norm(points[:, None] - selected, axis=2)) < 5 * db:
                continue
            selected.extend(points)
            for line in candidates[k]:
                added.append(path.trial_bar(f"J{number}-{len(added) + 1}", "DOWEL", name, db, line, ld))
            if len(added) in (4, 8, 12, 16) or len(added) == 2 * len(candidates):
                yield list(added)
            if len(added) >= 16:
                break


def design(r, physical, supports, nodes, blocks, P, cases):
    from . import metal_reinforced_path as path

    g = r["layout"]
    check = clearance.Clearance(dict(r, steel=dict(bars=physical)))
    rows = []
    added = []
    xyz = np.array([n["xyz"] for n in nodes])
    for number, (support, (anchors, keys, plate, joint)) in enumerate(zip(supports, blocks, strict=True), 1):
        name = support["name"]
        mode = goal(g, name)
        origin = np.asarray(support["origin"])
        # Embedded heads load the cap directly. Only plate, keys and stem weight cross this cut.
        if not anchors or not (np.all(xyz[anchors, 2] < 0) and np.all(xyz[anchors, 2] > -g["cap"][4])):
            raise ValueError(name + " · la transferencia directa exige cabezas embebidas en el encepado.")
        indices = keys + plate + joint
        demand = path.at(xyz[indices], P[:, indices], origin)
        original = [
            b for b in physical if b["owner"] == name and b["kind"] == "LONG" and b["id"] in support["ids"]
        ]
        if len(original) != len(support["ids"]) or not original:
            raise ValueError(name + " · falta acero identificado en la junta.")
        vertical = steel.verticals(physical)
        if added:
            vertical = np.vstack([vertical, [[*b["points"][0][:2], b["db"]] for b in added]])
        before = screen(r, name, origin, original, demand, cases)
        existing = geometry(r, name, origin, original, vertical[:, :2])
        options = []
        for extra in proposals(r, name, number, origin, vertical, check):
            section = original + extra
            if sum(steel.area(b["db"]) for b in section) > 0.06 * np.prod(g["supports"][name]["size"]):
                continue
            pts = np.vstack((vertical[:, :2], [b["points"][0][:2] for b in extra]))
            detail = geometry(r, name, origin, section, pts)
            if any(v["developmentDC"] > 1 for v in detail):
                continue
            result = screen(r, name, origin, section, demand, cases)
            if result["dc"] >= before["dc"] - 1e-8 or np.any(
                (result["byCase"] > 1) & (result["byCase"] > before["byCase"] + 1e-8)
            ):
                continue
            kg = sum(v["kg"] for v in extra)
            cost = (
                kg / (before["dc"] - result["dc"])
                if mode == "ECONOMY"
                else result["dc"]
                if mode == "TORSION"
                else result["steelDC"] + result["frictionDC"]
            )
            options.append(((result["dc"] > 1, cost, kg), result, extra, detail))
        if options:
            _, best, extra, detail = min(options, key=lambda v: v[0])
        else:
            best, extra, detail = before, [], existing
        check.extra.extend(extra)
        added.extend(extra)
        baseline = before["byCase"]
        values = best.pop("byCase")
        for item in detail:
            idx = best["ids"].index(item["id"])
            item["forceKN"] = best["forces"][idx]
        pending = [
            "Confirmar interfaz, preparación y reversión cíclica",
            "Verificar fisuración, confinamiento lateral y montaje",
        ]
        if not extra:
            pending.append("Sin mejora compatible de acero, espacio y desarrollo")
        transfer = r["supports"][name]["transfer"]
        rows.append(
            dict(
                **best,
                name=name,
                mode=mode,
                origin=origin.tolist(),
                added=len(extra),
                db=extra[0]["db"] if extra else None,
                kg=sum(v["kg"] for v in extra),
                candidates=len(options),
                beforeDC=before["dc"],
                before=baseline.tolist(),
                after=values.tolist(),
                details=detail,
                developmentDC=max(v["developmentDC"] for v in detail),
                edgeFloor=transfer["edgeFloor"]["ratio"],
                oldCheckDC=r["steel"]["supports"][name]["checks"]["Junta · fricción y reserva longitudinal"][
                    "ratio"
                ],
                bypass=len(anchors),
                pending=pending,
                approved=False,
            )
        )
    summary = dict(
        rows=[
            {k: v for k, v in row.items() if k not in ("before", "after", "ids", "details", "forces")}
            for row in rows
        ],
        beforeDC=max(v["beforeDC"] for v in rows),
        dc=max(v["dc"] for v in rows),
        added=len(added),
        kg=sum(v["kg"] for v in added),
        failed=sum(max(v["developmentDC"], v["dc"], v["oldCheckDC"]) > 1 for v in rows),
        pending=len(rows),
        approved=False,
    )
    return dict(rows=rows, bars=added, summary=summary)
