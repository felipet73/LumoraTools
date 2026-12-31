"""Project evidence for the physical heads and couplers in a concrete frame.

SI inputs: mm, mm², MPa and kN. Only reviewed snippets, never PDF bytes, are stored in the model.
A dated documentary check is separate from geometry and field inspection.
"""

from base64 import b64decode
from datetime import date
from hashlib import sha256
from io import StringIO
from math import isfinite, pi
import csv
import re

from . import steel_checks as checks
from .frame_exchange import encode
from .metal_cycle_sources import uid, text

SCHEMA = "lumora-nudos/1"
BASIS = "NEC-SE-HM 2015 · ACI 318S-14 18.2.7, 18.8, 25.4.4 y 25.5.7"
TYPES = ("cabeza", "acoplador")
KEYS = ("tipo", "fabricante", "referencia", "lote", "grado", "barraMM")
HEADERS = {
    "catalog": (
        *KEYS,
        "exteriorMM",
        "largoMM",
        "fyMPa",
        "fuMPa",
        "resistenciaKN",
        "areaNetaMM2",
        "calificacion",
    ),
    "test": (
        *KEYS,
        "informe",
        "laboratorio",
        "fecha",
        "validoHasta",
        "protocolo",
        "ciclos",
        "minKN",
        "maxKN",
        "residualKN",
        "deslizamientoMM",
        "resultado",
    ),
}
NUMERIC = {
    "barraMM",
    "exteriorMM",
    "largoMM",
    "fyMPa",
    "fuMPa",
    "resistenciaKN",
    "areaNetaMM2",
    "ciclos",
    "minKN",
    "maxKN",
    "residualKN",
    "deslizamientoMM",
}
CRITERIA = ("grado", "fuMPa", "protocolo", "ciclos", "minFy", "maxFy", "deslizamientoMM")
LIMIT = 256 * 1024


def require(ok):
    if not ok:
        raise ValueError("Datos o unidades no válidos en el expediente de nudos")


def number(x, field):
    require(type(x) in (float, int, str) and str(x).strip())
    v = float(str(x).strip().replace(",", "."))
    require(isfinite(v) and abs(v) <= 1e9)
    if field == "ciclos":
        require(v.is_integer())
    if field not in ("minKN", "maxKN", "minFy", "maxFy"):
        require(v >= 0)
    return v


def label(v):
    return text(v, 100).strip()


def criteria(raw):
    out = {k: label(raw[k]) if k in ("grado", "protocolo") else number(raw[k], k) for k in CRITERIA}
    require(
        out["ciclos"] >= 1
        and out["minFy"] < out["maxFy"]
        and out["maxFy"] > 0
        and out["fuMPa"] >= checks.FY
    )
    return out


def row(raw, kind):
    require(set(raw) == set(HEADERS[kind]) and all(v is not None for v in raw.values()))
    result = {}
    for k, v in raw.items():
        if not str(v).strip() and k not in KEYS:
            result[k] = None
        elif k in NUMERIC:
            result[k] = number(v, k)
        elif k in ("fecha", "validoHasta"):
            result[k] = date.fromisoformat(label(v)).isoformat()
        else:
            result[k] = label(v)
    require(result["tipo"] in TYPES and result["barraMM"] > 0)
    if kind == "test":
        require(result["informe"] and result["resultado"] in ("APTO", "NO APTO", None))
        if result["fecha"] and result["validoHasta"]:
            require(result["fecha"] <= result["validoHasta"])
        if result["minKN"] is not None and result["maxKN"] is not None:
            require(result["minKN"] < result["maxKN"])
    return result


def extraction(raw, kind):
    """Keep the AI transcription next to the reviewed value, never use it as the calculation input."""
    require(raw.get("reviewed") is True)
    values = raw["values"]
    require(isinstance(values, dict) and values and set(values) <= set(HEADERS[kind]))
    return dict(
        provider=label(raw["provider"]),
        model=label(raw["model"]),
        reviewed=True,
        values={
            k: dict(value="" if v["value"] == "" else label(v["value"]), quote=text(v["quote"], 180))
            for k, v in values.items()
        },
    )


def parse(project, context, files, rules):
    from . import joint_market

    require(isinstance(files, list) and 1 <= len(files) <= 12)
    info = dict(
        schema=SCHEMA,
        projectId=uid(project),
        contextId=uid(context),
        rules=criteria(rules),
        catalog=[],
        test=[],
    )
    ids = {}
    pages = set()
    for packet in files:
        f = packet["source"]
        kind = packet["kind"]
        name = text(f["name"], 300)
        is_market = kind == "market"
        require((kind in HEADERS or is_market) and type(f["version"]) is int and f["version"] >= 0)
        require(re.fullmatch("[a-f0-9]{64}", f["digest"]))
        source = dict(
            id=uid(f["id"]),
            version=f["version"],
            name=name,
            digest=f["digest"],
            folderId=text(f["folderId"], 200),
        )
        if is_market:
            require(name.lower().endswith(".csv") and f["shelf"] in joint_market.SHELVES)
            source["shelf"] = f["shelf"]
            info.setdefault("market", [])
        if name.lower().endswith(".csv"):
            require(source["id"] not in ids)
            data = b64decode(packet["content"], validate=True)
            require(0 < len(data) <= LIMIT and sha256(data).hexdigest() == source["digest"])
            reader = csv.DictReader(StringIO(data.decode("utf-8-sig")), delimiter=";", strict=True)
            require(reader.fieldnames == list(joint_market.COLUMNS if is_market else HEADERS[kind]))
            records = list(reader)
            location = "registro"
        else:
            require(
                name.lower().endswith(".pdf")
                and type(packet["page"]) is int
                and 1 <= packet["page"] <= 100000
            )
            require(ids.get(source["id"], source) == source)
            records = [packet["record"]]
            location = "página"
        ids[source["id"]] = source
        require(records and len(info[kind]) + len(records) <= 200)
        for i, record in enumerate(records, 1):
            try:
                entry = joint_market.quote(record) if is_market else row(record, kind)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"Revisa {name}, {location} {i if location=='registro' else packet['page']}"
                ) from exc
            if location == "página":
                key = (kind, source["id"], packet["page"], identity(entry), entry.get("informe"))
                require(key not in pages)
                pages.add(key)
                if "extraction" in packet:
                    entry["extraction"] = extraction(packet["extraction"], kind)
                    if "validoHasta" in entry["extraction"]["values"]:
                        require(entry.get("validoHasta"))
            info[kind].append(
                dict(
                    entry,
                    source=dict(
                        source, location=location, index=i if location == "registro" else packet["page"]
                    ),
                )
            )
    if "market" in info:
        joint_market.merge(info)
    require(info["catalog"])
    require(len(encode(info).encode()) <= 512 * 1024)
    return info


def identity(row):
    return tuple(row[k] for k in KEYS)


def key(kind, bar, outer, length):
    return f"{kind} · Ø{bar:g} · {outer:g} × {length:g} mm"


def device(role, bar, outer, length, quantity, fu=None):
    return dict(
        group=key(role, bar, outer, length),
        role=role,
        bar=bar,
        outer=outer,
        length=length,
        count=quantity,
        fu=fu,
    )


def compare(part, product, tests, rules, today):
    """Test all samples for this exact product/lot. Never pool cycles or select just the best."""
    failures = []
    missing = []

    def test(value, condition, reason):
        if value is None:
            missing.append(reason)
        elif not condition(value):
            failures.append(reason)

    d = part["bar"]
    area = pi * d * d / 4
    force = area * checks.FY / 1000
    required = area * max(1.25 * checks.FY, rules["fuMPa"]) / 1000
    head = product["tipo"] == "cabeza"
    for k, expected in (
        ("exteriorMM", part["outer"]),
        ("largoMM", part["length"]),
        ("grado", rules["grado"]),
        ("fyMPa", checks.FY),
        ("fuMPa", rules["fuMPa"]),
        ("calificacion", "ASTM A970" if head else "TIPO 2"),
    ):
        test(product[k], lambda x: x == expected, f"{k} requerido {expected}")
    if part.get("fu") and part["fu"] != rules["fuMPa"]:
        failures.append("fu del modelo distinto al del proyecto")
    if head:
        if d > 36:
            missing.append("Ø fuera del alcance del método")
        test(
            product["areaNetaMM2"],
            lambda a: 4 * area <= a <= pi * part["outer"] ** 2 / 4 - area + 1e-6,
            f"Área neta ≥ {4*area:.2f} mm² y compatible con la cabeza",
        )
    test(product["resistenciaKN"], lambda x: x >= required, f"Resistencia declarada ≥ {required:.2f} kN")
    if not tests:
        missing.append("Falta ensayo del mismo fabricante, referencia, grado, lote y diámetro")
    for sample in tests:

        def check(field, condition, reason):
            test(sample[field], condition, sample["informe"] + " · " + reason)

        check("laboratorio", bool, "laboratorio")
        check("fecha", lambda v: v <= today, "fecha del ensayo")
        if sample["validoHasta"] and sample["validoHasta"] < today:
            missing.append(sample["informe"] + " · renovar ensayo vencido")
        check("resultado", lambda v: v == "APTO", "dictamen favorable")
        check("protocolo", lambda v: v == rules["protocolo"], "protocolo " + rules["protocolo"])
        for k, limit, minimum in (
            ("ciclos", rules["ciclos"], True),
            ("minKN", rules["minFy"] * force, False),
            ("maxKN", rules["maxFy"] * force, True),
            ("residualKN", required, True),
            ("deslizamientoMM", rules["deslizamientoMM"], False),
        ):
            check(
                k,
                lambda v: v >= limit if minimum else v <= limit,
                f"{k} {'≥' if minimum else '≤'} {limit:.3f}",
            )
    return dict(
        state="FUERA" if failures else "REVISAR" if missing else "OK",
        failures=failures,
        missing=missing,
        requiredKN=required,
        product=product,
        tests=tests,
    )


def evaluate(library, rows, chosen=None, today=None):
    today = today or date.today().isoformat()
    chosen = chosen or {}
    unique = {}
    for r in rows:
        if x := r.get("device"):
            item = unique.setdefault(x["group"], dict(x, count=0, hosts=set()))
            item["count"] += x["count"]
            item["hosts"].add(r["host"])
            require(item["fu"] == x["fu"])
    tests = {}
    for record in library["test"]:
        tests.setdefault(identity(record), []).append(record)
    seen = set()
    for product in library["catalog"]:
        ident = identity(product)
        require(ident not in seen)
        seen.add(ident)
    result = []
    for group, part in sorted(unique.items()):
        part["hosts"] = sorted(part["hosts"])
        options = []
        for p in library["catalog"]:
            if p["tipo"] == part["role"] and p["barraMM"] == part["bar"]:
                item = compare(part, p, tests.get(identity(p), []), library["rules"], today)
                item["id"] = sha256(encode(identity(p)).encode()).hexdigest()
                options.append(item)
        valid = [opt for opt in options if opt["state"] == "OK"]
        selection = chosen.get(group)
        if selection is None and len(valid) == 1:
            selection = valid[0]["id"]
        selected = next((o for o in options if o["id"] == selection), None)
        if selection:
            require(selected is not None)
        result.append(
            dict(
                part,
                options=options,
                selected=selection,
                state=selected["state"] if selected else "REVISAR",
            )
        )
    require(set(chosen) <= set(unique))
    return result


def reference(doc):
    s = doc["source"]
    return f"{s['name']} v{s['version']} · {s['location']} {s['index']}"


def apply_checks(library, rows, studies):
    """Only a confirmed product assignment may replace a documentary warning."""
    groups = evaluate(library, rows, library["chosen"])
    by_key = {g["group"]: g for g in groups}
    for r in rows:
        if not (x := r.get("device")):
            continue
        g = by_key[x["group"]]
        selected = next((o for o in g["options"] if o["id"] == g["selected"]), None)
        if not selected:
            continue
        p = selected["product"]
        info = f"{p['fabricante']} {p['referencia']} · lote {p['lote']} · {reference(p)}"
        tests = " / ".join(t["informe"] + " · " + reference(t) for t in selected["tests"])
        details = ". ".join(selected["failures"] + selected["missing"])
        r.update(
            state=selected["state"],
            item=r["item"] + " · evidencia",
            source=BASIS,
            detail=f"{info}. Exigencia {selected['requiredKN']:.2f} kN. {tests} {details}".strip(),
        )
    # Assembly, concrete load transfer and field inspection remain independent of the test documents.
    for study in studies:
        targets = set(study["hosts"])
        affected = [
            r
            for r in rows
            if r.get("device") and r.get("support", r["host"]) in targets and r["state"] == "OK"
        ]
        if affected:
            rows.append(
                dict(
                    host=study["hosts"][0],
                    item="Inspección de dispositivos",
                    source=BASIS,
                    state="REVISAR",
                    detail="Confirmar lote instalado, roscas, montaje, cara de apoyo y confinamiento en "
                    + ", ".join(sorted({r.get("support", r["host"]) for r in affected}))
                    + ".",
                )
            )
        study["issues"] = [
            r.copy() for r in rows if r["state"] != "OK" and r.get("support", r["host"]) in targets
        ]
    return groups


def selected(group):
    return next((item for item in group["options"] if item["id"] == group["selected"]), None)


def report(model, cages, rows, studies):
    saved = model.get("jointLibrary")
    if not saved:
        return None
    if saved["revision"] != checks.fingerprint(model, cages):
        return dict(stale=True, groups=[])
    groups = apply_checks(saved, rows, studies)
    return dict(stale=False, groups=groups, asOf=saved["asOf"], supply=saved.get("supply"))


def ifc_properties(groups, role, db, diameter, length):
    kind = "acoplador" if role == "Acoplador" else "cabeza"
    group = groups.get(key(kind, db, diameter, round(length, 5)))
    item = selected(group) if group else None
    if not item:
        return {}
    p = item["product"]
    return dict(
        Fabricante=p["fabricante"],
        Referencia=p["referencia"],
        Lote=p["lote"],
        Grado=p["grado"],
        ControlDocumental=item["state"],
        Ficha=reference(p),
        Archivo=p["source"]["id"],
        VersionFicha=p["source"]["version"],
        HuellaFicha=p["source"]["digest"],
        ArchivosEnsayos=" / ".join(
            t["source"]["id"] + " · " + t["source"]["digest"] for t in item["tests"]
        ),
        Informes=" / ".join(t["informe"] + " · " + reference(t) for t in item["tests"]),
    )
