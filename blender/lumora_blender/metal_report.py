"""Portable calculation sheets for the independent planar steel study."""

from .sheet_pdf import Page, pdf, INK, MUTED, LIGHT, TEAL, ORANGE, WHITE
from .frame_geometry import identity
from .frame_exchange import encode
from .metal_member import GRADES


def label(dims):
    return "I " + " × ".join(f"{v:g}" for v in dims)


def summary(report):
    c = report["connection"]
    return dict(
        revision=identity("metal/1", encode(report)),
        basis=report["basis"],
        seismic=report["system"]["seismic"],
        kg=report["kg"],
        outside=report["outside"],
        peak=report["peak"],
        host=report["host"],
        station=report["options"]["station"],
        grade=report["options"]["grade"],
        connection=dict(**c["pattern"], peak=c["peak"], critical=c["critical"]),
        members=[
            dict(
                name=m["name"],
                section=label(m["section"]),
                peak=m["peak"],
                critical=m["critical"],
                kg=m["kg"],
                seam=m["cap"]["seam"],
            )
            for m in report["members"]
        ],
    )


def document(r):
    sheets = []
    node_ids = {tuple(node): i + 1 for i, node in enumerate(r["system"]["nodes"])}
    o = r["options"]
    s = summary(r)

    def add(title):
        pg = Page(297, 210)
        sheets.append(pg)
        pg.box(0, 0, 297, 26, INK, INK)
        pg.text(12, 10, "LUMORA    /    ESTRUCTURAS DE ACERO", 9, "84ded4", True)
        pg.text(12, 20, title, 17, WHITE, True, 231)
        pg.text(254, 19, f"AC   /   {len(sheets):02d}", 12, WHITE, True)
        pg.line(12, 195, 285, 195, LIGHT)
        pg.text(12, 202, s["basis"] + "    /    " + s["revision"][:12], 9, MUTED)
        pg.text(190, 202, "Revisión profesional pendiente. Sin validez constructiva.", 9, ORANGE, True, 95)
        return pg

    def table(pg, y, xs, head, rows):
        pg.box(xs[0] - 2, y - 6, 287 - xs[0], 9, TEAL, TEAL)
        for i, row in enumerate([head, *rows]):
            for j, txt in enumerate(row):
                x = xs[j]
                pg.text(
                    x,
                    y + 6.45 * i,
                    str(txt),
                    9,
                    WHITE if not i else INK,
                    not i or not j,
                    (xs + [287])[j + 1] - x - 3,
                )
            if i:
                pg.line(xs[0] - 2, y + 6.45 * i + 2, 285, y + 6.45 * i + 2, LIGHT, 0.12)

    def checks(pg, r):
        table(
            pg,
            83,
            [14, 140, 226, 258],
            ["ESTADO LÍMITE / CRITERIO", "CASO", "USO", "RESULTADO"],
            [
                [k, r["cases"][k], f"{v:.2%}", "FUERA" if v > 1 else "Dentro"]
                for k, v in r["checks"].items()
            ],
        )

    pg = add("Modelo plano   /   Datos de cálculo")
    pg.text(
        12,
        38,
        f"{o['grade']}   ·   {len(r['members'])} perfiles   ·   {r['kg']:.2f} kg sin uniones   ·   Iteraciones {r['iterations']}   ·   {r['outside']} piezas o uniones fuera de rango",
        12,
        TEAL,
        True,
    )
    pg.text(
        12,
        48,
        "Carga uniforme adicional en todas las vigas (kN/m)    "
        + "    ".join(
            f"{lab} {o[k]:g}"
            for lab, k in zip(["D", "L", "Lr", "S", "R"], ["dead", "live", "roof", "hail", "rain"])
        )
        + "    + peso propio de perfiles",
        10,
        INK,
    )
    eq = s["seismic"]
    lateral = eq["base"] if eq else o["quake"]
    pg.text(
        12,
        56,
        f"Resultantes horizontales (kN)   W {o['wind']:g}    E {lateral:.2f}   ·   Kx {o['kx']:g}    Ky {o['ky']:g}    Lb {str(o['lb']) + ' m' if o['lb'] else 'tramo completo'}   ·   flecha D+L limitada a L/{o['deflection']}",
        10,
        INK,
    )
    pg.text(
        12,
        64,
        f"E 200 000 MPa  ·  G 77 200 MPa  ·  Cb 1  ·  7 850 kg/m³  ·  Axil positivo en compresión  ·  Uso máximo de resistencia o servicio {s['peak']:.1%}",
        10,
        INK,
    )
    pg.text(
        12,
        73,
        "E estático según masa y altura por piso. W proporcional a la altura."
        if eq
        else "Acciones laterales de proyecto proporcionales a la altura, entre nudos de vigas de cada nivel.",
        9,
        MUTED,
    )
    pg.text(12, 86, "HIPÓTESIS Y VERIFICACIONES PENDIENTES", 11, ORANGE, True)
    for i, line in enumerate(r["limits"]):
        pg.text(12, 96 + 9 * i, line, 10, INK, False, 271)
    pg.text(
        12,
        177,
        "Las secciones se expresan como canto × ancho de ala × espesor del alma × espesor del ala en mm.",
        10,
        TEAL,
        True,
    )
    pg.text(
        12,
        186,
        "Control de conexión en el corte indicado. No se han dimensionado el resto de uniones, los apoyos ni las cimentaciones.",
        10,
        ORANGE,
    )
    pg = add("Acciones aplicadas   /   Equilibrio global")
    fy, fu = GRADES[o["grade"]]
    pg.text(
        12,
        38,
        f"Perfiles y placas    Fy {fy:g} MPa    Fu {fu:g} MPa    ·    A325M    Fnt 620 MPa    Fnv 372 MPa    ·    E70    FEXX 490 MPa",
        10,
        TEAL,
        True,
    )
    pg.text(
        12,
        46,
        "Casos 1 a 7 según NEC-SE-CG §3.4. Carga viva completa. Se adopta el máximo de Lr, S y R donde son alternativos.",
        10,
        INK,
    )
    pg.text(
        12,
        54,
        "Fuerzas en kN. Las reacciones son las sumas sobre los apoyos. Las traslaciones corresponden a los nudos del plano.",
        10,
        INK,
    )
    rows = []
    for result in r["system"]["cases"]:
        reactions = result["reactions"]
        rx, rz = (
            (reactions[0], sum(reactions[1:]))
            if len(r["members"]) == 1
            else (sum(reactions[::3]), sum(reactions[1::3]))
        )
        dx = max(abs(u) for u in result["motion"][::3])
        rows.append(
            [
                result["case"],
                f"{result['lateral']:.3f}",
                f"{result['gravity']:.3f}",
                f"{rx / 1000:.3f}",
                f"{rz / 1000:.3f}",
                f"{dx:.3f}",
                result["iterations"],
            ]
        )
    table(
        pg,
        68,
        [14, 44, 83, 124, 165, 207, 249],
        ["CASO", "X", "PESO (–Z)", "Rx", "Rz", "|Ux| máx. mm", "ITER."],
        rows,
    )
    pg.text(
        12,
        178,
        "El caso D+L evalúa flechas. Si se estima el sismo, el caso E aislado evalúa la deriva amplificada 0,75 R con límite del 2 %.",
        10,
        MUTED,
    )
    pg.text(
        12,
        187,
        "Las combinaciones 3W, 4 y 6 invierten el viento. Las combinaciones 5 y 7 invierten el sismo. W y E se verifican por separado.",
        10,
        MUTED,
    )
    if eq:
        site = o["site"]
        for k in range(0, len(eq["rows"]), 16):
            pg = add("Sismo estático equivalente    /    NEC-SE-DS")
            pg.text(
                12,
                39,
                f"Suelo {site['soil']}    Zona {site['zone'] + 1}    I {site['importance']:g}    R {eq['R']:g}    T {eq['period']:.3f} s    Sa {eq['Sa']:.3f} g    W {eq['weight']:.2f} kN    V {eq['base']:.2f} kN",
                11,
                TEAL,
                True,
            )
            pg.text(
                12,
                49,
                "Pórtico plano regular sin arriostramiento. Se asigna media columna a cada nudo y se excluyen las masas de los apoyos fijos.",
                10,
                INK,
            )
            table(
                pg,
                64,
                [14, 80, 154, 216],
                ["NIVEL (m)", "PESO (kN)", "FUERZA (kN)", "CORTE (kN)"],
                [
                    [f"{v[key]:.3f}" for key in ("height", "weight", "force", "shear")]
                    for v in eq["rows"][k : k + 16]
                ],
            )
    for start in range(0, len(r["members"]), 18):
        pg = add("Perfiles armados    /    Inventario")
        table(
            pg,
            42,
            [14, 78, 141, 164, 187, 210, 234, 260],
            ["PIEZA", "SECCIÓN (mm)", "L (m)", "kg", "FILETE", "USO", "NODOS", "TIPO"],
            [
                [
                    v["name"],
                    label(v["section"]),
                    f"{v['L'] / 1000:.3f}",
                    f"{v['kg']:.1f}",
                    f"{v['cap']['seam']:g} mm",
                    f"{v['peak']:.1%}",
                    f"{node_ids[tuple(v['a'])]} – {node_ids[tuple(v['b'])]}",
                    "Viga" if v["kind"] == "BEAM" else "Columna",
                ]
                for v in r["members"][start : start + 18]
            ],
        )
    for m in r["members"]:
        pg = add(m["name"] + "    /    " + label(m["section"]))
        c = m["cap"]
        pg.text(
            12,
            37,
            f"A {c['A']:.0f} mm²    Ix {c['Ix']:.3e} mm4    Iy {c['Iy']:.3e} mm4    KL/r {c['slender']:.1f}    Lp {c['Lp']:.0f}    Lr {c['Lr']:.0f}    Lb {c['Lb']:.0f} mm",
            10,
            INK,
        )
        pg.text(
            12,
            46,
            f"Resistencias LRFD    Pc {c['phiPc'] / 1000:.1f} kN    Pt {c['phiPt'] / 1000:.1f} kN    Mx {c['phiM'] / 1e6:.2f} kN m    V {c['phiV'] / 1000:.1f} kN    V soldadura {c['phiVseam'] / 1000:.1f} kN",
            10,
            TEAL,
            True,
        )
        pg.text(
            12,
            55,
            f"Máximos absolutos independientes para consulta    N {max(abs(v[2]) for v in m['actions']) / 1000:.1f} kN    M {max(abs(v[3]) for v in m['actions']) / 1e6:.2f} kN m    V {max(abs(v[4]) for v in m['actions']) / 1000:.1f} kN",
            10,
            INK,
        )
        pg.text(
            12,
            64,
            f"Eje {m['a']} a {m['b']} mm    ·    D+L desplazamiento transversal relativo {m['deflection']:.2f} mm    ·    Doble filete alma–ala {c['seam']:g} mm",
            10,
            INK,
        )
        checks(pg, m)
        pg.text(
            12,
            186,
            "H1 utiliza acciones simultáneas de la misma sección y combinación. Si falla B4, la resistencia para sección compacta queda fuera de alcance.",
            9,
            ORANGE,
        )
    c = r["connection"]
    p = c["pattern"]
    pg = add("Empalme de extremo   /   " + s["host"])
    pg.text(
        12,
        37,
        f"x/L {o['station']:.3f}    ·    2 placas {p['height']:g} × {p['width']:g} × {p['thickness']:g} mm    ·    {c['kg']:.2f} kg de placas    ·    {2 * p['rows']} M{p['diameter']}    ·    agujeros Ø{p['hole']}    ·    filete {p['weld']:g} mm",
        11,
        TEAL,
        True,
    )
    pg.text(
        12,
        46,
        "Centros desde el centro de placa (mm)    y  "
        + " / ".join(f"{y:g}" for y in p["ys"])
        + "     z  "
        + " / ".join(f"{z:.1f}" for z in p["zs"]),
        10,
        INK,
    )
    pg.text(
        12,
        55,
        f"Palanca supuesta × {o['prying']:g}. Tracción asignada a los dos pernos de la fila exterior. Corte uniforme en todo el grupo.",
        10,
        INK,
    )
    pg.text(
        12,
        64,
        "La franja en voladizo de la placa es una aproximación. Revisar mecanismo de falla y rigidez del empalme en ambos sentidos.",
        10,
        ORANGE,
    )
    pg.text(
        12,
        72,
        f"A325M · Pretensión mínima {c['capacities']['pretension'] / 1000:.0f} kN por perno. Deslizamiento adicional con clase A, coeficiente 0,30, Du 1,13 y tracción máxima.",
        9,
        INK,
    )
    checks(pg, c)
    pg = add("Empalme   /   Esfuerzos simultáneos y resistencia por perno")
    table(
        pg,
        41,
        [14, 47, 84, 121, 158, 195, 236],
        ["CASO", "N (kN)", "M (kN m)", "V (kN)", "Tu (kN)", "Vu (kN)", "Tr disponible (kN)"],
        [
            [
                a["case"],
                *(
                    f"{a[k] / (1e6 if k == 'M' else 1000):.2f}"
                    for k in ("N", "M", "V", "tension", "shear", "phiT")
                ),
            ]
            for a in c["actions"]
        ],
    )
    a = c["capacities"]
    pg.text(
        12,
        160,
        f"Por perno   ·   Corte {a['boltShear'] / 1000:.2f} kN    ·    Aplastamiento / desgarro {a['bearing'] / 1000:.2f} kN    ·    Flexión de franja {a['bending'] / 1000:.2f} kN",
        10,
        TEAL,
        True,
    )
    pg.text(
        12,
        170,
        f"Placa   ·   Bloque {a['block'] / 1000:.1f} kN   ·   Fluencia {a['gross'] / 1000:.1f} kN   ·   Rotura neta {a['net'] / 1000:.1f} kN",
        10,
        INK,
    )
    pg.text(
        12,
        180,
        f"Soldadura   ·   Alma {a['webWeld'] / 1000:.1f} kN    ·    Por ala {a['flangeWeld'] / 1000:.1f} kN",
        10,
        INK,
    )
    return pdf(sheets)
