"""Shared foundation comparison, in kN and metres except bar dimensions."""

from .sheet_pdf import INK, TEAL, MUTED, ORANGE, SOFT


def details(s, o, page, text):
    p = page("Cimentación conjunta    /    Estudio de alternativas")
    if not s["alternatives"]:
        text(p, 39, s["error"], ORANGE)
        return
    text(
        p,
        36,
        f"Levantamiento individual {s['uplift']:.1f} kN    ·    {s['service']} casos de servicio    ·    {s['ultimate']} de resistencia simultáneos    ·    Cabezal rígido",
        TEAL,
    )
    text(
        p,
        45,
        "Las envolventes independientes NEC-SE-AC §7.5 se mantienen en los apoyos. El equilibrio del conjunto utiliza reacciones del mismo caso.",
    )
    text(
        p,
        56,
        "Sistema y dirección                            Ensayos      h (m)       Vol. (m³)       Control del grupo y caso",
        TEAL,
    )
    for i, row in enumerate(s["alternatives"]):
        y = 66 + 11 * i
        if i == s["selected"]:
            p.box(11, y - 6, 274, 9, SOFT)
        p.text(12, y, row["title"], 9, INK, True, 67)
        p.text(81, y, str(row["tested"]), 9)
        if "h" in row:
            p.text(101, y, f"{row['h']:.2f}", 9)
            p.text(119, y, f"{row['volume']:.2f}", 9)
        state = row["error"] or f"{row['critical']} {row['peak']:.1%}"
        p.text(144, y, state + " · " + row.get("case", ""), 9, ORANGE if row["error"] else TEAL, False, 138)
    text(
        p,
        135,
        s["error"]
        or "Menor volumen de grupo entre alternativas en rango · "
        + s["alternatives"][s["selected"]]["title"],
        ORANGE if s["error"] else TEAL,
    )
    text(
        p,
        144,
        ("Pendientes locales · " + ", ".join(s["local"]))
        if s["local"]
        else "Validar placas, transferencia y anclajes del pedestal.",
        ORANGE,
    )
    text(
        p,
        153,
        "La comparación excluye el volumen común de los pedestales e incluye los fustes. Las hojas de zapatas aisladas se conservan como referencia.",
        MUTED,
    )
    text(
        p,
        162,
        "NEC-SE-GC §§6 a 8, NEC-SE-HM, NEC-SE-AC §7.5, AISC 360-10 J3 y filtros de ACI 318-14. Confirmar ediciones y parámetros del emplazamiento.",
        MUTED,
    )
    text(
        p,
        171,
        "Comprobar flexibilidad, asentamientos, interacción suelo-estructura, transferencia local y sísmica, punzonamiento y desarrollo de las dos caras.",
        MUTED,
    )
    text(
        p,
        180,
        "Secciones completas en X e Y. La viga queda suspendida entre dados. La hipótesis de pilotes excluye la contribución del suelo bajo el encepado.",
        MUTED,
    )
    text(
        p,
        189,
        "El estudio requiere revisión de las cargas laterales, efecto de grupo, agua, licuación, rigidez real, ensayos y conexiones. Sin diseño ejecutivo.",
        MUTED,
    )
    if s["selected"] is None:
        return
    choice = s["alternatives"][s["selected"]]
    for g in choice["groups"]:
        p = page(choice["title"] + "    /    " + ", ".join(g["names"]))
        text(
            p,
            36,
            f"Dimensiones exteriores {g['size'][0]:.3f} × {g['size'][1]:.3f} m    ·    h {choice['h']:.3f} m    ·    Volumen {g['volume']:.2f} m³    ·    f'c {o['fc']:g} MPa    ·    fy {o['cageFy']:g} MPa",
            TEAL,
        )
        for k, m in enumerate(g["mesh"]):
            text(
                p,
                45 + 8 * k,
                f"{'XY'[k]} por cara    ·    ancho {m['width']:.2f} m    ·    {m['count']} Ø{m['db']} cada {m['pitch']:.1f} mm    ·    M {m['M']:.1f} kN m    ·    V {m['V']:.1f} kN",
            )
        if "shaft" in g:
            t = g["shaft"]
            text(
                p,
                62,
                f"Encepado {choice['layout'][0]} × {choice['layout'][1]} pilotes    ·    Paso {g['pitch'][0]:.2f} × {g['pitch'][1]:.2f} m    ·    Fuste {t['count']} Ø{t['db']}    ·    Aros Ø12 cada {t['step']} mm    ·    ld {t['ld']} mm",
            )
        else:
            text(
                p,
                62,
                f"Servicio {g['qMin']:.2f} a {g['qMax']:.2f} kPa    ·    Mínima de resistencia {g['qUltimateMin']:.2f} kPa    ·    Caso de contacto {g['case']}",
            )
        if choice["beam"]:
            u = g["padMesh"]
            text(
                p,
                71,
                f"Viga b {choice['beam']:.2f} m    ·    Estribos Ø{g['link']} cada {g['step']} mm    ·    Dados en sentido de viga {u['count']} Ø{u['db']} por cara",
            )
        for i, (name, item) in enumerate(sorted(g["checks"].items(), key=lambda x: -x[1]["value"])):
            if i and i % 28 == 0:
                p = page("Controles de grupo    /    Continuación")
            x = 12 + 138 * ((i // 14) % 2)
            y = 82 + 7.3 * (i % 14)
            p.text(x, y, name, 8.5, INK, False, 62)
            p.text(x + 63, y, item["case"], 8, MUTED, False, 48)
            p.text(x + 113, y, f"{item['value']:.1%}", 9, TEAL, True)
        if "piles" in g:
            pile_sheet(page, text, g, o)


def pile_sheet(page, text, g, o):
    for start in range(0, len(g["piles"]), 15):
        p = page("Pilotes    /    Reacciones y envolventes")
        text(
            p,
            35,
            f"Ø{o['pileD']:g} mm    ·    L {o['pileLength']:g} m    ·    Brazo {o['pileArm']:g} m    ·    Eficiencia {o['pileEfficiency']:.2f}    ·    Tracción habilitada {'sí' if o['pileTie'] else 'no'}",
            TEAL,
        )
        text(
            p,
            43,
            f"Compresión / tracción / corte (kN)    ·    Servicio {o['pileCs']:g} / {o['pileTs']:g} / {o['pileVs']:g}    ·    Diseño {o['pileC']:g} / {o['pileT']:g} / {o['pileV']:g}    ·    Bloque {o['blockC']:g} / {o['blockT']:g} / {o['blockV']:g}",
        )
        text(
            p,
            51,
            f"Caso simultáneo {g['case']}    ·    N y V en kN    ·    Tracción negativa    ·    Residuo máximo {g['residual']:.2e} (kN o kN m)",
        )
        columns = (12, 32, 54, 78, 104, 130, 156, 182, 210)
        for x, title in zip(
            columns, ("ID", "X (m)", "Y (m)", "N", "V", "N mín.", "N máx.", "V máx.", "Caso de N mínimo")
        ):
            p.text(x, 62, title, 9, TEAL, True)
        for i, a in enumerate(g["piles"][start : start + 15]):
            y = 71 + i * 7.6
            if not i % 2:
                p.box(11, y - 5, 274, 7, SOFT)
            p.text(12, y, "P" + str(i + start + 1))
            for x, key in zip(columns[1:], ("x", "y", "axial", "lateral", "minN", "maxN", "maxV")):
                p.text(x, y, f"{a[key]:.2f}", 9, ORANGE if key == "axial" and a[key] < 0 else INK)
            p.text(210, y, a["case"], 9, INK, False, 74)
        text(
            p,
            188,
            "Coordenadas relativas al centro. Verificar rigidez, curvas de respuesta lateral, capacidad a extracción, conexión y desempeño del bloque.",
            MUTED,
        )
