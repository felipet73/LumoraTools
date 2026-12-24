"""PEAC output. All actions are factored, forces in kN, lengths in mm."""

from .sheet_pdf import TEAL, ORANGE


def status(part):
    if "error" in part:
        return part["error"]
    return f"{part['critical']} · {part['peak']:.1%}" + (" · FUERA" if part["peak"] > 1 else "")


def sheets(cp, o, page, text, table):
    p = page("PEAC    /    Diseño por capacidad")
    text(
        p,
        38,
        f"{cp['cases']} mecanismos resueltos    ·    {len(cp['failed'])} sin resolver    ·    K de cartela {o['gussetK']:g}    ·    Espesor máximo {o['gussetMax']:g} mm",
        ORANGE if cp["failed"] else TEAL,
    )
    for i, line in enumerate(
        [
            "CP5 y CP7 sustituyen E en las combinaciones 5 y 7. X e Y indican el eje y el signo del desplazamiento del piso.",
            "C = compresión esperada, menor de Ry Fy Ag y 1,14 Fcre Ag. P = pospandeo al 30 % de C. Tracción esperada Ry Fy Ag.",
            "Se aplican fuerzas de extremo sin rigidez de diagonales. Se mantiene el peso de tubos. Añadir peso de placas y accesorios en las cargas.",
            "Se incluyen mecanismos en ambos sentidos, 100/30 y 100/100 como envolvente adicional. La deformada CP es auxiliar y no mide deriva sísmica.",
            "Los esfuerzos CP entran en las verificaciones de perfiles, nudos y bases. El prediseño de la unión toma también 1,1 Ry Pn y 1,1 C en compresión.",
            "Dos cartelas por extremo, soldadas a la columna. Ancho efectivo D sin aumento por difusión. Revisar Whitmore, inestabilidad y transferencia local.",
            "Tubo íntegro y tapa con penetración completa. Revisar soldaduras críticas, metal base, flexión local, sección efectiva, desgarro y bloque de corte.",
            "El cruce une cuatro tramos mediante dos placas. Calificar la unión dentro del cuarto central protegido y justificar su comportamiento cíclico.",
            "Para las bases se conservan las reacciones reales y se añaden 64 extremos de una envolvente de componentes con signos independientes.",
            "Los extremos NEC 7.5 son límites conservadores. No representan un único estado de carga. Verificar hormigón, refuerzo, anclajes y cimentación.",
            "Referencias de cálculo · NEC-SE-AC 6.2, 7.5 y 8.2, AISC 341-10 F2 y 360-10 E, H y J, NIST GCR 13-917-24 §4.4.",
        ]
    ):
        text(p, 52 + 12 * i, line)
    if cp["failed"]:
        table(
            "PEAC incompleto    /    No usar para dimensionar",
            [(13, "CASO SIN RESOLVER")],
            [[label] for label in cp["failed"]],
            "Revisar la estabilidad del pórtico sin diagonales antes de aceptar cualquier resultado.",
        )
    table(
        "PEAC    /    Mecanismos y transferencia",
        [
            (13, "VANO"),
            (68, "EJE"),
            (82, "Z m"),
            (100, "C esp."),
            (128, "0,30 C"),
            (154, "Tu"),
            (180, "Cu"),
            (206, "Mu"),
            (235, "FUERA"),
        ],
        [
            [
                g["name"],
                g["axis"],
                f"{g['level'] / 1000:g}",
                *[f"{g[key] / 1000:.1f}" for key in ("buckling", "post", "T", "C")],
                f"{g['M'] / 1e6:.2f}",
                g["failed"],
            ]
            for g in cp["bays"]
        ],
        "Fuerzas de mecanismo y demandas independientes de unión en kN y kN m. FUERA cuenta detalles sin solución o con utilización superior al 100 %.",
    )
    for g in cp["bays"]:
        p = page("PEAC    /    " + g["axis"] + "    /    " + g["name"])
        text(
            p,
            38,
            f"Dos placas a {g['pitch']:.1f} mm entre ejes    ·    Ancho efectivo {g['width']:.1f} mm    ·    Tapa cuadrada {g['side']} mm    ·    Apotema del cruce {g['hub']} mm",
            TEAL,
        )
        for i, (label, part) in enumerate(
            [("Tapa", g["cap"]), ("Cruce", g["cross"]), *((f"Nudo {e['node'] + 1}", e) for e in g["ends"])]
        ):
            y = 51 + 23 * i
            info = ""
            if "error" not in part:
                info = f"    t {part['t']} mm"
                if i >= 2:
                    info += f"    {part['support']} · {part['column']}    Filete {part['leg']} mm    Alto {part['depth']} mm    Longitud libre {part['arm']:.1f} mm"
                elif i == 1:
                    info += f"    von Mises {part['vm']:.1f} MPa    Cortante {part['tau']:.1f} MPa"
            text(p, y, label + info, TEAL)
            text(p, y + 8, status(part), ORANGE if "error" in part or part["peak"] > 1 else TEAL)
    table(
        "PEAC    /    Columnas",
        [
            (13, "PERFIL"),
            (60, "Cu"),
            (83, "phi Pc"),
            (106, "Tu"),
            (130, "phi Pt"),
            (153, "H1"),
            (173, "CASO H1"),
            (223, "CONTROL"),
        ],
        [
            [
                c["name"],
                *[f"{c[k] / 1000:.1f}" for k in ("compression", "pc", "tension", "pt")],
                f"{c['h1']:.1%}",
                c["case"],
                f"{c['peak']:.1%} · " + c["critical"],
            ]
            for c in cp["columns"]
        ],
        "Axiles en kN con K = 1. H1 conserva axil y flexiones simultáneas con las longitudes de proyecto. Revisar también tabla 4 y las verificaciones de perfiles.",
    )
    table(
        "Apoyos    /    Envolventes NEC 7.5",
        [
            (13, "COLUMNA"),
            (64, "NUDO"),
            (85, "COMP."),
            (113, "LEVANT."),
            (141, "Vx"),
            (169, "Vy"),
            (197, "Mx"),
            (226, "My"),
            (255, "Mz"),
        ],
        [
            [
                a["name"],
                a["node"] + 1,
                *[f"{a[k] / 1000:.1f}" for k in ("down", "up", "vx", "vy")],
                *[f"{a[k] / 1e6:.1f}" for k in ("mx", "my", "mz")],
            ]
            for a in cp["supports"]
        ],
        "kN y kN m. Suma de cotas por componente de la columna y de las diagonales al pie, sin duplicar reacciones ni compensar máximos de distintos signos.",
    )
    table(
        "NEC 7.5    /    Aporte de la columna al apoyo",
        [
            (13, "COLUMNA"),
            (80, "NUDO"),
            (109, "Vx mín."),
            (151, "Vy mín."),
            (197, "Mx mín."),
            (242, "My mín."),
        ],
        [
            [
                a["name"],
                a["node"] + 1,
                *[f"{v / 1000:.1f}" for v in a["columnShear"]],
                *[f"{v / 1e6:.1f}" for v in a["columnMoment"]],
            ]
            for a in cp["supports"]
        ],
        "Menor de la demanda calculada y 2 Ry Fy Z/H o 1,1 Ry Fy Z según eje. Se conserva la demanda íntegra en la envolvente de apoyo. kN y kN m.",
    )
