"""Open data and opt-in external verification. Never execute code from a returned file."""

import csv
import io
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import frame_benchmark as benchmark
from .frame_geometry import identity
from .frame_components import reference
from .frame_modes import table as mode_table


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def revision(model):
    keys = [model["format"], encode(model["input"])]
    if "refinement" in model["input"]:
        keys.extend(["local-grid/1", encode([c["id"] for c in model.get("shells",[])])])
    if "fem" in model:
        fem = model["fem"]
        keys.extend(["membrane/1", encode(fem["settings"]), encode(fem["additional"])])
    return identity(*keys)


def external_modal(model):
    from .frame_interfaces import probes

    result = model["result"]
    modal = result.get("modal")
    if not modal:
        return False
    try:
        probes(dict(modal=modal["spec"], nodes=model["nodes"], interfaces=result.get("interfaces", [])))
    except ValueError:
        return False
    return True


def exchange_data(model):
    model = reference(model)
    result = model["result"]
    data = dict(
        format=model["format"],
        revision=revision(model),
        units="kN,m,rad",
        basis=model["basis"],
        cases=result["basis"],
        factors=result["cases"],
        nodes=[{k: n[k] for k in ("xyz", "support", "id", "earthquake", "wind", "wallGravity") if k in n} for n in model["nodes"]],
        bars=[
            {k: b[k] for k in ("i", "j", "id", "axis", "b", "h", "fc", "intervals", "length",
                               "extra", "top", "offset", "released", "wall") if k in b}
            for b in model["bars"]
        ],
        beamFactor=result["beamFactor"],
        columnFactor=result["columnFactor"],
        diaphragms=[f["ids"] for f in result["floors"] if result["rigid"] and len(f["ids"]) > 1],
    )
    if model.get("bearings"):
        data.update(rigidLinks=[[n["master"],i] for i,n in enumerate(model["nodes"]) if "master" in n],
                    bearingLoads=model["bearingLoads"])
    if any(c.get("plane","XY") != "XY" for c in model.get("shells",[])):
        data["shellConvention"] = "lumora-uv-minus/1"
    if model.get("shells"):
        data["shells"] = [{k: v for k, v in cell.items() if k != "resultants"} for cell in model["shells"]]
    if result.get("interfaces"):
        data.update(interfaces=result["interfaces"], active=result["active"])
        if "fem" in model:
            data["wallMesh"] = [{k: p[k] for k in ("host", "axis", "origin", "points", "holes", "cells", "thickness")}
                                for p in model["fem"]["panels"]]
    if external_modal(model):
        data["modal"] = result["modal"]["spec"]
    elif result.get("modal"):
        data["modalNotice"] = "Comparación modal externa pendiente. Más de 192 cargas unitarias XY e interfaz."
    return data


def result_limit(model):
    n = len(model["nodes"])
    return (12 if n <= 800 else 100 if n <= 24000 else 180) * 1_000_000


def review(model, incoming, limits=None):
    return benchmark.register(reference(model), incoming, revision(model), limits)


def compare(model, incoming):
    """Flat single-source view for existing scripts."""
    study = review(model, incoming)
    rows = [
        dict(id=key, case=case, kind=kind, station=x, field=field, unit=unit,
             local=row[0], external=row[1], difference=row[1] - row[0])
        for case, kind, _, key, x, field, unit, row in benchmark.matrix(model, study)
        if row[1] is not None
    ]
    return dict(source=incoming["source"], count=study["count"], summary=study["summary"], rows=rows)


def comparison_csv(model, study, *, design=False):
    yield ("revision", "caso", "tipo", "id", "x/L", "componente", "unidad", "A", "B",
           "valor A", "valor B", "B-A", "tolerancia", "estado")
    sources = [benchmark.owner(s) for s in study["sources"][1:]]
    sources.insert(0, "Blender")
    rows = benchmark.design_matrix if design else benchmark.matrix
    for case, kind, _, key, x, field, unit, row in rows(model, study):
        for i, j, delta, limit in benchmark.evaluate(row, unit, study["limits"]):
            status = "PENDIENTE" if delta is None else "REVISAR" if abs(delta) > limit else "DENTRO"
            yield (study["revision"], case, kind, key, x, field, unit, sources[i], sources[j],
                   row[i], row[j], delta, limit, status)


def _csv(rows):
    output = io.StringIO()
    w = csv.writer(output)
    w.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def spectral_csv(model):
    result = model["result"]
    modal = result.get("modal") or {}
    if "percentages" not in modal:
        return
    rev = revision(model)
    spectrum = result.get("spectrum")
    rows = [["revision", "modo", "T_s", "masa_X_pct", "masa_Y_pct", "acum_X_pct", "acum_Y_pct",
             "objetivo_pct", "objetivo_alcanzado", "Sa_g", "aviso"]]
    x = y = 0.0
    for i, (mx, my) in enumerate(modal["percentages"]):
        x += mx
        y += my
        rows.append([rev, i + 1, modal["periods"][i], mx, my, x, y, modal["target"], modal["reached"],
                     spectrum["Sa"][i] if spectrum else "", result.get("spectrumPending", "")])
    yield "modal.csv", rows
    if not spectrum:
        return
    rows = [["revision", "eje", "metodo", "cota_m", "estatico_kN", "minimo_kN", "elastico_kN",
             "reducido_kN", "ajuste", "basal_kN", "fuerza_kN", "cortante_kN", "vuelco_kNm",
             "desplazamiento_mm", "deriva_elastica_pct", "deriva_amplificada_pct"]]
    for axis, data in spectrum["directions"].items():
        for method in ("CQC", "SRSS"):
            case = data[method]
            for i, floor in enumerate(result["floors"]):
                rows.append([rev, axis.upper(), method, floor["z"], data["static"], data["minimumBase"],
                             case["elasticBase"], case["reducedBase"], case["adjustment"], case["base"],
                             case["forces"][i], case["shears"][i], case["moments"][i],
                             1000 * case["displacements"][i], 100 * case["elasticDrifts"][i],
                             100 * case["drifts"][i]])
    yield "espectro.csv", rows


def nec_csv(model):
    from .frame_nec import DRIFT_LIMIT

    nec = model["result"].get("nec")
    if not nec or not nec["combined"]:
        return
    rev = revision(model)
    rows = [["revision", "caso", "modos", "masa_X_pct", "masa_Y_pct", "metodo", "cota_m",
             "e_m", "relacion_derivas_5pct", "Ax", "P_kN", "V_inicial_kN", "deriva_CM_inicial",
             "Qi", "fP_delta", "V_kN", "vuelco_kNm", "torsion_kNm", "deriva_borde_menos_pct",
             "deriva_borde_mas_pct", "estado"]]
    for key, case in nec["cases"].items():
        for row in case["rows"]:
            for method in ("CQC", "SRSS"):
                c = row[method]
                ends = [None if c[k] is None else 100*c[k] for k in ("low", "high")]
                rows.append([rev, key, case["modes"], *case["coverage"], method, row["z"], row["e"],
                             row["ratio"], row["Ax"], row["P"], c["firstShear"], c["firstDrift"],
                             c["q"], c["factor"], c["shear"], c["moment"], c["torque"], *ends,
                             "Estabilidad pendiente" if c["factor"] is None else "Calculado"])
    yield "torsion-pdelta.csv", rows
    rows = [["revision", "metodo_modal", "regla_horizontal", "cota_m", "componente", "V_kN",
             "vuelco_kNm", "torsion_kNm", "deriva_max_borde_pct", "estado"]]
    for method, rules in nec["combined"].items():
        for rule, floors in rules.items():
            for f in floors:
                for axis in "xy":
                    c = f[axis]
                    rows.append([rev, method, rule, f["z"], axis, c["shear"], c["moment"], f["torque"],
                                 100*c["drift"] if c["drift"] is not None else None,
                                 "Estabilidad pendiente" if c["shear"] is None else
                                 "Deriva superior al 2 %" if c["drift"] > DRIFT_LIMIT else "Calculado"])
    yield "direcciones.csv", rows
    if model["result"].get("memberSpectrum"):
        from .frame_design import stations

        samples = stations(model["result"], model["bars"])
        rows = [["revision", "id", "pieza", "x_m", "metodo", "N_kN", "Vy_kN", "Vz_kN",
                 "T_kNm", "My_kNm", "Mz_kNm"]]
        for bar, values in zip(model["bars"], samples):
            name = bar["name"]
            if name.lstrip().startswith(("=", "+", "-", "@")):
                name = "'" + name
            if values is None:
                rows.append([rev, bar["id"], name, "", "Pendiente · modelo local"] + [""] * 6)
                continue
            for x, sample in zip((0, 0.5, 1), values):
                rows.append([rev, bar["id"], name, x * bar["length"], "±CQC XY con P-Delta", *sample])
        yield "envolventes.csv", rows


def steel_csv(model):
    yield ("revision","anfitrion","plano_UV","estado","cara","direccion","celda","id","combinacion",
           "fy_MPa","recubrimiento_mm","brazo_mm","As_demanda_mm2_m","As_min_mm2_m",
           "As_requerida_mm2_m","diametro_mm","paso_mm","As_propuesta_mm2_m",
           "Nuu_kN_m","Nvv_kN_m","Nuv_kN_m","Muu_kNm_m","Mvv_kNm_m","Muv_kNm_m","Qu_kN_m","Qv_kN_m")
    rev = revision(model)
    for draft in model["result"]["surfaceSteel"]:
        name = draft["name"]
        if name.lstrip().startswith(("=", "+", "-", "@")):
            name = "'" + name
        record = rev,name,draft["plane"]
        if draft["pending"]:
            yield (*record,draft["pending"],*([""]*22))
        for g in draft["groups"]:
            yield (*record,"PRELIMINAR","Positiva" if g["face"]=="+" else "Negativa",g["axis"],
                   "L"+str(g["cell"]),g["id"],g["case"],draft["fy"],draft["cover"],g["lever"],
                   g["demand"],g["minimum"],g["required"],g["diameter"],g["spacing"],g["provided"],*g["actions"])


def bearings_csv(model):
    def safe(s):
        return "'"+s if s.lstrip().startswith(("=", "+", "-", "@")) else s
    rev=revision(model)
    yield ["revision","losa","apoyo","cota_m","x0_m","x1_m","y0_m","y1_m","area_neta_m2","secciones","nudos"]
    for f in model["bearings"]["faces"]:
        yield [rev,safe(f["slab"]),safe(f["support"]),f["level"],*f["bounds"],f["area"],f["sections"],f["points"]]


def refinement_csv(model, local=False):
    study=model["result"]["refinement"]
    rev=revision(model)
    base=["revision","anfitrion","zona","u0_m","u1_m","v0_m","v1_m","area_m2"]
    if local:
        yield base+["detalle","cara","eje","celda","combinacion","franja_mm","demanda_mm2","minimo_mm2",
                    "malla_mm2","reposicion_mm2","adicional_mm2","cantidad","diametro_mm","propuesto_mm2","ld_mm"]
    else:
        yield base+["paso","nudos","celdas","uso_global_pct","uso_local_pct","control","accion","combinacion",
                    "anterior","actual","limite_delta","criterio","tolerancia_pct","umbral_kN_m","umbral_kNm_m","umbral_mm","estado","uso_media_pct","medias_estables","zonas_estables","gdl","frente_max","residuo","celda_extremo_final"]
    for z in study["zones"]:
        name=z["name"]
        text="'"+name if name.lstrip().startswith(("=", "+", "-", "@")) else name
        row=[rev,text,z["label"],*z["bounds"],z["area"]]
        if local:
            if not z["groups"]:
                yield row+[z.get("detail","Pendiente de convergencia del anfitrión")]+[""]*14
            for g in z["groups"]:
                yield row+[g["note"] or "Preliminar",g["face"],g["axis"],g["cell"],g["case"],g["width"],
                           g["demand"],g["minimum"],g["credit"],g["replacement"],g["required"],
                           g["count"],g["diameter"],g["provided"],g["ld"]]
        else:
            scale=10000/study["percent"]
            for i,s in enumerate(study["history"]):
                e=z["history"][i-1] if i else None
                state="Base" if not i else ("Estable" if max(e["error"],s["translation"])*scale<=100 else "Revisar")
                yield row+[i,s["nodes"],s["cells"]]+([s["translation"]*scale,e["error"]*scale,e["metric"],
                    e["field"],e["case"],e["before"],e["after"],e["threshold"],
                    "Absoluto" if e["absolute"] else "Relativo"] if e else [""]*9)+[
                    study["percent"],study["force"],study["moment"],study["mm"],state,
                    e["mean"]["error"]*scale if e and "mean" in e else "",s.get("means",""),s.get("verified",""),
                    s.get("dofs",""),s.get("front",""),s.get("residual",""),z.get("criticalCell","") if i==len(study["history"])-1 else ""]


def solids_csv(model):
    study = model["result"]["refinement"]
    rev = revision(model)
    yield ["revision", "anfitrion", "zona", "margen_e", "divisiones", "nudos", "hex8", "cortes_nudos",
           "volumen_m3", "secciones", "residuo", "equilibrio", "traslacion_pct", "media_pct", "bandas_pct",
           "control_pct", "metrica", "componente", "combinacion", "unidad", "anterior", "actual",
           "limite_delta", "u_m", "v_m", "du_m", "dv_m", "estado_final", "motivo"]
    for z in study["zones"]:
        local = z.get("solid")
        if not local:
            continue
        name = z["name"]
        if name.lstrip().startswith(("=", "+", "-", "@")):
            name = "'" + name
        for row in local["history"] or [{}]:
            control = row.get("control")
            marker = local["marker"] if control and row is local["history"][-1] else None
            yield [rev, name, z["label"], study["solid"]["margin"],
                   *[row.get(k,"") for k in ("divisions", "nodes", "cells", "fixed", "volume", "sections", "residual", "balance")],
                   *([100*row["translation"],100*row["mean"]["error"],100*row["gauge"]["error"],
                      100*control["error"], control["metric"], control["field"], control["case"],
                      "kN·m/m" if control["field"].startswith("M") else "kN/m",
                      control["before"], control["after"], control["threshold"]] if control else [""]*11),
                   *(marker or [""]*4), "Estable" if local["passes"] >= 2 else "Pendiente", local["reason"]]


def cuts_csv(model):
    study=model["result"]["refinement"]
    config=study["solid"]
    rev=revision(model)
    def safe(s):
        return "'"+s if s.lstrip().startswith(("=", "+", "-", "@")) else s
    yield ["revision","anfitrion","zona","respaldo","margen_e","radio_vanos_mm","arcos","divisiones",
           "nudos","hex8","area_control_m2","x_min","y_min","z_min","x_max","y_max","z_max",
           "masas_repartidas","interfaz_m2","caso_N","N_kN","V_kN","salto_max_kN","salto_pct",
           "transferencia_pct","media_pct","bandas_pct","extremos_y_media_pct","equilibrio","residuo","motivo",
           "laminas","barras","nudos_exteriores","nudos_maestros","nudos_hex8_en_corte",
           "compatibilidad_mm","desequilibrio_kN","desequilibrio_kNm","trabajo_virtual_kNm","ajuste_mm",
           "ext_x_min","ext_y_min","ext_z_min","ext_x_max","ext_y_max","ext_z_max",
           "capa_inferior_mm","capa_superior_mm","solape_descontado_m3","nudos_cara","caso_equilibrado",
           "Fx_eq_kN","Fy_eq_kN","Fz_eq_kN","Mx_eq_kNm","My_eq_kNm","Mz_eq_kNm","cx_m","cy_m","cz_m",
           "media_XZ_kPa","media_YZ_kPa","media_ZZ_kPa","pico","pico_kPa","caso_pico","px_m","py_m","pz_m",
           "residuo_cara_kN","residuo_ajuste_kN","carga_nodal_cara_kN","correccion_max_kN","variacion_equilibrada_pct",
           "miembros_3d","volumen_union_m3","volumen_solape_m3","hex8_compartidos",
           "fuente_borde","revision_borde","casos_activos","combinaciones_borde","borde_dentro",
           "motivo_borde","delta_mm","delta_rad","delta_nucleo_mm","borde_pct","nucleo_pct",
           "delta_transferencia_pct","componente_borde","combinacion_borde","borde_x_m","borde_y_m","borde_z_m",
           "fuerza_borde","combinacion_fuerza","original_kN","alternativa_kN"]
    for z in study["zones"]:
        d=z.get("solid")
        if not d or "cuts" not in d: continue
        groups=[d,*d["cuts"]]+([d["sharp"]] if "sharp" in d else [])
        for group in groups:
            for r in group["history"] or [{}]:
                face=r.get("interface") or {}
                cp=r.get("coupling",{})
                eq=r.get("equilibrated",{})
                v=r.get("junction",{})
                b=r.get("border",{})
                a=b.get("transfer",{})
                yield [rev,safe(z["name"]),z["label"],safe(config["source"]) or "Hipótesis",
                       group.get("margin",d["margin"]),0 if group is d.get("sharp") else z["radiusMm"],
                       r.get("arcs",0),*[r.get(k,"") for k in ("divisions","nodes","cells","area")],
                       *r.get("lo",[""]*3),*r.get("hi",[""]*3),r.get("spread",""),
                       *[face.get(k,"") for k in ("area","case","normal","shear","jump")],
                       *[100*r[k]["error"] if r.get(k) else "" for k in ("jumpControl","transfer","mean","gauge","control")],
                       r.get("balance",""),r.get("residual",""),safe(group["reason"]),
                       *[cp.get(k,"") for k in ("shells","bars","remote","masters","slaves","gapMm",
                                              "forceKN","momentKNm","workKNm","correctionMm")],
                       *[v for pt in cp.get("outer",[[""]*3]*2) for v in pt],
                       *r.get("layersMm",["",""]),sum(j["sharedM3"] for j in r["joints"]) if eq else "",
                       eq.get("nodes",""),eq.get("case",""),
                       *[v for k in ("forceKN","momentKNm","centerM","meanKPa") for v in eq.get(k,[""]*3)],
                       eq.get("component",""),eq.get("peakKPa",""),eq.get("peakCase",""),*eq.get("pointM",[""]*3),
                       *[eq.get(k,"") for k in ("residualKN","fitKN","nodalLoadKN","correctionKN")],
                       100*r["balancedTransfer"]["error"] if r.get("balancedTransfer") else "",
                       safe(" + ".join(v.get("members",[]))),*[v.get(k,"") for k in ("unionM3","overlapM3","sharedCells")],
                       safe(b.get("source","")),b.get("revision","")," ".join(b.get("active",[])),
                       b.get("cases",""),b.get("passed",""),safe(b.get("reason","")),
                       *[b.get(k,"") for k in ("deltaMm","deltaRad","coreMm")],
                       *[100*b[k] if k in b else "" for k in ("boundaryError","coreError")],
                       100*a["error"] if a else "",b.get("component",""),b.get("case",""),
                       *b.get("pointM",[""]*3),*[a.get(k,"") for k in ("field","case","before","after")]]


def sensitivity_csv(model):
    study=model["result"]["refinement"]
    rev=revision(model)
    yield ["revision","anfitrion","zona","estudio","desde_e","hasta_e","radio_inicial_mm","radio_final_mm",
           "divisiones","control","metrica","componente","combinacion","anterior","actual","limite_delta","unidad","variacion_pct"]
    for z in study["zones"]:
        d=z.get("solid")
        if not d or "cuts" not in d: continue
        name=z["name"]
        if name.lstrip().startswith(("=", "+", "-", "@")): name="'"+name
        for pair in [*d["sensitivity"],d.get("radiusEffect")]:
            if not pair: continue
            straight="start" not in pair
            for key in ("control","mean","gauge","transfer","balancedTransfer"):
                row=pair.get(key)
                if not row: continue
                unit="kN" if key in ("transfer","balancedTransfer") else "kN·m/m" if row["field"].startswith("M") else "kN/m"
                yield [rev,name,z["label"],"Radio" if straight else "Cortes",
                       pair.get("start",d["margin"]),pair.get("end",d["margin"]),
                       0 if straight else z["radiusMm"],z["radiusMm"],pair.get("divisions",study["solid"]["divisions"]),
                       key,*[row[k] for k in ("metric","field","case","before","after","threshold")],unit,100*row["error"]]


def _write_csv(archive, name, rows):
    with archive.open(name, "w") as target:
        with io.TextIOWrapper(target, encoding="utf-8-sig", newline="") as text:
            csv.writer(text).writerows(rows)


def export(model, mode, cages=None):
    if mode == "junctions":
        # Keep the per-mesh boundary replay and global reference without
        # duplicating millions of global comparison rows in the HTML.
        if not model["result"].get("refinement", {}).get("solid", {}).get("volume"):
            raise ValueError("Calcula primero los encuentros volumétricos")
        model = dict(model)
        study = model.pop("comparison", {})
        model["junctionReview"] = {
            k: study[k] for k in ("revision", "sources", "summary", "stats", "limits") if k in study
        }
        mode = "zip"
    if mode == "ifc":
        from .frame_ifc import snapshot

        return snapshot(model,cages)
    if mode in ("html", "zip", "json"):
        model = reference(model)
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
        for filename, rows in nec_csv(model):
            z.writestr(filename, _csv(rows))
        for filename, rows in spectral_csv(model):
            z.writestr(filename, _csv(rows))
        z.writestr("conexiones.csv", _csv(
            [["id", "X_m", "Y_m", "Z_m", "My_I_libre", "Mz_I_libre", "My_J_libre", "Mz_J_libre"]] +
            [[b["id"], *b.get("offset", [0]*3), *[int(i in b.get("released", [])) for i in (4,5,10,11)]]
             for b in model["bars"]]
        ))
        factors = benchmark.design_factors(model)
        z.writestr("combinaciones.csv", _csv(
            [["revision", "combinacion", *model["result"]["basis"]]] +
            [[revision(model), label, *[values.get(k, 0) for k in model["result"]["basis"]]]
             for label, values in factors.items()]
        ))
        if model.get("shells"):
            z.writestr("laminas.csv", _csv(
                [["lamina", "id", "i", "j", "k", "l", "du_m", "dv_m", "t_m", "fc_MPa", "plano_UV"]] +
                [[f"L{i}", c["id"], *[model["nodes"][j]["id"] for j in c["nodes"]],
                  c["dx"], c["dy"], c["t"], c["fc"], c.get("plane","XY")] for i,c in enumerate(model["shells"], 1)]
            ))
        if model.get("bearings"):
            _write_csv(z, "apoyos.csv", bearings_csv(model))
        if model["result"].get("refinement"):
            _write_csv(z, "convergencia.csv", refinement_csv(model))
            if model["result"]["refinement"].get("solid"):
                _write_csv(z, "solidos.csv", solids_csv(model))
                if model["result"]["refinement"]["solid"].get("margins"):
                    _write_csv(z, "cortes.csv", cuts_csv(model))
                    _write_csv(z, "sensibilidad.csv", sensitivity_csv(model))
            _write_csv(z, "refuerzo-local.csv", refinement_csv(model, local=True))
        if model["result"].get("surfaceSteel"):
            _write_csv(z,"armado-laminas.csv", steel_csv(model))
        if model.get("comparison", {}).get("reports"):
            study = model["comparison"]
            _write_csv(z, "comparacion.csv", comparison_csv(model, study))
            _write_csv(z, "diseno.csv", comparison_csv(model, study, design=True))
            if study.get("seismic"):
                from .frame_seismic import csv_rows
                _write_csv(z, "respuesta.csv", csv_rows(study))
            if study.get("matches"):
                z.writestr("formas.csv", _csv(
                    [["motor", "modo_Blender", "modo_externo", "MAC", "subespacio", "signo", "estado"]] +
                    [[benchmark.owner(src), i, item["index"], item["mac"], item.get("subspace"),
                      item["sign"], item["state"]] for src, i, item in mode_table(study)]
                ))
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
        for filename in ("frame_csi.py", "frame_opensees.py", "frame_interfaces.py"):
            z.write(Path(__file__).with_name(filename), filename)
        note = ""
        if "junctionReview" in model:
            note = ("Expediente local de encuentros · Ver las columnas de borde en cortes.csv.\n"
                    "Las matrices globales de comparación se conservan en el .blend y el ZIP completo.\n"
                    + "\n".join(model["junctionReview"].get("summary", [])) + "\n\n")
        z.writestr("LEEME.txt", (note+README).encode("utf-8-sig"))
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

python -m pip install openseespy numpy
python frame_opensees.py

Elige OpenSees-*.json en Comparar resultados externos. Se resuelve cada caso
simple con carga. Los tramos lineales se integran con fuerzas puntuales equivalentes
para contrastar nudos y reacciones. Evita usar esos puntos para diagramas internos.
El cálculo de Blender es independiente de los programas externos.

Conector opcional experimental de CSI en Windows
Extrae todo el ZIP. Revisa el script antes de ejecutarlo. Requiere Python 3.10+
de 64 bits, comtypes y NumPy (python -m pip install comtypes numpy) y la aplicación licenciada con
API local registrada. Los modelos con membranas requieren --resolver.
Para crear solo la geometría del pórtico sin membranas, puedes ejecutar

python frame_csi.py ETABS
python frame_csi.py SAP2000

Se crea una instancia separada y un modelo nuevo con coordenadas del pórtico.
El conector no modifica el archivo abierto ni guarda sobre modelos existentes.
Para resolver en una carpeta nueva y generar el archivo de contraste usa por ejemplo

python frame_csi.py ETABS --resolver

Las láminas de losa son elementos independientes en Blender, OpenSees y CSI.
Solo los muros MEF y la opción de membrana plana usan subestructuras Q4 comunes.
Cuando el paquete incluye estas subestructuras, ambos
scripts miden la flexibilidad del pórtico, equilibran la contribución de las
membranas y vuelven a resolver con fuerzas de interfaz. La segunda solución CSI
contiene cargas estáticas equivalentes, válidas solo para esos casos y esa revisión.
No las reutilices después de editar el modelo. Conserva frame_interfaces.py junto
a los scripts. Las barras auxiliares del muro no representan el esfuerzo del paño.
El CSV conexiones.csv indica brazos rígidos en ejes de planta y momentos liberados.

En Blender abre Pórtico → Comparar resultados externos y elige resultados.json.
La API debe admitir las llamadas de la versión instalada. Revisa los ejes, perfiles,
zonas rígidas, cortante, torsión, convenciones de cargas y diafragmas antes de comparar.
Importa después el JSON del otro motor para comparar por pares en la memoria HTML.
Se contrastan desplazamientos, reacciones, derivas medias sin amplificar y esfuerzos
locales en x/L = 0, 0.5 y 1 por caso simple y servicio D+L por superposición.
Blender extrae modos por objetivo de masa XY. Consulta modal.csv y, con espectro
disponible, espectro.csv (masa centrada). CQC es la referencia 3D y SRSS sirve para contraste.
Consulta torsion-pdelta.csv y direcciones.csv para las masas desplazadas, índices de
estabilidad y envolventes horizontales. Envolventes.csv contiene las amplitudes sísmicas
locales ±CQC con SRSS direccional en 0, L/2 y L, sin gravedad. El dimensionamiento
evalúa las caras físicas por separado con las combinaciones 5 y 7. La comparación NEC de respuesta.csv aplica
un posproceso común a las flexibilidades de cada motor. No incluye la componente vertical.
La comparación externa por flexibilidad admite hasta 192 cargas unitarias XY e
interfaz en total. Revisa modalNotice en frame.json. En CSI los casos LM_FLEX
son auxiliares y deben excluirse de combinaciones de diseño. Las masas son las del
modelo de Blender. Comprueba la correspondencia de las formas modales en formas.csv
y en la memoria HTML. Los grupos próximos requieren revisar el subespacio.
Las tolerancias son de revisión. Un dato ausente queda pendiente. Las combinaciones
de diseño están en frame.json. combinaciones.csv enumera los factores activos.
Tras comparar, revisa comparacion.csv y diseno.csv. La segunda tabla superpone
esfuerzos firmados de casos simples por motor y estación en el régimen lineal.
Si falta un caso necesario, la combinación queda pendiente.

En cortes.csv los residuos de la unión lámina–sólido se incluyen solo si hubo acoplamiento.
Si existe solidos.csv, consulta el historial por recorte HEX8 en Blender.
Los porcentajes son variaciones normalizadas, con los umbrales de convergencia.csv.
Los extremos por sección y los promedios en bandas físicas se controlan por separado.
La comparación externa del edificio corresponde a las láminas y barras globales.
Los sólidos se resuelven localmente con desplazamientos impuestos en los cortes.

laminas.csv identifica cada celda y su plano local UV. Abre la memoria HTML
para consultar la planta XY (normal +Z) o la elevación XZ (−Y) o YZ (+X).
La gravedad actúa en −Z. Momento positivo con tracción en la cara negativa.
armado-laminas.csv incluye la combinación y las acciones por grupo de barras.
El predimensionado requiere revisión del responsable del cálculo. Compara promedios por celda, no máximos locales.
Revisa la convergencia y los ejes CSI. Una subdivisión automática de CSI deja la
celda pendiente. Para importar usa shellConvention = lumora-uv-minus/1 si hay
muros de lámina o lumora-xy-bottom/1 si solo hay láminas XY. Incluye
shellResults con id, case y values [Nuu,Nvv,Nuv,Muu,Mvv,Muv,Qu,Qv] en kN/m
y kN·m/m para los momentos. No se copian el armado, la malla física ni los resultados al modelo
de cálculo local. Sección rectangular elástica equivalente, sin diseño automático CSI.

Para cualquier otro programa prepara un JSON con source (texto), revision de frame.json,
units igual a kN,m,rad y rows (lista). Cada fila contiene id de nudo, case (D, L, Lr, S,
R, EX, EY, WX, WY), displacement [X,Y,Z,RX,RY,RZ] y/o reaction [Fx,Fy,Fz,Mx,My,Mz] solo en apoyos.
Usa los ejes del pórtico. Para esfuerzos añade convention = lumora-local-positive/1
y sections con id de barra, case, station (x/L) y values [N,Vy,Vz,T,My,Mz] en la cara
positiva, en kN y kN·m. Consulta la orientación local en frame_opensees.py.
Los datos comparados se conservan aparte en el .blend.
"""
