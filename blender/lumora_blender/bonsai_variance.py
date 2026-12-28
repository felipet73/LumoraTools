"""Read the product ledger of a Lumora tracking revision, without Blender state."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import json

MODES = {
    "USE_PLAN": ("Ejecutado", "Planificado"),
    "USE_BUDGET": ("Ejecutado", "Presupuestado"),
    "PLAN_BUDGET": ("Planificado", "Presupuestado"),
}
# Linear RGB, shared by the solid view and the legend.
PALETTE = {
    "HIGH": ("Por encima", (0.94, 0.054, 0.045)),
    "OK": ("En tolerancia", (0.025, 0.62, 0.22)),
    "LOW": ("Por debajo", (0.03, 0.32, 0.99)),
    "MIXED": ("Ambos sentidos", (1.0, 0.42, 0.02)),
    "UNKNOWN": ("Faltan datos", (0.24, 0.24, 0.27)),
    "OTHER": ("Fuera del filtro", (0.75, 0.76, 0.8)),
}


def number(raw):
    try:
        n = Decimal(str(raw))
        if n.is_finite() and abs(n) < Decimal("1e32"):
            return n
    except InvalidOperation:
        pass
    return None


def delta(row, mode):
    value, base = (number(row.get(k)) for k in MODES[mode])
    if value is None or base is None:
        return None, None
    diff = value - base
    return diff, 100 * diff / abs(base) if base else None


def status(row, mode, tolerance):
    diff, percent = delta(row, mode)
    if diff is None:
        return "UNKNOWN"
    if not diff or (percent is not None and abs(percent) <= Decimal(str(tolerance))):
        return "OK"
    return "HIGH" if diff > 0 else "LOW"


def classify(rows, mode, tolerance):
    """Compare each resource in its own units. Opposite deviations never cancel."""
    states = {status(row, mode, tolerance) for row in rows}
    if not states:
        return "OTHER"
    if "HIGH" in states and "LOW" in states:
        return "MIXED"
    for state in ("HIGH", "LOW", "UNKNOWN", "OK"):
        if state in states:
            return state


def matches(row, query):
    return not query or query.strip().casefold() in row["_search"]


def movements(row):
    try:
        entries = json.loads(row.get("Movimientos") or "[]")
        if isinstance(entries, list) and all(isinstance(m, dict) for m in entries):
            return entries
    except (ValueError, TypeError, RecursionError):
        pass
    return None


def _fields(pset):
    return {p.Name: p.NominalValue.wrappedValue for p in pset.HasProperties
            if p.is_a("IfcPropertySingleValue") and p.NominalValue is not None}


def read(file):
    """Use 0.208+ manifest identities, never line/task/resource copies of uses.

    One IFC may contain more than one context or schedule. Keep revisions
    distinct even when the same product is tracked in several schedules.
    """
    groups = {}
    for rel in file.by_type("IfcRelDeclares"):
        if rel.Name != "Lumora · seguimiento" or not any(
            getattr(o, "ObjectType", None) == "Lumora_Bodega" for o in rel.RelatedDefinitions
        ):
            continue
        try:
            index = json.loads(rel.Description)["index"]
            for guid, (key, _) in index.items():
                if isinstance(key, list) and len(key) == 5 and key[3] == "element":
                    groups[guid] = (rel.GlobalId, key[4])
        except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as exc:
            raise ValueError("Índice de Bodega dañado. Sincroniza de nuevo el IFC.") from exc

    reports = {}
    for pset in file.by_type("IfcPropertySet"):
        if not (pset.Name or "").startswith("Lumora_Bodega · "):
            continue
        group = groups.get(pset.GlobalId)
        if groups and not group:
            continue
        row = _fields(pset)
        if not row.get("CronogramaId") or not row.get("RubroId"):
            continue
        # Some IFC writers omit IfcRelDeclares. Retain only explicit product
        # assignments and separate schedules and cutoffs in that case.
        key = group[0] if group else "ifc:" + str(row["CronogramaId"]) + "/" + str(row.get("Corte"))
        for link in pset.DefinesOccurrence:
            for product in link.RelatedObjects:
                if not product.is_a("IfcProduct") or (group and product.GlobalId != group[1]):
                    continue
                label = f"{row.get('Cronograma') or row['CronogramaId']} · {row.get('Corte') or 'Total'}"
                report = reports.setdefault(key, {"label": label, "rows": defaultdict(list)})
                row = row.copy()
                if product.is_a("IfcSpace"):
                    row["_unit"] = next((r.RelatingGroup.Name for r in product.HasAssignments
                        if r.is_a("IfcRelAssignsToGroup") and r.RelatingGroup.is_a("IfcZone")
                        and r.RelatingGroup.ObjectType == "Lumora.Department"), "") or ""
                row["_search"] = " ".join(str(row.get(field, "")) for field in
                                          ("Codigo", "Recurso", "Rubro", "Presupuesto", "Unidad", "_unit")).casefold()
                report["rows"][product.GlobalId].append(row)
    for report in reports.values():
        for rows in report["rows"].values():
            rows.sort(key=lambda r: (str(r.get("Rubro")), str(r.get("Codigo")), str(r.get("Recurso"))))
    return reports
