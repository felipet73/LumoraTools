"""Interiorismo in Blender: scene from Lumora (glTF + sun + sky + lamps + camera), renders and scripts."""

import base64
import contextlib
import io
import math
import os
import tempfile
import time
from typing import Any, Callable, Dict, Optional

import bpy

from . import interior_plan as plan
from . import model_files
from .link import LinkError

COLLECTION = "Lumora"
CAMERA = "Lumora Cámara"
SUN = "Lumora Sol"
LAMPS = "Lumora Luces"

# Set by the add-on from its preferences (scripts are off by default).
allow_scripts: Callable[[], bool] = lambda: False


def _collection(name: str, parent: Optional[bpy.types.Collection] = None) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(col)
    return col


def _clear(col: bpy.types.Collection) -> None:
    for obj in list(col.all_objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _import_glb(data: str, name: str) -> int:
    """Replaces the Lumora collection with the model; returns the object count."""
    raw = model_files.decode(data)
    col = _collection(COLLECTION)
    _clear(col)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, (name or "interiorismo") + ".glb")
        with open(path, "wb") as fh:
            fh.write(raw)
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
    added = [o for o in bpy.data.objects if o not in before]
    for obj in added:
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)
    if not added:
        raise LinkError("NO_ELEMENTS")
    return len(added)


def _object(name: str, data: Any, col: bpy.types.Collection) -> bpy.types.Object:
    obj = bpy.data.objects.get(name)
    if obj is None:
        obj = bpy.data.objects.new(name, data)
        col.objects.link(obj)
    return obj


def _camera(message: Dict[str, Any], settings: Dict[str, Any]) -> None:
    cam = message.get("camera") if isinstance(message.get("camera"), dict) else None
    if not cam:
        return
    data = bpy.data.cameras.get(CAMERA) or bpy.data.cameras.new(CAMERA)
    obj = _object(CAMERA, data, bpy.context.scene.collection)
    pos = plan.to_blender(cam.get("position"))
    target = plan.to_blender(cam.get("target"))
    obj.location = pos
    if settings.get("panorama"):
        # 360°: level camera (the panorama's center looks toward the target) with an
        # equirectangular lens; the viewer handles pitch.
        obj.rotation_euler = plan.look_rotation(pos, (target[0], target[1], pos[2]))
        data.type = "PANO"
        if hasattr(data, "panorama_type"):  # Blender 4.0+
            data.panorama_type = "EQUIRECTANGULAR"
        else:
            data.cycles.panorama_type = "EQUIRECTANGULAR"
        data.clip_start = 0.05
        data.clip_end = 5000
        bpy.context.scene.camera = obj
        return
    data.type = "PERSP"
    obj.rotation_euler = plan.look_rotation(pos, target)
    # three.js fov is vertical.
    data.sensor_fit = "VERTICAL"
    data.angle = math.radians(max(10.0, min(120.0, float(cam.get("fov") or 50))))
    data.clip_start = 0.05
    data.clip_end = 5000
    bpy.context.scene.camera = obj


def _world(message: Dict[str, Any]) -> None:
    light = message.get("light") if isinstance(message.get("light"), dict) else {}
    sky = message.get("sky") if isinstance(message.get("sky"), dict) else {}
    sun = light.get("sun") if isinstance(light.get("sun"), dict) else {}
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("Lumora Mundo")
    scene.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    links.new(bg.outputs["Background"], out.inputs["Surface"])
    env = float(light.get("environment") or 1.0)
    background = light.get("background")
    if light.get("sky") and sun.get("direction"):
        tex = nodes.new("ShaderNodeTexSky")
        elevation, rotation = plan.sky_angles(sun["direction"])
        try:
            tex.sky_type = "NISHITA"
            tex.sun_disc = False  # the sun lamp gives the disc and the shadows
            tex.sun_elevation = elevation
            tex.sun_rotation = rotation
            tex.air_density = 1.0
            tex.dust_density = max(0.0, min(10.0, (float(sky.get("turbidity") or 2.5) - 1.5) * 0.8))
        except (AttributeError, TypeError):  # very old or very new Blender: Hosek-Wilkie
            tex.sky_type = "HOSEK_WILKIE"
        links.new(tex.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.35 * env if elevation > 0 else 0.02 + 0.05 * env
    else:
        bg.inputs["Color"].default_value = (*plan.hex_color(background, (0.45, 0.45, 0.48)), 1.0)
        bg.inputs["Strength"].default_value = env

    col = _collection(LAMPS)
    data = bpy.data.lights.get(SUN) or bpy.data.lights.new(SUN, "SUN")
    obj = _object(SUN, data, col)
    intensity = float(sun.get("intensity") or 0.0)
    data.energy = intensity * 1.4
    data.color = plan.hex_color(sun.get("color"))
    data.angle = math.radians(1.5)
    if sun.get("direction"):
        d = plan.to_blender(sun["direction"])
        obj.location = (d[0] * 50, d[1] * 50, d[2] * 50)
        obj.rotation_euler = plan.look_rotation(obj.location, (0.0, 0.0, 0.0))
    obj.hide_render = intensity <= 0


def _lamps(message: Dict[str, Any]) -> int:
    light = message.get("light") if isinstance(message.get("light"), dict) else {}
    col = _collection(LAMPS)
    for obj in list(col.objects):
        if obj.name != SUN:
            bpy.data.objects.remove(obj, do_unlink=True)
    count = 0
    for i, lamp in enumerate((light.get("lamps") or [])[:64]):
        if not isinstance(lamp, dict):
            continue
        kind = {"SPOT": "SPOT", "AREA": "AREA"}.get(lamp.get("kind"), "POINT")
        power = plan.lamp_power(kind, lamp.get("intensity"))
        if power <= 0:
            continue
        data = bpy.data.lights.new(f"Lumora luz {i + 1}", kind)
        data.energy = power
        data.color = plan.hex_color(lamp.get("color"), (1.0, 0.8, 0.6))
        data.shadow_soft_size = 0.08
        if kind == "AREA":
            data.size = 0.6
        if kind == "SPOT":
            data.spot_size = math.radians(70)
            data.spot_blend = 0.6
        obj = bpy.data.objects.new(data.name, data)
        col.objects.link(obj)
        pos = plan.to_blender(lamp.get("position"))
        obj.location = pos
        if kind != "POINT":
            obj.rotation_euler = plan.look_rotation(pos, plan.to_blender(lamp.get("target") or lamp.get("position")))
        count += 1
    return count


def _engines():
    return [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]


def _setup_render(settings: Dict[str, Any]) -> None:
    scene = bpy.context.scene
    r = scene.render
    r.engine = settings["engine"]
    r.resolution_x = settings["width"]
    r.resolution_y = settings["height"]
    r.resolution_percentage = 100
    r.film_transparent = False
    vs = scene.view_settings
    for transform in ("AgX", "Filmic"):
        try:
            vs.view_transform = transform
            break
        except TypeError:
            continue
    vs.exposure = settings["exposure_stops"]
    if settings["engine"] == "CYCLES":
        c = scene.cycles
        c.samples = settings["samples"]
        c.use_denoising = settings["denoise"]
        c.use_adaptive_sampling = True
        try:  # GPU when the user configured one in Preferences › System
            prefs = bpy.context.preferences.addons["cycles"].preferences
            if prefs.compute_device_type != "NONE":
                c.device = "GPU"
        except (KeyError, AttributeError):
            pass
    else:
        eevee = scene.eevee
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = min(settings["samples"], 512)
        for flag in ("use_raytracing", "use_gtao", "use_soft_shadows", "use_ssr"):
            if hasattr(eevee, flag):
                setattr(eevee, flag, True)


def _build(message: Dict[str, Any]) -> Dict[str, Any]:
    settings = plan.render_settings(message, _engines())
    objects = _import_glb(message.get("glb"), str(message.get("name") or "interiorismo")[:80])
    _world(message)
    lamps = _lamps(message)
    _camera(message, settings)
    _setup_render(settings)
    return {"settings": settings, "objects": objects, "lamps": lamps}


def scene(message: Dict[str, Any]) -> Dict[str, str]:
    """Builds the scene without rendering, so the user keeps working in Blender."""
    built = _build(message)
    return {
        "message": f"Escena lista en Blender: {built['objects']} objetos, {built['lamps']} luces y la cámara de Lumora.",
    }


def render(message: Dict[str, Any]) -> Dict[str, Any]:
    started = time.time()
    built = _build(message)
    s = built["settings"]
    with tempfile.TemporaryDirectory() as tmp:
        pano = bool(s.get("panorama"))
        path = os.path.join(tmp, "render.jpg" if pano else "render.png")
        bpy.context.scene.render.image_settings.file_format = "JPEG" if pano else "PNG"
        if pano:
            bpy.context.scene.render.image_settings.quality = 92
        bpy.context.scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        if not os.path.exists(path):
            raise LinkError("RENDER_FAILED")
        with open(path, "rb") as fh:
            data = fh.read()
    name = str(message.get("name") or "interiorismo")[:80]
    pano = bool(s.get("panorama"))
    return {
        "name": f"{name} · Blender {'360°' if pano else s['engine'].split('_')[-1].title()}.{'jpg' if pano else 'png'}",
        "mime": "image/jpeg" if pano else "image/png",
        "base64": base64.b64encode(data).decode("ascii"),
        "width": s["width"],
        "height": s["height"],
        "seconds": round(time.time() - started, 1),
    }


def run_script(message: Dict[str, Any]) -> Dict[str, str]:
    """Runs a reviewed script from Lumora's AI when the user allowed scripts in the preferences."""
    if not allow_scripts():
        raise LinkError("SCRIPTS_DISABLED")
    script = message.get("script")
    if plan.script_issues(script):
        raise LinkError("SCRIPT_BLOCKED")
    import bmesh  # noqa: F401  (available to scripts)
    import mathutils
    import random

    env = {"__name__": "__lumora__", "bpy": bpy, "mathutils": mathutils, "math": math, "random": random, "bmesh": bmesh}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(script, "<lumora-ia>", "exec"), env)  # noqa: S102 - checked above and enabled by the user
    title = str(message.get("title") or "Script")[:120]
    return {"message": f"«{title}» ejecutado en Blender.", "output": out.getvalue()[-4000:]}


HANDLERS = {
    "interiorScene": scene,
    "interiorRender": render,
    "runScript": run_script,
}
