"""Apply approved BIM parameter batches only to unique IFC occurrences in the active scene."""
import json
import unicodedata
from hashlib import sha256

import bpy

from . import bim, ifc_identity, revit_link
from .link import LinkError

UNITS = {"": "", "mm": "length", "cm": "length", "m": "length", "m²": "area",
         "m³": "volume", "kg": "mass", "t": "mass"}


def normalized(key):
    return unicodedata.normalize("NFC", key).upper()


def descriptor(field, type_key=None):
    result = dict(scope=field.get("scope", "instance"), unit=field.get("unit", ""), kind=field["kind"])
    if type_key and result["scope"] == "type":
        result["typeKey"] = type_key
    return result


def metadata(obj):
    """Keep scope and unit alongside scalar properties when exporting the IFC."""
    edits = bim.edits(obj)
    fields = []
    key = obj.get("Revit.TypeId", "")
    for name, spec in edits.get("definitions", {}).items():
        if name not in edits.get("props", {}):
            continue
        value = edits["props"][name]
        fields.append(dict(name=name, kind=spec["kind"], scope=spec["scope"], unit=spec["unit"],
                           value=str(value).lower() if isinstance(value, bool) else str(value)))
        key = key or spec.get("typeKey", "")
    out = {}
    if key:
        out["IdTipo"] = key
    if fields:
        out["Campos"] = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
    if obj.get(revit_link.DOCUMENT):
        out["Documento"] = obj[revit_link.DOCUMENT]
    return out


def plan(package):
    from .scene import _bonsai_file
    if not isinstance(package, dict) or package.get("format") != "lumora.bim-parameters/1":
        raise LinkError("BIM_INVALID")
    changes = package.get("changes")
    if not isinstance(changes, list) or not 0 < len(changes) <= 50000 or bpy.context.mode != "OBJECT":
        raise LinkError("BIM_INVALID")
    doc = package.get("document")
    tool, _ = _bonsai_file()
    lookup = {}
    groups = {}
    owners = {}
    ambiguous = set()
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or (doc and obj.get(revit_link.DOCUMENT) not in (None, doc)):
            continue
        entity = bim.linked_entity(obj, tool)
        guid = getattr(entity, "GlobalId", None) or obj.get(ifc_identity.KEY) or ifc_identity.source_id(obj)
        if not ifc_identity.valid(guid):
            continue
        if guid in lookup:
            ambiguous.update((lookup[guid], obj))
            lookup[guid] = None
        else:
            lookup[guid] = obj
        key = obj.get("Revit.TypeId")
        if not key and entity:
            from ifcopenshell.util.element import get_type
            native = get_type(entity)
            if native:
                key = "ifc:" + native.GlobalId
        if isinstance(key, str) and key:
            groups.setdefault(key, []).append(obj)
            owners[obj] = key
    expanded = set()
    pending, seen, types = {}, set(), {}
    definitions = {}
    for row in changes:
        if not isinstance(row, dict) or not ifc_identity.valid(row.get("guid")):
            raise LinkError("BIM_INVALID")
        obj = lookup.get(row["guid"])
        if obj is None:
            raise LinkError("BIM_IDENTITY")
        field = row.get("field")
        value = next(iter(revit_link._custom_values([field]).values()))
        name = field["name"]
        tag = normalized(name)
        if (obj, tag) in seen:
            raise LinkError("BIM_DUPLICATE")
        seen.add((obj, tag))
        key = row.get("typeKey")
        spec = descriptor(field, key)
        signature = (spec["kind"], spec["scope"], UNITS[spec["unit"]])
        if definitions.setdefault(tag, signature) != signature:
            raise LinkError("BIM_CONFLICT")
        targets = [obj]
        if spec["scope"] == "type":
            if not isinstance(key, str) or not 0 < len(key) <= 255:
                raise LinkError("BIM_IDENTITY")
            if obj in owners and owners[obj].partition(":")[0] == key.partition(":")[0] and owners[obj] != key:
                raise LinkError("BIM_IDENTITY")
            prior = types.setdefault((key, tag), (value, spec))
            if prior != (value, spec):
                raise LinkError("BIM_CONFLICT")
            if key in groups and owners.get(obj) == key:
                if (key, tag) in expanded:
                    continue
                targets = groups[key]
                expanded.add((key, tag))
        for target in targets:
            if target in ambiguous:
                raise LinkError("BIM_IDENTITY")
            if target.library or not getattr(target, "is_editable", True):
                raise LinkError("BIM_READONLY")
            if target not in pending:
                pending[target] = bim.edits(target)
            data = pending[target]
            props = data.setdefault("props", {})
            defs = data.setdefault("definitions", {})
            matches = [k for k in set(props) | set(target.keys()) if normalized(k) == tag]
            if len(matches)>1 or (matches and matches[0] not in props):
                raise LinkError("BIM_CONFLICT")
            saved = matches[0] if matches else name
            old = defs.get(saved)
            if saved in props and not old:
                kind = {str:"text", bool:"boolean", int:"integer", float:"number"}[type(props[saved])]
                old = descriptor({"kind":kind})
            if old and (old["kind"] != spec["kind"] or old["scope"] != spec["scope"] or
                        UNITS[old["unit"]] != UNITS[spec["unit"]]):
                raise LinkError("BIM_CONFLICT")
            props[saved], defs[saved] = value, spec
            if len(defs)>128:
                raise LinkError("BIM_INVALID")
    edits = []
    for obj, data in pending.items():
        if data != bim.edits(obj):
            edits.append((obj, obj.get(bim._KEY), json.dumps(data, ensure_ascii=False, allow_nan=False)))
    return edits


def sync(message):
    edits = plan(message.get("package"))
    snapshot = [(o.as_pointer(), before, after) for o, before, after in edits]
    token = sha256(json.dumps([message["package"], snapshot], sort_keys=True).encode()).hexdigest()
    if message.get("confirm") is not None:
        if message["confirm"] != token:
            raise LinkError("BIM_STALE")
        try:
            for obj, _, after in edits:
                obj[bim._KEY] = after
        except Exception:
            for obj, before, _ in edits:
                if before is None:
                    obj.pop(bim._KEY, None)
                else:
                    obj[bim._KEY] = before
            raise
    return {"count": len(edits), "token": token}
