"""Executed only by a clean background Blender. No user-provided scripts."""
import json
import os
from pathlib import Path
import sys
import types
import time


def render(root, meta=None, folder=None, wait=None, progress=None):
    folder = folder or root
    import bpy
    import _cycles
    # Resolve sibling modules in both an installed extension and a source tree
    # without registering the UI, timers or Link in the background process.
    package = types.ModuleType("_lumora_capture")
    package.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules[package.__name__] = package
    from _lumora_capture import interior, interior_plan as plan

    msg = meta or json.loads((root / "scene.json").read_text(encoding="utf8"))
    settings = plan.render_settings(msg, ["CYCLES"])
    settings.update(width=512, height=512, samples=min(512, settings["samples"]))
    msg["settings"] = {"panorama": True}

    if "blend" in msg:
        bpy.ops.wm.open_mainfile(filepath=msg["blend"], load_ui=False, use_scripts=False)
        scene = bpy.data.scenes[msg["scene"]]
        bpy.context.window.scene = scene
        scene.frame_set(msg["frame"])
        # Preserve native materials, lighting and color management. Disable
        # sequence/compositor outputs and camera cuts in the worker only.
        scene.render.use_compositing = False
        scene.render.use_sequencer = False
        scene.render.use_border = False
        scene.render.use_multiview = False
        scene.render.use_stamp = False
        scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
        scene.render.use_file_extension = True
        scene.timeline_markers.clear()
        scene.render.engine = "CYCLES"
        scene.render.resolution_x = scene.render.resolution_y = 512
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = False
        scene.cycles.samples = settings["samples"]
        # Never bind to a pre-existing animated or linked camera.
        import uuid
        interior.CAMERA = "Lumora360-" + uuid.uuid4().hex
    else:
        # The browser exports self-contained GLB. Never resolve external file URIs.
        with (root / "scene.glb").open("rb") as f:
            header = f.read(20)
            length = int.from_bytes(header[12:16], "little")
            if header[16:20] != b"JSON" or not 0 < length <= 128 * 1024 * 1024:
                raise ValueError("Invalid GLB manifest")
            doc = json.loads(f.read(length))
            for key in ("buffers", "images"):
                if any("uri" in item for item in doc.get(key, [])):
                    raise ValueError("External resources are not allowed")
            del doc

        bpy.ops.wm.read_factory_settings(use_empty=True)
        if "FINISHED" not in bpy.ops.import_scene.gltf(filepath=str(root / "scene.glb")):
            raise ValueError("Invalid scene")
        interior._world(msg)
        interior._lamps(msg)
        interior._setup_render(settings)
    interior._camera(msg, settings)
    scene = bpy.context.scene
    scene.cycles.device = "CPU"
    # Some distribution builds ship Cycles without OpenImageDenoise.
    scene.cycles.use_denoising = settings["denoise"] and bool(getattr(_cycles, "with_openimagedenoise", False))
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = False
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 96
    scene.render.filepath = str(folder / "pending.jpg")
    cam = scene.camera.data
    if not hasattr(cam, "longitude_min"):
        cam = cam.cycles
    for i in range(msg.get("first", 0), 512):
        marker = root / "pause"
        if wait:
            wait()
        while not wait:
            try:
                heartbeat = marker.stat().st_mtime
            except FileNotFoundError:
                break
            if time.time() - heartbeat > 300:
                raise RuntimeError("Expired panorama session")
            time.sleep(0.2)
        cam.longitude_min, cam.longitude_max, cam.latitude_min, cam.latitude_max = plan.panorama_patch(i)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Tile failed")
        # Readers only see fully closed JPEGs.
        os.replace(scene.render.filepath, folder / f"{i}.jpg")
        if progress:
            progress(i + 1)


if __name__ == "__main__":
    render(Path(sys.argv[sys.argv.index("--") + 1]))
