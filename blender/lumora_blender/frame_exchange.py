"""Open data and opt-in external verification. Never execute code from a returned file."""

import csv
import io
import json
from io import BytesIO
from math import isfinite
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .frame_geometry import identity


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def revision(model):
    return identity(model["format"], encode(model["input"]))


def exchange_data(model):
    result = model["result"]
    data = dict(
        format=model["format"],
        revision=revision(model),
        units="kN,m,rad",
        basis=model["basis"],
        cases=result["basis"],
        factors=result["cases"],
        nodes=[{k: n[k] for k in ("xyz", "support", "id", "earthquake", "wind")} for n in model["nodes"]],
        bars=[
            ({"wall": True} if b.get("wall") else {}) | {k: b[k] for k in ("i", "j", "id", "axis", "b", "h", "fc", "intervals", "length", "extra", "top")}
            for b in model["bars"]
        ],
        beamFactor=result["beamFactor"],
        columnFactor=result["columnFactor"],
        diaphragms=[f["ids"] for f in result["floors"] if result["rigid"] and len(f["ids"]) > 1],
    )
    return data


def compare(model, incoming):
    if not isinstance(incoming, dict) or incoming.get("revision") != revision(model):
        raise ValueError("La versión o las cargas difieren del cálculo actual")
    source = incoming.get("source")
    if not isinstance(source, str) or not 0 < len(source.strip()) <= 80:
        raise ValueError("Origen desconocido")
    if incoming.get("units") != "kN,m,rad":
        raise ValueError("Se requieren kN, m y rad")
    nodes = {n["id"]: n for n in model["nodes"]}
    cases = model["result"]["basis"]
    rows = incoming.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(nodes) * len(cases):
        raise ValueError("Cantidad de filas incorrecta")
    seen = set()
    differences = []
    for item in rows:
        key = item["id"]
        case = item["case"]
        if key not in nodes or case not in cases or (key, case) in seen:
            raise ValueError("Nudo o caso ajeno o repetido")
        seen.add((key, case))
        n = nodes[key]
        if "reaction" not in item and "displacement" not in item:
            raise ValueError("Faltan resultados")
        for field, local, labels in (
            ("displacement", "displacements", ("X", "Y", "Z", "RX", "RY", "RZ")),
            ("reaction", "reactions", ("Fx", "Fy", "Fz", "Mx", "My", "Mz")),
        ):
            if field not in item:
                continue
            values = item[field]
            if local not in n or not isinstance(values, list) or len(values) != 6:
                raise ValueError("Componentes incorrectos")
            for i, v in enumerate(values):
                if type(v) not in (float, int) or not -1e12 < v < 1e12 or not isfinite(v):
                    raise ValueError("Valor inválido")
                ref = n[local][i][cases.index(case)]
                unit = (("m", "rad") if field == "displacement" else ("kN", "kN·m"))[i >= 3]
                differences.append(
                    dict(
                        id=key,
                        case=case,
                        field=labels[i],
                        unit=unit,
                        local=ref,
                        external=v,
                        difference=v - ref,
                    )
                )
    summary = [f"{source} · {len(rows)} resultados de nudo y caso"]
    for unit in ("m", "rad", "kN", "kN·m"):
        group = [abs(r["difference"]) for r in differences if r["unit"] == unit]
        if group:
            summary.append(f"Diferencia máxima · {max(group):.5g} {unit}")
    return dict(source=source, count=len(rows), summary=summary, rows=differences)


def _csv(rows):
    output = io.StringIO()
    w = csv.writer(output)
    w.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def export(model, mode, cages=None):
    if mode == "ifc":
        from .frame_ifc import snapshot

        return snapshot(model,cages)
    if mode == "html":
        from .frame_report import render

        return render(model).encode()
    if mode == "json":
        return encode(dict(model, revision=revision(model))).encode()
    if mode != "zip":
        raise ValueError("Formato desconocido")
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        if "fem" in model:
            z.writestr("muros-mef.json", encode(model["fem"]))
        z.writestr("frame.json", encode(exchange_data(model)))
        z.writestr("analisis.json", export(model, "json"))
        z.writestr("portico.ifc", export(model, "ifc",cages))
        z.writestr("memoria.html", export(model, "html"))
        z.writestr(
            "nudos.csv",
            _csv(
                [["number", "id", "x_m", "y_m", "z_m", "support"]]
                + [[i + 1, n["id"], *n["xyz"], n["support"]] for i, n in enumerate(model["nodes"])]
            ),
        )
        z.writestr(
            "barras.csv",
            _csv(
                [["number", "id", "i", "j", "length_m", "b_m", "h_m", "fc_MPa", "area_m2"]]
                + [
                    [i + 1, b["id"], b["i"] + 1, b["j"] + 1, b["length"], b["b"], b["h"], b["fc"], b["area"]]
                    for i, b in enumerate(model["bars"])
                ]
            ),
        )
        z.writestr(
            "acciones.csv",
            _csv(
                [["id", "case", "end", "Fx_kN", "Fy_kN", "Fz_kN", "Mx_kNm", "My_kNm", "Mz_kNm"]]
                + [
                    [b["id"], case, side, *[row[k] for row in b["actions"][6 * e : 6 * e + 6]]]
                    for b in model["bars"]
                    for k, case in enumerate(model["result"]["basis"])
                    for e, side in enumerate(("i", "j"))
                ]
            ),
        )
        for filename in ("frame_csi.py", "frame_opensees.py"):
            z.write(Path(__file__).with_name(filename), filename)
        z.writestr("LEEME.txt", README.encode("utf-8-sig"))
    return out.getvalue()


README = """Lumora · Intercambio de pórticos · estudio preliminar

Abre memoria.html para revisar entradas, áreas, casos, unidades y alcance. El IFC4
incluye la geometría estructural y las entidades analíticas. No todos los programas
interpretan estas últimas. La exportación IFC habitual sigue disponible en Blender.

En los CSV los números de nudo empiezan en 1. En los JSON los índices empiezan en 0.
El id estable identifica el nudo o la barra. Las acciones son de extremo en ejes locales.
La base [c,s] permite regresar al mundo de Blender con X=c*x-s*y, Y=s*x+c*y.
La revisión identifica el esquema, la geometría, las cargas e hipótesis. No es una firma.

Verificación opcional con OpenSeesPy
En una carpeta de confianza, extrae el ZIP y revisa el código. Fuera de Blender,
con una versión de Python compatible con OpenSeesPy, ejecuta en un proceso nuevo

python -m pip install openseespy
python frame_opensees.py

Elige OpenSees-*.json en Comparar resultados externos. Se resuelve cada caso
simple con carga. Los tramos lineales se integran con fuerzas puntuales equivalentes
para contrastar nudos y reacciones. Evita usar esos puntos para diagramas internos.
El cálculo de Blender es independiente de los programas externos.

Conector opcional experimental de CSI en Windows
Extrae todo el ZIP. Revisa el script antes de ejecutarlo. Requiere Python 3.10+
de 64 bits, comtypes (python -m pip install comtypes) y la aplicación licenciada con
API local registrada. Desde esta carpeta elige uno de estos comandos.

python frame_csi.py ETABS
python frame_csi.py SAP2000

Se crea una instancia separada y un modelo nuevo con coordenadas del pórtico.
El conector no modifica el archivo abierto ni guarda sobre modelos existentes.
Para resolver en una carpeta nueva y generar el archivo de contraste usa por ejemplo

python frame_csi.py ETABS --resolver

En Blender abre Pórtico → Comparar resultados externos y elige resultados.json.
La API debe admitir las llamadas de la versión instalada. Revisa los ejes, perfiles,
zonas rígidas, cortante, torsión, convenciones de cargas y diafragmas antes de comparar.
Se contrastan desplazamientos globales y reacciones por caso simple. Las combinaciones
están en frame.json. No se copian el armado, la malla física ni los resultados al modelo
de cálculo local. Sección rectangular elástica equivalente, sin diseño automático CSI.

Para cualquier otro programa prepara un JSON con source (texto), revision de frame.json,
units igual a kN,m,rad y rows (lista). Cada fila contiene id de nudo, case (D, L, Lr, S,
R, EX, EY, WX, WY), displacement [X,Y,Z,RX,RY,RZ] y/o reaction [Fx,Fy,Fz,Mx,My,Mz] solo en apoyos.
Usa los ejes del pórtico. Los datos comparados se conservan aparte en el .blend.
"""
