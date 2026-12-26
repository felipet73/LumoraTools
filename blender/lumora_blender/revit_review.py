"""A pending Revit revision stays in the transfer file, outside the scene."""
from dataclasses import dataclass
import json

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
from mathutils import Vector

from . import revit_link as link
from .connector_sync import SourceIndex, SyncError
from .link import LinkError

_session = None
LABELS = {"NEW": "Nuevo", "CHANGE": "Modificado", "LOCAL": "Cambio local", "BOTH": "Conflicto",
          "LOCK": "Protegido", "SAME": "Sin cambios"}


@dataclass
class Row:
    key: str
    name: str
    detail: str
    status: str
    offset: int
    snapshot: tuple
    accept: bool = False

    @property
    def editable(self):
        return self.status not in {"LOCK", "SAME"}


def _stamp(obj):
    if obj is None:
        return ()
    return obj.as_pointer(), obj.get(link.REMOTE), link._local_state(obj)


def _classify(obj, stamp, item):
    if obj is None:
        return "NEW"
    # A mesh replacement cannot preserve authored rigs, UVs or procedural stacks.
    if (not stamp[2] or not stamp[1] or obj.data.users > 1 or link.bim.edits(obj) or
            any(obj.delta_location) or any(obj.delta_rotation_euler) or tuple(obj.delta_scale) != (1, 1, 1)):
        return "LOCK"
    local = stamp[2] != obj.get(link.LOCAL)
    remote = stamp[1] != link.fingerprint(item)
    if local:
        return "BOTH" if remote else "LOCAL"
    return "CHANGE" if remote else "SAME"


class Review:
    def __init__(self, file, count, document):
        self.scene = bpy.context.scene
        self.scale = self.scene.unit_settings.scale_length
        self.document, self.file = document, file
        self.rows = []
        self.page = self.current = 0
        self.handler = self.overlay = None
        self.cache = self.summary = None
        self.total = 0
        index = self.index()
        offset = 0
        try:
            for item in link._pieces(file, count):
                obj = index.resolve(item["id"])
                stamp = _stamp(obj)
                status = _classify(obj, stamp, item)
                self.rows.append(Row(item["id"], item["name"], item["category"] + " · " + item["level"],
                                     status, offset, stamp))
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
                               if (mode == "ALL" or row.status == mode)
                               and query in f"{row.name} {row.key} {row.detail}".casefold()]
            self.page = 0
        return self.cache[1]

    def choose(self, indices, accept):
        for i in indices:
            row = self.rows[i]
            if row.editable and row.accept != accept:
                self.total += 1 if accept else -1
                row.accept = accept

    def valid_scene(self):
        return bpy.context.scene == self.scene and self.scene.unit_settings.scale_length == self.scale

    def apply(self):
        if not self.valid_scene() or bpy.context.mode != "OBJECT":
            raise LinkError("REVIT_SEQUENCE")
        chosen = [r for r in self.rows if r.accept and r.editable]
        if not chosen:
            raise LinkError("REVIT_EMPTY")
        # Re-check the complete decision set before the first mutation.
        index = self.index()
        for row in chosen:
            obj = index.resolve(row.key)
            if _stamp(obj) != row.snapshot or _classify(obj, row.snapshot, self.item(row)) != row.status:
                raise LinkError("REVIT_STALE")
        return link._publish((self.item(row) for row in chosen), self.document, reviewed=True)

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
            info.append("Revit      " + size(item["vertices"], 1))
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
        if not self.valid_scene() or not bpy.context.window_manager.lm_revit_overlay:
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
            incoming = batch_for_shader(shader, "TRIS", {"pos": coords})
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
            self.overlay = shader, incoming, before, local_faces
        shader, incoming, before, local_faces = self.overlay
        blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
        try:
            gpu.state.blend_set("ALPHA")
            gpu.state.depth_test_set("NONE")
            shader.bind()
            shader.uniform_float("color", (1, .38, .06, .32))
            incoming.draw(shader)
            if local_faces:
                shader.uniform_float("color", (.05, .55, .82, .42))
                local_faces.draw(shader)
            if before:
                shader.uniform_float("color", (.12, .96, 1, 1))
                before.draw(shader)
        finally:
            gpu.state.depth_test_set(depth)
            gpu.state.blend_set(blend)


def active():
    return _session is not None


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def cancel(*_):
    global _session
    if _session:
        if _session.handler:
            bpy.types.SpaceView3D.draw_handler_remove(_session.handler, "WINDOW")
        _session.file.close()
        _session = None
        redraw()


def stage(stream, count, document):
    global _session
    if active():
        raise LinkError("REVIT_REVIEW_BUSY")
    wm = bpy.context.window_manager
    wm.lm_revit_filter, wm.lm_revit_find = "ALL", ""
    wm.lm_revit_overlay = True
    _session = Review(stream, count, document)
    redraw()
    return dict(count=count, pending=True, created=0, updated=0, kept=0, conflicts=0, examples=[])


class LUMORA_OT_revit_decide(bpy.types.Operator):
    bl_idname = "lumora.revit_decide"
    bl_label = "Revisar cambios de Revit"
    action: StringProperty()
    index: IntProperty(default=-1)

    def execute(self, context):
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
        elif self.action == "focus":
            session.focus(context, self.index)
        elif self.action == "toggle":
            session.choose([self.index], not session.rows[self.index].accept)
        else:
            session.choose(rows, self.action == "accept")
        redraw()
        return {"FINISHED"}


class LUMORA_OT_revit_apply(bpy.types.Operator):
    bl_idname = "lumora.revit_apply"
    bl_label = "Aplicar revisiones marcadas"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        if not _session:
            return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        if _session:
            conflicts = sum(r.accept and r.status in {"BOTH", "LOCAL"} for r in _session.rows)
            self.layout.label(text=f"Aplicar {_session.total} piezas de Revit")
            if conflicts:
                self.layout.label(text=f"Se reemplazarán {conflicts} ediciones locales", icon="ERROR")
            self.layout.label(text="Las demás piezas se conservan.")

    def execute(self, context):
        if not _session:
            return {"CANCELLED"}
        try:
            result = _session.apply()
        except (LinkError, SyncError):
            self.report({"ERROR"}, "Cambió la escena o una pieza. Cancela y vuelve a comparar.")
            return {"CANCELLED"}
        cancel()
        self.report({"INFO"}, f"Nuevos {result['created']} · Actualizados {result['updated']}")
        return {"FINISHED"}


def button(layout, text, action, index=-1, icon="NONE", depress=False):
    op = layout.operator("lumora.revit_decide", text=text, icon=icon, depress=depress)
    op.action, op.index = action, index


def draw(layout, context):
    s = _session
    if not s:
        return
    wm = context.window_manager
    box = layout.box()
    header = box.row(align=True)
    header.label(text="Comparar con Revit", icon="VIEW3D")
    button(header, "", "focus", s.current, "ZOOM_SELECTED")
    box.prop(wm, "lm_revit_overlay", text="Cian · Blender    Naranja · Revit")
    box.prop(wm, "lm_revit_find", text="", icon="VIEWZOOM")
    box.prop(wm, "lm_revit_filter", text="")
    matches = s.filtered(wm)
    bar = box.row(align=True)
    button(bar, "Aceptar filtrados", "accept")
    button(bar, "Conservar", "keep")
    for i in matches[s.page * 6:s.page * 6 + 6]:
        row = s.rows[i]
        line = box.row(align=True)
        toggle = line.row(align=True)
        toggle.enabled = row.editable
        button(toggle, "", "toggle", i, "CHECKBOX_HLT" if row.accept else "CHECKBOX_DEHLT")
        button(line, row.name, "focus", i, "VIEWZOOM", s.current == i)
        line.label(text=LABELS[row.status])
    pages = max(1, (len(matches) + 5) // 6)
    bar = box.row(align=True)
    button(bar, "", "page", max(0, s.page - 1), "TRIA_LEFT")
    bar.label(text=f"{len(matches)} piezas · {s.page + 1}/{pages}")
    button(bar, "", "page", min(pages - 1, s.page + 1), "TRIA_RIGHT")
    current = s.rows[s.current]
    box.separator()
    box.label(text=current.name + " · " + LABELS[current.status], icon="OBJECT_DATA")
    box.label(text=current.detail)
    if s.valid_scene():
        for text in s.details():
            box.label(text=text)
    if current.status == "LOCK":
        box.label(text="Sin base fiable o malla personalizada", icon="LOCKED")
    box.label(text="Sin marcar conserva Blender")
    count = s.total
    bar = box.row(align=True)
    action = bar.row(align=True)
    action.enabled = count > 0 and s.valid_scene()
    action.operator("lumora.revit_apply", text=f"Aplicar {count}", icon="CHECKMARK")
    button(bar, "Cancelar", "cancel")


CLASSES = (LUMORA_OT_revit_decide, LUMORA_OT_revit_apply)


def install(enable):
    wm = bpy.types.WindowManager
    if enable:
        wm.lm_revit_find = StringProperty(name="Buscar pieza, nivel o clase", options={"SKIP_SAVE"})
        wm.lm_revit_overlay = BoolProperty(name="Comparar en 3D", default=True, options={"SKIP_SAVE"})
        wm.lm_revit_filter = EnumProperty(items=[("ALL", "Todos los cambios", "")] +
                                         [(k, v, "") for k, v in LABELS.items()], options={"SKIP_SAVE"})
    else:
        del wm.lm_revit_find, wm.lm_revit_filter, wm.lm_revit_overlay
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre):
        if enable:
            handlers.append(cancel)
        elif cancel in handlers:
            handlers.remove(cancel)
