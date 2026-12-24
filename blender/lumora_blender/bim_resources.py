"""Audit Blender resources. Also runs as a standalone, isolated Blender script."""
import json
import os
from pathlib import Path
import re
import sys

import bpy


def _group(paths):
    # Keep local directories out of the review metadata. Limit long reports.
    names = []
    for path in sorted(paths)[:10]:
        name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        name = re.sub(r"[:\x00-\x1f\x7f]", "_", name).strip()
        names.append(name[:100] or "?")
    return {"count": len(paths), "names": names}


def edited_images():
    # Unsaved pixel edits are not necessarily included in a .blend save.
    return _group({image.name for image in bpy.data.images
                   if image.is_dirty and image.type not in {"RENDER_RESULT", "COMPOSITING"}})


def tile_paths(image):
    path = os.path.normpath(bpy.path.abspath(image.filepath, library=image.library))
    if "<UDIM>" not in path and "<UVTILE>" not in path:
        return
    packed = {p.tile_number for p in image.packed_files if hasattr(p, "tile_number")}
    for tile in image.tiles:
        if tile.number not in packed:
            v, u = divmod(tile.number - 1001, 10)
            yield path.replace("<UDIM>", str(tile.number)).replace("<UVTILE>", f"u{u+1}_v{v+1}")


def external_paths():
    paths = {os.path.normpath(path) for path in bpy.utils.blend_paths(absolute=True, packed=False)
             if path and path != "<builtin>"}
    # Blender returns a placeholder, rather than the individual UDIM files.
    for image in bpy.data.images:
        if image.source != "TILED":
            continue
        path = os.path.normpath(bpy.path.abspath(image.filepath, library=image.library))
        # A single packed tile can hide the entire image from blend_paths.
        if "<UDIM>" in path or "<UVTILE>" in path:
            paths.discard(path)
            paths.update(tile_paths(image))
    return paths


def report(requested=False):
    missing, external = set(), set()
    for path in external_paths():
        if os.access(path, os.R_OK):
            external.add(path)
        else:
            missing.add(path)
    packed = sum(len(image.packed_files) for image in bpy.data.images)
    for items in (bpy.data.libraries, bpy.data.fonts, bpy.data.sounds, bpy.data.volumes):
        packed += sum(bool(getattr(item, "packed_file", None)) for item in items)
    return {"requested": requested, "packed": packed, "missing": _group(missing),
            "external": _group(external), "edited": edited_images()}


def _pack(source, target, manifest):
    result = bpy.ops.wm.open_mainfile(filepath=source, load_ui=True, use_scripts=False)
    if "FINISHED" not in result:
        raise RuntimeError("Open failed")
    for operation in (bpy.ops.file.pack_all, bpy.ops.file.pack_libraries):
        try:
            operation()
        except RuntimeError:
            # Missing files raise even when other resources packed successfully.
            # Audit what remains rather than parsing localized log messages.
            if not external_paths():
                raise
    result = bpy.ops.wm.save_as_mainfile(filepath=target, copy=True, compress=False,
                                        check_existing=False, relative_remap=False)
    if "FINISHED" not in result:
        raise RuntimeError("Save failed")
    Path(manifest).write_text(json.dumps(report(True)), encoding="utf-8")


if __name__ == "__main__":
    _pack(*sys.argv[-3:])
