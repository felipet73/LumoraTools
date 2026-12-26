"""Local 3D lower-bound *trial* mechanisms, N, mm, MPa.

Anchor-head fans and a cellular steel lug. This is not a global lower bound:
the transition to the pedestal, anchorage and cyclic detailing require review.
"""

from math import ceil, hypot, pi, sqrt

import numpy as np

from .metal_pedestal import DENSITY


def face_loads(F, side):
    """Resultants at quarter points of unilateral contact on half faces.
    Positive forces act outwards. The transverse axis is z cross normal.
    """
    normals = np.array([[1, 0], [0, 1], [-1, 0], [0, -1]])
    transverse = np.roll(normals, -1, axis=0)
    xy = (
        normals[:, None, :] * 0.5 + transverse[:, None, :] * np.array([-0.25, 0.25])[None, :, None]
    ) * side
    direct = np.maximum(0, F[:, :2] @ normals.T) / 2
    torque = np.maximum(0, F[:, 5:6] * [1, -1]) / side
    return xy, normals, direct[:, :, None] + torque[:, None, :]


def box_section(F, key, col, fc, steel, max_plate):
    """Size a sealed square cell with full-height welded diaphragms.

    The exterior alone carries the global stresses. No benefit for filling
    the cells. Internal webs support the two flanges and column web.
    """
    side, h = key["side"], key["height"]
    length = h / 2 + key["arm"]
    d, b, tw, tf = col["section"][:4]
    flange = (d - tf) / 2
    _, _, patch = face_loads(F, side)
    pressure = patch.max(axis=(1, 2)) * 2 / (side * h)
    shear = abs(F[:, :2]).sum(1)
    moment = shear * (key["arm"] + max_plate) + abs(F[:, 3:5]).sum(1)
    fy, fu = steel
    for wall in (25, 32, 40, 50, 60, 70, 80, 90, 100):
        inner = side - 2 * wall
        if inner < max(d + wall, b + wall) or wall < max(tw, tf) or flange < 2 * wall:
            continue
        # Three inner webs across the depth, one through the column web.
        pitch = max(flange, (side - wall) / 2)
        clear = pitch - wall
        modulus = (side**4 - inner**4) / (6 * side)
        sigma = moment / modulus + abs(F[:, 2]) / (side**2 - inner**2)
        tau = shear / (2 * wall * inner) + abs(F[:, 5]) / (2 * (side - wall) ** 2 * wall)
        local = 0.75 * pressure * (pitch / wall) ** 2
        checks = {
            "Cajón · pared y raíz": np.hypot(sigma + local, sqrt(3) * tau) / (0.9 * fy),
            "Cajón · CJP": (sigma + local + tau / 0.6) / (0.75 * min(fu, 490)),
            "Cajón · panel": np.full(len(F), clear / (wall * 1.12 * sqrt(200000 / fy))),
            "Llave · media cara": pressure / (0.65 * 0.85 * fc),
            "Llave · nodo lateral": pressure / (0.75 * 0.85 * 0.6 * fc),
        }
        if any(v.max() > 1 for v in checks.values()):
            continue
        area = side**2 - inner**2 + wall * (4 * inner - 3 * wall)
        # Full closure plate at the lower end, no double counting corners.
        volume = area * (length - wall) + wall * side**2
        box = dict(
            wall=wall,
            flange=flange,
            web=bool(col["web"]),
            length=length,
            pitch=pitch,
            volume=volume,
            kg=volume * DENSITY,
            pressure=float(pressure.max()),
        )
        return box, checks


def plate_moment(box, side, width, x, strip, q, tension, lug):
    """Bounding strip moments per unit width. Opposing vertical actions.

    Enclose the corner by a diagonal cantilever to the midline of the
    closed box. The root moment of the lug may add in either direction.
    """
    support = (side - box["wall"]) / 2
    m = sqrt(2) * (width / 2 - support)
    a = sqrt(2) * (x - support)
    return np.maximum(q * m * m / 2, tension * a / strip) + lug


def collars(cage, hp, centers, tie, hef, diameter):
    """One mechanically closed horizontal hoop around each group of four legs.
    Stagger adjacent turns in depth if their rectangular clear zones overlap.
    """
    db = diameter
    bend = 3.5 * db
    cover = max(25, db)
    pad = ceil(bend - (bend - (hp["diameter"] + db) / 2) / sqrt(2))
    legs = np.asarray([p["legs"] for p in hp["pins"]]).reshape(-1, 4, 2)
    radii = abs(legs - centers[:, None, :]).max(1)
    run = np.linalg.norm(radii, axis=1)
    spans = radii + pad
    limit = (cage["span"] - cage["diameter"]) / 2
    outside = (abs(centers) + spans).max(1) + db / 2
    inside = (abs(centers) - spans).max(1) - db / 2
    if (
        outside.max() + cover > limit
        or inside.min()
        < tie["spans"][-1] / 2 + tie.get("sleeve", {}).get("od", tie["diameter"]) / 2 + cover
    ):
        return
    # The collar must clear neighbouring vertical legs even when staggered.
    delta = abs(centers[:, None, :] - centers[None, :, :])
    gap = np.linalg.norm(np.maximum(0, delta - spans[:, None, :] - radii[None, :, :]), axis=2)
    np.fill_diagonal(gap, np.inf)
    if gap.min() < (db + hp["diameter"]) / 2 + cover:
        return
    near = np.linalg.norm(np.maximum(0, delta - spans[:, None, :] - spans[None, :, :]), axis=2) < db + cover
    rises = []
    for j, r in enumerate(run):
        rise = int(1.92 * r)
        while any(near[j, i] and abs(rise - z) < db + cover for i, z in enumerate(rises)):
            rise -= db + cover
        if rise < r or hef - rise < hp["crown"] + hp["radius"] + db:
            return
        rises.append(rise)
    area = pi * db**2 / 4
    length = 4 * spans.sum() - len(spans) * (8 - 2 * pi) * bend
    return dict(
        rises=rises,
        spans=(2 * spans).tolist(),
        diameter=db,
        bend=bend,
        kg=length * area * DENSITY,
        capacity=0.75 * cage["fy"] * area,
    )


def checks(T, hp, centers, ring, fc, head, dia):
    """Uniform split between four symmetric branches at EACH head, every case."""
    legs = np.asarray([p["legs"] for p in hp["pins"]]).reshape(-1, 4, 2)
    half = abs(legs - centers[:, None, :]).max(1)
    run = np.linalg.norm(half, axis=1)
    rise = np.array(ring["rises"])
    cosine = rise / np.hypot(run, rise)
    angle = np.minimum(np.degrees(np.arctan2(run, rise)), np.degrees(np.arctan2(rise, half.max(1))))
    net = pi / 4 * (head**2 - dia**2)
    # Tributary horizontal patch per branch, clipped to non-overlapping
    # rectangles bisected between adjacent anchor groups on the grid.
    pitch = np.min(np.diff(np.unique(centers[:, 0])))
    patch = np.minimum(net / 4, np.prod(np.minimum(half, pitch / 2), axis=1))
    cap = 0.75 * 0.85 * 0.60 * fc
    # Four CTT nodes above, one CCT under the fan. Strut area normal
    # to each axis bounded by horizontal patch times its direction cosine.
    ratio = {
        "Bielas · compresión": T / (4 * cap * patch * cosine**2),
        "Nudos · CCT": T / (0.75 * 0.85 * 0.80 * fc * net),
        "Nudos · CTT": T / (4 * cap * patch),
        "Tirantes · collar": T * half.max(1) / (4 * rise * ring["capacity"]),
        "Tirantes · verticales": T / (2 * hp["capacity"]),
        "Bielas · ángulo": np.broadcast_to(25 / angle, T.shape),
        "Cabeza · flexión": 3
        * (T / net)
        * ((head - dia) / (2 * dia)) ** 2
        * (1 + 2 * (head - dia) / (3 * dia))
        / (0.9 * 379),
    }
    return {k: v.max(1) for k, v in ratio.items()}, float(angle.min())


def fan(hp, center, index, ring, hef, force, case):
    """One statically admissible truss. Positive z up, tension positive."""
    if not np.isfinite(force) or force < 0:
        raise ValueError("Tracción inválida en el anclaje")
    rise = ring["rises"][index]
    a, b = hp["pins"][2 * index : 2 * index + 2]
    xy = np.array(a["legs"] + b["legs"][::-1])
    nodes = np.array([[*center, -hef]] + [[*v, rise - hef] for v in xy] + [[*v, -hp["end"]] for v in xy])
    residual = np.zeros_like(nodes, dtype=float)
    residual[0, 2] = force
    residual[5:, 2] = -force / 4
    bars = []

    def add(i, j, axial):
        diff = nodes[j] - nodes[i]
        unit = diff / np.linalg.norm(diff)
        residual[i] += axial * unit
        residual[j] -= axial * unit
        bars.append(dict(a=i, b=j, force=float(axial)))

    for j, p in enumerate(xy):
        add(0, j + 1, -force * hypot(np.linalg.norm(p - center), rise) / (4 * rise))
        add(j + 1, j + 5, force / 4)
        k = (j + 1) % 4
        add(j + 1, k + 1, force * np.linalg.norm(p - xy[k]) / (8 * rise))
    err = float(abs(residual).max())
    if not np.isfinite(err) or err > 1e-7 * max(1, force):
        raise ValueError("El abanico de anclaje no está en equilibrio")
    return dict(
        nodes=nodes.tolist(), bars=bars, residual=err, case=case, anchor=index + 1, tension=float(force)
    )
