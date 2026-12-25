"""Validated structural assignments. Positive ETABS gravity follows its native
direction, Tekla loads keep the local component and native magnitude."""

import json
import math


def label(value):
    return (
        isinstance(value, str)
        and 0 < len(value) <= 128
        and value.strip()
        and all(ord(c) >= 32 for c in value)
    )


def scalar(value, limit):
    return type(value) in (float, int) and abs(value) <= limit and math.isfinite(value)


def loads(items, host):
    if items is None:
        return []
    if not isinstance(items, list) or len(items) > 64:
        raise ValueError("Demasiadas cargas por barra")
    parsed = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Carga inválida")
        key = item.get("key")
        axis = item.get("axis")
        if (
            not label(key)
            or key.casefold() in parsed
            or not label(item.get("pattern"))
            or axis not in (("G", "Z") if host == "ETABS" else ("LX", "LY", "LZ"))
            or not scalar(item.get("value"), 1e7)
        ):
            raise ValueError("Carga repetida o inválida")
        parsed[key.casefold()] = dict(key=key, pattern=item["pattern"], axis=axis, value=item["value"])
    return sorted(parsed.values(), key=lambda x: x["key"])


def terms(items):
    if not isinstance(items, list) or len(items) > 1000:
        raise ValueError("Lista de combinaciones inválida")
    unique = {}
    for item in items:
        if (
            not isinstance(item, dict)
            or not label(item.get("combo"))
            or not label(item.get("caseName"))
            or not scalar(item.get("factor"), 100)
        ):
            raise ValueError("Término de combinación inválido")
        key = item["combo"].casefold(), item["caseName"].casefold()
        if key in unique:
            raise ValueError("Caso duplicado")
        unique[key] = dict(combo=item["combo"], caseName=item["caseName"], factor=item["factor"])
    return sorted(unique.values(), key=lambda x: (x["combo"], x["caseName"]))


def compatible_terms(a, b):
    return [(x["combo"], x["caseName"]) for x in a] == [(x["combo"], x["caseName"]) for x in b]


def load_match(a, b):
    return len(a) == len(b) and all(
        all(x[k] == y[k] for k in ("key", "pattern", "axis"))
        and math.isclose(x["value"], y["value"], abs_tol=1e-7, rel_tol=0)
        for x, y in zip(a, b)
    )


def change_state(base, local, remote, equal):
    if base is None:
        return "new"
    if equal(local, remote):
        return "same" if equal(base, remote) else "aligned"
    if equal(base, local):
        return "incoming"
    return "outgoing" if equal(base, remote) else "conflict"


def book_key(scope):
    # Blender 4.x limits custom property names to 63 bytes.
    return "lumora_terms_" + scope[:48]


def stored_book(scene, scope):
    entry = json.loads(scene.get(book_key(scope), "null"))
    if entry and entry["scope"] != scope:
        raise ValueError("Modelo distinto")
    return entry


def book(scene, scope, remote, source):

    if remote is None:
        return None
    stored = stored_book(scene, scope)
    base = terms(stored["base"]) if stored else None
    local = terms(stored["local"]) if stored else []
    peers = []
    for key in scene.keys():
        if not key.startswith("lumora_terms_") or key == book_key(scope):
            continue
        try:
            other = json.loads(scene[key])
            rows = terms(other["local"])
            if rows and (compatible_terms(remote, rows) or (source == "Tekla" and not remote)):
                peers.append(
                    dict(scope=other["scope"], source=other["source"], model=other["model"], terms=rows)
                )
        except (ValueError, TypeError, KeyError):
            continue
    return dict(
        native=remote,
        blender=local,
        peers=peers,
        state=change_state(base, local, remote, lambda a, b: a == b),
    )


def set_book(scene, scope, native, local, report):
    scene[book_key(scope)] = json.dumps(
        dict(
            scope=scope,
            source=report["source"],
            model=report["model"],
            base=terms(native),
            local=terms(local),
        ),
        allow_nan=False,
    )


def edit(row, source, donor, operation, value=None, key=None):
    new = dict(row)
    if operation == "load":
        if not scalar(value, 1e7) or not value or not any(x["key"] == key for x in row.get("loads", [])):
            raise ValueError("Selecciona una carga existente y un valor distinto de cero")
        new["loads"] = [dict(x, value=value) if x["key"] == key else x for x in row["loads"]]
    elif operation == "profile" and donor and donor["section"] and row["section"]:
        new.update(profile=donor["profile"], section=donor["section"])
        if source == "ETABS":
            new.update(material=donor["material"], overrideName=donor.get("overrideName"))
    elif operation == "material" and donor and donor.get("material") and row["section"]:
        new.update(material=donor["material"])
        if source == "ETABS":
            new["overrideName"] = donor["material"]
    else:
        raise ValueError("Selecciona una barra de referencia compatible")
    return new
