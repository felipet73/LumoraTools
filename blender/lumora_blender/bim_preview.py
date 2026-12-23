"""Studio previews on a copy of the live scene, drawn in the current 3D viewport."""
import json
from pathlib import Path
import subprocess

import bpy

from . import bim_ai, bim_compare
from .link import LinkError


class PreviewJob:
    def __init__(self, session, matches, interactive=False, *, revision=None):
        self.binary = bpy.app.binary_path
        self.temp = session.temp
        plan, parts = revision or (session.plan, session.parts)
        key, indices, _ = plan
        self.revision_key = key if revision else None
        self.folder = session.root / key
        self.folder.mkdir(exist_ok=True)
        scene = bpy.context.scene
        request = {"interactive": interactive, "scene": scene.name, "indices": indices, "base": str(Path(bpy.data.filepath).parent),
                   "parts": {i: sorted(mask) for i, mask in parts.items()},
                   "targets": [matches[i][0].name if matches[i][0] else None for i in indices]}
        (self.folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
        # Includes unsaved Blender edits without calling save or changing the
        # current path, the dirty flag, the undo stack or the user's scene.
        bpy.data.libraries.write(str(self.folder / "current.blend"), {scene}, path_remap="ABSOLUTE")

    def run(self):
        try:
            with (self.folder / "render.log").open("wb") as log:
                subprocess.run(
                    [self.binary, "--background", "--factory-startup", "--disable-autoexec",
                     "--threads", "2", "--python-exit-code", "1", "--python",
                     str(Path(__file__).with_name("bim_preview_worker.py")), "--", str(self.folder)],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    check=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            result = json.loads((self.folder / "result.json").read_text(encoding="utf-8"))
            if "error" in result:
                raise LinkError(result["error"])
            if self.revision_key:
                result["candidate"] = self.revision_key
            return result
        except (OSError, ValueError, subprocess.SubprocessError):
            raise LinkError("BLEND_PREVIEW_FAILED") from None
        finally:
            (self.folder / "current.blend").unlink(missing_ok=True)


class Preview:
    def __init__(self, folder):
        import gpu
        import numpy as np

        area = bim_ai._viewport()[1]
        self.pointer = area.spaces.active.as_pointer()
        self.images = {}
        for name in ("before", "after"):
            pixels = np.fromfile(folder / (name + ".rgba"), dtype=np.float32)
            if pixels.size != 640 * 440 * 4:
                raise LinkError("BLEND_PREVIEW_FAILED")
            data = gpu.types.Buffer("FLOAT", pixels.size, pixels)
            self.images[name] = gpu.types.GPUTexture((640,440), format="RGBA32F", data=data)
        self.side = "after"
        self.handler = bpy.types.SpaceView3D.draw_handler_add(self.draw, (), "WINDOW", "POST_PIXEL")

    def show(self, side):
        area = bim_compare._area(self.pointer)
        if not area:
            raise LinkError("BIM_NO_VIEWPORT")
        self.side = side
        area.tag_redraw()

    def draw(self):
        import blf
        from gpu_extras.presets import draw_texture_2d

        if bpy.context.space_data.as_pointer() != self.pointer:
            return
        region = bpy.context.region
        scale = min((region.width-90)/640, (region.height-114)/440, 1.4)
        if scale <= 0:
            return
        w, h = int(640 * scale), int(440 * scale)
        x, y = (region.width-w)//2, (region.height-h)//2
        draw_texture_2d(self.images[self.side], (x,y), w, h)
        if bpy.app.version < (4,0,0):
            blf.size(0, 14, 72)
        else:
            blf.size(0, 14)
        blf.color(0, 1, 1, 1, 1)
        caption = "LUMORA    /    " + ("Antes" if self.side == "before" else "Después · Vista previa")
        blf.position(0, x + (w-blf.dimensions(0, caption)[0])/2, y+h-26, 0)
        blf.draw(0, caption)

    def close(self):
        bpy.types.SpaceView3D.draw_handler_remove(self.handler, "WINDOW")
        self.images.clear()
        area = bim_compare._area(self.pointer)
        if area:
            area.tag_redraw()
