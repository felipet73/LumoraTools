"""Vector maps and traceable resultants for the separate membrane study."""

import textwrap
from .sheet_pdf import INK, MUTED, TEAL, SOFT, ORANGE, Page
from .structural_sheets import heading

PALETTE = (
    "174577",
    "19689f",
    "168db3",
    "20a9ac",
    "59c3a0",
    "b8d787",
    "fbd67d",
    "fa9b61",
    "dc5943",
    "a32333",
)


def diagram(page, p, field, left, title):
    peak = max(p[field])
    w, h = (max(v[i] for v in p["points"]) for i in range(2))
    scale = min(74 / w, 108 / h)
    points = [(left + 37 + scale * (x - w / 2), 105 - scale * (z - h / 2)) for x, z in p["points"]]
    page.text(left, 42, title, 11, TEAL, True)
    for cell, value in zip(p["cells"], p[field]):
        color = PALETTE[min(9, int(10 * value / max(peak, 1e-12)))]
        page.path([points[i] for i in cell], INK, 0.08, color, True)
    for i, color in enumerate(PALETTE):
        page.box(left + 7 * i, 166, 7, 3, color, color)
    page.text(left, 175, "0", 9, MUTED)
    page.text(left + 47, 175, f"{peak:.3f} MPa", 9, INK, True)


def appendix(pages, meta, keys, study, table):
    s = study["summary"]
    options = study["settings"]
    diff = s["difference"]
    settings = [
        (
            "Método",
            study["basis"] + " · Membranas Q4. Factor de reducción adoptado para los techos de corte 0.60.",
        ),
        (
            "Modelo",
            f"{s['elements']} elementos, {s['openings']} vanos, {s['couplings']} dinteles. Las aberturas de ensayo solo afectan al estudio MEF.",
        ),
        (
            "Rigidez",
            f"E/Ec {options['modulus']:.3f} · Dintel/E {options['coupling']:.3f} · Unión {options['joint']:.0f} kN/m · Balasto {options['soil']:.0f} kN/m³. Cero en resortes indica vínculo rígido.",
        ),
        (
            "Deriva",
            f"Máxima MEF {s['drift']:.3%} · Referencia bruta {s['referenceDrift']:.3%} · Incluye amplificación simplificada por estabilidad.",
        ),
        (
            "Paso",
            f"h = {options['step']:.3f} m · "
            + (
                "Falta comparar mallas."
                if diff is None
                else f"Cálculo final con h/2. Variación máxima de deriva y cortantes de base y acople {diff:.2%}."
            ),
        ),
        (
            "Control",
            f"{s['outside']} fuera de límite · {s['pending']} por revisar. Los límites superiores de cortante no verifican el acero dispuesto.",
        ),
    ] + [("Alcance", v) for v in study["limits"]]
    table(
        pages,
        meta,
        "MEF    /    Muros de corte",
        ["ESTUDIO", "HIPÓTESIS Y RESULTADOS"],
        [37, 240],
        settings,
        "Comparación preliminar sobre el mismo edificio. Revisar con el especialista antes de modificar la estructura.",
        "F",
    )
    ref = {(v["level"], v["action"]): v for v in study["referenceStability"]}
    levels = []
    for floor in study["stability"]:
        old = ref.get((floor["level"], floor["action"]), {})

        def percent(value):
            return "-" if value is None else f"{value:.3%}"

        levels.append(
            (
                str(floor["level"]),
                f"{floor['z']:.2f}",
                floor["action"],
                f"{floor['V']:.1f}",
                f"{floor['delta'] * 1000:.3f}",
                f"{floor['factor']:.3f}",
                percent(old.get("drift")),
                percent(floor["drift"]),
            )
        )
    table(
        pages,
        meta,
        "MEF    /    Respuesta del edificio",
        ["PISO", "Z (m)", "CASO", "V (kN)", "DELTA (mm)", "FACTOR", "DERIVA BARRAS", "DERIVA MEF"],
        [20, 24, 22, 30, 37, 29, 48, 43],
        levels,
        f"Peso D de referencia {study['referenceWeight']:.2f} kN · MEF {study['totals'][0]:.2f} kN. Desplazamiento relativo elástico y deriva media sísmica amplificada por planta.",
        "F",
    )
    forces = []
    cuts = []
    for p in study["panels"]:
        n = p["host"]
        key = keys[n]
        page = Page(297, 210)
        pages.append(page)
        heading(page, meta, "MEF    /    " + key + "    /    " + n, f"F-{len(pages):03}")
        page.text(
            10,
            33,
            "Envolventes independientes en puntos de Gauss. Escalas por campo y muro. Los picos locales son sensibles a la malla.",
            9,
            MUTED,
        )
        diagram(page, p, "shear", 12, "Cortante absoluto")
        diagram(page, p, "compression", 103, "Compresión vertical")
        base = p["base"]
        info = [
            ("MALLA", f"{len(p['points'])} nudos · {len(p['cells'])} Q4"),
            ("GEOMETRÍA", f"Espesor {p['thickness']:.3f} m · Volumen {p['volume']:.2f} m³"),
            ("ABERTURAS", f"{len(p['holes'])} totales · {len(study['additional'].get(n, []))} de ensayo"),
            ("CORTANTE PUNTUAL", f"{p['peakShear']:.3f} MPa · {p['peakCase']}"),
            ("APOYO", base.get("footing", "Empotramiento ideal")),
            ("CORTANTE EN BASE", f"{base['shear']:.2f} kN · {base['case']}"),
        ]
        if "pressure" in base:
            q = base["pressure"]
            info.extend(
                [
                    ("PRESIÓN MÍNIMA", f"{q['minimum']:.2f} kPa · {q['minimumCase']}"),
                    ("SERVICIO D / D + L", f"{q['service']:.2f} kPa"),
                ]
            )
            if q["minimum"] < 0:
                page.text(194, 178, "Recalcular con contacto unilateral", 10, ORANGE, True)
        for i, (label, value) in enumerate(info):
            top = 40 + 16 * i
            page.box(191, top, 95, 15, SOFT, SOFT)
            page.text(194, top + 5, label, 8, TEAL, True)
            page.text(194, top + 11, value, 10, INK, True, 89)
        for j, c in enumerate(p["couplings"], 1):
            a, b, z, d = c["rect"]
            for side, end in zip(("I", "D"), c["ends"]):
                forces.append(
                    (
                        key,
                        f"Acople {j} · {side}",
                        f"{b - a:.2f} x {d - z:.2f}",
                        f"{end['V']:.2f}",
                        end["case"],
                        f"{end['M']:.2f}",
                        end["momentCase"],
                    )
                )
        for t in p["transfers"]:
            forces.append(
                (
                    key,
                    "Losa" if t["slabs"] else "Nudo",
                    f"{t['z']:+.2f} m",
                    f"{t['force']:.2f}",
                    t["case"],
                    "Deslizamiento",
                    f"{t['slipMm']:.3f} mm",
                )
            )
        for c in p["cuts"]:
            cuts.append(
                (
                    key,
                    f"{c['z']:.3f}",
                    f"{c['left']:.2f} a {c['right']:.2f}",
                    c["case"],
                    f"{c['axial']:.1f}",
                    f"{c['moment']:.1f}",
                    f"{c['shear']:.1f}",
                    f"{c['usage']:.1%}",
                )
            )
    table(
        pages,
        meta,
        "MEF    /    Acoples y uniones",
        ["MURO", "EXTREMO", "L x h / COTA", "|V| kN", "CASO V", "|M| kN m", "CASO M"],
        [23, 38, 39, 30, 53, 40, 54],
        forces,
        "Envolventes independientes. Dinteles de izquierda a derecha en el eje local del muro. En losas se indica fuerza horizontal y deslizamiento.",
        "F",
    )
    table(
        pages,
        meta,
        "MEF    /    Secciones y machones",
        ["MURO", "Z (m)", "TRAMO (m)", "CASO |V| MÁX.", "N kN", "M kN m", "V kN", "|V| / TOPE"],
        [20, 27, 44, 54, 30, 33, 29, 40],
        cuts,
        "N positivo en compresión. Acciones simultáneas en la combinación de mayor cortante absoluto. Tope de sección de hormigón.",
        "F",
    )
    rows = []
    for r in study["rows"]:
        for j, line in enumerate(textwrap.wrap(r["detail"], 69)):
            rows.append(
                (
                    keys[r["host"]],
                    r["item"] if not j else "",
                    r["state"] if not j else "",
                    line,
                    r["source"] if not j else "",
                )
            )
    table(
        pages,
        meta,
        "MEF    /    Revisión",
        ["MURO", "CONTROL", "ESTADO", "DETALLE", "REFERENCIA"],
        [18, 57, 25, 135, 42],
        rows,
        "La deriva y la sensibilidad de malla se refieren al conjunto del edificio. Un control parcial satisfactorio no acredita conformidad normativa.",
        "F",
    )
