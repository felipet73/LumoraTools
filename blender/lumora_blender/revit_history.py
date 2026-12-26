"""The last applied revision belongs to a scene and an RVT, never to a view."""
import json
from hashlib import sha256

import bpy

from .link import LinkError
from . import revit_rfa
from .connector_sync import MAX_ITEMS

ACTION = "lumora.blender.revitTransfer5"
TRACKED = (ACTION, "lumora.blender.revitTransfer4", "lumora.blender.revitTransfer3")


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


def native_digest(data, document, key, revision):
    # Data only. Never derive family parameters from editable IFC properties.
    require(isinstance(data, dict) and data.get("document") == document and document
            and data.get("id") == key and data.get("revision") == revision and text(revision, 64)
            and data.get("kind") in ("wall", "family", "beam", "pipe", "duct")
            and all(text(data.get(k), 256) for k in ("typeId", "typeRevision", "levelId"))
            and isinstance(data.get("parameters"), list) and len(data["parameters"]) <= 256
            and isinstance(data.get("ports"), list) and len(data["ports"]) <= 128)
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
            entries[key] = record(obj, row["revision"], row["stamp"],
                                  native=row.get("native"), document=document, key=key)
    if op == "commit":
        families.save(scene, document, entries, lambda: save(scene, document, entries))
    return {"count": len(rows)}
