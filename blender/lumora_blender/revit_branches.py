"""Follow physical ports of Revit fittings while preserving each run's axis."""
import json
import time
from array import array

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

from . import revit_relations as rel, revit_preview as preview, revit_routing
from .connector_sync import SourceIndex, SyncError
from .link import LinkError

ID = "_lumora_revit_id"
DOC = "_lumora_revit_document"
ROLE = "_lumora_revit_role"
BASE = "_lumora_revit_run_base"
_pending = {}
_warning = {}
_busy = False


def targets(r, ends):
    """Project free ends transversely. Fixed peers must keep collinearity."""
    axis = Vector(r["end"]) - Vector(r["start"])
    direction = axis.normalized()
    a, b = ends
    if a is None and b is None:
        raise LinkError("REVIT_RELATED")
    if a is None:
        a = b - direction * b.dot(direction)
    if b is None:
        b = a - direction * a.dot(direction)
    diff = b - a
    if (diff - direction * diff.dot(direction)).length > rel.TOL:
        raise LinkError("REVIT_BRANCH", "El movimiento cambiaría la dirección de un ramal fijado.")
    if axis.length + diff.dot(direction) < .01:
        raise LinkError("REVIT_BRANCH", "Se invertiría un tramo o quedaría con menos de 10 mm.")
    return a, b


def _reshape(obj, data, offsets):
    # Rebuild from the same unscaled local coordinates every time. This avoids
    # cumulative drift when the user drags a fitting repeatedly and undoes.
    mesh = obj.data
    attr = mesh.attributes.get(BASE)
    if attr is None:
        attr = mesh.attributes.new(BASE, 'FLOAT_VECTOR', 'POINT')
        raw = array("f", [0]) * (len(mesh.vertices)*3)
        mesh.vertices.foreach_get("co", raw)
        attr.data.foreach_set("vector", raw)
    a, b = offsets
    r = data["base"]
    scale = data["scale"]
    axis = Vector(r["end"]) - Vector(r["start"])
    first = Vector(r["start"]) / scale - Vector(data["origin"])
    gradient = axis * (scale / axis.length_squared)
    coords = array("f")
    for entry in attr.data:
        p = entry.vector
        t = (p - first).dot(gradient)
        coords.extend(p + (a + (b-a)*t) / scale)
    mesh.vertices.foreach_set("co", coords)
    if max(a.length, b.length) <= rel.TOL:
        mesh.attributes.remove(attr)
        data.pop("stretch", None)
    else:
        data["stretch"] = [list(a), list(b)]
    mesh.update()
    data["mesh"] = rel.mesh_digest(mesh).hexdigest()
    obj[rel.KEY] = json.dumps(data, separators=(",", ":"))


def follow(scene, fittings):
    """Plan all touched runs first so a blocked socket cannot split a tee."""
    scale = scene.unit_settings.scale_length
    indices, cache, touched = {}, {}, {}

    def state(doc, key):
        if (doc, key) in cache:
            return cache[doc, key]
        if doc not in indices:
            indices[doc] = SourceIndex(scene.objects, doc, ID, DOC)
        obj = indices[doc].resolve(key)
        if not obj or obj.get(DOC) != doc or not obj.get(rel.KEY):
            raise LinkError("REVIT_BRANCH", "Falta un tramo o accesorio. Envía la red conectada.")
        r = rel.export(obj, obj.matrix_world, scale)
        if r["delta"] is None:
            raise LinkError("REVIT_BRANCH", "Hay una malla o transformación incompatible.")
        cache[doc, key] = obj, r
        return obj, r

    def peer(doc, key, port):
        obj, r = state(doc, port["peerId"])
        q = next((q for q in r["ports"] if q["id"] == port["peerPort"]), None)
        if (not q or q.get("peerId") != key or q.get("peerPort") != port["id"]
                or (Vector(q["point"]) - Vector(port["point"])).length > rel.TOL):
            raise LinkError("REVIT_BRANCH", "Conexión desactualizada. Reenvía la red desde Revit.")
        return obj, r, q

    for fitting in fittings:
        doc, key = fitting[DOC], fitting[ID]
        _, source = state(doc, key)
        if source.get("role") != "fitting":
            continue
        for p in source["ports"]:
            if not p.get("peerId"):
                continue
            run, r, q = peer(doc, key, p)
            if r.get("role") != "run":
                if (Vector(source["delta"]) - Vector(r["delta"])).length > rel.TOL:
                    raise LinkError("REVIT_BRANCH", "Se requiere un tubo o ducto recto entre accesorios.")
                continue
            touched[doc, run[ID]] = (run, r)
    changes, previews = [], []
    for (doc, key), (run, r) in touched.items():
        data = rel.read(run)
        ends = []
        for port in r["ports"]:
            if not port.get("peerId"):
                ends.append(None)
                continue
            _, far, q = peer(doc, key, port)
            second = far.get("role") == "run" and q["id"] == far["ports"][1]["id"]
            ends.append(Vector(far["endDelta" if second else "delta"]))
        old = data.get("stretch", [[0]*3, [0]*3])
        shift = (run.matrix_world.translation - Vector(data["origin"])) * scale
        routed = bool(run.data.get(preview.ROUTE))
        # A rigid translation of the whole component moves free ends too.
        if shift.length > rel.TOL:
            ends = [shift + Vector(v) if end is None else end for v, end in zip(old, ends)]
        if all(end is not None for end in ends) and r.get("runSize"):
            path = revit_routing.plan(r, *ends)
            if path:
                if (run.library or run.data.library or run.data.users != 1 or not run.visible_get()
                        or run.hide_select or run.mode != 'OBJECT' or shift.length > rel.TOL):
                    raise LinkError("REVIT_BRANCH", "Conserva la posición del tramo para enrutar.")
                previews.append((run, revit_routing.sweep(r, path, data), preview.ROUTE,
                                 [list(pt) for pt in path]))
                continue
        a, b = targets(r, ends)
        if routed:
            previews.append((run, None, preview.ROUTE, None))
        if all((Vector(offset) + shift - goal).length <= rel.TOL for offset, goal in zip(old, (a, b))):
            continue
        attr = preview.original(run.data).attributes.get(BASE)
        if (run.library or run.data.library or run.data.users != 1 or not run.visible_get() or run.hide_select
                or run.mode != 'OBJECT' or bool(attr) != ("stretch" in data)
                or attr and (attr.domain != "POINT" or attr.data_type != "FLOAT_VECTOR")
                or shift.length > rel.TOL):
            raise LinkError("REVIT_BRANCH", "Muestra los tramos y conserva sus transformaciones originales.")
        changes.append((run, data, (a, b)))
    preview.replace(previews)
    for change in changes:
        _reshape(*change)
    return [run for run, _ in touched.values()]


def fitting(obj):
    return obj and obj.get(rel.KEY) and obj.get(ROLE) == "fitting"


def moved(scene, obj):
    return (obj.location - Vector(rel.read(obj)["origin"])).length * scene.unit_settings.scale_length > rel.TOL


def prepare(scene, objects, document, selected):
    fittings = [o for o in objects if fitting(o) and (not document or o.get(DOC) == document)]
    if not fittings:
        return objects
    # A selection of the moved accessory includes its run proposals in the
    # review. Unchanged end fittings need not be accepted by the recipient.
    active = [o for o in fittings if moved(scene, o) or (scene.as_pointer(), o.name) in _pending]
    if not active:
        return objects
    try:
        runs = follow(scene, active)
    except SyncError as exc:
        raise LinkError("REVIT_DUPLICATE") from exc
    bpy.context.view_layer.update()
    if not selected:
        return objects
    return list(dict.fromkeys([*objects, *(run for run in runs if run.visible_get())]))


def warning(obj):
    return _warning.get(obj.as_pointer())


@persistent
def changed(scene, graph):
    if _busy or graph.mode != "VIEWPORT":
        return
    for update in graph.updates:
        # Selection and warning keys belong to the original datablock.
        # The evaluated copy reports select_get() == False even when the
        # user returns a selected fitting exactly to its imported position.
        if not update.is_updated_transform or not isinstance(update.id, bpy.types.Object):
            continue
        obj = update.id.original
        if fitting(obj):
            key = scene.as_pointer(), obj.name
            try:
                if key in _pending or moved(scene, obj) or obj.as_pointer() in _warning or obj.select_get():
                    _pending[key] = time.monotonic() + .12
            except (LinkError, RuntimeError):
                continue
    if _pending and not bpy.app.timers.is_registered(tick):
        bpy.app.timers.register(tick, first_interval=.12)


def tick():
    from . import revit_review
    global _busy
    scene = bpy.context.scene
    if not _pending or not scene:
        return None
    if bpy.context.mode != 'OBJECT' or bpy.app.is_job_running("RENDER") or revit_review.active():
        return .2
    dirty = []
    for key, deadline in list(_pending.items()):
        if time.monotonic() < deadline:
            continue
        _pending.pop(key)
        obj = scene.objects.get(key[1]) if key[0] == scene.as_pointer() else None
        if fitting(obj):
            dirty.append(obj)
    if dirty:
        _busy = True
        try:
            for obj in dirty:
                _warning.pop(obj.as_pointer(), None)
            follow(scene, dirty)
        except (LinkError, SyncError, RuntimeError) as exc:
            for obj in dirty:
                _warning[obj.as_pointer()] = str(exc)
        finally:
            _busy = False
        revit_review.redraw()
    return .12 if _pending else None


@persistent
def reset(*_):
    _pending.clear()
    _warning.clear()


def install(enable):
    for handlers, func in ((bpy.app.handlers.depsgraph_update_post, changed), (bpy.app.handlers.load_pre, reset),
                           (bpy.app.handlers.undo_pre, reset), (bpy.app.handlers.redo_pre, reset)):
        if enable and func not in handlers:
            handlers.append(func)
        elif not enable and func in handlers:
            handlers.remove(func)
    if not enable:
        if bpy.app.timers.is_registered(tick):
            bpy.app.timers.unregister(tick)
        reset()
