"""Screen documented, ordered cyclic qualification blocks. N/mm model, kN/mm records.

A static envelope is a lower bound on the required test coverage, never a
cycle history. Only compare like protocols and a single uninterrupted test
series per component. No extrapolation or credit for added resistance.
"""

import json
from . import metal_cycle_sources as sources
from math import isfinite
from .frame_geometry import identity
from .frame_exchange import encode

SCHEMA = "lumora.cycles/1"
PRODUCT = "EL25P8"
STORE = "_lumora_cycle_reports"


def number(v, lo=0, hi=1e7):
    if type(v) not in (int, float) or not lo <= v <= hi or not isfinite(v):
        raise ValueError("Dato cíclico inválido")
    return v


def label(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 160 or any(ord(c) < 32 for c in text):
        raise ValueError("Indica el documento, protocolo, producto y lote")
    return text


def blocks(rows, bolt):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("Se requieren de 1 a 100 bloques en orden de ensayo")
    result = []
    for row in rows:
        n = row["cycles"]
        lo = number(row["minKN"], 0 if bolt else -1e7)
        hi = number(row["maxKN"])
        if type(n) is not int or not 1 <= n <= 10**8 or lo >= hi:
            raise ValueError("Verifica ciclos y extremos de cada bloque")
        result.append(dict(cycles=n, minKN=lo, maxKN=hi))
    return result


def storage(project):
    return STORE + "_" + identity(project)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Dato repetido en el expediente cíclico")
        result[key] = value
    return result


def parse(raw, project):
    if not raw:
        return {}
    try:
        data = json.loads(raw, object_pairs_hook=unique)
        if data["project"] != label(project):
            raise ValueError("El expediente pertenece a otro proyecto.")
        items = data["supports"]
        if data["schema"] != SCHEMA or not isinstance(items, dict) or not 1 <= len(items) <= 48:
            raise ValueError("Formato de ensayos incompatible")
        clean = {}
        for name, entry in items.items():
            item = dict(
                detail=label(entry["detail"]),
                protocol={},
                demandSource=label(entry["demandSource"]),
            )
            for key in ("bolt", "sleeve"):
                d = entry[key]
                required = entry["protocol"]
                if isinstance(required, dict):
                    required = required.get(key)
                item["protocol"][key] = label(required) if d is not None or required else ""
                if d is None:
                    item[key] = None
                    continue
                record = {k: label(d[k]) for k in ("product", "lot", "report", "protocol", "grade")}
                record.update(
                    {k: number(d[k], 1e-6) for k in ("diameterMM", "designKN", "residualKN", "slipLimitMM")}
                )
                record.update(
                    slipMM=number(d["slipMM"]),
                    demand=blocks(d["demand"], key == "bolt"),
                    test=blocks(d["test"], key == "bolt"),
                )
                if key == "bolt":
                    record.update(
                        freeMM=number(d["freeMM"], 1),
                        embedMM=number(d["embedMM"], 1),
                        threadTPI=number(d["threadTPI"], 1),
                    )
                else:
                    record.update(
                        requiredGrade=label(d["requiredGrade"]),
                        outerMM=number(d["outerMM"], 1),
                        lengthMM=number(d["lengthMM"], 1),
                        fyMPa=number(d["fyMPa"], 1),
                    )
                for field in ("manufacturer", "testedManufacturer", "testedProduct", "testedGrade"):
                    if field in d:
                        record[field] = label(d[field])
                if "testedDiameterMM" in d:
                    record["testedDiameterMM"] = number(d["testedDiameterMM"], 1e-6)
                if "evidence" in d:
                    record["evidence"] = sources.evidence(d["evidence"], key)
                if "demandSource" in d:
                    record["demandSource"] = label(d["demandSource"])
                item[key] = record
            if "redesign" in entry:
                if entry["redesign"] not in ("MARGIN", "MASS") or not all(
                    item[k] and item[k].get("evidence") for k in ("bolt", "sleeve")
                ):
                    raise ValueError("Rediseño de anclajes incompleto")
                item["redesign"] = entry["redesign"]
            if "pedestal" in entry:
                if "redesign" not in item or entry["pedestal"] not in ("MASS", "MARGIN", "DEPTH"):
                    raise ValueError("Objetivo del refuerzo de pedestal no válido")
                item["pedestal"] = entry["pedestal"]
            if "cage" in entry:
                if "pedestal" not in item or entry["cage"] not in ("ECONOMY", "RESERVE"):
                    raise ValueError("Objetivo de jaula incompatible.")
                item["cage"] = entry["cage"]
            if "cap" in entry:
                if "pedestal" not in item or entry["cap"] not in ("MARGIN", "VOLUME", "STEEL"):
                    raise ValueError("Objetivo del encepado inválido.")
                item["cap"] = entry["cap"]
            if "route" in entry:
                if "cap" not in item or entry["route"] not in ("CLEARANCE", "COMPACT", "NODAL"):
                    raise ValueError("Objetivo de trazado no válido")
                item["route"] = entry["route"]
            clean[label(name)] = item
        sources.project_id(clean)
        return clean
    except (KeyError, TypeError, IndexError, RecursionError, OverflowError) as exc:
        raise ValueError("Revisa el formato de ensayos cíclicos") from exc


def detail(b):
    tie = b["transfer"]["links"]
    sleeve = tie.get("sleeve") or {}
    return dict(
        bolt=dict(
            diameterMM=b["diameter"],
            embedMM=b["hef"],
            grade="F1554-55",
            threadTPI={1.5: 6, 1.75: 5, 2: 4.5, 2.25: 4.5, 2.5: 4}[b["inches"]],
        ),
        sleeve=dict(
            product=sleeve.get("model", ""),
            diameterMM=tie["diameter"],
            fyMPa=b["cage"]["fy"],
            outerMM=sleeve.get("od"),
            lengthMM=sleeve.get("length"),
        ),
    )


def template(bases, project):
    if not project:
        raise ValueError("Indica el proyecto y vuelve a calcular")
    supports = {}
    for b in bases:
        if "transfer" not in b:
            continue
        report = b["transfer"]["audit"]["cycles"]
        item = dict(detail=report["detail"], protocol={"bolt": "", "sleeve": ""}, demandSource="")
        for component, params in detail(b).items():
            row = dict(cycles=None, minKN=None, maxKN=None)
            item[component] = dict(
                dict(
                    product="",
                    lot="",
                    report="",
                    protocol="",
                    grade="",
                    designKN=None,
                    residualKN=None,
                    slipMM=None,
                    slipLimitMM=None,
                    demand=[row],
                    test=[row],
                ),
                **params,
            )
        item["bolt"]["freeMM"] = None
        item["sleeve"]["requiredGrade"] = ""
        supports[b["name"]] = item
    if not supports:
        raise ValueError("Calcula apoyos con transferencia reforzada")
    return dict(schema=SCHEMA, project=label(project), supports=supports)


DETAIL_LABELS = {
    "grade": "grado del acero",
    "diameterMM": "diámetro (mm)",
    "embedMM": "empotramiento (mm)",
    "threadTPI": "hilos por pulgada",
    "product": "referencia",
    "outerMM": "diámetro exterior (mm)",
    "lengthMM": "longitud (mm)",
    "fyMPa": "fluencia de la barra (MPa)",
}


def evaluate(sample, expected, protocol, required, low, limit=None):
    if not sample:
        return dict(state="Pendiente", issues=["Falta ficha de ensayo y demanda cíclica."])
    issues = []
    for k, v in expected.items():
        if v == "" or v is None:
            issues.append("Falta definir producto o envolvente del manguito.")
        elif isinstance(v, str) and sample[k] != v or not isinstance(v, str) and abs(v - sample[k]) > 1e-5:
            issues.append(f"Incompatible con el detalle · {DETAIL_LABELS.get(k, k)} · se requiere {v}")
    for field, tested, title in (
        ("manufacturer", "testedManufacturer", "fabricante"),
        ("product", "testedProduct", "referencia"),
        ("grade", "testedGrade", "grado"),
    ):
        if (
            tested in sample
            and sample.get(field, "").strip().casefold() != sample[tested].strip().casefold()
        ):
            issues.append("La ficha y el ensayo difieren en " + title + ".")
    if "testedDiameterMM" in sample and abs(sample["testedDiameterMM"] - sample["diameterMM"]) > 1e-5:
        issues.append("La ficha y el ensayo difieren en diámetro.")
    if "requiredGrade" in sample and sample["grade"] != sample["requiredGrade"]:
        issues.append("Grado ensayado diferente al requerido para la barra del cerco.")
    if protocol != sample["protocol"]:
        issues.append("Protocolo de ensayo diferente al requerido.")
    if limit is not None and not 8 * expected["diameterMM"] <= sample["freeMM"] <= limit:
        issues.append("Longitud libre fuera de la vía de 8d o del largo disponible.")
    demand, test = sample["demand"], sample["test"]
    if len(demand) != len(test):
        issues.append("Secuencias de distinta longitud.")
    failed = []
    for i, (want, actual) in enumerate(zip(demand, test), 1):
        if (
            actual["cycles"] < want["cycles"]
            or actual["minKN"] > want["minKN"]
            or actual["maxKN"] < want["maxKN"]
        ):
            failed.append(i)
    if failed:
        issues.append("Bloques de ensayo insuficientes · " + ", ".join(map(str, failed)))
    if required is None:
        issues.append("T + V sin solución de cierre.")
    if not any(r["maxKN"] >= (required or 0) and r["minKN"] <= low for r in demand):
        issues.append("El historial no cubre los extremos estáticos.")
    peak = max(required or 0, max(max(abs(r["minKN"]), r["maxKN"]) for r in demand))
    if peak > sample["designKN"]:
        issues.append("Demanda mayor que la resistencia de diseño documentada.")
    if peak > sample["residualKN"]:
        issues.append("Capacidad residual insuficiente.")
    if sample["slipMM"] > sample["slipLimitMM"]:
        issues.append("Deslizamiento residual excesivo.")
    return dict(
        state="Revisar" if issues else "Dentro del ensayo declarado",
        issues=issues,
        **(dict(sources=sources.sources(sample)) if "evidence" in sample else {}),
        **(dict(demandSource=sample["demandSource"]) if "demandSource" in sample else {}),
        **(dict(manufacturer=sample["manufacturer"]) if "manufacturer" in sample else {}),
        product=sample["product"],
        grade=sample["grade"],
        lot=sample["lot"],
        report=sample["report"],
        protocol=sample["protocol"],
        demandCycles=sum(r["cycles"] for r in demand),
        testedCycles=sum(r["cycles"] for r in test),
        utilization=peak / min(sample["designKN"], sample["residualKN"]),
        slipRatio=sample["slipMM"] / sample["slipLimitMM"],
        blocks=len(demand),
        demand=demand,
        test=test,
        failed=failed,
    )


def review(b, records, project=""):
    audit = b["transfer"]["audit"]
    spec = detail(b)
    proof = identity(
        SCHEMA,
        project,
        b["name"],
        encode(
            [
                spec,
                b["centers"],
                b["grout"],
                b["thickness"],
                b["transfer"]["links"],
                audit["rodBounds"],
                audit["minimumKN"],
            ]
        ),
    )
    item = records.get(b["name"], {})
    stale = bool(item and item["detail"] != proof)
    if stale:
        item = {}
    protocol = item.get("protocol", {})
    bounds = audit["rodBounds"]
    high = max(x[1] for x in bounds)
    low = min(x[0] for x in bounds)
    result = dict(
        project=project,
        detail=proof,
        stale=stale,
        demandSource=item.get("demandSource"),
        boltPeak=high,
        boltMin=low,
        bolt=evaluate(
            item.get("bolt"),
            spec["bolt"],
            protocol.get("bolt"),
            high,
            low,
            b["hef"] + b["grout"] + b["thickness"],
        ),
        sleeve=evaluate(item.get("sleeve"), spec["sleeve"], protocol.get("sleeve"), audit["minimumKN"], 0),
    )

    # The static layout screening and the recorded test are separate checks.
    if not result["bolt"]["issues"]:
        audit["missing"] = [
            msg
            for msg in audit["missing"]
            if msg
            not in (
                "Falta rango cíclico de diseño documentado por perno.",
                "Falta longitud libre para evaluar la vía dúctil de 8d.",
            )
        ]
    if not result["sleeve"]["issues"]:
        audit["missing"] = [
            msg
            for msg in audit["missing"]
            if msg != "Falta resistencia de diseño del cierre de cada rama del cerco."
        ]
    return result
