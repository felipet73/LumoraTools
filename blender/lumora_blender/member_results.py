"""Local result snapshots. Every row retains the original local axes, case and sign convention."""

import json
import math
from datetime import datetime, timezone
import bpy
from . import member_actions as actions, coordination
from .link import LinkError
from .member_exchange import KEY, packet

RESULT = "lumora_member_forces"


def parse(samples, ids):
    if not isinstance(samples, list) or not 1 <= len(samples) <= 5000:
        raise LinkError("MEMBER_RESULTS")
    result = {k: [] for k in ids}
    seen = set()
    for row in samples:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in result:
            raise LinkError("MEMBER_RESULTS")
        values = row.get("values")
        x = row.get("station")
        if (
            not actions.scalar(x, 1)
            or x < 0
            or not actions.label(row.get("caseName"))
            or not actions.label(row.get("step"))
            or not isinstance(values, list)
            or len(values) != 6
            or all(v is None for v in values)
            or any(v is not None and not actions.scalar(v, 1e10) for v in values)
        ):
            raise LinkError("MEMBER_RESULTS")
        key = (row["id"], row["caseName"], row["step"], x)
        if key in seen:
            raise LinkError("MEMBER_RESULTS")
        seen.add(key)
        result[row["id"]].append(dict(caseName=row["caseName"], step=row["step"], station=x, values=values))
    if not all(result.values()):
        raise LinkError("MEMBER_RESULTS")
    return result


def aligned(a, b):
    # Only offer cross-project references with coincident, directed, global axes.
    return (
        a["material"]
        and a["material"] == b["material"]
        and a["section"]
        and b["section"]
        and math.dist(a["section"], b["section"]) <= 0.001
        and math.dist(a["normal"], b["normal"]) <= 1e-5
        and all(math.dist(a[k], b[k]) <= 0.05 for k in ("start", "end"))
    )


def local_results(scene, objects, notes):
    from . import metal_space_ui as space

    if space.KEY not in scene:
        return []
    try:
        summary = space.inspect(scene)
    except space.ERRORS:
        notes.append("Pórtico de Blender desactualizado. Vuelve a calcular.")
        return []
    items = []
    for m in summary.get("governing", []):
        if m["name"] not in objects:
            continue
        ob, base, meta = objects[m["name"]]
        start = coordination.to_native(m["a"], meta)
        end = coordination.to_native(m["b"], meta)
        if any(math.dist(p, base[k]) > 0.2 for p, k in ((start, "start"), (end, "end"))):
            notes.append(ob.name + " · Sentido o eje de cálculo diferente en Blender.")
            continue
        items.append(
            dict(
                id=base["id"],
                name=ob.name,
                host="Blender",
                model=scene.name,
                caseName=m["caseName"],
                step="H1 · " + summary["grade"],
                station=m["station"],
                values=m["values"],
                stamp=summary["revision"][:12],
            )
        )
    return items


def exchange(msg):
    from . import member_sync as sync

    scene = bpy.context.scene
    report, found, _ = sync.inspect()
    scope = sync._session["scope"]
    op = msg.get("operation")
    if op not in ("preview", "save", "read"):
        raise LinkError("MEMBER_RESULTS")
    rows, _, _ = sync.selection(msg, {"same"})
    ids = [r["id"] for r in rows]
    if len(ids) > 50:
        raise LinkError("MEMBER_RESULT_LIMIT")
    if report["book"] and report["book"]["state"] not in ("new", "same"):
        raise LinkError("MEMBER_STALE")
    host = report["source"]
    targets = {found[k][0].name: found[k] for k in ids}
    current = report["book"]["native"] if report["book"] else None
    history = {k: found[k][0].get(RESULT) for k in ids}
    samples = parse(msg.get("samples"), ids) if op != "read" else {}
    proof = sync.digest([report["revision"], history, samples])
    if op == "save":
        if proof != msg.get("proof"):
            raise LinkError("MEMBER_STALE")
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        # Normalize the host payload to the linked, confirmed, immutable baseline.
        staged = {
            k: json.dumps(
                dict(
                    stamp=stamp,
                    scope=scope,
                    source=host,
                    model=report["model"],
                    baseline=sync.digest(found[k][1]),
                    factors=sync.digest(current),
                    samples=samples[k],
                ),
                allow_nan=False,
            )
            for k in ids
        }
        try:
            for k in ids:
                found[k][0][RESULT] = staged[k]
        except Exception:
            for k, old in history.items():
                if old is None:
                    found[k][0].pop(RESULT, None)
                else:
                    found[k][0][RESULT] = old
            raise
        return dict(items=[], notes=[f"{len(rows)} barras actualizadas en Blender. Guarda el .blend."])
    notes = []
    items = local_results(scene, targets, notes)

    def add(k, member, source, model, stamp, stations):
        if len(items) + len(stations) > 15000:
            raise LinkError("MEMBER_RESULT_LIMIT")
        items.extend(
            dict(s, id=k, name=member["name"], host=source, model=model, stamp=stamp) for s in stations
        )

    for k, stations in samples.items():
        add(k, found[k][1], host, report["model"], "Lectura actual", stations)
    peers = {}
    for ob in scene.objects:
        if RESULT not in ob or KEY not in ob or sync.STAMP not in ob:
            continue
        try:
            ref = packet(json.loads(ob[KEY]))
            base = ref["members"][0]
            meta = json.loads(ob[sync.STAMP])
            other = meta["scope"]
            if other == scope:
                matches = [base["id"]] if base["id"] in history else []
            else:
                if ref["source"] == host:
                    continue
                matches = [
                    k for k in ids
                    if bool(found[k][2].get("frame")) == bool(meta.get("frame"))
                    and aligned(*coordination.paired(found[k][1], found[k][2], base, meta))
                ]
            if not matches:
                continue
            entry = json.loads(ob[RESULT])
            if (
                entry["scope"] != other
                or entry["model"] != ref["model"]
                or entry["source"] != ref["source"]
                or entry["baseline"] != sync.digest(base)
                or not sync.same(
                    base, sync.local_row(ob, base, meta, scene.unit_settings.scale_length * 1000)
                )
            ):
                raise ValueError()
            if other == scope:
                if entry["factors"] != sync.digest(current):
                    raise ValueError()
            else:
                book = actions.stored_book(scene, other)
                if book and sync.digest(book["local"]) != entry["factors"]:
                    raise ValueError()
            if len(matches) != 1:
                raise ValueError()
            k = matches[0]
            stations = parse([dict(r, id=k) for r in entry["samples"]], [k])[k]
            peers.setdefault((other, k), []).append(
                (k, base, ref["source"], ref["model"], entry["stamp"], stations)
            )
        except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, LinkError):
            notes.append(ob.name + " · Lectura anterior desactualizada o ambigua. Vuelve a sincronizar.")
    for batch in peers.values():
        if len(batch) == 1:
            add(*batch[0])
        else:
            notes.append("Se omitieron coincidencias múltiples del mismo modelo.")
    return dict(proof=proof, items=items, notes=notes)
