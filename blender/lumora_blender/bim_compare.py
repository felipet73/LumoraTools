"""Private version comparison with a temporary, non-editing 3D viewport overlay."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

import bpy
from mathutils import Vector

from . import bim_ai, bim_draft, model_files
from .link import LinkError


_COLORS = {"added": (.035, .90, .32), "removed": (1., .07, .085),
           "modified": (1., .55, .035), "unchanged": (.35, .43, .54)}
_current = None


class _Job:
    """Keep ownership of the temporary directory until the worker is done."""
    def __init__(self, folder):
        self.folder = folder
        self.binary = bpy.app.binary_path

    def run(self):
        root = Path(self.folder.name)
        try:
            subprocess.run(
                [self.binary, "--background", "--factory-startup", "--disable-autoexec",
                 "--threads", "2", "--python-exit-code", "1", "--python",
                 str(Path(__file__).with_name("bim_diff_worker.py")), "--", str(root)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                check=True, timeout=480, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return {"ready": True}
        except (OSError, subprocess.SubprocessError):
            raise LinkError("BLEND_COMPARE_FAILED") from None
        finally:
            for filename in ("base.blend", "target.blend"):
                (root / filename).unlink(missing_ok=True)


def _area(pointer):
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D' and area.spaces.active.as_pointer() == pointer:
                return area


class Viewport:
    """Keep native orbit/zoom controls while temporarily hiding the working scene."""
    def __init__(self, area):
        space = area.spaces.active
        self.pointer = space.as_pointer()
        self.screen = area.id_data
        self.handler = None
        self.settings = {p.identifier: getattr(space, p.identifier) for p in space.bl_rna.properties
                         if p.identifier.startswith("show_object_viewport_") and not p.is_readonly}
        self.settings.update({key: getattr(space, key) for key in
                              ("clip_start", "clip_end", "lens", "show_gizmo", "lock_camera", "lock_cursor")})
        self.overlays = space.overlay.show_overlays
        self.mode = space.shading.type
        rv = space.region_3d
        self.lock_rotation = rv.lock_rotation
        self.view = (rv.view_perspective, rv.view_location.copy(), rv.view_rotation.copy(), rv.view_distance)

    def frame(self, area, low, high, phase):
        space = area.spaces.active
        region = next(r for r in area.regions if r.type == 'WINDOW')
        aspect = max(region.width, region.height) / max(1, min(region.width, region.height))
        distance = max(.15, math.dist(low, high) * max(1.65, .9 * aspect))
        if not self.handler:
            self.handler = bpy.types.SpaceView3D.draw_handler_add(self.draw, (), "WINDOW", phase)
            for key in self.settings:
                if key.startswith("show_object_viewport_"):
                    setattr(space, key, False)
            space.shading.type = 'SOLID'
            space.lens = 50.
            space.show_gizmo = space.overlay.show_overlays = False
            space.lock_camera = space.lock_cursor = False
            space.region_3d.lock_rotation = False
            space.region_3d.view_perspective = 'PERSP'
            space.region_3d.view_rotation = Vector((-1, 1, -.8)).to_track_quat('-Z', 'Y')
        space.clip_start = max(.001, distance / 10000)
        space.clip_end = max(100., distance * 30)
        space.region_3d.view_location = Vector((low + high) / 2)
        space.region_3d.view_distance = distance
        area.tag_redraw()

    def close(self):
        if self.handler:
            bpy.types.SpaceView3D.draw_handler_remove(self.handler, "WINDOW")
            self.handler = None
        self.restore_settings()

    def restore_settings(self):
        # A workspace switch can make the original screen inactive. Restore
        # that space even if another editor now occupies the area.
        try:
            target = next(((area, space) for area in self.screen.areas for space in area.spaces
                           if space.as_pointer() == self.pointer), None)
        except ReferenceError:
            return
        if target:
            area, space = target
            for key, value in self.settings.items():
                setattr(space, key, value)
            space.overlay.show_overlays = self.overlays
            space.shading.type = self.mode
            rv = space.region_3d
            rv.lock_rotation = self.lock_rotation
            rv.view_perspective, rv.view_location, rv.view_rotation, rv.view_distance = self.view
            area.tag_redraw()


class _Overlay(Viewport):
    def __init__(self, area):
        super().__init__(area)
        self.batch = self.shader = None

    def draw(self):
        if not self.batch or bpy.context.space_data.as_pointer() != self.pointer:
            return
        import gpu
        test, mask = gpu.state.depth_test_get(), gpu.state.depth_mask_get()
        try:
            gpu.state.depth_test_set("LESS_EQUAL")
            gpu.state.depth_mask_set(True)
            self.batch.draw(self.shader)
        finally:
            gpu.state.depth_mask_set(mask)
            gpu.state.depth_test_set(test)

    def show(self, root, rows):
        import gpu
        import numpy as np
        from gpu_extras.batch import batch_for_shader

        area = _area(self.pointer)
        if not area:
            raise LinkError("BIM_NO_VIEWPORT")
        if not rows:
            raise LinkError("BIM_NOT_VISIBLE")
        # Only the selected viewport is changed. No objects, materials, helpers
        # or comparison geometry are ever inserted into the working .blend.
        data = np.memmap(root / "triangles.bin", dtype=np.float32, mode="r").reshape(-1, 4)
        count = sum(r["draw"]["count"] for r in rows)
        pos = np.empty((count, 3), np.float32)
        colors = np.ones((count, 4), np.float32)
        offset = 0
        for row in rows:
            draw = row["draw"]
            start, n = draw["start"], draw["count"]
            block = data[start:start+n]
            pos[offset:offset+n] = block[:, :3]
            colors[offset:offset+n, :3] = block[:, 3:] * _COLORS[row["status"]]
            offset += n
        low, high = pos.min(axis=0), pos.max(axis=0)
        if not self.shader:
            shader = "SMOOTH_COLOR" if bpy.app.version >= (4, 0, 0) else "3D_SMOOTH_COLOR"
            self.shader = gpu.shader.from_builtin(shader)
        self.batch = batch_for_shader(self.shader, "TRIS", {"pos": pos, "color": colors})
        self.frame(area, low, high, "POST_VIEW")

    def close(self):
        super().close()
        self.batch = self.shader = None


class _Comparison:
    def __init__(self, message):
        if bpy.context.mode != "OBJECT":
            raise LinkError("AI_OBJECT_MODE")
        self.token = uuid4().hex
        self.files = [message.get("base"), message.get("target")]
        for file in self.files:
            if (not isinstance(file, dict) or not isinstance(file.get("scene"), str)
                    or not isinstance(file.get("name"), str) or not file["name"].lower().endswith(".blend")
                    or not file["scene"] or not 0 < len(file["scene"]) <= 255
                    or bim_draft._digest([file["name"],file["scene"]]) != message.get("model")):
                raise LinkError("BIM_DRAFT_CHANGED")
        self.temp = tempfile.TemporaryDirectory(prefix="lumora-compare-")
        self.root = Path(self.temp.name)
        (self.root / "scene.txt").write_text(self.files[0]["scene"], encoding="utf-8")
        self.index = 0
        self.rows = None
        self.overlay = None

    def stage(self, message):
        if self.index >= 2 or message.get("side") != ("from", "to")[self.index]:
            raise LinkError("BIM_DRAFT_CHANGED")
        data = model_files.decode(message.get("base64"))
        file = self.files[self.index]
        if (not data.startswith(b"BLENDER") or len(data) != file.get("size")
                or hashlib.sha256(data).hexdigest() != file.get("digest")):
            raise LinkError("BLEND_INTEGRITY")
        (self.root / ("base.blend", "target.blend")[self.index]).write_bytes(data)
        self.index += 1
        if self.index == 2:
            return _Job(self.temp)
        return {"ready": False}

    def preview(self):
        if self.rows is not None or self.index != 2:
            raise LinkError("BIM_DRAFT_CHANGED")
        report = json.loads((self.root / "result.json").read_text(encoding="utf-8"))
        self.rows = report["rows"]
        changed = [{"id": i, **{k: v for k, v in row.items() if k != "draw"}}
                   for i, row in enumerate(self.rows) if row["status"] != "unchanged"]
        return {"rows": changed, "unchanged": len(self.rows)-len(changed), "external": report["external"],
                "proxies": sum(row["draw"]["proxy"] for row in self.rows)}

    def show(self, message):
        if self.rows is None or bpy.context.mode != 'OBJECT':
            raise LinkError("BIM_DRAFT_CHANGED")
        row_id = message.get("row")
        group = message.get("group", "changes")
        if row_id is not None:
            if type(row_id) is not int or not 0 <= row_id < len(self.rows):
                raise LinkError("BIM_DRAFT_CHANGED")
            rows = [self.rows[row_id]]
        elif group == "all":
            rows = self.rows
        elif group == "changes":
            rows = [r for r in self.rows if r["status"] != "unchanged"]
        elif group in _COLORS:
            rows = [r for r in self.rows if r["status"] == group]
        else:
            raise LinkError("INVALID_FILE")
        if self.overlay is None:
            _, area, _ = bim_ai._viewport()
            self.overlay = _Overlay(area)
        self.overlay.show(self.root, rows)
        return {"visible":len(rows)}


@bpy.app.handlers.persistent
def reset(*_):
    global _current
    session, _current = _current, None
    if session and session.overlay:
        session.overlay.close()


class LUMORA_OT_close_comparison(bpy.types.Operator):
    bl_idname = "lumora.close_comparison"
    bl_label = "Cerrar comparación"
    bl_description = "Volver a la vista original del archivo en uso"

    def execute(self, context):
        reset()
        return {"FINISHED"}


def active():
    return _current is not None and _current.overlay is not None


def handle(message):
    global _current
    operation = message.get("operation")
    try:
        if operation == "begin":
            session = _Comparison(message)
            reset()
            _current = session
            return {"token": session.token}
        if not _current or _current.token != message.get("token"):
            if operation == "close":
                return {}
            raise LinkError("BIM_DRAFT_CHANGED")
        if operation == "stage":
            return _current.stage(message)
        if operation == "preview":
            return _current.preview()
        if operation == "show":
            return _current.show(message)
        if operation == "close":
            reset()
            return {}
        raise LinkError("UNKNOWN_ACTION")
    except (RuntimeError, ValueError, OSError, ReferenceError, MemoryError, AttributeError, TypeError):
        reset()
        raise LinkError("BLEND_COMPARE_FAILED") from None
