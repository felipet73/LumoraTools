"""Project-bound, reviewed Cloud transcriptions. Never use design defaults as test results."""

from copy import deepcopy
import re
from . import metal_cycle_sources as sources, metal_cyclic as cycles

UNITS = {
    "soil": dict(
        report="",
        cyclicBasis="",
        efficiency="1",
        blockDesignKN="kN",
        blockServiceKN="kN",
        authorization="",
    ),
    "test": dict(
        product="",
        grade="",
        lot="",
        protocol="",
        report="",
        qualification="",
        diameterMM="mm",
        threadTPI="TPI",
        embedMM="mm",
        freeMM="mm",
        headMM="mm",
        penetrationMM="mm",
        fcMPa="MPa",
        designKN="kN",
        residualKN="kN",
        slipMM="mm",
    ),
    "demand": dict(demandSource="", requiredProtocol="", slipLimitMM="mm"),
}
LAYER = {"thicknessM", "designKPa", "serviceKPa", "retention"}


def shape(obj, keys):
    if not isinstance(obj, dict) or obj.keys() != set(keys):
        raise ValueError("Formato de evidencia de LumoraCloud incorrecto.")


def series(items, limit=100, minimum=0):
    if not isinstance(items, list) or not minimum <= len(items) <= limit:
        raise ValueError("Cantidad de registros de evidencia incorrecta.")
    return items


def cite(entry, pages, last=1):
    n = entry["page"]
    if type(n) is not int or n not in pages or n < last:
        raise ValueError("Revisa el orden de las páginas citadas.")
    sources.text(entry["quote"], 300)
    return n


def check(record):
    shape(record, ("kind", "targets", "source", "pages", "fields", "rows", "authorize"))
    kind = record["kind"]
    if kind not in UNITS or type(record["authorize"]) is not bool:
        raise ValueError("Revisa el tipo de estudio y la autorización.")
    src = record["source"]
    shape(src, ("id", "version", "digest", "name"))
    sources.uid(src["id"])
    sources.text(src["name"], 512)
    if (
        type(src["version"]) is not int
        or src["version"] < 0
        or not re.fullmatch("[0-9a-f]{64}", src["digest"])
    ):
        raise ValueError("Versión de LumoraCloud incorrecta.")
    pages = series(record["pages"], 3, 1)
    if any(type(p) is not int or not 1 <= p <= 100000 for p in pages) or sorted(set(pages)) != pages:
        raise ValueError("Revisa las páginas de la extracción.")
    fields = {}
    for f in series(record["fields"], 24):
        shape(f, ("field", "value", "unit", "page", "quote"))
        k, v = f["field"], f["value"]
        if k in fields or k not in UNITS[kind] or f["unit"] != UNITS[kind][k]:
            raise ValueError("Campo repetido o unidad incompatible con el documento.")
        cite(f, pages)
        if f["unit"]:
            cycles.number(v, 0 if k == "slipMM" else 1e-8, 1 if k == "efficiency" else 1e7)
        else:
            cycles.label(v)
        fields[k] = v
    if record["authorize"] and (kind != "soil" or not fields.get("authorization")):
        raise ValueError("La tracción requiere autorización expresa del informe.")
    rows = []
    last = 1
    keys = LAYER if kind == "soil" else {"cycles", "minKN", "maxKN"}
    for row in series(record["rows"]):
        shape(row, keys | {"page", "quote"})
        last = cite(row, pages, last)
        if kind == "soil":
            cycles.number(row["thicknessM"], 1e-8, 100)
            for k in LAYER - {"thicknessM"}:
                if row[k] is not None:
                    cycles.number(row[k], 0, 1 if k == "retention" else 1e5)
        rows.append({k: row[k] for k in keys})
    if not fields and not rows:
        raise ValueError("Documento sin datos.")
    if kind == "soil" and sum(l["thicknessM"] for l in rows) > 100:
        raise ValueError("La longitud del perfil supera 100 m.")
    if kind != "soil" and rows:
        cycles.blocks(rows, True)
    return fields, rows


def summary(records):
    return [
        dict(kind=r["kind"], targets=r["targets"], source=r["source"], pages=r["pages"]) for r in records
    ]


def merge(doc, records, pid):
    """Replace one complete series per target. Never splice two laboratory runs."""
    out = deepcopy(doc)
    out["projectId"] = sources.uid(pid)
    if doc["projectId"] not in (None, pid):
        raise ValueError("Expediente de otro proyecto.")
    used = set()
    for r in series(records, 24, 1):
        check(r)
        for target in series(r["targets"], 240, 1):
            key = (r["kind"], target)
            if key in used:
                raise ValueError("Revisa los destinos repetidos de los documentos.")
            used.add(key)
    retained = []
    for r in out.get("cloud", []):
        r["targets"] = [t for t in r["targets"] if (r["kind"], t) not in used]
        if r["targets"]:
            retained.append(r)
    out["cloud"] = retained + records
    return out


def resolve(doc, pid):
    """Compile a fresh calculation copy. Store only the cited originals in the .blend."""
    if "cloud" not in doc:
        return doc
    if not pid or doc["projectId"] != pid:
        raise ValueError("Vincula la evidencia al proyecto de LumoraCloud.")
    out = deepcopy(doc)
    soil = None
    per_support = {}
    seen = set()
    versions = {}
    pile_ids = {f"P{i+1}": p for i, p in enumerate(out["piles"])}
    for i, r in enumerate(series(doc["cloud"], 24, 1)):
        f, rows = check(r)
        src = r["source"]
        if versions.setdefault(src["id"], src) != src:
            raise ValueError("Versiones incompatibles de un documento.")
        kind = r["kind"]
        targets = series(r["targets"], 240, 1)
        if kind == "soil":
            group = dict(
                report=f.get("report", ""),
                cyclicBasis=f.get("cyclicBasis", ""),
                efficiency=f.get("efficiency"),
                blockDesignKN=f.get("blockDesignKN"),
                blockServiceKN=f.get("blockServiceKN"),
                authorized=r["authorize"],
            )
            if soil is not None and soil != group:
                raise ValueError(
                    "Los perfiles deben compartir informe, autorización y parámetros del grupo."
                )
            soil = group
            if not rows:
                raise ValueError("El estudio requiere estratos con espesor explícito.")
            code = f"Cloud-{i+1}"
            out["soil"]["profiles"][code] = rows
        for t in targets:
            if (kind, t) in seen or t not in (pile_ids if kind == "soil" else doc["supports"]):
                raise ValueError("Destino repetido o ajeno al encepado.")
            seen.add((kind, t))
            if kind == "soil":
                pile_ids[t]["profile"] = code
            else:
                per_support.setdefault(t, {})[kind] = (f, rows)
    if soil is not None:
        # No old layer or group capacity may fill a gap in another report.
        out["soil"].update(soil)
        profiles = out["soil"]["profiles"]
        for name, pile in pile_ids.items():
            if ("soil", name) not in seen:
                pile["profile"] = "Pendiente"
                profiles["Pendiente"] = [dict.fromkeys(LAYER)]
        out["soil"]["profiles"] = {p["profile"]: profiles[p["profile"]] for p in pile_ids.values()}
    for name, data in per_support.items():
        q = out["supports"][name]["cycle"]
        q["qualification"] = ""
        missing = []
        for k in ("test", "demand"):
            fields, rows = data.get(k, ({}, []))
            missing.extend(sorted(UNITS[k].keys() - fields.keys()))
            if not rows:
                missing.append("serie " + k)
        if missing:
            q["missing"] = missing
            continue
        test, blocks = data["test"]
        demand, history = data["demand"]
        detail = {"headMM", "penetrationMM", "fcMPa", "qualification"}
        q.update(
            source="file",
            **{k: test[k] for k in detail},
            demandSource=demand["demandSource"],
            requiredProtocol=demand["requiredProtocol"],
            bolt=dict(
                **{k: v for k, v in test.items() if k not in detail},
                slipLimitMM=demand["slipLimitMM"],
                test=blocks,
                demand=history,
            ),
        )
    return out
