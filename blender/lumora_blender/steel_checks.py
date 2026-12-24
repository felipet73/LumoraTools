"""Scoped detailing checks. Normal-weight concrete, uncoated Grade 420 deformed bars.

The result is a list of individual observations, never a compliance certificate.
Distances here are mm, stress MPa and steel areas mm² (per m for mats).
"""

from math import dist, pi, sqrt

from .steel_shapes import hooked_end
from .structural_concrete import FY, beta1

BASIS = "NEC-SE-HM 2015 · ACI 318S-14"
LIMITS = [
    "Hormigón normal, acero corrugado sin epoxi, fy = fyt = 420 MPa. Revisar exposición y materiales.",
    "Hipótesis de pórtico especial en vigas y columnas. Verificar sistema sísmico y zonas de rótula.",
    "El traslape es declarado. La revisión de longitudes no comprueba su ejecución ni modifica el metrado.",
    "Verificar resistencia, cortante del nudo, continuidad, interferencias, punzonamiento y estudio de suelo.",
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

    def check(self, item, ref, ok, detail):
        self.add(item, ref, "OK" if ok else "FUERA", detail)

    def pending(self, item, ref, detail):
        self.add(item, ref, "REVISAR", detail)

    def bound(self, item, ref, value, limit, unit="mm", minimum=False):
        ok = value >= limit - 1e-6 if minimum else value <= limit + 1e-6
        self.check(
            item, ref, ok, f"{value:.2f} {unit}  /  {'mín.' if minimum else 'máx.'} {limit:.2f} {unit}"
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
                "Se requiere una sola columna en contacto con la zapata.",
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
    lengths = []
    for group, d, x, y in c["bars"]:
        half_pitch = min(dist((x, y), other[2:]) / 2 for other in c["bars"] if other[2:] != (x, y))
        cb = min(x, c["width"] - x, y, c["depth"] - y, half_pitch)
        lengths.append(development(d, fc, cb, not col and y - d / 2 > 300))
    r.bound("Traslape B a tracción", "ACI 25.5.2", lap, max(300, 1.3 * max(lengths)), minimum=True)
    for i, pos in enumerate(positions, 1):
        inside = False
        for a, b in clear_spans:
            margin = (b - a) / 4 if col else 2 * c["depth"]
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
        if len(supports) != 1:
            r.pending(
                "Anclaje " + side,
                "NEC 4.2.7",
                "Falta un único apoyo de hormigón en contacto con el extremo.",
            )
            continue
        col = supports[0]
        if not o["anchor_end" if end else "anchor_start"]:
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
            r.pending(
                "Cara opuesta · " + title,
                "NEC 4.2.7",
                "Revisar cara opuesta y cruces en el núcleo confinado.",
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
        r.bound("Ramas hx", "NEC 4.3.4", max(core) - tie, 350)
        limit = min(min(w, h) / 4, 6 * db, 100)
        middle = min(6 * db, 150)
        depth = h

        # Two legs only. More demanding axial-force conditions require
        # separate checks, never credit absent supplementary cross-ties.
        def ash(label, pitch):
            req = max(0.3 * (w * h / (core[0] * core[1]) - 1), 0.09) * pitch * max(core) * fc / FY
            r.bound("Ash base · " + label, "NEC 4.3.4", 2 * area(tie), req, "mm²", True)

        for i, (x, y, names) in enumerate(zones, 1):
            a, b = max(0, x), min(y, c["length"])
            if b <= a:
                continue
            pitch = gap(c, a, b)
            r.bound(f"Nudo {i} · paso", "ACI 18.8.3", pitch, limit)
            ash(f"nudo {i}", pitch)
            count = sum(a <= z <= b for z in c["stations"])
            r.check(
                f"Nudo {i} · estribos",
                "ACI 18.8.3",
                count > 0,
                f"{count} entre {a:g} y {b:g} mm · " + ", ".join(names),
            )
        if max(w, h) >= 500 or max(o["faces"], o["side"] + 2) > 3:
            r.pending(
                "Amarres interiores",
                "NEC 4.3.4",
                "Revisar barras alternas y añadir amarres suplementarios donde corresponda.",
            )
        r.pending(
            "Nudos y arranques", "ACI 18.7 y 18.8", "Verificar axial, amarres, corte del nudo y arranques."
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
                ash(f"{i}{side}", pitch)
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
            if c.get("grids"):
                mats(r, c, fc, contacts)
            else:
                member(r, p, c, contacts, cages, fc)
        rows.extend(r.rows)
    summary = dict(
        checked=len(cages),
        missing=len(model["parts"]) - len(cages),
        outside=sum(i["state"] == "FUERA" for i in rows),
        pending=sum(i["state"] == "REVISAR" for i in rows),
        total=len(rows),
    )
    return dict(schema="lumora-acero/1", basis=BASIS, limits=LIMITS, summary=summary, rows=rows)
