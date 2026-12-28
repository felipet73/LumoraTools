"""Room finishes are faces. A shared physical source has exactly one GlobalId."""
from decimal import Decimal, ROUND_HALF_UP
import re

FIELDS = ("floor", "ceiling", "walls", "base")
KINDS = {"wall": "Muro", "slab": "Losa", "mep": "Instalación"}


def rounded(value):
    return float(Decimal(str(value)).quantize(Decimal(".001"), rounding=ROUND_HALF_UP))


def scaled(value, scale=1000):
    if type(value) not in (float, int):
        raise ValueError("Usa cantidades y costos numéricos")
    n = Decimal(str(value)) * scale
    if not n.is_finite() or not 0 <= n <= 10**12 or n != n.to_integral_value():
        raise ValueError("Revisa cantidades (3 decimales) y costos (2 decimales)")
    return int(n)


def split(amount, weights):
    """Largest remainders, breaking ties by smallest room GlobalId."""
    divisor = sum(w for w, _ in weights.values())
    result = {}
    rank = []
    for unit, (weight, first) in weights.items():
        q, r = divmod(amount * weight, divisor)
        result[unit] = q
        rank.append((-r, first, unit))
    for _, _, unit in sorted(rank)[:amount - sum(result.values())]:
        result[unit] += 1
    return result


def calculate(rooms, data):
    by_id = {r["id"]:r for r in rooms}
    if len(by_id) != len(rooms):
        raise ValueError("Habitación repetida")
    finishes, shared, amounts, allocations = [], [], {}, []
    if not all(isinstance(data.get(k),list) and len(data[k])<=50000 for k in ("finishes","shared")):
        raise ValueError("Cuadro de mediciones incompleto o demasiado grande")
    for r in data["finishes"]:
        gid = r["id"]
        if gid in amounts or gid not in by_id:
            raise ValueError("Acabados duplicados o sin habitación")
        values = {k: scaled(r[k]) if r.get(k) is not None else None for k in FIELDS}
        edits = r.get("overrides", [])
        if not isinstance(edits,list) or not all(key in FIELDS for key in edits):
            raise ValueError("Revisa las medidas corregidas de la habitación")
        amounts[gid] = values
        finishes.append(dict(id=gid,method=str(r.get("method") or "Cuadro")[:160],
                             **{k:v/1000 if v is not None else None for k,v in values.items()}))
        if edits:
            finishes[-1]["overrides"] = [key for key in FIELDS if key in edits]
    seen = set()
    for item in data["shared"]:
        gid, basis = item["id"], item["basis"]
        if (not re.fullmatch(r"[0-3][0-9A-Za-z_$]{21}",gid) or not gid.strip("0") or
            gid in by_id or gid in seen or item["kind"] not in KINDS or basis not in ("area","equal")
            or item["uom"] not in ("m","m²","m³","u") or not isinstance(item["rooms"],list)):
            raise ValueError("Revisa el identificador único y la base del elemento compartido · "+gid)
        seen.add(gid)
        ids = sorted(set(item["rooms"]))
        if any(key not in by_id for key in ids):
            raise ValueError("El reparto contiene una habitación ajena al cuadro")
        qty = scaled(item["quantity"])
        cost = scaled(item["cost"],100) if item.get("cost") is not None else None
        weights = {}
        for key in ids:
            unit = by_id[key]["unit"]
            weight = 1 if basis=="equal" else amounts.get(key,{}).get("floor")
            if not weight:
                weights = {}
                break
            prior, first = weights.get(unit,(0,key))
            weights[unit] = (1 if basis=="equal" else prior+weight,first)
        if not weights:
            weights = {"": (1,"")}
        quantities = split(qty,weights)
        costs = split(cost,weights) if cost is not None else {}
        for unit in weights:
            allocations.append(dict(id=gid,unit=unit,quantity=quantities[unit]/1000,
                                    cost=costs[unit]/100 if unit in costs else None))
        shared.append(dict(id=gid,kind=item["kind"],name=str(item.get("name") or gid)[:160],
                           basis=basis,rooms=ids,quantity=qty/1000,uom=item["uom"],
                           cost=cost/100 if cost is not None else None))
    return dict(finishes=finishes,shared=shared,allocations=allocations)


def csv_rows(packet):
    data = packet["takeoff"]
    yield ["Departamento","Habitación","Elemento","GlobalId","Unidad","Cantidad","Costo USD","Base"]
    rooms = {r["id"]:r for r in packet["rooms"]}
    for finish in data["finishes"]:
        r = rooms[finish["id"]]
        for key, label in zip(FIELDS,("Piso","Cielo","Paredes","Rodapié")):
            yield [r["unit"],r["number"],label,r["id"],"m" if key=="base" else "m²",finish[key],None,finish["method"]]
    sources = {s["id"]:s for s in data["shared"]}
    for part in data["allocations"]:
        s=sources[part["id"]]
        yield [part["unit"] or "Sin asignar","",KINDS[s["kind"]]+" · "+s["name"],s["id"],
               s["uom"],part["quantity"],part["cost"],"Área" if s["basis"]=="area" else "Igual"]
