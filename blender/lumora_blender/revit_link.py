"""Explicit, local model transfers. Only data is accepted on the Blender main thread."""

import math
from uuid import uuid4

import bpy
from mathutils import Vector

from . import bim
from .link import LinkError

FORMAT = "lumora-mesh/1"
IDENTITY = "_lumora_revit_id"
MAX_ELEMENTS = 5000
MAX_VERTICES = 300000
MAX_FACES = 500000


def _check(ok):
    if not ok:
        raise LinkError("REVIT_INVALID")


def _validate(message):
    _check(message.get("format") == FORMAT and message.get("units") == "m")
    items = message.get("elements")
    _check(isinstance(items, list) and items)
    ids = set()
    nv = nf = 0
    for item in items:
        _check(isinstance(item, dict))
        for k in ("id", "name", "category", "level"):
            value = item.get(k)
            _check(isinstance(value, str) and 0 < len(value) <= 256 and "\0" not in value)
        _check(item["id"] not in ids)
        ids.add(item["id"])
        vertices, faces = item.get("vertices"), item.get("faces")
        _check(isinstance(vertices, list) and isinstance(faces, list) and faces)
        nv += len(vertices)
        nf += len(faces)
        if nv > MAX_VERTICES or nf > MAX_FACES or len(items) > MAX_ELEMENTS:
            raise LinkError("REVIT_LIMIT")
        for p in vertices:
            _check(
                isinstance(p, list)
                and len(p) == 3
                and all(type(x) in (float, int) and -100000 <= x <= 100000 for x in p)
            )
        for face in faces:
            _check(
                isinstance(face, list)
                and len(face) == 3
                and all(type(i) is int and 0 <= i < len(vertices) for i in face)
                and len(set(face)) == 3
            )
        color = item.get("color")
        _check(
            isinstance(color, list)
            and len(color) == 3
            and all(type(x) is int and 0 <= x <= 255 for x in color)
        )
        props = item.get("properties")
        _check(
            isinstance(props, dict)
            and len(props) <= 64
            and all(
                0 < len(k.encode()) <= 63
                and not k.startswith("_")
                and "\0" not in k
                and isinstance(v, str)
                and len(v) <= 512
                and "\0" not in v
                for k, v in props.items()
            )
        )
    return items


def receive(message):
    items = _validate(message)
    ctx = bpy.context
    if ctx.mode != "OBJECT":
        raise LinkError("REVIT_OBJECT_MODE")
    scale = ctx.scene.unit_settings.scale_length or 1
    collection = bpy.data.collections.new("Revit · Lumora")
    meshes, materials = [], {}
    try:
        for it in items:
            mesh = bpy.data.meshes.new(it["name"])
            meshes.append(mesh)
            origin = Vector(it["vertices"][0])
            mesh.from_pydata([(Vector(v) - origin) / scale for v in it["vertices"]], [], it["faces"])
            if mesh.validate() or not mesh.polygons:
                raise LinkError("REVIT_INVALID")
            mesh.update()
            obj = bpy.data.objects.new(it["name"], mesh)
            collection.objects.link(obj)
            obj.location = origin / scale
            color = tuple(it["color"])
            if color not in materials:
                mat = materials[color] = bpy.data.materials.new("Revit · #%02X%02X%02X" % color)
                mat.diffuse_color = (*((x / 255) ** 2.2 for x in color), 1)
            mesh.materials.append(materials[color])
            for k, v in it["properties"].items():
                obj[k] = v
            obj[IDENTITY] = it["id"]
            obj["ifc_class"], obj["ifc_storey"] = it["category"], it["level"]
        ctx.scene.collection.children.link(collection)
    except Exception:
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)
        for mesh in meshes:
            bpy.data.meshes.remove(mesh)
        for mat in materials.values():
            bpy.data.materials.remove(mat)
        raise
    ctx.view_layer.update()
    for obj in ctx.selected_objects:
        obj.select_set(False)
    for obj in collection.objects:
        obj.select_set(True)
    ctx.view_layer.objects.active = collection.objects[0]
    return {"count": len(items), "collection": collection.name}


def send(message):
    ctx = bpy.context
    if ctx.mode != "OBJECT":
        raise LinkError("REVIT_OBJECT_MODE")
    _check(type(message.get("selected")) is bool)
    candidates = ctx.selected_objects if message["selected"] else ctx.visible_objects
    scale = ctx.scene.unit_settings.scale_length or 1
    graph = ctx.evaluated_depsgraph_get()
    elements = []
    # Blender duplicates copy custom properties. Keep the identity on the
    # original and give each copy its own key even on a selection-only pull.
    owners = {}
    for existing in ctx.scene.objects:
        if isinstance(existing.get(IDENTITY), str):
            owners.setdefault(existing[IDENTITY], existing)
    nv = nf = 0
    for obj in candidates:
        if obj.type not in {"MESH", "CURVE", "FONT", "SURFACE"}:
            continue
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            if not mesh.loop_triangles:
                continue
            nv += len(mesh.vertices)
            nf += len(mesh.loop_triangles)
            if nv > MAX_VERTICES or nf > MAX_FACES or len(elements) >= MAX_ELEMENTS:
                raise LinkError("REVIT_LIMIT")
            mw = evaluated.matrix_world
            vertices = [[round(x * scale, 7) for x in mw @ v.co] for v in mesh.vertices]
            flip = mw.to_3x3().determinant() < 0
            faces = [list(t.vertices)[:: -1 if flip else 1] for t in mesh.loop_triangles]
        finally:
            evaluated.to_mesh_clear()
        identity = obj.get(IDENTITY)
        if not identity or owners.get(identity) != obj:
            identity = "blend-" + uuid4().hex
            if not obj.library:
                obj[IDENTITY] = identity
        category, level = bim.metadata(obj)
        mat = obj.active_material
        color = (
            [round(255 * min(1, max(0, x)) ** (1 / 2.2)) for x in mat.diffuse_color[:3]] if mat else [185] * 3
        )
        props = {
            k: str(v)[:512]
            for k, v in bim.properties(obj).items()
            if 0 < len(k.encode()) <= 63
            and not k.startswith("_")
            and (not isinstance(v, float) or math.isfinite(v))
        }
        elements.append(
            dict(
                id=identity,
                name=obj.name,
                category=category,
                level=level,
                vertices=vertices,
                faces=faces,
                color=color,
                properties=dict(list(props.items())[:64]),
            )
        )
    if not elements:
        raise LinkError("REVIT_EMPTY")
    result = dict(format=FORMAT, units="m", elements=elements)
    _validate(result)
    return result
