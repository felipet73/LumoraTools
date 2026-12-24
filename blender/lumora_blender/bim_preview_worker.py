"""Render the actual before/after objects in a separate, disposable Blender process."""
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import bpy
from mathutils import Vector
import numpy as np

package = Path(__file__).resolve().parent
sys.path.insert(0, str(package.parent))
restore = importlib.import_module(package.name + ".bim_restore")
diff = importlib.import_module(package.name + ".bim_diff_worker")

WIDTH, HEIGHT = 640, 440


def open_copy(folder, name):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    empty = bpy.context.scene
    empty.name = "_preview_empty"
    with bpy.data.libraries.load(str(folder / "current.blend"), link=False) as (_, dest):
        dest.scenes = [name]
    scene = dest.scenes[0]
    if not scene:
        raise ValueError("Scene unavailable")
    bpy.context.window.scene = scene
    bpy.data.scenes.remove(empty)
    bpy.context.view_layer.update()
    return scene


def bounds(objects):
    graph = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in objects:
        if obj:
            evaluated = obj.evaluated_get(graph)
            points.extend(evaluated.matrix_world @ Vector(point) for point in evaluated.bound_box)
    return points


def studio(folder, side, objects, points):
    # Keep the same framing, illumination and color management for both images.
    scene = bpy.context.scene
    scene.camera = None
    scene.use_nodes = False
    scene.render.use_sequencer = False
    scene.render.use_border = False
    scene.render.use_multiview = False
    scene.render.use_persistent_data = False
    scene.render.use_simplify = True
    scene.render.simplify_subdivision_render = 2
    scene.render.film_transparent = False
    scene.render.engine = "CYCLES"
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 20
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 3
    scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.world = bpy.data.worlds.new("Lumora")
    scene.world.color = (.052, .070, .096)
    for obj in scene.objects:
        obj.hide_render = obj not in objects or obj.type == 'LIGHT'
    for collection in scene.collection.children_recursive:
        if not collection.library:
            collection.hide_render = False
    low = Vector(tuple(map(min, zip(*points))))
    high = Vector(tuple(map(max, zip(*points))))
    center = (low + high) * .5
    size = max((high-low).length, .1)
    def place(block, offset):
        obj = bpy.data.objects.new(block.name, block)
        scene.collection.objects.link(obj)
        obj.location = center + Vector(offset) * size
        obj.rotation_euler = (center - obj.location).to_track_quat('-Z','Y').to_euler()
        return obj
    camera = bpy.data.cameras.new("Lumora")
    camera.type = 'ORTHO'
    camera.ortho_scale = size * 1.40
    camera.clip_start, camera.clip_end = .001, max(size*10,100)
    scene.camera = place(camera, (1.2, -1.8, 1.1))
    for power, offset in [(2.25, (1, -1, 1.8)), (1.1, (-1, -.5, .8)), (.8, (.4, 1, 1))]:
        light = bpy.data.lights.new("Studio", "SUN")
        light.energy = power
        light.angle = .19
        place(light, offset)
    path = folder / (side + ".png")
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path))
    image.colorspace_settings.name = 'sRGB'
    pixels = np.empty(WIDTH*HEIGHT*4, np.float32)
    image.pixels.foreach_get(pixels)
    pixels.tofile(folder / (side + ".rgba"))


def _components(objects):
    graph = bpy.context.evaluated_depsgraph_get()
    capture = diff.Capture(None)
    return [capture.object(obj, graph, 1., components=True) if obj else None for obj in objects]


def run(folder):
    job = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    manifest = json.loads((folder.parent / "index.json").read_text(encoding="utf-8"))
    session = SimpleNamespace(root=folder.parent, rows=manifest["rows"], marker=manifest["marker"],
                              parts={int(k): set(v) for k, v in job["parts"].items()})
    open_copy(folder, job["scene"])
    matches = restore._matches(session.rows)
    indices = job["indices"]
    old = [matches[i][0] for i in indices]
    if any(matches[i][1] for i in indices) or [o.name if o else None for o in old] != job["targets"]:
        raise restore.LinkError("BLEND_ELEMENTS_CHANGED")
    interactive = job.get("interactive", False)
    if interactive:
        writer = importlib.import_module(package.name + ".bim_preview_mesh").MeshWriter
        count = writer(folder, "before").save(old, indices)
        original = _components(old)
    else:
        points = bounds(old)
    before = [diff._properties(o) if o else {} for o in old]
    locations = [[round(v, 4) for v in o.matrix_world.translation] if o else None for o in old]
    loaded = restore._restore(session, indices, matches)
    details = []
    for i, props, location in zip(indices, before, locations):
        fields = {"id":i}
        if i not in session.parts or "properties" in session.parts[i]:
            def custom(values):
                return {k: v for k, v in values.items() if not k.startswith("Blender.")}
            diff._fields(fields, custom(props), custom(diff._properties(loaded[i])))
        if i not in session.parts or "position" in session.parts[i]:
            fields["fromPosition"] = location
            fields["position"] = [round(v,4) for v in loaded[i].matrix_world.translation]
        details.append(fields)
    # Historical // links will resolve against the destination document
    # when applied. Use that directory in the isolated preview as well.
    for image in bpy.data.images:
        if not image.library and not image.packed_files and image.filepath.startswith("//"):
            image.filepath = bpy.path.abspath(image.filepath, start=job["base"])
    result = set(loaded.values())
    if interactive:
        new = [loaded[i] for i in indices]
        count += writer(folder, "after").save(new, indices)
        for fields, previous, current in zip(details, original, _components(new)):
            changes = [k for k in current if previous and previous[k] != current[k]]
            fields["changes"] = changes
            fields["status"] = "recovered" if previous is None else ("modified" if changes else "unchanged")
        return {"details": details, "proxies": count}
    points += bounds(result)
    studio(folder, "after", result, points)
    scene = open_copy(folder, job["scene"])
    studio(folder, "before", {scene.objects[name] for name in job["targets"] if name}, points)
    return {"details":details}


if __name__ == "__main__":
    folder = Path(sys.argv[-1])
    try:
        report = run(folder)
    except restore.LinkError as exc:
        report = {"error":exc.code}
    (folder / "result.json").write_text(json.dumps(report), encoding="utf-8")
