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
            "No se analizan muros, efectos P-Delta ni servicio del armado. Verificar combinaciones y criterios de sitio.",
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
            "Detalle y capacidad uniaxial de pórticos. Revisar el sistema completo y los datos de proyecto con un especialista.",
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
