"""Three-way CAD review. Persist fingerprints and the metric joints needed for later revisions."""
from collections import defaultdict
import hashlib
import json
from uuid import uuid4

import bpy

from . import cad_live, cad_live_geometry, cad_plan, cad_rebar, cad_joints, cad_passages
from .link import LinkError
from . import cad_route_view


def _json(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _hash(data):
    return hashlib.sha256(_json(data).encode()).hexdigest()


def _numeric(value):
    # JS serializes 1.0 as 1. Neither units nor geometry changed.
    if isinstance(value,float) and value.is_integer():
        return int(value)
    if isinstance(value,(list,tuple)):
        return [_numeric(x) for x in value]
    if isinstance(value,dict):
        return {k:_numeric(v) for k,v in value.items()}
    return value


def _input(message):
    drawing = cad_plan._label(message.get("drawingId", "")).strip().lower()
    revision = message.get("revision", 1)
    if (not drawing or type(revision) is not int or not 1 <= revision <= 2147483647
            or bpy.context.mode != "OBJECT"):
        raise LinkError("CAD_INVALID")
    return drawing, revision, "_lm_plan_" + _hash(drawing)[:32]


def _identity(obj):
    return obj.get("CAD.Handle", "").upper()


def _objects(scene, drawing):
    current = defaultdict(list)
    for obj in scene.objects:
        if str(obj.get("CAD.Drawing", "")).strip().lower() == drawing and obj.get("CAD.Handle"):
            current[_identity(obj)].append(obj)
    return current


def _managed(key):
    return (key in ("ifc_class", "ifc_storey", cad_live.BATCH, cad_live.SOURCE, cad_live.ISSUE,
                    cad_live.cad_stretch.FOLLOW, cad_live.cad_routing.ACTIVE, "_lumora_cad_ports")
            or key.startswith("CAD."))


def _local(obj, legacy=False):
    if obj.type != "MESH":
        return "other"
    # Keep the name, materials, modifiers and unrelated metadata owned by the user.
    # Protect user topology, UVs, placement, levels and edited CAD properties.
    props = {k: str(obj[k]) for k in obj.keys() if _managed(k) and k not in (cad_live.SOURCE, cad_live.ISSUE)}
    if not legacy:
        # Calculated readings change when terminal demands change. They are
        # not local geometry edits. Inputs still invalidate the preview token.
        props={k:v for k,v in props.items() if not k.startswith("CAD.Hydraulic.")}
        # Rebuilding a tap from float mesh rings introduces sub-micron noise.
        if "_lumora_cad_ports" in props:
            try:
                props["_lumora_cad_ports"]=_json(sorted((peer,[round(x,5) or 0 for x in xyz])
                    for peer,xyz in json.loads(props["_lumora_cad_ports"])))
            except (ValueError,TypeError):
                pass
    return _hash([cad_live_geometry.signature(obj.data), props,
                  [list(row) for row in obj.matrix_world], obj.data.name if obj.data.library else None])


def _protected(obj):
    if (obj.type != "MESH" or obj.library or obj.data.library or len(obj.users_scene) != 1
            or obj.data.users != 1 or obj.parent or obj.constraints or obj.animation_data
            or obj.modifiers or obj.override_library or obj.data.animation_data or obj.get(cad_live.cad_routing.ACTIVE)
            or any(slot.link == "OBJECT" for slot in obj.material_slots)
            or obj.data.get("_lm_protected") or len(obj.data.keys()) or obj.data.has_custom_normals):
        return True
    return bool(cad_live_geometry.protected(obj, {"signature": cad_live_geometry.signature(obj.data)}))


def _sources(item):
    handles = item["sourceHandles"].split(",") if item.get("sourceHandles") else item["id"].split("+")
    return sorted(h.strip().upper() for h in handles)


def _can_adopt(obj, item, message, units):
    """A pre-ledger import can be registered only against its intact original geometry."""
    if (_protected(obj) or obj.get("CAD.Revision", message["revision"]) != message["revision"]
            or obj.get("ifc_class") != item["category"] or obj.get("CAD.Layer") != item["layer"]
            or obj.get("CAD.Block") != item.get("block", "") or item.get("routing")
            or bool(obj.get(cad_live.BATCH)) != bool(message.get("autoUpdate", True) and cad_live.eligible(item, message))):
        return False
    level = message.get("level", "").strip() or item.get("storey") or f"Z {round(item['points'][0][2], 3):g} m"
    if obj.get("ifc_storey") != level:
        return False
    location, points, faces = cad_plan._geometry(item, message["origin"], units)
    mesh = obj.data
    if len(mesh.vertices) != len(points) or len(mesh.polygons) != len(faces):
        return False
    expected = [[1,0,0,location[0]], [0,1,0,location[1]], [0,0,1,location[2]]]
    return (all(abs(obj.matrix_world[i][j] - expected[i][j]) <= 1e-6 for i in range(3) for j in range(4))
            and all(abs(v.co[i] - p[i]) <= 1e-6 for v, p in zip(mesh.vertices, points) for i in range(3))
            and all(list(poly.vertices) == list(face) for poly, face in zip(mesh.polygons, faces)))


def _review(message):
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    drawing, rev, key = _input(message)
    message = dict(message, revision=rev)
    saved = json.loads(scene.get(key, "{}"))
    previous = saved.get("items", {})
    current = _objects(scene, drawing)
    units = scene.unit_settings.scale_length or 1.
    if saved and saved["units"] != units:
        raise LinkError("CAD_UNITS_CHANGED")
    # The first entity of an export may change or disappear. Retain the original frame.
    origin = saved.get("origin") or list(cad_plan._point(message.get("origin", [0, 0, 0])))
    message = dict(message, origin=origin, drawingId=drawing)
    if not isinstance(message.get("items"), list) or not 0 < len(message["items"]) <= 10000:
        raise LinkError("CAD_INVALID")
    initial = [cad_plan._reviewed(item) for item in message["items"]]
    if len({item["id"].upper() for item in initial}) != len(initial) or sum(len(i["points"]) for i in initial)>80000:
        raise LinkError("CAD_INVALID")
    original = message
    message, joints, edges, trouble, moved = cad_joints.coordinate(message, previous, initial)
    items, links, report = cad_plan._prepare(message, full_issues=trouble)
    def local_stamp(uid,obj):
        value=_local(obj)
        prior=previous.get(uid,{}).get("local")
        if prior and value!=prior and _local(obj,True)==prior:
            return prior
        return value

    def intact(uid,obj):
        return previous.get(uid,{}).get("local")==local_stamp(uid,obj) and not _protected(obj)

    def taps(values):
        return sorted((a,b,tuple(round(v,5) for v in p),tuple(round(v,5) for v in q)) for a,b,p,q in values)

    views={}
    message, checks, collisions, bypasses, passages = cad_passages.inspect(
        message, items, links, previous, current, units, intact, views)
    axes=views.pop("_axes",{})
    trouble.update(uid for uid,info in checks.items() if info.get("keep"))
    if bypasses:
        original_taps=taps(links)
        items, links, report = cad_plan._prepare(message, full_issues=trouble)
        if taps(links)!=original_taps:
            # A new takeoff anywhere on the bypass requires manual coordination.
            trouble.update(bypasses)
    prepared = {item["id"].upper(): item for item in items}
    batches = {obj.get(cad_live.BATCH) for objects in current.values() for obj in objects if obj.get(cad_live.BATCH)}
    batch = saved.get("batch") or (next(iter(batches)) if len(batches) == 1 else None)
    raw = {item["id"].upper(): item for item in message["items"]}
    if len(raw) != len(items):
        raise LinkError("CAD_INVALID")
    # Recreated DWG entities can have new handles. Flag a coincident replacement
    # rather than drawing it over a missing, locally retained predecessor.
    orphans = {base.get("shape") for uid, base in previous.items() if uid not in raw}
    old_handles = defaultdict(set)
    for uid, base in previous.items():
        for handle in base["handles"]:
            old_handles[handle].add(uid)
    for uid, objects in current.items():
        for obj in objects:
            for h in (obj.get("CAD.SourceHandles") or uid.replace("+", ",")).split(","):
                old_handles[h.strip().upper()].add(uid)
    refs, next_rows, groups = defaultdict(set), {}, defaultdict(set)
    for item in items:
        uid = item["id"].upper()
        handles = _sources(item)
        for h in handles:
            refs[h].add(uid)
        data = {k: v for k, v in raw[uid].items() if k not in ("packageId", "revision")}
        shape = _hash([item["category"], sorted(item["points"])])
        values = [data, item.get("cuts"), item.get("host"), sorted(item.get("neighbors", [])),
                  message.get("level", "")]
        source = _hash(_numeric(values))
        # Accept exact legacy fingerprints too, without rewriting their baseline.
        if uid in previous and previous[uid]["source"] != source and _hash(values) == previous[uid]["source"]:
            source = previous[uid]["source"]
        next_rows[uid] = dict(source=source, shape=shape, handles=handles, category=item["category"], revision=rev)
        if uid in bypasses:
            next_rows[uid]["bypass"]=bypasses[uid]
            next_rows[uid]["bypassAxis"]=axes[uid]
            fitting=checks.get(uid,{}) if checks.get(uid,{}).get("alternatives") else previous.get(uid,{}).get("fittings")
            if fitting:
                next_rows[uid]["fittings"]={k:fitting[k] for k in ("series","angle","radiusMm","bends","grade","elbows","coefficient") if k in fitting}
        if uid in joints:
            next_rows[uid]["joint"] = joints[uid]
        if item.get("host"):
            groups[uid].add(item["host"].upper())
    for a, b, _, _ in links:
        groups[a.upper()].add(b.upper())
    for uid, peers in list(groups.items()):
        for peer in peers.copy():
            groups[peer].add(uid)
    for uid in next_rows:
        next_rows[uid]["peers"] = sorted(groups[uid])
    # A structural tie is a review dependency, never a new MEP port.
    coordinated=set()
    for uid,col in edges:
        groups[uid].add(col)
        groups[col].add(uid)
        coordinated.update((uid,col))
    if edges:
        for uid in (coordinated | moved) & joints.keys():
            if uid in previous and joints[uid]["kind"] in cad_joints.cad_mep.DOMAINS:
                if set(previous[uid]["peers"])!=set(next_rows[uid]["peers"]):
                    trouble.add(uid)
    for uid,other in collisions:
        if checks.get(uid,{}).get("status")=="reroute":
            groups[uid].add(other)
            groups[other].add(uid)
    # Keep the old and new dependencies together during this change only.
    for uid, base in previous.items():
        for peer in base["peers"]:
            groups[uid].add(peer)
            groups[peer].add(uid)
    # A missing or ambiguous frame must never punch a hole in the wrong wall.
    for item in items:
        if item.get("hostId") and message.get("cutOpenings", True) and not item.get("host"):
            trouble.add(item["id"].upper())
    statuses, observed, rebar = {}, {}, {}
    bundles = defaultdict(list)
    for child in scene.objects:
        if child.parent and child.get("_lumora_rebar_group"):
            bundles[child.parent].append(child)
    for uid in sorted(set(current) | set(previous) | set(next_rows)):
        base, new, existing = previous.get(uid), next_rows.get(uid), current[uid]
        obj = existing[0] if len(existing) == 1 else None
        local = local_stamp(uid,obj) if obj else None
        observed[uid] = (local, len(existing),
                         str(obj.get(cad_live.cad_water.CONFIG)) if obj else None,
                         str(obj.get(cad_live.cad_water.PUMP)) if obj else None)
        if len(existing) > 1:
            state = "duplicate"
        elif not new:
            state = "absent"
        elif uid in trouble:
            state = "joint" if uid in coordinated else "geometry"
        elif (not base and new["shape"] in orphans) or any((old_handles[h] | refs[h]) - {uid} for h in new["handles"]):
            state = "identity"
        elif rev < saved.get("revision", 0):
            state = "older"
        elif not base:
            if obj and len(batches) <= 1 and _can_adopt(obj, prepared[uid], message, units):
                state = "adopt"
            else:
                state = "unverified" if obj else "create"
        elif not obj:
            state = "deleted"
        elif base["source"] == new["source"]:
            if local != base["local"]:
                state = "local"
            elif "joint" in new and "joint" not in base:
                state = "adopt"
            elif uid in coordinated and _protected(obj):
                state = "protected"
            else:
                state = "same"
        elif rev <= base["revision"]:
            state = "older"
        elif base["category"] != new["category"] or base["handles"] != new["handles"]:
            state = "identity"
        elif local != base["local"]:
            state = "conflict"
        elif _protected(obj) or raw[uid].get("routing"):
            state = "protected"
        elif "_lumora_rebar_layout" in obj or bundles[obj]:
            rebar[uid], stamp = cad_rebar.inspect(obj, prepared[uid], origin, units, bundles[obj])
            observed[uid] += (stamp,)
            state = "update" if stamp else "reinforced"
        else:
            state = "update"
        statuses[uid] = state

    # Connected pieces form one selectable group. Leaving any changed peer out
    # would leave dangling openings or silently modify a local network.
    results, visited = [], set()
    for start in statuses:
        if start in visited:
            continue
        stack, component = [start], set()
        while stack:
            uid = stack.pop()
            if uid in component:
                continue
            component.add(uid)
            stack.extend(groups[uid] - component)
        visited.update(component)
        blocked = any(statuses.get(k) not in ("create", "update", "adopt", "same") for k in component)
        for uid in sorted(component):
            if uid not in statuses:
                continue
            state = statuses[uid]
            if blocked and state in ("create", "update", "adopt"):
                state = "dependency"
            row = next_rows.get(uid) or previous.get(uid) or {}
            results.append(dict(id=uid, state=state, group=start, category=row.get("category", "")))
            if uid in coordinated or uid in moved:
                results[-1]["coordination"] = "follow" if uid in moved else "joint"
            if uid in checks:
                results[-1]["inspection"]=dict(checks[uid],preview=uid in views)
            if uid in rebar:
                results[-1]["rebar"] = rebar[uid]
    # Lumora Link sends a fresh request id for each call, including Apply.
    options = ("name", "level", "cutOpenings", "connectMep", "autoUpdate", "stretchMep", "toleranceMm", "mepReview", "mepClearanceMm", "mepChoices", "mepMinSlope", "mepRadiusMm", "mepHydraulics")
    token = _hash([drawing, rev, original["items"], raw, saved, next_rows, observed, results, origin, units, passages, views,
                   {k: message.get(k) for k in options}])
    return dict(token=token, rows=results, revision=rev, routeView=True, passages=len(passages), base=saved.get("revision", 0)), (
        message, current, previous, next_rows, key, units, batch,
        {uid for uid, state in statuses.items() if state == "adopt"}, rebar, bypasses, passages, checks,views)

def first_import(message):
    # Compatibility with pre-review panels. Guard against a blind second build.
    drawing, _, key = _input(message)
    if key in bpy.context.scene or _objects(bpy.context.scene, drawing):
        raise LinkError("CAD_REVIEW_REQUIRED")
    return cad_plan.build(message, _first=True)


def _cleanup(stage, keep):
    for obj in stage.get("objects", []):
        if obj in keep:
            continue
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if not data.users:
            bpy.data.meshes.remove(data)
    for mat in stage.get("materials", []):
        if not mat.users:
            bpy.data.materials.remove(mat)
    for child in stage.get("children", []):
        if not child.objects:
            bpy.data.collections.remove(child)
    if stage.get("root") and not keep:
        bpy.data.collections.remove(stage["root"])


def _properties(obj):
    return {k: obj[k] for k in obj.keys() if _managed(k)}


def _replace(obj, props):
    for k in list(obj.keys()):
        if _managed(k) and k not in props:
            del obj[k]
    for k, value in props.items():
        obj[k] = value
    obj.update_tag()


def handle(message):
    try:
        if message.get("action")=="hideRoutes":
            return cad_route_view.clear()
        review, context = _review(message)
        if message.get("action") == "preview":
            return review
        if message.get("token") != review["token"]:
            raise LinkError("CAD_STALE")
        if message.get("action")=="routeView":
            uid=message.get("focus")
            views=context[-1]
            if uid not in views:
                raise LinkError("CAD_STALE")
            return cad_route_view.show(bpy.context.scene,context[5],[views[uid]])
        if message.get("action") == "passages":
            return cad_passages.mark(bpy.context.scene, context[0]["drawingId"],review["revision"],
                                     context[5],context[-3])
        if message.get("action") != "apply":
            raise LinkError("CAD_STALE")
        selection = message.get("selected")
        if not isinstance(selection, list) or not selection or not all(isinstance(k, str) for k in selection):
            raise LinkError("CAD_INVALID")
        chosen = set(selection)
        groups = {r["group"] for r in review["rows"] if r["id"] in chosen}
        allowed = {r["id"] for r in review["rows"]
                   if r["group"] in groups and r["state"] in ("create", "update", "adopt")}
        if chosen != allowed or len(chosen) != len(selection):
            raise LinkError("CAD_STALE")
        result=_apply(context, chosen)
        cad_route_view.clear()
        return result
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError) as exc:
        raise LinkError("CAD_INVALID") from exc


def _apply(context, chosen):
    message, current, previous, next_rows, key, units, prior_batch, adopt, rebar, bypasses, _, checks, _ = context
    curves = []
    refits = chosen.intersection(rebar)
    batch = prior_batch or uuid4().hex
    stage = {"batch": batch, "bypasses": bypasses}
    scene = bpy.context.scene
    backups, keep, changed = [], set(), {}
    original = scene.get(key)
    try:
        # Reuse the normal generator on unlinked collections. An invalid mesh
        # cannot leave half an update in the working file.
        report = cad_plan.build(message, _stage=stage)
        for candidate in stage["objects"]:
            uid = _identity(candidate)
            if uid not in chosen:
                continue
            candidate["CAD.Revision"] = message["revision"]
            if fittings:=next_rows[uid].get("fittings"):
                for name,value in fittings.items():
                    candidate["CAD.MEP."+name]=_json(value) if name=="elbows" else value
                info=checks.get(uid,{})
                if info.get("alternatives"):
                    selected=info["alternatives"][info["choice"]]
                    if "metrics" in selected:
                        candidate["CAD.MEP.ApprovedEstimate"]=_json(dict(
                            inputs=message.get("mepHydraulics",{}),metrics=selected["metrics"],
                            revision=message["revision"]))
                elif current[uid] and "CAD.MEP.ApprovedEstimate" in current[uid][0]:
                    candidate["CAD.MEP.ApprovedEstimate"]=current[uid][0]["CAD.MEP.ApprovedEstimate"]
            if not current[uid]:
                keep.add(candidate)
                changed[uid] = candidate
                continue
            obj = current[uid][0]
            if uid in adopt:
                changed[uid] = obj
                continue
            backups.append((obj, obj.data, obj.location.copy(), _properties(obj)))
            candidate.data.materials.clear()
            for slot in obj.data.materials:
                candidate.data.materials.append(slot)
            obj.data = candidate.data
            obj.location = candidate.location
            _replace(obj, _properties(candidate))
            changed[uid] = obj
        if changed.keys() != chosen:
            raise LinkError("CAD_STALE")
        if keep:
            scene.collection.children.link(stage["root"])
        bpy.context.view_layer.update()
        for uid in sorted(refits):
            if cad_rebar.refit(changed[uid], units, curves) != rebar[uid]["after"]:
                raise ValueError("Cambió el armado previsto.")
        records = previous.copy()
        for uid, obj in changed.items():
            records[uid] = dict(next_rows[uid], local=_local(obj))
        scene[key] = _json(dict(items=records, units=units, origin=message["origin"],
                                batch=batch, revision=message["revision"]))
        scene.update_tag()
    except Exception as exc:
        cad_rebar.finish(curves, rollback=True)
        for obj, data, location, props in reversed(backups):
            obj.data, obj.location = data, location
            _replace(obj, props)
        if original is not None:
            scene[key] = original
        elif key in scene:
            del scene[key]
        _cleanup(stage, set())
        bpy.context.view_layer.update()
        raise LinkError("CAD_INVALID") from exc

    title = stage["root"].name if keep else message.get("name", "AutoCAD")
    cad_rebar.finish(curves, rollback=False)
    _cleanup(stage, keep)
    for _, mesh, _, _ in backups:
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Revisión AutoCAD")
    return dict(report, rerouted=sum(checks.get(k,{}).get("status")=="reroute" for k in chosen),
                count=len(changed), created=len(keep), updated=len(backups), rebarUpdated=len(refits),
                collection=title, batch=batch if stage["linked"] else None,
                stretchMep=bool(message.get("stretchMep", True)))
