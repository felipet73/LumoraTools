"""Weak-axis welded moment transfer. Trial detail, not an AISC 358 qualification."""

from math import ceil, pi, sqrt
import numpy as np
from . import metal_member as steel


def ends(r, axes, o):
    if r["kind"] != "BEAM" or not r.get("momentWeb", o["momentWeb"]):
        return (False, False)
    return tuple(axes.get(tuple(r[k])) == {1 - r["web"]} for k in ("a", "b"))


def springs(k, f, connected, joint_k):
    """Condense internal rotations against each node's local y spring.
    Recovery stores absolute member end rotation, not the spring extension.
    """
    dofs = [4 + side * 6 for side, on in enumerate(connected) if on]
    S = np.eye(12)[dofs]
    C = 1e9 * joint_k * np.eye(len(dofs))  # MN m/rad to N mm/rad
    A = k.copy()
    A[dofs, :] = 0
    A[:, dofs] = 0
    coupling = k[dofs, :].copy()
    coupling[:, dofs] = 0
    coupling -= C @ S
    inner = k[np.ix_(dofs, dofs)] + C
    rot = np.linalg.solve(inner, coupling)
    loads = np.linalg.solve(inner, f[dofs])
    kc = A + S.T @ C @ S - coupling.T @ rot
    fc = f.copy()
    fc[dofs] = 0
    fc -= coupling.T @ loads
    return (kc + kc.T) / 2, fc, (dofs, rot, loads)


def _support(group, panel, beam, grade):
    if len({tuple(c["section"]) for c in group}) != 1:
        raise ValueError("Cambio de sección en el nudo del alma")
    d, b, tw, tf = group[0]["section"]
    if d - 2 * tf < beam["section"][1] + 40:
        raise ValueError("Ancho insuficiente entre alas de la columna")
    if panel and panel["issues"]:
        raise ValueError("Panel del eje fuerte pendiente")
    db = panel["doubler"] if panel else 0
    face = tw / 2 + db
    side = b / 2 - face
    if side < 55:
        raise ValueError("Longitud insuficiente para el diafragma")
    # Weak-axis plastic modulus about the local z axis of each column.
    zy = (2 * tf * b**2 + (d - 2 * tf) * tw**2) / 4
    fy = steel.GRADES[grade][0]
    available = sum(zy * max(0, fy - m["compression"] / m["cap"]["A"]) for m in group)
    return dict(
        width=d - 2 * tf,
        face=face,
        side=side,
        support=db or tw,
        tf=tf,
        offset=b / 2 + 65,
        clear=panel["depth"] - 2 * panel["continuity"] if panel else None,
        zy=zy * len(group),
        available=available,
    )


def detail(beam, entry, groups, panels, o):
    """Two external flange plates and a welded vertical shear plate.
    Use a common detail at both ends, including all factored end force sets.
    """
    d, b, w, tf = beam["section"]
    grade = o["grade"]
    fy, fu = steel.GRADES[grade]
    ry = 1.3 if grade == "A36" else 1.1
    seats = [_support(group, panel, beam, grade) for group, panel in zip(groups, panels)]
    clear = beam["length"] - sum(s["offset"] for s in seats)
    if clear < 2 * d:
        raise ValueError("Luz insuficiente para los dos solapes")
    # NEC-SE-AC 8.2, beam/column moment branch. Use full beam target, even
    # when the column branch is lower. Additional checks remain for collectors.
    mp = 1.1 * ry * fy * beam["cap"]["Zx"]
    for seat in seats:
        seat["m82"] = min(mp, 1.1 * ry * fy * seat["zy"])
    gravity = 1.2 * (o["dead"] + beam["cap"]["kgm"] * 0.00980665) + o["live"]
    vcap = 2 * mp / clear + gravity * clear / 2
    actions = [a for a in entry["actions"] if a[1] in (0, 1)]
    n, m, y, v, h, tor = np.abs(np.asarray([a[2:] for a in actions]).T)
    offsets = np.array([seats[int(a[1])]["offset"] for a in actions])
    # Bound projection to the end of the beam and provide a gravity shear allowance.
    mu = np.maximum(m + v * offsets, mp)
    vu = np.maximum(v, vcap)
    transverse = y + h * offsets
    support = min(s["support"] for s in seats)
    shear_height = d - 2 * tf
    web_low, web_high = steel.fillet_limits(min(w, support), max(w, max(s["support"] for s in seats)))
    web_leg = (
        max(
            web_low,
            ceil(float(max(vu)) / (2 * (shear_height - 2 * web_high) * steel.fillet_per_mm(1, fy, fu))),
        )
        if shear_height > 2 * web_high
        else 0
    )
    if not web_low <= web_leg <= web_high or shear_height < 6 * web_leg:
        raise ValueError("Filete de la placa de corte fuera de rango")
    best = None
    for t in (12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 36, 40, 45, 50):
        if any(s["clear"] is not None and d + 2 * t + 12 > s["clear"] for s in seats):
            break
        lever = d + t
        lateral = h / 2 + tor / lever
        lo, hi = steel.fillet_limits(min(t, tf), max(t, tf))
        for leg in range(int(hi), lo - 1, -1):
            width = b - 2 * (leg + 4)
            if width < 60:
                continue
            # Allow the most stressed edge to carry the complete axial envelope.
            pu = np.hypot(n / 2 + mu / lever + 3 * transverse / width, lateral)
            unit = steel.fillet_per_mm(leg, fy, fu)
            lap = ceil(max(5 * t, 4 * leg, 2 * leg + float(max(pu)) / (2 * unit)) / 10) * 10
            if lap > 100 * leg or lap * 2 + 20 > clear:
                continue
            free = max(s["offset"] - s["face"] for s in seats)
            A = width * t
            fe = pi * pi * steel.E / (free * sqrt(12) / t) ** 2
            fcr = fy * 0.658 ** (fy / fe) if fy / fe <= 2.25 else 0.877 * fe
            # Two axial plates in series with their own lap. This upper stiffness
            # estimate omits the column, panel and connection flexibility.
            upper = steel.E * A * lever**2 / (2 * (free + lap / 2)) / 1e9
            cjp = min(2 * s["side"] * min(t, s["tf"]) for s in seats)
            le = shear_height - 2 * web_leg
            ratios = {
                "Placa · fluencia y fractura": pu / (A * min(0.9 * fy, 0.75 * fu)),
                "Placa · pandeo": pu / (0.9 * fcr * A),
                "J2 · filetes de solape": pu / (2 * unit * (lap - 2 * leg)),
                "Diafragma · SRPC laterales": pu / (0.9 * 0.6 * fy * cjp),
                "Placa vertical · corte": vu / (0.9 * 0.6 * fy * shear_height * w),
                "J2 · filetes verticales": vu / (2 * le * steel.fillet_per_mm(web_leg, fy, fu)),
                "Soporte · corte local": vu / (0.9 * 0.6 * fy * le * support),
                "Rigidez de placas": np.full(len(actions), o["jointK"] / upper),
            }
            checks = {k: float(max(vals)) for k, vals in ratios.items()}
            critical = max(checks, key=checks.get)
            peak = checks[critical]
            idx = int(ratios[critical].argmax())
            if peak <= 1:
                return dict(
                    plate=t,
                    width=width,
                    weld=leg,
                    lap=lap,
                    webLeg=web_leg,
                    webPlate=w,
                    seats=seats,
                    case=actions[idx][0],
                    end=int(actions[idx][1]),
                    checks=checks,
                    peak=peak,
                    critical=critical,
                    mu=float(max(mu)),
                    vu=float(max(vu)),
                    pu=float(max(pu)),
                    mp=mp,
                    jointK=o["jointK"],
                    upper=upper,
                    rotation=float(max(m)) / (o["jointK"] * 1e9),
                )
            if best is None or peak < best[0]:
                best = (peak, critical)
    if best:
        raise ValueError(
            f"Sin detalle admisible · {best[1]} {best[0]:.1%}. Revisa columna, continuidad y solape"
        )
    raise ValueError("Interferencia con continuidad o espacio insuficiente para placas y solapes")


def design(members, entries, joints, panels, o):
    columns = {}
    for m in members:
        if m["kind"] == "COLUMN":
            for key in ("i", "j"):
                columns.setdefault(m[key], []).append(m)
    by_node = {p["node"]: p for p in panels}
    details = {g["name"]: g for g in joints}
    reviews = []
    framing = {}
    for beam, e in zip(members, entries):
        if not any(e["moment"]):
            continue
        g = details[beam["name"]]
        g.update(kind="MOMENT", jointK=o["jointK"], connected=list(e["moment"]))
        if not all(e["moment"]):
            g["error"] = "Extremos mixtos · revisar el detalle al alma y el extremo opuesto"
            continue
        ends = [beam["i"], beam["j"]]
        try:
            g.update(detail(beam, e, [columns[n] for n in ends], [by_node.get(n) for n in ends], o))
            g.pop("error", None)
            for node, seat in zip(ends, g["seats"]):
                framing.setdefault(node, []).append((g, seat))
        except ValueError as ex:
            g["error"] = str(ex)
    # Multiple moment beams can frame into a common column web.
    for node, connections in framing.items():
        demand = sum(g["mu"] for g, seat in connections)
        ratio = connections[0][1]["available"] / demand
        for g, seat in connections:
            seat["hierarchy"] = ratio
            g["hierarchy"] = min(g.get("hierarchy", ratio), ratio)
        if ratio < 1:
            reviews.append(f"Nudo {node + 1} · Revisar jerarquía de columna en eje débil ({ratio:.2f})")
    if any(g.get("kind") == "MOMENT" for g in joints):
        reviews.append(
            "Momento al alma · Calificar unión, rigidez, panel y soldaduras. Sin precalificación de AISC 358."
        )
    return reviews
