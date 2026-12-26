"""Calculation record and link projection. Source units throughout are N and mm."""

from .sheet_pdf import Page, pdf, INK, TEAL, MUTED, WHITE, ORANGE, SOFT
from .frame_exchange import encode
from .frame_geometry import identity
from .metal_report import label
from . import metal_warp


def summary(r):
    model = r["model"]
    o = r["options"]
    eq = model["eq"]
    return dict(
        revision=identity("space/11", encode(r)),
        basis=r["basis"],
        kg=r["kg"],
        grade=o["grade"],
        nodes=len(model["nodes"]),
        bars=len(r["members"]),
        governing=[m["governing"] for m in r["members"]],
        cases=len(model["cases"]),
        pending=r["pending"],
        drift=max(m["drift"] for m in r["members"]),
        seismic={
            axis: eq["directions"][axis]["base"] if eq else o[k]
            for axis, k in (("x", "quake"), ("y", "quakeY"))
        },
        reviews=r["reviews"],
        torsion=[
            dict(name=m["name"] + suffix, **m[k])
            for m in r["members"]
            for k, suffix in (("warping", ""), ("reducedWarp", " · CVSR"))
            if k in m
        ],
        twistLimit=o["twistLimit"],
        arm=o["arm"],
        joints=r["joints"],
        braces=model["braces"],
        capacity=r["capacity"],
        braceKg=sum(d["kg"] for d in model["braces"]),
        passes=len(model["braceHistory"]),
        panels=r["panels"],
        bases=r["bases"],
        shared=r.get("shared"),
    )


def document(r):
    pages = []
    s = summary(r)
    model = r["model"]
    o = r["options"]

    def page(title):
        p = Page(297, 210)
        pages.append(p)
        p.box(0, 0, 297, 26, INK, INK)
        p.text(12, 10, "LUMORA    /    ACERO 3D    /    " + s["revision"][:12], 9, "84ded4", True)
        p.text(12, 20, title, 16, WHITE, True, 235)
        p.text(257, 18, f"AC   /   {len(pages):02}", 11, WHITE, True)
        p.line(12, 194, 285, 194)
        p.text(12, 202, r["basis"], 9, MUTED)
        p.text(
            181,
            202,
            "Revisión profesional pendiente. Sin validez para construcción.",
            9,
            ORANGE,
            True,
            103,
        )
        return p

    def text(p, y, msg, color=INK):
        p.text(12, y, msg, 10, color, color == TEAL, 271)

    def table(title, columns, rows, note):
        for start in range(0, len(rows), 17):
            p = page(title)
            text(p, 37, note, MUTED)
            for i, row in enumerate([[c[1] for c in columns], *rows[start : start + 17]]):
                y = 49 + 8 * i
                if not i or i % 2 == 0:
                    p.box(11, y - 5.5, 274, 8, SOFT if i else TEAL)
                for (x, _), right, value in zip(columns, [c[0] for c in columns[1:]] + [285], row):
                    p.text(x, y, str(value), 9, INK if i else WHITE, not i, right - x - 3)

    p = page("Pórtico espacial    /    Alcance y resultados")
    text(
        p,
        37,
        f"{s['grade']}   ·   {s['nodes']} nudos   ·   {s['bars']} perfiles   ·   {s['kg']:.1f} kg en barras y refuerzos   ·   {s['cases']} casos   ·   Pendientes {s['pending']}",
        TEAL,
    )
    text(
        p,
        47,
        "Vigas, kN/m    "
        + "    ".join(
            f"{name} {o[k]:g}"
            for name, k in zip(("D", "L", "Lr", "S", "R"), ("dead", "live", "roof", "hail", "rain"))
        )
        + "    + peso de perfiles. Revisar áreas tributarias y cargas adicionales.",
    )
    text(
        p,
        56,
        f"Resultantes, kN    WX {o['wind']:g}    WY {o['windY']:g}    EX {s['seismic']['x']:.2f}    EY {s['seismic']['y']:.2f}    ·    Deriva máxima amplificada {s['drift']:.3%}    ·    Límite 2 %",
    )
    eq = model["eq"]
    site = o.get("site", {})
    text(
        p,
        65,
        (
            f"Sismo estático    W {eq['weight']:.2f} kN    Suelo {site['soil']}    Zona {site['zone'] + 1}    I {site['importance']:g}"
            if eq
            else "Sismo manual por altura"
        )
        + f"    Rx {site.get('rx', o['rx']):g}    Ry {site.get('ry', o['ry']):g}    ·    0,75 R por deriva elástica con incremento conservador del 8 % por CVSR",
    )
    text(
        p,
        74,
        f"K mayor {o['kx']:g}    K menor {o['ky']:g}    Lb {o['lb']:g} m (0 = tramo)    L/{o['deflection']} en D+L    ·    Pedestal inicial {o['pedestal']:g} mm cuadrado    Altura {o['depth']:g} mm    f'c {o['fc']:g} MPa",
    )
    if s["capacity"] and s["capacity"]["failed"]:
        text(
            p,
            86,
            "ESTUDIO INCOMPLETO · Casos de capacidad sin resolver. No usar para dimensionar.",
            ORANGE,
        )
    else:
        text(p, 86, "Hipótesis y verificaciones del especialista", TEAL)
    for i, line in enumerate(
        [
            "Seis grados de libertad por nudo, ejes ortogonales, bases empotradas. Torsión de Vlasov y P-Delta global por cuerda.",
            "Inercia bruta, sin diafragma rígido. Revisar estabilidad, imperfecciones, segundo orden local, restricciones de giro y de alabeo.",
            "NEC-SE-CG 1 a 7. Sismo en ambos sentidos y 100/30 con excentricidades de ±5 % de la dimensión transversal de cada nivel.",
            "Justificar el sistema resistente, R, arriostramientos, regularidad, masas, espectro, análisis modal y acción vertical según proyecto.",
            "CVSR a ambas alas de columna según NEC-SE-AC 9.4. Los recortes son candidatos. La unión a momento al alma requiere calificación propia.",
            "Verificar equivalencia a perfiles rolados, tenacidad, SRPC de demanda crítica, accesos, zona protegida, tolerancias e inspección.",
            "Las placas de continuidad y refuerzo requieren verificación local J10 y de sus soldaduras. Confirmar el arriostramiento de alas.",
            "Base rígida sobre resortes unilaterales. Sin fricción ni confinamiento. Comprobar rigidez real, grout, flexión de barras y soldadura de pie.",
            "Anclajes de cabeza embebida F1554 Gr. 55. J3 y chequeos parciales del Ap. D de ACI 318 en hormigón fisurado. Revisar ductilidad y refuerzo.",
            "Validar suelo y cimentación por separado. La revisión de especialista es obligatoria incluso sin avisos numéricos.",
        ]
    ):
        text(p, 96 + 9 * i, line)
    table(
        "Perfiles    /    Utilización y torsión",
        [
            (13, "PIEZA"),
            (67, "NUDOS"),
            (87, "I · mm"),
            (143, "H1"),
            (162, "T kN m"),
            (186, "DERIVA"),
            (207, "FLECHA mm"),
            (232, "CONTROL"),
        ],
        [
            [
                m["name"],
                f"{m['i'] + 1}–{m['j'] + 1}",
                label(m["section"]),
                f"{m['interaction']:.2%}",
                f"{m['torsion'] / 1e6:.3f}",
                f"{m['drift']:.2%}",
                f"{m['service']:.2f}",
                ("FUERA " if m["peak"] > 1 else "") + m["critical"],
            ]
            for m in r["members"]
        ],
        "H1 usa solicitaciones biaxiales concurrentes. T es la demanda máxima absoluta de torsión. Ver el control H3.3 y las hipótesis de alabeo.",
    )
    table(
        "Esfuerzos simultáneos    /    Control de interacción H1",
        [
            (13, "PIEZA"),
            (64, "CASO · x/L"),
            (126, "N"),
            (152, "M fuerte"),
            (181, "M débil"),
            (208, "V alma"),
            (236, "V ala"),
            (261, "T"),
        ],
        [
            [
                m["name"],
                m["h1case"],
                *[f"{val / (1e6 if k in (1, 2, 5) else 1000):.3f}" for k, val in enumerate(m["actions"])],
            ]
            for m in r["members"]
        ],
        "Fuerzas en kN y momentos en kN m de la misma sección y caso. Axil positivo en compresión. Los ejes locales siguen el perfil.",
    )
    if eq:
        table(
            "Sismo estático    /    Distribución por altura",
            [
                (13, "ALTURA m"),
                (65, "PESO kN"),
                (109, "FX kN"),
                (153, "FY kN"),
                (197, "CORTE X"),
                (241, "CORTE Y"),
            ],
            [
                [
                    f"{v:.3f}"
                    for v in (x["height"], x["weight"], x["force"], y["force"], x["shear"], y["shear"])
                ]
                for x, y in zip(eq["directions"]["x"]["rows"], eq["directions"]["y"]["rows"])
            ],
            "Masa tributaria por nudo. Sin masa de los apoyos. Acciones ortogonales con excentricidad donde existe ancho transversal.",
        )
    table(
        "Casos    /    Equilibrio en ejes globales",
        [(13, "CASO"), (81, "FX"), (114, "FY"), (147, "FZ"), (180, "RX"), (213, "RY"), (246, "RZ")],
        [
            [
                c["case"],
                *[f"{a / 1000:.3f}" for a in c["load"]],
                *[f"{sum(a) / 1000:.3f}" for a in list(zip(*c["reactions"]))[:3]],
            ]
            for c in model["cases"]
        ],
        "Fuerzas aplicadas y suma de reacciones en kN. EX y EY aislados controlan derivas. Las etiquetas ex y ey indican el signo de excentricidad.",
    )
    table(
        "Sistema lateral    /    Revisión necesaria",
        [(13, "OBSERVACIÓN")],
        [[reason] for reason in s["reviews"]],
        "La estabilidad numérica del modelo con apoyos empotrados no demuestra la aptitud sísmica. Verificar también sistemas y rigideces en los demás niveles.",
    )
    rows = s["torsion"]
    table(
        "Torsión y alabeo    /    Perfiles I · Vlasov",
        [
            (13, "PIEZA"),
            (66, "ALABEO"),
            (102, "T máx."),
            (123, "T SV"),
            (145, "T alb."),
            (167, "B máx."),
            (191, "Giro D+L"),
            (218, "Giro LRFD"),
            (251, "k torsión"),
        ],
        [
            [
                w["name"],
                w["condition"],
                *[f"{w[k] / 1e6:.4f}" for k in ("torque", "sv", "tw")],
                f"{w['bimoment'] / 1e9:.5f}",
                f"{w['twist']:.4f}°",
                f"{w['ultimate']:.4f}°",
                f"{w['k'] / 1e6:.3f}",
            ]
            for w in rows
        ],
        "Máximos absolutos independientes. T en kN m, B en kN m² y k en kN m/rad. i corresponde al extremo de menor coordenada. Giro relativo a i.",
    )
    table(
        "Tensiones combinadas    /    AISC 360 H3.3 y controles adicionales",
        [
            (13, "PIEZA"),
            (62, "s alb."),
            (80, "t alb."),
            (98, "t SV"),
            (116, "s máx."),
            (135, "t máx."),
            (154, "USO"),
            (173, "CONTROL"),
            (225, "CASO · x/L"),
        ],
        [
            [
                w["name"],
                *[f"{w[k]:.2f}" for k in ("sigmaW", "tauW", "tauSV", "normal", "shear")],
                f"{w['peak']:.2%}",
                w["critical"],
                w["case"],
            ]
            for w in rows
        ],
        "MPa. s normal y t cortante. Las envolventes independientes no se suman. La utilización se calcula por combinación y tramo.",
    )
    table(
        "Resistencia y servicio    /    Relaciones demanda - capacidad",
        [
            (13, "PIEZA"),
            (71, "H3 · NORMAL"),
            (104, "H3 · CORTE"),
            (136, "ALA"),
            (158, "ALMA"),
            (185, "VON MISES"),
            (217, "ESTABILIDAD"),
            (253, "GIRO"),
        ],
        [
            [
                w["name"],
                *[
                    f"{w['checks'][key]:.2%}"
                    for key in (
                        "H3.3 · normal",
                        "H3.3 · cortante",
                        "Pandeo local · ala libre",
                        "Alma · corte combinado",
                        "Interacción elástica · von Mises",
                        "Alabeo · estabilidad",
                    )
                ],
                f"{w['twist'] / s['twistLimit']:.2%}" if "load" in w else "–",
            ]
            for w in rows
        ],
        "Máximos por control. El giro corresponde a la barra completa. El recorte utiliza las celdas que cruzan la zona de ancho reducido.",
    )
    # Display one signed, compatible case per member, never a sum of maxima.
    graphs = sorted((m for m in r["members"] if m["torsion"] > 1e-6), key=lambda m: -m["torsion"])
    for start in range(0, len(graphs), 3):
        p = page("Diagramas    /    Torsión y bimomento")
        text(
            p,
            35,
            "Caso de mayor |T| por perfil. Desde i hasta j. Cada gráfico indica el máximo absoluto de su propia escala. Ordenadas positivas hacia arriba.",
            MUTED,
        )
        for row, m in enumerate(graphs[start : start + 3]):
            y = 45 + 49 * row
            w = m["warping"]
            case, ti, tj = w["load"]
            L = m["length"]
            params = metal_warp.stiffness(m["cap"], L, w["mode"])
            vals = metal_warp.fields(params, L, [L * k / 64 for k in range(65)], ti, tj)
            text(
                p,
                y,
                f"{m['name']}    /    {case}    ·    Alabeo {w['condition'].lower()}    ·    L {L / 1000:.3f} m    ·    T en i / j {ti / 1e6:.4f} / {tj / 1e6:.4f} kN m",
                TEAL,
            )
            for col, (title, values) in enumerate(
                zip(("Saint-Venant · kN m", "Alabeo · kN m", "Bimomento · kN m²"), vals)
            ):
                x = 12 + 92 * col
                scale = max(abs(values))
                p.box(x, y + 4, 87, 38, SOFT, SOFT)
                p.text(x + 3, y + 10, title, 9, INK, True)
                p.text(x + 63, y + 10, f"{scale / (1e9 if col == 2 else 1e6):.5f}", 9, TEAL, True, 22)
                p.line(x + 3, y + 26, x + 84, y + 26, MUTED)
                if scale > 1e-6:
                    p.path(
                        [(x + 3 + 81 * k / 64, y + 26 - 12 * v / scale) for k, v in enumerate(values)],
                        ORANGE if col == 2 else TEAL,
                        0.55,
                    )
    p = page("Hipótesis    /    Torsión y conexiones al alma")
    for i, line in enumerate(
        [
            f"Brazo local y de cargas de gravedad {s['arm']:g} mm, solo en vigas sin rótulas. Peso propio centrado. Límite de giro de proyecto D+L {s['twistLimit']:g}°.",
            "Alabeo libre implica B = 0. Fijo implica derivada del giro nula. Se requiere justificar cada restricción y su transferencia de bimomento.",
            "Beta² = GJ / (E Cw). T = Tsv + Tw. B' = Tw. Barras prismáticas con torsor lineal. No se comparte el alabeo entre barras.",
            "64 intervalos por barra. Tensión normal por axial, doble flexión y B. Cortante de ambos ejes, Saint-Venant y alabeo.",
            "Límites elásticos H3.3 con 0,90 Fy y 0,90 × 0,60 Fy. Se añaden von Mises, pandeo de ala y una interacción conservadora con Fcr.",
            "Revisar inestabilidad por torsión y detalles locales. En CVSR se usa el ancho mínimo en los recortes y acciones de la sección bruta.",
            "La unión simple libera giros en ambos planos y torsión. Requiere arriostramiento independiente contra vuelco y revisión de capacidad de rotación.",
            "No usar la placa simple como conexión sísmica a momento. Verificar el sistema lateral y R en cada dirección después de las liberaciones.",
            "Pernos A325M pretensados, agujeros estándar, superficies clase A, una interfaz. Doble filete E70. Revisar palanca, deslizamiento y J10.",
            "Verificar transferencia del refuerzo al alma, excentricidad fuera del plano, soldaduras, tolerancias y zonas protegidas antes de detallar.",
        ]
    ):
        text(p, 40 + i * 14, line)
    tabs = [g for g in s["joints"] if g.get("kind") == "WEB"]
    for start in range(0, len(tabs), 2):
        p = page("Vigas secundarias    /    Placa simple al alma de columna")
        text(
            p,
            36,
            "Dimensiones en mm. Un juego por extremo. Fuerzas en kN. El detalle queda sujeto a revisión del soporte y del arriostramiento.",
            MUTED,
        )
        for i, g in enumerate(tabs[start : start + 2]):
            y = 47 + 74 * i
            text(
                p,
                y,
                g["name"]
                + "    ·    Extremos articulados "
                + ", ".join(k for k, active in zip(("i", "j"), g["releases"]) if active),
                TEAL,
            )
            if "error" in g:
                text(p, y + 10, g["error"], ORANGE)
                continue
            text(
                p,
                y + 9,
                f"Placa {g['width']} × {g['height']} × {g['plate']}    Filetes {g['weld']}    Soporte mín. {g['support']:g}    Holgura {g['gap']}    Excentricidad {g['e']}    Borde {g['edge']}",
            )
            text(
                p,
                y + 18,
                f"{g['rows']} M{g['diameter']}    Agujero {g['hole']}    Paso {g['pitch']}    Pretensión {g['pretension']} kN    Demanda máx. por perno {g['bolt'] / 1000:.2f} kN    Flujo máx. {g['flow']:.1f} N/mm",
            )
            text(
                p,
                y + 27,
                f"{g['critical']}    {g['peak']:.2%}    Caso {g['case']}    Extremo {'ij'[g['end']]}    |N| {g['forces'][0] / 1000:.2f}    |V| {g['forces'][1] / 1000:.2f}",
                TEAL,
            )
            for j, (key, value) in enumerate(g["checks"].items()):
                p.text(12 + 135 * (j % 2), y + 35 + 7 * (j // 2), key + f"    {value:.2%}", 9, INK)
    from .metal_lateral_report import lateral_report

    lateral_report(r, s, page, text, table)
    rigid = [g for g in s["joints"] if "kind" not in g]
    for start in range(0, len(rigid), 3):
        p = page("Conexiones sísmicas   /   CVSR · NEC-SE-AC 9.4")
        text(
            p,
            36,
            "Un recorte en cada extremo. Dimensiones en mm, fuerzas en kN, momentos en kN m. Confirmar la precalificación y la soldadura de penetración completa.",
            MUTED,
        )
        for i, g in enumerate(rigid[start : start + 3]):
            y = 47 + 48 * i
            text(p, y, g["name"], TEAL)
            if "error" in g:
                text(p, y + 10, g["error"], ORANGE)
                continue
            text(
                p,
                y + 8,
                f"a / b / c    {g['a']} / {g['b']} / {g['c']}    Radio {g['radius']:.2f}    Zona protegida {g['protected']}    Sh {g['sh']:.1f}    Lh {g['lh']:.1f}    Lb máx. {g['lbmax']:.1f}",
            )
            text(
                p,
                y + 16,
                f"Z reducido {g['zr']:.0f} mm³    Mpr {g['mpr'] / 1e6:.2f}    Mf {g['mf'] / 1e6:.2f} < Mpe {g['mpe'] / 1e6:.2f}    V reducido {g['v'] / 1000:.2f}    Vu {g['vu'] / 1000:.2f}",
            )
            text(
                p,
                y + 24,
                f"Placa de cortante · alto {g['plateDepth']:g} y espesor {g['plate']:g}    Refuerzo del filete {g['seam']:g} hasta {g['seamLength']:.1f}    H1 biaxial reducido {g['ratio']:.1%}",
            )
    table(
        "Nudos    /    Jerarquía y zona de panel",
        [
            (13, "NUDO"),
            (32, "COLUMNA"),
            (81, "C / V"),
            (102, "Ru"),
            (126, "phi Rn"),
            (151, "CONT."),
            (175, "DOBLE"),
            (198, "REVISIÓN"),
        ],
        [
            [
                p["node"] + 1,
                p["column"],
                f"{p['ratio']:.3f}",
                f"{p['ru'] / 1000:.1f}",
                f"{p['phiRn'] / 1000:.1f}",
                p["continuity"],
                p["doubler"],
                " · ".join(p["issues"]) or "Revisar detalle",
            ]
            for p in r["panels"]
        ],
        "Columna fuerte / viga débil ≥ 1. Cortes en kN. Espesores en mm, refuerzo por cara. Solo se suman las vigas con recorte propuesto.",
    )
    for b in r["bases"]:
        p = page("Base    /    " + b["name"])
        if "error" in b:
            text(p, 42, b["error"], ORANGE)
            continue
        text(
            p,
            37,
            f"Placa {b['width']} × {b['height']} × {b['thickness']} mm    {b.get('count', 4)} anclajes de {b['inches']} pulg    Hef {b['hef']} mm    Taladro {b['hole']} mm    Borde mínimo al hormigón {b['edge']:g} mm",
            TEAL,
        )
        text(
            p,
            46,
            f"Extremos (±{b['x']}, ±{b['y']}) mm    Área roscada {b['area']:.2f} mm²    Resistencia del acero por barra    T {b['ft'] / 1000:.2f} kN    V {b['fv'] / 1000:.2f} kN",
        )
        text(
            p,
            55,
            f"Envolventes independientes    Presión {b['pressure']:.2f} MPa    Tracción {b['tension'] / 1000:.2f} kN    Corte {b['shear'] / 1000:.2f} kN",
        )
        text(
            p,
            65,
            ("Sin refuerzo específico · " if "transfer" in b else "")
            + f"Caso crítico {b['case']}    ·    {b['critical']}    ·    {b['peak']:.2%}"
            + ("    FUERA DE RANGO" if b["peak"] > 1 else ""),
            ORANGE if b["peak"] > 1 else TEAL,
        )
        text(
            p,
            74,
            ("Cota por componentes    " if b["case"].startswith("NEC 7.5") else "Reacción simultánea    ")
            + "    ".join(
                f"{key} {v / (1000 if i < 3 else 1e6):.3f}"
                for i, (key, v) in enumerate(zip(("X", "Y", "Z", "Mx", "My", "Mz"), b["actions"]))
            )
            + "    (kN, kN m)",
        )
        if "search" in b:
            from .metal_pedestal_report import details

            details(b, p, page, text)
            if "foundation" in b:
                from .metal_foundation_report import details as foundation_details

                foundation_details(b, o, page, text)
            continue
        for i, (key, u) in enumerate(b["checks"].items()):
            text(p, 87 + 9 * i, key, ORANGE if u > 1 else INK)
            textvalue = f"{u:.2%}"
            p.text(112, 87 + 9 * i, textvalue, 10, INK, True)
            p.box(149, 83 + 9 * i, 130, 4, SOFT)
            p.box(149, 83 + 9 * i, 130 * min(u, 1), 4, ORANGE if u > 1 else TEAL)
        text(
            p,
            178,
            (
                "Sin solución en la serie de cuatro anclajes. Revisar transferencia del corte y refuerzo de anclaje al pedestal."
                if b["peak"] > 1
                else "Contacto en 256 celdas con cuatro barras. Revisar transferencia de corte, tracción y soldaduras de demanda crítica."
            ),
            MUTED,
        )
    if r.get("shared"):
        from .metal_collective_report import details as comparison

        comparison(r["shared"], o, page, text)
        from .metal_collective_report import path_sheet

        for choice in r["shared"]["alternatives"]:
            if "pileSTM" in choice:
                path_sheet(choice["pileSTM"], page, text)
    return pdf(pages)
