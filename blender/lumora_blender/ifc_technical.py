"""Lumora specifications and quality records. Pure data, no bpy dependencies."""

import datetime
import json
import math
import re

KEY = "_lumora_technical"
TYPE = "Pset_ManufacturerTypeInformation"
OCCURRENCE = "Pset_ManufacturerOccurrence"
FIELDS = {
    TYPE: {
        "Manufacturer",
        "ModelReference",
        "ModelLabel",
        "ArticleNumber",
        "GlobalTradeItemNumber",
        "ProductionYear",
    },
    OCCURRENCE: {"SerialNumber", "BarCode", "BatchReference", "AcquisitionDate"},
}
SECTIONS = {"IDENTITY", "SCOPE", "MATERIALS", "RESOURCES", "PROCEDURE", "ACCEPTANCE", "PAYMENT", "CUSTOM"}


def text(value, limit=255, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()) or "\0" in value:
        raise ValueError("TECHNICAL_INVALID")
    return value.strip()


def validate(sheet, classes):
    # Also used for files received from other users. Never interpret a script or path.
    if len(json.dumps(sheet, ensure_ascii=False, allow_nan=False)) > 600000:
        raise ValueError("TECHNICAL_INVALID")
    spec = sheet["spec"]
    if (
        sheet["category"] not in classes
        or len(sheet["parts"]) > 48
        or len(spec["sections"]) > 30
        or len(spec["quality"]) > 80
    ):
        raise ValueError("TECHNICAL_INVALID")
    text(sheet["discipline"], 120, True)
    text(spec["code"], 40, True)
    text(spec["title"], 300, True)
    text(spec["unit"], 20)
    text(spec["standard"], 40)
    for part in sheet["parts"]:
        if part["shape"] not in ("BOX", "CYLINDER", "SPHERE"):
            raise ValueError("TECHNICAL_INVALID")
        for k in ("center", "size"):
            if len(part[k]) != 3 or any(
                type(n) not in (int, float)
                or not math.isfinite(n)
                or abs(n) > 500
                or (k == "size" and n <= 0)
                for n in part[k]
            ):
                raise ValueError("TECHNICAL_INVALID")
    if not isinstance(sheet.get("notes"), list) or not isinstance(sheet.get("results"), dict):
        raise ValueError("TECHNICAL_INVALID")
    for note in sheet["notes"]:
        text(note, 400)
    manufacturer = set()
    for s in spec["sections"]:
        if s["key"] not in SECTIONS or len(s["properties"]) > 100:
            raise ValueError("TECHNICAL_INVALID")
        text(s["content"], 60000)
        names = set()
        for row in s["properties"]:
            name = text(row["name"], 120, True)
            group = text(row["group"], 120)
            key = group.casefold(), name.casefold()
            if key in names:
                raise ValueError("TECHNICAL_INVALID")
            names.add(key)
            text(row["unit"], 40)
            v = text(row["value"], 255 if group in FIELDS else 2000)
            if group in FIELDS:
                if name not in FIELDS[group] or name in manufacturer or row["type"] != "TEXT":
                    raise ValueError("TECHNICAL_INVALID")
                manufacturer.add(name)
                if name == "AcquisitionDate" and v and datetime.date.fromisoformat(v).isoformat() != v:
                    raise ValueError("TECHNICAL_INVALID")
            if (
                row["type"] not in ("TEXT", "BOOLEAN", "NUMBER")
                or (row["type"] == "NUMBER" and not re.fullmatch(r"-?\d{1,12}(?:\.\d{1,8})?", v))
                or (row["type"] == "BOOLEAN" and v not in ("true", "false"))
            ):
                raise ValueError("TECHNICAL_INVALID")
    tests = set()
    for q in spec["quality"]:
        key = text(q["id"], 64, True)
        if key in tests or q["stage"] not in ("BEFORE", "DURING", "ACCEPTANCE"):
            raise ValueError("TECHNICAL_INVALID")
        tests.add(key)
        text(q["test"], 1000, True)
        for k in ("criterion", "activity", "standard", "frequency", "responsible"):
            text(q[k], 500)
        if key in sheet["results"]:
            result = sheet["results"][key]
            if result["test"] != q["test"] or type(result["passed"]) is not bool:
                raise ValueError("TECHNICAL_INVALID")
            text(result["result"], 500)
            text(result["reference"], 200)
    if set(sheet["results"]) - tests:
        raise ValueError("TECHNICAL_INVALID")
    return sheet


def groups(sheet):
    spec = sheet["spec"]
    main = {
        "Especialidad": sheet["discipline"],
        "Código": spec["code"],
        "Denominación": spec["title"],
        "Unidad": spec["unit"],
        "Estándar": spec["standard"],
        "Versión": spec.get("version", 0),
    }
    result = {"Lumora_Especificacion": main}
    for i, s in enumerate(spec["sections"], 1):
        if s["content"]:
            main[f"{i}. {s['key']}"] = s["content"]
        for j, row in enumerate(s["properties"], 1):
            name, group, v = row["name"], row["group"], row["value"].strip()
            if group in FIELDS:
                if v:
                    result.setdefault(group, {})[name] = v
                continue
            key = f"{i}.{j} {group} · {name}"[:245]
            main[key] = (
                float(v) if row["type"] == "NUMBER" else (v == "true") if row["type"] == "BOOLEAN" else v
            )
            if row["unit"]:
                main[key + " · Ud"] = row["unit"]
    for i, q in enumerate(spec["quality"], 1):
        records = result.setdefault("Lumora_ControlCalidad", {})
        r = sheet["results"].get(q["id"])
        records[f"{i}. Estado"] = "Pendiente" if not r else "Cumple" if r["passed"] else "No cumple"
        for k, v in {**q, **(r or {})}.items():
            if k != "id" and v != "":
                records[f"{i}. {k}"] = v
    return result


def write(f, element, sheet):
    from ifcopenshell import api
    import ifcopenshell.util.element as elements

    for name, data in groups(sheet).items():
        # IFC4 allows type-driven overrides on occurrences. Never edit a shared
        # Bonsai type or modify sibling instances when only one piece was inspected.
        existing = elements.get_pset(element, name, should_inherit=False)
        if existing:
            pset = f.by_id(existing["id"])
            if len(elements.get_elements_by_pset(pset)) > 1:
                pset = api.pset.unshare_pset(f, products=[element], pset=pset)[0]
        else:
            pset = api.pset.add_pset(f, product=element, name=name)
        values = {
            k: f.createIfcText(v) if isinstance(v, str) and len(v) > 255 else v for k, v in data.items()
        }
        api.pset.edit_pset(f, pset=pset, properties=values)
