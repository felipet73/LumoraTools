"""Revit's measured values are independent of mesh estimates and editable fields."""
import json
import math

KEY = "_lumora_revit_data"
MEASURES = {"Length": "Length", "Area": "Area", "Volume": "Volume", "Height": "Length",
            "Diameter": "Length", "RebarLength": "Length"}
_MESH_MEASURES = {"GrossSurfaceArea": "Area", "GrossVolume": "Volume"}


def valid(data):
    def text(v):
        return isinstance(v, str) and "\0" not in v

    def number(v):
        return type(v) in (int, float) and abs(v) <= 1e18

    if not isinstance(data, dict) or (data.get("level") is not None and not text(data["level"])):
        return False
    if data.get("ifcClass") is not None and not text(data["ifcClass"]):
        return False
    if data.get("elevationM") is not None and not number(data["elevationM"]):
        return False
    if type(data.get("omitted")) != int or data["omitted"] < 0:
        return False
    q = data.get("quantities")
    if not isinstance(q, dict) or not all(k in MEASURES and number(v) and v >= 0 for k,v in q.items()):
        return False
    for key in ("instance", "type", "originInstance", "originType"):
        group = data.get(key, [] if key.startswith("origin") else None)
        if not isinstance(group, list) or len(group) > 8192:
            return False
        for row in group:
            if not isinstance(row, dict) or type(row.get("readOnly")) != bool:
                return False
            if not all(text(row.get(k)) for k in ("id","name","raw","display","spec","unit")):
                return False
    return True


def read(obj):
    if not obj.get(KEY):
        return {}
    data = json.loads(obj[KEY])
    if not valid(data):
        raise ValueError("Metadatos de Revit inválidos")
    return data


def fields(rows):
    values = {}
    for row in rows:
        name = row["name"].strip()[:220] or "Parámetro"
        if name in values or name == "id":
            name += " · " + row["id"][:32]
        if name in values:
            raise ValueError("Identificadores de parámetros repetidos")
        values[name] = row["display"] or row["raw"]
    return values


def groups(f, item, *, existing):
    """Incoming values in IFC project units. Keep Revit and mesh quantities separate."""
    import ifcopenshell.util.unit as unit
    from . import ifc_identity

    data = item.get("revit_data") or {}
    values = item.get("properties", {})
    origin = ifc_identity.revit_fields(values)
    origin["Nivel"] = data.get("level") or item["storey"]
    if data.get("elevationM") is not None:
        origin["CotaNivel_m"] = float(data["elevationM"])
    if data.get("omitted"):
        origin["ParametrosOmitidos"] = data["omitted"]
    groups = {"Lumora_Revit": origin}
    if existing:
        groups["Lumora_Propiedades"] = values
        groups["Lumora_Sync"] = item.get("sync", {})
    for key, suffix in (("instance", "Instancia"), ("type", "Tipo")):
        groups["Revit_" + suffix] = fields(data.get(key, []))
    for key, suffix in (("originInstance", "Instancia"), ("originType", "Tipo")):
        if data.get(key):
            groups["Revit_Origen" + suffix] = fields(data[key])
    measured = {}
    for key, value in data.get("quantities", {}).items():
        kind = MEASURES[key]
        which = kind.upper()+"UNIT"
        scale = unit.calculate_unit_scale(f, which)
        if not unit.get_project_unit(f, which):
            scale = unit.calculate_unit_scale(f) ** {"Area":2, "Volume":3, "Length":1}[kind]
        measured[key] = float(value / scale)
    groups["Qto_Revit"] = measured
    return groups


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-10)
    return type(a) is type(b) and a == b


def fill(f, product, item, *, existing=False, baseline=None, problems=None):
    """Only write a delta against the last values we actually installed on this occurrence."""
    from ifcopenshell.api import pset
    import ifcopenshell.util.element as element

    groups_in = groups(f, item, existing=existing)
    groups_in.update(item.get("mesh_groups", {}))
    added = pending = 0
    if baseline is None:
        baseline = {}
    complete = item.get("revit_data") and not item["revit_data"].get("omitted")
    for name, props in groups_in.items():
        previous = baseline.get(name, {})
        if not props and not previous:
            continue
        quantity = name.startswith("Qto_")
        old = element.get_pset(product, name, should_inherit=False) or {}
        current = {k:v for k,v in old.items() if k != "id"}
        group = f.by_id(old["id"]) if old else None
        shared = group and len(element.get_elements_by_pset(group)) > 1
        # Absence in a legacy or partial packet does not mean deletion.
        retire = set()
        if name == "Qto_LumoraCantidades" or complete and name in {"Qto_Revit", "Revit_Instancia", "Revit_Tipo", "Lumora_Revit"}:
            retire = previous.keys() - props.keys()
        changes = {}
        for k in list(props) + sorted(retire):
            if k in current and k in props and same(current[k], props[k]):
                continue
            if k not in current and k in retire:
                previous.pop(k)
                continue
            # A removed local field is also an edit. A pre-existing manual
            # value is never adopted merely because it matches the first send.
            if (shared or (k in previous and (k not in current or not same(current[k], previous[k])))
                    or (k not in previous and k in current)):
                pending += 1
                if problems is not None and len(problems) < 3:
                    problems.append(f"{name} · {k}")
                continue
            changes[k] = props.get(k)
        if not changes:
            continue
        if group and current.keys() == changes.keys() and all(v is None for v in changes.values()):
            pset.remove_pset(f, product=product, pset=group)
        elif quantity:
            group = group or pset.add_qto(f, product=product, name=name)
            out = {k: None if v is None else f.create_entity("Ifc"+(MEASURES.get(k) or _MESH_MEASURES[k])+"Measure", v)
                   for k,v in changes.items()}
            pset.edit_qto(f, qto=group, properties=out)
        else:
            group = group or pset.add_pset(f, product=product, name=name)
            out = {k:f.createIfcText(v) if isinstance(v,str) else v for k,v in changes.items()}
            pset.edit_pset(f, pset=group, properties=out)
        for k,v in changes.items():
            if v is None:
                previous.pop(k, None)
            else:
                previous[k] = v
        baseline[name] = previous
        added += len(changes)
    return added, pending
