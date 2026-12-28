"""Read-only Lumora budget snapshot. Source estimates never enter these sums."""
from collections import defaultdict
import re

FORMAT = "lumora.room-costs/1"
COLUMNS = ("budgetCents", "materialCents", "stockCents", "otherCents")


MINUTES = ("laborMinutes", "equipmentMinutes")
COMPONENTS = ("laborCents", "equipmentCents", "expenseCents")


def _validate(row):
    for name in COLUMNS + COMPONENTS + MINUTES:
        value = row.get(name)
        if value is None and name != "budgetCents":
            continue
        if (type(value) is not int or abs(value) > 9007199254740991
                or (value < 0 and (name in COLUMNS[:3] + MINUTES or
                    (name == "otherCents" and row.get("laborCents") is None)))):
            raise ValueError("Importe no válido en centavos.")
    parts = [row.get(name) for name in COMPONENTS]
    if any(n is not None for n in parts):
        if None in parts or row.get("otherCents") not in (None, sum(parts)):
            raise ValueError("Los componentes no concilian con el subtotal.")


def summarize(doc, by="department"):
    if by not in ("department", "room", "line", "detail"):
        raise ValueError("Agrupación no válida.")
    if (doc.get("format") != FORMAT or not doc.get("budgetId") or not doc.get("modelId")
            or not isinstance(doc.get("rows"), list) or not 0 < len(doc["rows"]) <= 100000):
        raise ValueError("Elige una comparación de Presupuestos de Lumora.")
    assigned, sources, measurements = set(), {}, {}
    groups = defaultdict(list)
    room_units, unique = {}, set()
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
        _validate(row)
        rooms = row.get("rooms")
        if rooms is not None:
            if not isinstance(rooms, list) or not rooms:
                raise ValueError("Falta el reparto por habitación.")
            for part in rooms:
                rid = part["roomId"]
                if (not re.fullmatch(r"[0-3][0-9A-Za-z_$]{21}", rid) or not rid.strip("0")
                        or (mid, rid) in unique or room_units.setdefault(rid, unit) != unit
                        or (key[1] != "shared" and rid != gid)):
                    raise ValueError("Habitación repetida o ajena al origen.")
                unique.add((mid, rid))
                _validate(part)
            for name in COLUMNS + COMPONENTS + MINUTES:
                values = [p.get(name) for p in rooms]
                if (any((v is None) != (row.get(name) is None) for v in values)
                        or (row.get(name) is not None and sum(values) != row[name])):
                    raise ValueError("El reparto por habitación no concilia.")
        if by in ("department", "line"):
            groups[(unit, "", line if by == "line" else "")].append(row)
        else:
            for part in rooms or [row]:
                groups[(unit, part.get("roomId", ""), line if by == "detail" else "")].append(part)

    def total(rows, field):
        if any(r.get(field) is None for r in rows):
            return None
        return sum(r[field] for r in rows)

    result = []
    line_names = {r["lineId"]: r.get("line") or r["lineId"] for r in doc["rows"]}
    for (unit, room, line), rows in sorted(groups.items()):
        budget, materials, stock, other = (total(rows, key) for key in COLUMNS)
        actual = None if stock is None or other is None else stock + other
        label = [unit or "Sin asignar"]
        if by in ("room", "detail"):
            label.append(rows[0].get("room") or room or "Sin desglose")
        if line:
            label.append(line_names[line])
        result.append(dict(unit=unit if by == "department" else " · ".join(label),
                           laborMinutes=total(rows, MINUTES[0]), equipmentMinutes=total(rows, MINUTES[1]),
                           roomId=room, lineId=line, labor=total(rows, COMPONENTS[0]),
                           equipment=total(rows, COMPONENTS[1]), expense=total(rows, COMPONENTS[2]),
                           budget=budget, materials=materials, stock=stock, actual=actual,
                           delta=None if actual is None else actual-budget, count=len(rows)))
    return result
