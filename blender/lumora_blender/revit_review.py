"""A pending Revit revision stays in the transfer file, outside the scene."""
from dataclasses import dataclass
import json

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from mathutils import Vector

from . import revit_exchange as exchange, revit_rfa, bonsai_sync
from . import revit_link as link, revit_relations as rel, revit_host, revit_branches, revit_openings, revit_preview
from .connector_sync import SourceIndex, SyncError
from .link import LinkError
from .revit_progress import Progress

_session = None
_progress = None
_last_result = None
LABELS = {"NEW": "Nuevo", "CHANGE": "Modificado", "LOCAL": "Cambio local", "BOTH": "Conflicto",
          "DELETE": "Eliminado en Revit", "DELETE_EDIT": "Revit borró · Blender editó",
          "RESTORE": "Eliminado en Blender", "RESTORE_EDIT": "Blender borró · Revit editó",
          "GONE": "Eliminado en ambos", "LOCK": "Protegido", "SAME": "Sin cambios"}
DELETIONS = {"DELETE", "DELETE_EDIT"}
RESTORES = {"RESTORE", "RESTORE_EDIT"}
CONFLICTS = {"BOTH", "DELETE_EDIT", "RESTORE_EDIT"}


@dataclass
class Row:
    key: str
    name: str
    detail: str
    status: str
    offset: int
    snapshot: tuple
    accept: bool = False
    number: str = ""

    @property
    def editable(self):
        return self.status not in {"LOCK", "SAME", "GONE"}


def _stamp(obj):
    if obj is None:
        return ()
    return obj.as_pointer(), obj.get(link.REMOTE), link._local_state(obj), obj.name, obj.get(link.REVISION)


def _classify(obj, stamp, item, base=None):
    deleted = item.get("deleted")
    if deleted and (not base or base["revision"] != item.get("revision")):
        return "LOCK"
    if obj is None:
        if deleted:
            return "GONE"
        if base:
            return "RESTORE_EDIT" if item.get("revision") != base["revision"] else "RESTORE"
        return "NEW"
    # A mesh replacement cannot preserve authored rigs or procedural stacks.
    if (not stamp[2] or (not stamp[1] and not (base and base.get("stamp"))) or obj.data.users > 1 or
            any(obj.delta_location) or any(obj.delta_rotation_euler) or tuple(obj.delta_scale) != (1, 1, 1)):
        return "LOCK"
    if base and base.get("stamp"):
        local = link.fingerprint([obj.name, stamp[2]]) != base["stamp"]
        remote = base["revision"] != item.get("revision")
        # Family type and project metadata can change without a new instance version.
        if not remote and item.get("revitData"):
            remote = link.revit_ifc_data.read(obj) != item["revitData"]
    else:
        local = stamp[2] != obj.get(link.LOCAL) or bool(base and base["name"] != obj.name)
        remote = stamp[1] != link.fingerprint(item)
    if deleted:
        if (obj.users != 1 or len(obj.users_collection) != 1 or len(obj.users_scene) != 1
                or obj.users_collection[0].library or obj.override_library or obj.children):
            return "LOCK"
        return "DELETE_EDIT" if local else "DELETE"
    if local:
        return "BOTH" if remote else "LOCAL"
    if (base and base.get("stamp") and stamp[1] != link.fingerprint(item)
            and (item.get("relations") or revit_rfa.comparable(item.get("native")) !=
                 revit_rfa.comparable(base.get("native")))):
        # A committed move can change the native axis and its connected ports.
        # Allow a fresh relation baseline even if the element revision matches.
        return "CHANGE"
    return "CHANGE" if remote else "SAME"


class Review:
    omitted = 0
    retry_only = False
    ticket = None
    report = None

    def __init__(self, file, count, document, *, allow_deletes=False):
        self.scene = bpy.context.scene
        self.allow_deletes = allow_deletes
        self.scale = self.scene.unit_settings.scale_length
        self.document, self.file = document, file
        self.entries = link.history.read(self.scene, document)
        self.resources = exchange.Resources()
        self.old_site = exchange.read_site(self.scene, document)
        self.rows = []
        self.samples = {}
        self.overview = count > 1
        self.extent = None
        self.graph = {}
        self.page = self.current = 0
        self.handler = self.overlay = None
        self.cache = self.summary = None
        self.total = 0
        self.problem = self.failed = None
        self.show_site = False
        index = self.index()
        occupied = link.history.present(document) | bonsai_sync.occupied(document)
        scope = link.scene_scope(self.scene)
        offset = 0
        try:
            for item in link._pieces(file, count):
                self.resources.ingest(item)
                obj = index.resolve(item["id"])
                stamp = _stamp(obj)
                if item.get("deleted") and (not allow_deletes or scope != item.get("scope")):
                    raise LinkError("REVIT_SEQUENCE")
                base = self.entries.get(item["id"])
                status = _classify(obj, stamp, item, base)
                if obj is None and item["id"] in occupied:
                    status = "LOCK"
                if item.get("deleted") and base:
                    item.update({k: base[k] for k in ("name", "category", "level")})
                number = item["properties"].get("Revit.Id") or item["id"][-8:]
                self.rows.append(Row(item["id"], item["name"], item["category"] + " · " + item["level"],
                                     status, offset, stamp, number=number))
                if item["faces"] and count > 1:
                    # Revit already tessellates instances in model coordinates.
                    # Keep a bounded sample in that frame, never center by family.
                    v, faces = item["vertices"], item["faces"]
                    budget = max(1, 80000 // count)
                    stride = max(1, (len(faces) + budget - 1) // budget)
                    self.samples[len(self.rows)-1] = [tuple(x/self.scale for x in v[k])
                                                       for tri in faces[::stride] for k in tri]
                    lo = [min(p[i] for p in v) / self.scale for i in range(3)]
                    hi = [max(p[i] for p in v) / self.scale for i in range(3)]
                    if self.extent:
                        lo = list(map(min, lo, self.extent[0]))
                        hi = list(map(max, hi, self.extent[1]))
                    self.extent = lo, hi
                peers = set(rel.related(item.get("relations")))
                if obj and obj.get(rel.KEY):
                    peers.update(rel.related(rel.read(obj)["base"]))
                for peer in peers:
                    self.graph.setdefault(item["id"], set()).add(peer)
                    self.graph.setdefault(peer, set()).add(item["id"])
                offset = file.tell()
        except SyncError as exc:
            raise LinkError("REVIT_DUPLICATE") from exc
        self.current = next((i for i, row in enumerate(self.rows) if row.editable), 0)
        if not bpy.app.background:
            self.handler = bpy.types.SpaceView3D.draw_handler_add(self.paint, (), "WINDOW", "POST_VIEW")

    def index(self):
        return SourceIndex(self.scene.objects, self.document, link.IDENTITY, link.DOCUMENT)

    def item(self, row):
        self.file.seek(row.offset)
        return json.loads(self.file.readline(link.LINE + 1))

    def filtered(self, wm):
        key = (wm.lm_revit_filter, wm.lm_revit_find.strip().casefold())
        if not self.cache or self.cache[0] != key:
            mode, query = key
            self.cache = key, [i for i, row in enumerate(self.rows)
                               if (mode == "ALL" or row.status == mode or mode == "CONFLICTS" and row.status in CONFLICTS
                                   or mode == "DELETIONS" and row.status in DELETIONS
                                   or mode == "RESTORES" and row.status in RESTORES)
                               and query in f"{row.name} {row.number} {row.key} {row.detail}".casefold()]
            self.page = 0
        return self.cache[1]

    def choose(self, indices, accept):
        for i in indices:
            row = self.rows[i]
            if row.editable and row.accept != accept:
                self.total += 1 if accept else -1
                row.accept = accept

    def linked_rows(self):
        keys = rel.component(self.graph, self.rows[self.current].key)
        return [i for i, row in enumerate(self.rows) if row.key in keys]

    @property
    def site_changed(self):
        return self.resources.site is not None and self.resources.site != self.old_site

    def valid_scene(self):
        return bpy.context.scene == self.scene and self.scene.unit_settings.scale_length == self.scale

    def apply(self):
        return link._finish(self.apply_steps())

    def apply_steps(self):
        if not self.valid_scene():
            raise LinkError("REVIT_SCOPE")
        if bpy.context.mode != "OBJECT":
            raise LinkError("REVIT_OBJECT_MODE")
        chosen = [r for r in self.rows if r.accept and r.editable]
        if (exchange.read_site(self.scene, self.document) != self.old_site
                or link.history.read(self.scene, self.document) != self.entries):
            raise LinkError("REVIT_STALE")
        self.report = link.revit_feedback.Report(self.ticket)
        # Unchanged items can clear a previous failure even though they do not
        # have an editable checkbox. Never acknowledge unchecked modifications.
        index = self.index()
        pending_ifc = set()
        required = {key for r in chosen for key in self.graph.get(r.key, ())}
        for n, row in enumerate(self.rows):
            yield "check", n, len(self.rows), row.key
            same = row.status == "SAME" and _stamp(index.resolve(row.key)) == row.snapshot
            if same:
                self.report.success.add(row.key)
                if not index.resolve(row.key).get(bonsai_sync.KEY):
                    pending_ifc.add(row.key)
            elif row.key in required and not row.accept:
                raise LinkError("REVIT_RELATED")
        if not chosen:
            if self.site_changed:
                exchange.save_site(self.scene, self.document, self.resources.site)
            elif not self.ticket or not self.report.success:
                raise LinkError("REVIT_EMPTY")
            from . import bonsai_project
            bonsai_project.on_commit(self.scene, self.document, pending_ifc)
            return self.report.finish(dict(created=0, updated=0))
        # Re-check the complete decision set before the first mutation.
        occupied = link.history.present(self.document) | bonsai_sync.occupied(self.document)
        removals = {row.key for row in chosen if row.status in DELETIONS}
        if removals:
            # A surviving host, opening or MEP branch must not retain a
            # reference to an element about to disappear.
            updates = {r.key: r for r in chosen}
            peers = len(self.scene.objects)
            for n, peer in enumerate(self.scene.objects):
                key = peer.get(link.IDENTITY)
                yield "links", n, peers, key
                if key in removals or peer.get(link.DOCUMENT) != self.document or not peer.get(rel.KEY):
                    continue
                data = self.item(updates[key]).get("relations") if key in updates else rel.read(peer)["base"]
                if removals.intersection(rel.related(data)):
                    raise LinkError("REVIT_RELATED")
        for n, row in enumerate(chosen):
            yield "validate", n, len(chosen), row.key
            obj = index.resolve(row.key)
            if ((obj is None and row.key in occupied) or _stamp(obj) != row.snapshot or
                    _classify(obj, row.snapshot, self.item(row), self.entries.get(row.key)) != row.status):
                if self.ticket and row.key not in removals:
                    self.report.failed[row.key] = "REVIT_STALE"
                    continue
                error = LinkError("REVIT_STALE")
                error.piece = row.key
                raise error
        changes = [r for r in chosen if r.key not in removals and r.key not in self.report.failed]
        result = yield from link._publish_steps(
            (self.item(r) for r in changes), self.document, reviewed=True, piece_count=len(changes),
            resources=self.resources, remove=[index.resolve(key) for key in removals],
            report=self.report, dependencies=self.graph)
        from . import bonsai_project
        bonsai_project.on_commit(self.scene, self.document, pending_ifc)
        return result

    def refresh(self):
        # Re-read the current scene against the *same* received snapshot.
        # Never carry an approval across a change to the local object.
        if not self.valid_scene():
            raise LinkError("REVIT_SCOPE")
        updated = Review(self.file, len(self.rows), self.document, allow_deletes=self.allow_deletes)
        updated.retry_only, updated.omitted = self.retry_only, self.omitted
        updated.ticket = self.ticket
        updated.transfer_id = getattr(self, "transfer_id", None)
        if updated.old_site == self.old_site:
            updated.choose([i for i, (old, new) in enumerate(zip(self.rows, updated.rows))
                           if old.accept and old.status == new.status and old.snapshot == new.snapshot
                           and self.entries.get(old.key) == updated.entries.get(new.key)], True)
        if self.handler:
            bpy.types.SpaceView3D.draw_handler_remove(self.handler, "WINDOW")
        self.resources.cleanup()
        return updated

    def frame_all(self, context):
        self.overview = True
        self.overlay = None
        if self.extent and context.area and context.area.type == "VIEW_3D":
            lo, hi = map(Vector, self.extent)
            view = context.space_data.region_3d
            view.view_location = (lo + hi) / 2
            view.view_distance = max((hi - lo).length * 1.4, .1)

    def focus(self, context, index):
        self.current = index
        self.overlay = self.summary = None
        if context.area and context.area.type == "VIEW_3D" and self.valid_scene():
            item = self.item(self.rows[index])
            points = [Vector(v) / self.scale for v in item["vertices"]]
            obj = self.index().resolve(item["id"])
            if obj:
                points.extend(obj.matrix_world @ Vector(p) for p in obj.bound_box)
                if obj.visible_get():
                    obj.select_set(True)
                    context.view_layer.objects.active = obj
            if not points:
                return
            lo = Vector(min(v[i] for v in points) for i in range(3))
            hi = Vector(max(v[i] for v in points) for i in range(3))
            view = context.space_data.region_3d
            view.view_location = (lo + hi) / 2
            view.view_distance = max((hi - lo).length * 1.4, 0.1)

    def details(self):
        if self.summary is None:
            item = self.item(self.rows[self.current])
            try:
                obj = self.index().resolve(item["id"])
            except SyncError:
                return ["Identidad ambigua"]
            def size(points, scale):
                extent = [max(v[i] for v in points) - min(v[i] for v in points) for i in range(3)]
                return " × ".join(f"{v * scale:.3f}".rstrip("0").rstrip(".") for v in extent) + " m"
            info = []
            if obj and obj.type == "MESH":
                info.append("Blender  " + size([obj.matrix_world @ Vector(p) for p in obj.bound_box], self.scale))
            if item.get("deleted"):
                info.append("Revit · eliminado")
            else:
                info.append("Revit      " + size(item["vertices"], 1))
                center = [(min(v[i] for v in item["vertices"]) + max(v[i] for v in item["vertices"])) / 2
                          for i in range(3)]
                info.append("Centro XYZ · " + " / ".join(f"{x:.2f}" for x in center) + " m")
            if obj:
                local = link.bim.properties(obj)
                for key, value in item["properties"].items():
                    if str(local.get(key, "—")) != value:
                        info.append(f"{key} · {local.get(key, '—')} → {value}")
                        if len(info) >= 5:
                            break
            self.summary = info
        return self.summary

    def paint(self):
        if _progress or not self.valid_scene() or not bpy.context.window_manager.lm_revit_overlay:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        if self.overlay is None:
            item = self.item(self.rows[self.current])
            shader = gpu.shader.from_builtin("UNIFORM_COLOR" if bpy.app.version >= (4, 0) else "3D_UNIFORM_COLOR")
            # Bound preview cost independently of the actual imported geometry.
            step = max(1, (len(item["faces"]) + 79999) // 80000)
            triangles = item["faces"][::step]
            coords = [Vector(item["vertices"][v]) / self.scale for tri in triangles for v in tri]
            incoming = batch_for_shader(shader, "TRIS", {"pos": coords}) if coords else None
            before = local_faces = None
            try:
                obj = self.index().resolve(item["id"])
            except SyncError:
                obj = None
            if obj and obj.type == "MESH":
                mesh = obj.data
                mesh.calc_loop_triangles()
                step = max(1, (len(mesh.loop_triangles) + 79999) // 80000)
                local = [obj.matrix_world @ mesh.vertices[v].co
                         for i in range(0, len(mesh.loop_triangles), step) for v in mesh.loop_triangles[i].vertices]
                if local:
                    local_faces = batch_for_shader(shader, "TRIS", {"pos": local})
                stride = max(1, (len(mesh.edges) + 79999) // 80000)
                lines = [obj.matrix_world @ mesh.vertices[v].co for i in range(0, len(mesh.edges), stride)
                         for v in mesh.edges[i].vertices]
                if lines:
                    before = batch_for_shader(shader, "LINES", {"pos": lines})
            others = [point for i, points in self.samples.items() if i != self.current
                      for point in points] if self.overview else []
            group = batch_for_shader(shader, "TRIS", {"pos": others}) if others else None
            self.overlay = shader, incoming, before, local_faces, group
        shader, incoming, before, local_faces, group = self.overlay
        blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
        try:
            gpu.state.blend_set("ALPHA")
            gpu.state.depth_test_set("NONE")
            shader.bind()
            if group:
                shader.uniform_float("color", (1, .72, .18, .22))
                group.draw(shader)
            shader.uniform_float("color", (1, .38, .06, .42))
            if incoming:
                incoming.draw(shader)
            if local_faces:
                shader.uniform_float("color", (.05, .55, .82, .42) if incoming else (1, .09, .06, .55))
                local_faces.draw(shader)
            if before:
                shader.uniform_float("color", (.12, .96, 1, 1))
                before.draw(shader)
        finally:
            gpu.state.depth_test_set(depth)
            gpu.state.blend_set(blend)


def active():
    return _session is not None


def applying():
    return _progress is not None


def _stop_progress(*_):
    global _progress
    current, _progress = _progress, None
    if current:
        current.close()
        redraw()


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def cancel(*_, applied=False):
    global _session, _last_result
    _stop_progress()
    if _:
        _last_result = None
    if _session:
        if not applied and _session.ticket and not _session.ticket.with_suffix(".applied").is_file():
            try:
                link.revit_feedback.deliver(_session.ticket, {})
            except OSError:
                pass
        if _session.handler:
            bpy.types.SpaceView3D.draw_handler_remove(_session.handler, "WINDOW")
        _session.file.close()
        _session = None
        redraw()


def stage(stream, count, document, *, allow_deletes=False, omitted=0, retry_only=False):
    global _session, _last_result
    if active():
        raise LinkError("REVIT_REVIEW_BUSY")
    wm = bpy.context.window_manager
    wm.lm_revit_filter, wm.lm_revit_find = "ALL", ""
    wm.lm_revit_overlay = True
    _session = Review(stream, count, document, allow_deletes=allow_deletes and not (omitted or retry_only))
    _last_result = None
    _session.omitted, _session.retry_only = omitted, retry_only
    redraw()
    return dict(count=count, pending=True, created=0, updated=0, kept=0, conflicts=0, examples=[])


class LUMORA_OT_revit_decide(bpy.types.Operator):
    bl_idname = "lumora.revit_decide"
    bl_label = "Revisar cambios de Revit"
    bl_description = "Elige entre usar la revisión de Revit y conservar la versión de Blender antes de aplicar"
    action: StringProperty()
    index: IntProperty(default=-1)

    def execute(self, context):
        global _session, _last_result
        if applying():
            return {"CANCELLED"}
        if self.action == "dismiss":
            _last_result = None
            redraw()
            return {"FINISHED"}
        if self.action == "receipt" and _last_result:
            try:
                link.revit_feedback.deliver(_last_result["path"], _last_result["retry"],
                                            _last_result["repaired"], _last_result["groups"])
                _last_result["retry"] = None
            except OSError:
                self.report({"ERROR"}, "No se pudo guardar el informe local de Revit.")
            redraw()
            return {"FINISHED"}
        session = _session
        if not session:
            return {"CANCELLED"}
        if self.action == "cancel":
            cancel()
            return {"FINISHED"}
        if not session.valid_scene():
            self.report({"WARNING"}, "Vuelve a la escena y escala de la revisión")
            return {"CANCELLED"}
        rows = session.filtered(context.window_manager)
        if self.action == "page":
            session.page = self.index
        elif self.action == "site":
            session.show_site = not session.show_site
        elif self.action == "refresh":
            try:
                _session = session.refresh()
            except (LinkError, SyncError) as exc:
                self.report({"ERROR"}, f"No se pudo comparar · {exc}")
                return {"CANCELLED"}
            context.window_manager.lm_revit_overlay = True
            self.report({"INFO"}, "Comparación actualizada. Revisa las decisiones antes de aplicar.")
        elif self.action == "skip_error" and session.failed is not None:
            session.choose([session.failed], False)
            session.problem = session.failed = None
        elif self.action == "all_views":
            context.window_manager.lm_revit_overlay = True
            session.frame_all(context)
        elif self.action == "single":
            context.window_manager.lm_revit_overlay = True
            session.overview = False
            session.focus(context, session.current)
        elif self.action == "focus":
            context.window_manager.lm_revit_overlay = True
            session.focus(context, self.index)
        elif self.action == "new":
            session.choose([i for i in rows if session.rows[i].status == "NEW"], True)
        elif self.action in ("linked", "unlink"):
            session.choose(session.linked_rows(), self.action == "linked")
        elif self.action in ("incoming", "local"):
            session.choose([self.index], self.action == "incoming")
        elif self.action == "toggle":
            session.choose([self.index], not session.rows[self.index].accept)
        else:
            if self.action == "accept" and context.window_manager.lm_revit_filter == "ALL":
                rows = [i for i in rows if session.rows[i].status not in DELETIONS | RESTORES]
            session.choose(rows, self.action == "accept")
        redraw()
        return {"FINISHED"}


class LUMORA_OT_revit_apply(bpy.types.Operator):
    bl_idname = "lumora.revit_apply"
    bl_label = "Aplicar revisiones marcadas"
    bl_description = "Aplica las decisiones marcadas en la comparación. Revisa las bajas y la ubicación antes de confirmar"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        if not _session:
            return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        if _session:
            conflicts = sum(r.accept and r.status in CONFLICTS | {"LOCAL"} for r in _session.rows)
            self.layout.label(text=f"Aplicar {_session.total} piezas de Revit")
            if _session.total:
                self.layout.label(text="Si una falla, continuarán los grupos independientes.")
            deleted = sum(r.accept and r.status in DELETIONS for r in _session.rows)
            restored = sum(r.accept and r.status in RESTORES for r in _session.rows)
            if deleted:
                self.layout.label(text=f"Eliminar de Blender · {deleted}", icon="ERROR")
            if restored:
                self.layout.label(text=f"Restaurar desde Revit · {restored}", icon="LOOP_BACK")
            if _session.site_changed:
                self.layout.label(text="Se actualizará la ubicación de todo el vínculo.", icon="WORLD")
            if conflicts:
                self.layout.label(text=f"Ediciones locales o bajas en conflicto · {conflicts}", icon="ERROR")
                self.layout.label(text="Usar Revit sustituye las propiedades BIM editadas.")
            self.layout.label(text="Las demás piezas se conservan.")

    def execute(self, context):
        global _progress
        if not _session or applying():
            return {"CANCELLED"}
        if bpy.app.background or not context.window:
            return self._advance(context)
        _session.problem = _session.failed = None
        self._job = _progress = Progress(_session)
        try:
            self._job.open(context)
            if context.window_manager.modal_handler_add(self) is False:
                raise RuntimeError("Blender no pudo iniciar el indicador de progreso.")
        except Exception:
            _stop_progress()
            raise
        redraw()
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if _progress is not self._job or _session is not self._job.review:
            return {"CANCELLED"}
        if event.type == "ESC" and event.value == "PRESS":
            self.cancel(context)
            self.report({"INFO"}, "Aplicación cancelada. Se conservan las decisiones de la revisión.")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"RUNNING_MODAL"}
        return self._advance(context)

    def cancel(self, context):
        if _progress is getattr(self, "_job", None):
            _stop_progress()

    def _advance(self, context):
        try:
            if applying():
                if not _session.valid_scene():
                    raise LinkError("REVIT_SCOPE")
                if context.mode != "OBJECT":
                    raise LinkError("REVIT_OBJECT_MODE")
                result = _progress.advance()
                if result is None:
                    redraw()
                    return {"RUNNING_MODAL"}
                _stop_progress()
            else:
                result = _session.apply()
        except OSError:
            _stop_progress()
            self.report({"ERROR"}, "No se pudo leer o guardar la revisión. Revisa el almacenamiento y vuelve a intentar.")
            return {"CANCELLED"}
        except (LinkError, SyncError) as exc:
            _stop_progress()
            code = getattr(exc, "review_code", getattr(exc, "code", str(exc)))
            message = {
                "REVIT_RELATED": "Revisa y acepta el conjunto vinculado.",
                "REVIT_STALE": "Cambió la revisión local. Vuelve a comparar antes de sustituirla.",
                "REVIT_SCOPE": "Vuelve a la escena y escala originales.",
                "REVIT_OBJECT_MODE": "Activa el modo Objeto antes de aplicar.",
                "REVIT_RESTORE_RFA": "Revisa los archivos de familia incrustados.",
                "REVIT_NATIVE": "Comprueba los datos de restauración de la familia.",
                "REVIT_MESH": "La malla necesita corrección en Revit.",
                "REVIT_PIECE_LIMIT": "Simplifica esta pieza en Revit.",
                "REVIT_TEXTURE": "Comprueba las imágenes y los canales de textura.",
                "REVIT_TEXTURE_MISSING": "Falta una imagen de material.",
                "REVIT_SHADER": "El material requiere un mapa compatible.",
                "REVIT_SITE": "Comprueba la ubicación del proyecto y sus unidades.",
                "REVIT_INVALID": "La pieza contiene datos incompatibles.",
                "REVIT_DUPLICATE": "Hay varias piezas vinculadas con el mismo ID.",
                "DUPLICATE": "Hay varias piezas vinculadas con el mismo ID.",
                "REVIT_EMPTY": "Marca las piezas que quieres aplicar.",
            }.get(code, "Revisa los datos de la transferencia.")
            key = getattr(exc, "piece", None)
            failed = next((i for i, row in enumerate(_session.rows) if row.key == key), None)
            if failed is not None:
                _session.current = failed
                _session.overlay = _session.summary = None
                code += " · ID " + _session.rows[failed].number
            context.window_manager.lm_revit_overlay = True
            _session.failed = failed
            _session.problem = code, message
            redraw()
            self.report({"ERROR"}, f"{code} · {message}")
            return {"CANCELLED"}
        except Exception as exc:
            import traceback
            traceback.print_exc()
            number = _progress.numbers.get(_progress.key) if applying() else None
            _stop_progress()
            title = "Error al aplicar" + (f" · ID {number}" if number else "")
            _session.problem = title, str(exc) or type(exc).__name__
            self.report({"ERROR"}, f"{title} · {_session.problem[1]}")
            return {"CANCELLED"}
        summary = show_result(result, _session.report, _session.rows, omitted=_session.omitted)
        cancel(applied=True)
        self.report({"WARNING"} if result.get("failed") or result.get("feedbackError") else {"INFO"}, summary)
        return {"FINISHED"}


def show_result(result, report, rows=(), detail_pass=0, *, omitted=0):
    global _last_result
    summary = f"Nuevos {result['created']} · Actualizados {result['updated']} · Eliminados {result.get('deleted', 0)}"
    issues = report.failed
    if report.repaired:
        summary += f" · Mallas reparadas {len(report.repaired)}"
    if detail_pass:
        summary = "Última retriangulación · " + ("Fina", "Media", "Gruesa")[detail_pass-1] + " · " + summary
    if rows or issues or report.repaired or result.get("feedbackError") or detail_pass:
        if detail_pass:
            summary += f" · Fallidas en este intento {len(issues)}"
            if result.get("conflicts"):
                summary += f" · Conflictos conservados {result['conflicts']}"
        else:
            summary += f" · Pendientes {len(issues)}"
        examples = [(r.number, r.name, issues[r.key]) for r in rows if r.key in issues][:6]
        counts = []
        if rows:
            marked = sum(r.accept and r.editable for r in rows)
            counts = [f"Registros recibidos · {len(rows)}", f"Marcados · {marked}"]
            for name, value in (
                ("Sin cambios", sum(r.status == "SAME" for r in rows)),
                ("Protegidos", sum(r.status == "LOCK" for r in rows)),
                ("Ya eliminados", sum(r.status == "GONE" for r in rows)),
                ("Sin marcar", sum(r.editable and not r.accept for r in rows)),
                ("Fallidas en Revit", omitted),
            ):
                if value:
                    counts.append(f"{name} · {value}")
        _last_result = dict(scene=bpy.context.scene, summary=summary, counts=counts, path=report.path,
                            retry=report.outcomes() if result.get("feedbackError") else None,
                            deferred=result.get("deferred"), examples=examples, detail=detail_pass,
                            repaired=list(report.repaired), groups=report.mesh_groups,
                            fixed=[(r.number, report.repaired[r.key]) for r in rows if r.key in report.repaired][:6])
        redraw()
    return summary


def button(layout, text, action, index=-1, icon="NONE", depress=False):
    op = layout.operator("lumora.revit_decide", text=text, icon=icon, depress=depress)
    op.action, op.index = action, index


class LUMORA_OT_revit_slide(bpy.types.Operator):
    bl_idname = "lumora.revit_slide"
    bl_label = "Ajustar en el muro"
    bl_description = "Desplaza la abertura desde la posición actual según el sentido del muro de Revit"
    bl_options = {"REGISTER", "UNDO"}

    distance: FloatProperty(name="A lo largo (m)", precision=4)
    rise: FloatProperty(name="En vertical (m)", precision=4)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.active_object
        if not obj or context.mode != "OBJECT" or not obj.get(rel.KEY):
            return {"CANCELLED"}
        scale = context.scene.unit_settings.scale_length
        try:
            r = rel.export(obj, obj.matrix_world, scale)
            if r["kind"] not in ("door", "window") or r["delta"] is None:
                raise LinkError("REVIT_INVALID")
            doc = obj.get(link.DOCUMENT, "")
            wall = SourceIndex(context.scene.objects, doc, link.IDENTITY, link.DOCUMENT).resolve(r["hostId"])
            if not wall or wall.get(link.DOCUMENT, "") != doc or not wall.get(rel.KEY):
                raise LinkError("REVIT_RELATED")
            host = rel.export(wall, wall.matrix_world, scale)
            if (host["kind"] != "wall" or not host.get("end") or host.get("orientation") == "curved"
                    or host["delta"] is None or Vector(host["delta"]).length > rel.TOL
                    or obj[link.IDENTITY] not in host["links"]
                    or r.get("hostRevision") and r["hostRevision"] != wall.get(link.REVISION)):
                raise LinkError("REVIT_RELATED")
        except (LinkError, SyncError):
            self.report({"WARNING"}, "Actualiza la abertura y su muro recto desde Revit.")
            return {"CANCELLED"}
        axis = Vector(host["end"]) - Vector(host["start"])
        if axis.length < rel.TOL or abs(axis.z) > rel.TOL:
            self.report({"WARNING"}, "Se requiere un eje horizontal de muro.")
            return {"CANCELLED"}
        unit = axis.normalized()
        delta = Vector(r["delta"])
        along = delta.dot(unit) + self.distance
        position = (Vector(r["start"]) - Vector(host["start"])).dot(unit) + along
        if not 0 <= position <= axis.length:
            self.report({"WARNING"}, "El punto de inserción quedaría fuera del muro.")
            return {"CANCELLED"}
        obj.location += (unit * along + Vector((0, 0, delta.z + self.rise)) - delta) / scale
        context.view_layer.update()
        revit_openings.update(context.scene, [obj])
        return {"FINISHED"}


class LUMORA_OT_revit_related(bpy.types.Operator):
    bl_idname = "lumora.revit_related"
    bl_label = "Seleccionar conjunto vinculado"
    bl_description = "Selecciona solo el conjunto del mismo documento, incluidos ramales y accesorios"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        active = context.active_object
        if not active or context.mode != "OBJECT" or not active.get(rel.KEY):
            return {"CANCELLED"}
        doc = active.get(link.DOCUMENT, "")
        index = SourceIndex(context.scene.objects, doc, link.IDENTITY, link.DOCUMENT)
        pending = [active[link.IDENTITY]]
        selected = {}
        try:
            while pending:
                key = pending.pop()
                if key in selected:
                    continue
                obj = index.resolve(key)
                if (not obj or obj.get(link.DOCUMENT, "") != doc or obj.hide_select
                        or context.view_layer.objects.get(obj.name) != obj or not obj.visible_get()):
                    self.report({"WARNING"}, "Falta una pieza vinculada. Envía o muestra el conjunto completo.")
                    return {"CANCELLED"}
                selected[key] = obj
                data = rel.read(obj)
                if data:
                    pending.extend(rel.related(data["base"]))
        except (LinkError, SyncError):
            self.report({"WARNING"}, "Revisa el vínculo o los identificadores duplicados.")
            return {"CANCELLED"}
        for obj in list(context.selected_objects):
            obj.select_set(False)
        for obj in selected.values():
            obj.select_set(True)
        self.report({"INFO"}, f"Conjunto de Revit · {len(selected)} piezas")
        return {"FINISHED"}


def draw_native(layout, context):
    obj = context.active_object
    if obj and obj.select_get() and obj.get(link.DOCUMENT):
        try:
            site = exchange.read_site(context.scene, obj[link.DOCUMENT])
            if site:
                point = [v * context.scene.unit_settings.scale_length for v in obj.matrix_world.translation]
                cursor = [v * context.scene.unit_settings.scale_length for v in context.scene.cursor.location]
                exchange.draw_site(layout, site, point, cursor)
        except LinkError:
            layout.label(text="Revisa la ubicación del vínculo", icon="ERROR")
    if not obj or not obj.get(rel.KEY) or not obj.select_get() or context.mode != "OBJECT":
        return
    box = layout.box()
    try:
        data = rel.read(obj)
        r = data["base"]
    except LinkError:
        box.label(text="Actualiza el vínculo con Revit", icon="ERROR")
        return
    box.label(text="Revit · " + rel.LABELS[r["kind"]], icon="LINKED")
    if r["kind"] == "network":
        n = sum(bool(p.get("peerId")) for p in r["ports"])
        box.label(text=f"{n} de {len(r['ports'])} conectores unidos")
        if r.get("role") == "fitting":
            box.label(text="G · Reenrutar ramales", icon="LINKED")
            if warning := revit_branches.warning(obj):
                import textwrap
                for line in textwrap.wrap(warning, width=30):
                    box.label(text=line, icon="ERROR")
        elif obj.data.get(revit_preview.ROUTE):
            pts = list(map(Vector, json.loads(obj.data[revit_preview.ROUTE])))
            length = sum((a-b).length for a,b in zip(pts,pts[1:]))
            box.label(text=f"{len(pts)-2} codos · Eje {length:.3f} m", icon="CURVE_DATA")
        elif "stretch" in data:
            a, b = map(Vector, data["stretch"])
            length = (Vector(r["end"]) + b - Vector(r["start"]) - a).length
            box.label(text=f"Longitud propuesta · {length:.3f} m")
        else:
            box.label(text="Mueve la red completa con G")
    elif r["kind"] in ("door", "window"):
        if "rehost" in data:
            box.label(text="Cambio de muro pendiente", icon="INFO")
            box.operator("lumora.revit_rehost", text="Restaurar posición original", icon="LOOP_BACK").restore = True
        else:
            box.operator("lumora.revit_slide", icon="ORIENTATION_LOCAL")
        box.operator("lumora.revit_rehost", icon="MOD_BUILD").restore = False
        if warning := revit_openings.warning(obj):
            import textwrap
            for line in textwrap.wrap(warning, width=30):
                box.label(text=line, icon="ERROR")
        else:
            box.label(text="Vista previa de vanos activa", icon="VIEW3D")
    elif r["kind"] == "wall":
        if obj.data.get(revit_preview.CUTS):
            box.label(text="Vanos · Vista previa local", icon="VIEW3D")
        else:
            box.label(text=f"Aberturas vinculadas · {len(r['links'])}")
    else:
        box.label(text="Eje y niveles vinculados")
    if rel.related(r):
        box.operator("lumora.revit_related", text="Seleccionar conjunto", icon="RESTRICT_SELECT_OFF")


def draw(layout, context):
    if applying():
        _progress.panel(layout.box())
        return
    s = _session
    if not s:
        result = _last_result
        if result and result["scene"] == context.scene:
            box = layout.box()
            box.label(text="Resultado de Revit", icon="INFO")
            for line in result["counts"]:
                box.label(text=line)
            box.separator()
            for part in result["summary"].split(" · "):
                box.label(text=part)
                if part.startswith("Mallas reparadas"):
                    box.label(text="Incluidas en las aplicadas", icon="CHECKMARK")
            for number, name, code in result["examples"]:
                box.label(text=f"ID {number} · {name}", icon="ERROR")
                box.label(text=code)
            for number, (removed, separated, unused) in result["fixed"]:
                box.label(text=f"ID {number} · Reparada", icon="CHECKMARK")
                if removed:
                    box.label(text=f"Caras sin área retiradas · {removed}")
                if separated:
                    box.label(text=f"Caras superpuestas separadas · {separated}")
                if unused:
                    box.label(text=f"Vértices sueltos retirados · {unused}")
            if result["deferred"]:
                box.label(text=f"Bajas aplazadas · {result['deferred']}")
            if result["retry"] is not None:
                box.label(text="Informe sin guardar", icon="ERROR")
                button(box, "Reintentar informe", "receipt", icon="FILE_REFRESH")
            elif result["groups"]:
                box.label(text="Reintento disponible en Revit", icon="FILE_REFRESH")
            elif result["path"] and (result["examples"] or result["detail"]):
                box.label(text="En Revit → Enviar a Blender")
                box.label(text="Ver y seleccionar pendientes en Revit")
            elif not result["path"] and result["examples"]:
                box.label(text="Actualiza el conector de Revit.")
            button(box, "Cerrar resumen", "dismiss")
        draw_native(layout, context)
        return
    wm = context.window_manager
    box = layout.box()
    header = box.row(align=True)
    header.label(text="Comparar con Revit", icon="VIEW3D")
    if s.problem:
        box.label(text=s.problem[0], icon="ERROR")
        import textwrap
        for line in textwrap.wrap(s.problem[1], 36):
            box.label(text=line)
        if s.failed is not None and s.rows[s.failed].accept:
            button(box, "Desmarcar pieza con error", "skip_error", icon="X")
        button(box, "Actualizar comparación", "refresh", icon="FILE_REFRESH")
    box.label(text=f"Recibidos {len(s.rows)} · Marcados {s.total}")
    if s.retry_only:
        box.label(text=f"Reenvío de pendientes · {len(s.rows)}", icon="FILE_REFRESH")
    if s.omitted:
        box.label(text=f"Envío parcial · {s.omitted} fallidas en Revit", icon="ERROR")
        box.label(text="Termina la revisión antes de reenviar.")
        box.label(text="Las piezas ausentes se conservan.")
    if s.site_changed:
        button(box, "Cambio de ubicación", "site", icon="TRIA_DOWN" if s.show_site else "TRIA_RIGHT")
        if s.show_site:
            exchange.draw_site(box, s.resources.site)
    button(header, "", "focus", s.current, "ZOOM_SELECTED")
    box.prop(wm, "lm_revit_overlay", text="Vista previa 3D")
    if not wm.lm_revit_overlay:
        box.label(text="Piezas en espera · vista oculta", icon="HIDE_ON")
    if s.samples:
        views = box.row(align=True)
        button(views, "Encuadrar todo", "all_views", icon="VIEWZOOM", depress=s.overview)
        button(views, "Solo actual", "single", depress=not s.overview)
    box.prop(wm, "lm_revit_find", text="", icon="VIEWZOOM")
    box.prop(wm, "lm_revit_filter", text="")
    matches = s.filtered(wm)
    new = sum(s.rows[i].status == "NEW" and not s.rows[i].accept for i in matches)
    if new:
        button(box, f"Marcar nuevas · {new}", "new", icon="CHECKBOX_HLT")
    bar = box.row(align=True)
    button(bar, "Marcar sin bajas" if wm.lm_revit_filter == "ALL" else "Marcar filtro", "accept")
    button(bar, "Desmarcar", "keep")
    for i in matches[s.page * 6:s.page * 6 + 6]:
        row = s.rows[i]
        line = box.row(align=True)
        toggle = line.row(align=True)
        toggle.enabled = row.editable
        button(toggle, "", "toggle", i, "CHECKBOX_HLT" if row.accept else "CHECKBOX_DEHLT")
        button(line, f"{i+1} · {row.name}", "focus", i, "VIEWZOOM", s.current == i)
        line.label(text=LABELS[row.status])
    pages = max(1, (len(matches) + 5) // 6)
    bar = box.row(align=True)
    button(bar, "", "page", max(0, s.page - 1), "TRIA_LEFT")
    bar.label(text=f"{len(matches)} piezas · {s.page + 1}/{pages}")
    button(bar, "", "page", min(pages - 1, s.page + 1), "TRIA_RIGHT")
    current = s.rows[s.current]
    box.separator()
    box.label(text=current.name + " · " + LABELS[current.status], icon="OBJECT_DATA")
    box.label(text=f"ID {current.number} · {current.detail}")
    if current.editable:
        choices = box.row(align=True)
        accept = ("Eliminar en Blender" if current.status in DELETIONS else
                  "Restaurar de Revit" if current.status in RESTORES else "Usar Revit")
        button(choices, accept, "incoming", s.current, depress=current.accept)
        button(choices, "Conservar Blender", "local", s.current, depress=not current.accept)
    if current.editable and current.snapshot and not current.snapshot[1]:
        box.label(text="Usar Revit sustituye la malla de Blender", icon="ERROR")
    if current.status in DELETIONS | RESTORES | CONFLICTS:
        box.label(text="Filtra por estado para decidir en lote", icon="INFO")
    if current.key in s.graph:
        group = box.split(factor=.65, align=True)
        button(group, "Aceptar conjunto", "linked", icon="LINKED")
        button(group, "Omitir", "unlink")
    if s.valid_scene():
        for text in s.details():
            box.label(text=text)
    if current.status == "LOCK":
        box.label(text="Sin base fiable o malla personalizada", icon="LOCKED")
    count = s.total
    if not count and any(r.editable for r in s.rows):
        box.label(text="Marca piezas para importarlas.", icon="INFO")
    action = box.row()
    unchanged = s.ticket and any(r.status == "SAME" for r in s.rows)
    action.enabled = bool(count or s.site_changed or unchanged) and s.valid_scene()
    label = f"Aplicar piezas · {count} de {len(s.rows)}" if count else (
        "Aplicar solo ubicación" if s.site_changed else
        "Confirmar sin cambios" if unchanged else "Ninguna pieza marcada")
    action.operator("lumora.revit_apply", text=label, icon="CHECKMARK")
    button(box, "Cancelar revisión", "cancel")


CLASSES = (revit_host.LUMORA_OT_revit_rehost, LUMORA_OT_revit_slide, LUMORA_OT_revit_related, LUMORA_OT_revit_decide, LUMORA_OT_revit_apply)


def install(enable):
    revit_branches.install(enable)
    revit_openings.install(enable)
    wm = bpy.types.WindowManager
    if enable:
        wm.lm_revit_find = StringProperty(name="Buscar pieza, nivel o clase", options={"SKIP_SAVE"})
        wm.lm_revit_overlay = BoolProperty(name="Comparar en 3D", default=True, options={"SKIP_SAVE"})
        wm.lm_revit_filter = EnumProperty(items=[("ALL", "Todos los cambios", ""),
                                         ("CONFLICTS", "Todos los conflictos", ""),
                                         ("DELETIONS", "Bajas en Revit", ""),
                                         ("RESTORES", "Bajas en Blender", "")] +
                                         [(k, v, "") for k, v in LABELS.items()], options={"SKIP_SAVE"})
    else:
        del wm.lm_revit_find, wm.lm_revit_filter, wm.lm_revit_overlay
    # A save triggered by another window must not persist a partial update.
    if enable:
        bpy.app.handlers.save_pre.append(_stop_progress)
    elif _stop_progress in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(_stop_progress)
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre):
        if enable:
            handlers.append(cancel)
        elif cancel in handlers:
            handlers.remove(cancel)
