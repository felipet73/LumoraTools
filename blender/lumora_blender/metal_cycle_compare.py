"""Screen independent vendor dossiers against the same demand and as-modelled detail."""

from copy import deepcopy
from . import metal_cyclic as cycles
from .frame_exchange import encode

SHEET = {"manufacturer", "product", "grade", "diameterMM"}
TEST = {"testedManufacturer", "testedProduct", "lot", "report", "protocol", "test", "residualKN", "slipMM"}


def _trace(record):
    # The identity and the qualifying data must be traceable to the same
    # sheet and the same test respectively. Pages of one version may differ.
    refs = record["evidence"]["refs"]
    files = {}
    edits = set()
    for ref in refs:
        key = (ref["kind"], ref["id"], ref["version"], ref["digest"])
        for c in ref["citations"]:
            files.setdefault(key, set()).add(c["field"])
            if c["edited"]:
                edits.add(c["field"])
    issues = []
    for kind, required, title in (("sheet", SHEET, "ficha"), ("test", TEST, "ensayo")):
        groups = [fields for key, fields in files.items() if key[0] == kind]
        if not required.issubset(record) or not any(required <= fields for fields in groups):
            issues.append(
                "Verifica las citas de fabricante, referencia, grado y diámetro en la misma ficha."
                if kind == "sheet"
                else "Cita fabricante, referencia, lote, informe, protocolo, ciclos, resistencia residual y deslizamiento del mismo ensayo."
            )
        if len(groups) > 1:
            issues.append(
                "Comprueba las referencias. Hay más de un archivo de " + title + " para la misma pieza."
            )
    if not any("designKN" in fields for fields in files.values()):
        issues.append("Falta citar la resistencia de diseño por pieza.")
    return issues, len(edits)


def _demand(row, part):
    r = row[part]
    return (
        row["protocol"][part],
        r.get("demandSource", row["demandSource"]),
        r.get("requiredGrade"),
        r["slipLimitMM"],
        r["demand"],
    )


def _sleeve_study(base, sample, required_protocol):
    """A smaller or equal bounding cylinder may merit a new detailing study.
    Retain every bar, material, demand and test check. Never approve substitution.
    """
    spec = cycles.detail(base)["sleeve"]
    db = spec["diameterMM"]
    if (
        not spec["product"]
        or not spec["outerMM"]
        or not spec["lengthMM"]
        or sample["product"] == spec["product"]
        or not db + 1 <= sample["outerMM"] <= spec["outerMM"]
        or not 2 * db <= sample["lengthMM"] <= spec["lengthMM"]
    ):
        return False
    cited = {c["field"] for r in sample["evidence"]["refs"] if r["kind"] == "sheet" for c in r["citations"]}
    if not {"outerMM", "lengthMM"} <= cited:
        return False
    spec.update({field: sample[field] for field in ("product", "outerMM", "lengthMM")})
    audit = base["transfer"]["audit"]
    return not cycles.evaluate(sample, spec, required_protocol, audit["minimumKN"], 0)["issues"]


def compare(bases, project, records, changes):
    groups = {}
    for index, patch in enumerate(changes):
        part = patch["component"]
        source = patch["demandSource"]
        trial = dict(
            protocol={part: patch["requiredProtocol"]},
            demandSource=source,
            bolt=None,
            sleeve=None,
            detail="trial",
        )
        trial[part] = dict(patch["record"], demandSource=source)
        row = cycles.parse(
            encode(dict(schema=cycles.SCHEMA, project=project, supports={"trial": trial})), project
        )["trial"]
        sample = row[part]
        issues, edited = _trace(sample)
        for dest in patch["supports"]:
            name = dest["name"]
            row["detail"] = dest["detail"]
            c = cycles.review(deepcopy(bases[name]), {name: row}, project)
            if c["stale"]:
                raise ValueError("El detalle ha cambiado")
            check = c[part]
            key = (name, part)
            group = groups.setdefault(
                key, dict(name=name, component=part, options=[], issues=[], demand=_demand(row, part))
            )
            if len(group["options"]) >= 12 or len(groups) > 96:
                raise ValueError("Demasiadas alternativas")
            previous = records.get(name)
            if (
                previous
                and previous["detail"] == row["detail"]
                and previous[part]
                and _demand(previous, part) != _demand(row, part)
            ):
                group["issues"] = [
                    "La demanda guardada difiere. Revisa los requisitos del proyecto antes de comparar."
                ]
            if _demand(row, part) != group["demand"]:
                group["issues"] = [
                    "Las alternativas deben utilizar el mismo protocolo, fuente, historial, grado y límite de deslizamiento."
                ]
            errors = issues + check["issues"]
            group["options"].append(
                dict(
                    candidate=index,
                    issues=errors,
                    edits=edited,
                    utilization=check["utilization"],
                    slipRatio=check["slipRatio"],
                    testedCycles=check["testedCycles"],
                    demandCycles=check["demandCycles"],
                    redesign=part == "sleeve" and any("detalle · " in x for x in errors),
                    reviewOnly=part == "sleeve"
                    and not issues
                    and _sleeve_study(bases[name], sample, patch["requiredProtocol"]),
                )
            )
    for g in groups.values():
        del g["demand"]
    return list(groups.values())


def select(groups, changes, picks):
    """Only forward the chosen, eligible support/component pairs to the regular preview."""
    if not isinstance(picks, list) or not 1 <= len(picks) <= len(groups):
        raise ValueError("Selección inválida")
    lookup = {(g["name"], g["component"]): g for g in groups}
    selected = {}
    for pick in picks:
        name = pick["name"]
        i = pick["candidate"]
        g = lookup.pop((name, pick["component"]))
        if (
            type(i) is not int
            or g["issues"]
            or not any(o["candidate"] == i and not o["issues"] for o in g["options"])
        ):
            raise ValueError("Alternativa incompatible")
        selected.setdefault(i, set()).add(name)
    return [
        dict(c, supports=[d for d in c["supports"] if d["name"] in selected[i]])
        for i, c in enumerate(changes)
        if i in selected
    ]
