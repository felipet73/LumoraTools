"""Blender side of the link: reads the scene and answers the panel's actions."""

from __future__ import annotations

import base64
import importlib
import os
import tempfile
from typing import Any, Dict, List, Optional

import bpy

from . import ifc_builder, model_files
from .link import LinkError


def _bonsai_file():
    """IFC file of the active Bonsai (formerly BlenderBIM) project, if any."""
    for name in ("bonsai.tool", "blenderbim.tool"):
        try:
            tool = importlib.import_module(name)
            f = tool.Ifc.get()
            if f:
                return tool, f
        except Exception:
            continue
    return None, None


def _ifcopenshell_version() -> Optional[str]:
    try:
        import ifcopenshell

        return getattr(ifcopenshell, "version", "?")
    except ImportError:
        return None


def _document() -> str:
    return os.path.basename(bpy.data.filepath) or "Sin guardar.blend"


def collect(context=None) -> Dict[str, Any]:
    """Visible mesh objects with world vertices in metres, collections as storeys."""
    context = context or bpy.context
    scene = context.scene
    scale = scene.unit_settings.scale_length or 1.0
    depsgraph = context.evaluated_depsgraph_get()
    tool, _ = _bonsai_file()
    objects: List[Dict[str, Any]] = []
    for obj in scene.objects:
        if obj.type != "MESH" or not obj.visible_get():
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mw = obj.matrix_world
            vertices = [tuple(c * scale for c in (mw @ v.co)) for v in mesh.vertices]
            faces = [tuple(p.vertices) for p in mesh.polygons]
        finally:
            evaluated.to_mesh_clear()
        if not faces:
            continue
        collection = obj.users_collection[0] if obj.users_collection else None
        storey = None if collection is None or collection == scene.collection else collection.name
        explicit = obj.get("ifc_class")
        if tool is not None:
            try:
                entity = tool.Ifc.get_entity(obj)
                if entity is not None:
                    explicit = entity.is_a()
            except Exception:
                pass
        props = {}
        for key in obj.keys():
            if key.startswith("_") or key in ("ifc_class", "cycles"):
                continue
            value = obj[key]
            if isinstance(value, (str, int, float, bool)):
                props[key] = value
        material = obj.active_material.name if obj.active_material else None
        objects.append(
            {
                "name": obj.name,
                "vertices": vertices,
                "faces": faces,
                "storey": storey,
                "material": material,
                "ifc_class": explicit if isinstance(explicit, str) else None,
                "properties": props,
            }
        )
    return {
        "project": os.path.splitext(_document())[0],
        "site": scene.name,
        "building": scene.name,
        "objects": objects,
    }


def info(_message: Dict[str, Any]) -> Dict[str, Any]:
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH"]
    _, bonsai = _bonsai_file()
    version = _ifcopenshell_version()
    return {
        "host": "Blender",
        "version": bpy.app.version_string,
        "document": _document(),
        "units": f"{scene.unit_settings.system.lower()} · escala {scene.unit_settings.scale_length:g}",
        "elements": len(meshes),
        "details": {
            "Escena": scene.name,
            "Colecciones": len(bpy.data.collections),
            "Proyecto IFC (Bonsai)": "Activo" if bonsai else "No",
            "IfcOpenShell": version or "No instalado",
        },
    }


def takeoff(message: Dict[str, Any]) -> List[Dict[str, Any]]:
    data = collect()
    if not data["objects"]:
        raise LinkError("NO_ELEMENTS")
    return ifc_builder.takeoff_tables(data["objects"], es=message.get("locale") != "en")


def ifc_bytes() -> bytes:
    """IFC of the active Bonsai project, or a new IFC 4 built from the scene."""
    _, bonsai = _bonsai_file()
    if bonsai is not None:
        return bonsai.to_string().encode("utf-8")
    data = collect()
    if not data["objects"]:
        raise LinkError("NO_ELEMENTS")
    try:
        f = ifc_builder.build_ifc(data)
    except RuntimeError as exc:
        raise LinkError(str(exc)) from exc
    return f.to_string().encode("utf-8")


def _glb_bytes(selected: bool = False) -> bytes:
    """Binary glTF of the visible scene, or only of the selected objects (families)."""
    if selected and not bpy.context.selected_objects:
        raise LinkError("NOTHING_SELECTED")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "modelo.glb")
        window = bpy.context.window_manager.windows[0] if bpy.context.window_manager.windows else None
        override = {"window": window} if window else {}
        with bpy.context.temp_override(**override):
            if selected:
                bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_apply=True)
            else:
                bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_visible=True)
        with open(path, "rb") as fh:
            return fh.read()


def export(message: Dict[str, Any]) -> Dict[str, str]:
    fmt = message.get("format")
    base = os.path.splitext(_document())[0]
    if fmt == "ifc":
        data, name, mime = ifc_bytes(), base + ".ifc", "application/x-step"
    elif fmt == "glb":
        selected = message.get("selected") is True
        data = _glb_bytes(selected)
        name = (_selection_name() if selected else base) + ".glb"
        mime = "model/gltf-binary"
    else:
        raise LinkError("EXPORT_UNSUPPORTED")
    return {"name": name, "mime": mime, "base64": base64.b64encode(data).decode("ascii")}


def _selection_name() -> str:
    active = bpy.context.active_object
    name = active.name if active else "familia"
    return "".join(c if c.isalnum() or c in "-_ " else "_" for c in name).strip() or "familia"


def open_url(message: Dict[str, Any]) -> bool:
    import webbrowser

    url = str(message.get("url") or "")
    if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise LinkError("INVALID_URL")
    webbrowser.open(url)
    return True


def _models_folder() -> str:
    """Stable folder for models from Lumora, so re-sending a newer version replaces it."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "Lumora", "Blender", "Modelos")


def _bonsai_load(path: str) -> None:
    """Opens the IFC as the Bonsai project (Bonsai, or BlenderBIM before 2024)."""
    if not hasattr(bpy.ops, "bim") or not hasattr(bpy.ops.bim, "load_project"):
        raise LinkError("IFC_UNAVAILABLE")
    if _bonsai_file()[1] is not None:
        # A Bonsai project is already open; loading another would replace it.
        raise LinkError("IFC_PROJECT_OPEN")
    bpy.ops.bim.load_project(filepath=path)


def import_model(message: Dict[str, Any]) -> Dict[str, str]:
    """Imports a Lumora model: IFC with Bonsai, glTF/GLB, FBX or OBJ with Blender's importers."""
    path = model_files.store(_models_folder(), message.get("name"), message.get("base64"))
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    if ext == ".ifc":
        _bonsai_load(path)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif hasattr(bpy.ops.wm, "obj_import"):  # Blender 3.3+
        bpy.ops.wm.obj_import(filepath=path)
    else:
        bpy.ops.import_scene.obj(filepath=path)
    added = len(set(bpy.data.objects) - before)
    return {"message": f"{os.path.basename(path)} importado en Blender ({added} objetos)."}


HANDLERS = {
    "info": info,
    "takeoff": takeoff,
    "export": export,
    "import": import_model,
    "openUrl": open_url,
}
