"""Preview of stepped steel keys in the existing welded pocket envelope.

Dimensions in mm, forces in kN. Bearing bands are lands of ONE machined
insert per pocket. No extra concrete area, confinement or friction credit.
"""

from math import sqrt
import numpy as np
from .metal_member import GRADES

LEVELS = {"DUAL": 2, "TRIPLE": 3, "QUAD": 4}
DEFAULTS = {"RESERVE": "DUAL", "BALANCED": "TRIPLE", "LIGHT": "QUAD"}


def available(keys):
    """At least a 40 mm core, two 8 mm shoulders and 50 mm per land."""
    return min((min(4, int((h + 25) // 75)) if min(w, b) >= 56 else 0 for _, _, w, b, h in keys), default=0)


def validate(g):
    plan = g["embedded"]
    if (
        "surface" not in g
        or not isinstance(plan, dict)
        or plan.keys() != g["supports"].keys()
        or any(not isinstance(m, str) or m not in LEVELS for m in plan.values())
    ):
        raise ValueError("Selecciona dos, tres o cuatro niveles de llaves por apoyo.")
    if any(LEVELS[mode] > available(g["supports"][name]["keys"]) for name, mode in plan.items()):
        raise ValueError("Los niveles propuestos no caben en el cajeado.")


def fractions(z, stiffness):
    """Compression-only, rigid insert. Translation and rotation about the
    original resultant. Preserve both horizontal forces and their arms."""
    a = np.vstack((np.ones(len(z)), z / 1000))
    k = np.asarray(stiffness, float)
    if not np.isfinite(k).all() or np.any(k <= 0) or not np.isfinite(z).all() or np.ptp(z) <= 1e-6:
        raise ValueError("Rigidez o cotas de llave no válidas.")
    w = k * (a.T @ np.linalg.solve((a * k) @ a.T, [1.0, 0.0]))
    if w.min() < -1e-10 or abs(a @ w - [1, 0]).max() > 1e-9:
        raise ValueError("No se equilibra la llave con las caras en compresión.")
    return np.maximum(w, 0)


def section(v, moment, w, b, fy, fu):
    # Biaxial extreme fibre and shear envelope. CJP with matching filler
    # remains a trial section, not qualification of the weld or base metal.
    stress = 6 * (moment[:, 0] / w + moment[:, 1] / b) / (w * b)
    tau = 1.5 * np.linalg.norm(v, axis=1) / (w * b)
    return np.hypot(stress, sqrt(3) * tau) / (0.9 * fy), (stress + tau / 0.6) / (0.75 * min(490, fu))


def candidate(key, force, grade, fc, grout, levels, gap, relief):
    _, _, w, b, h = key
    band = (h - gap * (levels - 1)) / levels
    if band < 50 or min(w, b) - 2 * relief < 40:
        return None
    z = h / 2 - band / 2 - np.arange(levels) * (band + gap)
    # The nominal case plus a sensitivity test with 25% lower stiffness
    # at one land at a time. No simultaneous sum of different load states.
    stiffness = np.vstack((np.ones(levels), 1 - 0.25 * np.eye(levels)))
    shares = np.array([fractions(z, k) for k in stiffness])
    V = np.abs(force) * 1000
    pressure = (V[:, 0] / b + V[:, 1] / w) / (band * 0.65 * 0.85 * fc)
    fy, fu = GRADES[grade]
    steel, weld = section(V, V * (grout + h / 2), w, b, fy, fu)
    peak = shares.max(axis=0)
    bearing = pressure * peak.max()
    # Trace cumulative shear and bending at the TOP of each recessed
    # section. Both components reverse together with the signed loads.
    neck = []
    for j in range(1, levels):
        arm = z[j - 1] - band / 2 - z[j:]
        ratio, _ = section(
            V * shares[:, j:].sum(1).max(),
            V * (shares[:, j:] @ arm).max(),
            w - 2 * relief,
            b - 2 * relief,
            fy,
            fu,
        )
        neck.append(ratio)
    stem = np.maximum.reduce([steel, *neck])
    by_case = np.maximum.reduce([bearing, stem, weld])
    kg = (
        w * b * (grout + levels * band) + (w - 2 * relief) * (b - 2 * relief) * (levels - 1) * gap
    ) * 7.85e-6
    return dict(
        levels=levels,
        bandMM=band,
        gapMM=gap,
        reliefMM=relief,
        z=z,
        shares=shares,
        kg=kg,
        dc=float(by_case.max()),
        byCase=by_case,
        nominalBearingDC=float(pressure.max() * shares[0].max()),
        bearingDC=float(bearing.max()),
        steelDC=float(stem.max()),
        weldDC=float(weld.max()),
        neckDC=[float(v.max()) for v in neck],
    )


def insert(key, center, loads, grade, fc, grout, levels, cases):
    if (
        loads.shape != (len(cases), 3)
        or not len(loads)
        or not np.isfinite(loads).all()
        or abs(loads[:, 2]).max() > 1e-7
    ):
        raise ValueError("Revisar acciones de las llaves embebidas.")
    trials = [
        c
        for gap in (25, 35, 45)
        for relief in (8, 12, 16)
        if (c := candidate(key, loads[:, :2], grade, fc, grout, levels, gap, relief)) is not None
    ]
    if not trials:
        raise ValueError("Cajeado insuficiente para los niveles de llave solicitados.")
    # Retain the lightest passing insert. A failed trial stays visible.
    best = min(trials, key=lambda q: (max(1, q["dc"]), q["kg"], q["dc"]))
    x, y, z = center
    w, b, h = key[2:]
    shares = best.pop("shares")
    zs = best.pop("z")
    band, gap, d = best["bandMM"], best["gapMM"], best["reliefMM"]
    zones = []
    for i, dz in enumerate(zs):
        if i:
            zones.append(
                dict(
                    kind="STEM",
                    xyz=[x, y, z + dz + (band + gap) / 2],
                    size=[w - 2 * d, b - 2 * d, gap],
                    dc=best["neckDC"][i - 1],
                )
            )
        peak = float(shares[:, i].max())
        zones.append(
            dict(
                kind="KEY",
                xyz=[x, y, z + dz],
                size=[w, b, band],
                share=float(shares[0, i]),
                peakShare=peak,
                peakKN=float(np.linalg.norm(loads, axis=1).max() * peak),
                dc=best["bearingDC"] * peak / shares.max(),
            )
        )
    if grout:
        zones.append(
            dict(kind="ROOT", xyz=[x, y, z + (h + grout) / 2], size=[w, b, grout], dc=best["weldDC"])
        )
    # Immutable pocket bounds. Lands touch necks only at designed faces.
    lo = z - h / 2
    for piece in sorted(zones, key=lambda q: q["xyz"][2]):
        sz = piece["size"]
        if min(sz) <= 0 or sz[0] > w or sz[1] > b or abs(piece["xyz"][2] - sz[2] / 2 - lo) > 1e-6:
            raise ValueError("Solape o discontinuidad del inserto.")
        lo += sz[2]
    if abs(lo - z - h / 2 - grout) > 1e-6:
        raise ValueError("El inserto no alcanza la placa.")
    residual = 0.0
    for fractions_i in shares:
        split = loads[:, None, :] * fractions_i[None, :, None]
        arm = np.zeros((levels, 3))
        arm[:, 2] = zs / 1000
        residual = max(
            residual, float(abs(split.sum(1) - loads).max()), float(abs(np.cross(arm, split).sum(1)).max())
        )
    if residual > 1e-6:
        raise ValueError("Pérdida de equilibrio en el inserto.")
    best.update(
        pieces=zones,
        weights=shares.tolist(),
        case=cases[int(best["byCase"].argmax())],
        originalKg=w * b * (h + grout) * 7.85e-6,
        trials=len(trials),
        residual=residual,
    )
    return best


def design(r, nodes, blocks, p, cases, cracks):
    g = r["layout"]
    validate(g)
    a = r["assumptions"]
    rows = []
    inserts = []
    for j, ((_, keys, _, _), crossing) in enumerate(zip(blocks, cracks["rows"], strict=True), 1):
        name = crossing["name"]
        mode = g["embedded"][name]
        host = g["supports"][name]
        x, y = r["ref"][name]["xy"]
        group = []
        for k, (node, key) in enumerate(zip(keys, host["keys"], strict=True), 1):
            center = np.array([x + key[0], y + key[1], g["depth"] - key[4] / 2])
            if nodes[node]["owner"] != name or np.max(abs(np.asarray(nodes[node]["xyz"]) - center)) > 1e-5:
                raise ValueError("Centro de llave distinto al del modelo de cargas.")
            item = insert(key, center, p[:, node], a["grade"], a["fcMPa"], r["grout"], LEVELS[mode], cases)
            item.update(owner=name, index=k)
            for m, piece in enumerate(item["pieces"]):
                piece["id"] = f"E{j}-{k}-{m + 1}"
            group.append(item)
        values = np.maximum.reduce([v.pop("byCase") for v in group])
        path = None if crossing["unbalanced"] else np.maximum(values, crossing["byCase"])
        rows.append(
            dict(
                name=name,
                mode=mode,
                dc=float(values.max()),
                case=cases[int(values.argmax())],
                pathDC=None if path is None else float(path.max()),
                byCase=values.tolist(),
                route=None if path is None else path.tolist(),
                keys=[
                    {k: v for k, v in q.items() if k not in ("weights", "pieces", "neckDC", "owner")}
                    for q in group
                ],
            )
        )
        inserts.extend(group)
    summary = dict(
        rows=[{k: v for k, v in q.items() if k not in ("byCase", "route")} for q in rows],
        levels=sum(v["levels"] for v in inserts),
        kg=sum(v["kg"] for v in inserts),
        originalKg=sum(v["originalKg"] for v in inserts),
        residual=max(v["residual"] for v in inserts),
        trials=sum(v["trials"] for v in inserts),
        peak=max(v["dc"] for v in inserts),
        failed=sum(q["dc"] > 1 for q in rows),
        pending=sum(q["pathDC"] is None or q["pathDC"] > 1 for q in rows),
        approved=False,
    )
    return dict(summary=summary, rows=rows, inserts=inserts)


def trace(study, checks):
    data = {r["name"]: r for r in study["rows"]}
    for q in checks:
        if "state" in q:
            row = data[q["owner"]]
            i = q["state"]
            q.update(
                insertDC=row["byCase"][i], embeddedPathDC=None if row["route"] is None else row["route"][i]
            )
