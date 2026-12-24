"""Portable, printable structural review. Standalone HTML, no executable content."""

from html import escape

from .structural_concrete import KINDS

STYLE = """
:root{font:15px/1.5 system-ui,sans-serif;background:#eef2f4;color:#163048}
*{box-sizing:border-box}body{margin:0 auto;padding:24px 12px 64px;max-width:1010px}
header,article{border-radius:16px;padding:clamp(14px,3vw,28px);margin-bottom:16px}
header{background:#112f43;color:white}article,details{background:white;border:1px solid #dce4e7}
h1,h2,h3,p{margin:0 0 10px}h1{font-size:clamp(24px,4vw,36px);letter-spacing:-.035em}
header b{letter-spacing:.14em;color:#82e2cc;font-size:12px}header p{color:#d7e4eb}
a{color:inherit;display:inline-block;padding:6px 12px;border:1px solid #577282;border-radius:20px;text-decoration:none;margin:3px}
a:hover,a:focus{background:#25516a}section{overflow:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:14px}
td,th{text-align:right;padding:8px 12px;border-bottom:1px solid #dce4e7}
th{background:#edf4f5;color:#244c60}td:first-child,th:first-child{text-align:left}
summary{cursor:pointer;font-weight:650;color:#036463}details{border-radius:10px;padding:12px;margin-top:12px}
aside{margin:10px 0;background:#fff4d9;color:#774814;border-left:4px solid #c88324;padding:9px 14px}
div{background:#eaf6f5;padding:12px;border-radius:9px;margin:10px 0}
span{display:inline-block;width:85px;height:8px;background:#e2eaee;margin-right:10px;border-radius:8px}
i{display:block;background:#087d77;border-radius:8px;height:100%}
h3{margin-top:18px}h2,summary{overflow-wrap:anywhere}small{font-size:13px;color:#4c6375}
@media print{body{padding:0;font-size:12px;line-height:1.35;background:white}nav{display:none}
header,article{margin:0;padding:10px}article[id^="m"]{break-before:page}
h1{font-size:24px}h2{font-size:19px}h3{margin:8px 0}small{font-size:11px}
aside,details,div{padding:6px 9px;margin:6px 0}header{background:white;color:black}header b,header p{color:inherit}
section{overflow:visible}td,th{font-size:10px;padding:4px}h2,h3{break-after:avoid}tr,aside,div{break-inside:avoid}}
"""


def fmt(v, n=2):
    return "—" if v is None else f"{v:.{n}f}".replace(".", ",")


def table(head, rows):
    return (
        "<section><table><thead><tr>"
        + "".join(f"<th>{x}</th>" for x in head)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
        + "</tbody></table></section>"
    )


def warnings(items):
    return "".join(f"<aside>{escape(item)}</aside>" for item in items)


def building(record):
    data = record["output"]
    site = record["input"]["site"]
    out = [
        '<article id="building"><h2>Demanda sísmica por piso</h2>',
        f"<p>W {fmt(data['weight'])} kN · Suelo {escape(site['soil'])} · I {fmt(site['importance'])} · φP {fmt(site['plan'])} · φE {fmt(site['elevation'])}</p>",
    ]
    for axis, d in data["directions"].items():
        sp = d["spectrum"]
        rows = d["rows"]
        m = d.get("modal")
        out.append(
            f"<h3>Eje {axis.upper()} · V estático {fmt(d['base'])} kN · R {fmt(site['r' + axis])}</h3>"
        )
        out.append(
            f"<p>T {fmt(d['period'], 3)} s · Sa {fmt(d['usedSa'], 4)} g · Z {fmt(sp['Z'])} · Fa {fmt(sp['Fa'])} · Fd {fmt(sp['Fd'])} · Fs {fmt(sp['Fs'])} · M basal {fmt(d['overturning'])} kN·m</p>"
        )

        def drift(r):
            return fmt(100 * r, 3) + " %" if r is not None else "—"

        out.append(
            table(
                ["Piso", "Cota m", "F kN", "V estático kN", "Deriva", "V modal kN", "Deriva modal"],
                [
                    [
                        str(i + 1),
                        fmt(r["height"]),
                        fmt(r["force"]),
                        f'<span><i style="width:{100 * r["shear"] / d["base"]:.2f}%"></i></span>'
                        + fmt(r["shear"]),
                        drift(r.get("drift")),
                        fmt(m["shears"][i]) if m else "—",
                        drift(m["drifts"][i]) if m else "—",
                    ]
                    for i, r in reversed(list(enumerate(rows)))
                ],
            )
        )
        if m:
            out.append(
                f"<details><summary>Modal CQC · {len(rows)} modos · V {fmt(m['base'])} kN · masa {fmt(100 * m['participation'], 1)} %</summary>"
            )
            out.append(
                f"<p>V elástico {fmt(m['elasticBase'])} kN · mínimo {fmt(100 * m['minimumRatio'], 0)} % del estático · ajuste ×{fmt(m['adjustment'], 3)}</p>"
            )
            out.append(
                table(
                    ["Modo", "T s", "Sa g", "Masa %"],
                    [
                        [str(i + 1), fmt(row["period"], 4), fmt(row["Sa"], 4), fmt(100 * row["massRatio"], 3)]
                        for i, row in enumerate(m["modes"])
                    ],
                )
            )
            out.append("</details>")
    return (
        "".join(out) + warnings(data["warnings"]) + "<small>" + escape(data["scope"]) + "</small></article>"
    )


def section(kind, r):
    b, h, l = r["dimensions"]
    dims = [b, h, l] if kind != "IfcFooting" else [b, l, h]
    label = {
        "IfcBeam": "b × h × longitud",
        "IfcColumn": "b × h × altura",
        "IfcFooting": "X × Y × espesor",
        "IfcSlab": "ancho × espesor × longitud",
    }[kind]
    title = label + " · " + " × ".join(fmt(x * 1000, 1) for x in dims) + " mm"
    lines = [f"<div><strong>{title}</strong><br>"]
    for k, unit in (("Pu", "kN"), ("Mu", "kN·m"), ("Vu", "kN")):
        if r[k]:
            lines.append(f"{k} {fmt(r[k])} {unit} · Comb. {escape(r[k + 'Case'])}<br>")
    if "span" in r:
        lines.append(f"Luz {fmt(r['span'])} m · d {fmt(r['d'], 1)} mm<br>")
    for k, label in (("bottom", "Inferior"), ("top", "Superior")):
        if k in r:
            st = r[k]
            suffix = "/m" if kind == "IfcSlab" else ""
            lines.append(
                f"{label} · {escape(st['layout'])} · As {fmt(st['provided'])} mm²{suffix} · φMn {fmt(st['phiMn'])} kN·m{suffix}<br>"
            )
    if "ties" in r:
        lines.append(
            f"Estribos por corte cada {r['ties']['spacing']} mm · φVs {fmt(r['ties']['phiVs'])} kN<br>"
        )
    if "bars" in r:
        lines.append(
            f"{r['bars']} barras · As {fmt(r['provided'])} mm² · ρ {fmt(100 * r['ratio'])} % · φPn máx. {fmt(r['phiPn'])} kN · esbeltez {fmt(r['slenderness'])}<br>"
        )
    if "service" in r:
        lines.append(f"Servicio bruto {fmt(r['service'])} kPa · última neta {fmt(r['ultimateNet'])} kPa<br>")
        if "punch" in r:
            lines.append(f"Punzonamiento {fmt(r['punch'])} kN · resistencia {fmt(r['phiPunch'])} kN<br>")
        for a in ("x", "y"):
            x = r[a]
            lines.append(
                f"{a.upper()} · Mu {fmt(x['Mu'])} kN·m/m · Vu {fmt(x['Vu'])} kN/m · {escape(x['steel']['layout']) if x['steel'] else 'Revisar'}<br>"
            )
    return "".join(lines) + "</div>"


def member(item, i):
    o = item["output"]
    kind = o["kind"]
    p = o["parameters"]
    r = o["current"]
    unit = "kN/m" if kind in ("IfcBeam", "IfcSlab") else "kN"
    out = [
        f'<article id="m{i}"><h2>{escape(item["name"])} · {KINDS[kind]}</h2>',
        f"<p>f’c {fmt(p['fc'])} MPa · fy 420 MPa · Ø {fmt(p['bar'], 1)} mm · recubrimiento {fmt(p['cover'], 1)} mm</p>",
    ]
    if kind == "IfcFooting":
        out.append(f"<p>q admisible bruta {fmt(p['allowable'])} kPa</p>")
    if "usage" in o:
        out.append("<p>Uso · " + escape(o["usage"]["name"]) + "</p>")
    out.append(
        "<p>Cargas en " + unit + " · " + " · ".join(k + " " + fmt(v) for k, v in r["loads"].items()) + "</p>"
    )
    out.append(section(kind, r))
    out.append(warnings(r["issues"] + o["warnings"]))
    out.append("<small>" + escape(o["scope"]) + "</small>")
    if o["proposal"]:
        out.append(
            "<details><summary>Alternativa preliminar · sin modificar geometría</summary>"
            + section(kind, o["proposal"])
            + "</details>"
        )
    out.append("<details><summary>Combinaciones · sección actual</summary>")
    out.append(
        table(
            ["Caso", "Gravedad " + unit, "Pu kN", "Mu kN·m", "Vu kN", "φMn(Pu) kN·m"],
            [
                [
                    escape(row["case"]),
                    fmt(row["gravity"]),
                    fmt(row["Pu"]),
                    fmt(row["Mu"]),
                    fmt(row["Vu"]),
                    fmt(row.get("phiMn")),
                ]
                for row in r["cases"]
            ],
        )
    )
    out.append(
        "<small>Los signos indican el sentido de W o E. En la zapata, los esfuerzos locales se obtienen de la presión neta. En losas se considera una franja de 1 m.</small></details></article>"
    )
    return "".join(out)


def render(data):
    members = data["members"]
    nav = '<a href="#building">Edificio</a>' if data["building"] else ""
    nav += "".join(f'<a href="#m{i}">{escape(item["name"])}</a>' for i, item in enumerate(members))
    return (
        '<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Lumora · Memoria estructural</title><style>"
        + STYLE
        + "</style><body><header><b>LUMORA / BLENDER</b>"
        "<h1>Memoria estructural</h1><p>"
        + escape(data["basis"])
        + "</p><p>"
        + escape(data["scope"])
        + ". No usar para construcción. Consulta el JSON para verificar las entradas y los casos completos.</p><nav>"
        + nav
        + "</nav></header>"
        + (building(data["building"]) if data["building"] else "")
        + "".join(member(item, i) for i, item in enumerate(members))
        + "</body></html>"
    )
