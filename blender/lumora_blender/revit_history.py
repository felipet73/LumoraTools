"""The last applied revision belongs to a scene and an RVT, never to a view."""
import json
import math
import uuid
from hashlib import sha256

import bpy

from .link import LinkError
from . import revit_rfa
from .connector_sync import MAX_ITEMS

ACTION = "lumora.blender.revitTransfer13"
V12 = "lumora.blender.revitTransfer12"
V11 = "lumora.blender.revitTransfer11"
V10 = "lumora.blender.revitTransfer10"
V9 = "lumora.blender.revitTransfer9"
V8 = "lumora.blender.revitTransfer8"
V7 = "lumora.blender.revitTransfer7"
V6 = "lumora.blender.revitTransfer6"
PREVIOUS = "lumora.blender.revitTransfer5"
TRACKED = (ACTION, V12, V11, V10, V9, V8, V7, V6, PREVIOUS, "lumora.blender.revitTransfer4", "lumora.blender.revitTransfer3")


def _key(document):
    return "_lumora_sync_" + sha256(document.encode()).hexdigest()[:32]


def require(condition):
    if not condition:
        raise LinkError("REVIT_STALE")


def text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and "\0" not in value


def read(scene, document):
    try:
        data = json.loads(scene.get(_key(document), "{}"))
        require(isinstance(data, dict))
        for key, row in data.items():
            require(text(key, 256) and isinstance(row, dict) and text(row.get("revision"), 64)
                    and all(text(row.get(k), 256) for k in ("name", "level", "category")))
        return data
    except (ValueError, TypeError) as exc:
        raise LinkError("REVIT_STALE") from exc


def save(scene, document, data):
    if document:
        scene[_key(document)] = json.dumps(data, separators=(",", ":"))


def extended(note):
    return (note.get("kind") in ("angular", "radial", "diameter")
            or note.get("group") is not None or note.get("context") is not None)


def specialized(native):
    return native.get("bars") is not None or any(
        n.get("kind") in ("elevation", "rebarAnnotation") or n.get("finish") is not None
        for n in native.get("notes", []))


def advanced_bars(native):
    bars = native.get("bars") or {}
    return bool(native.get("splice") or native.get("couplers") or any(
        bars.get(k) is not None for k in ("formula", "free", "moves", "excluded")))


def free_sets(native):
    chain = native.get("splice") or {}
    for bars in (native.get("bars"), chain.get("parent")):
        if bars and bars.get("free"):
            yield bars["free"]


def mixed_chain(chain):
    cuts = chain.get("cuts", [])
    return len({((c.get("type") or {}).get("id"), c["position"]) for c in cuts}) > 1


def needs_generator_client(native):
    return (mixed_chain(native.get("splice") or {}) or
            any(f.get("generator") or f.get("omittedServer") for f in free_sets(native)))


def needs_coupler_client(native):
    return any(c.get("rfa") or any("positions" in t or "treatmentText" in t for t in c["sockets"])
               for c in native.get("couplers", []))


def check_socket_positions(mapping):
    require(isinstance(mapping, dict) and type(mapping.get("count")) is int
            and 1 <= mapping["count"] <= 1002 and mapping.get("workshop") in ("Bent", "Straight"))
    excluded, reversed_rows = mapping.get("excluded"), mapping.get("reversed")
    for rows in (excluded, reversed_rows):
        require(isinstance(rows, list) and len(rows) < mapping["count"]
                and all(type(i) is int and 0 <= i < mapping["count"] for i in rows)
                and rows == sorted(set(rows)))
    require(not set(excluded).intersection(reversed_rows)
            and (not reversed_rows or mapping["workshop"] == "Bent"))


def check_generator(free, key):
    g = free.get("generator")
    if free.get("omittedServer") is not None:
        require(g is None and text(free["omittedServer"], 64))
    if g is None:
        return
    require(isinstance(g, dict) and text(g.get("server"), 64) and
            g.get("kind") in ("Surface", "Aligned", "Path3D", "Morphed", "External") and
            type(g.get("cycle")) is int and g["cycle"] >= 0 and text(g.get("workshop"), 256))
    try:
        require(uuid.UUID(g["server"]).int != 0)
    except ValueError as exc:
        raise LinkError("REVIT_STALE") from exc
    layout = g.get("layout")
    require(layout in ("Single", "FixedNumber", "NumberWithSpacing", "MaximumSpacing",
                       "MinimumClearSpacing", "CustomSpacing"))
    require(text(g.get("formula"), 2048) if layout == "CustomSpacing" else g.get("formula") is None)
    spacing = g.get("spacing")
    require(type(spacing) in (int, float) and (0 < spacing < 10000 if layout in
            ("NumberWithSpacing", "MaximumSpacing", "MinimumClearSpacing") else spacing == 0))
    require((g["kind"] == "Path3D") == isinstance(g.get("section"), dict))
    params, rules = g.get("parameters"), g.get("rules")
    require(isinstance(params, list) and len(params) <= 128 and all(text(k, 256) for k in params)
            and len(set(params)) == len(params) and isinstance(rules, list) and 0 < len(rules) <= 128)
    tags = set()
    for r in rules:
        require(isinstance(r, dict) and type(r.get("tag")) is int and r["tag"] not in tags)
        tags.add(r["tag"])
        kind, targets, edges, offset = r.get("kind"), r.get("targets"), r.get("edges"), r.get("offset")
        require(isinstance(targets, list) and len(targets) <= 128 and isinstance(edges, list) and len(edges) <= 128)
        if kind == "ToOtherRebar":
            require(not targets and offset is None and edges and all(
                isinstance(e, dict) and text(e.get("key"), 256) and e["key"] != key
                and type(e.get("index")) is int and 0 <= e["index"] <= 2048
                and type(e.get("distance")) in (int, float) and math.isfinite(e["distance"])
                and type(e.get("positive")) is bool for e in edges))
            continue
        require(not edges and ((kind == "ToHostEdge" and offset is None) or
                (type(offset) in (int, float) and math.isfinite(offset))))
        if kind == "ToCustomTarget":
            require(not targets)
            continue
        require(kind in ("ToHostEdge", "ToHostEdgeCover", "ToCover", "FixedDistanceToHostFace") and targets)
        for target in targets:
            require(isinstance(target, dict) and text(target.get("key"), 256) and target["key"] != key and
                    text(target.get("stable"), 2048) and text(target.get("geometry"), 64) and
                    len(target["geometry"]) == 64)


def check_bars(data, key):
    bars = data.get("bars")
    require(isinstance(bars, dict) and text(data.get("hostId"), 256) and data["hostId"] != key
            and text(data.get("hostType"), 256) and isinstance(bars.get("path"), list)
            and type(bars.get("count")) is int and 1 <= bars["count"] <= 1002
            and text(bars.get("layout"), 64) and text(bars.get("centerlines"), 64)
            and len(bars["centerlines"]) == 64)
    free = bars.get("free")
    if free is None:
        require(isinstance(bars.get("shape"), dict) and 0 < len(bars["path"]) <= 128
                and bars["layout"] != "FreeForm")
    else:
        require(isinstance(free, dict) and bars["layout"] == "FreeForm"
                and free.get("style") in ("Standard", "StirrupTie") and not bars["path"]
                and isinstance(free.get("rows"), list) and len(free["rows"]) == bars["count"]
                and all(isinstance(path, list) and 0 < len(path) <= 128 for path in free["rows"]))
    if bars["layout"] == "CustomSpacing":
        require(text(bars.get("formula"), 2048))
    excluded = bars.get("excluded", [])
    require(isinstance(excluded, list) and len(excluded) < bars["count"]
            and all(type(i) is int and 0 <= i < bars["count"] for i in excluded)
            and len(set(excluded)) == len(excluded))
    moves = bars.get("moves", [])
    require(isinstance(moves, list) and all(isinstance(m, dict) and type(m.get("index")) is int
            and 0 <= m["index"] < bars["count"] and m["index"] not in excluded for m in moves)
            and len({m["index"] for m in moves}) == len(moves))
    used = set()
    chain = data.get("splice")
    if chain is not None:
        require(isinstance(chain, dict) and isinstance(chain.get("parent"), dict))
        keys, cuts = chain.get("keys"), chain.get("cuts")
        require(isinstance(keys, list) and 2 <= len(keys) <= 128 and key in keys
                and all(text(k, 256) for k in keys) and len(set(keys)) == len(keys)
                and isinstance(cuts, list) and len(cuts) == len(keys)-1)
        for index, cut in enumerate(cuts):
            require(isinstance(cut, dict) and cut.get("position") in ("End1", "End2", "Middle"))
            require(cut.get("type") is None or isinstance(cut["type"], dict) and text(cut["type"].get("id"), 256))
            for k, end in zip(keys[index:index+2], ("leftEnd", "rightEnd")):
                require(type(cut.get(end)) is int and cut[end] in (0, 1) and (k, cut[end]) not in used)
                used.add((k, cut[end]))
    for item in free_sets(data):
        require(isinstance(item, dict))
        check_generator(item, key)
    couplers = data.get("couplers", [])
    require(isinstance(couplers, list) and len(couplers) <= 2)
    layouts = []
    for part in couplers:
        require(isinstance(part, dict) and text(part.get("id"), 256))
        sockets = part.get("sockets")
        require(isinstance(sockets, list) and 1 <= len(sockets) <= 2)
        for port in sockets:
            require(isinstance(port, dict) and text(port.get("key"), 256) and type(port.get("end")) is int
                    and port["end"] in (0, 1) and (port["key"], port["end"]) not in used)
            used.add((port["key"], port["end"]))
            if "treatmentText" in port:
                require(isinstance(port["treatmentText"], str) and len(port["treatmentText"]) <= 2048
                        and isinstance(port.get("treatment"), dict))
            mapping = port.get("positions")
            if mapping is not None:
                check_socket_positions(mapping)
                if port["key"] == key:
                    require(free and mapping["count"] == bars["count"]
                            and mapping["excluded"] == sorted(excluded)
                            and (not free.get("generator") or free["generator"]["workshop"] == mapping["workshop"]))
            if port["key"] == key:
                layouts.append(mapping)
        require(sum(port["key"] == key for port in sockets) == 1)
    require(len(layouts) < 2 or layouts[0] == layouts[1])


def coupler_notes(native):
    return [n for n in native.get("notes", [])
            if any(r.get("couplerType") for r in n.get("references", []))]


def note_counts(notes):
    tags = sum(n.get("kind") == "tag" for n in notes)
    locks = sum(bool(n.get("kind") == "alignment" or n.get("equal") or n.get("globalId")
                     or any(isinstance(t, dict) and t.get("locked") for t in (n.get("segments") or [])))
                for n in notes)
    return len(notes) - tags, tags, locks


def chain_summary(entries, document, chain):
    """Count shared records once. The RVT still owns the current constraints."""
    notes, joints = {}, {}
    for key in chain["keys"]:
        entry = entries.get(key, {})
        piece = dict(id=key, revision=entry.get("revision"))
        attach_native(piece, entry, document)
        native = piece.get("native", {})
        if native.get("splice") != chain or native.get("omitted"):
            return None
        for field, index in (("notes", notes), ("couplers", joints)):
            for record in native.get(field, []):
                uid = record.get("id")
                comparable = revit_rfa.normalized(record)
                if not text(uid, 256) or index.setdefault(uid, comparable) != comparable:
                    return None
    return (*note_counts(notes.values()), len(joints))


def annotation_targets(context):
    from . import revit_link as link
    obj = context.active_object
    document = obj.get(link.DOCUMENT) if obj else None
    key = obj.get(link.IDENTITY) if obj else None
    require(document and key)
    entries = read(context.scene, document)
    row = entries.get(key, {})
    piece = dict(id=key, revision=row.get("revision"))
    attach_native(piece, row, document)
    related = {ref["key"] for note in piece.get("native", {}).get("notes", [])
               for ref in note.get("references", [])}
    # A coupler is normally represented by its bars, even when there is
    # no separate mesh in this view. Resolve it by document and key.
    owners = {}
    for source, entry in entries.items():
        native = entry.get("native")
        if isinstance(native, dict) and isinstance(native.get("couplers"), list):
            for joint in native["couplers"]:
                if isinstance(joint, dict) and text(joint.get("id"), 256):
                    owners.setdefault(joint["id"], set()).add(source)
    # Follow only archived connections, never proximity. Do not fan out
    # into all the unrelated bars sharing the same host.
    pending, seen = related | {key}, set()
    while pending:
        source = pending.pop()
        seen.add(source)
        if source in owners:
            pending.update(owners[source] - seen)
            related.update(owners[source])
            if source in entries:
                related.add(source)
        entry = entries.get(source, {})
        if (entry.get("native") or {}).get("kind") != "rebar":
            continue
        bar = dict(id=source, revision=entry["revision"])
        attach_native(bar, entry, document)
        native = bar["native"]
        peers = set(native.get("splice", {}).get("keys", []))
        peers.update(ref["key"] for n in native.get("notes", []) for ref in n.get("references", []))
        peers.update(p["key"] for c in native.get("couplers", []) for p in c["sockets"])
        for free in free_sets(native):
            for rule in (free.get("generator") or {}).get("rules", []):
                peers.update(t["key"] for t in rule["targets"] + rule["edges"])
        related.update((source, native["hostId"]))
        related.update(peers)
        pending.update(peers - seen)
    related.difference_update(owners.keys() - entries.keys())
    if not related:
        return [], 0
    index = link.SourceIndex(context.scene.objects, document, link.IDENTITY, link.DOCUMENT)
    # Resolve everything before selecting. Do not change view-layer visibility
    # or adopt objects outside the active RVT's namespace.
    targets = []
    for source in sorted(related):
        target = index.resolve(source)
        if (target and target.get(link.DOCUMENT) == document and not target.hide_select
                and target.visible_get(view_layer=context.view_layer)):
            targets.append(target)
    return targets, len(related)-len(targets)


def native_digest(data, document, key, revision):
    # Data only. Never derive family parameters from editable IFC properties.
    require(isinstance(data, dict) and data.get("document") == document and document
            and data.get("id") == key and data.get("revision") == revision and text(revision, 64)
            and data.get("kind") in ("wall", "family", "beam", "pipe", "duct", "rebar")
            and all(text(data.get(k), 256) for k in ("typeId", "typeRevision", "levelId"))
            and isinstance(data.get("parameters"), list) and len(data["parameters"]) <= 256
            and isinstance(data.get("ports"), list) and len(data["ports"]) <= 128)
    if data["kind"] == "rebar":
        check_bars(data, key)
    else:
        require(all(data.get(k) is None for k in ("bars", "couplers", "splice")))
    notes = data.get("notes", [])
    require(isinstance(notes, list) and len(notes) <= 256)
    joints = {c["id"]: c for c in data.get("couplers") or []}
    require(len(joints) == len(data.get("couplers") or []) and key not in joints)
    for note in notes:
        require(isinstance(note, dict))
        refs = note.get("references", [])
        require(isinstance(refs, list) and len(refs) <= 128 and
                all(isinstance(r, dict) and text(r.get("key"), 256) for r in refs))
        coupling = False
        for ref in refs:
            if "couplerType" not in ref:
                continue
            coupling = True
            require(text(ref["couplerType"], 256) and ref["key"] != key)
            if ref["key"] in joints:
                stamp = joints[ref["key"]].get("type")
                require(isinstance(stamp, dict) and stamp.get("id") == ref["couplerType"])
        composite, elevation, finish = note.get("composite"), note.get("elevation"), note.get("finish")
        require((note.get("kind") == "rebarAnnotation") == (composite is not None)
                and (note.get("kind") == "elevation") == (elevation is not None))
        if composite is not None:
            require(isinstance(composite, dict) and type(composite.get("bars")) is int
                    and 0 < composite["bars"] <= len(refs)
                    and len({r["key"] for r in refs[:composite["bars"]]}) == composite["bars"])
        if finish is not None:
            require(note.get("kind") == "tag" and len(refs) == 1 and isinstance(finish, dict)
                    and isinstance(finish.get("material"), dict) and text(finish["material"].get("id"), 256)
                    and type(finish.get("painted")) is bool)
        if elevation is not None:
            require(len(refs) == 1 and isinstance(elevation, dict) and isinstance(elevation.get("point"), list)
                    and len(elevation["point"]) == 3)
        if coupling or extended(note) or composite is not None or elevation is not None or finish is not None:
            require(any(r["key"] == key or (r.get("couplerType") and r["key"] in joints) for r in refs))
        group = note.get("group")
        if group is not None:
            require(isinstance(group, dict) and note.get("kind") == "tag")
            branches = group.get("branches")
            require(isinstance(branches, list) and len(branches) == len(refs) > 1
                    and all(isinstance(b, dict) and text(b.get("stable"), 2048) for b in branches)
                    and all(text(r.get("stable"), 2048) for r in refs)
                    and len({r["stable"] for r in refs}) == len(refs)
                    and {b["stable"] for b in branches} == {r["stable"] for r in refs})
    try:
        raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError) as exc:
        raise LinkError("REVIT_STALE") from exc
    require(len(raw) <= 512 * 1024)
    return sha256(raw).hexdigest()


def attach_native(piece, entry, document):
    if entry and entry.get("native") is not None:
        data = entry["native"]
        require(entry.get("digest") == native_digest(data, document, piece["id"], piece.get("revision")))
        piece["native"] = data


def record(obj, revision, stamp=None, *, native=None, document=None, key=None):
    result = dict(revision=revision, name=obj.name, category=str(obj.get("ifc_class") or "IfcBuildingElementProxy")[:256],
                  level=str(obj.get("ifc_storey") or "—")[:256])
    if native is not None:
        result.update(native=native, digest=native_digest(native, document, key, revision))
    if stamp:
        result["stamp"] = stamp
    return result


def bootstrap(scene):
    # Migrate surviving links from earlier releases when the user starts
    # Lumora Link. An already missing, unrecorded ID is never guessed.
    from . import revit_link as link
    groups = {}
    for obj in scene.objects:
        document, key, revision = obj.get(link.DOCUMENT), obj.get(link.IDENTITY), obj.get(link.REVISION)
        if (not obj.library and text(document, 128) and text(key, 256) and text(revision, 64)
                and key.startswith(("revit-", "blend-")) and obj.get(link.REMOTE)):
            group = groups.setdefault(document, {})
            group[key] = None if key in group else obj
    for document, objects in groups.items():
        data = read(scene, document)
        count = len(data)
        for key, obj in objects.items():
            if obj and key not in data:
                data[key] = record(obj, obj[link.REVISION])
        if count != len(data):
            save(scene, document, data)


def present(document):
    # A hidden, excluded, moved or temporarily unlinked object is not a deletion.
    from . import revit_link as link
    return {o.get(link.IDENTITY) for o in bpy.data.objects
            if o.get(link.DOCUMENT, "") in ("", document) and o.get(link.IDENTITY)}


def missing(entries, document, scope):
    occupied = present(document)
    for key, row in entries.items():
        if key not in occupied:
            yield dict(id=key, name=row["name"], category=row["category"], level=row["level"],
                       vertices=[], faces=[], properties={}, color=[0, 0, 0], deleted=True,
                       revision=row["revision"], scope=scope)


def stamp(obj, item):
    from . import revit_link as link
    # Authored meshes may have a rig or custom nodes. Compare their evaluated
    # export, but never mark them replaceable based solely on that signature.
    state = link._local_state(obj)
    if state:
        return link.fingerprint([obj.name, state])
    return link.fingerprint({k: v for k, v in item.items() if k not in ("edited", "revision")})


def control(message):
    """Inventory, preflight and post-commit receipts use the authenticated local link."""
    from . import revit_link as link, revit_review
    batch = message.get("batch")
    require(isinstance(batch, dict) and message.get("format") == link.FORMAT)
    document = link._document(batch)
    require(document and not revit_review.active() and bpy.context.mode == "OBJECT")
    scene = bpy.context.scene
    scope = link.scene_scope(scene)
    entries = read(scene, document)
    op = batch.get("op")
    if op == "inventory":
        require(len(entries) <= MAX_ITEMS)
        # Only identities. The Revit process then checks the whole document,
        # including hidden items, replacements and converted DirectShapes.
        return dict(scope=scope, versions={k: v["revision"] for k, v in entries.items()})
    rows = batch.get("rows")
    require(scope == batch.get("scope") and op in ("verify", "commit")
            and isinstance(rows, list) and 0 < len(rows) <= MAX_ITEMS)
    occupied = present(document)
    index = link.SourceIndex(scene.objects, document, link.IDENTITY, link.DOCUMENT)
    families = revit_rfa.Pack()
    from . import bonsai_return, bonsai_sync
    confirmations = []
    seen = set()
    for row in rows:
        require(isinstance(row, dict))
        key = row.get("id")
        require(text(key, 256) and key not in seen)
        seen.add(key)
        families.ingest(row, receipt=True)
        previous = entries.get(key, {}).get("revision")
        if row.get("deleted") is True:
            require(row.get("native") is None and key not in occupied and previous and previous == row.get("before"))
            if op == "commit":
                del entries[key]
        else:
            require(op == "commit" and text(row.get("revision"), 64) and text(row.get("stamp"), 64))
            require(not previous or row.get("before") == previous)
            obj = index.resolve(key)
            require(obj is not None)
            if confirmation := bonsai_return.receipt(obj, document, key, row):
                # Only a committed shape matching the exact outgoing snapshot
                # may advance the geometry baseline for the next forward update.
                local = link._local_state(obj) if row["bonsai"].get("shape") else None
                if local and link.fingerprint([obj.name, local]) != row["stamp"]:
                    local = None
                confirmations.append((obj, confirmation, local))
            entries[key] = record(obj, row["revision"], row["stamp"],
                                  native=row.get("native"), document=document, key=key)
    if op == "commit":
        families.save(scene, document, entries, lambda: save(scene, document, entries))
        for obj, confirmation, local in confirmations:
            obj[bonsai_sync.KEY] = confirmation
            if local:
                obj[link.LOCAL] = local
                obj[link.SHAPE] = link._local_state(obj, shape_only=True) or ""
    return {"count": len(rows)}
