"""Reviewable native edits from the live IFC. No file writes while taking a snapshot."""
import json

from . import bonsai_sync, revit_ifc_data, revit_link as link
from .link import LinkError

ACTION = "lumora.blender.revitTransfer14"


def scalar(v):
    return str(v).lower() if type(v) is bool else str(v)


def source(tool, f, obj, document):
    """Never allocate a new Blender identity for a detached Revit occurrence."""
    if not f or not tool:
        return None
    from ifcopenshell.util.element import get_pset
    entity = tool.Ifc.get_entity(obj)
    if not entity or not entity.is_a("IfcElement"):
        return None
    origin = get_pset(entity, "Lumora_Sync", should_inherit=False) or {}
    if origin.get("Elemento"):
        if (origin["Elemento"] != obj.get(link.IDENTITY) or origin.get("Documento") != document
                or tool.Ifc.get_object(entity) != obj):
            raise LinkError("REVIT_STALE")
    return entity


def _properties(obj, entity, state, piece, problems):
    from ifcopenshell.util.element import get_pset
    base = state["fields"]
    data = revit_ifc_data.read(obj)
    confirmed = state.get("confirmed", {}) if state.get("confirmedSource") == link.fingerprint(data) else {}
    result = []
    for name, kind in (("Revit_Instancia", "instance"), ("Revit_Tipo", "type")):
        rows = data.get(kind, [])
        keys = revit_ifc_data.fields(rows)
        now = get_pset(entity, name, should_inherit=False) or {}
        for key, row in zip(keys, rows):
            if key not in base.get(name, {}):
                continue
            before = base[name][key]
            if now.get(key) == before:
                continue
            if row["readOnly"] or not isinstance(now.get(key), (str, int, float)):
                problems.append(f"Revisa {name} · {key} (solo lectura o ausente)")
                continue
            raw = confirmed.get(kind, {}).get(row["id"], row["raw"])
            result.append(dict(scope=kind, key=key, id=row["id"], name=row["name"],
                               spec=row["spec"], raw=raw, value=scalar(now[key]), unit=row["unit"]))

    # Explicitly managed custom fields only. Do not copy arbitrary internal IFC sets.
    original = base.get("Lumora_Propiedades", {})
    live = get_pset(entity, "Lumora_Propiedades", should_inherit=False) or {}
    fields = {field["name"]:field for field in piece.pop("customParameters", [])}
    source = state.get("customSource", original)
    changed = {k:v for k,v in fields.items() if k not in source or scalar(source[k]) != v["value"]}
    from_ifc = []
    for key, value in live.items():
        if key == "id" or not link._parameter_name(key) or value == original.get(key):
            continue
        kind = {str:"text", int:"integer", bool:"boolean", float:"number"}.get(type(value))
        if not kind or (key in changed and changed[key]["value"] != scalar(value)):
            problems.append(f"Conflicto de propiedad · {key}")
            continue
        spec = fields.get(key, dict(name=key, kind=kind, scope="instance"))
        if spec.get("scope") == "type":
            problems.append(f"Edita el tipo en Revit_Tipo · {key}")
            continue
        changed[key] = dict(spec, value=scalar(value))
        from_ifc.append(key)
    if any(v.get("scope") == "type" for v in changed.values()):
        problems.append("Edita los valores de tipo en Revit_Tipo")
    if any(v["name"] in changed for v in result):
        problems.append("Se editó el mismo campo en Revit y Lumora_Propiedades")
    if changed:
        try:
            link._custom_values(list(changed.values()))
        except LinkError:
            problems.append("Revisa los valores o unidades de Lumora_Propiedades")
        else:
            piece["customParameters"] = list(changed.values())
    piece.pop("parametersOnly", None)
    return result, from_ifc


def attach(obj, entity, f, project, piece, document, scale):
    if not obj.get(bonsai_sync.KEY):
        return
    state = json.loads(obj[bonsai_sync.KEY])
    if (not entity or not project or project != state.get("project") or entity.GlobalId != state.get("guid")
            or state.get("source") != [document, piece["id"]] or not piece.get("revision")):
        raise LinkError("REVIT_STALE")
    from ifcopenshell.util.element import get_container
    level = get_container(entity, ifc_class="IfcBuildingStorey")
    problems = []
    fields, custom_ifc = _properties(obj, entity, state, piece, problems)
    change = dict(project=project, guid=entity.GlobalId, fields=fields, customIfc=custom_ifc)
    expected = state.get("category") or obj.get("ifc_class")
    if expected == "IfcFurnishingElement":
        expected = "IfcFurniture"
    if entity.is_a() != expected:
        change["category"] = entity.is_a()
    old_level = state.get("level")
    if level and level.Name and (bonsai_sync.storey(level) != old_level if old_level else level.Name != obj.get("ifc_storey")):
        change.update(level=level.Name, storeyGuid=level.GlobalId)
        if level.Elevation is not None:
            import ifcopenshell.util.unit
            change["elevationM"] = level.Elevation * ifcopenshell.util.unit.calculate_unit_scale(f)
    elif not level and old_level:
        problems.append("Falta el piso de Bonsai")
    if obj.modifiers or obj.constraints or obj.parent or obj.data.shape_keys:
        problems.append("Revisa los modificadores o restricciones antes de devolver la pieza")

    mesh, origin = bonsai_sync.frame(obj, scale)
    signature = bonsai_sync.shape(obj)
    geometry = signature != state.get("shape") if state.get("shape") else bool(piece.get("edited"))
    if geometry and state.get("mesh") == mesh:
        move = [round(x-y, 7) for x,y in zip(origin,state["origin"])]
        if any(abs(x)>1e-7 for x in move):
            change["move"] = move
        else:
            geometry = False
    if geometry:
        change.update(shape=signature, mesh=mesh, origin=origin)
    if not (geometry or fields or change.get("category") or change.get("level") or problems or piece.get("customParameters")):
        return
    if problems:
        # Incompatible edits stay visible as one protected review row.
        piece.pop("customParameters", None)
        change["customIfc"] = []
        change["issue"] = " · ".join(problems[:3])[:500]
    piece["bonsai"] = change
    piece["edited"] = True


def receipt(obj, document, key, row):
    """Advance only values echoed by the committed native transaction, never today's live values."""
    delta = row.get("bonsai")
    if not delta:
        return None
    state = json.loads(obj.get(bonsai_sync.KEY,"{}"))
    if (not isinstance(delta, dict) or state.get("source") != [document, key]
            or state.get("guid") != delta.get("guid") or state.get("project") != delta.get("project")):
        raise LinkError("REVIT_STALE")
    if delta.get("category"):
        state["category"] = delta["category"]
    if delta.get("level"):
        state["level"] = [delta["storeyGuid"], delta["level"]]
    if delta.get("shape"):
        state.update({k:delta[k] for k in ("mesh","origin","shape")})
    source = link.fingerprint(revit_ifc_data.read(obj))
    if state.get("confirmedSource") != source:
        state.update(confirmed={}, confirmedSource=source)
    for v in delta["fields"]:
        name = {"instance":"Revit_Instancia","type":"Revit_Tipo"}[v["scope"]]
        state["fields"][name][v["key"]] = v["value"]
        state.setdefault("confirmed", {}).setdefault(v["scope"], {})[v["id"]] = v["raw"]
    if row.get("bonsaiCustom"):
        values = link._custom_values(row["bonsaiCustom"])
        original = state["fields"].setdefault("Lumora_Propiedades", {})
        local = state.setdefault("customSource", dict(original))
        for k,v in values.items():
            if k in delta.get("customIfc", []):
                original[k] = v
            else:
                local[k] = v
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
