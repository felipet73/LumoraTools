"""Local, read-only member exchange for Tekla Structures and ETABS."""

import json
from . import member_actions as actions
from math import dist, isfinite, hypot

SCHEMA = "lumora.members/1"
LIMIT = 8 * 1024 * 1024
KEY = "lumora_member_source"


def packet(data):
    def text(v, limit):
        return isinstance(v, str) and v.strip() and len(v) <= limit and "\0" not in v

    def vector(v, n):
        return (
            isinstance(v, list)
            and len(v) == n
            and all(type(x) in (int, float) and abs(x) <= 1e10 and isfinite(x) for x in v)
        )

    if (
        not isinstance(data, dict)
        or data.get("schema") != SCHEMA
        or data.get("source") not in ("Tekla", "ETABS")
        or data.get("units") != "mm"
        or not text(data.get("model"), 256)
    ):
        raise ValueError("Usa un JSON de Lumora para Tekla o ETABS en milímetros.")
    rows = data.get("members")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
        raise ValueError("Se requieren de 1 a 5000 barras.")
    ids = set()
    result = []
    for row in rows:
        if (
            not isinstance(row, dict)
            or not text(row.get("id"), 128)
            or row["id"].casefold() in ids
            or not text(row.get("name"), 256)
            or not text(row.get("profile"), 256)
            or (row.get("material") not in (None, "") and not text(row["material"], 256))
        ):
            raise ValueError("Barra repetida o identificación inválida.")
        ids.add(row["id"].casefold())
        a, b = row.get("start"), row.get("end")
        if not vector(a, 3) or not vector(b, 3) or dist(a, b) < 1:
            raise ValueError("Coordenadas inválidas en " + row["name"])
        section, normal = row.get("section"), row.get("normal")
        if section is not None or normal is not None:
            if (
                not vector(section, 4)
                or min(section) <= 0
                or max(section) > 10000
                or section[0] <= 2 * section[3]
                or section[1] <= section[2]
                or not vector(normal, 3)
                or abs(hypot(*normal) - 1) > 1e-5
                or abs(sum((v - u) * n for u, v, n in zip(a, b, normal))) > 1e-5 * dist(a, b)
            ):
                raise ValueError("Revisa la sección I y los ejes de " + row["name"])
        result.append(
            {
                k: row.get(k)
                for k in ("id", "name", "profile", "material", "start", "end", "section", "normal")
            }
        )
        if row.get("sourceGroup") is not None:
            if not text(row["sourceGroup"], 256):
                raise ValueError("Fase o planta no válida")
            result[-1]["sourceGroup"] = row["sourceGroup"]
        if row.get("loads") is not None:
            result[-1]["loads"] = actions.loads(row["loads"], data["source"])
        if row.get("overrideName"):
            if data["source"] != "ETABS" or row["overrideName"] != row.get("material"):
                raise ValueError("Material sustituido incompatible")
            result[-1]["overrideName"] = row["overrideName"]
    return dict(schema=SCHEMA, units="mm", source=data["source"], model=data["model"], members=result)


def subset(records):
    if not records or not all(records):
        raise ValueError("Selecciona únicamente barras importadas de Tekla o ETABS.")
    header = None
    rows = []
    for raw in records:
        record = packet(json.loads(raw))
        members = record.pop("members")
        if len(members) != 1 or (header and header != record):
            raise ValueError("Selecciona barras de una sola aplicación y modelo.")
        header = record
        rows.extend(members)
    return packet(dict(header, members=rows))
