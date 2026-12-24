"""Recompute a single imported plan from current Blender objects, independently of Lumora Link."""
from collections import defaultdict
import json
import time
import traceback
from uuid import UUID, uuid5

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

from . import bim, cad_live_geometry as geometry, cad_mep, cad_openings, cad_stretch
from .link import LinkError

BATCH = "_lumora_cad_batch"
SOURCE = "_lumora_cad_source"
ISSUE = "_lumora_cad_issue"
_LABELS = {
    "host": "Sin muro compatible", "ambiguous": "Varios muros posibles",
    "overlap": "Vanos superpuestos", "empty": "El vano vaciaría el tramo",
    "span": "Dimensiones de vano inválidas", "crowded": "Demasiados elementos coincidentes",
    "isolated": "Sin conexión", "ports": "Accesorio con tomas libres",
    "manual": "Muro protegido por edición manual",
    "shape": "Revisar geometría o clase BIM",
    "stretchProtected": "Tramo protegido · revisar unión",
    "stretchConflict": "Tramo nulo o tomas incompatibles",
}


def _set(obj, key, value):
    if value is None:
        if key not in obj:
            return
        del obj[key]
    elif obj.get(key) != value:
        obj[key] = value
    else:
        return
    # IDProperty assignment alone doesn't tell Blender's incremental undo
    # that the Object state must be restored along with its Mesh.
    obj.update_tag()


def _json(value):
    return json.dumps(value, separators=(',', ':'), allow_nan=False)


def _cuts_key(cuts, units=1.):
    return [[i, sorted([[round(v/units, 5) for v in rect] for rect in holes])]
            for i, holes in sorted(cuts.items()) if holes]


def eligible(item, message):
    category = item["category"]
    if category in cad_openings.OPENINGS | {"IfcWall"}:
        return message.get("cutOpenings", True) and not (category == "IfcWall" and item["kind"] == "block")
    return "domain" in item


def bind(obj, item, batch, message, units, ports=(), origin=(0., 0., 0.)):
    category = item["category"]
    data = geometry.source(item, obj.data, units)
    data["tolerance"] = float(message.get("toleranceMm", 20)) / 1000
    data["id"] = item["id"]
    data["order"] = item["order"]
    if category == "IfcWall":
        data["cuts"] = _cuts_key(item.get("cuts", {}), units)
    elif category in cad_mep.FITTINGS:
        obj[cad_stretch.FOLLOW] = bool(message.get("stretchMep", True))
        cad_stretch.remember(data, item, ports, origin)
    elif category in cad_mep.DOMAINS:
        data["signature"] = geometry.signature(obj.data)
    obj[BATCH] = batch
    obj[SOURCE] = _json(data)


def report(items, links, issues, networks, loose):
    hosts = [(o["id"], o["host"]) for o in items if "host" in o]
    return dict(opened=len(hosts), networks=networks, connections=len(links), free=loose,
                issueCount=len(issues), issues=issues[:100], hosts=hosts[:100],
                links=[(a, b) for a, b, _, _ in links[:100]])


def paired_ports(batch, links):
    ports, counts = defaultdict(list), defaultdict(int)
    namespace = UUID(batch)
    for a, b, p, q in links:
        pair = tuple(sorted((a, b)))
        counts[pair] += 1
        key = uuid5(namespace, _json([*pair, counts[pair]])).hex
        ports[a].append((key, p))
        ports[b].append((key, q))
    return ports


def attributes(obj, item, ports, to_local):
    category = item["category"]
    if category in cad_openings.OPENINGS:
        _set(obj, "CAD.Wall", item.get("host"))
    elif category == "IfcWall":
        _set(obj, "CAD.Openings", ", ".join(item.get("openings", [])) or None)
    elif category in cad_mep.DOMAINS:
        _set(obj, "CAD.MEP.Network", item.get("network", ""))
        _set(obj, "CAD.MEP.System", item.get("system", ""))
        _set(obj, "CAD.MEP.Neighbors", ", ".join(item.get("neighbors", [])))
        _set(obj, "CAD.MEP.OpenEnds", item.get("free", 0))
        local = [[uid, [round(v, 7) for v in to_local(point)]] for uid, point in ports]
        _set(obj, "_lumora_cad_ports", _json(local) if local else None)


def _resolve(objects, batch, scene):
    scale = scene.unit_settings.scale_length or 1.
    refs, items, issues = {}, [], []
    # Use stable identities through renaming, duplication and undo. CAD.Handle
    # remains the original DWG handle, even for a Shift+D copy.
    for obj in sorted(objects, key=lambda o: getattr(o, "session_uid", 0)):
        data = json.loads(obj[SOURCE])
        uid = data["id"]
        if uid in refs:
            i = 2
            while f"{uid}~{i}" in refs:
                i += 1
            uid = data["id"] = f"{uid}~{i}"
            data.pop("ties", None)
            _set(obj, "_lumora_cad_ports", None)
        refs[uid] = obj, data
        category = data["category"]
        item = None
        if bim.metadata(obj)[0] == category:
            if category == "IfcWall":
                item = geometry.wall(obj, data, scale)
            elif category in cad_openings.OPENINGS:
                item = geometry.frame(obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
                                      if obj.modifiers or obj.data.shape_keys else obj, scale)
            else:
                system = obj.get("CAD.MEP.System", "")
                if isinstance(system, str) and system != data["assigned"]:
                    data["system"] = system[:100]
                item = geometry.run(obj, data, scale)
        if item is None:
            issues.append((uid, "shape"))
            continue
        items.append(dict(item, id=uid, category=category))

    tolerance = min(.1, max(.001, next(iter(refs.values()))[1]["tolerance"]))
    items.sort(key=lambda item: (refs[item["id"]][1]["order"], item["id"]))
    cad_openings.resolve(items, tolerance, issues)
    blocked = set()
    for item in items:
        if item["category"] != "IfcWall":
            continue
        obj, data = refs[item["id"]]
        cuts = geometry.local_cuts(item, data)
        key = _cuts_key(cuts)
        if key == data["cuts"]:
            continue
        if geometry.protected(obj, data):
            blocked.add(item["id"])
            issues.append((item["id"], "manual"))
            continue
        geometry.recut(obj, data, cuts)
        data["cuts"] = key
    for item in items:
        if item.get("host") in blocked:
            issues.append((item["id"], "manual"))
            del item["host"]
    stretch_issues = cad_stretch.follow(items, refs, scale, tolerance)
    links, networks, loose = cad_mep.resolve(items, tolerance, issues)
    issues.extend(stretch_issues)
    ports = paired_ports(batch, links)
    by_id = {item["id"]: item for item in items}
    warnings = dict(issues)
    for uid, (obj, data) in refs.items():
        _set(obj, ISSUE, warnings.get(uid))
        if uid in blocked or (uid not in by_id and data["category"] == "IfcWall"):
            continue
        item = by_id.get(uid, dict(category=data["category"], system=data.get("system", "")))
        if data["category"] in cad_mep.DOMAINS:
            data["assigned"] = item["system"]
            if data["category"] in cad_mep.FITTINGS:
                if cad_stretch.FOLLOW not in obj:
                    obj[cad_stretch.FOLLOW] = True
                if uid in by_id:
                    cad_stretch.remember(data, item, ports.get(uid, ()))
                else:
                    data.pop("ties", None)
            elif "signature" not in data:
                # Seed the editable base on first opening a linked 0.51 file.
                data["signature"] = geometry.signature(obj.data)
        inverse = obj.matrix_world.inverted_safe() if ports.get(uid) else None
        attributes(obj, item, ports.get(uid, ()), lambda p: inverse @ (Vector(p)/scale))
        _set(obj, SOURCE, _json(data))
    return report(items, links, issues, networks, loose)


# Blender can emit many dependency updates per mouse gesture. Handlers only
# invalidate. The main-thread timer works with fresh objects, never retained RNA.
_pending = {}
_busy = False


def sync(scene, batch=None, dirty=None):
    global _busy
    if _busy:
        return {}
    _busy = True
    reports = {}
    try:
        if batch is None and dirty is None:
            _pending.pop(scene.as_pointer(), None)
        if scene == bpy.context.scene and bpy.context.view_layer:
            bpy.context.view_layer.update()
        groups = defaultdict(list)
        for obj in scene.objects:
            key = obj.get(BATCH)
            if (isinstance(key, str) and (batch is None or batch == key) and obj.type == "MESH"
                    and (dirty is None or (key, "CAD.MEP.Network" in obj) in dirty)
                    and not obj.library and obj.get(SOURCE)):
                if obj.mode == "EDIT":
                    obj.update_from_editmode()
                groups[key].append(obj)
        for key, objects in groups.items():
            try:
                reports[key] = _resolve(objects, key, scene)
            except (KeyError, ValueError, RuntimeError, TypeError, IndexError, ArithmeticError, LinkError):
                traceback.print_exc()
                for obj in objects:
                    _set(obj, ISSUE, "shape")
        if groups and scene == bpy.context.scene and bpy.context.view_layer:
            bpy.context.view_layer.update()
    finally:
        _busy = False
    return reports


def refresh(message):
    batch = message.get("batch")
    if not isinstance(batch, str) or not batch or bpy.context.mode != "OBJECT":
        raise LinkError("CAD_INVALID")
    result = sync(bpy.context.scene, batch).get(batch)
    if result is None:
        raise LinkError("CAD_INVALID")
    return result


def _tick():
    scene = bpy.context.scene
    if not scene or scene.as_pointer() not in _pending:
        return None
    if bpy.context.mode != "OBJECT" or bpy.app.is_job_running("RENDER"):
        return .3
    deadline, dirty = _pending[scene.as_pointer()]
    delay = deadline - time.monotonic()
    if delay > 0:
        return delay
    _pending.pop(scene.as_pointer())
    sync(scene, dirty=dirty)
    return None


def _schedule(scene, dirty=None):
    if scene and not _busy:
        key = scene.as_pointer()
        if key in _pending:
            previous = _pending[key][1]
            dirty = previous | dirty if previous is not None and dirty is not None else None
        _pending[key] = (time.monotonic() + .16, dirty)
        if not bpy.app.timers.is_registered(_tick):
            bpy.app.timers.register(_tick, first_interval=.16)


@persistent
def _changed(scene, graph):
    if _busy or graph.mode != "VIEWPORT":
        return
    dirty = set()
    for update in graph.updates:
        obj = update.id
        if isinstance(obj, bpy.types.Collection):
            # After deletion there is no Object to identify the original batch.
            _schedule(scene)
            return
        if isinstance(obj, bpy.types.Object) and (update.is_updated_transform or update.is_updated_geometry):
            key = obj.get(BATCH)
            if isinstance(key, str):
                dirty.add((key, "CAD.MEP.Network" in obj))
    if dirty:
        _schedule(scene, dirty)


@persistent
def _reset(*_):
    _pending.clear()
    _schedule(bpy.context.scene)


@persistent
def _loaded(*_):
    # A linked 0.51 file already knows its pairs. Record their anchors before
    # the first gesture, even if the user moves a fitting before the timer runs.
    scene = getattr(bpy.context, "scene", None)
    _pending.clear()
    if not scene:
        return
    if any(obj.get(BATCH) and obj.get("ifc_class") in cad_mep.FITTINGS
           and cad_stretch.FOLLOW not in obj for obj in scene.objects):
        # load_post may still expose identity matrices. sync evaluates the
        # view layer first, then records the same contacts used for export.
        sync(scene)
    else:
        _schedule(scene)


@persistent
def _save(*_):
    sync(bpy.context.scene)


def install(enabled):
    handlers = bpy.app.handlers
    for callbacks, fn in ((handlers.depsgraph_update_post, _changed), (handlers.save_pre, _save),
                          (handlers.undo_post, _reset), (handlers.redo_post, _reset),
                          (handlers.load_post, _loaded)):
        if enabled and fn not in callbacks:
            callbacks.append(fn)
        if not enabled and fn in callbacks:
            callbacks.remove(fn)
    if enabled:
        if getattr(bpy.context, "scene", None):
            _loaded()
        elif not bpy.app.timers.is_registered(_loaded):
            bpy.app.timers.register(_loaded)
    else:
        if bpy.app.timers.is_registered(_loaded):
            bpy.app.timers.unregister(_loaded)
        _pending.clear()
        if bpy.app.timers.is_registered(_tick):
            bpy.app.timers.unregister(_tick)


class LUMORA_OT_cad_refresh(bpy.types.Operator):
    bl_idname = "lumora.cad_refresh"
    bl_label = "Recalcular uniones"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            result = refresh({"batch": context.active_object[BATCH]})
        except (KeyError, LinkError):
            return {"CANCELLED"}
        self.report({"INFO"}, f'{result["opened"]} vanos · {result["connections"]} conexiones · '
                              f'{result["issueCount"]} avisos')
        return {"FINISHED"}


def draw(layout, obj):
    if not obj:
        return
    if not obj.get(BATCH):
        if "CAD.Drawing" in obj and obj.get("ifc_class") in cad_openings.OPENINGS | {"IfcWall"} | cad_mep.DOMAINS.keys():
            layout.label(text="Plano AutoCAD · Sin vínculo", icon="INFO")
        return
    box = layout.box()
    box.label(text="Plano AutoCAD · Automático", icon="LINKED")
    if obj.get(ISSUE):
        box.label(text=_LABELS.get(obj[ISSUE], "Revisar elemento"), icon="ERROR")
    if obj.get("CAD.Wall"):
        box.label(text="Muro · " + obj["CAD.Wall"])
    if obj.get("CAD.Openings"):
        box.label(text="Vanos · " + obj["CAD.Openings"])
    if cad_stretch.FOLLOW in obj:
        box.prop(obj, f'["{cad_stretch.FOLLOW}"]', text="Ajustar tramos al mover", toggle=True)
    if "CAD.MEP.Network" in obj:
        box.label(text=obj["CAD.MEP.Network"] or "Sin red")
        box.label(text="Conectado a · " + (obj["CAD.MEP.Neighbors"] or "—"))
        box.label(text=f'Extremos libres · {obj["CAD.MEP.OpenEnds"]}')
    box.operator(LUMORA_OT_cad_refresh.bl_idname, icon="FILE_REFRESH")
