"""Local 3D truss between the key and the footing anchorage zone.

N, mm, MPa. Preliminary D-region checks, not a substitute for qualification.
A support reaction is opposed by the top loads. Each signed half-face
resultant generates a compression diagonal and two horizontal ties. A
separate quadrant system transfers axial force and shifted bending.
"""

from math import ceil, pi, sqrt, degrees, atan2
import numpy as np
from .metal_pedestal import DENSITY, shift

CORNERS = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
EDGES = (np.roll(CORNERS, -1, axis=0) - CORNERS) / 2
OBJECTIVES = ("MARGIN", "MASS", "DEPTH")
RESERVE = 180  # space for footing cover, mesh and placement


def equilibrium(F, arm, r, h, a):
    """Four shear faces of half-span r, axial quadrant bundles at ±a.
    Signed forces in members are positive in tension. Top z=0 locally.
    """
    F = np.asarray(F, dtype=float)
    if F.ndim != 2 or F.shape[1] != 6 or not len(F) or not np.isfinite(F).all() or min(r, h, a) <= 0:
        raise ValueError("Acciones o geometría inválidas en el pedestal")
    R = shift(F, arm)
    normal = R[:, :1] / 4 + (R[:, 1:2] * CORNERS[:, 1] - R[:, 2:3] * CORNERS[:, 0]) / (4 * a)
    shear = -F[:, :2] @ EDGES.T / 2 - F[:, 5:6] / (4 * r)
    horizontal = abs(shear) / 2
    rise = abs(shear) * (h / (2 * r))
    outgoing = np.where(shear >= 0, rise, 0) + np.roll(np.where(shear < 0, rise, 0), 1, axis=1)
    incoming = np.where(shear < 0, rise, 0) + np.roll(np.where(shear >= 0, rise, 0), 1, axis=1)
    forces = np.zeros((len(F), 16, 3))
    # Top and bottom applied forces on the shear and axial trusses.
    for j in range(4):
        k = (j + 1) % 4
        for t in (j, k):
            forces[:, t, :2] += shear[:, j, None] * EDGES[j] / 2
    forces[:, 4:8, :2] = -forces[:, :4, :2]
    forces[:, 4:8, 2] = incoming - outgoing
    forces[:, 8:12, 2] = -normal
    forces[:, 12:, 2] = normal
    nodes = np.array([[x * d, y * d, z] for d in (r, a) for z in (0, -h) for x, y in CORNERS])
    residual = forces.copy()
    bars = []

    def bar(i, j, t):
        u = nodes[j] - nodes[i]
        vector = t[:, None] * u / np.linalg.norm(u)
        residual[:, i] += vector
        residual[:, j] -= vector
        bars.append((i, j, t))

    for j in range(4):
        k = (j + 1) % 4
        bar(j, k, horizontal[:, j])
        bar(j + 4, k + 4, horizontal[:, j])
        bar(j, j + 4, outgoing[:, j])
        bar(j + 8, j + 12, -normal[:, j])
        diagonal = -np.hypot(shear[:, j], rise[:, j])
        bar(j, k + 4, np.where(shear[:, j] > 0, diagonal, 0))
        bar(k, j + 4, np.where(shear[:, j] < 0, diagonal, 0))
    # Check all joints and both resultants independently, including torque.
    error = np.max(abs(residual), axis=(1, 2))
    for ids, sign in (([0, 1, 2, 3, 8, 9, 10, 11], 1), ([4, 5, 6, 7, 12, 13, 14, 15], -1)):
        f = forces[:, ids]
        m = np.cross(nodes[ids], f).sum(axis=1)
        target = np.column_stack((R[:, 1:], F[:, 5]))
        error = np.maximum(error, abs(f.sum(axis=1) + sign * F[:, :3]).max(axis=1))
        error = np.maximum(error, abs(m + sign * target).max(axis=1) / max(r, h))
    return dict(
        normal=normal,
        shear=shear,
        diagonal=np.hypot(shear, rise),
        outgoing=outgoing,
        incoming=incoming,
        horizontal=horizontal,
        forces=forces,
        nodes=nodes,
        bars=bars,
        error=error,
    )


def _bundles(hp):
    # Split each U equally between its two legs. Do not count the same
    # strength twice. Reserve each pin's pre-existing envelope, even when
    # maxima were reached under different actions.
    xy = np.array([pt for p in hp["pins"] for pt in p["legs"]], dtype=float)
    reserved = np.repeat([p["tension"] / 2 for p in hp["pins"]], 2)
    share = np.array([np.prod(np.where(xy == 0, 0.5, xy * s > 0), axis=1) for s in CORNERS])
    count = share.sum(axis=1)
    if count.min() <= 0 or np.any(reserved < 0):
        raise ValueError("Horquillas sin reparto por cuadrantes")
    centers = (share @ xy) / count[:, None]
    a = float(abs(centers).mean())
    if not np.allclose(centers, a * CORNERS, rtol=0, atol=1e-5):
        raise ValueError("Distribución de horquillas fuera de la hipótesis simétrica")
    return a, share @ reserved, count * hp["capacity"] / 2, float(abs(xy).max() + hp["diameter"] / 2)


def _cages(b, fc):
    """Dedicated U pairs tangent to each face, clear of the old U bundles,
    outer longitudinal cage, key rings and anchor heads. Each corner receives
    one half of each adjoining face. Straight development below the lower node.
    """
    c = b["cage"]
    hp = b["foundation"]["hairpins"]
    a, reserved, capacity, inside = _bundles(hp)
    pin_radius = inside - hp["diameter"] / 2
    t = b["transfer"]
    links = t["links"]
    inside = max(
        inside,
        (max(links["spans"]) + links["sleeve"]["od"]) / 2,
        float(np.max(np.abs(b["centers"]))) + t["head"] / 2,
    )
    outside = (c["span"] - c["diameter"]) / 2
    fy = min(c["fy"], 420)
    for db in (16, 18, 20, 22, 25, 28, 32):
        bend = (3.5 if db <= 25 else 4.5) * db
        gap = max(40, 1.5 * db)
        offset = ceil((inside + gap + db / 2) / 5) * 5
        # Split remaining space between the original straight legs to avoid
        # overestimating development when the row of new dowels is added.
        old_radius = pin_radius if links.get("external") else inside - hp["diameter"] / 2
        offset = max(offset, 5 * round((c["span"] / 2 + old_radius) / 10))

        if offset + db / 2 + gap > outside:
            continue

        def revised_ld(bar, separation):
            return ceil(max(300, fy * bar / (1.1 * sqrt(fc) * min(2.5, separation / (2 * bar)))))

        vertical = max(c["ld"], revised_ld(c["diameter"], c["span"] / 2 - offset))
        pin = max(hp["ld"], revised_ld(hp["diameter"], offset - old_radius))
        for n in range(2, 7):
            # n U bars per half face. Keep separation at the corner turn.
            step = (offset - 2 * bend - (db + gap) * (1 / sqrt(2) + 0.5)) / (n - 1)
            if step - 2 * bend < db + gap:
                continue
            stations = [bend + (db + gap) / 2 + j * step for j in range(n)]
            r = (offset + sum(stations) / n) / 2
            cb = min((step - 2 * bend) / 2, (db + gap) / 2, 2.5 * db)
            ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(2.5, cb / db))))
            hook = ceil(max(150, 8 * db, 0.24 * fy * db / sqrt(fc)))
            area = pi * db**2 / 4
            yield dict(
                vertical=vertical,
                pin=pin,
                db=db,
                bend=bend,
                offset=offset,
                stations=stations,
                ld=ld,
                hook=hook,
                area=area,
                count=8 * n,
                r=r,
                a=a,
                reserved=reserved,
                capacity=capacity,
                outside=outside,
            )


def _diagram(eq, i, z):
    nodes = eq["nodes"].copy()
    nodes[:, 2] -= z
    return dict(
        nodes=nodes.tolist(),
        loads=eq["forces"][i].tolist(),
        bars=[
            dict(a=a, b=b, force=float(force[i])) for a, b, force in eq["bars"] if abs(force[i]) > 1.0e-6
        ],
    )


def design(base, actions, o, objective, limit):
    """Return a ranked feasible reinforcement addition or the governing reason.
    The final selected foundation depth is checked separately by finish().
    """
    if objective not in OBJECTIVES:
        raise ValueError("Objetivo de pedestal inválido")
    if base["transfer"]["links"].get("fan"):
        from .metal_key_fan import design as fan_design

        return fan_design(base, actions, o, objective, limit)
    labels, loads = zip(*actions)
    F = np.asarray(loads, dtype=float)
    if not np.isfinite(F).all():
        raise ValueError("Acciones no finitas")
    c = base["cage"]
    hp = base["foundation"]["hairpins"]
    fc = o["fc"]
    fy = min(c["fy"], 420)
    H = c["depth"]
    z = base["key"]["height"]
    arm = base["thickness"] + base["grout"] + z
    # Conservative strut screen without credit for bottle-strut confinement.
    stress = 0.75 * 0.85 * 0.40 * fc
    node = 0.75 * 0.85 * 0.60 * fc
    best = None
    count = passing = 0
    area0 = c["area"] + 2 * len(hp["pins"]) * pi * hp["diameter"] ** 2 / 4
    for cage in _cages(base, fc):
        r, db = cage["r"], cage["db"]
        radius = cage["bend"]
        crown = c["cover"] + db / 2
        if crown + radius >= z:
            continue
        if max(cage["vertical"], cage["pin"]) + RESERVE > limit:
            continue
        for socket in range(250, min(1000, int(limit) - RESERVE - cage["ld"]) + 1, 50):
            h = H + socket - z
            if h <= 0:
                continue
            angle = degrees(atan2(h, 2 * r))
            eq = equilibrium(F, arm, r, h, cage["a"])
            # Net band clear of the key recess and cover. The diagonal
            # thickness is also limited by the available nodal depth.
            width = 2 * min(r - base["key"]["pocket"] / 2, c["side"] / 2 - c["cover"] - r)
            if width <= 0:
                continue
            required = max(cage["vertical"], cage["pin"], hp["embed"]) + RESERVE
            length = pi * radius + 2 * (H + socket + cage["ld"] - crown - radius)
            kg = cage["count"] * length * cage["area"] * DENSITY
            extension = max(0, cage["pin"] - hp["embed"])
            kg += (cage["vertical"] - c["ld"]) * c["area"] * DENSITY
            kg += extension * 2 * len(hp["pins"]) * pi * hp["diameter"] ** 2 / 4 * DENSITY
            # Distinct longitudinal steel for shear truss. Keep the original
            # perimeter cage fully reserved for its interface checks.
            demand = np.maximum(0, -eq["normal"]) + cage["reserved"]
            checks = {
                "Equilibrio nodal y global": eq["error"] / 1e-4,
                "Ángulo mínimo de biela": max(25 / angle, 25 / (90 - angle)),
                "Horquillas · reserva axial y flexión": (demand / cage["capacity"]).max(1),
                "Tirantes verticales adicionales": eq["outgoing"].max(1)
                / (0.75 * fy * cage["count"] * 0.5 * cage["area"]),
                "Anclaje superior de U": cage["hook"] / (z - c["cover"]),
                "Cuantía total de barras": (area0 + 2 * cage["count"] * cage["area"])
                / (0.06 * c["side"] ** 2),
            }
            for dt in (14, 16, 18, 20, 22, 25):
                # Separate closed perimeter ties above and below the joint.
                hoop = cage["offset"] + (db + dt) / 2
                if hoop + dt / 2 + max(25, dt) > cage["outside"]:
                    continue
                at = pi * dt * dt / 4
                pitch = ceil((dt + 25) / 5) * 5
                room = min(z - c["cover"], H - z, socket - RESERVE)
                for rings in range(3, 25):
                    band = (rings - 1) * pitch + dt
                    need = max(required, ceil(socket + band / 2 + cage["ld"] + RESERVE))
                    if band > 2 * room or need > limit:
                        break
                    thick = min(width, band * 2 * r / sqrt(h**2 + 4 * r**2))
                    # Sum all incident compressive and tie resultants per
                    # quadrant for a conservative common nodal stress screen.
                    diag = eq["diagonal"]
                    incident = diag + np.roll(diag, 1, axis=1)
                    lateral = eq["horizontal"] + np.roll(eq["horizontal"], 1, axis=1)
                    nodal = abs(eq["normal"]) + incident + lateral + eq["outgoing"]
                    controls = dict(checks)
                    controls.update(
                        {
                            "Bielas diagonales": diag.max(1) / (stress * width * thick),
                            "Nudos con tirantes": nodal.max(1) / (node * width * band),
                            "Cercos de transferencia": eq["horizontal"].max(1) / (0.75 * fy * at * rings),
                        }
                    )
                    maxima = {k: float(np.max(v)) for k, v in controls.items()}
                    control = max(maxima, key=maxima.get)
                    peak = maxima[control]
                    weight = (
                        kg
                        + band * cage["count"] * cage["area"] * DENSITY
                        + 2 * rings * (8 * hoop + 20 * dt) * at * DENSITY
                    )
                    count += 1
                    passing += int(peak <= 1)
                    cost = {
                        "MASS": (weight, peak, need),
                        "MARGIN": (peak, weight, need),
                        "DEPTH": (need, weight, peak),
                    }
                    rank = (max(1, peak), *cost[objective])
                    if best and rank >= best[0]:
                        continue
                    best = (
                        rank,
                        dict(
                            peak=peak,
                            control=control,
                            angle=angle,
                            z=z,
                            socket=socket,
                            required=need,
                            kg=weight,
                            extension=extension,
                            width=width,
                            band=band,
                            thickness=thick,
                            dt=dt,
                            pitch=pitch,
                            rings=rings,
                            hoop=hoop,
                            **{
                                k: v
                                for k, v in cage.items()
                                if k not in ("reserved", "capacity", "outside")
                            },
                        ),
                        controls,
                        eq,
                    )
    if not best:
        return dict(
            objective=objective,
            tested=count,
            passing=0,
            issues=["Sin espacio para U, cercos y desarrollo dentro del espesor permitido."],
        )
    _, out, controls, eq = best
    rows = []
    for k, v in controls.items():
        i = int(np.argmax(v))
        rows.append(dict(name=k, ratio=float(np.max(v)), case=labels[i] if np.ndim(v) else "Geometría"))
    # When geometry governs show the most utilized load case.
    active = max((v for v in controls.values() if np.ndim(v)), key=lambda v: float(v.max()))
    i = int(active.argmax())
    return dict(
        out,
        objective=objective,
        tested=count,
        passing=passing,
        rows=rows,
        cases=len(labels),
        case=labels[i],
        residual=float(eq["error"].max()),
        diagram=_diagram(eq, i, z),
        issues=[row["name"] for row in rows if row["ratio"] > 1],
    )


def reinforce(b, actions, o, objective):
    """Called on a fresh discrete base, before the common foundation search."""
    t = b["transfer"]
    pad = b["foundation"]["pad"]
    common = o.get("sharedMode", "OFF") != "OFF"
    limit = o["footMaxH"] if common else (0 if pad.get("error") else pad["thickness"])
    try:
        study = design(b, actions, o, objective, limit)
    except ValueError as e:
        study = dict(objective=objective, tested=0, passing=0, issues=[str(e)])
    t["pedestalSTM"] = study
    if study["issues"] and not study.get("fan"):
        return
    hp = b["foundation"]["hairpins"]
    c = b["cage"]
    hp["ld"] = study["pin"]
    hp["embed"] += study["extension"]
    hp["end"] += study["extension"]
    hp["kg"] += study["extension"] * 2 * len(hp["pins"]) * pi * hp["diameter"] ** 2 / 4 * DENSITY
    c["ld"] = study["vertical"]
    b["kg"] += study["kg"]
    t["kg"] += study["kg"]
    t["audit"]["required"] = study["required"]


def finish(b, shared):
    """Verify against the foundation actually selected, never its maximum setting."""
    t = b["transfer"]
    study = t.get("pedestalSTM")
    if not study:
        return
    issues = study["issues"]
    audit = t["audit"]
    available = audit.get("available")
    study["available"] = available
    if not available:
        issues.append("Sin cimentación seleccionada admisible bajo este apoyo.")
    if "required" not in study:
        return
    if available:
        study["rows"].append(
            dict(
                name="Desarrollo hasta cimentación",
                case=audit["target"],
                ratio=study["required"] / available,
            )
        )
        if study["required"] > available:
            issues.append("Espesor insuficiente para los tirantes.")
    # Review concrete breakout separately, without suppressing it when this path works.
    for row in audit["rows"]:
        if row["group"] == "Junta" and row["name"] != "Desarrollo en cimentación":
            study["rows"].append(dict(name=row["name"], case=row["case"], ratio=row["ratio"]))
            if row["ratio"] > 1:
                issues.append("Junta · " + row["name"])
    if shared and available:
        chosen = shared["alternatives"][shared["selected"]]
        study["foundation"] = chosen["title"]
        for g in chosen["groups"]:
            if b["name"] not in g["names"]:
                continue
            if g.get("error") or not g.get("checks"):
                issues.append("Grupo de cimentación sin verificación.")
                continue
            key, row = max(g["checks"].items(), key=lambda kv: kv[1]["value"])
            study["rows"].append(dict(name="Grupo · " + key, case=row["case"], ratio=row["value"]))
            if row["value"] > 1:
                issues.append("Cimentación · " + key)
    elif available:
        pad = b["foundation"]["pad"]
        study["foundation"] = "Zapata aislada"
        study["rows"].append(dict(name="Zapata · " + pad["critical"], case=pad["case"], ratio=pad["peak"]))
        if pad["peak"] > 1:
            issues.append("Zapata · " + pad["critical"])
    worst = max(study["rows"], key=lambda v: v["ratio"])
    study.update(control=worst["name"], peak=worst["ratio"])
