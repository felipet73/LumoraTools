"""Review packages for two delivery routes. This is not a permit or a signed design."""

import io
import textwrap
from zipfile import ZIP_DEFLATED, ZipFile

from . import frame_exchange as exchange
from . import frame_ifc, steel_checks
from . import structural_sheets as sheets
from .frame_geometry import identity
from .reinforcement import schedule
from .sheet_pdf import INK, MUTED, ORANGE, SOFT, TEAL, Page, pdf
from .steel_detail import count as piece_count

SCHEMA = "lumora-municipio/1"
ROUTES = {"OPEN_BIM": "openBIM", "TRADITIONAL": "Tradicional"}
SCOPES = {"common": "Ambas", "openBim": "openBIM", "traditional": "Tradicional"}
EXAMPLE = dict(
    schema=SCHEMA,
    municipality="Municipio por definir",
    procedure="Revisión estructural",
    edition="Borrador",
    source="Verificar requisitos con el GAD competente",
    common=[
        "Identificación del predio y del titular",
        "Firma y habilitación de los responsables",
        "Estudio de suelo y revisión de cimentación",
        "Tasas y comprobantes aplicables",
    ],
    openBim=["Coordenadas, unidades y perfil de intercambio IFC acordado"],
    traditional=["Formatos, escalas y firmas de las láminas"],
)
LIMITS = dict(municipality=100, procedure=120, edition=60, source=360)


def clean(value, limit, required=True):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or (required and not value.strip())
        or any(ord(c) < 32 for c in value)
    ):
        raise ValueError("Revisa los campos del expediente")
    return value.strip()


def profile(value):
    if not isinstance(value, dict) or set(value) != set(EXAMPLE) or value.get("schema") != SCHEMA:
        raise ValueError("Se requiere un perfil municipal Lumora v1")
    data = {k: clean(value[k], size) for k, size in LIMITS.items()}
    data["schema"] = SCHEMA
    for key in SCOPES:
        if not isinstance(value[key], list) or len(value[key]) > 25:
            raise ValueError("Máximo 25 requisitos por modalidad")
        data[key] = [clean(item, 180) for item in value[key]]
    for key in ("openBim", "traditional"):
        names = data["common"] + data[key]
        if not names or len(set(n.lower() for n in names)) != len(names):
            raise ValueError("Incluye requisitos distintos para ambas modalidades")
    return data


def applicable(data, route):
    if route not in ROUTES:
        raise ValueError("Modalidad desconocida")
    return data["common"] + data["openBim" if route == "OPEN_BIM" else "traditional"]


def table(pages, meta, title, heads, widths, rows, note="", prefix="M"):
    if not rows:
        return
    for base in range(0, len(rows), 16):
        page = Page(297, 210)
        pages.append(page)
        sheets.heading(page, meta, title, f"{prefix}-{len(pages):03}")
        page.text(11, 33, note, 9, MUTED, False, 272)
        left = 10
        stops = []
        for name, weight in zip(heads, widths):
            width = 277 * weight / sum(widths)
            page.text(left + 2, 43, name, 9, TEAL, True, width - 4)
            stops.append((left + 2, width - 4))
            left += width
        page.line(10, 46, 287, 46, TEAL, 0.4)
        for i, row in enumerate(rows[base : base + 16]):
            y = 47 + i * 8.55
            if not i % 2:
                page.box(10, y, 277, 8.5, SOFT, SOFT)
            for j, (value, (x, w)) in enumerate(zip(row, stops)):
                page.text(
                    x,
                    y + 5.7,
                    value,
                    9,
                    ORANGE
                    if value in ("FUERA", "Pendiente", "REVISAR")
                    else TEAL
                    if value == "OK"
                    else INK,
                    j == 0,
                    w,
                )


def memory(m, cages, meta):
    pages = []
    keys = sheets.marks(m)
    r = m["result"]

    def section(*args):
        table(pages, meta, *args)

    terms = [
        ("Proyecto", meta["project"]),
        ("Revisión del cálculo", meta["analysis"]),
        ("Modalidad", ROUTES[meta["delivery"]] + "   /   " + meta["edition"]),
        (
            "Alcance",
            f"{len(m['nodes'])} nudos, {len(m['bars'])} barras, {len(m['slabs'])} losas y {len(cages)} piezas con acero modelado",
        ),
        (
            "Hipótesis",
            "Pórtico elástico 3D de primer orden. Seis grados de libertad por nudo. Uniones rígidas. Losas como cargas.",
        ),
        (
            "Materiales",
            "Hormigón normal. E = 4700 raíz(f'c) MPa. Poisson 0,20. Secciones e inercias efectivas según inventario.",
        ),
        (
            "Rigidez",
            f"I/Ig vigas {r['beamFactor']:.3f}    ·    columnas {r['columnFactor']:.3f}    ·    Diafragma rígido por cota: {'sí' if r['rigid'] else 'no'}",
        ),
        (
            "Acciones",
            "NEC 2015. D permanente, L viva, Lr cubierta, S granizo, R lluvia. Viento nodal manual. E por dirección independiente.",
        ),
        (
            "Gravedad",
            f"D = {r['totals'][0]:.2f} kN   ·   L = {r['totals'][1]:.2f} kN   ·   Peso propio con descuento de solapes.",
        ),
        (
            "Equilibrio",
            f"Máximo residuo absoluto de las acciones básicas {max(map(abs, r['balance'])):.3e} (kN o kN m)",
        ),
        (
            "Sismo",
            "Estático equivalente por eje" if r["seismic"] else "Sin análisis sísmico en esta revisión",
        ),
        (
            "Límites",
            "Primer orden. Ver P-Delta y flexocompresión en verificacion-acero.pdf. Revisar muros y servicio.",
        ),
        (
            "Armado",
            "Consultar verificacion-acero.pdf para los controles parciales. Los traslapes declarados no aportan masa al metrado.",
        ),
        (
            "Revisión",
            "Contrastar con el proyecto, estudio geotécnico y normativa vigente. Se requieren planos definitivos y firmas.",
        ),
    ]
    section(
        "Memoria de cálculo    /    Alcance",
        ["CONCEPTO", "BASE DEL ANÁLISIS"],
        [52, 225],
        terms,
        "Modelo de Blender    /    kN, m, MPa    /    Resultados sin certificación profesional",
    )
    warnings = m["warnings"] + meta["warnings"]
    section(
        "Observaciones",
        ["N°", "REVISAR"],
        [14, 263],
        [(i, line) for i, msg in enumerate(warnings, 1) for line in textwrap.wrap(msg, 120)],
    )
    rows = []
    for part in sorted(m["parts"], key=lambda p: keys[p["name"]]):
        name = part["name"]
        rows.append(
            [
                keys[name],
                name,
                part.get("storey", ""),
                " × ".join(f"{s * 1000:.0f}" for s in part["size"]),
                f"{part.get('fc', 28):g}",
                "Sí" if name in cages else "Pendiente",
            ]
        )
    section(
        "Inventario    /    Marcas de plano",
        ["MARCA", "ANFITRIÓN", "NIVEL", "X × Y × Z (mm)", "f'c MPa", "ARMADO"],
        [22, 86, 48, 59, 24, 30],
        rows,
        "Dimensiones físicas en los ejes de la retícula. Las barras analíticas pueden dividirse en los cruces.",
    )
    section(
        "Acciones superficiales",
        ["LOSA", "COTA", "ÁREA m²", "D", "L", "Lr", "S", "R"],
        [36, 29, 33, 31, 31, 31, 31, 31],
        [
            [keys[n], f"{p['level']:.3f}", f"{p['area']:.2f}", *[f"{q:.3f}" for q in p["loads"][:5]]]
            for n, p in m["slabs"].items()
        ],
        "Cargas en kN/m². D incluye peso propio.",
    )
    section(
        "Casos y combinaciones",
        ["CASO", *r["basis"]],
        [46] + [23] * len(r["basis"]),
        [[name, *[f"{x:g}" for x in factors]] for name, factors in r["cases"].items()],
        "Factores aplicados a cada acción básica. Revisar combinaciones ortogonales, accidentales y condiciones de servicio.",
    )
    if r["seismic"]:
        site = m["input"]["site"]
        rows = []
        for axis, d in r["seismic"]["directions"].items():
            for f, row in zip(r["floors"], d["rows"]):
                rows.append(
                    [
                        axis.upper(),
                        *[
                            f"{n:.4f}"
                            for n in [
                                d["period"],
                                d["usedSa"],
                                row["height"],
                                row["weight"],
                                row["force"],
                                row["shear"],
                                100 * f[axis]["drift"],
                            ]
                        ],
                    ]
                )
        section(
            "Sismo    /    Respuesta por nivel",
            ["EJE", "T (s)", "Sa (g)", "ALTURA m", "PESO kN", "FUERZA kN", "CORTE kN", "DERIVA %"],
            [17, 27, 27, 34, 39, 40, 40, 40],
            rows,
            f"Zona {site['zone']}   ·   {site['region']}   ·   Suelo {site['soil']}   ·   I {site['importance']}   ·   Rx {site['rx']}   ·   Ry {site['ry']}   ·   Deriva media por piso",
        )
    section(
        "Reacciones de servicio    /    D + L",
        ["NUDO", "APOYO", "X", "Y", "Z", "Fx", "Fy", "Fz", "Mx", "My", "Mz"],
        [20, 35, 23, 23, 23] + [25] * 6,
        [
            [
                f"N{i}",
                "Fijo" if n["support"] == "FIXED" else "Articulado",
                *[f"{x:.3f}" for x in n["xyz"]],
                *[f"{a[0] + a[1]:.2f}" for a in n["reactions"]],
            ]
            for i, n in enumerate(m["nodes"], 1)
            if n["support"]
        ],
        "Coordenadas en m. Reacciones globales en kN y kN m. Consultar los demás casos en memoria.html.",
    )
    section(
        "Envolventes locales",
        ["PIEZA", "BARRA", "NUDOS", "L (m)", "N", "Vy", "Vz", "T", "My", "Mz"],
        [23, 20, 36, 20] + [29] * 6,
        [
            [
                keys[b["name"]],
                f"B{i}",
                f"N{b['i'] + 1} - N{b['j'] + 1}",
                f"{b['length']:.2f}",
                *[
                    f"{max(b['envelope'][k].values(), key=lambda a: abs(a['value']))['value']:.2f}"
                    for k in ("N", "Vy", "Vz", "T", "My", "Mz")
                ],
            ]
            for i, b in enumerate(m["bars"], 1)
        ],
        "Extremos de mayor valor absoluto con signo. N positivo a tracción. Fuerzas en kN y momentos en kN m. Ver casos en la memoria interactiva.",
    )
    rows = [
        [keys[n], label, d, count, f"{unit:.3f}", f"{total:.3f}", f"{kg:.2f}"]
        for n, c in cages.items()
        for label, d, count, unit, total, kg in schedule(c)
    ]
    section(
        "Planilla de acero",
        ["MARCA", "GRUPO", "Ø mm", "CANT.", "m / ud", "m TOTAL", "kg"],
        [25, 55, 28, 28, 38, 39, 34],
        rows,
        f"Masa nominal {sum(row[-1] for c in cages.values() for row in schedule(c)):.2f} kg    /    7850 kg/m³   ·   Ejes modelados con dobleces, con traslapes físicos, sin desperdicio.",
    )
    return pdf(pages)


def interaction_sheets(pages, meta, keys, records):
    """Draw the actual reduced resistance contour at each host's critical axial force."""
    worst = {}
    for r in records:
        if r["host"] not in worst or (
            r["ratio"] is None
            or (worst[r["host"]]["ratio"] is not None and r["ratio"] > worst[r["host"]]["ratio"])
        ):
            worst[r["host"]] = r
    hosts = sorted(worst, key=keys.get)
    for base in range(0, len(hosts), 6):
        page = Page(297, 210)
        pages.append(page)
        sheets.heading(page, meta, "Columnas    /    Interacción a Pu crítico", f"A-{len(pages):03}")
        page.text(
            11,
            33,
            "Contorno de resistencia reducida a Pu constante. El punto corresponde a la demanda amplificada en el extremo crítico de cada pieza. Momentos absolutos en kN m.",
            9,
            MUTED,
        )
        for i, name in enumerate(hosts[base : base + 6]):
            r = worst[name]
            x, y = 10 + 94 * (i % 3), 39 + 75 * (i // 3)
            page.box(x, y, 89, 71)
            page.box(x, y, 89, 11, SOFT, SOFT)
            page.text(
                x + 4,
                y + 7,
                f"{keys[name]}    /    N{r['node']} {r['end']}    /    {r['case']}",
                10,
                INK,
                True,
                56,
            )
            page.text(x + 4, y + 18, f"Pu {r['Pu']:.1f} kN     ·     Luz {r['length']:.2f} m", 9, MUTED)
            ratio = r["ratio"]
            if ratio is None:
                page.text(x + 4, y + 32, "Fuera del dominio de cálculo", 10, ORANGE, True)
                page.text(x + 4, y + 40, "Revisar carga axial y esbeltez.", 9, MUTED)
                continue
            ink = ORANGE if ratio > 1 else TEAL
            page.text(x + 64, y + 7, f"{ratio:.1%}", 11, ink, True, 22)
            mx, my = r["designX"], r["designY"]
            scale = 33 / max(mx, my, *[max(p) for p in r["contour"]])
            ox, oy = x + 10, y + 60
            page.path(
                [(ox, oy)] + [(ox + u * scale, oy - v * scale) for u, v in r["contour"]],
                TEAL,
                0.42,
                SOFT,
                True,
            )
            page.path([(ox, oy - 36), (ox, oy), (ox + 36, oy)], INK, 0.32)
            page.text(ox - 8, oy - 34, "My", 8, MUTED)
            page.text(ox + 32, oy + 5, "Mx", 8, MUTED)
            page.text(ox - 3, oy + 4, "0", 8, MUTED)
            px, py = ox + mx * scale, oy - my * scale
            page.line(ox, oy, px, py, ink, 0.45)
            page.circle(px, py, 1.15, ink, ink)
            page.text(x + 51, y + 29, "DEMANDA", 8, MUTED, True)
            page.text(x + 51, y + 35, f"Mx    {mx:.2f}", 10, ink, True, 35)
            page.text(x + 51, y + 41, f"My    {my:.2f}", 10, ink, True, 35)
            page.text(x + 51, y + 51, "LÍMITE EN EL RAYO", 8, MUTED, True)
            if ratio > 0:
                page.text(x + 51, y + 57, f"Mx    {mx / ratio:.2f}", 9, INK, False, 35)
                page.text(x + 51, y + 63, f"My    {my / ratio:.2f}", 9, INK, False, 35)


def review_pdf(model, report, meta):
    keys = sheets.marks(model)
    pages = []
    summary = report["summary"]
    rows = [
        ("Base", report["basis"]),
        ("Cobertura", f"{summary['checked']} anfitriones armados. {summary['missing']} sin armado."),
        (
            "Hallazgos",
            f"{summary['total']} controles, {summary['outside']} fuera de límite y {summary['pending']} por revisar.",
        ),
        (
            "Criterio",
            "OK solo corresponde a la magnitud indicada. FUERA exige revisar el detalle. REVISAR necesita información o juicio técnico.",
        ),
        (
            "Alcance",
            "Detalle y capacidad de pórticos, flexocompresión biaxial y estabilidad simplificada. Requiere revisión profesional.",
        ),
        (
            "Despiece",
            f"{summary['splices']} empalmes físicos, {summary['starters']} arranques y {summary['crossTies']} amarres suplementarios.",
        ),
        (
            "Capacidad",
            f"{summary['joints']} nudos con cálculo, {summary['jointCases']} cortantes por eje y sentido. {summary['capacityOutside']} fuera y {summary['capacityPending']} pendientes en capacidad.",
        ),
        *[("Hipótesis", line) for line in report["limits"]],
    ]
    table(
        pages,
        meta,
        "Acero    /    Criterios del control parcial",
        ["CONCEPTO", "ALCANCE"],
        [42, 235],
        rows,
        "Los resultados corresponden al borrador identificado al pie de cada página.",
        "A",
    )
    table(
        pages,
        meta,
        "Capacidad    /    Nudos por eje y sentido",
        [
            "MARCA",
            "NUDO",
            "CASO P",
            "Mnc",
            "Mnb",
            "RAZÓN",
            "JERARQ.",
            "Aj",
            "FACTOR",
            "Vj",
            "COTA",
            "RESIST.",
            "CORTE",
        ],
        [21, 20, 22, 22, 22, 17, 22, 24, 20, 21, 21, 22, 23],
        [
            [
                keys[j["host"]],
                f"N{j['node']} {j['axis']}{'+' if j['sign'] > 0 else '-'}",
                j["case"],
                f"{j['Mnc']:.2f}",
                f"{j['Mnb']:.2f}",
                f"{j['ratio']:.3f}",
                "OK" if j["ratio"] >= 1.2 else "FUERA",
                f"{j['Aj']:.0f}",
                f"{j['gamma']:.2f}",
                f"{j['Vj']:.2f}",
                f"{j['VjBound']:.2f}",
                f"{j['phiVn']:.2f}",
                "OK" if j["VjBound"] <= j["phiVn"] else "FUERA",
            ]
            for j in sorted(report["joints"], key=lambda item: item["node"])
        ],
        "Mnc y Mnb sumados en kN m, razón mínima 1.20. Aj en mm². Cortante en kN por equilibrio y cota conservadora frente a resistencia reducida.",
        "A",
    )

    def num(x, n=2):
        return "—" if x is None else f"{x:.{n}f}"

    table(
        pages,
        meta,
        "Estabilidad    /    P-Delta por piso y acción",
        [
            "PISO",
            "EJE",
            "h m",
            "P kN",
            "Pu kN",
            "CASO",
            "V kN",
            "d mm",
            "Qi NEC",
            "Q ACI",
            "FACTOR",
            "DERIVA %",
        ],
        [16, 15, 17, 26, 26, 29, 25, 23, 24, 24, 24, 28],
        [
            [
                s["level"],
                s["action"],
                num(s["height"]),
                num(s["P"]),
                num(s["Pu"]),
                s["case"],
                num(s["V"]),
                num(s["delta"] * 1000, 3),
                num(s["Qi"], 5),
                num(s["Qaci"], 5),
                num(s["factor"], 4) if s["factor"] else "FUERA",
                num(100 * s["drift"], 4) if s["drift"] is not None else "—",
            ]
            for s in report["stability"]
        ],
        "d elástico en centro de masas. Deriva media amplificada. FUERA suspende capacidad por estabilidad o corte nulo. Revisar en ambos ejes.",
        "A",
    )
    table(
        pages,
        meta,
        "Columnas    /    Flexocompresión biaxial por extremo",
        ["MARCA", "NUDO", "CASO", "Pu kN", "Mx", "My", "dx", "dy", "Md,x", "Md,y", "USO", "ESTADO"],
        [21, 19, 27, 25, 23, 23, 20, 20, 24, 24, 23, 24],
        [
            [
                keys[e["host"]],
                f"N{e['node']} {e['end']}",
                e["case"],
                num(e.get("Pu")),
                num(e.get("Mx")),
                num(e.get("My")),
                num(e.get("deltaX"), 3),
                num(e.get("deltaY"), 3),
                num(e.get("designX")),
                num(e.get("designY")),
                num(e["ratio"], 4),
                "OK" if e["ratio"] is not None and e["ratio"] <= 1 else "FUERA",
            ]
            for e in report["biaxial"]
        ],
        "Momentos en kN m con P-Delta y mínimos por capacidad. Md incluye excentricidad y factores locales dx y dy. Uso límite 1. Sin valor si falla el dominio.",
        "A",
    )
    interaction_sheets(pages, meta, keys, report["biaxial"])
    if report.get("walls"):
        rows = []
        for v in report["walls"]:
            pressure = v.get("pressure", {})
            rows.append(
                [
                    keys[v["host"]],
                    num(v.get("thickness"), 0),
                    num(v.get("boundary"), 0),
                    num(v.get("c"), 1),
                    num((v.get("critical") or {}).get("ratio"), 3),
                    num(v.get("Vu"), 1),
                    num(v.get("phiVn"), 1),
                    keys.get(v.get("footing"), "-"),
                    num(v.get("soil") or None),
                    num(pressure.get("service")),
                    num(pressure.get("minimum")),
                ]
            )
        table(
            pages,
            meta,
            "Muros de corte    /    Prediseño y contacto de zapatas",
            [
                "MURO",
                "t",
                "BORDE",
                "c",
                "USO P-M",
                "Vu",
                "RESIST.",
                "ZAPATA",
                "q ADM.",
                "q SERV.",
                "q MÍN.",
            ],
            [20, 18, 22, 22, 28, 24, 27, 24, 28, 32, 32],
            rows,
            "Sección en mm, corte en kN y presión en kPa. q mínima incluye combinaciones últimas. Revisar cortante por capacidad, colectores y geotecnia.",
            "A",
        )
    if "resize" in report:
        trace = report["resize"]
        limits = trace["limits"]
        comparison = trace.get("comparison")
        budget = "margen adicional" if comparison else "máximo acumulado"
        steps = [dict(action="Inicial", hosts=[], **trace["before"]), *trace["history"]]
        table(
            pages,
            meta,
            "Acero    /    Redimensionamiento iterativo",
            ["PASO", "ACCIÓN", "PIEZAS", "FUERA", "REVISAR", "USO BIAXIAL MÁX."],
            [24, 90, 30, 34, 34, 65],
            [
                [
                    i,
                    v["action"],
                    len(v["hosts"]),
                    v["outside"],
                    v["pending"],
                    f"{v['maxBiaxial']:.2%}" if v["maxBiaxial"] is not None else "-",
                ]
                for i, v in enumerate(steps)
            ],
            f"{trace['attempts']} alternativas. Paso {limits['step']} mm, {budget} {limits['growth']} mm por pieza. {trace['stop']}",
            "A",
        )
        if comparison:
            from .steel_ideas import title as alternative_title

            if run := comparison.get("optimization"):
                from .steel_mix import PRIORITIES, action

                evolution = []
                assignments = []
                choice = comparison["alternatives"][comparison["index"]]["choice"]
                for row in run["history"]:
                    for j, case in enumerate(row["cases"]):
                        stats = case["metrics"] or {}
                        amounts = stats.get("amounts", {})
                        applied = (
                            row["index"] == choice["round"] and choice["actions"] == case["actions"]
                        ) or (row["index"] < choice["round"] and j == row["winner"])
                        label = "Aplicada" if applied else "Bloqueada" if case["block"] else "Alternativa"
                        key = f"{row['index']}.{j + 1}"
                        evolution.append(
                            [
                                key,
                                "Local" if case["local"] else "IA",
                                label,
                                len(case["actions"]),
                                stats.get("errors", "-"),
                                stats.get("pending", "-"),
                                amounts.get("steel", "-"),
                                amounts.get("concrete", "-"),
                            ]
                        )
                        if applied:
                            for name, code in sorted(case["actions"].items()):
                                assignments.append([key, name, alternative_title(action(code))])
                table(
                    pages,
                    meta,
                    "Acero    /    Optimización por pieza",
                    ["RONDA", "ORIGEN", "ESTADO", "PIEZAS", "FUERA", "REVISAR", "ACERO kg", "HORM. m³"],
                    [23, 25, 46, 24, 25, 28, 40, 40],
                    evolution,
                    f"{PRIORITIES[run['priority']]} · {len(run['history'])} de {run['limit']} rondas. {run['stop']}",
                    "A",
                )
                table(
                    pages,
                    meta,
                    "Acero    /    Combinación aplicada",
                    ["RONDA", "ANFITRIÓN", "INTERVENCIÓN PROPUESTA"],
                    [22, 118, 137],
                    assignments,
                    "Cambios por ronda respecto al paso anterior. Los ajustes asociados de anclajes y empalmes se reflejan en el despiece.",
                    "A",
                )
            rows = []
            notes = []
            for i, case in enumerate(comparison["alternatives"]):
                stats = case.get("stats", {})
                quantities = case.get("amounts", {})
                use = stats.get("maxBiaxial")
                state = (
                    "Aplicada"
                    if i == comparison["index"]
                    else "Bloqueada"
                    if case["reason"]
                    else "Disponible"
                )
                rows.append(
                    [
                        i + 1,
                        alternative_title(case["choice"]),
                        state,
                        stats.get("outside", "-"),
                        stats.get("pending", "-"),
                        f"{use:.2%}" if use is not None else "-",
                        quantities.get("steel", "-"),
                        quantities.get("concrete", "-"),
                    ]
                )
                if "metrics" in case:
                    from . import steel_topology as topology

                    layout = case["choice"]["layout"]
                    if layout["kind"] == "wall":
                        rows[-1][-2] = "Pendiente"
                    notes.append([i + 1, "Base", topology.describe(comparison["baseMetrics"])])
                    notes.append([i + 1, "Recálculo", topology.describe(case["metrics"])])
                    for line in textwrap.wrap(topology.notice(layout), 103):
                        notes.append(["", "Alcance", line])
                for label, text in (("Hipótesis", case["choice"]["reason"]), ("Bloqueo", case["reason"])):
                    for j, line in enumerate(textwrap.wrap(text, 103)):
                        notes.append([i + 1 if not j else "", label if not j else "", line])
            table(
                pages,
                meta,
                "Acero    /    Comparación de alternativas",
                ["N°", "VARIANTE", "ESTADO", "FUERA", "REVISAR", "USO MÁX.", "ACERO kg", "HORM. m³"],
                [14, 63, 36, 25, 28, 34, 37, 40],
                rows,
                f"Origen {comparison['origin']}. Base de comparación con {comparison['before']['outside']} controles fuera de límite. Cantidades totales del modelo recalculado.",
                "A",
            )
            table(
                pages,
                meta,
                "Acero    /    Motivos de la comparación",
                ["N°", "TIPO", "DETALLE"],
                [15, 38, 224],
                notes,
                "Las hipótesis orientan el ensayo. Solo se aplicó la alternativa elegida tras el recálculo integral. Requiere revisión profesional.",
                "A",
            )
        rows = []
        for entry in trace["unresolved"]:
            for i, line in enumerate(textwrap.wrap(entry["reason"], 95)):
                rows.append([keys[entry["host"]] if not i else "", entry["host"] if not i else "", line])
        table(
            pages,
            meta,
            "Acero    /    Piezas por resolver",
            ["MARCA", "ANFITRIÓN", "MOTIVO"],
            [25, 68, 184],
            rows,
            "Revisar los valores fuera de límite por marca. Los problemas de piso incluyen las columnas de ese nivel.",
            "A",
        )
    by_host = {}
    for row in report["rows"]:
        group = by_host.setdefault(row["host"], dict(OK=0, FUERA=0, REVISAR=0))
        group[row["state"]] += 1
    table(
        pages,
        meta,
        "Acero    /    Índice por marca",
        ["MARCA", "ANFITRIÓN", "OK", "FUERA", "REVISAR"],
        [23, 147, 30, 35, 42],
        [[keys[n], n, counts["OK"], counts["FUERA"], counts["REVISAR"]] for n, counts in by_host.items()],
        "Revisar primero las piezas con controles fuera de límite. Identificar cada marca en planos.pdf.",
        "A",
    )
    for state, title in [
        ("FUERA", "Fuera de límite"),
        ("REVISAR", "Revisión pendiente"),
        ("OK", "Dentro del límite indicado"),
    ]:
        rows = []
        for row in report["rows"]:
            if row["state"] != state:
                continue
            for j, line in enumerate(textwrap.wrap(row["detail"], 62)):
                rows.append(
                    [keys[row["host"]], row["item"] if not j else "", line, row["source"] if not j else ""]
                )
        table(
            pages,
            meta,
            "Acero    /    " + title,
            ["MARCA", "CONTROL", "VALOR O ACCIÓN", "REFERENCIA"],
            [21, 76, 125, 55],
            rows,
            report["basis"]
            + "    /    Medidas en mm, salvo indicación expresa. El índice remite al anfitrión físico.",
            "A",
        )
    if "fem" in report:
        from .wall_report import appendix

        appendix(pages, meta, keys, report["fem"], table)
    return pdf(pages)


def package(model, cages, template, route, project, author="", notes=None):
    template = profile(template)
    items = applicable(template, route)
    project = clean(project, 140)
    author = clean(author, 140, False)
    notes = notes or {}
    warnings = []
    review = steel_checks.audit(model, cages)
    stats = review["summary"]
    if "fem" in model:
        fm = model["fem"]["summary"]
        warnings.append(
            f"MEF · {fm['outside']} fuera de límite y {fm['pending']} pendientes. Solo los detalles marcados MEF consideran los vanos. Revisar conexiones."
        )
    elif any(p.get("openings") for p in model["parts"]):
        warnings.append(
            "Hay muros con vanos físicos pendientes de análisis MEF. Barras y planos de referencia bruta."
        )
    if stats["missing"]:
        warnings.append(f"Falta modelar el armado de {stats['missing']} anfitriones. Consultar inventario.")
    warnings.append(
        f"Acero · {stats['outside']} fuera de límite y {stats['pending']} pendientes. Consultar verificacion-acero.pdf."
    )
    if not model["result"]["seismic"]:
        warnings.append("Revisar análisis sísmico pendiente.")
    if not author:
        warnings.append("Falta identificar al profesional responsable.")
    if sum(piece_count(c) for c in cages.values()) > 30000:
        raise ValueError("Límite de 30 000 barras por expediente")
    analysis = exchange.revision(model)
    info = dict(
        analysis=analysis,
        project=project,
        author=author,
        delivery=route,
        warnings=warnings,
        steelReview=stats,
        profile=template,
        requirements=[dict(title=k, reference=clean(notes.get(k, ""), 160, False)) for k in items],
    )
    revision = identity(
        "expediente/2", exchange.encode(info), exchange.encode(cages), exchange.encode(review)
    )
    meta = dict(info, revision=revision, **template)
    keys = sheets.marks(model)
    files = {
        "planos.pdf": sheets.drawings(model, cages, meta),
        "verificacion-acero.pdf": review_pdf(model, review, meta),
        "verificacion-acero.json": exchange.encode(dict(review, revision=revision, marks=keys)),
        "memoria.pdf": memory(model, cages, meta),
        "memoria.html": exchange.export(model, "html"),
        "perfil-municipal.json": exchange.encode(template),
    }
    if "fem" in model:
        net = {k: c["spec"] for k, c in cages.items() if c.get("fem")}
        if net:
            files["armado-mef.json"] = exchange.encode(net)
        files["muros-mef.json"] = exchange.encode(model["fem"])
    if cages:
        files["acero.csv"] = exchange._csv(
            [["marca", "tipo", "diametro_mm", "cantidad", "largo_m", "total_m", "kg"]]
            + [
                [keys[n], label, d, num, round(l, 4), round(total, 4), round(kg, 3)]
                for n, c in cages.items()
                for label, d, num, l, total, kg in schedule(c)
            ]
        )
        files["armado.json"] = exchange.encode(cages)
    if route == "OPEN_BIM":
        files["estructura.ifc"] = frame_ifc.snapshot(model, cages)
        files["analisis.json"] = exchange.export(model, "json")
    pages = []
    rows = [("Modalidad", ROUTES[route], "Borrador"), ("Perfil", template["edition"], "Por verificar")]
    rows.extend(("Fuente", line, "Referencia") for line in textwrap.wrap(template["source"], 90))
    rows.extend(("Generado", n, "Adjunto") for n in files)
    rows.extend(("Control", w, "Pendiente") for w in warnings)
    for i, item in enumerate(info["requirements"], 1):
        status = "Referido" if item["reference"] else "Pendiente"
        rows.extend((f"R{i:02}", line, status) for line in textwrap.wrap(item["title"], 90))
        rows.extend(("Referencia", line, "Sin validar") for line in textwrap.wrap(item["reference"], 90))
    table(
        pages,
        meta,
        "Control del expediente",
        ["TIPO", "DOCUMENTO O REQUISITO", "ESTADO"],
        [40, 191, 46],
        rows,
        "Lista interna. Revisar con el GAD. Una referencia no adjunta documentos ni acredita aprobación o pago.",
        "R",
    )
    files["00-control.pdf"] = pdf(pages)
    files["expediente.json"] = exchange.encode(
        dict(info, revision=revision, status="DRAFT", files=list(files))
    )
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()
