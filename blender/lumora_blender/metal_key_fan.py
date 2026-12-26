"""Alternative load path for a square keyed pedestal. Preliminary, N and mm.

At each bearing face a pair of compression struts spreads to a closed
perimeter chord. Dedicated U-bars equilibrate vertical deviation. The
perimeter and the four axial bundles deliver all six reactions to the cap.
"""

from math import ceil, floor, pi, sqrt
import numpy as np
from . import metal_pedestal_stm as region, metal_anchor_transfer as transfer, metal_breakout
from .metal_pedestal import DENSITY, shift


def arrangements(key, c, hp, o):
    """Two concentric rows around the anchors, with intermediate vertical U bars.
    Derive the radii and allowable pitches from cover, hardware and actual legs.
    """
    fy = min(420, c["fy"])
    outside = (c["span"] - c["diameter"]) / 2
    pins = np.array([leg for pin in hp["pins"] for leg in pin["legs"]])
    envelope = float(abs(pins).max()) + hp["diameter"] / 2
    for seed in transfer.links(key, c["cover"], c["fy"], outside, o):
        if len(seed["spans"]) != 2:
            continue
        db = seed["diameter"]
        od = seed["sleeve"]["od"]
        gap = max(db, 25)
        outer = floor((outside - od / 2 - max(gap, c["diameter"])) / 5) * 5
        # Sleeves alternate at mid-face. The supplementary U bars leave that
        # zone clear. Measure the full sector at the rounded corners.
        minimum = ceil((gap + db + 16) / 5) * 5
        for spacing in range(minimum, minimum + 11, 5):
            inner = outer - spacing
            if inner <= key["pocket"] / 2 or inner - spacing / 2 <= 0:
                continue
            bend = seed["bend"]
            delta = np.maximum(0, abs(pins) - (inner - bend))
            clearance = min(
                inner - envelope - db / 2,
                bend - np.linalg.norm(delta, axis=1).max() - (hp["diameter"] + db) / 2,
            )
            middle = abs(pins)[abs(pins[:, ::-1]) < seed["sleeve"]["length"] / 2 + gap + hp["diameter"]]
            if clearance < max(gap, hp["diameter"]) or (
                middle.size and inner - middle.max() - (od + hp["diameter"]) / 2 < max(gap, hp["diameter"])
            ):
                continue
            projection, front, back = metal_breakout.edge_path(key["pocket"] / 2, inner, bend)
            if projection != 1 or front < max(150, 8 * db, 0.24 * fy * db / sqrt(o["fc"])):
                continue
            pitch = ceil(max(gap + (od + db) / 2, 1.3 * fy * db * 2 * db / (1.1 * sqrt(o["fc"]) * back)))
            if pitch > min(5 * db, spacing):
                continue
            first = seed["first"]
            spans = [2 * inner, 2 * outer]
            nmax = min(24, 1 + floor((c["depth"] - 2 * first) / pitch))
            for rows in range(nmax, max(2, nmax - 4), -1):
                z = first + (rows - 1) * pitch / 2
                if z <= key["height"] / 2:
                    continue
                extra = 2 * rows * pi / 4 * (od**2 - db**2) * seed["sleeve"]["length"] * DENSITY
                length = sum(4 * s - (8 - 2 * pi) * bend for s in spans)
                yield dict(
                    seed,
                    external=True,
                    castingFactor=1.3,
                    spans=spans,
                    rows=rows,
                    pitch=pitch,
                    fan=dict(radius=(outer + inner) / 2, z=z, seat=key["pocket"] / 2 + c["cover"] + 35),
                    capacity=0.75 * fy * pi * db**2 * rows,
                    kg=rows * length * pi * db**2 / 4 * DENSITY + extra,
                    sleeve=dict(seed["sleeve"], count=2 * rows, kg=extra, clearance=pitch - (od + db) / 2),
                )


def contact(F, side):
    """Linear pressure per face. Equal torque share per axis, eccentricity
    bounded to s/8. Supply opposing unilateral pressures for pure torsion.
    """
    direct = -F[:, :2] @ region.EDGES.T
    torque = F[:, 5:6] / 2
    pair = np.maximum(0, abs(torque) / (side / 8) - abs(direct)) / 2
    w = np.maximum(0, direct) + pair
    e = np.divide(torque, abs(direct) + 2 * pair, out=np.zeros_like(w), where=(abs(direct) + 2 * pair) > 0)
    return w, e


def forces(F, key, links):
    r = links["fan"]["radius"]
    a = links["fan"]["seat"]
    w, e = contact(F, key["side"])
    front = w * (r - e) / (2 * r)
    back = w - front
    split = w * (r * r - e * e) / (2 * r * (r - a))
    chord = np.roll(split, 1, axis=1) + (front + np.roll(back, 2, axis=1)) / 2
    shear = -F[:, :2] @ region.EDGES.T / 2 - F[:, 5:6] / (4 * r)
    return w, e, front, back, chord + abs(shear) / 2


def demand(F, key, links, original):
    if not links.get("fan"):
        return original
    # Preserve the old absolute envelope as an independent lower floor.
    return np.maximum(original, 2 * forces(F, key, links)[-1].max(1))


def equilibrium(F, key, links, arm, h, a):
    """Solve all signed combinations. Axial and shear bundles remain distinct.
    Local datum at link centroid. Check each joint and both boundary wrenches.
    """
    fan = links["fan"]
    r, u, z = fan["radius"], fan["seat"], fan["z"]
    dz = z - key["height"] / 2
    if not 0 < key["side"] / 2 < u < r or dz <= 0:
        raise ValueError("Geometría incompatible con el abanico de la llave")
    eq = region.equilibrium(F, arm - dz, r, h, a)
    w, e, front, back, top = forces(F, key, links)
    drop = w * dz / (r - u)
    down = (np.roll(front, 1, axis=1) + np.roll(back, 2, axis=1)) * dz / (r - u)
    n = len(F)
    pts = np.zeros((n, 28, 3))
    pts[:, :16] = eq["nodes"]
    loads = np.zeros_like(pts)
    loads[:, 4:16] = eq["forces"][:, 4:]
    loads[:, 4:8, 2] += down
    bars = []
    for i, j, v in eq["bars"]:
        if i < 4 and j < 4:
            v = top[:, i]
        elif i < 4 and j == i + 4:
            v = v - down[:, i]
        bars.append((i, j, v))
    struts = []
    angles = []
    for j, N in enumerate(region.EDGES):
        t = region.EDGES[(j + 1) % 4]
        k, l, m = 16 + j, 20 + j, 24 + j
        pts[:, k, :2] = N * key["side"] / 2 + e[:, j, None] * t
        pts[:, k, 2] = dz
        pts[:, l, :2] = N * u + e[:, j, None] * t
        pts[:, l, 2] = dz
        pts[:, m, :2] = pts[:, l, :2]
        pts[:, m, 2] = -h
        loads[:, k, :2] = w[:, j, None] * N
        loads[:, m, 2] = -drop[:, j]
        bars.extend([(k, l, -w[:, j]), (l, m, drop[:, j])])
        for target, share in (((j + 1) % 4, front), ((j + 2) % 4, back)):
            vec = pts[:, l] - pts[:, target]
            length = np.linalg.norm(vec, axis=1)
            axial = share[:, j] * length / (r - u)
            bars.append((l, target, -axial))
            struts.append(axial)
            angles.append(np.degrees(np.arccos(np.max(abs(vec), axis=1) / length)))
    residual = loads.copy()
    for i, j, v in bars:
        vector = pts[:, j] - pts[:, i]
        vector *= (v / np.linalg.norm(vector, axis=1))[:, None]
        residual[:, i] += vector
        residual[:, j] -= vector
    error = abs(residual).max((1, 2))
    target = np.column_stack((shift(F, arm)[:, 1:], F[:, 5]))
    for ids, sign in (
        ([8, 9, 10, 11, 16, 17, 18, 19], 1),
        ([4, 5, 6, 7, 12, 13, 14, 15, 24, 25, 26, 27], -1),
    ):
        moment = np.cross(pts[:, ids], loads[:, ids]).sum(1)
        error = np.maximum(error, abs(loads[:, ids].sum(1) + sign * F[:, :3]).max(1))
        error = np.maximum(error, abs(moment + sign * target).max(1) / max(r, h))
    eq.update(
        nodes=pts,
        bars=bars,
        forces=loads,
        error=error,
        drop=drop,
        down=down,
        top=top,
        w=w,
        e=e,
        angles=np.array(angles).min(0),
        struts=np.array(struts).max(0),
    )
    return eq


def design(base, actions, o, objective, limit):
    """Envelope for a candidate. An overstressed strut remains inspectable,
    never an admissible design. All geometry and demand comes from this base.
    """
    labels, loads = zip(*actions)
    F = np.array(loads, dtype=float)
    if not np.isfinite(F).all() or F.shape != (len(labels), 6):
        raise ValueError("Acciones inválidas en la llave")
    c = base["cage"]
    hp = base["foundation"]["hairpins"]
    k = base["key"]
    t = base["transfer"]["links"]
    fan = t["fan"]
    r, z, u = fan["radius"], fan["z"], fan["seat"]
    a, reserved, capacity, inside = region._bundles(hp)
    H = c["depth"]
    fy = min(c["fy"], 420)
    fc = o["fc"]
    cover = c["cover"]
    # Two radial rows of six U14 per face. Outer U16 legs are tangent to
    # the outer link. Leave all alternating mid-face closures unobstructed.
    db = 16
    bend = db * 3.5
    offset = (max(t["spans"]) - t["diameter"] - db) / 2
    first = t["sleeve"]["length"] / 2 + db / 2 + bend + 35
    last = offset - 2 * bend - 70
    stations = np.linspace(first, last, 4)
    rows = [u - 28, u + 28]
    outer = min(u - 28 - 7 - 40, k["side"] / 2)
    centers = np.linspace(75, outer - 49, 3)
    gap = min(centers[1] - centers[0] - 98, 2 * (centers[0] - 49), 56)
    # The hook centreline must stay inside the cover to the recess and
    # clear of the innermost leg and head of every anchor.
    if (
        gap < 39
        or hp["inside"] - (u + 28 + 7) < max(25, hp["diameter"])
        or offset - inside - db / 2 < 40
        or stations[1] - first - 2 * bend < db + 40
        or offset - db / 2 - (min(t["spans"]) + t["diameter"]) / 2 < 25
        or abs(np.asarray(base["centers"])).max(1).min() - base["transfer"]["head"] / 2 - u - 35 < 25
        or centers[-1] <= k["side"] / 8
    ):
        return dict(issues=["Sin holgura para las U de desvío o los manguitos."])

    def development(d, s):
        return ceil(max(300, fy * d / (1.1 * sqrt(fc) * min(2.5, s / (2 * d)))))

    vertical = max(c["ld"], development(c["diameter"], c["span"] / 2 - offset))
    pin = max(hp["ld"], development(hp["diameter"], offset - inside + hp["diameter"] / 2))
    extension = max(0, pin - hp["embed"])
    ld = development(db, min(2 * first - 2 * bend, stations[1] - first - 2 * bend, 56))
    ld14 = development(14, gap)
    hook = ceil(max(150, 8 * db, 0.24 * fy * db / sqrt(fc)))
    width = 2 * min(r - k["pocket"] / 2, c["side"] / 2 - cover - r)
    area = pi * db**2 / 4
    small = pi * 14**2 / 4
    rho = (c["area"] + 2 * len(hp["pins"]) * pi * hp["diameter"] ** 2 / 4 + 64 * area + 96 * small) / c[
        "side"
    ] ** 2
    arm = base["thickness"] + base["grout"] + z
    stress = 0.75 * 0.85 * 0.40 * fc
    node = 0.75 * 0.85 * 0.60 * fc
    best = None
    tested = passing = 0
    for socket in range(350, min(1000, int(limit - region.RESERVE - max(ld, ld14))) + 1, 50):
        h = H + socket - z
        eq = equilibrium(F, k, t, arm, h, a)
        angle = float(np.degrees(np.arctan2(h, 2 * r)))
        # Resolve the eccentric inner tie force on the actual 12 U bars of
        # each face. Redistribute from the far end first without compression.
        ecc = abs(eq["e"])
        peakU = np.zeros_like(ecc)
        for j, levers in enumerate(([centers[-1]], [centers[-1], centers[-2]], list(centers[::-1]))):
            y = levers[-1]
            factor = (y + ecc) / (6 * y + sum(v - y for v in levers))
            peakU = np.maximum(peakU, factor / 2)
        pressure = eq["w"] * (1 + 6 * ecc / k["side"]) / (k["side"] * k["height"])
        height = min(k["height"], (t["rows"] - 1) * t["pitch"] + t["diameter"])
        # Limit each split branch to its tributary half of the bearing
        # face. No implicit increase of beta_s for a surrounding cage.
        branch = height * k["side"] / 2
        controls = {
            "Equilibrio nodal y global": eq["error"] / 1.0e-4,
            "Ángulo de bielas a tirantes": 25 / np.minimum(eq["angles"], min(angle, 90 - angle)),
            "Nudo de contacto de la llave": pressure.max(1) / node,
            "Bielas de apertura de la llave": eq["struts"] / (stress * branch),
            "U interiores de desvío": (peakU * eq["drop"]).max(1) / (0.75 * fy * 2 * small),
            "Anclaje superior de U": max(
                hook / (z - cover), ceil(max(150, 112, 0.24 * fy * 14 / sqrt(fc))) / (k["height"] / 2 - cover)
            ),
            "Cercos exteriores · apertura y corte": 2 * eq["top"].max(1) / t["capacity"],
            "Horquillas · axial y flexión": ((np.maximum(-eq["normal"], 0) + reserved) / capacity).max(1),
            "U exteriores de transferencia": np.maximum(0, eq["outgoing"] - eq["down"]).max(1)
            / (0.75 * fy * 16 * area),
            "Cuantía longitudinal total": rho / 0.06,
        }
        for dt in (16, 20, 25):
            pitch = ceil((dt + 25) / 5) * 5
            hoop = offset + (db + dt) / 2
            for rings in range(4, 25):
                band = (rings - 1) * pitch + dt
                need = (
                    max(max(vertical, pin, hp["embed"]), ceil(socket + band / 2 + max(ld, ld14)))
                    + region.RESERVE
                )
                if band / 2 > socket - region.RESERVE or need > limit:
                    break
                thickness = min(width, band * 2 * r / np.hypot(h, 2 * r))
                # Incoming diagonal and any net compression in the vertical
                # chord have a common nodal bearing area at the cap.
                incident = eq["diagonal"] + np.roll(eq["diagonal"], 1, axis=1)
                compression = incident + np.maximum(eq["down"] - eq["outgoing"], 0)
                checks = dict(controls)
                checks.update(
                    {
                        "Bielas hasta el encepado": eq["diagonal"].max(1) / (stress * width * thickness),
                        "Nudos inferiores de esquina": compression.max(1) / (node * width * band),
                        "Cercos en el encepado": eq["horizontal"].max(1)
                        / (0.75 * fy * pi * dt**2 / 4 * rings),
                    }
                )
                ratios = {name: float(np.max(v)) for name, v in checks.items()}
                control = max(ratios, key=ratios.get)
                peak = ratios[control]
                tested += 1
                passing += int(peak <= 1)

                def length(d, radius, embedded):
                    return pi * radius + 2 * (H + socket + band / 2 + embedded - cover - d / 2 - radius)

                kg = DENSITY * (
                    32 * area * length(db, bend, ld)
                    + 48 * small * length(14, 49, ld14)
                    + rings * (8 * hoop + 20 * dt) * pi * dt**2 / 4
                    + (vertical - c["ld"]) * c["area"]
                    + extension * 2 * len(hp["pins"]) * pi * hp["diameter"] ** 2 / 4
                )
                rank = (
                    max(1, peak),
                    sum(v > 1 for v in ratios.values()),
                    {"DEPTH": need, "MARGIN": peak, "MASS": kg}[objective],
                    kg,
                )
                if best and rank >= best[0]:
                    continue
                rows_out = [
                    dict(
                        name=name,
                        case=labels[int(np.argmax(v))] if np.ndim(v) else "Geometría",
                        ratio=ratios[name],
                    )
                    for name, v in checks.items()
                ]
                best = (
                    rank,
                    eq,
                    checks,
                    dict(
                        rows=rows_out,
                        peak=peak,
                        control=control,
                        angle=angle,
                        z=z,
                        socket=socket,
                        required=need,
                        kg=kg,
                        extension=extension,
                        width=width,
                        band=band,
                        thickness=float(thickness),
                        dt=dt,
                        pitch=pitch,
                        rings=rings,
                        hoop=hoop,
                        db=db,
                        bend=bend,
                        count=32,
                        stations=stations.tolist(),
                        r=r,
                        a=a,
                        hook=hook,
                        offset=offset,
                        vertical=vertical,
                        pin=pin,
                        ld=ld,
                        fan=dict(
                            **fan,
                            levels=t["rows"],
                            contact=k["height"] / 2,
                            inner=rows,
                            centers=centers.tolist(),
                            count=48,
                            ld=ld14,
                            angle=float(eq["angles"].min()),
                            area=branch,
                            strutKN=float(eq["struts"].max() / 1000),
                            capacityKN=stress * branch / 1000,
                            chordKN=float(eq["top"].max() / 1000),
                            deviationKN=float(eq["drop"].max() / 1000),
                        ),
                    ),
                )
    if best is None:
        return dict(issues=["No hay espacio para desarrollar los tirantes en el encepado."])
    _, eq, checks, out = best
    if not all(np.isfinite(v).all() for v in checks.values()):
        raise ValueError("Esfuerzo no finito en el abanico")
    i = int(np.argmax(max((v for v in checks.values() if np.ndim(v)), key=lambda v: float(v.max()))))
    return dict(
        out,
        objective=objective,
        tested=tested,
        passing=passing,
        cases=len(labels),
        case=labels[i],
        residual=float(eq["error"].max()),
        diagram=region._diagram(dict(eq, nodes=eq["nodes"][i]), i, z),
        issues=[row["name"] for row in out["rows"] if row["ratio"] > 1],
    )


def cap_boundary(base, F):
    """Return fixed attachment points and actions on the cap in mm and N.

    Stationary pairs for each inner group preserve the vertical resultant
    and its eccentricity. No transfer of an independent 7.5 envelope.
    """
    t = base["transfer"]
    s = t["pedestalSTM"]
    f = s["fan"]
    h = base["cage"]["depth"] + s["socket"] - s["z"]
    arm = base["thickness"] + base["grout"] + s["z"]
    eq = equilibrium(F, base["key"], t["links"], arm, h, s["a"])
    if not np.isfinite(eq["error"]).all() or eq["error"].max() > 1e-4:
        raise ValueError("El abanico de la llave no equilibra el encepado.")
    ids = [4, 5, 6, 7, 12, 13, 14, 15]
    pts = eq["nodes"][0, ids].tolist()
    loads = -eq["forces"][:, ids].copy()
    ties = np.zeros_like(loads)
    v = f["centers"][-1]
    if np.any(abs(eq["e"]) > v):
        raise ValueError("Excentricidad fuera de los tirantes de desvío")
    for j, N in enumerate(region.EDGES):
        for i, sign in enumerate((-1, 1)):
            xy = N * f["seat"] + sign * v * region.EDGES[(j + 1) % 4]
            pts.append([*xy, -h])
            ties[:, 2 * j + i, 2] = eq["drop"][:, j] * (1 + sign * eq["e"][:, j] / v) / 2
    points = np.array(pts)
    forces = np.concatenate((loads, ties), axis=1)
    moment = np.column_stack((shift(F, arm)[:, 1:], F[:, 5]))
    if not (
        np.allclose(forces.sum(1), -F[:, :3], atol=1e-4, rtol=0)
        and np.allclose(np.cross(points, forces).sum(1), -moment, atol=1e-3, rtol=0)
    ):
        raise ValueError("Pérdida de equilibrio en la interfaz del encepado.")
    return points, forces
