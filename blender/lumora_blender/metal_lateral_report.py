"""Review sheets for the 3D steel study. SI engineering units on output."""

from .sheet_pdf import INK, MUTED, ORANGE, TEAL


def lateral_report(r, s, page, text, table):
    moments = [g for g in s["joints"] if g.get("kind") == "MOMENT"]
    for start in range(0, len(moments), 2):
        p = page("Momento al alma    /    Diafragmas y solapes soldados")
        text(
            p,
            36,
            "Flexión principal con resortes de giro. Sin precalificación AISC 358. Confirmar rigidez, ductilidad, soldaduras, panel y eje débil.",
            ORANGE,
        )
        for i, g in enumerate(moments[start : start + 2]):
            y = 46 + 73 * i
            ends = " y ".join(k for k, on in zip(("i", "j"), g["connected"]) if on)
            text(
                p,
                y,
                f"{g['name']}    /    Resorte en {ends}    ·    K asumida {g['jointK']:g} MN m/rad",
                TEAL,
            )
            if "error" in g:
                text(p, y + 10, g["error"], ORANGE)
                continue
            text(
                p,
                y + 8,
                f"Diafragmas {g['plate']} mm    Lengüeta {g['width']} mm    Solape {g['lap']} mm    Filetes {g['weld']} mm    Placa de corte {g['webPlate']} mm    Filetes verticales {g['webLeg']} mm",
            )
            text(
                p,
                y + 16,
                f"Mu {g['mu'] / 1e6:.2f} kN m    Vu {g['vu'] / 1000:.1f} kN    Fuerza de placa {g['pu'] / 1000:.1f} kN    Objetivo de viga 1,1 Ry Fy Z {g['mp'] / 1e6:.2f} kN m",
            )
            text(
                p,
                y + 24,
                f"Giro relativo {g['rotation']:.6f} rad    K de placas {g['upper']:.2f} MN m/rad    Jerarquía {g['hierarchy']:.2f}    ·    Caso {g['case']}    Extremo {'ij'[g['end']]}    {g['critical']} {g['peak']:.2%}",
                TEAL,
            )
            for j, (key, value) in enumerate(g["checks"].items()):
                p.text(12 + 135 * (j % 2), y + 33 + 7 * (j // 2), key + f"    {value:.2%}", 9, INK)
            for j, seat in enumerate(g["seats"]):
                p.text(
                    12 + 135 * j,
                    y + 62,
                    f"{'ij'[j]}    Ancho {seat['width']:g} mm    Cara {seat['face']:g} mm    Proyección {seat['offset']:g} mm    M 8.2 {seat['m82'] / 1e6:.2f} kN m",
                    9,
                    MUTED,
                )
    rows = s["braces"]
    if not rows:
        return
    from .metal_capacity_report import sheets

    o = r["options"]
    sheets(s["capacity"], o, page, text, table)
    table(
        "Cruces sísmicas    /    NEC-SE-AC 8.2 · HSS circular A500 Gr. B",
        [
            (13, "VANO"),
            (57, "EJE"),
            (69, "NUDOS"),
            (91, "Ø × t mm"),
            (122, "L m"),
            (137, "KL/r"),
            (155, "D/t ef."),
            (174, "kg"),
            (193, "USO"),
            (215, "CONTROL"),
        ],
        [
            [
                d["name"],
                d["axis"],
                f"{d['i'] + 1}–{d['j'] + 1}",
                f"{d['d']:g} × {d['t']:g}",
                f"{d['length'] / 1000:.2f}",
                f"{d['slender']:.2f}",
                f"{d['d'] / d['te']:.2f}",
                f"{d['kg']:.1f}",
                f"{d['peak']:.2%}",
                ("FUERA · " if d["peak"] > 1 else "") + d["critical"],
            ]
            for d in rows
        ],
        f"K {o['braceK']:g}    Longitud completa    KL/r máx. {rows[0]['limit']:.2f}    D/t máx. {0.038 * 200000 / 290:.2f}    Diagonales {s['braceKg']:.1f} kg    Iteraciones {s['passes']}    Diámetro máx. {o['braceMax']:g} mm",
    )
    table(
        "Diagonales    /    Tracción, compresión y deriva",
        [
            (13, "NUDOS"),
            (36, "Tu"),
            (56, "phi Tn"),
            (76, "CASO T"),
            (130, "Cu"),
            (151, "phi Cn"),
            (172, "CASO C"),
            (213, "DERIVA"),
            (235, "TRACCIÓN · LÍNEA"),
        ],
        [
            [
                f"{d['i'] + 1}–{d['j'] + 1}",
                f"{d['tension'] / 1000:.2f}",
                f"{d['phiT'] / 1000:.1f}",
                d["tCase"],
                f"{d['compression'] / 1000:.2f}",
                f"{d['phiC'] / 1000:.1f}",
                d["cCase"],
                f"{d['drift']:.3%}",
                f"{d['share']:.1%}–{d['shareMax']:.1%}" if d["share"] is not None else "Revisar",
            ]
            for d in rows
        ],
        f"Fuerzas en kN. Deriva de piso en el eje de la diagonal frente a {o['braceDrift']:g} %. Revisar el reparto horizontal de tracción de 30–70 % por línea en ambos sentidos.",
    )
    table(
        "Uniones de diagonales    /    Acciones de referencia por capacidad",
        [
            (13, "NUDOS"),
            (44, "Ry Fy Ag · kN"),
            (91, "1,1 Ry Pn · kN"),
            (143, "1,1 Ry Mp · kN m"),
            (200, "L/4 · mm"),
            (242, "D · mm"),
        ],
        [
            [
                f"{d['i'] + 1}–{d['j'] + 1}",
                f"{d['expectedT'] / 1000:.1f}",
                f"{d['expectedC'] / 1000:.1f}",
                f"{d['expectedM'] / 1e6:.2f}",
                f"{d['length'] / 4:.1f}",
                f"{d['d']:g}",
            ]
            for d in rows
        ],
        "Demandas independientes para revisar cartelas y anclajes. Proteger el cuarto central y una longitud D en cada extremo. Confirmar la solución de cruce.",
    )
    table(
        "Selección de secciones    /    Recálculos del modelo completo",
        [(13, "PASO"), (32, "PESO kg"), (61, "USO MÁX."), (95, "VANOS FUERA DE RANGO")],
        [
            [i + 1, f"{it['kg']:.1f}", f"{it['peak']:.2%}", ", ".join(it["failed"]) or "–"]
            for i, it in enumerate(r["model"]["braceHistory"])
        ],
        "Se actualizan rigidez, peso y efectos de segundo orden. Se conserva la última serie evaluada y se identifican vanos agotados.",
    )
    p = page("Alcance    /    Arriostramientos y transferencia de momento")
    for i, line in enumerate(
        [
            "PEAC · NEC-SE-AC 6.2 y 8.2, AISC 341-10 y 360-10. Comprobar edición, certificados, disponibilidad y requisitos específicos.",
            "HSS circular ERW. Fy 290 MPa, Fu 400 MPa, Ry 1,4. Espesor resistente 0,93 t. Área efectiva completa sin ranuras ni corte diferido.",
            "Cruces concéntricas articuladas sin nudo intermedio ni reducción de longitud por el cruce. Peso propio nominal repartido a los extremos.",
            "Se estudian dos estados de capacidad por eje mediante fuerzas impuestas. No se simula la historia de degradación cíclica.",
            "Justificar R, regularidad, líneas resistentes, compatibilidad con CVSR, zonas protegidas, diafragmas y fuerzas de colectores.",
            "Confirmar el reparto de fuerzas por nivel, los colectores y la transferencia de las combinaciones de capacidad hasta el suelo.",
            "Revisar el mecanismo del cruce, placas y cartelas, tolerancias, rotación, empalmes y resistencia local de los perfiles.",
            "En nudos compartidos comprobar 0,025 rad en uniones simples o la alternativa de momento de NEC 8.2 y la transferencia de fuerzas de las diagonales.",
            "Las derivas informadas provienen del análisis global elástico con P-Delta. Validar desplazamientos, estabilidad e imperfecciones en el proyecto.",
        ]
    ):
        text(p, 41 + i * 15, line)
