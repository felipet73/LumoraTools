"""Recompute a single imported plan from current Blender objects, independently of Lumora Link."""
from collections import defaultdict
import json
import time
import traceback
from uuid import UUID, uuid5

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

from . import bim, cad_live_geometry as geometry, cad_mep, cad_openings, cad_stretch, cad_routing, cad_clearance, cad_water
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
    "clash": "Interferencia o separación insuficiente",
    "routeConflict": "Falta espacio para el codo o la sección",
    "slopeConflict": "Pendiente incompatible con las tomas",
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
    if "jointRings" in item:
        data["knots"]=item["jointRings"]
    if category == "IfcWall":
        data["cuts"] = _cuts_key(item.get("cuts", {}), units)
    elif category in cad_mep.FITTINGS:
        obj[cad_stretch.FOLLOW] = bool(message.get("stretchMep", True))
        cad_stretch.remember(data, item, ports, origin)
    elif category in cad_mep.DOMAINS:
        data["signature"] = geometry.signature(obj.data)
    if item.get("routing"):
        data["routing"] = item["routing"]
        obj[cad_routing.ACTIVE] = True
    obj[BATCH] = batch
    obj[SOURCE] = _json(data)


def configure(obj, opt):
    data = json.loads(obj[SOURCE])
    previous = data.get("routing", {})
    data.pop("levelFrom", None)
    if opt:
        if previous.get("slope") and not opt["slope"] and opt["mode"] != "CHECK":
            data["levelFrom"] = -1 if previous["reverse"] else 0
        data["routing"] = cad_routing.options(dict(data, routing=opt))
    else:
        data.pop("routing", None)
    _set(obj, cad_routing.ACTIVE, True if opt else None)
    _set(obj, SOURCE, _json(data))


def report(items, links, issues, networks, loose):
    hosts = [(o["id"], o["host"]) for o in items if "host" in o]
    clashes = [(item["id"], name) for item in items for name in item.get("clashes", [])]
    return dict(hydraulics=cad_water.summary(items),
                partNames={i["id"]:i["name"] for i in items if i.get("manufactured")},
                parts=sum("part" in item for item in items),
                checked=sum("clashes" in item for item in items),
                bends=sum(len(item.get("bends", [])) for item in items),
                clashCount=len(clashes), clashes=clashes[:100], opened=len(hosts), networks=networks, connections=len(links), free=loose,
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


def _resolve(objects, batch, scene, hydraulic_capture=None):
    scale = scene.unit_settings.scale_length or 1.
    refs, items, issues = {}, [], []
    # Use stable identities through renaming, duplication and undo. CAD.Handle
    # stays stable across revisions. Xref objects also store the original DWG handles.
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
                cad_routing.restore_topology(obj, data)
                item = geometry.run(obj, data, scale)
        if item is None:
            issues.append((uid, "shape"))
            continue
        if obj.get("CAD.Xref.Instance"):
            item["xrefScope"] = obj["CAD.Xref.Instance"]
        if category in cad_openings.OPENINGS and obj.get("CAD.HostId"):
            item["hostId"] = obj["CAD.HostId"]
        items.append(dict(item, id=uid, name=obj.name, category=category,
                          manufactured=bool(obj.get("CAD.MEP.Part"))))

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
    routing = None
    if any("routing" in data or "knots" in data or data.get("checkBody") for _, data in refs.values()):
        routing = cad_routing.Routing(scene, refs, scale)
    stretch_issues = cad_stretch.follow(items, refs, scale, tolerance, routing)
    links, networks, loose = cad_mep.resolve(items, tolerance, issues)
    if routing:
        routing.audit(items, issues, links)
    for item in items:
        obj = refs[item["id"]][0]
        if obj.get("CAD.MEP.Part") and item["category"] in cad_mep.FITTINGS:
            item["part"] = obj["CAD.MEP.Part"]
    cad_water.evaluate(items, links, refs, scale, hydraulic_capture)
    issues.extend(stretch_issues)
    issues = list(dict.fromkeys(issues))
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
        if data.get("checkBody"):
            _set(obj, "CAD.MEP.Clashes", _json(item["clashes"]) if item.get("clashes") else None)
        if "routing" in data or "CAD.MEP.Routing" in obj:
            opt = data.get("routing", {})
            _set(obj, "CAD.MEP.Routing", opt.get("mode"))
            _set(obj, "CAD.MEP.ClearanceMm", opt.get("clearanceMm"))
            _set(obj, "CAD.MEP.RequestedSlopePct", opt.get("slope"))
            _set(obj, "CAD.MEP.Reverse", opt.get("reverse"))
            _set(obj, "CAD.MEP.Bends", ", ".join(map(str,item.get("bends",[]))) or None)
            _set(obj, "CAD.MEP.LengthM", item.get("length"))
            _set(obj, "CAD.MEP.Clashes", _json(item["clashes"]) if item.get("clashes") else None)
        _set(obj, SOURCE, _json(data))
    return report(items, links, issues, networks, loose)


# Blender can emit many dependency updates per mouse gesture. Handlers only
# invalidate. The main-thread timer works with fresh objects, never retained RNA.
_pending = {}
_busy = False


def sync(scene, batch=None, dirty=None, hydraulic_capture=None):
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
                reports[key] = _resolve(objects, key, scene, hydraulic_capture)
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
    obstacles = False
    for update in graph.updates:
        obj = update.id
        if isinstance(obj, bpy.types.Collection):
            # After deletion there is no Object to identify the original batch.
            _schedule(scene)
            return
        if isinstance(obj, bpy.types.Object) and (update.is_updated_transform or update.is_updated_geometry):
            key = obj.get(BATCH)
            if not obstacles and (isinstance(key, str) or cad_clearance.obstacle(obj)):
                obstacles = True
            if isinstance(key, str):
                dirty.add((key, "CAD.MEP.Network" in obj))
    if obstacles:
        dirty.update((o.get(BATCH), True) for o in scene.objects if o.get(cad_routing.ACTIVE))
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
    bl_description = "Actualiza los encuentros de las piezas procedentes de AutoCAD después de editar el modelo"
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
    if _routable(obj):
        box.operator(LUMORA_OT_cad_route.bl_idname, icon="CURVE_PATH")
        box.operator("lumora.cad_fabricate", icon="MOD_BUILD")
        if obj.get(cad_routing.ACTIVE) and obj.get("CAD.MEP.Routing"):
            mode = obj["CAD.MEP.Routing"]
            title = "Solo comprobar" if mode == "CHECK" else f"Codos de {mode}°"
            box.label(text=f"{title} · {obj.get('CAD.MEP.LengthM',0):.2f} m")
            if obj.get("CAD.MEP.RequestedSlopePct"):
                box.label(text=f"Pendiente solicitada · {obj['CAD.MEP.RequestedSlopePct']:g} %")
    if obj.get("CAD.MEP.Clashes"):
        for name in json.loads(obj["CAD.MEP.Clashes"])[:5]:
            box.label(text=name, icon="ERROR")
        box.operator(LUMORA_OT_cad_clashes.bl_idname, icon="RESTRICT_SELECT_OFF")
    if obj.get("CAD.MEP.RadiusMm"):
        box.label(text=f'Codo {obj["CAD.MEP.Angle"]}° · R {obj["CAD.MEP.RadiusMm"]:g} mm')
    cad_water.draw(box,obj)
    box.operator(LUMORA_OT_cad_refresh.bl_idname, icon="FILE_REFRESH")


def _routable(obj):
    if not obj or not obj.get(BATCH) or not obj.get(SOURCE):
        return False
    data = json.loads(obj[SOURCE])
    return data.get("category") in cad_routing.RUNS and data.get("kind") == "path"


class LUMORA_OT_cad_route(bpy.types.Operator):
    bl_idname = "lumora.cad_route"
    bl_label = "Trazado MEP"
    bl_description = "Configurar las tuberías y ductos vinculados de la selección"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(name="Recorrido", items=[
        ("90", "Ortogonal · 90°", "Probar órdenes de ejes y desvíos"),
        ("45", "Ortogonal · 45°", "Resolver cada giro con dos codos de 45°"),
        ("CHECK", "Solo comprobar interferencias", "Mantener el trazado"),
        ("FREE", "Libre", "Desactivar el trazado y conservar la forma actual")])
    gap: bpy.props.FloatProperty(name="Separación (mm)", min=0, max=1000, default=20)
    slope: bpy.props.FloatProperty(name="Pendiente sanitaria (%)", min=0, max=20, default=0)
    reverse: bpy.props.BoolProperty(name="Invertir sentido de caída", default=False)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and _routable(context.active_object)

    def invoke(self, context, event):
        opt = json.loads(context.active_object[SOURCE]).get("routing")
        if opt:
            self.mode, self.gap = opt["mode"], opt["clearanceMm"]
            self.slope, self.reverse = opt["slope"], opt["reverse"]
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        layout = self.layout
        selection = [o for o in context.selected_objects if _routable(o)]
        layout.label(text=f"Tramos seleccionados · {len(selection)}")
        layout.prop(self, "mode")
        if self.mode != "FREE":
            layout.prop(self, "gap")
        if self.mode in ("45", "90") and any(bim.metadata(o)[0] == "IfcPipeSegment" for o in selection):
            layout.label(text="Solo tuberías · 1 % equivale a 1 cm por metro")
            layout.prop(self, "slope")
            if self.slope:
                layout.prop(self, "reverse")
                layout.label(text="Las tomas conectadas mantienen su cota.")

    def execute(self, context):
        batches = set()
        for obj in context.selected_objects:
            if not _routable(obj) or obj.library:
                continue
            pipe = json.loads(obj[SOURCE])["category"] == "IfcPipeSegment"
            slope = self.slope if pipe and self.mode in ("45","90") else 0
            configure(obj, None if self.mode == "FREE" else dict(
                mode=self.mode, clearanceMm=self.gap, slope=slope, reverse=bool(slope and self.reverse)))
            batches.add(obj[BATCH])
        if not batches:
            return {"CANCELLED"}
        for batch in batches:
            result = refresh({"batch":batch})
            self.report({"WARNING"} if result["issueCount"] else {"INFO"},
                        f'{result["checked"]} tramos revisados · {result["bends"]} codos · '
                        f'{result["clashCount"]} interferencias · {result["issueCount"]} avisos')
        return {"FINISHED"}


class LUMORA_OT_cad_clashes(bpy.types.Operator):
    bl_idname = "lumora.cad_clashes"
    bl_label = "Seleccionar interferencias"
    bl_description = "Selecciona las piezas con interferencias detectadas para inspeccionarlas en la vista 3D"
    bl_options = {"UNDO"}

    def execute(self, context):
        obj = context.active_object
        if not obj or not obj.get(BATCH):
            return {"CANCELLED"}
        refresh({"batch":obj[BATCH]})
        names = set(json.loads(obj.get("CAD.MEP.Clashes", "[]")))
        for other in context.visible_objects:
            other.select_set(other == obj or other.name in names)
        return {"FINISHED"}
