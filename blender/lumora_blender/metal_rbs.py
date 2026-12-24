"""NEC-SE-AC §§8.1, 9.1 and 9.4. RBS candidates, never a qualification certificate."""

from math import ceil
from . import metal_member as steel


def geometry(shape, a, b, c, clear, grade, gravity):
    d, bf, tw, tf = shape
    fy, fu = steel.GRADES[grade]
    ry = 1.3 if grade == "A36" else 1.1
    if not (
        0.5 * bf <= a <= 0.75 * bf
        and 0.65 * d <= b <= 0.85 * d
        and 0.10 * bf <= c <= 0.25 * bf
        and bf - 2 * c > tw
    ):
        raise ValueError("Recorte fuera de NEC-SE-AC 9.4")
    sh = a + b / 2
    lh = clear - 2 * sh
    if clear <= 2 * (a + b):
        raise ValueError("Se solapan las zonas protegidas")
    z = steel.properties(shape)["Zx"]
    zr = z - 2 * c * tf * (d - tf)
    mpr = min(1.2, (fy + fu) / (2 * fy)) * ry * fy * zr
    mpe = ry * fy * z
    v = 2 * mpr / lh + gravity * lh / 2
    return dict(
        a=a,
        b=b,
        c=c,
        protected=a + b,
        radius=(b * b + 4 * c * c) / (8 * c),
        sh=sh,
        lh=lh,
        zr=zr,
        mpr=mpr,
        mpe=mpe,
        v=v,
        mf=mpr + v * sh,
        vu=v + gravity * sh,
    )


def candidate(beam, cols, actions, o):
    name = beam["name"]
    d, bf, w, t = beam["section"]

    def failed(reason):
        return dict(name=name, error=reason)

    if any(not group for group in cols):
        return failed("Falta columna en uno o ambos extremos")
    columns = [c for group in cols for c in group]
    if any(c["web"] != beam["web"] for c in columns):
        return failed("Conexión al alma · la CVSR requiere el ala de la columna")
    if any(len({tuple(c["section"]) for c in group}) != 1 for group in cols):
        return failed("Cambio de sección de columna en el nudo")
    offsets = [group[0]["section"][0] / 2 for group in cols]
    clear = beam["length"] - sum(offsets)
    if d > 920 or t > 44.5 or beam["cap"]["kgm"] > 450 or clear < 7 * d:
        return failed("Revisa canto, masa, ala y luz libre mínima de 7 d")
    if any(c["section"][0] > 920 or c["section"][1] < bf for c in columns):
        return failed("Columna fuera de rango o ala más estrecha que la viga")
    if any(
        max(v for k, v in m["checks"].items() if k.startswith("NEC-SE-AC")) > 1 for m in [beam, *columns]
    ):
        return failed("Revisar compacidad sísmica de viga y columnas")
    fy = steel.GRADES[o["grade"]][0]
    gravity = 1.2 * (o["dead"] + beam["cap"]["kgm"] * 0.00980665) + o["live"]
    # Local end shear is positive upwards, M(x)=M0+V0 x - q x²/2.
    ends = {label: v for label, x, _, _, _, v, _, _ in actions if x == 1}
    starts = [
        (m, v, (v - ends[label]) / beam["length"], n, minor, vy)
        for label, x, n, m, minor, v, vy, _ in actions
        if x == 0
    ]
    lbmax = 0.086 * steel.E * beam["cap"]["ry"] / fy
    if beam["cap"]["Lb"] > lbmax:
        return failed(f"Arriostramiento de viga · Lb debe ser ≤ {lbmax:.0f} mm")
    for c in range(ceil(0.10 * bf), int(0.25 * bf) + 1):
        if bf - 2 * c - w < 50:
            continue
        reduced = steel.capacities((d, bf - 2 * c, w, t), beam["length"], o)
        width = bf - 2 * c
        weak = 0.9 * fy * min((2 * t * width**2 + (d - 2 * t) * w**2) / 4, 1.6 * 2 * reduced["Iy"] / width)
        for a in sorted({ceil(0.5 * bf), round(0.625 * bf), int(0.75 * bf)}):
            for b in sorted({ceil(0.65 * d), round(0.75 * d), int(0.85 * d)}):
                g = geometry(beam["section"], a, b, c, clear, o["grade"], gravity)
                if g["mf"] >= g["mpe"] or g["vu"] > beam["cap"]["phiV"]:
                    continue
                worst = 0.0
                for side, offset in enumerate(offsets):
                    x = offset + g["sh"]
                    if side:
                        x = beam["length"] - x
                    for m, v, q, n, minor, vy in starts:
                        moment = m + v * x - q * x * x / 2
                        axial = abs(n) / (reduced["phiPc"] if n >= 0 else reduced["phiPt"])
                        bending = abs(moment) / reduced["phiM"] + abs(minor + vy * x) / weak
                        worst = max(worst, axial + 8 * bending / 9 if axial >= 0.2 else axial / 2 + bending)
                if worst > 1:
                    continue
                hp = d - 2 * t - 2 * max(38, 2 * t)
                if hp <= 0:
                    return failed("Sin espacio para placa de cortante y accesos")
                tp = max(10, ceil(g["vu"] / (0.9 * 0.6 * fy * hp)))
                return dict(
                    name=name,
                    **g,
                    clear=clear,
                    offsets=offsets,
                    ratio=worst,
                    plate=tp,
                    plateDepth=hp,
                    lbmax=lbmax,
                    seam=min(8, w),
                    seamLength=g["sh"] + d,
                )
    return failed("Sin recorte compatible con Mf, corte y resistencia de la sección reducida")


def design(members, entries, o):
    cols = {}
    beams = {}
    for m in members:
        if m["kind"] == "COLUMN":
            for k in ("i", "j"):
                cols.setdefault(m[k], []).append(m)
    details = []
    for m, e in zip(members, entries):
        if m["kind"] != "BEAM":
            continue
        g = candidate(m, [cols.get(m[k], []) for k in ("i", "j")], e["actions"], o)
        details.append(g)
        if "error" not in g:
            for k in ("i", "j"):
                beams.setdefault(m[k], []).append((m, g))
    omitted = set()
    for detail in details:
        if "error" in detail:
            beam = next(m for m in members if m["name"] == detail["name"])
            for k in ("i", "j"):
                if any(c["web"] == beam["web"] for c in cols.get(beam[k], [])):
                    omitted.add(beam[k])
    panels = []
    fy = steel.GRADES[o["grade"]][0]
    for node, items in sorted(beams.items()):
        group = cols[node]
        d, b, tw, tf = group[0]["section"]
        depth = max(m["section"][0] for m, _ in items)
        flange = max(m["section"][3] for m, _ in items)
        required = sum(g["mf"] / (m["section"][0] - m["section"][3]) for m, g in items)
        column = sum(c["cap"]["Zx"] * max(0, fy - c["compression"] / c["cap"]["A"]) for c in group)
        demand = sum(g["mpr"] + g["v"] * (g["sh"] + d / 2) for _, g in items)
        pu = max(c["compression"] for c in group)
        ratio = pu / (fy * group[0]["cap"]["A"])
        # AISC J10.6, panel shear deformation omitted in the elastic model.
        strength = 0.9 * 0.6 * fy * d * (1 if ratio <= 0.4 else max(0, 1.4 - ratio))
        minimum = (depth - flange + d - 2 * tf) / 90
        dbl = 0
        if required > tw * strength and strength > 0:
            dbl = ceil(max(minimum, (required / strength - tw) / 2))
        continuity = ceil(max(10, flange * (1 if len(items) > 1 else 0.5)))
        issues = []
        if node in omitted:
            issues.append("Panel incompleto · falta otra viga al ala")
        if column < demand:
            issues.append("Columna fuerte / viga débil")
        if tw < minimum or dbl > 40 or not strength:
            issues.append("Espesor o resistencia de panel")
        if len({m["section"][0] for m, g in items}) > 1:
            issues.append("Vigas de canto distinto")
        panels.append(
            dict(
                node=node,
                depth=depth,
                beams=[m["name"] for m, g in items],
                column=group[0]["name"],
                demand=demand,
                available=column,
                ratio=column / demand,
                ru=required,
                phiRn=strength * (tw + 2 * dbl),
                doubler=dbl,
                continuity=continuity,
                issues=issues,
            )
        )
    return details, panels
