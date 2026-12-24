"""Local working copies of Autodesk Docs projects. APS stays in LumoraNet."""
import base64
import importlib
import json
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import tempfile
from uuid import uuid4

import bpy

from . import model_files, scene
from .link import LinkError


def _root():
    return Path(scene._models_folder(), "Docs").resolve()


def _source(data):
    if not isinstance(data, dict):
        raise LinkError("INVALID_FILE")
    result = {}
    for key in ("connection", "folderId", "location", "name", "itemId", "versionId"):
        value = data.get(key)
        if not isinstance(value, str) or not value or len(value) > 2048:
            raise LinkError("INVALID_FILE")
        result[key] = value
    number = data.get("versionNumber")
    if number is not None and (type(number) is not int or number < 1):
        raise LinkError("INVALID_FILE")
    if not result["name"].lower().endswith(".ifc"):
        raise LinkError("INVALID_FILE")
    return {**result, "versionNumber": number}


def _store(path, source):
    temp = path.with_suffix(".json.part")
    with temp.open("x", encoding="utf8") as out:
        json.dump(source, out)
    os.replace(temp, path.with_suffix(".json"))


def _active():
    tool, project = scene._bonsai_file()
    if project is None or not hasattr(tool.Ifc, "get_path"):
        return None, None
    path = Path(tool.Ifc.get_path() or "").resolve()
    if path.name != "modelo.ifc" or path.parent.parent != _root() or not path.is_file() or path.suffix.lower() != ".ifc":
        return None, None
    try:
        metadata = path.with_suffix(".json")
        if metadata.stat().st_size > 131072:
            return None, None
        data = _source(json.loads(metadata.read_text(encoding="utf8")))
        return path, {**data, "linkId": path.parent.name}
    except (OSError, ValueError, LinkError):
        return None, None


def current(_message):
    return _active()[1]


def _require(message):
    path, source = _active()
    if not source or source["linkId"] != message.get("linkId") or source["versionId"] != message.get("versionId"):
        raise LinkError("DOCS_SOURCE_CHANGED")
    return path, source


@contextmanager
def _context():
    # The link dispatches from a timer, usually without an active area.
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                region = next((r for r in area.regions if r.type == "WINDOW"), None)
                if region:
                    with bpy.context.temp_override(window=window, area=area, region=region):
                        yield
                    return
    yield


def _load(path):
    # Bonsai normally resets Blender. Always keep the user's workspace alive.
    try:
        result = bpy.ops.bim.load_project(filepath=str(path), should_start_fresh_session=False)
    except (AttributeError, TypeError) as exc:
        raise LinkError("DOCS_BONSAI_REQUIRED") from exc
    if "FINISHED" not in result:
        raise LinkError("INVALID_FILE")


def open_version(message):
    source = _source(message.get("source"))
    if scene._bonsai_file()[1] is not None:
        raise LinkError("IFC_PROJECT_OPEN")
    if bpy.context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    if "load_project" not in dir(bpy.ops.bim):
        raise LinkError("DOCS_BONSAI_REQUIRED")
    folder = _root() / uuid4().hex
    # Never overwrite another version or a file the user has edited locally.
    path = Path(model_files.store(str(folder), "modelo.ifc", message.get("base64")))
    with path.open("rb") as fh:
        if not fh.read(1024).decode("utf-8-sig", errors="replace").lstrip().upper().startswith("ISO-10303-21;"):
            raise LinkError("INVALID_FILE")
    with _context():
        _load(path)
    tool, project = scene._bonsai_file()
    if project is None or Path(tool.Ifc.get_path()).resolve() != path:
        raise LinkError("DOCS_SOURCE_CHANGED")
    _store(path, source)
    return {**source, "linkId": folder.name}


def _export(path):
    tool, project = scene._bonsai_file()
    if getattr(tool.Project.get_project_props(), "is_loading", False):
        raise LinkError("DOCS_LOADING")
    # The exporter synchronizes object placements and scales. Using a temporary
    # output avoids Save Project's implicit write to the user's .blend file.
    module = importlib.import_module(tool.__name__.removesuffix(".tool") + ".bim.export_ifc")
    settings = module.IfcExportSettings.factory(bpy.context, str(path), logging.getLogger(__name__))
    module.IfcExporter(settings).export()
    changes = {}
    scene.collect(skip_represented=True, changes=changes, ifc_only=True)
    if changes:
        return scene.ifc_builder.merge_bonsai(project, [], changes).to_string().encode("utf-8")
    return path.read_bytes()


def export_version(message):
    path, source = _require(message)
    if bpy.context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    with _context(), tempfile.TemporaryDirectory() as tmp:
        data = _export(Path(tmp, path.name))
    _require(message)
    if len(data) > model_files.MAX_BYTES:
        raise LinkError("FILE_TOO_LARGE")
    return {"name": source["name"], "mime": "application/x-step", "base64": base64.b64encode(data).decode("ascii")}


def published(message):
    path, source = _require(message)
    result = message.get("published")
    if not isinstance(result, dict) or result.get("itemId") != source["itemId"] or result.get("created") is not False:
        raise LinkError("DOCS_SOURCE_CHANGED")
    updated = _source({**source, "versionId": result.get("versionId"), "versionNumber": result.get("versionNumber")})
    _store(path, updated)
    return {**updated, "linkId": source["linkId"]}


HANDLERS = {"docsCurrent": current, "docsOpen": open_version, "docsExport": export_version, "docsPublished": published}
