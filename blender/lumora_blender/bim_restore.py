"""Restore a reviewed subset from a private library into the open Blender scene."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import uuid4

import bpy

from . import bim_ai, bim_compare, bim_draft, bim_preview, bim_preview_3d, bim_restore_parts, model_files
from .bim_diff_worker import Capture, _persistent_id, _properties
from .link import LinkError
from .bim_preview_area import Gesture
from .bim_preview_groups import SelectionGroups
from .scene_edit import _uid


_current = None
_pending = None
_CHANGED = "BLEND_ELEMENTS_CHANGED"
_FAILED = "BLEND_ELEMENTS_FAILED"


class IndexJob:
    def __init__(self, folder):
        self.folder = folder
        self.binary = bpy.app.binary_path

    def run(self):
        root = Path(self.folder.name)
        try:
            subprocess.run(
                [self.binary, "--background", "--factory-startup", "--disable-autoexec",
                 "--threads", "2", "--python-exit-code", "1", "--python",
                 str(Path(__file__).with_name("bim_restore_worker.py")), "--", str(root)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                check=True, timeout=480, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return {"ready": True}
        except (OSError, subprocess.SubprocessError):
            raise LinkError(_FAILED) from None
        finally:
            (root / "source.blend").unlink(missing_ok=True)


def _context():
    if bpy.context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    return (bim_draft._session, bpy.data.filepath, _uid(bpy.context.scene), bim_draft.model_key())


def _matches(rows):
    # Never infer a replacement from a duplicated ID, a different GUID under
    # the same name or an object belonging to a different scene.
    scene = bpy.context.scene
    # Object.users_scene walks the entire file for every object.
    elsewhere = {obj for other in bpy.data.scenes if other != scene for obj in other.objects}
    ids = {obj: _persistent_id(_properties(obj)) for obj in scene.objects}
    counts = Counter(ids.values())
    by_id = {uid: obj for obj, uid in ids.items() if uid}
    source_counts = Counter(row["uid"] for row in rows)
    source_names = Counter(row["name"] for row in rows)
    matches = []
    for row in rows:
        uid = row["uid"]
        named = bpy.data.objects.get(row["name"])
        current = by_id.get(uid) or named
        if row["linked"]:
            issue = "linked"
        elif (source_names[row["name"]] > 1 or (uid and (source_counts[uid] > 1 or counts[uid] > 1))
              or (named and named != current) or (current and uid and ids.get(current) not in (None, uid))):
            issue = "ambiguous"
        elif current and (current.library or current.override_library or current not in ids
                          or current in elsewhere or not getattr(current, "is_editable", True)):
            issue = "linked"
        elif current and current.type != row["type"]:
            issue = "type"
        else:
            issue = None
        matches.append((current, issue))
    hits = Counter(obj for obj, _ in matches if obj)
    return [(obj, "ambiguous" if obj and hits[obj] > 1 else issue) for obj, issue in matches]


def _state(indices, matches):
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    capture = Capture(None)
    scale = bpy.context.scene.unit_settings.scale_length or 1.
    result = []
    for i in indices:
        obj, issue = matches[i]
        if issue:
            raise LinkError(_CHANGED)
        if not obj:
            result.append((i, None))
            continue
        signature = capture.object(obj, graph, scale)
        result.append((i, _uid(obj), _uid(obj.data) if obj.data else None, obj.name, signature,
                       tuple((m.type, m.name) for m in obj.modifiers),
                       tuple((_uid(s.material) if s.material else None, s.link) for s in obj.material_slots)))
    return result


class Session:
    def __init__(self, msg):
        self.context = _context()
        file = msg.get("file")
        if (not bpy.data.filepath or not isinstance(file, dict)
                or msg.get("model") != self.context[-1] or file.get("scene") != bpy.context.scene.name
                or file.get("name") != Path(bpy.data.filepath).name):
            raise LinkError("BLEND_ELEMENTS_MODEL")
        self.file = file
        self.workspace = msg.get("workspace")
        self.token = uuid4().hex
        self.temp = tempfile.TemporaryDirectory(prefix="lumora-elements-")
        self.root = Path(self.temp.name)
        self.rows = self.groups = None
        self.saving_copy = False
        self.staged = False
        self.preview = None
        self.interactive = None
        self.parts = {}
        self.plan = None
        self.candidate = None
        self.exploring = False
        self.receipt = None

    def stage(self, msg):
        if self.staged:
            raise LinkError(_CHANGED)
        raw = model_files.decode(msg.get("base64"))
        if (not raw.startswith(b"BLENDER") or len(raw) != self.file.get("size")
                or hashlib.sha256(raw).hexdigest() != self.file.get("digest")):
            raise LinkError("BLEND_INTEGRITY")
        (self.root / "source.blend").write_bytes(raw)
        (self.root / "scene.txt").write_text(self.file["scene"], encoding="utf-8")
        self.staged = True
        return IndexJob(self.temp)

    def discard_candidate(self):
        if self.candidate:
            shutil.rmtree(self.root / self.candidate[0][0], ignore_errors=True)
            self.candidate = None

    def hide(self):
        self.discard_candidate()
        if self.preview:
            self.preview.close()
            self.preview = None
        return {}

    def catalog(self):
        self.hide()
        if self.receipt:
            raise LinkError(_CHANGED)
        if self.rows is None:
            manifest = json.loads((self.root / "index.json").read_text(encoding="utf-8"))
            self.rows = manifest["rows"]
            self.groups = SelectionGroups(self.workspace, self.context[-1], self.rows)
            self.marker = manifest["marker"]
        self.plan = None
        matches = _matches(self.rows)
        selected = set(bpy.context.selected_objects)
        self.targets = [(_uid(obj), obj.name) if obj else None for obj, _ in matches]
        return {"rows": [
            {"id": i, "name": row["name"], "type": row["type"],
             "materials": row["materials"], "textures": row["textures"], "external": row["external"],
             "parts": bim_restore_parts.available(obj.type) if obj else [],
             "target": obj.name if obj else None, "issue": issue, "selected": obj in selected}
            for i, (row, (obj, issue)) in enumerate(zip(self.rows, matches))]}

    def review(self, msg):
        self.hide()
        self.plan = None
        self.interactive = None
        indices = msg.get("ids")
        if (self.receipt or not self.rows or not isinstance(indices, list) or not indices
                or any(type(i) is not int or not 0 <= i < len(self.rows) for i in indices)
                or len(indices) != len(set(indices))):
            raise LinkError(_CHANGED)
        matches = _matches(self.rows)
        for i in indices:
            obj, issue = matches[i]
            if issue or self.targets[i] != ((_uid(obj), obj.name) if obj else None):
                raise LinkError(_CHANGED)
        self.parts = bim_restore_parts.choices(msg, indices, matches)
        key = uuid4().hex
        self.plan = (key, indices, _state(indices, matches))
        self.scope, self.initial = indices, self.plan[2]
        self.exploring = msg.get("explore") is True
        return {"key": key, "partial": len(self.parts), "replace": sum(bool(matches[i][0]) for i in indices),
                "recover": sum(not matches[i][0] for i in indices)}

    def revise(self, msg):
        # The current viewport remains live while the worker prepares a
        # different proposal. Only promote a complete, revalidated result.
        if not isinstance(self.preview, bim_preview_3d.InteractivePreview):
            raise LinkError(_CHANGED)
        matches = _matches(self.rows)
        if _state(self.scope, matches) != self.initial:
            raise LinkError(_CHANGED)
        if msg["operation"] == "revise":
            indices = msg.get("ids")
            allowed = set(self.scope)
            if (not isinstance(indices, list) or not indices or "parts" not in msg
                    or any(type(i) is not int or i not in allowed for i in indices)
                    or len(set(indices)) != len(indices)):
                raise LinkError(_CHANGED)
            parts = bim_restore_parts.choices(msg, indices, matches)
            self.discard_candidate()
            state = {entry[0]: entry for entry in self.initial}
            plan = (uuid4().hex, indices, [state[i] for i in indices])
            self.candidate = (plan, parts)
            return bim_preview.PreviewJob(self, matches, True, revision=self.candidate)
        if not self.candidate or msg.get("candidate") != self.candidate[0][0]:
            raise LinkError(_CHANGED)
        plan, parts = self.candidate
        key, indices, _ = plan
        folder = self.root / key
        try:
            report = json.loads((folder / "result.json").read_text(encoding="utf-8"))
            if [r["id"] for r in report["details"]] != indices:
                raise LinkError(_CHANGED)
            self.preview.load(folder)
        except (RuntimeError, ValueError, OSError, KeyError, TypeError, MemoryError):
            raise LinkError("BLEND_PREVIEW_FAILED") from None
        previous = self.root / self.plan[0]
        self.plan, self.parts = self.candidate
        self.candidate = None
        self.exploring = False
        shutil.rmtree(previous, ignore_errors=True)
        area = bim_compare._area(self.preview.pointer)
        if area:
            area.tag_redraw()
        replace = sum(bool(matches[i][0]) for i in indices)
        return {"key": key, "partial": len(parts), "replace": replace, "recover": len(indices)-replace}

    def display(self, msg):
        if not self.plan or self.receipt or msg.get("key") != self.plan[0]:
            raise LinkError(_CHANGED)
        if msg["operation"] == "hide":
            return self.hide()
        if msg["operation"] == "discard":
            self.discard_candidate()
            return {}
        key, indices, state = self.plan
        if msg["operation"] in ("inspect", "projectGroup", "packGroup", "packElements"):
            if not self.preview and msg["operation"] == "inspect":
                return {"visible": False, "row": None, "colors": False}
            if not isinstance(self.preview, bim_preview_3d.InteractivePreview):
                raise LinkError(_CHANGED)
            if msg["operation"] == "packElements":
                from .bim_group_elements import package
                if msg.get("version") != self.preview.selection.version:
                    raise LinkError("BLEND_GROUP_STALE")
                if "name" in msg and self.groups.project(
                        dict(msg, action="share"), self.preview.selection)["members"] != msg.get("members"):
                    raise LinkError("BLEND_GROUP_STALE")
                return package(msg)
            if msg["operation"] == "packGroup":
                from .bim_blend import package_group
                if msg.get("version") != self.preview.selection.version:
                    raise LinkError("BLEND_GROUP_STALE")
                # Save the working viewport, not the hidden preview filters.
                area = bim_compare._area(self.preview.pointer)
                if not area:
                    raise LinkError(_CHANGED)
                active = bim_compare.Viewport(area)
                self.saving_copy = True
                try:
                    self.preview.restore_settings()
                    return package_group(msg)
                finally:
                    self.saving_copy = False
                    active.restore_settings()
            if msg["operation"] == "projectGroup":
                return self.preview.inspect(msg)
            return {"visible": True, **self.preview.inspect(msg)}
        if msg["operation"] in ("revise", "promote"):
            return self.revise(msg)
        if msg["operation"] == "navigate":
            # Navigation reads only the immutable staged meshes. Rechecking all
            # live geometry on every slider event would stall the UI thread.
            if not isinstance(self.preview, bim_preview_3d.InteractivePreview):
                raise LinkError(_CHANGED)
            self.preview.show(msg.get("side"), msg.get("opacity", .5), msg.get("action"))
            return {}
        matches = _matches(self.rows)
        if _state(indices, matches) != state:
            self.hide()
            raise LinkError(_CHANGED)
        if msg["operation"] == "preview":
            self.hide()
            if not isinstance(msg.get("interactive", False), bool):
                raise LinkError(_CHANGED)
            self.interactive = msg.get("interactive", False)
            return bim_preview.PreviewJob(self, matches, self.interactive)
        if msg.get("side") not in ("before", "after", "overlay") or self.interactive is None:
            raise LinkError(_CHANGED)
        try:
            if self.interactive:
                if not self.preview:
                    self.preview = bim_preview_3d.InteractivePreview(self.root / key, self.groups)
                self.preview.show(msg["side"], msg.get("opacity", .5))
            else:
                if msg["side"] == "overlay":
                    raise LinkError(_CHANGED)
                if not self.preview:
                    self.preview = bim_preview.Preview(self.root / key)
                self.preview.show(msg["side"])
        except (RuntimeError, OSError, ValueError, TypeError, AttributeError, KeyError):
            self.hide()
            raise LinkError("BLEND_PREVIEW_FAILED") from None
        return {}

    def apply(self, msg):
        global _pending
        if self.exploring or self.candidate:
            raise LinkError(_CHANGED)
        self.hide()
        if not self.plan or msg.get("key") != self.plan[0] or msg.get("confirmed") is not True:
            raise LinkError(_CHANGED)
        if self.receipt:
            return self.receipt
        _, indices, state = self.plan
        matches = _matches(self.rows)
        if _state(indices, matches) != state:
            raise LinkError(_CHANGED)
        bim_compare.reset()
        bim_ai.restore_view()
        _pending = (self, indices, matches)
        self.error = _FAILED
        try:
            # Calls from a timer must opt into undo explicitly, even with
            # bl_options = {"UNDO"}. Otherwise Ctrl+Z skips a previous edit.
            if "FINISHED" not in bpy.ops.lumora.restore_elements("EXEC_DEFAULT", True):
                raise LinkError(self.error)
        finally:
            _pending = None
        self.receipt = {"count": len(indices)}
        bim_ai.reset()
        return self.receipt


def _destination(row):
    scene = bpy.context.scene
    if not row["root"]:
        for name in row["collections"]:
            match = next((c for c in scene.collection.children_recursive
                          if c.name == name and not c.library and not c.override_library), None)
            if match and not any(match in other.collection.children_recursive for other in bpy.data.scenes
                                 if other != scene):
                return match
    return scene.collection


def _append(session, indices):
    rows, marker = session.rows, session.marker
    names = [rows[i]["name"] for i in indices]
    with bpy.data.libraries.load(str(session.root / "objects.blend"), link=False) as (source, dest):
        if not set(names).issubset(source.objects):
            raise LinkError(_FAILED)
        dest.objects = names
    loaded = dict(zip(indices, dest.objects))
    if any(not obj or obj.get(marker) != i or obj.library for i, obj in loaded.items()):
        raise LinkError(_FAILED)
    return loaded


def _dependencies(added, loaded, marker, matches):
    # Append makes independent materials, meshes and images even when the
    # working file has data-blocks with the same name. Do not reuse those IDs.
    extra = []
    for block in added:
        if isinstance(block, (bpy.types.Scene, bpy.types.Text)) or block.library:
            raise LinkError("BLEND_ELEMENTS_DEPENDENCY")
        if isinstance(block, bpy.types.Image) and marker in block:
            block.filepath_raw = block[marker]
            del block[marker]
        if isinstance(block, bpy.types.Object):
            index = block.get(marker)
            if index is None or type(index) is not int or not 0 <= index < len(matches):
                raise LinkError("BLEND_ELEMENTS_DEPENDENCY")
            del block[marker]
            if index not in loaded:
                target, issue = matches[index]
                if not target or issue:
                    raise LinkError("BLEND_ELEMENTS_DEPENDENCY")
                extra.append((block, target))
    # Parents, armatures and modifier targets that were not selected must
    # resolve to current objects rather than to hidden duplicates.
    for block, target in extra:
        block.user_remap(target)
    libraries = [block for block in added if isinstance(block, bpy.types.Library)]
    if libraries:
        bpy.data.batch_remove(ids=libraries)
    if extra:
        bpy.data.batch_remove(ids=[block for block, _ in extra])


def _restore(session, indices, matches):
    before = set(bpy.data.user_map())
    old_active = bpy.context.view_layer.objects.active
    remaps, renamed, children = [], [], []
    replacing = {matches[i][0] for i in indices if matches[i][0]}
    try:
        # Position is recorded in the index, so it does not depend on any
        # historical parent, material, external library or armature.
        needed = [i for i in indices if session.parts.get(i) != {"position"}]
        loaded = _append(session, needed) if needed else {}
        _dependencies(set(bpy.data.user_map()) - before, loaded, session.marker, matches)
        originals = [loaded[i] for i in session.parts if i in loaded]
        bim_restore_parts.mix(loaded, matches, session.parts)
        if originals:
            bpy.data.batch_remove(ids=originals)
            bim_restore_parts.discard_unused(before, loaded)
        partial = {matches[i][0]: loaded[i] for i in session.parts}
        moving = {matches[i][0] for i, fields in session.parts.items() if "position" in fields}
        for old in replacing:
            if old in partial and old not in moving:
                continue
            for child in old.children:
                if child not in replacing or child in partial:
                    if child.parent_type != 'OBJECT' or child.library or child.override_library:
                        raise LinkError("BLEND_ELEMENTS_DEPENDENCY")
                    children.append((child, old.matrix_world.copy(), child.matrix_parent_inverse.copy()))
        names = {i: matches[i][0].name if i in session.parts else session.rows[i]["name"] for i in indices}
        for i, obj in loaded.items():
            old = matches[i][0]
            if old:
                renamed.append((old, old.name))
                old.name = "_lumora_old_" + uuid4().hex
            obj.name = names[i]
            if obj.name != names[i]:
                raise LinkError(_CHANGED)
        for i, obj in loaded.items():
            old = matches[i][0]
            if old:
                remaps.append((old, obj))
                old.user_remap(obj)
            else:
                _destination(session.rows[i]).objects.link(obj)
        bpy.context.view_layer.update()
        bim_restore_parts.positions(loaded, session.parts, session.rows, children, partial)
        if any(obj.name not in bpy.context.scene.objects for obj in loaded.values()):
            raise LinkError(_FAILED)
        for old, obj in remaps:
            if old == old_active and obj.name in bpy.context.view_layer.objects:
                bpy.context.view_layer.objects.active = obj
    except Exception:
        for old, obj in reversed(remaps):
            obj.user_remap(old)
        for child, _, inverse in children:
            child.matrix_parent_inverse = inverse
        created = set(bpy.data.user_map()) - before
        if created:
            bpy.data.batch_remove(ids=list(created))
        for old, name in renamed:
            old.name = name
        bpy.context.view_layer.update()
        if old_active:
            bpy.context.view_layer.objects.active = old_active
        raise
    if replacing:
        bpy.data.batch_remove(ids=list(replacing))
    return loaded


def _interactive_view():
    from . import scene_preview
    return (_current and _current.preview) or scene_preview.active()


class LUMORA_OT_pick_restore_preview(bpy.types.Operator):
    bl_idname = "lumora.pick_restore_preview"
    bl_label = "Seleccionar pieza de la vista previa"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context):
        preview = _interactive_view()
        return bool(isinstance(preview, bim_preview_3d.InteractivePreview) and preview.handler
                    and context.region and context.region.type == 'WINDOW' and context.space_data
                    and context.space_data.as_pointer() == preview.pointer)

    def invoke(self, context, event):
        preview = _interactive_view()
        region = context.region
        self.size = (max(1, region.width), max(1, region.height))
        self.start = (event.mouse_region_x, event.mouse_region_y)
        self.mode = 'subtract' if event.ctrl else 'add' if event.shift else 'replace'
        self.preview = preview
        if preview.selection.tool == 'click':
            self._click()
            context.area.tag_redraw()
            return {"FINISHED"}
        self.gesture = Gesture(preview.selection.tool, self.mode, self.size, self.start)
        preview.drag = self.gesture
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _click(self):
        x, y = self.start
        w, h = self.size
        self.preview.clicks.append((x/w, y/h, 'subtract' if self.mode == 'subtract' else self.mode == 'add'))

    def cancel(self, context):
        if self.preview.drag is self.gesture:
            self.preview.drag = None
        if context.area:
            context.area.tag_redraw()

    def modal(self, context, event):
        region = context.region
        if (event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}
                or self.preview.drag is not self.gesture or not self.poll(context)
                or (region.width, region.height) != self.size):
            self.cancel(context)
            return {"CANCELLED"}
        if event.type == 'MOUSEMOVE' or (event.type == 'LEFTMOUSE' and event.value == 'RELEASE'):
            self.gesture.move((event.mouse_region_x, event.mouse_region_y))
            context.area.tag_redraw()
            if event.type == 'LEFTMOUSE':
                self.preview.drag = None
                # Clicks without a drag still allow individual adjustments.
                if all(abs(x-self.start[0]) < 3 and abs(y-self.start[1]) < 3
                       for x, y in self.gesture.points):
                    self._click()
                else:
                    self.preview.clicks.append(self.gesture)
                return {"FINISHED"}
        return {"RUNNING_MODAL"}


_keymaps = []


def register_pick():
    config = bpy.context.window_manager.keyconfigs.addon
    if config:
        keymap = config.keymaps.new(name="3D View", space_type='VIEW_3D', region_type='WINDOW')
        from .scene_preview import LUMORA_OT_scene_choices
        # Object Mode handles the context menu before the generic 3D View.
        # The operator polls for this exact review area and conflict selection.
        objects = config.keymaps.new(name="Object Mode", space_type='EMPTY', region_type='WINDOW')
        for context_map in (objects, keymap):
            menu = context_map.keymap_items.new(LUMORA_OT_scene_choices.bl_idname, 'RIGHTMOUSE', 'PRESS', head=True)
            _keymaps.append((context_map, menu))
        for extend, subtract in ((False, False), (True, False), (False, True)):
            item = keymap.keymap_items.new(LUMORA_OT_pick_restore_preview.bl_idname,
                                           'LEFTMOUSE', 'PRESS', shift=extend, ctrl=subtract, head=True)
            _keymaps.append((keymap, item))


def unregister_pick():
    for keymap, item in _keymaps:
        keymap.keymap_items.remove(item)
    _keymaps.clear()


class LUMORA_OT_hide_restore_preview(bpy.types.Operator):
    bl_idname = "lumora.hide_restore_preview"
    bl_label = "Ocultar vista previa"
    bl_description = "Cierra la superposición de la versión anterior sin restaurar elementos"

    @classmethod
    def poll(cls, context):
        return bool(_current and _current.preview)

    def execute(self, context):
        if _current:
            _current.hide()
        return {"FINISHED"}


class LUMORA_OT_restore_elements(bpy.types.Operator):
    bl_idname = "lumora.restore_elements"
    bl_label = "Restaurar elementos de LumoraCloud"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        if not _pending:
            return {"CANCELLED"}
        try:
            _restore(*_pending)
        except LinkError as error:
            _pending[0].error = error.code
            return {"CANCELLED"}
        except Exception:
            import traceback
            traceback.print_exc()
            return {"CANCELLED"}
        return {"FINISHED"}


@bpy.app.handlers.persistent
def reset(*_):
    global _current
    if _current and _current.saving_copy:
        # The synchronous save-as-copy also invokes save_pre. Keep the live plan.
        return
    if _current:
        _current.hide()
    _current = None


def handle(msg):
    global _current
    try:
        op = msg.get("operation")
        if op == "begin":
            session = Session(msg)
            reset()
            _current = session
            return {"token": _current.token, "supportsParts": True, "interactivePreview": True,
                    "previewEditing": True, "batchPreview": True, "areaPreview": True,
                    "cloudGroups": bool(session.workspace), "projectGroups": bool(session.workspace),
                    "packGroup": True, "packElements": True, "editableElements": True}
        if not _current or _current.token != msg.get("token"):
            if op == "close":
                return {}
            raise LinkError(_CHANGED)
        if op == "close":
            reset()
            return {}
        if _context() != _current.context:
            raise LinkError(_CHANGED)
        if op == "stage":
            return _current.stage(msg)
        if op == "catalog":
            return _current.catalog()
        if op == "syncGroups":
            groups = _current.groups
            if groups is None:
                raise LinkError(_CHANGED)
            previous = groups.groups
            result = groups.sync(msg)
            preview = _current.preview
            if previous is not groups.groups and isinstance(preview, bim_preview_3d.InteractivePreview):
                # Refresh only the group list. Leave the active selection, camera and masks intact.
                preview.selection._changed()
            return result
        if op == "review":
            return _current.review(msg)
        if op in ("preview", "show", "hide", "navigate", "inspect", "projectGroup", "packGroup", "packElements", "revise", "promote", "discard"):
            return _current.display(msg)
        if op == "apply":
            return _current.apply(msg)
        raise LinkError("UNKNOWN_ACTION")
    except (RuntimeError, ValueError, OSError, ReferenceError, MemoryError, AttributeError, TypeError):
        raise LinkError(_FAILED) from None
