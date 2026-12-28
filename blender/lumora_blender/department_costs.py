"""Read-only Lumora budget snapshot. Source estimates never enter these sums."""
from collections import defaultdict
import re

FORMAT = "lumora.room-costs/1"
COLUMNS = ("budgetCents", "materialCents", "stockCents", "otherCents")


def summarize(doc):
    if (doc.get("format") != FORMAT or not doc.get("budgetId") or not doc.get("modelId")
            or not isinstance(doc.get("rows"), list) or not 0 < len(doc["rows"]) <= 100000):
        raise ValueError("Elige una comparación de Presupuestos de Lumora.")
    assigned, sources, measurements = set(), {}, {}
    groups = defaultdict(list)
    for row in doc["rows"]:
        unit, gid = row["unit"], row["sourceId"]
        key = gid, row["concept"]
        mid, line = row["measurementId"], row["lineId"]
        if (not isinstance(unit, str) or unit != unit.strip() or len(unit)>160
                or not re.fullmatch(r"[0-3][0-9A-Za-z_$]{21}", gid) or not gid.strip("0")
                or key[1] not in ("floor","walls","ceiling","base","shared") or not mid or not line
                or (mid, unit) in assigned or sources.setdefault(key, mid) != mid
                or measurements.setdefault(mid,(key,line)) != (key,line)
                or (key[1] != "shared" and (mid, None) in assigned)):
            raise ValueError("Medición duplicada o vínculo de origen incorrecto.")
        assigned.add((mid,unit))
        assigned.add((mid,None))
        for name in COLUMNS:
            value = row.get(name)
            if value is None and name != "budgetCents":
                continue
            if type(value) is not int or not 0 <= value <= 9007199254740991:
                raise ValueError("Importe no válido en centavos.")
        groups[unit].append(row)

    def total(rows, field):
        if any(r.get(field) is None for r in rows):
            return None
        return sum(r[field] for r in rows)

    result = []
    for unit, rows in sorted(groups.items()):
        budget, materials, stock, other = (total(rows, key) for key in COLUMNS)
        actual = None if stock is None or other is None else stock + other
        result.append(dict(unit=unit, budget=budget, materials=materials, stock=stock, actual=actual,
                           delta=None if actual is None else actual-budget, count=len(rows)))
    return result
