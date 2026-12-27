"""Read-only floor recognition and checked, reversible reinforcement drafts."""
import json
import re
from uuid import uuid4

from . import bim, guided_rebar as specs, rebar_panel as bars, scene_edit as edit
from .scene import _bonsai_file

LABEL = {**bars.steel.ROLE, "IfcWall": "Muro de corte"}
LEVEL = re.compile(r"\b(nivel|planta|piso|level|storey|floor|sótano|cubierta|cimentación)\b", re.I)
NON_RC = re.compile(r"\b(steel|acero|madera|timber|wood|metal|metálic[oa]|aluminio|aluminum)\b", re.I)
ERRORS = (ValueError, KeyError, TypeError, RuntimeError, ReferenceError, OverflowError)


def identity(ctx):
    return edit._uid(ctx.scene), ctx.view_layer.as_pointer(), edit._unit(ctx)


def metadata(obj, tool):
    entity = bim.linked_entity(obj, tool)
    kind, level = bim.metadata(obj, entity, fallback=False)
    if not level:
        level = next((c.name for c in obj.users_collection if LEVEL.search(c.name.replace("_", " "))), None)
    return kind, level


def inspect(ctx, obj, tool):
    kind, level = metadata(obj, tool)
    if kind not in LABEL and kind != "IfcBuildingElementProxy":
        return None
    if obj.library or obj.override_library or not obj.is_editable or not obj.users_collection or len(obj.users_scene) != 1:
        raise ValueError("Anfitrión vinculado, compartido o de solo lectura")
    if obj.get("Ala_mm") or NON_RC.search(" ".join([obj.name, *(s.name for s in obj.material_slots)]).replace("_", " ")):
        raise ValueError("Revisa el material. Posible pieza metálica o de madera")
    shape = bars.recognize(obj, ctx, guided=True)
    part, basis = shape
    kind = part["kind"]
    host = specs.describe(ctx, obj, part)
    spec = specs.settings(ctx, obj, kind)
    existing = obj.get(bars.KEY)
    if existing or bars.children(obj):
        if not existing:
            raise ValueError("Acero sin receta. Revisa el armado anterior")
        # Do not silently erase an edited, incomplete or stale cage.
        model = {"parts": [part], "basis": basis}
        bars.collect(ctx.scene, model, only=bars.children(obj))
    # Beam/slab top and column/wall base meet on the same reference plane.
    z = part["lo" if kind in ("IfcColumn", "IfcWall") else "hi"][2]
    stamp = edit._state(ctx, [obj]), shape, existing, spec, level
    row = dict(id=edit._uid(obj), name=obj.name, kind=kind, level=level, z=z, host=host,
               stamp=stamp, shape=shape, spec=spec, existing=bool(existing), inferred=host["inferred"],
               matrix=tuple(tuple(v) for v in obj.matrix_world),
               marked=False, done=False, held=False, note="", source="Local", stale=False)
    propose(row, dict(host["values"]))
    return row


def propose(row, values):
    if (values.keys() != row["host"]["values"].keys()
            or any(not specs.valid(k, v) for k, v in values.items())):
        raise ValueError("Parámetros fuera del rango del anfitrión")
    spec = {**row["spec"], **{specs.name(k): v for k, v in values.items()}}
    row.update(values=values, draft=spec, count=0, issue="", details=[], marked=False)
    row.pop("gpu", None)
    try:
        data = layout(row)
        row.update(count=bars.count(data), details=specs.details(data))
    except ERRORS as exc:
        row["issue"] = str(exc) or "Revisa la geometría"


def layout(row):
    part, spec = row["shape"][0], row["draft"]
    specs.check_first(part, spec)
    if row["kind"] == "IfcWall" and (spec["spacing"] < 2 * spec["pitch"] or spec["spacing"] % spec["pitch"]):
        raise ValueError("Paso de alma múltiplo del paso de cercos y al menos el doble")
    data = bars.steel.layout(part, spec)
    if not 0 < bars.count(data) <= 30000:
        raise ValueError("Revisa la cantidad de barras. Máximo 30 000")
    return data


def scan(ctx, selection):
    if ctx.mode != "OBJECT":
        raise ValueError("Usa modo Objeto para leer la planta")
    ctx.view_layer.update()
    tool, _ = _bonsai_file()
    rows, issues = [], []
    ignored = 0
    for obj in ctx.visible_objects:
        if obj.type != "MESH" or obj.get(bars.TAG) or (selection and not obj.select_get()):
            continue
        try:
            row = inspect(ctx, obj, tool)
            if row:
                rows.append(row)
            else:
                ignored += 1
        except ERRORS as exc:
            issues.append((obj.name, str(exc)))
    if not rows:
        reason = " · ".join(issues[0]) if issues else "Comprueba las clases BIM y la visibilidad"
        raise ValueError("Sin anfitriones disponibles. " + reason)
    rows.sort(key=lambda r: (r["z"], r["name"]))
    anchors = [(r["z"], r["level"]) for r in rows if r["level"]]
    inferred = []
    levels = {}
    for r in rows:
        r["estimated"] = not r["level"]
        if not r["level"]:
            near = {name for z, name in anchors if abs(z-r["z"]) <= .25}
            if len(near) == 1:
                r["level"] = near.pop()
            else:
                if not inferred or r["z"] - inferred[-1] > .25:
                    inferred.append(r["z"])
                r["level"] = f"Cota {inferred[-1]:+.2f} m"
        levels.setdefault(r["level"], []).append(r)
    for group in levels.values():
        group.sort(key=lambda r: (r["kind"], r["name"]))
    order = sorted(levels, key=lambda name: min(r["shape"][0]["lo"][2] for r in levels[name]))
    return dict(levels=levels, names=order, issues=issues, ignored=ignored, total=len(rows),
                scene=identity(ctx), version=uuid4().hex, index=0, focus=0, page=0, notice="", omitted=0)


def same_scene(ctx, state):
    if ctx.mode != "OBJECT" or identity(ctx) != state["scene"]:
        raise ValueError("Vuelve a la escena, unidades y capa originales en modo Objeto")


def resolve(ctx, row):
    obj = ctx.view_layer.objects.get(row["name"])
    if not obj or edit._uid(obj) != row["id"] or not obj.visible_get():
        raise ValueError("Pieza ausente, oculta o reemplazada")
    return obj


def verify(ctx, row):
    obj = resolve(ctx, row)
    current = inspect(ctx, obj, _bonsai_file()[0])
    if not current or current["stamp"] != row["stamp"]:
        raise ValueError("Cambió la geometría, el nivel, la clase o el armado")
    return obj


def ready(row):
    return not (row["done"] or row["stale"] or row["issue"] or row["held"])


def automatic(row):
    return ready(row) and not row["existing"] and not row["inferred"]


def apply(ctx, state, rows):
    """Preflight all chosen hosts. Commit new bundles before discarding verified old ones."""
    same_scene(ctx, state)
    if not rows or any(not ready(r) for r in rows) or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Revisa las piezas marcadas")
    if sum(r["count"] for r in rows) > 30000:
        raise ValueError("Divide la aprobación en lotes de hasta 30 000 barras")
    ctx.view_layer.update()
    checked = []
    for r in rows:
        try:
            obj = verify(ctx, r)
            checked.append((r, obj, layout(r)))
        except ERRORS as exc:
            r.update(stale=True, marked=False, issue=str(exc))
            raise ValueError(r["name"] + " · " + str(exc) + ". Revisa el lote antes de confirmar.") from exc
    made, old, snapshots = [], [], []
    try:
        for r, obj, data in checked:
            old.extend(bars.children(obj))
            snapshots.append((obj, {key: obj.get(key) for key in (bars.KEY, bim._KEY)}))
            made.extend(bars.place(obj, data, r["shape"][1], edit._unit(ctx)))
            obj[bars.KEY] = json.dumps(data["options"])
            if r["inferred"]:
                bim.assign_host_class(obj, r["kind"])
    except Exception:
        bars.remove(made)
        for obj, saved in snapshots:
            for key, value in saved.items():
                if value is not None:
                    obj[key] = value
                elif key in obj:
                    del obj[key]
        raise
    bars.remove(old)
    for r in rows:
        r.update(done=True, marked=False)
        r.pop("gpu", None)
    state["notice"] = f"Aplicados {len(rows)} anfitriones · {sum(r['count'] for r in rows)} piezas de acero"
    state["version"] = uuid4().hex


def request(state, rows, prompt):
    objects, hosts = [], []
    for row, obj in rows:
        objects.append(edit._describe(obj, state["scene"][2]))
        hosts.append(dict(id=row["id"], inferred=row["inferred"], estimated=row["estimated"],
                          existing=row["existing"], elevation=round(row["z"] * 1000, 1),
                          host=dict(kind=row["kind"], size=row["host"]["size"],
                                    values=[dict(key=k, value=v) for k, v in row["values"].items()])))
    return dict(instruction=prompt, objects=objects, guidance=dict(
        mode="floor", level=rows[0][0]["level"][:255], hosts=hosts,
        batch=state["batch"], batches=state["batches"]))


def receive(rows, reply):
    """An AI response can only suggest parameters or flag an identified candidate."""
    def invalid():
        raise ValueError("El lote de IA no corresponde a los anfitriones enviados")
    if not isinstance(reply, dict) or set(reply) - {"summary", "proposals", "operations", "notes", "assemblies"}:
        invalid()
    if reply.get("operations") or reply.get("assemblies"):
        invalid()
    items = reply.get("proposals")
    if not isinstance(items, list) or len(items) != len(rows):
        invalid()
    pending = {r["id"]: r for r in rows}
    validated = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "kind", "decision", "reason", "changes"}:
            invalid()
        row = pending.pop(item["id"], None)
        reason = item["reason"]
        if (not row or item["kind"] != row["kind"] or item["decision"] not in ("PROPOSE", "REVIEW")
                or not isinstance(reason, str) or not reason.strip() or not reason.isprintable() or len(reason) > 180
                or not isinstance(item["changes"], list) or (item["decision"] == "REVIEW" and item["changes"])):
            invalid()
        values = dict(row["values"])
        seen = set()
        for change in item["changes"]:
            if not isinstance(change, dict) or set(change) != {"key", "value"}:
                invalid()
            k, v = change["key"], change["value"]
            if k not in values or k in seen or not specs.valid(k, v):
                invalid()
            values[k] = v
            seen.add(k)
        validated.append((row, values, reason, item["decision"] == "REVIEW"))
    for row, values, reason, held in validated:
        propose(row, values)
        row.update(source="IA", note=reason, held=held)
