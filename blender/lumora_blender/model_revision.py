"""Workspace-independent model editing. No project credentials in the .blend."""
import hashlib
from pathlib import Path
import tempfile
from uuid import uuid4

import bpy

from . import bim_blend, bim_compare, bim_draft, bim_restore, model_files, scene
from .link import LinkError

_active = None


def run(message):
    global _active
    if message.get("confirmed") is not True or bim_compare.active() or bim_restore._current is not None:
        raise LinkError("BIM_DRAFT_CHANGED")
    if message.get("operation") == "saveModel":
        if not _active or (message.get("token"), bim_draft._session, bpy.context.scene) != _active[:3]:
            raise LinkError("BIM_DRAFT_CHANGED")
        if bpy.context.mode != "OBJECT":
            raise LinkError("BLEND_DIRTY")
        name, fmt = _active[3:]
        if fmt == "blend":
            return bim_blend._save_copy(False, False, False, unsaved_name=name)
        return scene.export({"format": fmt})
    if message.get("operation") != "openModel" or message.get("current") != bim_blend._check_open():
        raise LinkError("BLEND_DIRTY")
    name = message.get("name")
    if not isinstance(name, str):
        raise LinkError("INVALID_FILE")
    fmt = Path(name).suffix.lower().lstrip(".")
    if fmt == "blend":
        bim_blend._open(message, standalone=True)
    elif fmt in ("glb", "ifc"):
        raw = model_files.decode(message.get("base64"))
        if len(raw) != message.get("size") or hashlib.sha256(raw).hexdigest() != message.get("digest"):
            raise LinkError("BLEND_INTEGRITY")
        if fmt == "ifc":
            if not hasattr(bpy.ops, "bim") or not hasattr(bpy.ops.bim, "load_project"):
                raise LinkError("IFC_UNAVAILABLE")
            if b"ISO-10303-21" not in raw[:1024]:
                raise LinkError("INVALID_FILE")
        elif raw[:4] != b"glTF" or int.from_bytes(raw[8:12], "little") != len(raw):
            raise LinkError("INVALID_FILE")
        if scene._bonsai_file()[1] is not None:
            raise LinkError("IFC_PROJECT_OPEN")
        root = Path(scene._models_folder())
        root.mkdir(exist_ok=True, parents=True)
        # Never replace an unrelated cloud file with the same title.
        path = Path(tempfile.mkdtemp(prefix="edit-", dir=root)) / model_files.checked_name(name)
        path.write_bytes(raw)
        # Do not append into the previous model: a later export must not include it.
        if "FINISHED" not in bpy.ops.wm.read_homefile(use_empty=True, load_ui=False):
            raise LinkError("BLEND_OPEN_FAILED")
        if fmt == "ifc":
            scene._bonsai_load(str(path))
            if scene._bonsai_file()[1] is None:
                raise LinkError("IFC_UNAVAILABLE")
        elif "FINISHED" not in bpy.ops.import_scene.gltf(filepath=str(path)):
            raise LinkError("BLEND_OPEN_FAILED")
        name = path.name
    else:
        raise LinkError("FORMAT_UNSUPPORTED")
    token = uuid4().hex
    _active = (token, bim_draft._session, bpy.context.scene, name, fmt)
    return {"token": token, "name": name}
