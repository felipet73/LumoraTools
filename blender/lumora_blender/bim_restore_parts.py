"""Mix selected channels on private Blender data-blocks. Used for preview and commit."""
import bpy
import numpy as np
from mathutils import Vector

from .link import LinkError

PARTS = ("geometry", "position", "properties", "materials", "textures")
_BAD = "BLEND_ELEMENTS_CHANGED"
_SLOTS = "BLEND_PARTS_SLOTS"
_UV = "BLEND_PARTS_UV"


def available(kind):
    if kind == "MESH":
        return PARTS
    if kind in {"CURVE", "SURFACE", "FONT", "META"}:
        return PARTS
    return ("position", "properties")


def choices(message, indices, matches):
    # Old clients send ids only. A new client must explicitly say 'whole'
    # for a full replacement (including the name, hierarchy and animation).
    if "parts" not in message:
        return {}
    parts = message["parts"]
    if not isinstance(parts, dict) or set(parts) != {str(i) for i in indices}:
        raise LinkError(_BAD)
    result = {}
    for i in indices:
        values = parts[str(i)]
        obj = matches[i][0]
        if values == "whole":
            continue
        if (not obj or not isinstance(values, list) or not values
                or not all(isinstance(v, str) and v in available(obj.type) for v in values)
                or len(values) != len(set(values))):
            raise LinkError(_BAD)
        result[i] = frozenset(values)
    return result


def _copy_props(source, output):
    if not source or not output:
        return
    for name in list(output.keys()):
        if name not in source:
            del output[name]
    for name, value in source.items():
        output[name] = value
        try:
            output.id_properties_ui(name).update_from(source.id_properties_ui(name))
        except TypeError:
            pass  # Groups and arrays of groups have no editable UI metadata.


def _same_faces(a, b):
    if len(a.polygons) != len(b.polygons) or len(a.loops) != len(b.loops):
        return False
    for blocks, attr in (("loops", "vertex_index"), ("polygons", "loop_start")):
        left = np.empty(len(getattr(a, blocks)), np.int32)
        right = np.empty_like(left)
        getattr(a, blocks).foreach_get(attr, left)
        getattr(b, blocks).foreach_get(attr, right)
        if not np.array_equal(left, right):
            return False
    return True


def _copy_uv(source, output):
    if source.uv_layers and not _same_faces(source, output):
        raise LinkError(_UV)
    while output.uv_layers:
        output.uv_layers.remove(output.uv_layers[-1])
    for layer in source.uv_layers:
        target = output.uv_layers.new(name=layer.name, do_init=False)
        if not target:
            raise LinkError(_UV)
        values = np.empty(len(layer.data) * 2, np.float32)
        layer.data.foreach_get("uv", values)
        target.data.foreach_set("uv", values)
        target.active_render = layer.active_render
    if source.uv_layers:
        output.uv_layers.active_index = source.uv_layers.active_index


def _image_nodes(mat, clone=False):
    """Index image sockets by group path. Never edit shared nested groups."""
    nodes = {}
    copies = {}

    def visit(tree, path):
        for node in tree.nodes:
            key = path + (node.name,)
            if hasattr(node, "image"):
                nodes[key] = node
            if node.type == 'GROUP' and node.node_tree:
                if clone:
                    original = node.node_tree
                    if original not in copies:
                        copies[original] = original.copy()
                    node.node_tree = copies[original]
                visit(node.node_tree, key)

    if mat and mat.use_nodes and mat.node_tree:
        visit(mat.node_tree, ())
    return nodes


def _combine(base, images):
    incoming = _image_nodes(images)
    existing = _image_nodes(base)
    if not incoming and not existing:
        return base
    if not base or incoming.keys() != existing.keys():
        # Never silently drop a local texture or overwrite a shader to add a
        # texture slot. The user can opt into restoring both channels.
        raise LinkError(_SLOTS)
    result = base.copy()
    nodes = _image_nodes(result, clone=True)
    for key, node in nodes.items():
        other = incoming[key]
        if node.type != other.type:
            raise LinkError(_SLOTS)
        node.image = other.image
        for attr in ("projection", "projection_blend", "extension", "interpolation"):
            if hasattr(other, attr):
                setattr(node, attr, getattr(other, attr))
    return result


def _appearance(obj, current, source, parts):
    geometry = source if "geometry" in parts else current
    surface = source if "materials" in parts else current
    images = source if "textures" in parts else current
    if geometry.type == "MESH" and geometry != images:
        _copy_uv(images.data, obj.data)
    slots = list(surface.material_slots)
    refs = list(images.material_slots)
    if surface != images and any(_image_nodes(s.material) for s in refs[len(slots):]):
        raise LinkError(_SLOTS)
    materials = []
    for index, slot in enumerate(slots):
        mat = slot.material
        if surface != images:
            mat = _combine(mat, refs[index].material if index < len(refs) else None)
        materials.append(mat)
    if geometry.type == "MESH":
        indices = np.zeros(len(obj.data.polygons), np.int32)
        if len(slots) > 1:
            if geometry != surface and not _same_faces(surface.data, geometry.data):
                raise LinkError(_SLOTS)
            surface.data.polygons.foreach_get("material_index", indices)
    elif geometry != surface and len(slots) > 1:
        raise LinkError(_SLOTS)
    # Rebuild slots only on the private data copy. clear() resets polygon
    # indices, so reapply them after the slots and object overrides exist.
    obj.data.materials.clear()
    for i, mat in enumerate(materials):
        obj.data.materials.append(mat)
        obj.material_slots[i].link = slots[i].link
        obj.material_slots[i].material = mat
    if geometry.type == "MESH":
        obj.data.polygons.foreach_set("material_index", indices)
        obj.data.update()


def mix(loaded, matches, parts):
    """Prepare replacements without mutating either the source or a live object."""
    for i, selected in parts.items():
        current = matches[i][0]
        historical = loaded.get(i)
        obj = current.copy()
        if selected & {"geometry", "materials", "textures"}:
            data = historical.data if "geometry" in selected else current.data
            obj.data = data.copy()
            _appearance(obj, current, historical, selected)
        if "properties" in selected:
            _copy_props(historical, obj)
            if obj.data and (historical.data.keys() or current.data.keys()):
                if obj.data == current.data:
                    obj.data = current.data.copy()
                _copy_props(historical.data, obj.data)
        elif "geometry" in selected:
            _copy_props(current.data, obj.data)
        if historical:
            historical.user_remap(obj)
        loaded[i] = obj


def discard_unused(before, loaded):
    """Only remove scratch IDs created by this import, never user's orphans."""
    users = bpy.data.user_map()
    discard = set(users) - before - set(loaded.values())
    # A texture may still be used through a nested group of a retained shader.
    while True:
        retained = {block for block in discard if users[block] - discard}
        if not retained:
            break
        discard -= retained
    if discard:
        bpy.data.batch_remove(ids=list(discard))


def positions(loaded, parts, rows, children, partial):
    moves = {loaded[i]: Vector(rows[i]["position"]) for i, fields in parts.items()
             if "position" in fields}
    keep = {partial.get(child, child): (world, inverse) for child, world, inverse in children}

    def depth(obj):
        level = 0
        while obj.parent:
            level += 1
            if level > len(bpy.data.objects):
                raise LinkError("BLEND_PARTS_POSITION")
            obj = obj.parent
        return level

    # Resolve each hierarchy level together. Updates per object would repeatedly
    # evaluate the entire dependency graph when moving a large selection.
    levels = {}
    for obj in moves.keys() | keep.keys():
        levels.setdefault(depth(obj), []).append(obj)
    for level in sorted(levels):
        for obj in levels[level]:
            if obj in moves:
                offset = moves[obj] - obj.matrix_world.translation
                if obj.parent:
                    if obj.parent_type != 'OBJECT':
                        raise LinkError("BLEND_PARTS_POSITION")
                    parent = obj.parent.matrix_world @ obj.matrix_parent_inverse
                    offset = parent.to_3x3().inverted() @ offset
                obj.location += offset
            else:
                world, inverse = keep[obj]
                if world != obj.parent.matrix_world:
                    obj.matrix_parent_inverse = obj.parent.matrix_world.inverted() @ world @ inverse
        bpy.context.view_layer.update()
    if any((destination - obj.matrix_world.translation).length > 1e-4 for obj, destination in moves.items()):
        raise LinkError("BLEND_PARTS_POSITION")
