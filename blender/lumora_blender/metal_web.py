"""Gravity shear tabs on the weak side of I columns. LRFD screening in N and mm."""

from math import ceil, pi
import numpy as np

from . import metal_member as steel
from .metal_joint import HOLE, PRETENSION


def supports(bars):
    axes = {}
    for r in bars:
        if r["kind"] == "COLUMN":
            for k in ("a", "b"):
                axes.setdefault(tuple(r[k]), set()).add(r["web"])
    return axes


def hinges(r, axes, o):
    if r["kind"] != "BEAM" or not r.get("simpleWeb", o["simpleWeb"]):
        return (False, False)
    return tuple(axes.get(tuple(r[k])) == {1 - r["web"]} for k in ("a", "b"))


def free_warp(mode, releases):
    i = mode in ("BOTH", "I") and not releases[0]
    j = mode in ("BOTH", "J") and not releases[1]
    return "BOTH" if i and j else "I" if i else "J" if j else "FREE"


def condense(k, f, releases):
    """Schur complement including fixed end loads and rotation recovery.
    With two pins the unloaded uniform roll is arbitrary. Tie it to the i-end
    as a reference only. Both torques vanish. Independent roll bracing required.
    """
    if not any(releases):
        return k, f, None
    if np.any(f[[3, 9]]):
        raise ValueError("La placa simple requiere carga centrada o un soporte torsional independiente")
    dofs = [6 * side + a for side, pin in enumerate(releases) if pin for a in (4, 5)]
    dofs.append(9 if releases[1] else 3)
    sub = k[np.ix_(dofs, dofs)]
    rot = np.linalg.solve(sub, k[dofs])
    loads = np.linalg.solve(sub, f[dofs])
    rot[:, dofs] = 0
    kc = k - k[:, dofs] @ rot
    fc = f - k[:, dofs] @ loads
    kc[dofs, :] = 0
    kc[:, dofs] = 0
    fc[dofs] = 0
    kc[[3, 9], :] = 0
    kc[:, [3, 9]] = 0
    return (kc + kc.T) / 2, fc, (dofs, rot, loads)


def pattern(web, support, height, d, count, t, leg):
    edge = ceil(max(35, 1.75 * d) / 5) * 5
    pitch = ceil(max(55, 3 * d) / 5) * 5
    H = 2 * edge + (count - 1) * pitch
    gap = 16
    e = gap + edge
    if H > height or edge > 12 * min(web, t) or pitch > min(300, 24 * min(web, t)):
        return
    # Conservative flexibility screen for a single plate. Confirm available rotation separately.
    if max(web, t) > d / 2 + 1.5 or H - 2 * leg < 4 * leg:
        return
    low, high = steel.fillet_limits(min(t, support), max(t, support))
    if not low <= leg <= high or 2 * leg < 1.25 * t:
        return
    return dict(
        rows=count,
        diameter=d,
        hole=HOLE[d],
        plate=t,
        weld=leg,
        height=H,
        width=e + edge,
        edge=edge,
        pitch=pitch,
        e=e,
        gap=gap,
        pretension=PRETENSION[d],
        zs=[(k - (count - 1) / 2) * pitch for k in range(count)],
    )


def evaluate(g, actions, web, support, grade):
    fy, fu = steel.GRADES[grade]
    H, t, d, r, w = g["height"], g["plate"], g["diameter"], g["rows"], g["weld"]
    edge, hole, pitch, e = g["edge"], g["hole"], g["pitch"], g["e"]
    dh = hole + 2
    thickness = min(t, web)
    # Standard holes. One shear plane, threads included, class A faying surface.
    area = pi * d * d / 4
    lc = min(edge - hole / 2, pitch - hole)
    lever = max(g["zs"]) / sum(z * z for z in g["zs"])
    # Deduct bolt holes from both connected webs, using only the tab height.
    net = H - r * dh
    net_mod = (H**3 / 12 - sum(dh**3 / 12 + dh * z * z for z in g["zs"])) / (H / 2)
    length = H - edge
    block_v = (
        0.75
        * (0.6 * min(fy * length, fu * (length - (r - 0.5) * dh)) + 0.5 * fu * (edge - dh / 2))
        * thickness
    )
    block_n = (
        0.75 * (1.2 * min(fy * edge, fu * (edge - dh / 2)) + 0.5 * fu * (r - 1) * (pitch - dh)) * thickness
    )
    le = H - 2 * w
    tie = steel.fillet_per_mm(w, fy, fu)
    # Eccentric shear applied to the weld group and as a separate bolt-group envelope.
    n, v = np.abs(np.array([[a[2], a[5]] for a in actions]).T)
    moment = v * e
    shear = np.hypot(v / r, n / r + moment * lever)
    flow = np.hypot(v / (2 * le), n / (2 * le) + 3 * moment / le**2)
    checks = {
        "J3 · corte por perno": shear / (0.75 * 372 * area),
        "J3 · deslizamiento A": shear / (0.30 * 1.13 * g["pretension"] * 1000),
        "J3 · aplastamiento y desgarro": shear / (0.75 * fu * thickness * min(1.2 * lc, 2.4 * d)),
        "J4 · corte y axial bruto": v / (0.6 * fy * H * thickness) + n / (0.9 * fy * H * thickness),
        "J4 · fractura neta": (v / 0.6 + n) / (0.75 * fu * net * thickness),
        "J4 · bloque de cortante": v / block_v + n / block_n,
        "Placa · flexión, axial y corte": np.hypot(
            6 * moment / (t * H**2) + n / (H * t), 3**0.5 * 1.5 * v / (H * t)
        )
        / (0.9 * fy),
        "Flexión neta de placa y alma": (moment / net_mod + n / net) / (0.75 * fu * thickness),
        "J2 · doble filete E70": flow / tie,
        "Soporte · corte local": 2 * flow / (0.6 * fy * support),
    }
    ratios = {k: float(x.max()) for k, x in checks.items()}
    critical = max(ratios, key=ratios.get)
    idx = int(checks[critical].argmax())
    return dict(
        checks=ratios,
        critical=critical,
        peak=ratios[critical],
        case=actions[idx][0],
        end=int(actions[idx][1]),
        forces=[float(x[idx]) for x in (n, v)],
        bolt=float(shear.max()),
        flow=float(flow.max()),
    )


def detail(beam, e, cols, panels, o):
    d, b, web, tf = beam["section"]
    height = d - 2 * tf - 2 * max(12, beam["cap"]["seam"] + 5)
    supports = []
    faces = []
    for key in ("i", "j"):
        node = beam[key]
        group = cols[node]
        if len({tuple(c["section"]) for c in group}) != 1:
            raise ValueError("Cambio de sección en el nudo del alma")
        depth, _, tw, flange = group[0]["section"]
        if depth - 2 * flange < b + 2 * max(20, group[0]["cap"]["seam"] + 10):
            raise ValueError("La viga no cabe entre las alas de la columna")
        p = panels.get(node)
        if p and (p["issues"] or d + 16 > p["depth"] - 2 * p["continuity"]):
            raise ValueError("Revisar interferencia con continuidad o refuerzo de panel")
        dbl = p["doubler"] if p else 0
        supports.append(dbl or tw)
        faces.append(tw / 2 + dbl)
    support = min(supports)
    actions = [a for a in e["actions"] if a[1] in (0, 1)]
    if max(abs(a[6]) for a in actions) > 1e-4:
        raise ValueError("Cortante fuera del plano · diseñar soporte transversal independiente")
    best = None
    for count in range(2, 11):
        for diameter in (16, 20, 22, 24, 27, 30):
            for t in (8, 10, 12, 14, 16):
                for leg in range(5, 12):
                    g = pattern(web, support, height, diameter, count, t, leg)
                    lo, _ = steel.fillet_limits(min(t, support), max(t, max(supports)))
                    if leg < lo or not g or sum(faces) + 2 * g["width"] + 20 >= beam["length"]:
                        continue
                    check = evaluate(g, actions, web, support, o["grade"])
                    if check["peak"] <= 1:
                        return dict(**g, **check, faces=faces, support=support)
                    if not best or check["peak"] < best["peak"]:
                        best = check
    if best:
        raise ValueError(f"Sin placa en rango · {best['critical']} {best['peak']:.1%} · {best['case']}")
    raise ValueError("Sin espacio o espesor admisible para placa, soldadura y pernos")


def design(members, entries, joints, panels, o):
    col = {}
    for c in members:
        if c["kind"] == "COLUMN":
            for k in ("i", "j"):
                col.setdefault(c[k], []).append(c)
    by_node = {p["node"]: p for p in panels}
    by_name = {g["name"]: g for g in joints}
    for m, e in zip(members, entries):
        if not any(e["releases"]):
            continue
        g = by_name[m["name"]]
        g.update(kind="WEB", releases=list(e["releases"]))
        if not all(e["releases"]):
            g["error"] = "Extremos mixtos · articulación solo en el alma. Resolver ambos detalles."
            continue
        try:
            g.update(detail(m, e, col, by_node, o))
            g.pop("error", None)
        except ValueError as ex:
            g["error"] = str(ex)
