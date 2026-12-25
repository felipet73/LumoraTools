"""Additional per-support sheets for the optimized anchorage modes."""

from .sheet_pdf import TEAL, INK, SOFT, ORANGE, MUTED, WHITE


def details(b, p, page, text):
    from .metal_pedestal import layout

    info, c, key = b["search"], b["cage"], b["key"]
    proposal = b.get("transfer")
    extra = (proposal or {}).get("stm", {}).get("checks", {})
    checks = [(k, v) for k, v in sorted(b["checks"].items()) if k not in extra]
    count = len(checks)
    for i, (name, u) in enumerate(checks):
        y = 85 + 96 * i / count
        color = ORANGE if u > 1 else TEAL
        p.text(12, y, name, 9, INK, False, 63)
        p.text(76, y, b["governs"][name], 8, MUTED, False, 66)
        p.text(144, y, f"{u:.2%}", 9, color, True)
        p.box(169, y - 2.8, 114, 2.7, SOFT)
        p.box(169, y - 2.8, 114 * min(u, 1), 2.7, color, color)
    text(
        p,
        188,
        f"Brazo de transferencia {b['arm']:g} mm · Mx, My en contacto {b['contactActions'][1] / 1e6:.2f}, {b['contactActions'][2] / 1e6:.2f} kN m · Sin fricción. Acero y hormigón se revisan por separado.",
        MUTED,
    )
    p = page("Pedestal y alternativas    /    " + b["name"])
    text(
        p,
        35,
        f"{info['tested']} candidatos    ·    {info['passing']} en rango    ·    "
        + (
            "Búsqueda inicial. La planta muestra la propuesta reforzada"
            if proposal
            else "Menor masa entre grupos admisibles"
            if info["passing"]
            else "NINGUNO APTO. Se muestra el menor exceso."
        )
        + f"    ·    {b['kg']:.1f} kg estimados",
        TEAL if info["passing"] else ORANGE,
    )
    x, y = 48, 79
    scale = 69 / c["side"]

    def square(w, h, fill, stroke):
        p.box(x - w * scale / 2, y - h * scale / 2, w * scale, h * scale, fill, stroke)

    square(c["side"], c["side"], SOFT, MUTED)
    square(c["core"], c["core"], None, TEAL)
    for a, v in layout(c["stations"], c["stations"], c["span"] / 2, c["span"] / 2):
        p.circle(x + a * scale, y - v * scale, c["diameter"] * scale / 2, TEAL, TEAL)
    square(b["width"], b["height"], WHITE, INK)
    for a, v in b["centers"]:
        p.circle(x + a * scale, y - v * scale, b["hole"] * scale / 2, INK, INK)
    if key:
        square(key["pocket"], key["pocket"], SOFT, ORANGE)
        square(key["side"], key["side"], ORANGE, ORANGE)
    lines = [
        f"Planta {c['side']:g} mm · altura {c['depth']:g} mm · recubrimiento {c['cover']:g} mm · grout {b['grout']:g} mm",
        f"Grupo perimetral {b['nx']} × {b['ny']} posiciones · {b['count']} barras · pasos X/Y {2 * b['x'] / (b['nx'] - 1):.1f} / {2 * b['y'] / (b['ny'] - 1):.1f} mm",
        f"{c['count']} Ø{c['diameter']} mm · As {c['area']:.0f} mm² · cuantía {c['rho']:.2%} · fy {c['fy']:g} MPa",
        f"{c['ties']} estribos Ø{c['link']} mm a {c['pitch']:.2f} mm · verificar cierres, grapas y confinamiento",
        f"Desarrollo recto de referencia {c['ld']} mm · comprobar anclaje y transferencia a la zapata.",
        "La jaula no reemplaza el control de cono o borde. Revisar bielas, nudos y compatibilidad.",
    ]
    if key:
        lines.extend(
            [
                f"Llave {'en cajón' if 'box' in key else 'maciza'} {key['side']} × {key['side']} mm · embebida {key['height']} mm · cajeado {key['pocket']} mm · CJP E70",
                f"Corte directo máx. {key['direct'] / 1000:.2f} kN a la llave · "
                + ("torsión también a la llave." if proposal else "solo torsión a las barras."),
                f"Filtros de apoyo / borde {key['bearing'] / 1000:.1f} / {key['breakout'] / 1000:.1f} kN · verificar ACI 318-19 §17.11.",
            ]
        )
    else:
        lines.append(
            "Cortante y torsión en las barras · comprobar transferencia por arandelas soldadas y flexión."
        )
    for i, line in enumerate(lines):
        p.text(90, 48 + i * 7.5, line, 9, TEAL if i in (0, 6) else INK, False, 194)
    headers = ["GRUPO", "BARRAS", "Ø PULG", "HEF mm", "LLAVE mm", "kg EST.", "USO", "GOBIERNA"]
    for i, a in enumerate([None, *info["alternatives"]]):
        y = 123 + i * 5.5
        if i == 0 or i % 2:
            p.box(11, y - 3.6, 274, 5.2, TEAL if not i else SOFT)
        row = (
            headers
            if not i
            else [
                f"{a['nx']} × {a['ny']}",
                a["count"],
                a["inches"],
                a["hef"],
                a["key"] or "Sin llave",
                f"{a['kg']:.1f}",
                f"{a['peak']:.2%}",
                a["critical"],
            ]
        )
        for x, label in zip((13, 40, 67, 94, 121, 154, 183, 216), row):
            p.text(x, y, str(label), 8, WHITE if not i else (ORANGE if a["peak"] > 1 else INK), i < 2)
    text(
        p,
        184,
        "Comparación inicial sin el detalle especial. La siguiente hoja presenta las alternativas con refuerzo."
        if proposal
        else "Mejor candidato por cantidad y mecanismo. Masa aproximada de placa, barras, llave y jaula en el pedestal. Sin desarrollo exterior ni accesorios.",
        MUTED,
    )
    text(
        p,
        190,
        "NEC-SE-AC 7.5 · AISC 360-10 J · ACI 318 Ap. D parcial. Verificar anclaje, deslizamiento, soldaduras, rotura de borde y fisuración.",
        MUTED,
    )
