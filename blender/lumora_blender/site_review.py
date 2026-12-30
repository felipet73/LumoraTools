"""Coordinate Civil TINs and CAD face sets with existing Revit and plan geometry."""
from array import array
from hashlib import sha256
import json
from xml.etree.ElementTree import ParseError

import bpy
from mathutils import Vector

from . import model_files, revit_exchange, revit_link, revit_review, road_geometry, site_civil, site_dxf, site_solids
from .link import LinkError
from .coordination import SITE_PREFIX, survey_sites
from .site_geometry import MAX_BYTES, earthwork, landxml, local, require, triple

SOURCE = "_lumora_site_link"
PART = "_lumora_site_part"


def _dump(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _digest(value):
    return sha256(_dump(value).encode()).hexdigest()


def _label(value, limit=240):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit and "\0" not in value)
    return value.strip()


def _sites(scene):
    yield from survey_sites(scene)
    documents = sorted({o[revit_link.DOCUMENT] for o in scene.objects if o.get(revit_link.DOCUMENT)})
    for document in documents:
        site = revit_exchange.read_site(scene, document)
        if site:
            yield document, site


def _stamp(obj):
    if (obj.type != "MESH" or obj.library or obj.override_library or obj.data.library
            or obj.data.users != 1 or obj.parent or obj.modifiers or obj.constraints
            or obj.data.animation_data or any(not k.startswith("Lumora.") for k in obj.data.keys())
            or obj.animation_data or obj.data.shape_keys or obj.vertex_groups or obj.data.uv_layers
            or obj.data.color_attributes or len(obj.data.materials) > 1 or len(obj.users_scene) != 1
            or any(not a.is_internal and a.name not in {"position", "sharp_face"} for a in obj.data.attributes)):
        return None
    mesh = obj.data
    h = sha256(_dump([[*v] for v in obj.matrix_basis]).encode())
    if obj.get(PART, "").startswith(("AXIS/", "PROFILE/", "CORRIDOR/", "NETWORK/")):
        metadata = [mesh.get("Lumora.Civil"), mesh.get("Lumora.Marco")]
        if not all(isinstance(x, str) for x in metadata):
            return None
        h.update(_dump(metadata).encode())
    for items, prop, width, code in ((mesh.vertices, "co", 3, "f"), (mesh.loops, "vertex_index", 1, "i"),
                                     (mesh.polygons, "loop_total", 1, "i"), (mesh.edges, "vertices", 2, "i")):
        data = array(code, [0]) * (len(items)*width)
        items.foreach_get(prop, data)
        h.update(data)
    smooth = array("b", [0]) * len(mesh.polygons)
    mesh.polygons.foreach_get("use_smooth", smooth)
    h.update(smooth)
    return h.hexdigest()


def _sources(scene):
    for key in scene.keys():
        if key.startswith("_lm_terrain_"):
            try:
                d = json.loads(scene[key])
                yield dict(key=key, source=d["source"], kind=d["kind"], drawing=d["drawing"],
                           frame=d["frame"], revision=d["revision"])
            except (ValueError, KeyError, TypeError):
                continue


def _frame(message, scene, info):
    document = _label(message.get("frame"))
    if document == "local":
        site = dict(origin=[0.,0.,0.], x=[1.,0.], y=[0.,1.], epsg=0)
    elif document == "origin":
        origin = triple(message["origin"])
        site = dict(origin=list(origin), x=[1.,0.], y=[0.,1.], epsg=info["epsg"])
    else:
        site = dict(_sites(scene)).get(document)
        require(site and site.get("scale", scene.unit_settings.scale_length) == scene.unit_settings.scale_length, "SITE_FRAME")
    require(not (site["epsg"] > 0 and info["epsg"] and site["epsg"] != info["epsg"]), "SITE_CRS")
    return dict(document=document, **{k: site[k] for k in ("origin", "x", "y", "epsg")})


def _measure(parts, message):
    ids = message.get("compare")
    if not ids:
        return None
    require(isinstance(ids, list) and len(ids) == 2 and ids[0] != ids[1])
    try:
        return earthwork(parts[ids[0]], parts[ids[1]])
    except ValueError:
        return {"warning": "SITE_DOMAIN"}


def _inspect(scene, message):
    name = _label(message["name"])
    source = _label(message["source"], 120)
    revision = message["revision"]
    require(type(revision) is int and 0 < revision <= 2147483647)
    require(isinstance(message["base64"], str) and len(message["base64"]) <= 4*((MAX_BYTES+2)//3), "SITE_LIMIT")
    raw = model_files.decode(message["base64"])
    if name.lower().endswith(".lmcad"):
        kind = "solid"
        items, info = site_solids.read(raw)
    elif name.lower().endswith(".dxf"):
        kind = "dxf"
        items, info = site_dxf.read(raw, message.get("unit"))
    else:
        require(name.lower().endswith((".xml", ".landxml")))
        kind = "tin"
        items, info = landxml(raw)
    require(len(items) <= 2000, "SITE_LIMIT")
    parts = {item.key: item for item in items}
    frame = _frame(message, scene, info)
    scale = scene.unit_settings.scale_length
    namespace = _digest([kind, source.casefold()])
    ledger = "_lm_terrain_" + namespace[:32]
    history = json.loads(scene.get(ledger, "{}"))
    if info["drawing"]:
        require(not any(s["kind"] == kind and s["drawing"] == info["drawing"] and s["key"] != ledger for s in _sources(scene)), "SITE_ID")
    file_hash = sha256(raw).hexdigest()
    version = _digest([file_hash, frame, info["unit"], scale])
    require(not history or history["frame"] == frame and history["scale"] == scale, "SITE_FRAME")
    require(not history or not history["drawing"] or history["drawing"] == info["drawing"], "SITE_ID")
    require(not history or revision > history["revision"] or
            revision == history["revision"] and version == history["version"], "SITE_REVISION")
    prior = history.get("parts", {})
    objects = {}
    for obj in scene.objects:
        if obj.get(SOURCE) == namespace:
            key = obj.get(PART)
            require(key and key not in objects and key in prior, "SITE_ID")
            objects[key] = obj
    rows, snapshots = [], {}
    for key, item in parts.items():
        obj = objects.get(key)
        baseline = prior.get(key)
        signature = [item.name, item.points, item.faces]
        if item.civil:
            signature.extend([item.edges, item.civil])
        remote = _digest(signature)
        stamp = _stamp(obj) if obj else None
        safe = baseline and obj and stamp and baseline["stamp"] == stamp
        references = info.get("references", {}).get(key, [])
        if not baseline:
            state = "create"
        elif references != baseline.get("references", []):
            # A different external DWG can reuse all of the original handles.
            state = "conflict"
        elif not obj:
            state = "deletedLocal"
        elif baseline["remote"] == remote:
            state = "same" if safe else "local"
        else:
            state = "update" if safe else "conflict"
        snapshots[key] = dict(stamp=stamp, remote=remote, name=item.name, references=references)
        quantities = site_civil.summary(item) if item.civil else item.measure()
        row = dict(key=key, name=item.name, state=state, **quantities)
        if references:
            row["xref"] = references
        item.points = [local(frame, p) for p in item.points]
        if item.civil and "sections" in item.civil:
            road_geometry.place(item.civil["sections"], frame)
        if key.startswith("CORRIDOR/"):
            # An incomplete Civil export must not silently downgrade a verified solid to linework.
            sections = item.civil.get("sections", [])
            cells = road_geometry.loft(sections)[1]
            solid = sum(bool(c.triangles) for c in cells)
            snapshots[key]["solidSpans"] = solid
            snapshots[key]["layerStations"] = sum(bool(s.get("layers")) for s in sections)
            if (state == "update" and baseline.get("layerStations")
                    and (not sections or snapshots[key]["layerStations"] < len(sections))):
                row["state"] = "conflict"
            if (state == "update" and baseline.get("solidSpans") and
                    (not solid or solid < len(cells) or any(not s["top"] or not s["datum"] for s in sections))):
                row["state"] = "conflict"
        if item.civil and item.civil["kind"] == "alignment":
            # A horizontal axis has no elevation. Its associated profiles carry the actual Z.
            item.points = [(x, y, 0.) for x,y,_ in item.points]
            row.pop("minimum")
            row.pop("maximum")
        require(all(max(map(abs, p)) <= 100000 for p in item.points), "SITE_DISTANCE")
        # Bounded XY linework in the same metric frame as the existing scene.
        segments = item.faces
        if item.civil:
            segments = site_civil.outline(item, max(4, 2400 // len(items)))
        stride = 1 if item.civil else max(1, len(item.faces) // max(1, 1500 // len(items)))
        row["outline"] = [[[round(item.points[i][j], 4) for j in range(2)] for i in face]
                          for face in segments[::stride]]
        rows.append(row)
    for key in sorted(prior.keys()-parts.keys()):
        rows.append(dict(key=key, name=prior[key]["name"], state="absent"))
    # Local scene session, content and placements must still match the preview.
    token = _digest([scene.as_pointer(), namespace, revision, version, name, history, snapshots, rows])
    context = []
    for obj in scene.objects:
        if obj.type == "MESH" and (obj.get(revit_link.DOCUMENT) or obj.get("CAD.Handle") or obj.get(SOURCE)):
            if obj.get(revit_link.DOCUMENT) and not frame["document"].startswith(SITE_PREFIX) and frame["document"] not in ("local", "origin", obj[revit_link.DOCUMENT]):
                continue
            corners = [(obj.matrix_world @ Vector(v))*scale for v in obj.bound_box]
            xs, ys = [v.x for v in corners], [v.y for v in corners]
            context.append([min(xs), min(ys), max(xs), max(ys)])
            if len(context) == 1000:
                break
    result = dict(rows=rows, token=token, info=info, frame=frame, revision=revision, source=source, context=context,
                  earthwork=_measure(parts, message), fileHash=file_hash,
                  revit=sum(bool(o.get(revit_link.DOCUMENT)) for o in scene.objects),
                  plan=sum(bool(o.get("CAD.Handle")) for o in scene.objects))
    if message.get("road") and message["action"] == "preview":
        from . import road_control

        result["road"] = road_control.preview(namespace, parts, frame, message["road"],
                                              (info["drawing"], revision, file_hash))
    record = dict(source=source, kind=kind, revision=revision, version=version, name=name, fileHash=file_hash, scale=scale,
                  drawing=info["drawing"], frame=frame, parts=prior)
    return result, (namespace, ledger, record, parts, objects, snapshots)


def _apply(scene, message, result, data):
    namespace, ledger, record, parts, objects, snapshots = data
    require(result["token"] == message.get("token"), "SITE_STALE")
    selected = message["selected"]
    allowed = {r["key"] for r in result["rows"] if r["state"] in ("create", "update")}
    require(isinstance(selected, list) and selected and len(set(selected)) == len(selected)
            and set(selected) <= allowed, "SITE_STALE")
    scale = record["scale"]
    meshes, created, swaps = [], [], []
    taken = {o.get(revit_link.IDENTITY) for o in scene.objects}
    collection = next((c for c in scene.collection.children if c.get(SOURCE) == namespace and not c.library), None)
    new_collection = collection is None
    try:
        if new_collection:
            collection = bpy.data.collections.new("Lumora · " + result["source"])
            collection[SOURCE] = namespace
            scene.collection.children.link(collection)
        for key in selected:
            part = parts[key]
            obj = objects.get(key)
            mesh = bpy.data.meshes.new(part.name)
            meshes.append(mesh)
            base = part.points[0]
            points,edges,faces = (site_civil.geometry(part) if part.civil else (part.points, [], part.faces))
            mesh.from_pydata([tuple((p[i]-base[i])/scale for i in range(3)) for p in points], edges, faces)
            require(not mesh.validate(), "SITE_INVALID")
            mesh.update()
            if obj is None:
                obj = bpy.data.objects.new(part.name, mesh)
                created.append(obj)
                objects[key] = obj
                obj[SOURCE], obj[PART] = namespace, key
                # Keep IDs through another import, a renamed file and the Revit DirectShape return.
                identity = "blend-" + _digest([record["kind"], record["drawing"] or namespace, key])[:32]
                require(identity not in taken, "SITE_ID")
                taken.add(identity)
                obj[revit_link.IDENTITY] = identity
                if record["drawing"]:
                    obj["Lumora.DWG"] = record["drawing"]
                if snapshots[key]["references"]:
                    obj["Lumora.Xref"] = "/".join(snapshots[key]["references"])
                if part.civil:
                    obj["ifc_class"] = {"pressure":"IfcPipeSegment", "pipe":"IfcPipeSegment",
                        "fitting":"IfcPipeFitting", "structure":"IfcDistributionChamberElement"
                    }.get(part.civil["kind"],"IfcBuildingElementProxy")
                else:
                    obj["ifc_class"] = "IfcGeographicElement" if part.terrain else "IfcBuildingElementProxy"
                obj["Lumora.Origen"] = result["source"]
                obj["Lumora.Elemento"] = key
                obj.color = (.28, .52, .25, 1.) if part.terrain else (.34, .56, .76, 1.)
                if part.civil:
                    obj.color = site_civil.color(part.civil["kind"])
                collection.objects.link(obj)
            else:
                swaps.append((obj, obj.data, obj.location.copy()))
                for material in obj.data.materials:
                    mesh.materials.append(material)
                obj.data = mesh
            obj.location = tuple(v/scale for v in base)
            if part.civil:
                details = dict(part.civil, name=part.name)
                if key.startswith("NETWORK/"):
                    details["route"]=part.points
                mesh["Lumora.Civil"] = _dump(details)
            mesh["Lumora.Revision"] = record["revision"]
            mesh["Lumora.Archivo"] = record["name"]
            mesh["Lumora.Huella"] = record["fileHash"]
            mesh["Lumora.Marco"] = _dump(record["frame"])
        bpy.context.view_layer.update()
        for key in selected:
            obj = objects[key]
            stamp = _stamp(obj)
            require(stamp, "SITE_INVALID")
            record["parts"][key] = dict(snapshots[key], stamp=stamp, revision=record["revision"])
        scene[ledger] = _dump(record)
    except Exception:
        for obj, mesh, position in reversed(swaps):
            obj.data, obj.location = mesh, position
        discard = [*created, *meshes]
        if new_collection and collection:
            discard.append(collection)
        if discard:
            bpy.data.batch_remove(ids=discard)
        raise
    if hasattr(scene, "lumora_control"):
        scene.lumora_control.road_result = ""
    unused = [mesh for _, mesh, _ in swaps if not mesh.users]
    if unused:
        bpy.data.batch_remove(ids=unused)
    if not bpy.app.background and bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Coordinar terreno y CAD 3D")
    return dict(created=len(created), updated=len(swaps), preserved=len(result["rows"])-len(selected))


def review(message):
    scene = bpy.context.scene
    if revit_review.active() or bpy.context.mode != "OBJECT":
        raise LinkError("SITE_BUSY")
    action = message.get("action")
    if action == "frames":
        return {"sources": list(_sources(scene)), "frames": [dict(id=k, name=s["location"] or s["name"], epsg=s["epsg"], origin=s["origin"],
                                  **({"control": s["control"]} if "control" in s else {}))
                           for k,s in _sites(scene)]}
    try:
        if action in ("auditSources", "audit", "auditSelect"):
            from .coordination_audit import review as audit

            return audit(bpy.context, message)
        require(action in ("preview", "apply"))
        result, data = _inspect(scene, message)
        return result if action == "preview" else _apply(scene, message, result, data)
    except (ValueError, TypeError, IndexError, KeyError, ParseError, OverflowError, RecursionError) as exc:
        raise LinkError(str(exc) if str(exc).startswith("SITE_") else "SITE_INVALID") from exc
