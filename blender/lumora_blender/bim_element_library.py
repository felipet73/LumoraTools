"""Scene-free library for static or editable group pieces. Also runs in a factory Blender."""
import json
from pathlib import Path
import sys

import bpy

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    import bim_editable
else:
    from . import bim_editable

KEY = "_lumora_group_member"
NAME = "_lumora_group_name"


def dependencies(objects, *, packed, editable=False):
    """Refuse indirect objects (even hidden ones), scripts and external libraries."""
    graph = {}
    for block, users in bpy.data.user_map().items():
        for user in users:
            graph.setdefault(user, []).append(block)
    pending = list(objects)
    allowed = set(objects) | {obj.data for obj in objects}
    safe = (bpy.types.Material, bpy.types.Image, bpy.types.ShaderNodeTree)
    if editable:
        safe += (bpy.types.Key, bpy.types.Action)
    seen = set()
    while pending:
        item = pending.pop()
        if item in seen:
            continue
        seen.add(item)
        if item not in allowed and not isinstance(item, safe):
            raise ValueError("Unexpected dependency")
        if item.library or item.override_library or item.is_evaluated:
            raise ValueError("Linked dependency")
        if editable:
            bim_editable.validate_animation(item)
        elif getattr(item, "animation_data", None):
            raise ValueError("Animated dependency")
        tree = item.node_tree if isinstance(item, bpy.types.Material) else item
        if isinstance(tree, bpy.types.NodeTree):
            if tree.animation_data or any(n.type in {"SCRIPT", "TEX_IES"} for n in tree.nodes):
                raise ValueError("External shader")
        if isinstance(item, bpy.types.Image):
            if item.source not in {"FILE", "GENERATED", "TILED"}:
                raise ValueError("Unsupported texture")
            if packed and (not item.packed_files or
                           (item.source == "TILED" and len(item.packed_files) != len(item.tiles))):
                raise ValueError("Unpacked texture")
        pending.extend(graph.get(item, ()))
    return seen


def append(path, count=None, *, editable=False, records=None):
    # Never open a document or run scene handlers.
    before = set(bpy.data.user_map())
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        if (not src.objects or (count is not None and not count <= len(src.objects) <= count * (2 if editable else 1))
                or src.scenes or src.texts or src.collections or (not editable and (src.actions or src.armatures))):
            raise ValueError("Not a group library")
        dst.objects = list(src.objects)
    pieces = dst.objects
    if records is not None:
        bim_editable.prepare(pieces, records, KEY, NAME)
    if any(not o or not isinstance(o.get(KEY), str) or not isinstance(o.get(NAME), str)
           or not o[NAME] or o.instance_type != "NONE" for o in pieces):
        raise ValueError("Missing group markers")
    selected = [o for o in pieces if o[KEY]]
    if editable:
        if not selected or bim_editable.closure(selected) != set(pieces):
            raise ValueError("Unrelated object")
    elif any(o.type != "MESH" or o.parent or o.constraints or o.modifiers or not o[KEY] for o in pieces):
        raise ValueError("Unexpected object")
    dependencies_used = dependencies(pieces, packed=count is not None, editable=editable)
    added = set(bpy.data.user_map()) - before
    # Blender creates an empty Library ID for the append source.
    origin = {b for b in added if isinstance(b, bpy.types.Library)
              and Path(bpy.path.abspath(b.filepath)) == Path(path)}
    if dependencies_used != added - origin:
        raise ValueError("Unexpected data")
    if origin:
        bpy.data.batch_remove(ids=list(origin))
    return pieces, [b for b in dependencies_used if isinstance(b, bpy.types.Image)]


def pack(source, target, report):
    # Packing and path changes happen only on disposable copies in this process.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    meta = Path(source).with_name("members.json")
    records = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else None
    pieces, images = append(source, editable=records is not None, records=records)
    for image in images:
        if not image.packed_files:
            image.pack()
        # Shorter strings can leave a suffix of the workstation path in Blender's
        # fixed-size path buffers. Overwrite the buffers before assigning a basename.
        name = bpy.path.basename(image.filepath) or "image.png"
        image.filepath_raw = "_" * 1023
        image.filepath_raw = "//" + name
        for part in image.packed_files:
            name = bpy.path.basename(part.filepath) or "image.png"
            part.filepath = "_" * 1023
            part.filepath = "//" + name
    blocks = dependencies(pieces, packed=True, editable=records is not None)
    bpy.data.libraries.write(target, blocks, path_remap="NONE", compress=False)
    empty = {"count": 0, "names": []}
    Path(report).write_text(json.dumps({"requested": True, "packed": sum(len(i.packed_files) for i in images),
                                        "external": empty, "missing": empty, "edited": empty}), encoding="utf-8")


if __name__ == "__main__":
    pack(*sys.argv[-3:])
