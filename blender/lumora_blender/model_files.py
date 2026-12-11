"""Models the panel sends to Blender (no bpy: tested outside Blender)."""

from __future__ import annotations

import base64
import binascii
import os
import re

try:
    from .link import LinkError
except ImportError:  # loaded on its own by the tests
    from lumora_link import LinkError

#: 200 MB, the Lumora Files limit for models.
MAX_BYTES = 200 * 1024 * 1024
#: The link accepts the base64 of a 200 MB model plus the JSON around it.
LINK_BODY = MAX_BYTES * 4 // 3 + 1024 * 1024
#: Formats Blender imports: IFC with Bonsai, the rest with Blender's own importers.
IMPORTABLE = (".ifc", ".glb", ".gltf", ".fbx", ".obj")


def checked_name(name: object) -> str:
    """File name without folders or reserved characters; raises FORMAT_UNSUPPORTED."""
    if not isinstance(name, str) or not name.strip():
        raise LinkError("INVALID_FILE")
    file = name.replace("\\", "/").rsplit("/", 1)[-1]
    file = re.sub(r'[<>:"|?*\x00-\x1f]', "_", file).strip().rstrip(". ")
    if not file or file.startswith("."):
        file = "modelo" + file
    root, ext = os.path.splitext(file)
    if ext.lower() not in IMPORTABLE:
        raise LinkError("FORMAT_UNSUPPORTED")
    return root[: 120 - len(ext)] + ext


def decode(data: object) -> bytes:
    """Base64 of the model, refusing empty, malformed or oversized content."""
    if not isinstance(data, str) or not data:
        raise LinkError("INVALID_FILE")
    if len(data) // 4 * 3 > MAX_BYTES + 3:
        raise LinkError("FILE_TOO_LARGE")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise LinkError("INVALID_FILE") from None
    if not raw:
        raise LinkError("INVALID_FILE")
    if len(raw) > MAX_BYTES:
        raise LinkError("FILE_TOO_LARGE")
    return raw


def store(folder: str, name: object, data: object) -> str:
    """Writes the model in ``folder`` (replacing an older copy) and returns its path."""
    file = checked_name(name)
    raw = decode(data)
    os.makedirs(folder, exist_ok=True)
    path = os.path.realpath(os.path.join(folder, file))
    if os.path.dirname(path) != os.path.realpath(folder):
        raise LinkError("INVALID_FILE")
    temp = path + ".part"
    with open(temp, "wb") as fh:
        fh.write(raw)
    os.replace(temp, path)
    return path
