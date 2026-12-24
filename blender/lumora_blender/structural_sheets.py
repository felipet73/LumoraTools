"""Dimensioned plans, orthogonal elevations and sections for the solved rectangular frame."""

from math import atan2, ceil, degrees

from .reinforcement import role, schedule
from .sheet_pdf import INK, LIGHT, MUTED, ORANGE, SOFT, TEAL, WHITE, Page, pdf
from .steel_detail import longitudinal
from .steel_shapes import local_path

COLORS = {
    "IfcBeam": ("d1e9ed", TEAL),
    "IfcColumn": (INK, INK),
    "IfcWall": (TEAL, INK),
    "IfcFooting": ("d5dfea", MUTED),
    "IfcSlab": ("f2f6f9", LIGHT),
}


def marks(model):
    counts = {}
    keys = {}
    for p in sorted(model["parts"], key=lambda p: (p["hi"][2], p["name"])):
        prefix = {"IfcWall": "M", "IfcSlab": "L", "IfcFooting": "Z"}.get(p["kind"]) or role(p)[0]
        counts[prefix] = counts.get(prefix, 0) + 1
        keys[p["name"]] = f"{prefix}{counts[prefix]:02}"
    return keys


def heading(sheet, meta, title, code):
    w, h = sheet.w, sheet.h
    sheet.box(10, 9, w - 20, 16, INK, INK)
    sheet.text(15, 19, "LUMORA   /   ESTRUCTURAS", 10, WHITE, True)
    sheet.text(79, 19, title, 14, WHITE, True, w - 143)
    sheet.text(w - 46, 19, code, 13, WHITE, True, 32)
    sheet.line(10, h - 20, w - 10, h - 20, TEAL, 0.55)
    sheet.text(11, h - 14, meta["project"], 10, INK, True, w * 0.38)
    sheet.text(
        w * 0.43, h - 14, meta["municipality"] + "   /   " + meta["procedure"], 9, MUTED, False, w * 0.37
    )
    sheet.text(w - 47, h - 14, "REV   " + meta["revision"][:10].upper(), 9, TEAL, True)
    sheet.text(
        11,
        h - 8,
        "PRELIMINAR   /   Requiere revisión y firma profesional. Sin autorización para construcción.",
        8,
        ORANGE,
        True,
    )
    sheet.text(
        w - 125,
        h - 8,
        "Responsable declarado   /   " + (meta["author"] or "Pendiente"),
        8,
        MUTED,
        False,
        114,
    )


def ratio(real_width, real_height, w, h):
    need = max(real_width / w, real_height / h)
    return next(
        (
            s
            for s in (
                1,
                2,
                5,
                10,
                15,
                20,
                25,
                30,
                40,
                50,
                75,
                100,
                125,
                150,
                200,
                250,
                300,
                400,
                500,
                750,
                1000,
                2000,
            )
            if s >= need
        ),
        ceil(need),
    )


def dimension(page, seq, at, vertical=False):
    def line(a, b, c, d):
        if vertical:
            a, b, c, d = b, a, d, c
        page.line(a, b, c, d, MUTED, 0.18)

    line(seq[0][0], at, seq[-1][0], at)
    for pos, _ in seq:
        line(pos, at - 1.3, pos, at + 1.3)
        line(pos - 0.8, at + 0.8, pos + 0.8, at - 0.8)
    for (a, aa), (b, bb) in zip(seq, seq[1:]):
        if abs(a - b) < 6:
            continue
        mid = (a + b) / 2
        x, y = (at - 12, mid + 1) if vertical else (mid - min(4, abs(a - b) / 3), at - 1.6)
        page.text(x, y, f"{abs(aa - bb):.2f}", 8, MUTED, False, 10 if vertical else abs(a - b) * 0.8)


def projection(page, parts, axes, keys, grids):
    u, v = axes
    low, high = ([f(p[k][a] for p in parts) for a in axes] for f, k in [(min, "lo"), (max, "hi")])
    scale = ratio((high[0] - low[0]) * 1000, (high[1] - low[1]) * 1000, 307, 179)
    k = 1000 / scale
    x = lambda t: 182 + (t - (low[0] + high[0]) / 2) * k
    y = lambda t: 149 - (t - (low[1] + high[1]) / 2) * k
    page.text(
        14,
        34,
        f"ESCALA  1:{scale}    /    A3 al 100 %    /    Cotas en metros    /    Ejes del pórtico",
        10,
        TEAL,
        True,
    )
    for i, coord in enumerate(axes):
        ticks = [
            (x(a) if not i else y(a), a, j)
            for j, a in enumerate(grids[coord])
            if low[i] - 0.001 <= a <= high[i] + 0.001
        ]
        for t, a, j in ticks:
            if not i:
                page.line(t, 52, t, 246, LIGHT)
            else:
                page.line(21, t, 344, t, LIGHT)
        if len(ticks) > 1:
            dimension(page, [(t, a) for t, a, j in ticks], 23 if i else 54, bool(i))
        prev = -1e6
        for t, a, j in ticks:
            if abs(t - prev) < 10:
                continue
            prev = t
            name = f"{'XYZ'[coord]}{j + 1}" if coord != 2 else f"{a:+.2f}"
            if not i:
                page.circle(t, 44, 4, TEAL, WHITE)
                page.text(t - 2.6, 45, name, 8, TEAL, True, 5.5)
            else:
                page.text(345, t + 1, name, 8, TEAL, True, 10)
    dimension(page, [(x(a), a) for a in (low[0], high[0])], 255)
    ordered = sorted(
        parts, key=lambda p: ("IfcSlab", "IfcFooting", "IfcBeam", "IfcColumn", "IfcWall").index(p["kind"])
    )
    labels = []
    for p in ordered:
        left, top = x(p["lo"][u]), y(p["hi"][v])
        w, h = p["size"][u] * k, p["size"][v] * k
        fill, stroke = COLORS[p["kind"]]
        page.box(left, top, w, h, fill, stroke, 0.35)
        if p["kind"] == "IfcSlab" and v == 2:
            continue
        cx, cy = left + w / 2, top + h / 2
        if p["kind"] == "IfcFooting" and v == 1:
            cy = top + h * 0.82
        if p["kind"] == "IfcSlab":
            cx, cy = left + w * 0.35, top + h * 0.35
        if p["kind"] == "IfcBeam" and w > h:
            cx = left + w * 0.28
        labels.append((cx, cy, keys[p["name"]]))
    positions = []
    for a, b, name in reversed(labels):
        for dx, dy in ((0, 0), (0, -6), (0, 6), (12, 0), (-12, 0), (12, 6), (-12, -6)):
            if not any(abs(x0 - a - dx) < 11 and abs(y0 - b - dy) < 5 for x0, y0 in positions):
                break
        if dx or dy:
            page.line(a, b, a + dx, b + dy, ORANGE)
        a += dx
        b += dy
        page.box(a - 5, b - 2.25, 10, 4.5, WHITE, LIGHT)
        page.text(a - 3.5, b + 1, name, 8, INK, True, 7.5)
        positions.append((a, b))
    page.line(357, 32, 357, 263, LIGHT)
    page.text(362, 42, "REFERENCIAS", 9, TEAL, True)
    for i, (kind, label) in enumerate(
        [
            ("IfcColumn", "C   Columna"),
            ("IfcBeam", "V   Viga  /  N   Nervio"),
            ("IfcSlab", "L   Losa"),
            ("IfcFooting", "Z   Zapata"),
            ("IfcWall", "M   Muro de corte"),
        ]
    ):
        page.box(362, 50 + i * 9, 6, 4, *COLORS[kind])
        page.text(371, 53 + i * 9, label, 8, INK, True, 36)
    page.text(362, 99, "SECCIONES   /   mm", 9, TEAL, True)
    for i, p in enumerate(sorted(parts, key=lambda p: keys[p["name"]])[:18]):
        dims = [f"{d * 1000:.0f}" for j, d in enumerate(p["size"]) if j != p.get("axis")]
        page.text(362, 110 + i * 7, keys[p["name"]], 8, INK, True)
        page.text(374, 110 + i * 7, " × ".join(dims), 8, MUTED, False, 31)
    if len(parts) > 18:
        page.text(362, 240, "Ver listado en memoria", 8, MUTED)
    page.text(362, 254, "CONTROL DE IMPRESIÓN", 8, TEAL, True)
    page.line(362, 259, 402, 259, INK, 0.7)
    page.text(362, 264, "40 mm en papel", 8)


def mat_views(page, cage):
    w, h = cage["width"], cage["depth"]
    scale = ratio(w, h, 169, 102)
    for top in (False, True):
        label = "superior" if top else "inferior"
        if "X " + label not in cage["grids"]:
            continue
        start = 220 if top else 15
        x = start + 87 - w / (2 * scale)
        y = 99 - h / (2 * scale)
        page.text(
            start, 37, f"MALLA {label.upper()}    /    1:{scale}    ·    {w:g} × {h:g} mm", 11, TEAL, True
        )
        page.box(x, y, w / scale, h / scale, SOFT, INK)
        for bar in cage["bars"]:
            if label not in bar[0]:
                continue
            g = cage["grids"][bar[0]]
            page.path(
                [(x + u / scale, y + (h - v) / scale) for u, v, _ in local_path(cage, bar)],
                TEAL if g["axis"] else ORANGE,
                max(0.14, bar[1] / scale),
            )
        for i, axis in enumerate("XY"):
            g = cage["grids"][axis + " " + label]
            page.text(
                start,
                160 + i * 8,
                f"{axis}   ·   {g['count']} Ø{g['d']} cada {g['pitch']:.2f} mm    /    eje a {g['z']:g} mm de la base    /    {g['provided']:.1f} mm²/m",
                10,
                TEAL if i else ORANGE,
                True,
                175,
            )
    page.line(205, 35, 205, 172, LIGHT)


def member_views(page, cage):
    b, h, l = (cage[k] for k in ("width", "depth", "length"))
    opt = cage["options"]
    scale = ratio(b, h, 110, 104)
    a = 76 - b / (2 * scale)
    t = 103 - h / (2 * scale)

    def xy(x, y):
        return a + x / scale, t + (h - y) / scale

    page.text(15, 37, f"SECCIÓN   /   1:{scale}    ·    {b:g} × {h:g} mm", 11, TEAL, True)
    page.box(a, t, b / scale, h / scale, SOFT, INK, 0.4)
    page.path([xy(*p) for p in cage["ring"]], TEAL, opt["tie"] / scale, closed=not cage["lifts"])
    for _, line in cage.get("crosses", []):
        page.path([xy(*p) for p in line], TEAL, opt["tie"] / scale)
    for _, d, x, y in cage["bars"]:
        page.circle(*xy(x, y), d / (2 * scale), ORANGE, ORANGE, 0.1)
    page.text(
        15,
        169,
        f"Recubrimiento   {opt['cover']} mm    ·    Luz libre mínima   {cage['clearance']:.1f} mm",
        9,
        INK,
        True,
        124,
    )
    page.line(142, 35, 142, 172, LIGHT)
    a0, a1 = (0, 0) if cage["axis"] == 2 else (opt["anchor_start"], opt["anchor_end"])
    if cage["axis"] == 2 and opt["starters"]:
        a0 = opt["embed"]
    extent = max(
        [h]
        + [
            abs(2 * y - h)
            for group, d, pts in longitudinal(cage)
            if group.startswith("Arranque")
            for _, y, _ in pts
        ]
    )
    r = ratio(l + a0 + a1, extent, 243, 82)
    left = 275 - (l + a1 - a0) / (2 * r)
    top = 102 - h / (2 * r)
    page.text(
        152,
        37,
        f"DESARROLLO   /   1:{r}    ·    {l:g} mm    ·    eje {'XYZ'[cage['axis']]} creciente hacia la derecha",
        11,
        TEAL,
        True,
    )
    page.box(left, top, l / r, h / r, SOFT, INK)
    for z in cage["stations"]:
        edge = (opt["cover"] + opt["tie"] / 2) / r
        page.line(
            left + z / r, top + edge, left + z / r, top + h / r - edge, TEAL, max(0.18, opt["tie"] / r)
        )
    for label, d, path in longitudinal(cage):
        page.path(
            [(left + z / r, top + (h - y) / r) for _, y, z in path],
            INK if label.startswith("Empalme") else ORANGE,
            max(0.23, d / r),
        )
    if cage["splices"]:
        for group, key in (("A", "lap_at"), ("B", "lap_next")):
            if opt[key]:
                x = left + opt[key] / r
                y = 52 if group == "A" else 58
                page.line(x, y, x + opt["lap"] / r, y, INK, 0.5)
                page.text(x, y - 1, group, 8, INK, True)
    if a0 and cage["axis"] == 2:
        page.text(
            152,
            46,
            f"Arranques 90° · proyección {a0} mm · cola 12 Ø {'hacia el centro' if opt['inward'] else 'hacia fuera'} · comprobar zapata",
            9,
            INK,
        )
    elif a0 or a1:
        page.text(
            152,
            46,
            f"Retornos 90° · proyección superior {a0} / {a1} mm · inferior retraído {2 * max(opt['top_d'], opt['bottom_d'])} mm · cola 12 Ø",
            9,
            INK,
        )
    page.text(
        152,
        154,
        f"Estribos Ø{opt['tie']}    /    Primer y último eje a {opt['offset']} mm de la cara",
        10,
        INK,
        True,
    )

    def end_label(key):
        return f"{opt[key + '_n']} cada {opt[key + '_pitch']} mm" if opt[key + "_n"] > 1 else "1 estribo"

    delta = len(cage["stations"]) - opt["start_n"] - opt["end_n"]
    page.text(
        152,
        164,
        f"Inicio  {end_label('start')}     ·     Centro  {delta} interiores a {cage['middle']:.2f} mm     ·     Fin  {end_label('end')}",
        10,
        INK,
    )


def wall_views(page, c):
    w, h, H = c["width"], c["depth"], c["length"]
    o = c["options"]
    b = o["edge"]
    scale = ratio(w, h, 217, 62)
    cx = 126 - w / (2 * scale)
    cy = 84 + h / (2 * scale)
    page.text(15, 38, f"SECCIÓN   /   1:{scale}    ·    {w:g} × {h:g} mm", 11, TEAL, True)
    page.box(cx, cy - h / scale, w / scale, h / scale, SOFT, INK, 0.4)
    for x in (0, w - b):
        page.box(cx + x / scale, cy - h / scale, b / scale, h / scale, "d1e9ed", TEAL, 0.25)
        page.path(
            [(cx + (x + u) / scale, cy - v / scale) for u, v in c["edgeRing"][0]], TEAL, o["tie"] / scale
        )
    for _, d, x, y in c["bars"]:
        page.circle(cx + x / scale, cy - y / scale, d / (2 * scale), ORANGE, ORANGE, 0.1)
    page.text(
        15,
        127,
        f"Bordes de {b:g} mm    /    4 Ø{o['main']} por extremo    /    estribos Ø{o['tie']} cada {o['pitch']} mm",
        11,
        INK,
        True,
    )
    page.text(
        15,
        139,
        f"Alma en dos caras    /    vertical Ø{o['web']} cada {c['verticalStep']:.1f} mm    /    horizontal Ø{o['web']} cada {o['spacing']} mm",
        10,
        INK,
    )
    page.text(
        15,
        151,
        f"Recubrimiento {c['cover']} mm    /    luz libre mínima {c['clearance']:.1f} mm    /    anclaje inferior {o['embed']} mm",
        10,
        INK,
    )
    page.text(
        15,
        163,
        "Cierre alterno en los bordes. Juntas limpias con rugosidad mínima de 6 mm. Verificar los anclajes.",
        9,
        MUTED,
    )
    page.line(240, 35, 240, 172, LIGHT)
    r = ratio(w, H + o["embed"], 146, 118)
    left = 325 - w / (2 * r)
    base = 46 + H / r
    page.text(250, 38, f"ELEVACIÓN   /   1:{r}    ·    altura {H:g} mm", 11, TEAL, True)
    page.box(left, 46, w / r, H / r, SOFT, INK, 0.3)
    if o["embed"]:
        page.box(left - 4, base, w / r + 8, o["embed"] / r, "d1e9ed", TEAL)
    for z in c["horizontal"]:
        page.line(
            left + c["cover"] / r, base - z / r, left + (w - c["cover"]) / r, base - z / r, MUTED, 0.15
        )
    for x in (0, w - b):
        for z in c["levels"]:
            page.line(
                left + (x + c["cover"]) / r,
                base - z / r,
                left + (x + b - c["cover"]) / r,
                base - z / r,
                TEAL,
                0.22,
            )
    for _, d, x, y in c["bars"]:
        if y < h / 2:
            page.line(left + x / r, 46 + c["cover"] / r, left + x / r, base + o["embed"] / r, ORANGE, d / r)
    page.text(
        250, 173, "Proyección del acero. El sombreado inferior indica penetración en la zapata.", 9, MUTED
    )


def fem_views(page, c):
    s = c["spec"]
    w, h, embed = s["width"], s["height"], s["embed"]
    scale = ratio(w, h + embed, 193, 123)
    x0 = 111 - w / (2 * scale)
    z0 = 108 + (h - embed) / (2 * scale)
    page.text(
        15,
        38,
        f"MURO MEF    /    1:{scale}    ·    {w:g} × {h:g} mm    /    t {s['thickness']:g} mm",
        11,
        TEAL,
        True,
    )
    page.box(x0, z0 - h / scale, w / scale, h / scale, SOFT, INK, 0.38)
    for a, b, lo, hi in s["holes"]:
        page.box(x0 + a / scale, z0 - hi / scale, (b - a) / scale, (hi - lo) / scale, WHITE, INK, 0.32)
    drawn = set()
    for bar_role, d, line in sorted(c["paths"], key=lambda p: p[1]):
        path = tuple((x0 + x / scale, z0 - z / scale) for x, y, z in line)
        if path in drawn:
            continue
        drawn.add(path)
        color = (
            ORANGE
            if bar_role.startswith(("Diagonal", "Acople", "Antepecho"))
            else TEAL
            if bar_role.startswith(("Alma", "Estribo"))
            else INK
        )
        page.path(path, color, max(0.09, d / scale))
    page.text(225, 40, "ACCIONES CONCURRENTES    /    PREDISEÑO", 11, TEAL, True)
    page.text(
        225, 51, f"Cortante {s['Vu']:.1f} / {s['phiVn']:.1f} kN   ·   {s['shearCase']}", 10, INK, True, 174
    )
    page.text(
        225,
        60,
        f"Doble malla Ø{s['web']} cada {s['spacing']} mm    ·    Bordes y jambas {s['edge']:g} mm",
        10,
        INK,
    )
    page.text(
        225, 69, f"4 Ø{s['main']} por borde    ·    Estribos Ø{s['tie']} cada {s['pitch']} mm", 10, INK
    )
    lines = []
    for v in s["sections"]:
        cr = v["critical"]
        lines.append(
            f"Franja {v['left']:g}–{v['right']:g} mm    ·    N-M {cr['ratio']:.1%}    ·    {cr['case']}    ·    z {cr['z']:.2f}"
        )
    for i, b in enumerate(s["beams"], 1):
        diag = f"   ·   2 × 4 Ø{b['diagonal']} diagonal" if b["diagonal"] else ""
        lines.append(
            f"Acople {i}    ·    {b['count']} Ø{b['main']} sup. e inf.    ·    Ø{b['tie']} cada {b['pitch']} mm"
            + diag
        )
    for i, text in enumerate(lines[:11]):
        page.text(225, 82 + i * 7, text, 9, INK, False, 178)
    page.text(225, 166, "Detalle completo por zona en armado-mef.json y longitudes en acero.csv.", 9, MUTED)
    page.text(
        225,
        174,
        f"Penetración {embed:g} mm   ·   Desarrollo estimado {s['development']} mm. Revisar cimentación.",
        9,
        MUTED,
    )


def detail(page, cage, ids):
    opt = cage["options"]
    if cage.get("fem"):
        fem_views(page, cage)
        notes = "Prediseño MEF. Verificar continuidad, anclajes, interferencias y confinamiento de jambas y diagonales."
    elif cage.get("wall"):
        wall_views(page, cage)
        notes = (
            "Prediseño de muro rectangular. Consultar verificación de bordes y cimentación."
            if opt["embed"]
            else "Sin anclaje de base. Dimensionar la cimentación antes de usar el detalle."
        )
    elif cage.get("grids"):
        mat_views(page, cage)
        notes = f"Espesor {cage['length']:g} mm    /    Recubrimiento {cage['cover']} mm    /    Acero X exterior. Verificar apoyos y punzonamiento."
    else:
        member_views(page, cage)
        notes = (
            f"Cierre alterno · retorno 140° · cola {opt['tail'] or max(75, 6 * opt['tie'])} mm"
            if cage["lifts"]
            else "Anillo sin ganchos · revisar cierre"
        )
        if opt["lap"]:
            starts = str(opt["lap_at"]) + (" y " + str(opt["lap_next"]) if opt["lap_next"] else "")
            if opt["physical"]:
                notes += f"    /    {cage['splices']} empalmes de {opt['lap']} mm en {starts} mm"
            else:
                notes += f"    /    Traslape declarado {opt['lap']} mm desde {starts} mm · {opt['lap_percent']} % por grupo"
    page.line(10, 180, 410, 180, LIGHT)
    page.text(15, 191, "POR ANFITRIÓN    /    LONGITUDES AL EJE", 10, TEAL, True)
    rows = list(schedule(cage))
    if len(rows) > 14:
        groups = {}
        for label, d, n, unit, total, kg in rows:
            key = label, d
            count, length, mass = groups.get(key, (0, 0, 0))
            groups[key] = (count + n, length + total, mass + kg)
        rows = [(label, d, n, None, l, mass) for (label, d), (n, l, mass) in groups.items()]
        if len(rows) > 14:
            rows = [
                (
                    "Total · ver acero.csv",
                    "",
                    sum(r[2] for r in rows),
                    None,
                    sum(r[4] for r in rows),
                    sum(r[5] for r in rows),
                )
            ]
    dy = min(10, 43 / max(1, len(rows) - 1))
    for i, (group, d, n, unit, total, kg) in enumerate(rows):
        for j, (x, label) in enumerate(
            zip(
                [15, 68, 98, 151, 190],
                [
                    group,
                    f"{n} Ø{d}" if d else str(n),
                    f"{unit:.3f} m / ud" if unit is not None else "Ver acero.csv",
                    f"{total:.2f} m",
                    f"{kg:.2f} kg",
                ],
            )
        ):
            page.text(x, 201 + dy * i, label, 9, INK, not j, 50 if not j else None)
    page.text(232, 191, "MARCAS   /   " + str(len(ids)), 10, TEAL, True)
    for i in range(0, len(ids), 15):
        page.text(232, 203 + i // 15 * 8, "   ".join(ids[i : i + 15]), 9, INK, True, 172)
    page.text(
        15,
        251,
        notes,
        11,
        ORANGE,
        True,
    )
    page.text(
        15,
        261,
        "Se incluyen solo traslapes modelados, sin desperdicio. Consultar verificación de armado. Sin validez para corte o fabricación.",
        10,
        MUTED,
    )


def drawings(m, cages, meta):
    pages = []

    def add(title):
        sheet = Page(420, 297)
        pages.append(sheet)
        heading(sheet, meta, title, f"E-{len(pages):03}")
        return sheet

    parts = m["parts"]
    keys = marks(m)
    grids = [sorted({n["xyz"][i] for n in m["nodes"]}) for i in range(3)]
    # Include isolated column heads even when no slab or beam crosses that level.
    levels = sorted(
        {
            p["ends"][1] if p["kind"] in ("IfcColumn", "IfcWall") else p.get("level", p["hi"][2])
            for p in parts
        }
    )
    for z in levels:
        visible = [
            p
            for p in parts
            if (
                p["ends"][0] - 0.001 <= z <= p["ends"][1] + 0.001
                if p["kind"] in ("IfcColumn", "IfcWall")
                else abs(p.get("level", p["hi"][2]) - z) < 0.0001
            )
        ]
        page = add(f"Planta estructural    /    Cota {z:+.3f} m")
        projection(page, visible, (0, 1), keys, grids)
        page.text(
            14,
            266,
            f"X en escena   {degrees(atan2(m['basis'][1], m['basis'][0])):.2f}°    /    Y hacia arriba",
            9,
            MUTED,
        )
    for axis in (0, 1):
        for i, z in enumerate(grids[axis]):
            section = [
                p
                for p in parts
                if p["lo"][axis] - 0.001 <= z <= p["hi"][axis] + 0.001 and p.get("axis") != axis
            ]
            if not any(p["kind"] in ("IfcColumn", "IfcWall") for p in section):
                continue
            projection(
                add(f"Elevación   /   Eje {'XY'[axis]}{i + 1}    ·    {z:+.3f} m"),
                section,
                (1 - axis, 2),
                keys,
                grids,
            )
    groups = {}
    for name, c in cages.items():
        groups.setdefault(
            (
                c["kind"],
                c["axis"],
                c["u"],
                c["length"],
                c["width"],
                c["depth"],
                tuple(c["options"].items()),
            ),
            [],
        ).append(name)
    for names in groups.values():
        c = cages[names[0]]
        for i in range(0, len(names), 75):
            detail(
                add("Armado    /    " + c["kind"] + "    ·    " + keys[names[i]]),
                c,
                [keys[n] for n in names[i : i + 75]],
            )
    return pdf(pages)
