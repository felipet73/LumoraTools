"""Supplemental support sheets. All dimensions in mm, forces in kN."""

from math import ceil
from .sheet_pdf import INK, TEAL, MUTED, ORANGE, SOFT


def details(b, o, page, text):
    c = b["cage"]
    f = b["foundation"]
    pad, hp = f["pad"], f["hairpins"]
    if "transfer" in b:
        transfer_sheet(b, page, text)
        if b["transfer"].get("pedestalSTM"):
            pedestal_sheet(b, page, text)
            if b["transfer"].get("breakout"):
                breakout_sheet(b, page, text)
        if b["transfer"].get("audit"):
            audit_sheet(b, page, text)
            if b["transfer"]["audit"].get("jacket"):
                jacket_sheet(b, page, text)
            if "cycles" in b["transfer"]["audit"]:
                cyclic_sheet(b, page, text)
        if b["transfer"].get("stm"):
            anchor_sheet(b, page, text)
    p = page("Cimentación aislada    /    " + b["name"])
    text(
        p,
        36,
        f"Pedestal {c['side']:g} × {c['side']:g} × {c['depth']:g} mm    ·    {f['service']} casos de servicio    ·    {f['ultimate']} de resistencia    ·    Límite de zapata {f['clear']:g} mm",
        TEAL,
    )
    text(
        p,
        44,
        f"Admisible bruta {o['allowable']:g} kPa    ·    Última {o['soilUlt']:g} kPa    ·    L máx. / normal {o['liveMax']:g}    ·    Fricción {o['soilMu']:g}    ·    FS deslizamiento {o['slideFS']:g}    ·    Cero indica dato ausente",
    )
    text(
        p,
        52,
        "NEC-SE-GC §6.2 tabla 6 · FSIM 3 / 2,5 / 1,5 con presión última. Peso 24 kN/m³. Sin relleno, agua, empuje pasivo ni cálculo de asentamientos.",
        MUTED,
    )
    text(
        p,
        61,
        "Pedestal B × H       Zapata L × h         Volumen total       Ensayos        Diagnóstico por alternativa",
        TEAL,
    )
    for i, row in enumerate(f["history"]):
        y = 70 + 6.4 * i
        if i == f["selected"]:
            p.box(11, y - 5, 275, 6.5, SOFT)
        p.text(12, y, f"{row['side']:g} × {row['depth']:g}", 9, INK, i == f["selected"])
        if row.get("foot"):
            p.text(49, y, f"{row['foot']:g} × {row['h']:g}", 9)
            p.text(84, y, f"{row['volume']:.2f} m³", 9)
        p.text(119, y, str(row.get("tested", 0)), 9)
        p.text(
            144,
            y,
            row.get("error", "En rango preliminar"),
            8,
            ORANGE if row.get("error") else TEAL,
            False,
            140,
        )
    text(
        p,
        136,
        f.get("resizeNote")
        or f["error"]
        or "Alternativa preliminar de menor volumen entre los ensayos en rango. Pendiente de revisión profesional.",
        ORANGE if f["error"] else TEAL,
    )
    if "side" in pad:
        text(
            p,
            144,
            f"Extremos brutos de servicio {pad['qMin']:.2f} a {pad['qMax']:.2f} kPa    ·    Máximo {pad['qCase']}    ·    Peso de pedestal y zapata {pad['weight'] / 1000:.2f} kN",
        )
        text(
            p,
            152,
            f"Extremos factorizados {pad['uMin']:.2f} a {pad['uMax']:.2f} kPa    ·    Control {pad.get('case', 'geométrico')}    ·    Los valores negativos invalidan el contacto completo.",
        )
    if "pins" in hp:
        text(
            p,
            161,
            f"{len(hp['pins'])} horquillas Ø{hp['diameter']}    ·    Radio al eje {hp['radius']:g}    ·    Plano estimado a {hp['crack']:.1f}    ·    Desarrollo {hp['ld']}    ·    Extremo {hp['end']}    ·    {hp['kg']:.2f} kg",
        )
        text(
            p,
            169,
            f"Dos ramas por barra    ·    Resistencia de acero {hp['capacity'] / 1000:.1f} kN    ·    {hp['peak']:.1%} en {hp['case']}    ·    Sin reducción del cono ni del borde.",
            ORANGE if hp["peak"] > 1 else INK,
        )
    text(
        p,
        179,
        "NEC-SE-AC §7.5 · AISC 360-10 J3 · NEC-SE-HM · ACI 318-14 caps. 13, 17, 22, 23 y 25 como filtros complementarios. Confirmar ediciones.",
        MUTED,
    )
    text(
        p,
        187,
        "Verificar transferencia en cabeza y doblez, nudos, adherencia, sismo, capacidad del terreno y compatibilidad de giros. Apoyos fijos.",
        MUTED,
    )
    if "grid" not in pad:
        return
    g, s = pad["grid"], pad["stm"]
    p = page("Bielas y tirantes    /    " + b["name"])
    text(
        p,
        36,
        f"Zapata {pad['side']:g} × {pad['side']:g} × {pad['thickness']:g} mm · X e Y {g['count']} Ø{g['diameter']} cada {g['pitch']:.1f} · As {g['area']:.0f} mm²/eje · ld {g['ld']} · d {g['lever']:g} · {g['kg']:.1f} kg",
        TEAL,
    )
    text(
        p,
        44,
        f"Caso del diagrama {s['case']}    ·    {s['critical']}    ·    Residuo nodal máximo {s['residual']:.2e} N. La envolvente de cada control puede corresponder a otro caso.",
    )
    for i, (name, value) in enumerate(pad["checks"].items()):
        y = 55 + i * 6.7
        p.text(12, y, name, 9, INK, False, 49)
        p.text(64, y, value["case"], 8, MUTED, False, 48)
        p.text(115, y, f"{value['value']:.1%}", 9, ORANGE if value["value"] > 1 else TEAL, True)
    points = [
        (193 + (x - 0.55 * y) * 72 / pad["side"], 108 - (z + 0.18 * x + 0.34 * y) * 72 / pad["side"])
        for x, y, z in s["nodes"]
    ]
    for i, bar in enumerate(s["bars"]):
        a, d = bar["a"], bar["b"]
        col = ORANGE if bar["force"] < 0 else TEAL
        p.line(*points[a], *points[d], col, 1.1 if a == 0 else 0.65)
        p.text(235, 55 + i * 8, f"{a}–{d}    {bar['force'] / 1000:+.2f} kN", 9, col, True)
    for i, (x, y) in enumerate(points):
        p.box(x - 1, y - 1, 2, 2, INK, INK)
        p.text(x + 1.4, y - 1, str(i), 9, INK, True)
    text(
        p,
        151,
        "Reacciones verticales por cuadrante (1 a 4)    "
        + "    /    ".join(f"{r / 1000:.2f} kN" for r in s["reactions"]),
        TEAL,
    )
    text(
        p,
        161,
        "Modelo vertical equivalente de presión bruta. Nudo superior CCC y cuatro inferiores CTT. Compresión negativa en naranja y tracción positiva en verde.",
    )
    text(
        p,
        169,
        "Las diagonales representan fuerzas equivalentes. La parrilla se dimensiona por proyecciones acumuladas. Comprobar anclaje dentro de las zonas nodales.",
    )
    text(
        p,
        178,
        "Revisar regiones discontinuas, dispersión transversal, punzonamiento con momento, transferencia lateral, torsión y requisitos sísmicos.",
        MUTED,
    )
    text(
        p,
        187,
        "Las dimensiones y el refuerzo son preliminares. Validar el mecanismo resistente tridimensional antes del detalle constructivo.",
        MUTED,
    )


def transfer_sheet(b, page, text):
    a = b["transfer"]
    hp = b["foundation"]["hairpins"]
    tie = a["links"]
    p = page("Doble horquilla y llave ajustada    /    " + b["name"])
    text(
        p,
        36,
        "PROPUESTA CONDICIONADA    ·    La rotura del hormigón sigue pendiente de justificación. Sin autorización de fabricación.",
        ORANGE,
    )
    previous = f"{a['previousPins']:.1%}" if a["previousPins"] is not None else "sin espacio"
    text(
        p,
        45,
        f"Grupo inicial {a['previousCount']} × {a['previousRod']} pulg · T + V {a['previous']:.1%} · Horquillas {previous}. Nuevo grupo sin refuerzo específico {a['unreinforced']:.1%}.",
    )
    p.box(11, 50, 274, 20, SOFT)
    text(
        p,
        58,
        f"{a['case']}    /    Interacción estimada {a['ratio']:.2%}    =    tracción {a['t']:.2%}    +    corte y torsión {a['v']:.2%}",
        TEAL,
    )
    text(
        p,
        66,
        f"Cabeza crítica {a['headForce'] / 1000:.1f} kN · Dos U {2 * hp['capacity'] / 1000:.1f} kN · Acción lateral equivalente {a['lateral'] / 1000:.1f} kN de {a['lateralCapacity'] / 1000:.1f} kN.",
    )
    text(
        p,
        78,
        f"{b['count']} cabezas especiales Ø{a['head']} · {len(hp['pins'])} U Ø{hp['diameter']} · Desarrollo superior {hp['upper']:.0f} / {hp['hook']} mm requeridos · ld inferior {hp['ld']} · penetra {hp['embed']:g} mm.",
    )
    text(
        p,
        86,
        f"{tie['rows']} niveles × {len(tie['spans'])} cercos Ø{tie['diameter']} cada {tie['pitch']:.1f} mm · Lados al eje {' / '.join(map(str, tie['spans']))} mm · Mz máx. {b['key']['torque'] / 1e6:.1f} kN m.",
    )
    text(
        p,
        94,
        f"Peso permanente neto adicional {a['dead'] / 1000:.1f} kN · Placa y llave especiales Fy mínimo 220 MPa y Fu mínimo 400 MPa. Confirmar suministro.",
    )
    text(
        p,
        105,
        f"{a['passing']} de {a['tested']} alternativas dentro del filtro · Envolvente {a['critical']} {a['peak']:.2%} · Mejor opción por cantidad de anclajes",
        TEAL,
    )
    for j, v in enumerate(a["options"]):
        text(
            p,
            114 + 8 * j,
            f"{v['count']} × {v['inches']} pulg    /    hef {v['hef']} mm    /    llave {v['key']} mm    /    {v['kg']:.0f} kg    /    {v['critical']} {v['peak']:.2%}",
            ORANGE if v["peak"] > 1 else INK,
        )
    if "coordination" in a:
        side = b["cage"]["side"]
        kind = f"cajón de {b['key']['box']['wall']} mm" if "box" in b["key"] else "maciza"
        text(
            p,
            129,
            f"Llave {kind} · Placa {b['thickness']:g} mm · Pedestal {side:g} mm · Cercos exteriores alrededor de las horquillas. Verificar la transferencia a los cercos.",
            ORANGE,
        )
        text(
            p,
            139,
            f"Coeficiente de posición {tie['castingFactor']:g} · {tie['sleeve']['count']} cierres · {tie['sleeve']['clearance']:.1f} mm libres · {b['kg']:.1f} kg de detalle local. Confirmar retornos, cierres y confinamiento.",
            TEAL,
        )
    if "optimization" in a:
        opt = a["optimization"]
        s = tie["sleeve"]
        text(
            p,
            143,
            f"{s['count']} manguitos Ø{s['od']} × {s['length']} mm · Separación libre {s['clearance']:.1f} mm · Cierre por rama {ceil(opt['lightest']['closureKN'] * 100) / 100:.2f} a {ceil(opt['chosen']['closureKN'] * 100) / 100:.2f} kN · +{opt['chosen']['kg'] - opt['lightest']['kg']:.1f} kg sobre el mínimo.",
            TEAL,
        )
    text(
        p,
        151,
        "Criterio de estudio · máximo por caso de la suma de usos. Tracción por extracción o doble U. Corte por apoyo o cercos exclusivos de la llave.",
        MUTED,
    )
    text(
        p,
        160,
        "Las barras trabajan a tracción. El ajuste y el macizado deben transmitir V y Mz a la llave antes del contacto lateral de las barras.",
        MUTED,
    )
    text(
        p,
        169,
        "Verificar región D, nudos, cierres mecánicos, fisuración, cabeza, soldadura, holguras y desarrollo en ambas caras. Sin crédito de la jaula exterior.",
        MUTED,
    )
    text(
        p,
        178,
        "NEC-SE-AC §7.5 · AISC 360-10 J · ACI 318-14 caps. 17 y 25 y referencia complementaria ACI 318-19 §17.11. Confirmar edición y requisitos sísmicos.",
        MUTED,
    )
    text(
        p,
        187,
        a.get("stmNote")
        or "El filtro de transferencia es una hipótesis de ingeniería. El especialista debe justificar las rutas resistentes y resolver los avisos locales.",
        ORANGE,
    )


def anchor_sheet(b, page, text):
    st = b["transfer"]["stm"]
    fan, ring, box = st["fan"], st["collar"], st["box"]
    p = page("Anclaje · bielas y tirantes 3D    /    " + b["name"])
    ref = st.get("reference")
    if ref:
        text(
            p,
            36,
            f"Placa {ref['thickness']} a {st['thickness']} mm    /    Acero estimado {ref['kg']:.0f} a {st['kg']:.0f} kg    /    Ahorro {1 - st['kg'] / ref['kg']:.2%}    /    T + V de {ref['ratio']:.2%} a {b['transfer']['ratio']:.2%}",
            TEAL,
        )
    else:
        text(
            p,
            36,
            f"Placa de {st['thickness']} mm    /    Acero estimado {st['kg']:.0f} kg    /    Sin referencia maciza dentro del filtro",
            TEAL,
        )
    text(
        p,
        45,
        f"Placa {b['width']:g} × {b['height']:g} mm · pared y diafragmas de {box['wall']} mm · masa {box['kg']:.1f} kg · presión de media cara {box['pressure']:.2f} MPa · collares Ø{ring['diameter']} mm ({ring['kg']:.1f} kg).",
    )
    text(
        p,
        54,
        f"Anclaje {fan['anchor']}    /    {fan['case']}    /    Tracción {fan['tension'] / 1000:.2f} kN    /    Ángulo mínimo del grupo {st['angle']:.2f}°    /    Residuo máximo del abanico {fan['residual']:.2g} N",
    )
    p.box(12, 60, 81, 90, SOFT)
    # Project the four branches and the full anchorage to the same scale.
    points = [(x - 0.65 * y, 0.25 * x + 0.45 * y - z) for x, y, z in fan["nodes"]]
    x, y = zip(*points)
    scale = min(65 / (max(x) - min(x)), 76 / (max(y) - min(y)))
    q = [(52 + scale * (a - (max(x) + min(x)) / 2), 68 + scale * (b - min(y))) for a, b in points]
    for bar in fan["bars"]:
        p.line(*q[bar["a"]], *q[bar["b"]], ORANGE if bar["force"] < 0 else TEAL, 0.85)
    for i, (a, c) in enumerate(q):
        p.circle(a, c, 1.05, INK, INK)
        p.text(a + 1.6, c + 1, str(i), 8, INK, True)
    p.text(100, 65, "BARRAS    /    kN", 10, TEAL, True)
    for i, bar in enumerate(fan["bars"]):
        name = "Biela" if bar["force"] < 0 else "Tirante"
        p.text(
            100,
            73 + i * 6.5,
            f"{name} {bar['a']}-{bar['b']}    {bar['force'] / 1000:+.2f}",
            9,
            ORANGE if bar["force"] < 0 else TEAL,
        )
    p.text(158, 65, "ENVOLVENTE DEL GRUPO", 10, TEAL, True)
    for i, (k, u) in enumerate(st["checks"].items()):
        p.text(158, 75 + i * 10, k, 9, INK, False, 55)
        p.text(216, 75 + i * 10, f"{u:.2%}", 9, TEAL, True)
        p.text(239, 75 + i * 10, st["governs"][k], 9, MUTED, False, 43)
    text(
        p,
        160,
        "El diagrama corresponde a la mayor tracción. Los máximos de la tabla pueden corresponder a otros anclajes o casos.",
        MUTED,
    )
    text(
        p,
        169,
        "Hipótesis · reparto simétrico entre cuatro ramas, cierres mecánicos, empotramiento en el cajón y contacto ajustado. ACI 318-14 caps. 17, 23 y 25.",
    )
    text(
        p,
        178,
        "Revisar desarrollo, grietas y continuidad hasta la cimentación. Justificar rigidez local, soldadura, acceso, fatiga y respuesta cíclica del cajón.",
    )
    text(
        p,
        187,
        "El equilibrio local no acredita la resistencia de todo el apoyo. Mantener la revisión de cono, borde y transferencia de corte y torsión.",
        ORANGE,
    )


def audit_sheet(b, page, text):
    a = b["transfer"]["audit"]
    p = page("Ruta de cargas    /    " + b["name"])
    text(
        p,
        34,
        f"Pendiente    /    {a['cases']} estados locales, incluidos {a['synthetic']} límites sintéticos NEC-SE-AC 7.5. Sin sumarlos entre apoyos.",
        ORANGE,
    )
    text(
        p,
        41,
        "ACI 318-14 caps. 17, 22, 23 y 25 · AISC 360-10 J2/J4 · Comparación preliminar. D/C mayor que 1 excede el filtro.",
        MUTED,
    )
    for j, row in enumerate([dict(group="Tramo", name="Control", case="Caso o referencia")] + a["rows"]):
        y = 49 + j * 5.3
        if not j or j % 2 == 0:
            p.box(11, y - 4.0, 275, 5.3, TEAL if not j else SOFT)
        color = "ffffff" if not j else ORANGE if row["ratio"] > 1 else INK
        for x, label, w in [
            (13, row["group"], 35),
            (52, row["name"], 94),
            (149, "D/C" if not j else f"{row['ratio']:.3f}", 25),
            (180, row["case"], 104),
        ]:
            p.text(x, y, label, 9, color, not j, w)
    text(
        p,
        126,
        f"Cierre de cercos · demanda {a['legKN']:.1f} kN/rama con reparto uniforme. El ajuste de la llave y el cierre mecánico requieren justificación.",
    )
    text(
        p,
        133,
        f"Área neta del cono {a['netArea'] / 1e6:.3f} m² · Margen superior U {a['margin']:.1f} mm · Reserva pedida {a['reserve']:g} mm · Junta V equivalente {a['jointKN']:.1f} kN · Fricción {a['mu']:g}",
    )
    text(
        p,
        139,
        f"Perno {a['rod']}    /    {a['lowKN']:.1f} a {a['highKN']:.1f} kN · Rango {a['rangeMPa']:.1f} MPa · {a['rangeCase']} · Extremos estáticos, sin historial de ciclos.",
    )
    depth = f"{a['available']:.0f} mm" if a.get("available") else "pendiente"
    text(
        p,
        146,
        f"{a.get('target', 'Cimentación')} · Espesor disponible {depth} · Desarrollo y reserva inferior de 180 mm requieren {a['required']:.0f} mm. Verificar interferencias.",
    )
    opt = a["option"]
    if opt:
        text(
            p,
            153,
            f"Alternativa sin aplicar · 2 chapas laterales de {opt['side']} mm · D/C {opt['ratio']:.3f} · {opt['kgPerM']:.1f} kg/m. Diseñar entrega de fuerzas y recalcular el pórtico.",
            TEAL,
        )
    for i, note in enumerate(a["missing"] + a["evidence"]):
        p.text(12, 159 + 5.0 * i, note, 9, ORANGE if note in a["missing"] else MUTED, False, 272)


def jacket_sheet(b, page, text):

    a = b["transfer"]["audit"]
    j = a["jacket"]
    p = page("Pie reforzado    /    " + b["name"])
    text(
        p,
        35,
        f"Dos chapas de {j['side']:g} × {j['clear']:g} × {j['height']:g} mm    /    {j['kg']:.1f} kg por apoyo    /    Cuatro costuras verticales CJP    /    Sección idealizada",
        TEAL,
    )
    d, w, tw, tf = j["section"]
    scale = min(72 / d, 64 / w)
    d, w, tw, tf, t = [x * scale for x in (d, w, tw, tf, j["side"])]
    p.box(12, 43, 81, 101, SOFT)
    cx, cy = 52.5, 89
    p.box(cx - tw / 2, cy - d / 2, tw, d, INK, INK)
    for s in (-1, 1):
        p.box(cx - w / 2, cy + s * (d - tf) / 2 - tf / 2, w, tf, INK, INK)
        x = cx + s * (w - t) / 2
        p.box(x - t / 2, cy - d / 2 + tf, t, d - 2 * tf, TEAL, TEAL)
        for sign in (-1, 1):
            p.line(x - t / 2, cy + sign * (d / 2 - tf), x + t / 2, cy + sign * (d / 2 - tf), ORANGE, 1.1)
    p.text(18, 137, "Perfil I    /    Chapas    /    Costuras", 10, INK, True)
    p.text(102, 50, "MISMAS ACCIONES DE CÁLCULO", 11, TEAL, True)
    for i, (key, title) in enumerate(
        [
            ("bare", "Pie sin chapas · referencia"),
            ("root", "Pie compuesto a placa"),
            ("seam", "Costura longitudinal"),
        ]
    ):
        row = j[key]
        y = 62 + i * 10
        p.text(102, y, title, 10, INK)
        p.text(180, y, f"D/C  {row['ratio']:.3f}", 10, ORANGE if row["ratio"] > 1 else TEAL, True)
        p.text(219, y, row["case"], 9, MUTED, False, 66)
    p.text(
        102,
        96,
        f"Flujo por costura    /    {j['seam']['ratio'] * j['capacity']:.0f} N/mm de {j['capacity']:.0f} N/mm",
        10,
        INK,
        True,
    )
    p.text(102, 107, "TRANSFERENCIA PENDIENTE", 11, ORANGE, True)
    minimum = a["minimumKN"]
    p.text(
        102,
        118,
        f"Cierre mínimo por interacción    /    {ceil(minimum * 100) / 100:.2f} kN por rama"
        if minimum is not None
        else "Revisar la geometría antes de especificar el cierre.",
        10,
        INK,
    )
    p.text(102, 129, f"Longitud libre de referencia 8d    /    {a['freeLength']:.1f} mm", 10, INK)
    p.text(
        102,
        140,
        f"Rango estático por perno    /    {a['rangeKN']:.2f} kN. Requiere ensayos cíclicos.",
        10,
        INK,
    )
    text(
        p,
        155,
        "Dos tramos elásticos con peso propio. Se conserva la rigidez torsional original y se controla el perfil abierto en la transición.",
        MUTED,
    )
    text(
        p,
        165,
        "Flujo estimado por media chapa con desarrollo longitudinal, VQ/I y torsión de celda cerrada. Acción compuesta supuesta. Validar la entrega de cartelas.",
        MUTED,
    )
    text(
        p,
        175,
        "Comprobar flexión local, restricción de alabeo, pandeo, fatiga, preparación, acceso e inspección CJP. El dibujo no define el bisel ni el procedimiento.",
        ORANGE,
    )
    text(
        p,
        185,
        "NEC-SE-AC 2015 §7.5 · AISC 360-10 J2/J4 · ACI 318-14 caps. 17, 22, 23 y 25. Verificar ediciones y requisitos aplicables al proyecto.",
        MUTED,
    )


def cyclic_sheet(b, page, text):
    t = b["transfer"]
    a = t["audit"]
    c = a["cycles"]
    p = page("Calificación cíclica    /    " + b["name"])
    text(
        p,
        33,
        "VERIFICACIÓN PENDIENTE    /    "
        + (
            "Ensayos de otro detalle"
            if c["stale"]
            else "Datos declarados sujetos a validación independiente"
        ),
        ORANGE,
    )
    text(
        p,
        41,
        f"{b['count']} pernos F1554 Gr.55 Ø{b['diameter']:g} mm · hef {b['hef']} mm · 8d = {a['freeLength']:.1f} mm · Tracción máxima {c['boltPeak']:.2f} kN.",
    )
    text(
        p,
        49,
        f"Rango estático máximo por perno {a['rangeKN']:.2f} kN · {a['rangeMPa']:.1f} MPa. La envolvente NEC 7.5 no representa una serie de ciclos.",
    )
    hardware = t["links"].get("sleeve", {})
    if hardware:
        text(
            p,
            57,
            f"{hardware.get('model', 'Geometría propuesta')} · {hardware['count']} envolventes Ø{hardware['od']} × {hardware['length']} mm · confirmar rosca, montaje, recubrimiento y tolerancias.",
        )
    text(p, 65, "Demanda del proyecto · " + (c["demandSource"] or "Sin historial documentado"), MUTED)
    for index, (key, title) in enumerate((("bolt", "Perno"), ("sleeve", "Manguito"))):
        row = c[key]
        y = 76 + index * 46
        text(p, y, title + "    /    " + row["state"], ORANGE if row["issues"] else TEAL)
        if "report" in row:
            text(
                p,
                y + 7,
                f"{row.get('manufacturer', '')} {row['product']} · Lote {row['lot']} · {row['report']}".strip()[
                    :120
                ],
            )
            text(
                p,
                y + 14,
                f"{row['protocol']} · Ciclos exigidos {row['demandCycles']} / ensayados {row['testedCycles']} · D/C {row['utilization']:.3f} · Deslizamiento {row['slipRatio']:.3f}",
            )
        if row.get("sources"):
            citations = " · ".join(
                f"{r['name']} v{r['version']} p.{','.join(map(str, r['pages']))}" for r in row["sources"]
            )
            text(p, y + 20, "LumoraCloud · " + citations[:115], MUTED)
        for j, note in enumerate(row["issues"][:2]):
            text(p, y + 27 + 6 * j, note, ORANGE)
        if len(row["issues"]) > 2:
            text(p, y + 39, "Más incidencias en la revisión de Blender y LumoraNet.", ORANGE)
    text(
        p,
        170,
        "El ensayo debe cubrir la secuencia, amplitudes, fuerza residual y deslizamiento del proyecto. Verificar la validez de cada certificado.",
    )
    text(
        p,
        178,
        "NEC-SE-AC y NEC-SE-HM · ACI 318-14 caps. 17, 18 y 25 · AISC 360-10 J. Revisar edición, aplicación sísmica y anclaje real.",
        MUTED,
    )
    text(
        p,
        186,
        "Este filtro documental no califica el conjunto. Se mantienen las alertas de rotura y transferencia a cimentación.",
        ORANGE,
    )


def pedestal_sheet(b, page, text):
    s = b["transfer"]["pedestalSTM"]
    p = page("Región D del pedestal    /    " + b["name"])
    text(
        p,
        34,
        f"NEC-SE-AC §7.5 · NEC-SE-HM · AISC 360-10 J · ACI 318-14 caps. 17, 22, 23 y 25 · {s['tested']} alternativas geométricas · {s['passing']} dentro de los controles locales",
        TEAL,
    )
    if s.get("fan"):
        fan = s["fan"]
        text(
            p,
            42,
            f"Abanico 3D · {fan['count']} U interiores Ø14 y {s['count']} U Ø{s['db']} · {s['rings']} cercos inferiores Ø{s['dt']} · {s['cases']} casos · residuo {s['residual']:.2e} N",
            TEAL,
        )
        text(
            p,
            50,
            f"Biela de apertura {fan['strutKN']:.1f} / {fan['capacityKN']:.1f} kN · Cordón superior {fan['chordKN']:.1f} kN · Desvío {fan['deviationKN']:.1f} kN · Caso {s['case']}",
        )
        text(
            p,
            58,
            f"Cota de contacto {fan['contact']:g} mm · Centro de cercos {fan['z']:g} mm · Espesor requerido {s['required']} mm · Disponible {s.get('available') or 0:g} mm",
        )
        for i, row in enumerate(s["rows"]):
            y = 66 + i * 5.3
            p.text(12, y, row["name"], 8, INK, False, 117)
            p.text(131, y, row["case"], 8, MUTED, False, 90)
            p.text(226, y, f"D/C   {row['ratio']:.5f}", 8, ORANGE if row["ratio"] > 1 else TEAL, True)
    elif "rows" in s:
        text(
            p,
            42,
            f"U adicionales {s['count']} Ø{s['db']} · desarrollo {s['ld']} mm · {s['rings']} cercos Ø{s['dt']} cada {s['pitch']} mm por zona · aumento {s['kg']:.1f} kg · {s['cases']} casos locales",
        )
        text(
            p,
            50,
            f"Longitudinales ld {s['vertical']} mm · horquillas ld {s['pin']} mm · espesor mínimo {s['required']} mm · seleccionado {s['available'] or 0:g} mm · {s.get('foundation', 'Sin solución')}",
        )
        text(
            p,
            58,
            f"Bielas {s['angle']:.1f} grados · ancho neto {s['width']:.0f} × {s['thickness']:.0f} mm · banda nodal {s['band']} mm · residuo equivalente {s['residual']:.2e} N · diagrama {s['case']}",
        )
        for i, row in enumerate(s["rows"]):
            y = 69 + i * 7
            p.text(12, y, row["name"], 9, INK, False, 117)
            p.text(131, y, row["case"], 9, MUTED, False, 90)
            p.text(226, y, f"D/C   {row['ratio']:.5f}", 9, ORANGE if row["ratio"] > 1 else TEAL, True)
    text(
        p,
        165,
        " · ".join(s["issues"])
        or "Transferencia preliminar. Mantener la revisión de rotura de cono y borde, adherencia, fisuración, compatibilidad y calificación cíclica.",
        ORANGE,
    )
    text(
        p,
        174,
        "Modelo de resultantes en cuatro caras entre llave y cimentación. Los extremos independientes de capacidad solo se aplican localmente.",
        MUTED,
    )
    text(
        p,
        183,
        "Revisar nudos, interceptación de las fisuras, anclajes, cierres, congestión y compatibilidad con mallas y pilotes antes de construir.",
        MUTED,
    )


def breakout_sheet(b, page, text):
    from .metal_breakout import return_space

    s = b["transfer"]["breakout"]
    leg = s["leg"]
    p = page("Rotura y anclaje efectivo    /    " + b["name"])
    text(
        p,
        35,
        f"{s['cases']} casos · {leg['legs']} ramas de U · {leg['missed']} casos con cruce insuficiente · unidades mm",
        TEAL,
    )
    if leg["low"] is not None:
        text(
            p,
            44,
            f"Profundidad de intersección {leg['low']:.1f} a {leg['high']:.1f} · superior disponible / requerido {leg['upper']:.1f} / {leg['hook']:g} · inferior {leg['lower']:.1f} / {leg['ld']:g}",
        )
    else:
        text(p, 44, "Sin tracción en las cabezas para los casos estudiados.")
    raw = [row for row in b["transfer"]["audit"]["rows"] if row["group"] == "Hormigón"]
    for i, row in enumerate(raw + s["rows"]):
        y = 54 + 7 * i
        p.text(12, y, row["name"], 9, INK, False, 120)
        p.text(137, y, row["case"], 9, MUTED, False, 85)
        p.text(228, y, f"D/C  {row['ratio']:.5f}", 9, ORANGE if row["ratio"] > 1 else TEAL, True)
    text(
        p,
        121,
        f"Cuña de llave · retorno requerido {s['hook']} · tramo recto requerido {s['ld']} · proyección en dirección del cortante",
        TEAL,
    )
    for i, r in enumerate(s["rings"]):
        text(
            p,
            130 + 7 * i,
            f"Cerco {r['span']:g} · proyección {r['projection']:.3f} · retorno {r['front']:.1f} · tramo posterior {r['back']:.1f} · "
            + ("geometría en rango" if r["developed"] else "sin crédito de anclaje"),
            INK if r["developed"] else ORANGE,
        )
    for i, issue in enumerate(s["issues"][:4]):
        text(p, 153 + i * 7, issue, ORANGE)
    if s.get("faceOnly") is not None:
        text(
            p,
            146,
            f"Referencia sin redistribución · solo cercos frente a la llave · T + V = {s['faceOnly']:.4f}. Verificar desvío antes de acreditar el resto.",
            ORANGE,
        )
    bound = return_space(b)
    if bound:
        text(
            p,
            178,
            f"Un cerco con paso y doblez actuales · ancho mínimo {bound['required']} mm · límite por horquillas y manguito {bound['available']} mm. Replantear la jaula.",
            ORANGE,
        )
    text(
        p,
        184,
        "Hipótesis geométrica de fisuración. Validar el modo de rotura, dobleces y cierres. El límite ideal no acredita resistencia disponible.",
        MUTED,
    )
