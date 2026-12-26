"""Equivalent extended nodal zones, in mm. Preliminary geometry, not head bearing.

Evaluate each incident strut and external resultant on its own normal section.
A central slice through a finite annular cylinder is a clipped ellipse. This
idealisation cannot establish actual diffusion, confinement or development.
"""

from math import pi, sqrt
import numpy as np


def section(radius, half_height, bore, vertical):
    """Net central section for absolute vertical direction cosine(s)."""
    c = np.clip(np.abs(vertical), 0.0, 1.0)
    if half_height <= 0 or radius <= bore:
        return np.zeros_like(c)
    # In-plane coordinates x,y: c² x²+y² <= R² and |x| sin(theta) <= h.
    x = half_height / np.sqrt(np.maximum(1e-30, 1 - c * c))

    def disk(r):
        if not r:
            return 0
        u = np.minimum(1, c * x / r)
        integral = np.arcsin(u) + u * np.sqrt(1 - u * u)
        return np.where(c < 1e-10, 4 * r * x, 2 * r * r * integral / np.maximum(c, 1e-30))

    return np.maximum(0, disk(radius) - disk(bore))


def directions(pairs, compression, axis, external, labels):
    """A bar has fixed direction, so keep only its peak compression, in kN."""
    items = [[] for _ in range(external.shape[1])]
    for j, (u, v) in enumerate(pairs):
        k = int(compression[:, j].argmax())
        force = float(compression[k, j])
        if force > 1e-7:
            for a, b in ((u, v), (v, u)):
                items[a].append(
                    (
                        force,
                        abs(axis[j, 2]),
                        labels[k],
                        int(b) + 1,
                        (axis[j] if a == u else -axis[j]).tolist(),
                    )
                )
    return items, external, labels


def effective(face, members, loads, labels, fc, radius, half_height, bore=0):
    force = np.linalg.norm(loads, axis=1) / 1000
    vertical = np.divide(abs(loads[:, 2]), 1000 * force, out=np.ones_like(force), where=force > 0)
    # Local NEC tests are separate loads, never added to the simultaneous field.
    f = np.r_[force, [v[0] for v in members]]
    c = np.r_[vertical, [v[1] for v in members]]
    areas = section(radius, half_height, bore, c)
    required = f * 1000 / (0.75 * 0.85 * 0.60 * fc)
    k = int(np.argmax(required / np.maximum(1e-12, areas)))
    member = members[k - len(force)] if k >= len(force) else None
    normal = (
        member[4]
        if member and len(member) > 4
        else ((loads[k] / (1000 * force[k])).tolist() if not member and force[k] > 0 else [0.0, 0.0, 1.0])
    )
    # The project may restrict the effective transfer area. Never use a
    # larger certified face to bypass a smaller available normal section.
    provided = face.get("areaMM2")
    net = np.minimum(areas, provided) if provided is not None else areas
    j = int(np.argmax(required / np.maximum(net, 1e-12)))
    m = members[j - len(force)] if j >= len(force) else None
    face["stress"] = dict(
        areaMM2=float(net[j]),
        demandKN=float(f[j]),
        stressMPa=float(1000 * f[j] / net[j]) if net[j] > 0 else None,
        limitMPa=0.75 * 0.85 * 0.60 * fc,
        ratio=float(required[j] / net[j]) if net[j] > 0 else None,
        case=m[2] if m else labels[j],
        neighbour=m[3] if m else None,
        documented=provided is not None,
        normal=(
            m[4]
            if m and len(m) > 4
            else ((loads[j] / (1000 * force[j])).tolist() if not m and force[j] > 0 else [0.0, 0.0, 1.0])
        ),
    )
    face["computed"] = dict(
        normal=normal,
        radiusMM=float(radius),
        heightMM=float(2 * half_height),
        boreMM=float(bore),
        areaMM2=float(areas[k]),
        requiredMM2=float(required[k]),
        demandKN=float(f[k]),
        cosine=float(c[k]),
        case=member[2] if member else labels[k],
        neighbour=member[3] if member else None,
        ratio=float(required[k] / areas[k]) if areas[k] > 0 else None,
    )


def joint_radius(s, anchors, diameter):
    # Use the smallest net quarter for all four equivalent corner resultants.
    # Deduct an entire rod hole from each quadrant it touches.
    xy = anchors - s["offset"]
    count = max(
        int(np.all(xy * sign >= -diameter / 2, axis=1).sum())
        for sign in ((1, 1), (1, -1), (-1, 1), (-1, -1))
    )
    return sqrt(max(0, np.prod(s["size"]) / (4 * pi) - count * (diameter / 2) ** 2))


def summary(nodes):
    rows = [f["computed"] for f in nodes if "computed" in f]
    trial = [v.get("trial", v["computed"]) for v in nodes if "computed" in v]
    return dict(
        calculated=len(rows),
        trialExcess=sum(v["ratio"] is None or v["ratio"] > 1 for v in trial),
        critical=max((v["ratio"] or 0 for v in rows), default=0),
        excess=sum(v["ratio"] is None or v["ratio"] > 1 for v in rows),
    )


def balance(pairs, forces, axis, external, labels):
    """Recover Fext + sum(N * unit) for every node and simultaneous case in kN."""
    net = np.array(external, float) / 1000
    for j, (u, v) in enumerate(pairs):
        force = forces[:, j, None] * axis[j]
        net[:, u] += force
        net[:, v] -= force
    error = np.linalg.norm(net, axis=2)
    return [
        dict(residualKN=float(error[k, i]), case=labels[k], vectorKN=net[k, i].tolist())
        for i, k in enumerate(error.argmax(0))
    ]


def audit(rows, balances, count):
    if not rows or len(balances) - len(rows) not in (0, 1):
        raise ValueError("El campo de fuerzas no coincide con las caras nodales.")
    # Some layouts have a separate resultant at the centre for cap
    # self-weight. Check equilibrium there too, without inventing a face.
    ids = set()
    for face in rows:
        i = face.pop("fieldIndex")
        if not 0 <= i < len(balances) or i in ids:
            raise ValueError("Identificación de cara nodal duplicada o inválida.")
        ids.add(i)
        face["balance"] = dict(balances[i], id=i + 1)
    return dict(
        faces=len(rows),
        nodes=len(balances),
        cases=count,
        peak=max(f["stress"]["ratio"] or 0 for f in rows),
        pending=sum(not f["stress"]["documented"] for f in rows),
        failed=sum(f["outside"] or f["stress"]["ratio"] is None or f["stress"]["ratio"] > 1 for f in rows),
        imbalance=sum(t["residualKN"] > 1e-5 for t in balances),
        residualKN=max(t["residualKN"] for t in balances),
    )


def surface(shape, normal):
    """Tessellate the clipped normal annulus in millimetres, retaining the bore."""
    n = np.array(normal, float)
    u = np.cross(n, [0.0, 0.0, 1.0])
    if np.linalg.norm(u) < 1e-10:
        u = np.array([1.0, 0.0, 0.0])
    else:
        u /= np.linalg.norm(u)
    v = np.cross(n, u)
    R = shape["radiusMM"]
    bore = shape["boreMM"]
    if R <= bore or shape["heightMM"] <= 0:
        return [], []
    stop = min(R / max(1e-15, abs(n[2])), shape["heightMM"] / (2 * max(1e-15, abs(v[2]))))
    span = stop * np.sin(np.linspace(-pi / 2, pi / 2, 97))
    if bore and abs(n[2]) * stop > bore:
        span = np.unique(np.r_[span, bore / abs(n[2]), -bore / abs(n[2])])
    verts = []
    polys = []
    for side in (-1, 1):
        for j, x in enumerate(span):
            for radius in (bore, R):
                y = side * sqrt(max(0, radius**2 - (x * n[2]) ** 2))
                verts.append(v * x + u * y)
            if j:
                i = len(verts) - 4
                for face in ((i, i + 1, i + 3), (i, i + 3, i + 2)):
                    a, b, c = [verts[k] for k in face]
                    if np.linalg.norm(np.cross(b - a, c - a)) > 1e-8:
                        polys.append(face if side == 1 else face[::-1])
    return verts, polys
