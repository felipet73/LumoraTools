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
        s["error"] or "Alternativa elegida para estudio · " + s["alternatives"][s["selected"]]["title"],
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
            pile_sheet(page, text, g, g.get("pileSpec", o))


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


def path_sheet(s, page, text):
    if s.get("optimization"):
        cap_sheet(s, page, text)
    p = page("Encepado    /    Bielas y tirantes 3D hasta los pilotes")
    if "diagram" not in s:
        text(p, 39, "Transferencia sin verificar · " + " · ".join(s["issues"]), ORANGE)
        return
    text(
        p,
        35,
        f"{s['piles']} pilotes · {s['cases']} casos simultáneos de resistencia · residuo equivalente máximo {s['residual']:.2e} kN · fuerzas del caso {s['case']}",
        TEAL,
    )
    text(
        p,
        44,
        f"Desarrollo disponible / requerido {s['available']:g} / {s['required']:g} mm · tirante crítico {s['tie'][0]} a {s['tie'][1]} · As requerida {s['tieArea']:.0f} mm² · {s['unresolved']} trayectorias fuera de plano por justificar",
    )
    for j, row in enumerate(s["rows"]):
        y = 56 + 7 * j
        p.text(12, y, row["name"], 9, INK, False, 107)
        p.text(123, y, "P" + str(row["pile"]) if row["pile"] else "Grupo", 9, MUTED)
        p.text(149, y, row["case"], 9, MUTED, False, 75)
        p.text(228, y, f"D/C   {row['ratio']:.5f}", 9, ORANGE if row["ratio"] > 1 else TEAL, True)
    for i, msg in enumerate(s["issues"][:6]):
        text(p, 130 + 7 * i, msg, ORANGE)
    text(
        p,
        175,
        "La malla se contrasta por sección completa. Validar concentración, coincidencia de cotas, nudos, adherencia y anclaje real en cada extremo.",
        MUTED,
    )
    text(
        p,
        184,
        "El equilibrio de la celosía ideal no califica el encepado. Verificar las bielas y disponer acero específico en las trayectorias a tracción.",
        MUTED,
    )
    for start in range(0, s["piles"], 15):
        p = page("Encepado    /    Envolvente por cabeza de pilote")
        text(
            p,
            36,
            "D/C de bielas y nudos en sus propios casos críticos. N y V en kN corresponden al caso del tirante crítico "
            + s["case"]
            + ".",
            TEAL,
        )
        cols = [12, 33, 59, 86, 111, 180, 207]
        for x, title in zip(cols, ["Pilote", "N", "V", "Huella", "Caso de huella", "Nudo", "Caso de nudo"]):
            p.text(x, 49, title, 9, TEAL, True)
        for j, head in enumerate(s["heads"][start : start + 15]):
            y = 59 + j * 8
            if j % 2 == 0:
                p.box(11, y - 5, 274, 7, SOFT)
            for x, key in zip(cols, ["pile", "axial", "lateral", "bearing", "case", "node", "nodeCase"]):
                v = head[key]
                p.text(
                    x,
                    y,
                    f"{v:.4f}" if isinstance(v, float) else str(v),
                    9,
                    ORANGE if key in ("node", "bearing") and v > 1 else INK,
                )
        text(
            p,
            186,
            "N positivo en compresión. Verificar los datos geotécnicos, las hipótesis de rigidez y las armaduras con el especialista.",
            MUTED,
        )


def cap_sheet(s, page, text):
    opt = s["optimization"]
    plan = s["rebar"]
    p = page("Encepado    /    Optimización y tirantes inclinados")
    goal = {"MARGIN": "Margen resistente", "STEEL": "Acero estimado", "VOLUME": "Volumen del grupo"}[
        opt["goal"]
    ]
    text(
        p,
        36,
        f"{goal} · Límites del proyecto en mm · h {opt['limit']:g} · Extensión desde ejes {opt['edgeLimit']:g} · {opt['tested']} ensayos · {opt['solved']} análisis 3D · {opt['invalid']} descartes 3D",
        TEAL,
    )
    text(
        p,
        45,
        "Búsqueda discreta"
        + (" con límite de cómputo" if opt["limited"] else "")
        + ". La primera propuesta es la seleccionada. D/C de grupo, huella y nudo con las hipótesis del estudio.",
        MUTED,
    )
    xcols = [12, 47, 71, 110, 144, 166, 188, 210, 233, 257]
    for x, label in zip(
        xcols,
        [
            "Estado",
            "Pilotes",
            "Planta (m)",
            "Paso (m)",
            "h (m)",
            "m³",
            "kg est.",
            "Grupo",
            "Huella",
            "Nudo",
        ],
    ):
        p.text(x, 56, label, 9, TEAL, True)
    for i, row in enumerate([opt["before"], *opt["alternatives"]]):
        y = 65 + 8 * i
        if not row:
            p.text(12, y, "Partida sin equilibrio tridimensional", 9, ORANGE)
            continue
        if i == 1:
            p.box(11, y - 5, 274, 7, SOFT)

        def pair(key):
            return " x ".join(f"{v:.2f}" for v in row[key])

        vals = [
            "Inicial" if not i else f"Opción {i}",
            " x ".join(map(str, row["layout"])),
            pair("size"),
            pair("pitch"),
            f"{row['h']:.2f}",
            f"{row['volume']:.1f}",
            f"{row['steel']:.0f}",
        ]
        for x, label in zip(xcols, vals):
            p.text(x, y, label, 9, INK, i == 1)
        for x, key in zip(xcols[7:], ["group", "bearing", "node"]):
            p.text(x, y, f"{row[key]:.4f}", 9, ORANGE if row[key] > 1 else TEAL, i == 1)
    text(
        p,
        118,
        "Comparación de acero por mallas, longitudinales de pilotes y tirantes teóricos. El peso de barras dobladas se informa aparte.",
        MUTED,
    )
    text(
        p,
        129,
        f"{plan['ties']} tirantes · {plan['bars']} barras dibujadas · {plan['kg']:.1f} kg · Cuantía máxima conjunta de arranques {plan['rho']:.2%}",
        TEAL,
    )
    text(
        p,
        139,
        f"{plan['conflicts']} barras con interferencias · {plan['relocate']} por reubicar · {plan['unplaced']} sin espacio · {plan['unsupported']} tirantes sin trazado",
        ORANGE,
    )
    text(
        p,
        151,
        "Estudio provisional. La sección neta reserva las barras de arranque. El modelo no acredita resistencia adicional por el trazado propuesto.",
        ORANGE,
    )
    text(
        p,
        162,
        (
            "Se comprueban cruces entre tirantes y solapes con las mallas y los longitudinales del fuste. Verificar cercos y anclajes aparte."
            if plan.get("routing")
            else "El control de separación incluye únicamente las nuevas barras entre sí. Revisar cruces con las jaulas y mallas, recubrimientos y tolerancias."
        ),
        MUTED,
    )
    text(
        p,
        172,
        "Validar hipótesis de rigidez y suelo, zonas nodales, dobleces, anclaje real y comportamiento cíclico con los responsables del proyecto.",
        MUTED,
    )
    text(
        p,
        182,
        "No utilizar para fabricación ni construcción. Revisar NEC, ACI y AISC según el alcance y la edición contractual.",
        ORANGE,
    )
    if plan.get("routing"):
        routing_sheet(page, text, opt, plan["routing"])
    if opt.get("nodes"):
        node_sheet(page, text, s)
    for start in range(0, len(plan["schedule"]), 16):
        p = page("Encepado    /    Despiece preliminar de tirantes")
        text(
            p,
            36,
            "Dimensiones en mm y áreas en mm². Las cantidades requeridas incluyen barras pendientes. Ver el trazado y las interferencias en Blender.",
            MUTED,
        )
        cols = [12, 57, 81, 107, 131, 150, 171, 192, 212, 235]
        for x, label in zip(
            cols,
            [
                "Pilote / nodos",
                "As req.",
                "As prop.",
                "n x db",
                "Ld inf.",
                "Ld sup.",
                "R eje",
                "Faltan",
                "Mover",
                "Caso",
            ],
        ):
            p.text(x, 47, label, 9, TEAL, True)
        for i, row in enumerate(plan["schedule"][start : start + 16]):
            y = 56 + i * 8
            if not i % 2:
                p.box(11, y - 5, 274, 7, SOFT)
            values = [
                row["name"],
                f"{row['area']:.1f}",
                f"{row['provided']:.1f}",
                f"{row['count']} x {row['db']}",
                row["ld"],
                row["upper"],
                row["radius"],
                row["count"] - len(row["lines"]),
                len(row.get("move", [])),
                row["case"],
            ]
            for j, (x, v) in enumerate(zip(cols, values)):
                p.text(
                    x,
                    y,
                    str(v),
                    8,
                    ORANGE if j in (7, 8) and v else INK,
                    False,
                    50 if j == 9 else cols[j + 1] - x - 1,
                )
        text(
            p,
            187,
            "Ld recto a partir del arranque y de la tangencia superior. Requiere revisión de adherencia y confinamiento. Sin crédito resistente.",
            ORANGE,
        )


def routing_sheet(page, text, opt, rt):
    p = page("Trazado 3D    /    Pilotes e interferencias")
    text(
        p,
        35,
        f"Diámetro inicial {opt['baseDiameter']:g} mm · Selección de estudio {opt['diameter']:g} mm · La simulación conserva las capacidades iniciales y no permite cambiar el pilote.",
        TEAL,
    )
    columns = [12, 44, 95, 128, 157, 192, 225, 258]
    for x, label in zip(
        columns, ["D (mm)", "Datos", "Retícula", "h (m)", "Grupo", "Huella", "Nudo", "Máx. 3D"]
    ):
        p.text(x, 47, label, 9, TEAL, True)
    for i, entry in enumerate(opt["diameters"]):
        y = 56 + i * 10
        if entry["diameter"] == opt["diameter"]:
            p.box(11, y - 6, 274, 8, SOFT)
        p.text(12, y, f"{entry['diameter']:g}", 9, INK, True)
        p.text(
            44, y, {"BASE": "Inicial", "PROJECT": "Proyecto", "SCREEN": "Simulación"}[entry["mode"]], 9, INK
        )
        if "error" in entry:
            p.text(95, y, entry["error"], 9, ORANGE, False, 186)
            continue
        m = entry["metrics"]
        p.text(95, y, " x ".join(map(str, m["layout"])), 9)
        p.text(128, y, f"{m['h']:.2f}", 9)
        for x, key in zip(columns[4:], ["group", "bearing", "node", "peak"]):
            p.text(x, y, f"{m[key]:.4f}", 9, ORANGE if m[key] > 1 else TEAL)
    for i, entry in enumerate(opt["diameters"][1:]):
        if entry.get("source"):
            p.text(12, 94 + i * 6, f"Ø{entry['diameter']:g} mm · {entry['source']}", 8, MUTED, False, 269)
    mode = {"NODAL": "Rediseño nodal", "COMPACT": "Longitud", "CLEARANCE": "Separación"}[rt["goal"]]
    text(
        p,
        116,
        f"{mode} · {rt['trials']} variantes · {rt['rerouted']} barras modificadas · Revisión del trazado de la opción seleccionada",
        TEAL,
    )
    for j, (key, label) in enumerate(
        (
            ("between", "Separación entre tirantes"),
            ("mats", "Solapes con las mallas"),
            ("shafts", "Solapes con longitudinales de pilotes"),
            ("pairs", "Total de pares"),
            ("affected", "Barras afectadas"),
        )
    ):
        y = 126 + j * 9
        p.text(12, y, label, 9, INK)
        p.text(114, y, f"Antes   {rt['before'][key]}", 9, MUTED)
        p.text(183, y, f"Después   {rt['after'][key]}", 9, ORANGE if rt["after"][key] else TEAL)
    text(
        p,
        177,
        "Verificar la posición real de las zonas nodales, desvíos del armado, desarrollo, recubrimientos, tolerancias y cruces con cercos y anclajes.",
        MUTED,
    )
    text(
        p,
        186,
        "La revisión geométrica no acredita capacidad resistente ni sustituye el informe geotécnico por diámetro y longitud.",
        ORANGE,
    )


def node_sheet(page, text, s):
    opt = s["optimization"]
    study = opt["nodes"]
    previous = study["original"]
    plan = s["rebar"]
    chosen = opt["selected"]
    routing = plan["routing"]
    p = page("Encepado    /    Redistribución nodal")
    text(
        p,
        35,
        f"{s['cases']} casos simultáneos · residuo máximo {s['residual']:.3g} kN · cargas, reacciones y sección de la alternativa seleccionada sin cambios.",
        TEAL,
    )
    if study["accepted"]:
        text(
            p,
            152,
            f"Desvío máximo del tramo respecto del tirante teórico {study['maxAngle']:.2f}° · desfase superior máximo {study['maxOffset']:.1f} mm. Verificar anclaje y fuerzas de desvío.",
            ORANGE,
        )
        text(
            p,
            45,
            f"{study['steps']} iteraciones · {study['rounds']} pasadas de trazado · Ø{study['diameter']} mm. Se conserva la referencia para comparar.",
            INK,
        )
    else:
        text(p, 45, study["reason"], ORANGE)
    for i, (key, label) in enumerate((("bearing", "Huella"), ("node", "Nudo"))):
        p.text(
            12 + i * 102,
            56,
            f"{label} máxima D/C    {previous[key]:.4f}  a  {chosen[key]:.4f}",
            10,
            INK,
            True,
        )
    text(
        p,
        67,
        f"Tirantes inclinados · {study['bars']} a {plan['bars']} barras · {study['kg']:.1f} a {plan['kg']:.1f} kg · {study['pairs']} a {routing['after']['pairs']} interferencias",
        TEAL,
    )
    for k, head in enumerate(s["heads"][:20]):
        x = 12 + 138 * (k // 10)
        if k % 10 == 0:
            p.text(
                x,
                78,
                "Pilote          Huella inicial / final              Nudo inicial / final",
                9,
                TEAL,
                True,
            )
        y = 86 + 7 * (k % 10)
        p.text(x, y, f"P{head['pile']}", 9, INK)
        for dx, key, prior in ((22, "bearing", "previousBearing"), (78, "node", "previousNode")):
            p.text(
                x + dx,
                y,
                f"{head.get(prior, head[key]):.4f}  /  {head[key]:.4f}",
                9,
                ORANGE if head[key] > 1 else INK,
            )
    text(
        p,
        160,
        "Se muestran hasta 20 cabezas. Las envolventes consideran el grupo completo. Consulte todos los casos críticos en las hojas de cabezas.",
        MUTED,
    )
    text(
        p,
        169,
        "La redistribución es un campo estático de estudio. Verificar compatibilidad de deformaciones, anclajes y desviaciones del armado respecto de los nudos.",
        MUTED,
    )
    text(
        p,
        178,
        "La comparación de diámetros corresponde al estudio previo a la redistribución. La búsqueda de trazados se repite sobre el armado recalculado.",
        MUTED,
    )
    text(
        p, 187, "Controles locales y cíclicos pendientes. No apto para fabricación ni construcción.", ORANGE
    )
