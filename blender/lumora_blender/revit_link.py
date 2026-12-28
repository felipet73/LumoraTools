"""Explicit, local model transfers. Only data is accepted on the Blender main thread."""

import base64
import binascii
import json
import tempfile
import time
import os
from pathlib import Path
import math
from hashlib import sha256
from uuid import uuid4

import bpy
from mathutils import Vector

from . import revit_exchange as exchange, revit_history as history
from . import revit_rfa, revit_feedback, revit_mesh, revit_retessellate
from . import revit_ifc_data, connector_resume, bim, revit_relations as relations, revit_branches, revit_preview
from .connector_sync import BLOCK, LINE, LIMIT, MAX_ITEMS, Snapshot, SourceIndex, SyncError
from .link import LinkError

FORMAT = "lumora-mesh/1"
IDENTITY = "_lumora_revit_id"
DOCUMENT = "_lumora_revit_document"
REMOTE = "_lumora_revit_source"
LOCAL = "_lumora_revit_local"
SHAPE = "_lumora_revit_geometry"
FIELDS = "_lumora_revit_fields"
REVISION = "_lumora_revit_revision"
MAX_ELEMENTS = 5000
MAX_VERTICES = 300000
MAX_PIECE_VERTICES = 1500000
MAX_FACES = 500000


def _check(ok):
    if not ok:
        raise LinkError("REVIT_INVALID")


def _parameter_name(name):
    return (isinstance(name, str) and 0 < len(name) <= 120 and name == name.strip()
            and not name.lower().startswith(("_", "revit.", "lumora_revit.", "lm.", "lm_", "ifc_guid",
                                             "globalid", "ifcguid", "ifc_class", "ifc_storey"))
            and not any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in "{}[]|;<>?~\\:\x60" for c in name))


def _custom_values(fields):
    _check(isinstance(fields, list) and len(fields) <= 128)
    result, names = {}, set()
    from .bim_parameters import UNITS, normalized
    for field in fields:
        _check(isinstance(field, dict))
        unit = field.get("unit", "")
        _check(field.get("scope", "instance") in ("type","instance") and isinstance(unit,str)
               and unit in UNITS and (unit=="" or field.get("kind")=="number"))
        key, kind, value = field.get("name"), field.get("kind"), field.get("value")
        _check(_parameter_name(key) and normalized(key) not in names)
        _check(isinstance(value, str) and len(value.encode("utf-16-le")) <= 1024 and "\0" not in value)
        names.add(normalized(key))
        try:
            if kind == "boolean":
                _check(value in ("true", "false"))
                value = value == "true"
            elif kind == "integer":
                value = int(value)
                _check(-2**31 <= value < 2**31)
            elif kind == "number":
                value = float(value)
                _check(math.isfinite(value))
            else:
                _check(kind == "text")
        except (ValueError, OverflowError) as exc:
            raise LinkError("REVIT_INVALID") from exc
        result[key] = value
    return result


def _parameters(obj):
    # Explicit BIM edits and user-defined Blender scalar properties. Legacy
    # Revit metadata, identifiers and generated diagnostics stay read-only.
    received = set(json.loads(obj.get(FIELDS, "[]")))
    data = bim.edits(obj)
    edits = data.get("props", {})
    result = []
    for key, value in bim.properties(obj).items():
        if (key in received and key not in edits) or not _parameter_name(key):
            continue
        kind = {str: "text", float: "number", int: "integer", bool: "boolean"}[type(value)]
        field = dict(name=key, kind=kind, value=str(value).lower() if kind == "boolean" else str(value))
        spec = data.get("definitions", {}).get(key)
        if spec:
            _check(spec["kind"] == kind)
            field.update(unit=spec["unit"], scope=spec["scope"])
        result.append(field)
    _custom_values(result)
    return result


def _validate(message, *, single=False):
    _check(message.get("format") == FORMAT and message.get("units") == "m")
    items = message.get("elements")
    _check(isinstance(items, list) and items)
    ids = set()
    nv = nf = 0
    for item in items:
        _check(isinstance(item, dict))
        for k in ("id", "name", "category", "level"):
            value = item.get(k)
            _check(isinstance(value, str) and 0 < len(value) <= 256 and "\0" not in value)
        _check(item["id"] not in ids)
        rev = item.get("revision")
        _check(rev is None or isinstance(rev, str) and len(rev) <= 64 and "\0" not in rev)
        _check(type(item.get("deleted", False)) is bool)
        if item.get("revitData") is not None:
            _check(not item.get("deleted") and revit_ifc_data.valid(item["revitData"]))
        if item.get("deleted"):
            _check(single and rev and item.get("faces") == [] and item.get("vertices") == []
                   and item.get("properties") == {} and all(item.get(k) is None for k in
                       ("relations", "finishes", "faceFinishes", "images", "uvs", "section", "fitting", "native", "rfas", "customParameters")))
            ids.add(item["id"])
            continue
        if item.get("relations") is not None:
            relations.validate(item["relations"], item["id"])
        ids.add(item["id"])
        vertices, faces = item.get("vertices"), item.get("faces")
        _check(isinstance(vertices, list) and isinstance(faces, list) and faces)
        nv += len(vertices)
        nf += len(faces)
        if single:
            if len(items) != 1 or nv > MAX_PIECE_VERTICES or nf > 2500000:
                raise LinkError("REVIT_PIECE_LIMIT")
        elif nv > MAX_VERTICES or nf > MAX_FACES or len(items) > MAX_ELEMENTS:
            raise LinkError("REVIT_LIMIT")
        for p in vertices:
            _check(
                isinstance(p, list)
                and len(p) == 3
                and all(type(x) in (float, int) and -100000 <= x <= 100000 for x in p)
            )
        for face in faces:
            _check(
                isinstance(face, list)
                and len(face) == 3
                and all(type(i) is int and 0 <= i < len(vertices) for i in face)
                and len(set(face)) == 3
            )
        color = item.get("color")
        _check(
            isinstance(color, list)
            and len(color) == 3
            and all(type(x) is int and 0 <= x <= 255 for x in color)
        )
        finishes, per_face = item.get("finishes"), item.get("faceFinishes")
        if finishes is not None or per_face is not None:
            _check(isinstance(finishes, list) and 0 < len(finishes) <= 256
                   and isinstance(per_face, list) and len(per_face) == len(faces)
                   and all(type(i) is int and 0 <= i < len(finishes) for i in per_face))
            for mat in finishes:
                _check(isinstance(mat, dict) and isinstance(mat.get("name"), str)
                       and mat["name"].strip() and len(mat["name"]) <= 256 and "\0" not in mat["name"]
                       and isinstance(mat.get("color"), list) and len(mat["color"]) == 3
                       and all(type(c) is int and 0 <= c <= 255 for c in mat["color"]))
        _check(type(item.get("parametersOnly", False)) is bool)
        _custom_values(item.get("customParameters", []))
        props = item.get("properties")
        _check(
            isinstance(props, dict)
            and len(props) <= 64
            and all(
                0 < len(k.encode()) <= 63
                and not k.startswith("_")
                and "\0" not in k
                and isinstance(v, str)
                and len(v) <= 512
                and "\0" not in v
                for k, v in props.items()
            )
        )
    return items


def _document(message):
    value = message.get("document", "")
    _check(isinstance(value, str) and len(value) <= 128 and "\0" not in value)
    return value


def receive(message):
    return _publish(_validate(message), _document(message))


def _local_state(obj, shape_only=False):
    """Protect the local mesh, placement, material and BIM edits on a refresh."""
    mesh = obj.data
    authored = not obj.get(REMOTE)
    if (obj.type != "MESH" or obj.library or obj.parent or obj.constraints or obj.modifiers
            or obj.animation_data or mesh.shape_keys or mesh.color_attributes
            or (mesh.uv_layers and (len(mesh.uv_layers) != 1 or not (authored or mesh.get("_lumora_revit_uv"))))
            or obj.vertex_groups or len(mesh.materials) > 256
            or (not obj.active_material and (not authored or mesh.materials))
            or any(not m or (m.use_nodes and not m.get("_lumora_graph")) for m in mesh.materials) or obj.rotation_mode != "XYZ"):
        return None
    if mesh.get(revit_preview.CUTS) and revit_preview.intact(mesh):
        mesh = revit_preview.original(mesh)
    digest = relations.mesh_digest(mesh)
    if mesh.uv_layers:
        from array import array
        coords = array("f", [0.0]) * (2 * len(mesh.loops))
        mesh.uv_layers.active.data.foreach_get("uv", coords)
        digest.update(coords)
    for material in mesh.materials:
        if material.use_nodes:
            graph = exchange.material_state(material)
            if not graph:
                return None
            digest.update(graph.encode())
    if obj.get(relations.KEY):
        digest.update(obj[relations.KEY].encode())
    mat = obj.active_material
    # Keep old single-colour signatures stable for pre-0.129 imports.
    if len(mesh.materials) > 1 or (mat and (authored or mat.get("_lumora_revit_name"))):
        palette = [(m.name, list(m.diffuse_color), m.metallic, m.roughness) for m in mesh.materials]
        digest.update(json.dumps(palette).encode())
        digest.update(bytes(p.material_index for p in mesh.polygons))
    state = (list(obj.location), list(obj.rotation_euler), list(obj.scale), list(obj.delta_location),
             list(obj.delta_rotation_euler), list(obj.delta_scale), list(mat.diffuse_color) if mat else None,
             mat.metallic if mat else None, mat.roughness if mat else None, bim.metadata(obj), bim.properties(obj))
    if shape_only:
        state = (*state[:-1], obj.name)
    if not shape_only and (defs := bim.edits(obj).get("definitions")):
        state = (*state, defs)
    digest.update(json.dumps(state, sort_keys=True, ensure_ascii=False).encode())
    return digest.hexdigest()


def fingerprint(item):
    if isinstance(item, dict):
        item = {k: v for k, v in item.items() if k not in ("site", "images", "rfas")}
        if item.get("native"):
            item["native"] = revit_rfa.comparable(item["native"])
    return sha256(json.dumps(item, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _build_mesh(mesh, item, scale):
    # Coordinates are already in the Revit model frame. Subtract the
    # instance origin before converting to Blender's single precision.
    origin = item["vertices"][0]
    vertices = [tuple((p[i] - origin[i]) / scale for i in range(3)) for p in item["vertices"]]
    faces = item["faces"]
    mesh.from_pydata(vertices, [], faces)
    if mesh.validate():
        raise LinkError("REVIT_MESH")
    mesh.update()
    revit_mesh.check_surfaces(mesh, len(faces))
    if item.get("uvs") is not None:
        mesh.uv_layers.new().data.foreach_set("uv", item["uvs"])
        mesh["_lumora_revit_uv"] = True
    return Vector(origin)


def _prepare_mesh(item, scale, meshes):
    """Try the source first. Treat Blender's modified mesh as disposable."""
    mesh = bpy.data.meshes.new(item["name"])
    meshes.append(mesh)
    try:
        origin = _build_mesh(mesh, item, scale)
        return mesh, origin, item.get("faceFinishes"), None
    except LinkError as exc:
        if exc.code != "REVIT_MESH":
            raise
    except (ValueError, TypeError, RuntimeError, OverflowError):
        # A failed from_pydata or UV assignment can leave partial mesh data.
        pass

    bpy.data.meshes.remove(mesh)
    meshes.pop()
    clean, stats = revit_mesh.rebuild(item, MAX_PIECE_VERTICES)
    mesh = bpy.data.meshes.new(item["name"])
    meshes.append(mesh)
    origin = _build_mesh(mesh, clean, scale)
    return mesh, origin, clean.get("faceFinishes"), stats


def _finish(steps):
    # Background Blender and the synchronous transport use the same transaction.
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def _publish(items, document, **options):
    return _finish(_publish_steps(items, document, **options))


def _publish_steps(items, document, *, reviewed=False, resources=None, remove=(), report=None, dependencies=None,
                   piece_count=0, retry=None, detail_pass=0):
    from . import revit_review, bonsai_sync
    ingest = resources is None
    if ingest:
        exchange.read_site(bpy.context.scene, document)
    resources = resources or exchange.Resources()
    ctx = bpy.context
    scene = ctx.scene
    if ctx.mode != "OBJECT":
        raise LinkError("REVIT_OBJECT_MODE")
    scale = scene.unit_settings.scale_length or 1
    index = SourceIndex(scene.objects, document, IDENTITY, DOCUMENT)
    target = next((c for c in scene.collection.children
                   if c.get(DOCUMENT) == document and not c.library), None)
    entries = history.read(scene, document)
    site_key = exchange.site_key(document)
    old_site = scene.get(site_key)
    occupied = set() if reviewed else history.present(document) | bonsai_sync.occupied(document)
    detached = []
    meshes, materials, created, changes, touched, undo = [], {}, [], {}, [], []
    conflicts, kept, previous = [], 0, []
    made_collection = False
    graph, blocked = dependencies or {}, set()
    native = {}
    repairs, retry_inputs = {}, {}
    stale = retry.blocked(index, entries, revit_review._stamp) if retry else set()
    if retry:
        # Carry the original dependency groups even if a coarse Revit view
        # no longer describes all the connections of a family.
        for key, leader in retry.groups.items():
            if key != leader:
                graph.setdefault(key, set()).add(leader)
                graph.setdefault(leader, set()).add(key)

    def restore(records):
        for obj, old, position, rotation, scale_before, attrs, name in reversed(records):
            obj.name = name
            obj.rotation_euler, obj.scale = rotation, scale_before
            obj.data, obj.location = old, position
            for k, v in attrs.items():
                if v is not None:
                    obj[k] = v
                elif k in obj:
                    del obj[k]

    def reject(key, exc, stage):
        if report and report.reject(key, exc, stage):
            return True
        if isinstance(exc, LinkError):
            exc.piece = key
        return False

    try:
        for n, it in enumerate(items):
            key_id = it["id"]
            if reviewed:
                yield "mesh", n, piece_count, key_id
            if ingest:
                resources.ingest(it)
            try:
                obj = index.resolve(it["id"])
            except SyncError as exc:
                raise LinkError("REVIT_DUPLICATE") from exc
            if not reviewed:
                peers = set(relations.related(it.get("relations")))
                if obj and obj.get(relations.KEY):
                    peers.update(relations.related(relations.read(obj)["base"]))
                for peer in peers:
                    graph.setdefault(it["id"], set()).add(peer)
                    graph.setdefault(peer, set()).add(it["id"])
            if it.get("deleted"):
                raise LinkError("REVIT_SEQUENCE")
            signature = retry.check(it) if retry else fingerprint(it)
            if report and report.path:
                retry_inputs[key_id] = (it.get("revision"), signature)
            if retry and key_id in stale:
                report.failed[key_id] = "REVIT_STALE"
                continue
            if not reviewed and obj is None and (it["id"] in entries or it["id"] in occupied):
                # Quick transfers cannot undo a local deletion.
                conflicts.append(it["id"])
                continue
            try:
                if it.get("native") is not None:
                    history.native_digest(it["native"], document, it["id"], it.get("revision"))
                    native[it["id"]] = it["native"]
            except Exception as exc:
                if isinstance(exc, LinkError):
                    exc.review_code = "REVIT_NATIVE"
                if not reject(key_id, exc, "REVIT_NATIVE"):
                    raise
                continue
            if obj is not None:
                if not reviewed and obj.get(REMOTE) == signature:
                    if it["id"] in graph and _local_state(obj) != obj.get(LOCAL):
                        blocked.add(it["id"])
                    if obj.get(REVISION) and it["id"] not in entries:
                        entries[it["id"]] = history.record(obj, obj[REVISION], native=native.get(it["id"]),
                                                            document=document, key=it["id"])
                    kept += 1
                    touched.append(obj)
                    if report:
                        report.success.add(it["id"])
                    continue
                # Never flatten an authored Blender object or overwrite an ambiguous legacy import.
                if not reviewed and (not obj.get(REMOTE) or not obj.get(LOCAL) or _local_state(obj) != obj[LOCAL]
                                     or obj.name != entries.get(it["id"], {}).get("name", obj.name)):
                    conflicts.append(it["id"])
                    continue
            stage = "REVIT_MESH"
            try:
                mesh, origin, slots, repair = _prepare_mesh(it, scale, meshes)
                if repair is not None:
                    repairs[key_id] = repair
                stage = "REVIT_SHADER"
                palette = it.get("finishes") or [{"color": it["color"], "name": ""}]
                for finish in palette:
                    color = tuple(finish["color"])
                    name = finish["name"]
                    key = (name, color, fingerprint(finish.get("pbr")))
                    if key not in materials:
                        mat = bpy.data.materials.new(name or ("Revit · #%02X%02X%02X" % color))
                        try:
                            mat.diffuse_color = (*((x / 255) ** 2.2 for x in color), 1)
                            mat["_lumora_revit_material"] = True
                            if name:
                                mat["_lumora_revit_name"] = name
                                mat["_lumora_initial_name"] = mat.name
                            if finish.get("pbr"):
                                exchange.build_material(mat, finish["pbr"], resources)
                        except Exception:
                            bpy.data.materials.remove(mat)
                            raise
                        materials[key] = mat
                    mesh.materials.append(materials[key])
                if slots is not None:
                    mesh.polygons.foreach_set("material_index", slots)
                stage = "REVIT_OBJECT"
                if obj is None:
                    obj = bpy.data.objects.new(it["name"], mesh)
                    created.append(obj)
                attrs = {
                    **it["properties"],
                    IDENTITY: it["id"],
                    DOCUMENT: document,
                    REMOTE: signature,
                    REVISION: it.get("revision") or "",
                    revit_branches.ROLE: (it.get("relations") or {}).get("role") or "",
                    relations.KEY: relations.store(it, mesh, origin / scale, scale),
                    FIELDS: json.dumps(list(it["properties"])),
                    revit_ifc_data.KEY: json.dumps(it["revitData"], ensure_ascii=False, separators=(",", ":"))
                    if it.get("revitData") else "",
                    "ifc_class": it["category"],
                    "ifc_storey": (it.get("revitData") or {}).get("level") or it["level"],
                }
                if it.get("customParameters"):
                    values = _custom_values(it["customParameters"])
                    from .bim_parameters import descriptor
                    defs = {f["name"]:descriptor(f,attrs.get("Revit.TypeId")) for f in it["customParameters"]}
                    attrs[bim._KEY] = json.dumps({"props": values, "definitions": defs}, ensure_ascii=False)
                changes[it["id"]] = (obj, mesh, origin / scale, attrs, it["name"])

            except Exception as exc:
                if not reject(key_id, exc, stage):
                    raise

        if retry and resources.site != retry.source_site:
            raise LinkError("REVIT_STALE")

        # A quick send must not move a pipe past a locally edited elbow,
        # or replace a wall while keeping a conflicting opening.
        if not reviewed and graph and changes:
            pending = list(blocked | set(conflicts))
            if retry:
                pending.extend(stale)
                pending.extend(retry.groups.keys() - retry_inputs.keys())
            affected = set()
            while pending:
                key = pending.pop()
                if key not in affected:
                    affected.add(key)
                    pending.extend(graph.get(key, ()))
            if affected.intersection(changes) and report is None:
                raise LinkError("REVIT_RELATED")
            if report:
                for key in affected.intersection(changes):
                    report.failed[key] = "REVIT_RELATED"

        # Prepare all meshes before modifying the scene. Hosts and MEP
        # branches share a rollback boundary, independent instances do not.
        failed = report.failed if report else {}
        skip = set()
        for key in failed:
            if key not in skip:
                skip.update(relations.component(graph, key))
        if created and target is None:
            target = bpy.data.collections.new("Revit · Lumora")
            made_collection = True
            target[DOCUMENT] = document
            # Keep a new collection off the active dependency graph until the
            # final commit. Redrawing thousands of partially linked objects
            # on each timer event can dwarf the actual mesh work.

        def install(obj, mesh, position, attrs, incoming_name):
            old_keys = set(json.loads(obj.get(FIELDS, "[]")))
            if reviewed and bim.edits(obj):
                old_keys.add(bim._KEY)
            if obj.data != mesh:
                if getattr(scene, "lm_revit_bonsai", False) and (prior := bonsai_sync.migrate(obj)):
                    # The rollback record must cover the migration as well.
                    attrs[bonsai_sync.KEY] = prior
                keys = old_keys | set(attrs) | {LOCAL, SHAPE}
                undo.append((obj, obj.data, obj.location.copy(), obj.rotation_euler.copy(), obj.scale.copy(),
                             {k: obj.get(k) for k in keys}, obj.name))
                obj.data = mesh
                if reviewed:
                    obj.name = incoming_name
                    obj.rotation_euler = (0, 0, 0)
                    obj.scale = (1, 1, 1)
            obj.location = position
            for k in old_keys - attrs.keys():
                if k in obj:
                    del obj[k]
            for k, v in attrs.items():
                obj[k] = v
            obj[LOCAL] = _local_state(obj) or ""
            obj[SHAPE] = _local_state(obj, shape_only=True) or ""
            if attrs[REVISION]:
                return history.record(obj, attrs[REVISION], native=native.get(attrs[IDENTITY]),
                                      document=document, key=attrs[IDENTITY])

        remaining = set(changes)
        committed = set()
        processed = 0
        for start in changes:
            if start not in remaining:
                continue
            group = (relations.component(graph, start) & remaining) if start in graph else {start}
            remaining.difference_update(group)
            marker = len(undo)
            records = {}
            if not group.intersection(skip):
                try:
                    for key in sorted(group):
                        if reviewed:
                            yield "install", processed, len(changes), key
                        processed += 1
                        obj, mesh, *args = changes[key]
                        fresh = obj.data == mesh
                        record = install(obj, mesh, *args)
                        if fresh:
                            target.objects.link(obj)
                        if record:
                            records[key] = record
                except Exception as exc:
                    if not reject(key, exc, "REVIT_OBJECT"):
                        raise
                    restore(undo[marker:])
                    del undo[marker:]
                else:
                    entries.update(records)
                    committed.update(group)
                    continue
            processed = len(changes) - len(remaining)
            for key in group:
                failed.setdefault(key, "REVIT_RELATED")

        # Dispose only objects and meshes not committed. The global rollback
        # below remains responsible for shared storage and scene failures.
        installed = {changes[k][0] for k in committed}
        touched.extend(changes[k][0] for k in changes if k in committed)
        previous = [row[1] for row in undo]
        if failed:
            # Older senders have no return channel. If nothing could be
            # installed keep the comparison open for manual recovery.
            if not committed and not report.path and reviewed:
                key = next(iter(failed))
                error = LinkError(failed[key])
                error.piece = key
                raise error
            unused = [obj for obj in created if obj not in installed]
            created = [obj for obj in created if obj in installed]
            if unused:
                bpy.data.batch_remove(ids=unused)
            unused = [mesh for mesh in meshes if not mesh.users]
            meshes = [mesh for mesh in meshes if mesh.users]
            if unused:
                bpy.data.batch_remove(ids=unused)
            for key, mat in list(materials.items()):
                if not mat.users:
                    bpy.data.materials.remove(mat)
                    del materials[key]
            resources.cleanup()
            if made_collection and not created:
                bpy.data.collections.remove(target)
                made_collection, target = False, None
            # Never delete from a partial model.
            report.deferred = len(remove)
            remove = ()
        if report:
            report.success.update(committed)
        for n, obj in enumerate(remove):
            if reviewed:
                yield "remove", n, len(remove), obj[IDENTITY]
            collection, = obj.users_collection
            collection.objects.unlink(obj)
            detached.append((collection, obj))
            entries.pop(obj[IDENTITY], None)
        if reviewed:
            yield "save", 0, 1, None
        # No more suspension points once the history and the reply can be published.
        if made_collection:
            scene.collection.children.link(target)
        ctx.view_layer.update()
        if resources.site and (committed or not failed):
            exchange.save_site(scene, document, resources.site)
        if committed or not failed or kept:
            resources.families.save(scene, document, entries, lambda: history.save(scene, document, entries))
    except (Exception, GeneratorExit):
        if scene.get(site_key) != old_site:
            if old_site is None:
                del scene[site_key]
            else:
                scene[site_key] = old_site
        for collection, obj in detached:
            collection.objects.link(obj)
        restore(undo)
        # Free only this transaction's new data. Removing thousands of IDs
        # one at a time repeatedly scans Blender's entire dependency graph.
        discard = [*created, *meshes, *materials.values()]
        if made_collection:
            discard.append(target)
        if discard:
            bpy.data.batch_remove(ids=discard)
        resources.cleanup()
        raise
    orphan_meshes = {mesh for mesh in previous if mesh.users == 0}
    old_materials = {mat for mesh in orphan_meshes for mat in mesh.materials if mat}
    discard = [*orphan_meshes, *(obj for _, obj in detached if obj.users == 0)]
    if discard:
        bpy.data.batch_remove(ids=discard)
    for mat in old_materials:
        if mat.users == 0 and mat.get("_lumora_revit_material"):
            images = {n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"
                      and n.image and n.image.get("_lumora_texture")} if mat.use_nodes else set()
            bpy.data.materials.remove(mat)
            for image in images:
                if not image.users:
                    bpy.data.images.remove(image)
    for obj in ctx.selected_objects:
        obj.select_set(False)
    active = None
    for obj in touched:
        if obj and ctx.view_layer.objects.get(obj.name) == obj and obj.visible_get():
            obj.select_set(True)
            active = active or obj
    if active is not None:
        ctx.view_layer.objects.active = active
    # Fast transfers run in the queue timer, outside an UNDO operator.
    # Preserve this state before the first G / rehost can be undone.
    if committed and not reviewed and not bpy.app.background and bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Recibir de Revit")
    result = dict(count=len(touched) + len(detached) + len(failed) + len(conflicts),
                  deleted=len(detached), collection=target.name if target else "", created=len(created),
                  updated=len(previous), kept=kept, conflicts=len(conflicts), examples=conflicts[:6])
    # A rebuilt mesh is successful only after its connected group and
    # the shared history commit. The remote fingerprint remains the original.
    repaired = {k: stats for k, stats in repairs.items() if k in committed}
    result["repaired"] = len(repaired)
    # A Bonsai failure must never turn a committed import into a failed Revit send.
    from . import bonsai_project
    try:
        pending_ifc = {o[IDENTITY] for o in touched if not o.get(bonsai_sync.KEY)}
        bonsai_project.on_commit(scene, document, committed | pending_ifc)
    except Exception:
        import traceback
        traceback.print_exc()
    if report:
        report.repaired = repaired
        if report.path:
            # Creating a retry offer is optional. Never roll back an already
            # committed application if an unrelated local anchor is ambiguous.
            try:
                revit_retessellate.offer(report, document, scene_scope(scene),
                    scene.get(site_key), resources.site, entries, graph, retry_inputs, index,
                    revit_review._stamp, retry, detail_pass)
            except (LinkError, SyncError, ReferenceError, RuntimeError, ValueError):
                revit_retessellate.clear()
                report.mesh_groups = {}
                report.waiting_for_detail = False
        return report.finish(result)
    return result


# One anonymous, bounded spool per local link. No partial collection is
# attached to the active scene until the sender confirms the whole stream.
_transfer = None
_snapshot = None
_receipt = None


def reset():
    global _transfer, _snapshot, _receipt
    _receipt = None
    if _snapshot is not None:
        _snapshot.close()
        _snapshot = None
    if _transfer is not None:
        _transfer["file"].close()
        _transfer = None


_session_id = uuid4().hex
_next_cleanup = 0


@bpy.app.handlers.persistent
def new_session(*_):
    global _session_id
    _session_id = uuid4().hex
    revit_retessellate.clear()
    reset()


def _cache():
    local = os.environ.get("LOCALAPPDATA") or bpy.utils.user_resource("CONFIG")
    return Path(local) / "Lumora" / "Transfers" / "Blender-v1"


def scene_scope(scene):
    name = os.path.normcase(os.path.realpath(bpy.data.filepath)) if bpy.data.filepath else (
        _session_id + str(scene.as_pointer()))
    return fingerprint([name, scene.name, scene.unit_settings.scale_length])


def transfer(message):
    from . import revit_review
    b = message.get("batch")
    _check(message.get("format") == FORMAT and message.get("units") == "m" and isinstance(b, dict))
    _check(message.get("selected") is b.get("selected"))
    document = _document(b)
    scene = bpy.context.scene
    scope = scene_scope(scene)
    automatic = message.get("type") == revit_retessellate.ACTION
    _check(automatic == (b.get("retrySource") is not None))
    if b.get("op") != "close":
        if automatic and b.get("op") == "begin":
            revit_retessellate.require(b, scope, scene.get(exchange.site_key(document)))
        if _transfer or _snapshot:
            raise LinkError("REVIT_BUSY")
        if bpy.context.mode != "OBJECT":
            raise LinkError("REVIT_OBJECT_MODE")
        if revit_review.active() and b.get("op") not in ("commit", "status", "begin"):
            raise LinkError("REVIT_REVIEW_BUSY")

    def publish(stream, count):
        if revit_review.active():
            raise LinkError("REVIT_REVIEW_BUSY")
        path = revit_feedback.ticket(document, b["transfer"])
        retry = None
        if automatic:
            if not path:
                raise LinkError("REVIT_STALE")
            retry = revit_retessellate.require(b, scope, scene.get(exchange.site_key(document)))
        else:
            revit_retessellate.clear()
        if b["review"]:
            receipt = revit_review.stage(
                stream, count, document,
                allow_deletes=not b["selected"] and message.get("type") in history.TRACKED,
                omitted=b.get("omitted", 0), retry_only=b.get("retryOnly", False))
            revit_review._session.transfer_id = b["transfer"]
            revit_review._session.ticket = path
            receipt["applicationReceipt"] = bool(path)
            receipt["canRetriangulate"] = bool(path)
            return receipt
        report = revit_feedback.Report(path) if path else None
        result = _publish(_pieces(stream, count), document, report=report, retry=retry,
                          detail_pass=b.get("detailPass", 0))
        if result.get("feedbackError") or automatic:
            revit_review.show_result(result, report, detail_pass=b.get("detailPass", 0))
        return result

    try:
        result = connector_resume.exchange(_cache(), b, scope, _session_id,
            lambda: _export(message, document, streaming=True), publish)
        receipt = result.get("result")
        if receipt and receipt.get("pending") and getattr(revit_review._session, "transfer_id", None) != b["transfer"]:
            raise LinkError("REVIT_UNCERTAIN")
        return result
    except SyncError as exc:
        raise LinkError("REVIT_" + str(exc)) from exc
    except OSError as exc:
        raise LinkError("REVIT_STORAGE") from exc
    except (ValueError, KeyError) as exc:
        raise LinkError("REVIT_INTEGRITY") from exc


def expire():
    global _next_cleanup
    if time.monotonic() >= _next_cleanup:
        _next_cleanup = time.monotonic() + 900
        try:
            connector_resume.purge(_cache())
        except (OSError, SyncError):
            pass
    if (_transfer is not None and time.monotonic() - _transfer["last"] > 300
            or _snapshot is not None and time.monotonic() - _snapshot.last > 300
            or _receipt is not None and time.monotonic() - _receipt[2] > 300):
        reset()


def _pieces(stream, count):
    ids = set()
    stream.seek(0)
    while line := stream.readline(LINE + 1):
        if len(line) > LINE or not line.endswith(b"\n") or len(ids) >= count:
            raise LinkError("REVIT_SEQUENCE")
        try:
            item = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise LinkError("REVIT_INVALID") from exc
        _validate(dict(format=FORMAT, units="m", elements=[item]), single=True)
        if item["id"] in ids:
            raise LinkError("REVIT_DUPLICATE")
        if item.get("relations") is not None:
            relations.validate(item["relations"], item["id"])
        ids.add(item["id"])
        yield item
    if len(ids) != count:
        raise LinkError("REVIT_SEQUENCE")


def batch(message):
    global _transfer, _receipt
    expire()
    b = message.get("batch")
    _check(message.get("format") == FORMAT and message.get("units") == "m" and isinstance(b, dict))
    key, index, op = b.get("transfer"), b.get("index"), b.get("op")
    _check(isinstance(key, str) and len(key) == 32 and type(index) is int and index >= 0)
    document = _document(b)
    from . import revit_review
    review = message.get("type") == "lumora.blender.revitReview"
    if review or message.get("type") == "lumora.blender.revitSync":
        _check(document)
    if _snapshot is not None or (_transfer is not None and _transfer["key"] != key):
        raise LinkError("REVIT_BUSY")
    if op == "commit" and _receipt and _receipt[0] == b:
        return _receipt[1]
    if revit_review.active():
        raise LinkError("REVIT_REVIEW_BUSY")
    if op == "abort":
        reset()
        return {"aborted": True}
    try:
        scene = bpy.context.scene
        if bpy.context.mode != "OBJECT":
            raise LinkError("REVIT_OBJECT_MODE")
        if _transfer is None and op == "append" and index == 0:
            _receipt = None
            _transfer = dict(
                document=document, key=key, review=review,
                index=0,
                scene=scene,
                scale=scene.unit_settings.scale_length,
                last=time.monotonic(),
                file=tempfile.TemporaryFile(),
            )
        t = _transfer
        if (
            not t
            or t["document"] != document
            or t["review"] != review
            or t["scene"] != scene
            or t["scale"] != scene.unit_settings.scale_length
            or type(b.get("bytes")) is not int
            or b["bytes"] < 0
        ):
            raise LinkError("REVIT_SEQUENCE")
        stream = t["file"]
        if op == "append":
            data = b.get("data")
            _check(isinstance(data, str) and 0 < len(data) <= 4 * ((BLOCK + 2) // 3))
            try:
                raw = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise LinkError("REVIT_INVALID") from exc
            if index == t["index"] - 1 and b["bytes"] + len(raw) == stream.tell():
                stream.seek(b["bytes"])
                if stream.read(len(raw)) != raw:
                    raise LinkError("REVIT_SEQUENCE")
                t["last"] = time.monotonic()
                return {"bytes": stream.tell()}
            if index != t["index"] or b["bytes"] != stream.tell():
                raise LinkError("REVIT_SEQUENCE")
            if len(raw) > BLOCK or stream.tell() + len(raw) > LIMIT:
                raise LinkError("REVIT_TRANSFER_LIMIT")
            stream.write(raw)
            t["index"] += 1
            t["last"] = time.monotonic()
            return {"bytes": stream.tell()}
        if index != t["index"] or b["bytes"] != stream.tell():
            raise LinkError("REVIT_SEQUENCE")
        _check(op == "commit" and type(b.get("count")) is int and 1 <= b["count"] <= MAX_ITEMS)
        if review:
            result = revit_review.stage(stream, b["count"], document)
            _transfer = None  # review now owns the validated file
        else:
            result = _publish(_pieces(stream, b["count"]), document)
            reset()
        _receipt = (b.copy(), result, time.monotonic())
        return result
    except OSError as exc:
        reset()
        raise LinkError("REVIT_STORAGE") from exc
    except Exception:
        reset()
        raise


def _rgb(material):
    if not material:
        return [185] * 3
    return [round(255 * min(1, max(0, v)) ** (1 / 2.2)) for v in material.diffuse_color[:3]]


def _export(message, document="", streaming=False):
    ctx = bpy.context
    from . import bonsai_return, bonsai_sync, scene as scene_api
    native_sizes = message.get("type") == bonsai_return.ACTION
    continuous_nesting = native_sizes or message.get("type") == bonsai_return.V26
    nesting = continuous_nesting or message.get("type") == bonsai_return.V25
    angles = nesting or message.get("type") == bonsai_return.V24
    templates = angles or message.get("type") == bonsai_return.V23
    native_surface = templates or message.get("type") == bonsai_return.V22
    continuous = native_surface or message.get("type") == bonsai_return.V21
    spatial = continuous or message.get("type") == bonsai_return.V20
    adaptive = spatial or message.get("type") == bonsai_return.V19
    generate = adaptive or message.get("type") == bonsai_return.V18
    sources = generate or message.get("type") == bonsai_return.V17
    choose_type = sources or message.get("type") == bonsai_return.V16
    reconstruct = choose_type or message.get("type") == bonsai_return.V15
    returning = reconstruct or message.get("type") == bonsai_return.LEGACY
    tool, f = scene_api._bonsai_file() if returning else (None, None)
    projects = f.by_type("IfcProject") if f else []
    project = projects[0].GlobalId if len(projects) == 1 else None
    if returning:
        message = dict(message, type=history.ACTION)
    tracking = message.get("type") in history.TRACKED
    portable = tracking or message.get("type") == "lumora.blender.revitTransfer2"
    entries = history.read(ctx.scene, document) if tracking else {}
    anchor = scene_scope(ctx.scene) if tracking else None
    resources = exchange.Resources()
    site = exchange.read_site(ctx.scene, document) if portable else None
    if ctx.mode != "OBJECT":
        raise LinkError("REVIT_OBJECT_MODE")
    _check(type(message.get("selected")) is bool)
    candidates = ctx.selected_objects if message["selected"] else ctx.visible_objects
    candidates = revit_branches.prepare(ctx.scene, candidates, document, message["selected"])
    scale = ctx.scene.unit_settings.scale_length or 1
    graph = ctx.evaluated_depsgraph_get()
    count = 0
    # Blender duplicates copy custom properties. Keep the identity on the
    # original. An ambiguous copy of a bound Revit element requires review.
    owners = {}
    ambiguous = set()
    for existing in ctx.scene.objects:
        if isinstance(existing.get(IDENTITY), str):
            key = (existing.get(DOCUMENT, ""), existing[IDENTITY])
            if key in owners and (key[0] or key[1].startswith("revit-")):
                ambiguous.add(key)
            owners.setdefault(key, existing)
    nv = nf = 0
    for obj in candidates:
        if obj.type not in {"MESH", "CURVE", "FONT", "SURFACE"}:
            continue
        scope = obj.get(DOCUMENT, "")
        if document and scope and scope != document:
            continue
        evaluated = obj.evaluated_get(graph)
        # A local wall cut is derived from the opening. Only send the
        # opening edit to Revit, never a new wall inferred from its preview.
        base_wall = (obj.type == "MESH" and obj.data.get(revit_preview.CUTS)
                     and revit_preview.intact(obj.data))
        mesh = revit_preview.original(obj.data) if base_wall else evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            if not mesh.loop_triangles:
                continue
            nv += len(mesh.vertices)
            nf += len(mesh.loop_triangles)
            if streaming and (len(mesh.vertices) > 1500000 or len(mesh.loop_triangles) > 2500000):
                raise LinkError("REVIT_PIECE_LIMIT")
            if not streaming and (nv > MAX_VERTICES or nf > MAX_FACES or count >= MAX_ELEMENTS):
                raise LinkError("REVIT_LIMIT")
            mw = evaluated.matrix_world
            vertices = [[round(x * scale, 7) for x in mw @ v.co] for v in mesh.vertices]
            finishes, images, uvs = [], {}, None
            if len(mesh.materials) > 256:
                raise LinkError("REVIT_MATERIAL_LIMIT")
            for slot in mesh.materials:
                name = slot.name if slot else "Lumora"
                if slot and name == slot.get("_lumora_initial_name"):
                    name = slot["_lumora_revit_name"]
                finish = dict(name=name, color=_rgb(slot))
                if portable and slot:
                    finish["pbr"] = exchange.surface(
                        slot, resources, images, finish, mesh.uv_layers.active.name if mesh.uv_layers.active else None)
                finishes.append(finish)
            per_face = [t.material_index for t in mesh.loop_triangles] if finishes else []
            flip = mw.to_3x3().determinant() < 0
            if portable and mesh.uv_layers.active:
                data = mesh.uv_layers.active.data
                uvs = [float(c) for t in mesh.loop_triangles for i in list(t.loops)[:: -1 if flip else 1]
                       for c in data[i].uv]
            faces = [list(t.vertices)[:: -1 if flip else 1] for t in mesh.loop_triangles]
        finally:
            if not base_wall:
                evaluated.to_mesh_clear()
        entity = bonsai_return.source(tool, f, obj, document) if returning else None
        identity = obj.get(IDENTITY)
        if not isinstance(identity, (str, type(None))) or (scope, identity) in ambiguous:
            raise LinkError("REVIT_DUPLICATE")
        if not identity or owners.get((scope, identity)) != obj:
            if returning and obj.get(bonsai_sync.KEY):
                raise LinkError("REVIT_DUPLICATE")
            if obj.library:
                raise LinkError("REVIT_DUPLICATE")
            identity = "blend-" + uuid4().hex
            obj[IDENTITY] = identity
        category, level = bim.metadata(obj, entity if not scope else None)
        color = _rgb(obj.active_material)
        props = {
            k: str(v)[:512]
            for k, v in bim.properties(obj).items()
            if 0 < len(k.encode()) <= 63
            and not k.startswith("_")
            and (not isinstance(v, float) or math.isfinite(v))
        }
        from . import technical, ifc_technical, structural_panel

        if sheet := technical.stored(obj):
            # Keep the transfer limit. Send a brief identification, never inspection evidence.
            info = ifc_technical.groups(sheet)
            short = {
                "LM.Spec.Code": sheet["spec"]["code"],
                "LM.Spec.Title": sheet["spec"]["title"],
                "LM.Spec.Discipline": sheet["discipline"],
            }
            for group in ifc_technical.FIELDS:
                short.update({"LM.IFC." + k: v for k, v in info.get(group, {}).items()})
            props = {**props, **short}
        # Place current structural warnings before the generic 64-field cutoff.
        current = {k: str(v)[:512] for k, v in structural_panel.properties(obj).items()}
        props = {**current, **{k: v for k, v in props.items() if not k.startswith(structural_panel.PREFIX)}}
        piece = dict(
            id=identity,
            name=obj.name,
            category=category,
            level=level,
            vertices=vertices,
            faces=faces,
            color=color,
            properties=dict(list(props.items())[:64]),
            section=None if obj.data.get(revit_preview.ROUTE) else _section(obj, category, vertices),
            fitting=_fitting(obj, category, scale),
        )
        if message.get("type") in (history.ACTION,history.V12):
            if fields := _parameters(obj):
                if message.get("type")==history.V12 and any(f.get("unit") or f.get("scope")=="type" for f in fields):
                    raise LinkError("REVIT_INVALID")
                piece["customParameters"] = fields
                if (obj.get(REVISION) and obj.get(SHAPE) and obj[SHAPE] == _local_state(obj, shape_only=True)
                        and not obj.data.get(revit_preview.ROUTE)):
                    piece["parametersOnly"] = True
        if not count and site:
            piece["site"] = site
        if images:
            piece["images"] = images
        if uvs is not None:
            piece["uvs"] = uvs
        if finishes:
            piece.update(finishes=finishes, faceFinishes=per_face)
        if obj.get(relations.KEY):
            piece["relations"] = relations.export(obj, mw, scale)
        if obj.get(REVISION):
            piece["revision"] = obj[REVISION]
            if obj.get(LOCAL):
                piece["edited"] = _local_state(obj) != obj[LOCAL]
        if tracking:
            baseline = entries.get(identity)
            value = history.stamp(obj, piece)
            if baseline and baseline.get("stamp"):
                piece["revision"] = baseline["revision"]
                piece["edited"] = baseline["stamp"] != value
            elif baseline and obj.name != baseline["name"]:
                piece["edited"] = True
            if message.get("type") in (history.ACTION, history.V12, history.V11, history.V10, history.V9, history.V8, history.V7, history.V6, history.PREVIOUS, "lumora.blender.revitTransfer4"):
                history.attach_native(piece, baseline, document)
                if message["type"] not in (history.ACTION, history.V12, history.V11):
                    history.require(not history.needs_coupler_client(piece.get("native", {})))
                if message["type"] not in (history.ACTION, history.V12, history.V11, history.V10):
                    history.require(not history.coupler_notes(piece.get("native", {})))
                if message["type"] not in (history.ACTION, history.V12, history.V11, history.V10, history.V9):
                    history.require(not history.needs_generator_client(piece.get("native", {})))
                if message["type"] not in (history.ACTION, history.V12, history.V11, history.V10, history.V9, history.V8):
                    history.require(not history.advanced_bars(piece.get("native", {})))
                if message["type"] not in (history.ACTION, history.V12, history.V11, history.V10, history.V9, history.V8, history.V7):
                    history.require(not history.specialized(piece.get("native", {})))
                if message["type"] == history.PREVIOUS:
                    # A 0.133 receiver cannot safely restore a partial multi-tag or a viewless lock.
                    history.require(not any(history.extended(n) for n in piece.get("native", {}).get("notes", [])))
                if message["type"] == "lumora.blender.revitTransfer4":
                    if "native" in piece:
                        piece["native"] = {k: v for k, v in piece["native"].items() if k not in ("rfa", "notes", "omitted")}
                else:
                    resources.families.export(piece, ctx.scene, document)
            piece.update(stamp=value, scope=anchor)
            if returning:
                bonsai_return.attach(obj, entity, f, project, piece, document, scale, reconstruct, choose_type, sources, generate, adaptive, spatial, continuous, native_surface, templates, angles, nesting, continuous_nesting, native_sizes)
        count += 1
        if streaming:
            _validate(dict(format=FORMAT, units="m", elements=[piece]), single=True)
        yield piece
    if tracking and not message["selected"]:
        for deletion in history.missing(entries, document, anchor):
            if not count and site:
                deletion["site"] = site
            count += 1
            yield deletion
    if not count:
        raise LinkError("REVIT_EMPTY")


def send(message):
    # Keep the v1 single-message contract for older clients.
    result = dict(format=FORMAT, units="m", elements=list(_export(message)))
    _validate(result)
    return result


def read(message):
    global _snapshot
    expire()
    b, selected = message.get("batch"), message.get("selected")
    _check(message.get("format") == FORMAT and message.get("units") == "m" and isinstance(b, dict))
    key, index, offset = b.get("transfer"), b.get("index"), b.get("bytes")
    document = _document(b)
    _check(document and type(selected) is bool and isinstance(key, str) and len(key) == 32
           and type(index) is int and index >= 0 and type(offset) is int and offset >= 0)
    if _transfer or (_snapshot and (_snapshot.transfer, _snapshot.document, _snapshot.selected) != (key, document, selected)):
        raise LinkError("REVIT_BUSY")
    if b.get("op") == "close":
        reset()
        return {"closed": True}
    _check(b.get("op") == "read")
    from . import revit_review
    if revit_review.active():
        raise LinkError("REVIT_REVIEW_BUSY")
    try:
        if _snapshot is None:
            if index or offset:
                raise LinkError("REVIT_SEQUENCE")
            reset()
            _snapshot = Snapshot(key, document, selected, _export(message, document, streaming=True))
        return _snapshot.read(index, offset)
    except SyncError as exc:
        reset()
        raise LinkError("REVIT_" + str(exc)) from exc
    except OSError as exc:
        reset()
        raise LinkError("REVIT_STORAGE") from exc


def _section(obj, category, vertices):
    """Recover the two end sections of a straight MEP run in evaluated world metres.

    Do not replace an elbow, offset, taper, distorted or incomplete ring by
    the line between its ports. A missing descriptor retains the mesh.
    """
    if category not in ("IfcPipeSegment", "IfcDuctSegment", "IfcPump", "IfcValve", "IfcTank"):
        return None
    guard = obj.get("LM.Guard.Device") if obj.get("LM.Guard.Part") == "BODY" else None
    equipment = category in ("IfcPump", "IfcValve", "IfcTank")
    if (
        equipment
        and not guard
        and obj.get("CAD.MEP.Inline", obj.get("CAD.MEP.Part")) not in ("PUMP", "VALVE")
    ):
        return None
    if len(vertices) > 2048 or len(vertices) < 8:
        return None
    pts = list(map(Vector, vertices))

    def center(ring):
        return sum(ring, Vector()) / len(ring)

    if equipment:
        if len(pts) % 16 or len(pts) < 48:
            return None
        start, end = center(pts[:16]), center(pts[-16:])
        axis = (end - start).normalized()
        profile = []
        for i in range(0, len(pts), 16):
            ring = pts[i : i + 16]
            distance = (center(ring) - start).dot(axis)
            c = start + distance * axis
            radius = (ring[0] - c).length
            if any(abs((p - c).length - radius) > 0.0001 or abs((p - c).dot(axis)) > 0.0001 for p in ring):
                return None
            profile.append([round(distance, 6), round(radius, 6)])
        if (end - start).length < 0.005:
            return None
        from .cad_water import PUMP

        reverse = category == "IfcPump" and json.loads(obj.get(PUMP, "{}")).get("reverse") is True
        return dict(
            start=list(start),
            end=list(end),
            width=profile[0][1] * 2,
            height=0,
            profile=profile,
            reverse=reverse,
            protection=dict(
                kind=guard,
                liters=obj.get("LM.Guard.CapacityL", 0),
                precharge=obj.get("LM.Guard.PrechargeBar", 0),
                setting=obj.get("LM.Guard.SettingBar", 0),
                outDn=obj.get("LM.Guard.ExhaustDNmm", 0),
            )
            if guard
            else None,
        )
    # Plane normals of cap triangles also work for ordinary Blender cylinders
    # whose vertices are interleaved instead of ordered by ring.
    if len(pts) % 2:
        return None
    n = len(pts) // 2
    if (category == "IfcPipeSegment" and n < 8) or (category == "IfcDuctSegment" and n != 4):
        return None
    candidates = [center(pts[n:]) - center(pts[:n])]
    if n >= 8:
        for i in range(min(len(pts) - 2, 8)):
            candidates.append((pts[i + 1] - pts[i]).cross(pts[i + 2] - pts[i]))
        # In a cylinder an axial edge can also give the axis directly.
        candidates.extend(p - pts[0] for p in pts[1:5])
    for axis in candidates:
        if not axis.length:
            continue
        axis.normalize()
        projected = sorted(((p - pts[0]).dot(axis), i) for i, p in enumerate(pts))
        if (
            projected[-1][0] - projected[0][0] < 0.005
            or projected[n - 1][0] - projected[0][0] > 0.0001
            or projected[-1][0] - projected[n][0] > 0.0001
        ):
            continue
        lo = [pts[i] for _, i in projected[:n]]
        hi = [pts[i] for _, i in projected[n:]]
        a, b = center(lo), center(hi)
        if (b - a).cross(axis).length > 0.0001:
            continue
        offsets = [p - a for p in lo] + [p - b for p in hi]
        if category == "IfcPipeSegment":
            r = offsets[0].length
            if r < 0.0005 or any(abs(p.length - r) > 0.0001 for p in offsets):
                continue
            width, height = 2 * r, 0
        else:
            side = Vector((0, 0, 1)).cross(axis)
            if side.length < 1e-5:
                side = Vector((1, 0, 0))
            side.normalize()
            up = axis.cross(side)
            width, height = 2 * abs(offsets[0].dot(side)), 2 * abs(offsets[0].dot(up))
            if min(width, height) < 0.001 or any(
                abs(2 * abs(p.dot(side)) - width) > 0.0001 or abs(2 * abs(p.dot(up)) - height) > 0.0001
                for p in offsets
            ):
                continue
        return dict(
            start=list(a),
            end=list(b),
            width=width,
            height=height,
            # Only legacy untrimmed branches touch the main's axis. Physical
            # branches end at an explicit socket and cannot be tapped again.
            branchOf=obj.get("LM.Guard.Host") if obj.get("LM.Guard.Part") == "BRANCH"
                and not obj.get("_lumora_guard_ports") else None,
        )
    return None


def _fitting(obj, category, scale):
    from . import cad_live, cad_live_geometry

    part = obj.get("CAD.MEP.Part")
    if (
        category not in ("IfcPipeFitting", "IfcDuctFitting")
        or part not in ("TEE", "BEND", "REDUCER")
        or obj.modifiers
    ):
        return None
    data = json.loads(obj.get(cad_live.SOURCE, "{}"))
    if data.get("kind") != "block" or data.get("category") != category:
        return None
    result = cad_live_geometry.run(obj, data, scale)
    if not result or len(result["ports"]) != (3 if part == "TEE" else 2):
        return None
    return dict(kind=part, ports=result["ports"])
