"""Restore only missing data files on the verified copy opened by Lumora."""
import base64
from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from uuid import uuid4

import bpy

from . import bim_draft, bim_resources, model_files
from .link import LinkError

# Never auto-load executable text, scripts, shaders or other .blend projects.
_IMAGES = set("png jpg jpeg jp2 j2c tif tiff bmp tga exr hdr webp dds psd cin dpx rgb rgba sgi iris".split())
_SUPPORTED = _IMAGES | set("otf ttf woff wav mp3 flac ogg aif aiff m4a opus mp4 mov avi mkv webm m4v "
                           "mpeg mpg mxf abc vdb bphys ies".split())


def _safe(name):
    return (isinstance(name, str) and 1 <= len(name) <= 255 and name.strip() == name
            and not re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name) and not name.startswith(".")
            and not re.match(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])\s*\.", name, re.I)
            and Path(name).suffix[1:].lower() in _SUPPORTED)


def _name(path):
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _key(path):
    return unicodedata.normalize("NFC", _name(path)).casefold()


def _missing():
    paths = bim_resources.external_paths()
    # Include packed files in the collision check. Some Blender versions
    # also search for their original paths during find_missing_files.
    packed = {os.path.normpath(p) for p in bpy.utils.blend_paths(absolute=True, packed=True) if p}
    counts = Counter(_key(path) for path in paths | packed)
    return {_name(path): path for path in paths
            if counts[_key(path)] == 1 and not os.access(path, os.R_OK) and _safe(_name(path))}


def _groups():
    # Each set uses one shared path or directory in Blender.
    for image in bpy.data.images:
        if image.source == "TILED":
            yield {_name(path) for path in bim_resources.tile_paths(image)}
    for scene in bpy.data.scenes:
        editor = scene.sequence_editor
        if not editor:
            continue
        strips = editor.strips_all if hasattr(editor, "strips_all") else editor.sequences_all
        for strip in strips:
            if strip.type == "IMAGE":
                yield {element.filename for element in strip.elements}


def _check_image(path, thumbnail=None):
    try:
        image = bpy.data.images.load(str(path), check_existing=False)
        try:
            width, height = image.size
            if not width or not height:
                raise LinkError("INVALID_FILE")
            if thumbnail:
                # Blender can decode HDR, EXR and other formats missing in a WebView.
                ratio = min(1, 384 / max(width, height))
                if ratio < 1:
                    image.scale(max(1, round(width * ratio)), max(1, round(height * ratio)))
                image.filepath_raw = str(thumbnail)
                image.file_format = "PNG"
                image.save()
                return {"width": width, "height": height,
                        "png": base64.b64encode(thumbnail.read_bytes()).decode("ascii")}
        finally:
            bpy.data.images.remove(image)
    except RuntimeError:
        raise LinkError("INVALID_FILE") from None


class Recovery:
    def __init__(self):
        self.token = uuid4().hex
        self.identity = self._identity()
        self.transfer = None
        self.temp = None

    @staticmethod
    def _identity():
        return bim_draft._session, bpy.data.filepath, bpy.context.scene.name

    def cancel(self):
        self.transfer = None
        if self.temp:
            self.temp.cleanup()
            self.temp = None

    def handle(self, message):
        if self.token != message.get("token") or self.identity != self._identity():
            raise LinkError("BIM_DRAFT_CHANGED")
        operation = message.get("operation")
        if operation == "locate":
            self.cancel()
            self.missing = _missing()
            self.transfer = uuid4().hex
            self.staged = set()
            return {"transfer": self.transfer, "names": sorted(self.missing)}
        if not self.transfer or self.transfer != message.get("transfer"):
            raise LinkError("BIM_DRAFT_CHANGED")
        if operation in ("preview", "stage"):
            return self._receive(message, operation == "preview")
        try:
            if operation == "relink":
                return self._apply()
            if operation == "cancelRelink":
                return {}
            raise LinkError("UNKNOWN_ACTION")
        finally:
            self.cancel()

    def _receive(self, message, preview):
        name = message.get("name")
        if not _safe(name) or name not in self.missing or name in self.staged:
            raise LinkError("INVALID_FILE")
        raw = model_files.decode(message.get("base64"))
        if len(raw) != message.get("size") or hashlib.sha256(raw).hexdigest() != message.get("digest"):
            raise LinkError("BLEND_INTEGRITY")
        if preview:
            extension = Path(name).suffix.lower()
            if extension[1:] not in _IMAGES:
                raise LinkError("INVALID_FILE")
            # The preview cannot be found by find_missing_files or committed as a link.
            with tempfile.TemporaryDirectory(prefix="lumora-preview-") as folder:
                original = Path(folder) / ("original" + extension)
                original.write_bytes(raw)
                return _check_image(original, Path(folder) / "preview.png")
        if self.temp is None:
            self.temp = tempfile.TemporaryDirectory(prefix=".lumora-", dir=Path(self.identity[1]).parent)
        path = Path(self.temp.name) / name
        with path.open("xb") as out:
            out.write(raw)
        try:
            if path.suffix[1:].lower() in _IMAGES:
                _check_image(path)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        self.staged.add(name)
        return {"staged": True}

    def _apply(self):
        if self.missing != _missing():
            raise LinkError("BIM_DRAFT_CHANGED")
        submitted = self.staged.copy()
        if self.temp and self.staged:
            folder = Path(self.temp.name)
            # Never redirect a sequence or tiled image to an incomplete set.
            for names in _groups():
                if not names.issubset(self.staged):
                    for name in names & self.staged:
                        (folder / name).unlink()
                        self.staged.remove(name)
            if self.staged:
                # Keep this folder beside the downloaded file for Ctrl+S. Only
                # validated resources go here, never browser-supplied paths.
                target = folder.with_name("Lumora-" + self.transfer)
                folder.rename(target)
                bpy.ops.file.find_missing_files(directory=str(target) + os.sep, find_all=False)
        remaining = bim_resources.external_paths()
        linked = {name for name in self.staged if self.missing[name] not in remaining}
        return {"linked": len(linked), "unresolved": sorted(submitted - linked),
                "resources": bim_resources.report()}
