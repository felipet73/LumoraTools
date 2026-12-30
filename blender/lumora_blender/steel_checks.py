"""Scoped detailing checks. Normal-weight concrete, uncoated Grade 420 deformed bars.

The result is a list of individual observations, never a compliance certificate.
Distances here are mm, stress MPa and steel areas mm² (per m for mats).
"""

from math import dist, pi, sqrt

from . import steel_capacity, frame_stability
from .steel_detail import cross_levels, longitudinal
from .steel_shapes import hooked_end
from .structural_concrete import FY, beta1

BASIS = "NEC-SE-HM 2015 · ACI 318S-14"
LIMITS = [
    "Hormigón normal, acero corrugado sin epoxi, fy = fyt = 420 MPa. Revisar exposición y materiales.",
    "Hipótesis de pórtico especial en vigas y columnas. Verificar sistema sísmico y zonas de rótula.",
    "Solo se miden traslapes físicos. Revisar interferencias, continuidad, tolerancias y longitudes de corte.",
    "DBF y sección rectangular simétrica. Verificar torsión, losa participante, rigidez efectiva y efectos no lineales.",
    "Cortante de piezas con Vc = 0, dos ramas y factor 0.75. Confirmar cierre y anclaje del acero transversal.",
    "Nudos con factor 0.85. Cota conservadora Tpr + |Vcol| con Vcol del análisis. Revisar equilibrio plástico y confinamiento.",
    "NEC-SE-DS 6.3.8–9. Deriva estática media y espectral de borde. Factor máximo por acción y signo.",
    "CQC espacial y raíz X² + Y². Extremos conservadores de P, My y Mz con gravedad, sin simultaneidad física.",
    "ACI 6.6.4. K y Cm de curvatura local iguales a 1, EI = 0.2 Ec Ig. Confirmar restricción y longitud libre en cada eje.",
    "P-Mx-My por combinación y extremo. Verificar torsión accidental, simultaneidad sísmica, derivas de borde y máximos interiores.",
    "Sin certificación. Revisar punzonamiento, suelo y validación profesional de la edición y del proyecto.",
]


def area(d):
    return pi * d**2 / 4


def development(d, fc, cb, top=False):
    """ACI 25.4.2.3, Ktr=0. Return basic length before the 300 mm floor for Class B."""
    psi = (1.3 if top else 1) * (0.8 if d <= 19 else 1)
    return FY * d * psi / (1.1 * sqrt(fc) * min(2.5, cb / d))


def hook_length(d, fc):
    """ACI 18.8.5, 90° at the confined joint, normal weight."""
    return max(8 * d, 150, FY * d / (5.4 * sqrt(fc)))


class Review:
    def __init__(self, name):
        self.name = name
        self.rows = []

    def add(self, item, source, state, detail):
        self.rows.append(dict(host=self.name, item=item, source=source, state=state, detail=detail))

    def check(self, item, ref, ok, detail, usage=None):
        self.add(item, ref, "OK" if ok else "FUERA", detail)
        if not ok and usage is not None:
            self.rows[-1]["usage"] = float(usage)

    def pending(self, item, ref, detail):
        self.add(item, ref, "REVISAR", detail)

    def bound(self, item, ref, value, limit, unit="mm", minimum=False):
        ok = value >= limit - 1e-6 if minimum else value <= limit + 1e-6
        self.check(
            item,
            ref,
            ok,
            f"{value:.2f} {unit}  /  {'mín.' if minimum else 'máx.'} {limit:.2f} {unit}",
            (limit / value if value > 0 else None) if minimum else (value / limit if limit > 0 else None),
        )


def contact(part, other):
    """Only physical contact. Snapping a model axis cannot bridge a concrete gap."""
    return all(
        min(part["hi"][i], other["hi"][i]) >= max(part["lo"][i], other["lo"][i]) - 1e-6 for i in range(3)
    )


def intervals(p, axis, others):
    """Union touching joint volumes, so orthogonal beams produce one column zone."""
    origin = p["lo"][axis]
    segments = sorted(
        (round(1000 * (q["lo"][axis] - origin), 3), round(1000 * (q["hi"][axis] - origin), 3), q["name"])
        for q in others
        if contact(p, q)
    )
    merged = []
    for a, b, name in segments:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(b, merged[-1][1])
            merged[-1][2].append(name)
        else:
            merged.append([a, b, [name]])
    return merged


def spans(length, joints):
    a = 0
    for x, y, _ in joints:
        if x > a:
            yield a, min(x, length)
        a = max(a, y)
    if a < length:
        yield a, length


def gap(c, a, b):
    """Largest centre spacing intersecting the zone, including bracketing hoops."""
    zs = [0, *c["stations"], c["length"]]
    return max((y - x for x, y in zip(zs, zs[1:]) if y > a + 1e-6 and x < b - 1e-6), default=0)


def mats(r, c, fc, columns):
    is_base = c["kind"] == "Zapata"
    opt = c["options"]
    t = c["length"]
    r.bound(
        "Recubrimiento",
        "ACI 20.6.1.3",
        c["cover"],
        75 if is_base else (40 if max(opt["mesh_x"], opt["mesh_y"]) > 36 else 20),
        minimum=True,
    )
    for name, g in c["grids"].items():
        d = g["d"]
        r.bound(name + " · As", "ACI 8.6.1 y 13", g["provided"], max(1.8 * t, g["demand"]), "mm²/m", True)
        r.bound(name + " · paso", "ACI 8.7.2 y 24.4", g["pitch"], min(2 * t, 450))
        r.bound(
            name + " · libre",
            "ACI 25.2",
            g["pitch"] - d,
            max(25, d, 4 * opt["aggregate"] / 3),
            minimum=True,
        )
        if is_base and len(columns) == 1:
            k = g["axis"]
            q = columns[0]
            # Distance from the corresponding column face to each physical bar tip.
            start = 1000 * (q["lo"][k] - c["origin"][k]) - c["cover"]
            stop = g["length"] - 1000 * (q["hi"][k] - c["origin"][k]) + c["cover"]
            cb = min(c["cover"] + d / 2, g["pitch"] / 2)
            ld = max(300, development(d, fc, cb, g["z"] - d / 2 > 300))
            r.bound(name + " · anclaje", "ACI 13 y 25.4.2", min(start, stop), ld, minimum=True)
    if len(c["grids"]) == 4:
        clear = t - 2 * (c["cover"] + opt["mesh_x"] + opt["mesh_y"])
        r.bound("Entre mallas", "ACI 25.2", clear, max(25, 4 * opt["aggregate"] / 3), minimum=True)
    if is_base:
        if len(columns) != 1:
            r.pending(
                "Anclaje en zapata",
                "ACI 13 y 25.4",
                "Se requiere un único apoyo en contacto con la zapata.",
            )
        if c["width"] != c["depth"]:
            r.pending(
                "Banda central",
                "ACI 13.3",
                "Zapata rectangular. Revisar concentración de acero en dirección corta.",
            )
        r.pending("Zapata", "ACI 13 y 22", "Comprobar suelo, arranques, flexión, corte y punzonamiento.")
    else:
        r.pending(
            "Losa", "NEC 7 · ACI 7 y 8", "Revisar apoyos, momentos, anclajes, flecha y punzonamiento."
        )


def required_lap(c, fc):
    col = c["kind"] == "Columna"
    ds = [b[1] for b in c["bars"]]
    lengths = []
    for group, d, x, y in c["bars"]:
        half_pitch = min(dist((x, y), other[2:]) / 2 for other in c["bars"] if other[2:] != (x, y))
        cb = min(x, c["width"] - x, y, c["depth"] - y, half_pitch)
        if c["splices"]:
            cb = min(cb, (c["clearance"] + min(ds)) / 2)
        lengths.append(development(d, fc, cb, not col and y - d / 2 > 300))
    return max(300, 1.3 * max(lengths))


def lap_checks(r, c, fc, clear_spans, depth, pitch_limit):
    o = c["options"]
    lap = o["lap"]
    ref = "NEC 3.4.7"
    if not lap:
        r.pending("Empalmes", ref, "Sin traslapes declarados. Confirmar continuidad y uniones.")
        return
    col = c["kind"] == "Columna"
    ds = [bar[1] for bar in c["bars"]]
    if max(ds) > 36:
        r.check(
            "Diámetro de empalme", "ACI 25.5", False, "Traslape fuera del rango de diámetros admitidos."
        )
    if o["physical"]:
        areas = [
            sum(
                area(d)
                for name, d, _ in longitudinal(c)
                if name.startswith("Empalme") and name.endswith(mark)
            )
            for mark in (" A", " B")
        ]
        r.bound("Acero traslapado", ref, 100 * max(areas) / sum(map(area, ds)), 50, "%")
    else:
        r.bound("Acero traslapado", ref, o["lap_percent"], 50, "%")
    positions = [o["lap_at"]]
    if o["lap_next"]:
        positions.append(o["lap_next"])
        space = positions[1] - positions[0] - lap
        r.check(
            "Alternancia",
            ref,
            space > 30 * max(ds),
            f"Separación libre {space:g} mm. Debe superar {30 * max(ds)} mm.",
        )
    else:
        r.pending("Alternancia", ref, "Verificar el segundo grupo o la continuidad del acero restante.")
    r.bound("Traslape B a tracción", "ACI 25.5.2", lap, required_lap(c, fc), minimum=True)
    for i, pos in enumerate(positions, 1):
        inside = False
        for a, b in clear_spans:
            margin = max((b - a) / 4, 450, c["depth"], c["width"]) if col else 2 * c["depth"]
            if pos >= a + margin and pos + lap <= b - margin:
                inside = True
        r.check(
            f"Tramo {i} · ubicación",
            "ACI 18.7.4" if col else "NEC 4.2.8",
            inside,
            f"{pos} a {pos + lap} mm · " + ("mitad central de luz libre" if col else "fuera de nudos y 2h"),
        )
        if pos + lap <= c["length"]:
            r.bound(
                f"Tramo {i} · paso",
                "ACI 18.7.5" if col else "NEC 4.2.8",
                gap(c, pos, pos + lap),
                pitch_limit if col else min(depth / 4, 100),
            )
    if c["splices"]:
        r.pending(
            "Empalmes físicos",
            ref,
            f"{c['splices']} uniones en contacto de {lap} mm. Comprobar transiciones, confinamiento y rótulas.",
        )
        return
    r.pending(
        "Traslapes declarados", "NEC 3.4.7", "Comprobar alternancia y rótulas. Traslapes fuera del metrado."
    )


def anchors(r, p, c, columns, cages):
    k = c["axis"]
    o = c["options"]
    for end in (False, True):
        side = "fin" if end else "inicio"
        face = "hi" if end else "lo"
        near = "lo" if end else "hi"
        pos = p[face][k]
        supports = [q for q in columns if q["lo"][k] - 1e-6 <= pos <= q["hi"][k] + 1e-6]
        if any("pieces" in cages.get(q["name"], {}) for q in supports):
            # A column starting exactly at the beam top is not a second anchorage.
            supports = [q for q in supports if min(p["hi"][2], q["hi"][2]) - max(p["lo"][2], q["lo"][2]) > 1e-6]
        if len(supports) != 1:
            r.pending(
                "Anclaje " + side,
                "NEC 4.2.7",
                "Falta un único apoyo de hormigón en contacto con el extremo.",
            )
            continue
        col = supports[0]
        if "joint" not in o and not o["anchor_end" if end else "anchor_start"]:
            r.check(
                "Anclaje " + side,
                "NEC 4.2.7",
                False,
                "Extremo sin retorno de 90°. Revisar continuidad en la unión.",
            )
            continue
        support = cages.get(col["name"])
        if not support:
            r.pending(
                "Núcleo " + side, "NEC 4.2.7", "Falta el armado de la columna para comprobar el núcleo."
            )
        cover = support["cover"] if support else 0
        # ACI requires development in the confined core. Measure projection
        # from the actual support face, not the length along the bent bar.
        for group in ("Superior", "Inferior"):
            group_bars = [bar for bar in c["bars"] if bar[0] == group]
            d = group_bars[0][1]
            if "joint" in o:
                from .steel_joints import check_end

                check_end(r, c, group_bars, end, col, support)
                continue
            bend = hooked_end(c, group_bars[0], end)
            z = bend[-1][2]
            r.bound(
                "Cola 90° · " + side + " " + group.lower(),
                "ACI 25.3",
                dist(bend[-1], bend[-2]),
                12 * d,
                minimum=True,
            )
            r.bound(
                "Radio exterior · " + side + " " + group.lower(),
                "NEC 4.2.7",
                abs(bend[0][2] - z) + d / 2,
                (4 if d <= 25 else 5) * d,
                minimum=True,
            )
            reach = (z + 1000 * (p["lo"][k] - col[near][k])) * (1 if end else -1) + d / 2
            title = side + " " + group.lower()
            r.bound("ldh · " + title, "ACI 18.8.5", reach, hook_length(d, col.get("fc", 28)), minimum=True)
            if support:
                far = 1000 * (col["hi"][k] - col["lo"][k]) - cover
                inside = reach <= far + 1e-6
                for bar in group_bars:
                    for x, y, _ in hooked_end(c, bar, end):
                        for axis, v in [(1 - k, x), (2, y)]:
                            lo = 1000 * (col["lo"][axis] - p["lo"][axis])
                            hi = 1000 * (col["hi"][axis] - p["lo"][axis])
                            inside &= lo + cover + d / 2 <= v <= hi - cover - d / 2
                r.check(
                    "Núcleo · " + title,
                    "NEC 4.2.7",
                    inside,
                    f"Proyección {reach:g} mm. Límite físico {far:g} mm en {col['name']}.",
                )
            note = "Revisar cara opuesta y cruces en el núcleo confinado."
            verified = False
            if support and "pieces" in support and inside:
                from .steel_continuity import hook_evidence

                verified, note = hook_evidence(p["name"], support, cages, group, end, reach, far)
            r.add("Cara opuesta · " + title, "NEC 4.2.7", "OK" if verified else "REVISAR", note)
            if support and "pieces" in support:
                r.rows[-1]["support"] = col["name"]


def foundation(r, p, c, parts, cages):
    if not c["options"]["starters"]:
        return
    feet = [
        q
        for q in parts
        if q["kind"] == "IfcFooting" and contact(p, q) and abs(p["lo"][2] - q["hi"][2]) <= 1e-6
    ]
    ref = "ACI 18.13 y 25.4.3"
    if len(feet) != 1:
        r.pending("Arranques · apoyo", ref, "Se necesita una zapata única bajo el pie de la columna.")
        return
    foot = feet[0]
    mat = cages.get(foot["name"])
    cover = mat["cover"] if mat else 75
    depth = 1000 * (foot["hi"][2] - foot["lo"][2])
    d = c["options"]["vertical_d"]
    embed = c["options"]["embed"]
    fc = foot.get("fc", 28)
    r.bound("Arranques · ldh", ref, embed, max(150, 8 * d, 0.24 * FY * d / sqrt(fc)), minimum=True)
    r.bound("Arranques · fondo", ref, depth - embed, cover, minimum=True)
    clearance = min(
        min(1000 * (p["lo"][k] - foot["lo"][k]) + pt[k], 1000 * (foot["hi"][k] - p["lo"][k]) - pt[k])
        - d / 2
        for name, _, path in longitudinal(c)
        if name.startswith("Arranque")
        for pt in path
        if pt[2] < 0
        for k in (0, 1)
    )
    r.bound("Arranques · laterales", ref, clearance, cover, minimum=True)
    if mat:
        top = max(g["z"] + g["d"] / 2 for name, g in mat["grids"].items() if name.endswith("inferior"))
        r.bound("Arranques · sobre malla", ref, depth - embed, top, minimum=True)
    r.pending(
        "Arranques · detalle",
        ref,
        "Comprobar mallas, transferencia y desarrollo en compresión. En base empotrada revisar el giro hacia el centro.",
    )


def member(r, p, c, adjacent, cages, fc):
    o = c["options"]
    col = c["kind"] == "Columna"
    w, h = c["width"], c["depth"]
    ds = [bar[1] for bar in c["bars"]]
    db, large = min(ds), max(ds)
    tie = o["tie"]
    r.bound("Recubrimiento interior", "ACI 20.6.1.3", c["cover"], 40, minimum=True)
    r.check("Diámetro estribo", "NEC tabla 13", 10 <= tie <= 16, f"Ø{tie} mm · intervalo de 10 a 16 mm")
    r.bound(
        "Separación libre",
        "ACI 25.2",
        c["clearance"],
        max(40 if col else 25, large * (1.5 if col else 1), 4 * o["aggregate"] / 3),
        minimum=True,
    )
    if c["lifts"]:
        r.bound(
            "Gancho · cola 140°",
            "NEC 1 · ACI 25.3",
            min(dist(c["ring"][0], c["ring"][1]), dist(c["ring"][-1], c["ring"][-2])),
            max(75, 6 * tie),
            minimum=True,
        )
        p0, p1, p2 = c["ring"][1:4]
        cross = abs((p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1]))
        inside = dist(p0, p1) * dist(p1, p2) * dist(p0, p2) / cross - tie
        r.bound("Diámetro interior", "ACI 25.3", inside, (4 if tie <= 16 else 6) * tie, minimum=True)
        r.pending(
            "Cierre sísmico",
            "NEC 1 · ACI 25.3",
            "Confirmar ángulo, enganche y tolerancias del doblez en taller.",
        )
    else:
        r.check(
            "Cierre sísmico",
            "NEC 1 · ACI 25.3",
            False,
            "Anillo ideal sin ganchos. Activar retornos y regenerar.",
        )
    zones = intervals(p, c["axis"], adjacent)
    clear = list(spans(c["length"], zones))
    if not clear:
        r.pending("Luz libre", "Geometría", "No hay luz libre entre apoyos.")
    if not zones:
        r.pending("Nudos", "ACI 18.8", "Faltan encuentros físicos o una luz libre reconocible.")
    if col:
        rho = sum(area(d) for d in ds) / (w * h)
        r.check(
            "Cuantía vertical", "NEC 4.3.3", 0.01 <= rho <= 0.03, f"{100 * rho:.3f} % · intervalo 1 a 3 %"
        )
        r.bound("Lado menor", "ACI 18.7.2", min(w, h), 300, minimum=True)
        r.bound("Relación de lados", "ACI 18.7.2", min(w, h) / max(w, h), 0.4, "", True)
        core = (w - 2 * c["cover"], h - 2 * c["cover"])
        counts = [sum(1 for label, _ in c["crosses"] if label == "Amarre " + k) for k in "XY"]
        # Actual straight leg axes, including the offset to each wrapped bar.
        hx = 0.0
        for k, size in enumerate((w, h)):
            edge = c["cover"] + tie / 2
            legs = [line[len(line) // 2][k] for name, line in c["crosses"] if name == "Amarre " + "YX"[k]]
            points = [edge, *sorted(legs), size - edge]
            hx = max(hx, max(b - a for a, b in zip(points, points[1:])))
        r.bound("Ramas hx", "NEC 4.3.4", hx, 350)
        if c["crosses"]:
            for axis in ("X", "Y"):
                levels = [z for label, z in cross_levels(c) if label == "Amarre " + axis]
                if levels:
                    seq = [0, *levels, c["length"]]
                    r.bound(
                        "Amarres " + axis + " · paso máximo",
                        "NEC 4.3.4",
                        max(b - a for a, b in zip(seq, seq[1:])),
                        min(min(w, h) / 4, 6 * db, 100),
                    )
        limit = min(min(w, h) / 4, 6 * db, 100)
        middle = min(6 * db, 150)
        depth = h

        # Conservative credit for one set per hoop. A direction without an
        # actual crosstie in the zone receives the two outer legs only.
        def ash(label, pitch, start, stop):
            coeff = max(0.3 * (w * h / (core[0] * core[1]) - 1), 0.09) * fc / FY
            if not c["crosses"]:
                r.bound(
                    "Ash base · " + label,
                    "NEC 4.3.4",
                    2 * area(tie),
                    coeff * pitch * max(core),
                    "mm²",
                    True,
                )
                return
            for i, axis in enumerate("XY"):
                zs = [z for name, z in cross_levels(c) if name == "Amarre " + axis]
                seq = [0, *zs, c["length"]]
                use = any(start <= z <= stop for z in zs) and (o["tail"] or max(75, 6 * tie)) >= max(
                    75, 6 * tie
                )
                spacing = (
                    max([pitch] + [b - a for a, b in zip(seq, seq[1:]) if b > start and a < stop])
                    if use
                    else pitch
                )
                available = (2 + (counts[i] if use else 0)) * area(tie)
                r.bound(
                    "Ash " + axis + " · " + label,
                    "NEC 4.3.4",
                    available,
                    coeff * spacing * core[1 - i],
                    "mm²",
                    True,
                )

        for i, (x, y, names) in enumerate(zones, 1):
            a, b = max(0, x), min(y, c["length"])
            if b <= a:
                continue
            pitch = gap(c, a, b)
            r.bound(f"Nudo {i} · paso", "ACI 18.8.3", pitch, limit)
            ash(f"nudo {i}", pitch, a, b)
            count = sum(a <= z <= b for z in c["stations"])
            r.check(
                f"Nudo {i} · estribos",
                "ACI 18.8.3",
                count > 0,
                f"{count} entre {a:g} y {b:g} mm · " + ", ".join(names),
            )
        if not c["crosses"] and (max(w, h) >= 500 or max(o["faces"], o["side"] + 2) > 3):
            r.pending(
                "Amarres interiores",
                "NEC 4.3.4",
                "Revisar barras alternas y añadir amarres suplementarios donde corresponda.",
            )
        r.pending(
            "Nudos y arranques",
            "ACI 18.7 y 18.8",
            "Revisar enganche, cruces y continuidad de arranques.",
        )
    else:
        by_face = {}
        for label, d, _, y in c["bars"]:
            by_face.setdefault(label, []).append(d)
        depths = {label: (h - y if label == "Inferior" else y) for label, _, _, y in c["bars"]}
        for label, diameters in by_face.items():
            bw_d = w * depths[label]
            supplied = sum(area(d) for d in diameters)
            r.bound("As " + label, "NEC 4.2.5", supplied, max(1.4, sqrt(fc) / 4) * bw_d / FY, "mm²", True)
            balanced = 0.85 * beta1(fc) * fc / FY * 0.003 / (0.003 + FY / 200000)
            r.bound(
                "Cuantía " + label,
                "NEC 4.2.4 · ACI 18.6",
                100 * supplied / bw_d,
                100 * min(0.025, 0.5 * balanced),
                "%",
            )
        depth = min(depths.values())
        limit = min(depth / 4, 6 * db, 150)
        middle = depth / 2
        anchors(r, p, c, adjacent, cages)
        if c["kind"] == "Nervio":
            r.pending(
                "Sistema de nervios",
                "NEC 7",
                "Confirmar si forma parte del pórtico especial. Límites de viga condicionados.",
            )
        else:
            r.bound("Ancho de viga", "NEC 4.2.1", w, 250, minimum=True)
        for i, (x, y, _) in enumerate(zones, 1):
            if x > 0 and y < c["length"]:
                r.bound(f"Nudo interior {i} · ancho", "ACI 18.8.2", y - x, 20 * large, minimum=True)
    for i, (a, b) in enumerate(clear, 1):
        length = b - a
        lo = max(max(w, h), length / 6, 450) if col else 2 * h
        ref = "NEC 4.3.4" if col else "NEC 4.2.8 · ACI 18.6"
        if not col:
            r.check(
                f"Luz {i}",
                "NEC 4.2.1",
                length > 4 * max(depths.values()),
                f"{length:g} mm. Debe superar {4 * max(depths.values()):g} mm.",
            )
        for low, high, side in [(a, min(b, a + lo), "A"), (max(a, b - lo), b, "B")]:
            tag = f"{i}{side} · {low:.0f} a {high:.0f}"
            pitch = gap(c, low, high)
            r.bound("Paso " + tag, ref, pitch, limit)
            if col:
                ash(f"{i}{side}", pitch, low, high)
            else:
                first = min(
                    (abs(z - (a if side == "A" else b)) for z in c["stations"] if a <= z <= b),
                    default=length,
                )
                r.bound(f"Primer estribo {i}{side}", ref, first, 50)
        if length > 2 * lo:
            r.bound(f"Paso central {i}", ref, gap(c, a + lo, b - lo), middle)
    lap_checks(r, c, fc, clear, depth, limit)


def audit(model, cages):
    rows = []
    columns = [p for p in model["parts"] if p["kind"] == "IfcColumn"]
    beams = [p for p in model["parts"] if p["kind"] == "IfcBeam"]
    for p in model["parts"]:
        r = Review(p["name"])
        c = cages.get(r.name)
        if p["kind"] == "IfcWall":
            continue
        if not c:
            r.pending("Sin armado", "Inventario", "Modelar la armadura del anfitrión.")
        else:
            ds = [bar[1] for bar in c["bars"]]
            r.check(
                "Diámetros",
                "NEC tabla 13",
                min(ds) >= 8 and max(ds) <= 36,
                f"Ø{min(ds)} a Ø{max(ds)} mm · intervalo de 8 a 36 mm",
            )
            contacts = [q for q in (beams if p["kind"] == "IfcColumn" else columns) if contact(p, q)]
            fc = p.get("fc", 28)
            if p["kind"] == "IfcFooting":
                contacts.extend(q for q in model["parts"] if q["kind"] == "IfcWall" and contact(p, q))
            if c.get("grids"):
                mats(r, c, fc, contacts)
            else:
                member(r, p, c, contacts, cages, fc)
                if c["kind"] == "Columna":
                    foundation(r, p, c, model["parts"], cages)
        rows.extend(r.rows)
    stability = frame_stability.stories(model)
    design = frame_stability.design_model(model, stability)
    forces = {} if any("pieces" in c for c in cages.values()) else None
    if design is not None:
        capacity, joints, biaxial = steel_capacity.check(design, cages, Review, demands=forces)
    else:
        capacity, joints, biaxial = [], [], []
    for level in stability:
        z = level["z"]
        col = next((b for b in model["bars"] if b["axis"] == 2 and b["start"][2] < z <= b["end"][2]), None)
        r = Review(col["name"] if col else model["bars"][0]["name"])
        title = f"Piso {level['level']} {level['action']}"
        factor = level["factor"]
        ref = "NEC-DS 6.3.8 · ACI 6.6.4"
        if factor is None:
            r.check(
                title + " · P-Delta",
                ref,
                False,
                "Inestabilidad potencial o corte nulo. Revisar rigidez antes del cálculo simplificado.",
            )
        else:
            r.check(
                title + " · P-Delta",
                ref,
                True,
                f"Q NEC {level['Qi']:.4f}, Q ACI {level['Qaci']:.4f}, factor {factor:.4f}"
                if level["Qi"] is not None
                else f"Q ACI {level['Qaci']:.4f}, factor {factor:.4f}",
            )
            if level["drift"] is not None:
                r.bound(title + " · deriva", "NEC-DS 6.3.9", level["drift"] * 100, 2, "%")
        for row in r.rows:
            row["storeyZ"] = z
        capacity.extend(r.rows)
    from .frame_design import drifts, DRIFT_LIMIT

    result = model.get("result", {})
    enabled = model.get("input", {}).get("spectralDesign")
    spec = result.get("nec", {}).get("design", {})
    values = drifts(result) if enabled else []
    pending = bool(enabled and result and (not spec.get("segments") or not result.get("memberSpectrum")))
    if pending:
        r = Review(model["bars"][0]["name"])
        r.pending("Envolvente espectral", "NEC-SE-DS 6.3",
                  spec.get("pending") or result.get("spectrumPending") or "Recalcula el pórtico y revisa los modos.")
        capacity.extend(r.rows)
    for i, axis, value in values:
        z = result["floors"][i-1]["z"]
        col = next((b for b in model["bars"] if b["axis"] == 2 and b["start"][2] < z <= b["end"][2]), model["bars"][0])
        r = Review(col["name"])
        label = f"Piso {i} {axis.upper()} · deriva CQC"
        ref = "NEC-SE-DS tabla 7 · CQC y SRSS direccional"
        if value is None:
            r.pending(label, ref, "Revisa la estabilidad de segundo orden.")
        else:
            r.check(label, ref, value <= DRIFT_LIMIT, f"{value:.4%} / máx. {DRIFT_LIMIT:.2%}", value/DRIFT_LIMIT)
        r.rows[-1]["storeyZ"] = z
        capacity.extend(r.rows)
    for row in capacity:
        row["category"] = "capacity"
    rows.extend(capacity)
    from . import wall_design

    wall_rows, walls, wall_summary = wall_design.audit(model, design, cages)
    rows.extend(wall_rows)
    from . import steel_continuity

    if any("joint" in c.get("options", {}) for c in cages.values()):
        from .steel_joints import review
        review(model["parts"], cages, rows)
    continuity = steel_continuity.audit(model["parts"], cages, rows, forces)
    from . import joint_catalog
    documentary = joint_catalog.report(model, cages, rows, continuity)
    summary = dict(
        spectralMembers=spec.get("segments",0) if enabled else 0,
        spectralPending=pending,
        spectralOutside=sum(v is not None and v>DRIFT_LIMIT for _,_,v in values),
        maxSpectralDrift=max((v for _,_,v in values if v is not None),default=None),
        splices=sum(c.get("splices", 0) for c in cages.values()),
        starters=sum(
            len(c["bars"]) for c in cages.values() if c["kind"] == "Columna" and c["options"]["starters"]
        ),
        crossTies=sum(len(c.get("crosses", [])) * len(c["stations"]) for c in cages.values()),
        biaxialEnds=len(biaxial),
        biaxialOutside=sum(1 for b in biaxial if b["ratio"] is None or b["ratio"] > 1),
        maxBiaxial=max((b["ratio"] for b in biaxial if b["ratio"] is not None), default=None),
        maxQi=max((f["Qi"] for f in stability if f["Qi"] is not None), default=None),
        maxFactor=max((f["factor"] for f in stability), default=None) if design is not None else None,
        unstable=design is None,
        joints=len({j["node"] for j in joints}),
        jointCases=len(joints),
        capacityOutside=sum(i["state"] == "FUERA" for i in capacity),
        capacityPending=sum(i["state"] == "REVISAR" for i in capacity),
        checked=len(cages),
        missing=len(model["parts"]) - len(cages),
        outside=sum(i["state"] == "FUERA" for i in rows),
        pending=sum(i["state"] == "REVISAR" for i in rows),
        total=len(rows),
    )
    report = dict(
        schema="lumora-acero/1",
        basis=BASIS,
        limits=LIMITS,
        summary=summary,
        rows=rows,
        joints=joints,
        biaxial=biaxial,
        stability=stability,
    )
    if documentary:
        report["jointReview"] = documentary
    if continuity:
        report["continuity"] = continuity
    if enabled:
        report["spectralDrifts"] = [
            dict(level=i, axis=a, value=v) for i, a, v in values
        ]
    if "fem" in model:
        report["fem"] = model["fem"]
    if walls:
        report["walls"] = walls
        summary.update(wall_summary)
    trace = model.get("resize")
    if trace and trace["source"] == fingerprint(model, cages) and trace["after"] == summary:
        report["resize"] = trace
    return report


def fingerprint(model, cages):
    from . import frame_exchange
    from .frame_geometry import identity

    options = {k: v["options"] for k, v in cages.items()}
    return identity(frame_exchange.revision(model), frame_exchange.encode(options))
