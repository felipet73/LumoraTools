"""Source metadata for reviewed extractions. No document bytes, paths or access tokens."""

import re
from uuid import UUID


def uid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Identificador de LumoraCloud no válido")
    return value


def text(value, limit):
    if (
        not isinstance(value, str)
        or not 1 <= len(value.strip()) <= len(value) <= limit
        or any(ord(c) < 32 for c in value)
    ):
        raise ValueError("Revisa la referencia documental")
    return value


def evidence(value, component):
    refs = value["refs"]
    if not isinstance(refs, list) or not 1 <= len(refs) <= 12:
        raise ValueError("Adjunta la evidencia de LumoraCloud")
    clean = []
    fields = set()
    common = {"manufacturer", "product", "grade", "diameterMM", "designKN"}
    common.update(
        {"freeMM", "embedMM", "threadTPI"} if component == "bolt" else {"outerMM", "lengthMM", "fyMPa"}
    )
    demand = {"requiredProtocol", "slipLimitMM", "demandSource", "demand"}
    if component == "sleeve":
        demand.add("requiredGrade")
    allowed = {
        "sheet": common,
        "test": common
        | {
            "testedManufacturer",
            "testedProduct",
            "testedGrade",
            "testedDiameterMM",
            "protocol",
            "report",
            "lot",
            "slipMM",
            "residualKN",
            "test",
        },
        "demand": demand,
    }
    for row in refs:
        v = row["version"]
        if type(v) is not int or v < 0 or not re.fullmatch("[0-9a-f]{64}", row["digest"]):
            raise ValueError("Versión de documento no válida")
        cites = row["citations"]
        if not isinstance(cites, list) or not 1 <= len(cites) <= 120:
            raise ValueError("Faltan citas del documento")
        item = dict(
            id=uid(row["id"]),
            name=text(row["name"], 512),
            digest=row["digest"],
            version=v,
            kind=row["kind"],
            citations=[],
        )
        for c in cites:
            field = c["field"]
            if field not in allowed[row["kind"]] or (field in fields and field not in ("test", "demand")):
                raise ValueError("Referencia duplicada o incompatible")
            if type(c["page"]) is not int or not 1 <= c["page"] <= 100000 or type(c["edited"]) is not bool:
                raise ValueError("Verifica la página citada")
            fields.add(field)
            item["citations"].append(
                dict(field=field, page=c["page"], quote=text(c["quote"], 300), edited=c["edited"])
            )
        clean.append(item)
    return dict(projectId=uid(value["projectId"]), refs=clean)


def project_id(records):
    ids = {
        r["evidence"]["projectId"]
        for row in records.values()
        for key in ("bolt", "sleeve")
        if (r := row.get(key)) and "evidence" in r
    }
    if len(ids) > 1:
        raise ValueError("No mezcles documentos de proyectos diferentes")
    return next(iter(ids), None)


def sources(sample):
    return [
        dict(
            id=r["id"],
            name=r["name"],
            version=r["version"],
            kind=r["kind"],
            pages=sorted({c["page"] for c in r["citations"]}),
            edited=any(c["edited"] for c in r["citations"]),
        )
        for r in sample.get("evidence", {}).get("refs", [])
    ]
