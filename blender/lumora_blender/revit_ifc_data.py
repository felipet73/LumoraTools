"""Revit's measured values are independent of mesh estimates and editable fields."""
import json
import math

KEY = "_lumora_revit_data"
MEASURES = {"Length": "Length", "Area": "Area", "Volume": "Volume", "Height": "Length",
            "Diameter": "Length", "RebarLength": "Length"}


def valid(data):
    def text(v):
        return isinstance(v, str) and "\0" not in v

    def number(v):
        return type(v) in (int, float) and abs(v) <= 1e18

    if not isinstance(data, dict) or (data.get("level") is not None and not text(data["level"])):
        return False
    if data.get("elevationM") is not None and not number(data["elevationM"]):
        return False
    if type(data.get("omitted")) != int or data["omitted"] < 0:
        return False
    q = data.get("quantities")
    if not isinstance(q, dict) or not all(k in MEASURES and number(v) and v >= 0 for k,v in q.items()):
        return False
    for key in ("instance", "type"):
        group = data.get(key)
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


def fill(f, product, item, *, existing=False):
    """Never replace a local property, a type binding or a shared set."""
    from ifcopenshell.api import pset
    import ifcopenshell.util.element as element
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
    added = pending = 0
    for name, props in groups.items():
        if not props:
            continue
        old = element.get_pset(product, name, should_inherit=False) or {}
        missing = {k:v for k,v in props.items() if k not in old}
        pending += sum(k in old and old[k] != v for k,v in props.items())
        if not missing:
            continue
        group = f.by_id(old["id"]) if old else pset.add_pset(f, product=product, name=name)
        if old and len(element.get_elements_by_pset(group)) > 1:
            pending += len(missing)
            continue
        out = {k:f.createIfcText(v) if isinstance(v,str) else v for k,v in missing.items()}
        added += len(out)
        pset.edit_pset(f, pset=group, properties=out)
    q = data.get("quantities", {})
    if q:
        name = "Qto_Revit"
        old = element.get_pset(product, name, should_inherit=False) or {}
        out = {}
        for key,value in q.items():
            kind = MEASURES[key]
            which = kind.upper()+"UNIT"
            scale = unit.calculate_unit_scale(f, which)
            if not unit.get_project_unit(f, which):
                scale = unit.calculate_unit_scale(f) ** {"Area":2,"Volume":3,"Length":1}[kind]
            number = value / scale
            if key in old:
                pending += not isinstance(old[key], (int,float)) or not math.isclose(old[key], number, abs_tol=1e-8)
            else:
                out[key] = f.create_entity("Ifc"+kind+"Measure", float(number))
        if out:
            group = f.by_id(old["id"]) if old else pset.add_qto(f, product=product, name=name)
            if old and len(element.get_elements_by_pset(group)) > 1:
                pending += len(out)
            else:
                added += len(out)
                pset.edit_qto(f, qto=group, properties=out)
    return added, pending
