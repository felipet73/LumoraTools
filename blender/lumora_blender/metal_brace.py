"""Concentric X bracing for orthogonal frame bays. N, mm, MPa.
Each tube is continuous in the analysis, pin ended, full length for buckling.
"""

from math import pi, sqrt
import numpy as np

from .metal_member import E
from .structural_loads import checked

# Trial round ERW HSS (OD, nominal wall). Confirm availability and grade.
# ASTM A500 Gr B, round. AISC 360-10 B4.2 and AISC 341-10 A3.
FY, FU, RY = 290.0, 400.0, 1.4
SERIES = (
    (88.9, 4.8),
    (114.3, 6.4),
    (139.7, 6.4),
    (168.3, 8),
    (193.7, 9.5),
    (219.1, 9.5),
    (219.1, 12.7),
    (244.5, 12.7),
    (273, 12.7),
    (273, 15.9),
    (323.9, 15.9),
    (355.6, 15.9),
    (406.4, 19.1),
    (457, 22.2),
)


def section(d, t, L, K):
    """Unslotted round HSS, full effective area. No relaxation of the NEC slenderness limit."""
    te = 0.93 * t
    inner = d - 2 * te
    area = pi / 4 * (d * d - inner * inner)
    r = sqrt((d * d + inner * inner) / 16)
    slender = K * L / r
    fe = pi * pi * E / slender**2
    fcr = FY * 0.658 ** (FY / fe) if FY / fe <= 2.25 else 0.877 * fe
    pn = area * fcr
    # Use nominal wall for estimated weight, design wall for stiffness and resistance.
    kg = pi * t * (d - t) * L * 7.85e-6
    return dict(
        d=d,
        t=t,
        te=te,
        area=area,
        r=r,
        kg=kg,
        slender=slender,
        limit=4 * sqrt(E / FY),
        compact=(d / te) / (0.038 * E / FY),
        phiT=min(0.9 * FY, 0.75 * FU) * area,
        phiC=0.9 * pn,
        expectedT=RY * FY * area,
        expectedC=1.1 * RY * pn,
        expectedM=1.1 * RY * FY * (d**3 - inner**3) / 6,
    )


def layout(bars, nodes, o):
    axes = o["braceAxes"]
    if axes not in ("NONE", "X", "Y", "XY"):
        raise ValueError("Selecciona los ejes de arriostramiento")
    if axes == "NONE":
        return []
    K = checked(o["braceK"], "K de la diagonal", 1, 3)
    maximum = checked(o["braceMax"], "diámetro máximo", 89, 457)
    checked(o["braceDrift"], "deriva objetivo (%)", 0.05, 2)
    # Each upper beam requires two columns between the same consecutive floors.
    levels = sorted({n[2] for n in nodes})
    below = {tuple(r["b"]): tuple(r["a"]) for r in bars if r["kind"] == "COLUMN"}
    bays = []
    for r in bars:
        axis = "XY"[r["web"]]
        if r["kind"] != "BEAM" or axis not in axes or r.get("noBrace"):
            continue
        a, b = tuple(r["a"]), tuple(r["b"])
        i, j = below.get(a), below.get(b)
        if not i or not j or i[2] != j[2] or levels[levels.index(a[2]) - 1] != i[2]:
            raise ValueError(
                r["name"] + " · Divide las columnas del vano en niveles consecutivos o excluye esta viga"
            )
        length = float(np.linalg.norm(np.subtract(b, i)))
        catalog = [section(d, t, length, K) for d, t in SERIES if d <= maximum]
        if not catalog:
            raise ValueError("Sin diagonales en la serie")
        index = next(
            (k for k, p in enumerate(catalog) if p["compact"] <= 1 and p["slender"] <= p["limit"]),
            len(catalog) - 1,
        )
        pairs = [(nodes.index(i), nodes.index(b)), (nodes.index(j), nodes.index(a))]
        bays.append(
            dict(
                name=r["name"],
                axis=axis,
                level=a[2],
                pairs=pairs,
                length=length,
                catalog=catalog,
                index=index,
            )
        )
    for axis in axes:
        for z in levels[1:]:
            if not any(b["level"] == z and b["axis"] == axis for b in bays):
                raise ValueError(f"Falta un vano arriostrado en {axis} a Z {z / 1000:g} m")
    return bays


def members(bays):
    return [
        dict(
            name=b["name"],
            axis=b["axis"],
            level=b["level"],
            length=b["length"],
            i=i,
            j=j,
            side=k,
            **b["catalog"][b["index"]],
        )
        for b in bays
        for k, (i, j) in enumerate(b["pairs"])
    ]


def assemble(diagonals, nodes, K, F, masses):
    elements = []
    for d in diagonals:
        i, j = d["i"], d["j"]
        ids = np.r_[6 * i : 6 * i + 3, 6 * j : 6 * j + 3]
        unit = np.subtract(nodes[j], nodes[i]) / d["length"]
        delta = np.hstack((-np.eye(3), np.eye(3)))
        row = unit @ delta
        force = row * (E * d["area"] / d["length"])
        K[np.ix_(ids, ids)] += np.outer(row, force)
        # P-Delta chord term normal to the axis, tension stiffening omitted.
        geo = (delta.T @ delta - np.outer(row, row)) / d["length"]
        elements.append((ids, force, geo))
        weight = d["kg"] * 9.80665 / 2
        F[ids[[2, 5]], 0] -= weight
        masses[[i, j], 0] += weight / 1000
    return elements


def lines(diagonals, nodes):
    """NEC 8.2. Group parallel bays within 10% of the transverse plan dimension.
    Limit the span of the entire group to prevent chains of nearby lines.
    """
    for axis, perp in (("X", 1), ("Y", 0)):
        offsets = [n[perp] for n in nodes]
        limit = (max(offsets) - min(offsets)) / 10
        groups = {}
        for d in sorted((d for d in diagonals if d["axis"] == axis), key=lambda d: offsets[d["i"]]):
            y = offsets[d["i"]]
            level = d["level"]
            if level not in groups or y - groups[level][0]["line"] > limit:
                if level in groups:
                    yield groups[level]
                groups[level] = []
            d["line"] = groups[level][0]["line"] if groups[level] else y
            groups[level].append(d)
        yield from groups.values()


def assess(diagonals, model, nodes, o):
    """Axial forces positive in tension. Evaluate X pairs together, both earthquake signs."""
    failed = set()
    level_drift = {}
    for d in diagonals:
        i, j = d["i"], d["j"]
        unit = np.subtract(nodes[j], nodes[i]) / d["length"]
        axis = "XY".index(d["axis"])
        tension = compression = 0.0
        tc = cc = "–"
        d["shares"] = {}
        for case in model["cases"]:
            label = case["case"]
            disp = np.subtract(case["motion"][j][:3], case["motion"][i][:3])
            force = float(unit @ disp) * E * d["area"] / d["length"]
            if case["design"]:
                if force > tension:
                    tension, tc = force, label
                if -force > compression:
                    compression, cc = -force, label
            if label.startswith("E" + d["axis"]):
                d["shares"][label] = (force, abs(force * float(unit[axis])))
        checks = {
            "NEC 8.2 · KL/r": d["slender"] / d["limit"],
            "NEC tabla 4 · D/t": d["compact"],
            "D2 · tracción": tension / d["phiT"],
            "E3 · compresión": compression / d["phiC"],
        }
        d.update(tension=tension, compression=compression, tCase=tc, cCase=cc, checks=checks)
    # Drift must compare vertically aligned nodes, not diagonally opposite corners.
    lookup = {n: k for k, n in enumerate(nodes)}
    levels = sorted({n[2] for n in nodes})
    for z, z0 in zip(levels[1:], levels):
        pairs = [
            (lookup[(n[0], n[1], z0)], k)
            for k, n in enumerate(nodes)
            if n[2] == z and (n[0], n[1], z0) in lookup
        ]
        for axis, letter in enumerate("XY"):
            R = (o.get("site") or o)["r" + letter.lower()]
            level_drift[(z, letter)] = max(
                (
                    0.75 * R * 1.08 * abs(c["motion"][j][axis] - c["motion"][i][axis]) / (z - z0)
                    for c in model["cases"]
                    if c["case"].startswith("E" + letter)
                    for i, j in pairs
                ),
                default=0.0,
            )
    for group in lines(diagonals, nodes):
        shares = []
        for label in group[0]["shares"]:
            forces = [d["shares"][label] for d in group]
            total = sum(h for f, h in forces)
            if total > 1e-6:
                shares.append(sum(h for f, h in forces if f > 0) / total)
        for d in group:
            del d["shares"]
            drift = level_drift[(d["level"], d["axis"])]
            d["checks"]["Deriva de piso"] = drift * 100 / o["braceDrift"]
            d.update(
                drift=drift,
                share=min(shares, default=None),
                shareMax=max(shares, default=None),
                peak=max(d["checks"].values()),
                critical=max(d["checks"], key=d["checks"].get),
            )
            if d["peak"] > 1:
                failed.add(d["name"])
    return failed


def size(bays, nodes, o, run):
    """Enlarge only failing pairs. Never return unanalysed dimensions on exhaustion."""
    history = []
    while True:
        diags = members(bays)
        model, entries = run(diags)
        failed = assess(diags, model, nodes, o) if diags else set()
        if diags:
            history.append(
                dict(
                    kg=sum(d["kg"] for d in diags),
                    peak=max(d["peak"] for d in diags),
                    failed=sorted(failed),
                )
            )
        model.update(braces=diags, braceHistory=history)
        changed = False
        for b in bays:
            if b["name"] in failed and b["index"] + 1 < len(b["catalog"]):
                b["index"] += 1
                changed = True
        if not changed:
            return model, entries


def clearance(model, members):
    """Reserve the same end seats and crossing shown in Blender, in mm.
    These visual allowances do not check a real gusset's limit states.
    """
    ends = {}
    for m in members:
        for node in (m["i"], m["j"]):
            if m["kind"] == "COLUMN":
                for axis in (0, 1):
                    key = node, axis
                    ends[key] = max(ends.get(key, 0), m["section"][int(axis != m["web"])] / 2)
            else:
                ends[node] = max(ends.get(node, 0), m["section"][0] / 2 + 25)
    conflicts = set()
    for d in model["braces"]:
        axis = "XY".index(d["axis"])
        a, b = (model["nodes"][d[k]] for k in ("i", "j"))
        L = d["length"]
        x, z = abs(a[axis] - b[axis]) / L, (b[2] - a[2]) / L
        r = d["d"] / 2
        hub = 1.6 * r / min(x, z)
        d.update(hub=hub, seats=[])
        for node in (d["i"], d["j"]):
            base = ends[node, axis]
            h = ends.get(node, 0)
            seat = max((base + r) / x, (h + r) / z, 4 * r)
            d["seats"].append((base, h, seat))
            if hub > 0.20 * L or seat + hub >= 0.47 * L:
                conflicts.add(d["name"])
    return [name + " · Falta espacio para la cartela o el cruce indicativo" for name in sorted(conflicts)]


def reviews(model, o):
    rows = model["braces"]
    if not rows:
        return []
    notes = []
    for axis in o["braceAxes"]:
        group = [d for d in rows if d["axis"] == axis]
        if any(d["share"] is None for d in group):
            notes.append(f"Eje {axis} · Falta demanda sísmica para verificar el reparto de tracción")
        if any(d["share"] is not None and (d["share"] < 0.30 or d["shareMax"] > 0.70) for d in group):
            notes.append(f"Eje {axis} · Revisar reparto 30–70 % por línea y excepción de compresión")
        if any(d["peak"] > 1 for d in group):
            notes.append(
                f"Eje {axis} · Serie agotada. Revisar diámetro máximo, esbeltez, resistencia y deriva"
            )
    notes.append(
        "PEAC · Verificar por capacidad cartelas, cruces, columnas y bases. Revisar compatibilidad con zonas protegidas y R."
    )
    return notes
