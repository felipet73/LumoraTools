"""Blender side of the link: reads the scene and answers the panel's actions."""

from __future__ import annotations

import base64
import importlib
import json
import os
import tempfile
from typing import Any, Dict, List, Optional

import bpy
import mathutils

from . import cad_live, cad_ports, ifc_texture, appearance, bim, ifc_builder, ifc_identity, ifc_step, model_files, lumora_scene
from .link import LinkError
from . import glb_transfer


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


def collect(context=None, *, skip_represented=False, changes=None, ifc_only=False, textures=False, for_ifc=False, only=None) -> Dict[str, Any]:
    """Visible mesh objects with world vertices in metres, collections as storeys."""
    context = context or bpy.context
    scene = context.scene
    if only is None:
        cad_live.sync(scene)
    scale = scene.unit_settings.scale_length or 1.0
    depsgraph = context.evaluated_depsgraph_get()
    tool, source = _bonsai_file()
    project_id, product_ids = ifc_identity.blender_ids(scene, source if skip_represented else None, tool if skip_represented else None) if for_ifc else (None, {})
    from . import technical, structural_panel, bim_parameters, revit_ifc_data, road_ifc
    objects: List[Dict[str, Any]] = []
    surfaces = {}
    images = {}
    for obj in (scene.objects if only is None else only):
        if obj.type != "MESH" or (only is None and not obj.visible_get()):
            continue
        entity = None
        if tool is not None:
            try:
                entity = tool.Ifc.get_entity(obj)
            except (AttributeError, RuntimeError, KeyError):
                pass
        if skip_represented and entity is not None and getattr(entity, "Representation", None):
            if changes is None or not entity.is_a("IfcElement"):
                continue
            override = dict(bim.edits(obj))
            if for_ifc and (obj.get("Lumora.Elemento") or obj.get("Lumora.Componente") or bim.properties(obj).get("Lumora.RubroVial")):
                road_props=bim.properties(obj)
                obj.data.calc_loop_triangles()
                road_ifc.evidence(scene,obj,road_props,[tuple(c*scale for c in obj.matrix_world @ v.co) for v in obj.data.vertices],
                                  [tuple(t.vertices) for t in obj.data.loop_triangles])
                if "VialDatos" in road_props:
                    override["props"]={**override.get("props",{}),"VialDatos":road_props["VialDatos"]}
            if structural := structural_panel.properties(obj):
                override["props"] = {**override.get("props", {}), **structural}
            if sheet := technical.stored(obj):
                override["technical"] = sheet
            tint = appearance.unstyled_body(obj, entity, surfaces)
            if tint:
                override["surface"] = tint
            if sync := bim_parameters.metadata(obj):
                override["sync"] = sync
            if override:
                override["elevation"] = min((obj.matrix_world @ mathutils.Vector(v)).z
                                            for v in obj.bound_box) * scale
                changes[entity.GlobalId] = override
            continue
        if ifc_only:
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mw = evaluated.matrix_world
            vertices = [tuple(c * scale for c in (mw @ v.co)) for v in mesh.vertices]
            mesh.calc_loop_triangles()
            faces = [tuple(triangle.vertices) for triangle in mesh.loop_triangles]
            edges=[tuple(e.vertices) for e in mesh.edges] if for_ifc and not faces else []
            indices, slots = appearance.faces_by_material(evaluated, mesh, surfaces)
            mirrored = mw.to_3x3().determinant() < 0
            uvs = ifc_texture.collect_uvs(evaluated, mesh, indices, mirrored, images) if textures else {}
            if mirrored:
                faces = [tuple(reversed(face)) for face in faces]
        finally:
            evaluated.to_mesh_clear()
        explicit, storey = bim.metadata(obj, entity)
        props = {k: v for k, v in bim.properties(obj).items() if not k.startswith(structural_panel.PREFIX)}
        props.update(structural_panel.properties(obj))
        if for_ifc:
            generated = road_ifc.evidence(scene, obj, props, vertices, faces, edges)
            if generated:
                vertices, faces = generated
                indices, slots, uvs = [0] * len(faces), {}, {}
                explicit = "IfcBuildingElementProxy" if obj.get("Lumora.Componente") else "IfcPipeSegment"
        if not faces:
            continue
        material = obj.active_material.name if obj.active_material else None
        objects.append(
            {
                "name": obj.name,
                **({"ifcGlobalId": product_ids[obj]} if for_ifc else {}),
                "vertices": vertices,
                "faces": faces,
                "face_materials": indices,
                "uvs": uvs,
                "cad_ports": cad_ports.world_ports(obj, mw, scale),
                "surfaces": slots,
                "storey": storey,
                "material": material,
                "ifc_class": explicit if isinstance(explicit, str) else None,
                "properties": props,
                "revit_data": revit_ifc_data.read(obj) if for_ifc or only is not None else {},
                **({"sync": bim_parameters.metadata(obj)} if for_ifc else {}),
                "technical": technical.stored(obj),
            }
        )
    return {
        **({"ifcGlobalId": project_id} if for_ifc else {}),
        "project": os.path.splitext(_document())[0],
        "site": scene.name,
        "building": scene.name,
        "objects": objects,
        "lights": list(appearance.lights(scene, scale)) if only is None else [],
    }


def info(_message: Dict[str, Any]) -> Dict[str, Any]:
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH"]
    _, bonsai = _bonsai_file()
    version = _ifcopenshell_version()
    active = bpy.context.active_object
    preview = None
    if active is not None and active.type == "MESH" and active.select_get():
        category, level = bim.current(active)
        preview = {"name": active.name, "category": category, "level": level,
                   "properties": bim.edits(active).get("props", {})}
    return {
        "host": "Blender",
        "bimElement": preview,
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
    from .bim_ai import restore_view
    restore_view()
    _, bonsai = _bonsai_file()
    # A newly created Bonsai project often contains only site/building/storey.
    # Export the evaluated Blender meshes instead of passing that empty file to APS.
    if bonsai is not None and any(
        e.Representation and any(r.Items and r.RepresentationIdentifier in ("Body", "Facetation")
                                 for r in e.Representation.Representations)
        for e in bonsai.by_type("IfcElement")
    ):
        changes = {}
        extra = collect(skip_represented=True, changes=changes, textures=True, for_ifc=True)["objects"]
        if extra or changes:
            try:
                bonsai = ifc_builder.merge_bonsai(bonsai, extra, changes)
            except RuntimeError as exc:
                raise LinkError("IFC_INVALID_GEOMETRY") from exc
        return bonsai.to_string().encode("utf-8")
    data = collect(textures=True, for_ifc=True)
    if not data["objects"]:
        raise LinkError("NO_ELEMENTS")
    try:
        f = ifc_builder.build_ifc(data)
    except RuntimeError as exc:
        if str(exc) != "IFC_UNAVAILABLE":
            raise
        try:
            return ifc_step.export(data)
        except ValueError as error:
            raise LinkError("IFC_INVALID_GEOMETRY") from error
    return f.to_string().encode("utf-8")


def _bim_extras(obj, tool):
    """Use the same class and collection defaults as IFC, preferring actual Bonsai data."""
    entity = None
    extras = {}
    if tool is not None:
        try:
            entity = tool.Ifc.get_entity(obj)
            if entity is not None:
                if getattr(entity, "GlobalId", None):
                    extras["GlobalId"] = entity.GlobalId
                from ifcopenshell.util.element import get_psets
                for group, entries in get_psets(entity).items():
                    for key, value in entries.items():
                        if key != "id" and ifc_builder._simple(value):
                            extras[f"{group}.{key}"] = value
        except (ImportError, RuntimeError, KeyError, AttributeError, TypeError, ValueError):
            # A stale Bonsai link must not prevent exporting a regular Blender object.
            pass
    extras["lumoraClass"], extras["lumoraLevel"] = bim.metadata(obj, entity)
    for key, value in bim.edits(obj).get("props", {}).items():
        extras["Lumora_Propiedades." + key] = value
    return extras


def _with_bim_metadata(raw, *, selected=False, output=None, spatial=None):
    # Enrich only the JSON chunk. No temporary ID properties on linked objects,
    # no changes to the binary geometry, embedded textures, or animation tracks.
    size = int.from_bytes(raw[12:16], "little")
    doc = json.loads(raw[20:20 + size])
    if doc.get("animations"):
        from .character import export_motion_ranges
        export_motion_ranges(doc, bpy.context.scene)
    if doc.get("skins"):
        from .character import export_camera_anchors
        export_camera_anchors(doc, bpy.context.scene)
    if selected:
        # Family exports omit private BIM and arbitrary object properties.
        return _json_chunk(raw, size, doc) if doc.get("animations") or doc.get("skins") else raw
    from . import bim_sheets, structural_panel
    bim_sheets.embed(doc, bpy.context)
    for scene in doc.get("scenes", []):
        for private in (ifc_identity.KEY, "_lumora_scene_revision", structural_panel.GLOBAL, "_lumora_frame", "lumora_frame", "lumora_site", "lumora_struct_view"):
            scene.get("extras", {}).pop(private, None)
    if spatial is not None:
        tool, project_id, product_ids, (level, room, room_id), batch = spatial
        expected = {obj.name for obj in batch if obj.type == "MESH" and obj.data.polygons}
        actual = {node.get("name") for node in doc.get("nodes", []) if "mesh" in node}
        if not actual or not expected.issubset(actual):
            raise LinkError("GLB_PART_SELECTION")
    else:
        tool, source = _bonsai_file()
        project_id, product_ids = ifc_identity.blender_ids(bpy.context.scene, source if tool is not None else None)
    for exported_scene in doc.get("scenes", []):
        exported_scene.setdefault("extras", {})["Lumora.IfcProject"] = project_id
    for node in doc.get("nodes", []):
        if "mesh" not in node or not node.get("name"):
            continue
        obj = bpy.context.scene.objects.get(node["name"])
        if obj is None:
            continue
        extras = node.setdefault("extras", {})
        from . import ifc_technical, technical
        extras.pop(ifc_identity.KEY, None)
        extras.pop(ifc_technical.KEY, None)
        if sheet := technical.stored(obj):
            for name, values in ifc_technical.groups(sheet).items():
                extras.update({f"{name}.{key}": val for key, val in values.items()})
        extras.pop(structural_panel.RESULT, None)
        extras.pop("lumora_member", None)
        extras.pop("lumora_frame", None)
        extras.pop("_lumora_bim", None)
        for private in tuple(extras):
            if private.startswith("_lumora_revit_"):
                del extras[private]
        for key in tuple(extras):
            if key.startswith("_lumora_cad_"):
                del extras[key]
        for key in bim.edits(obj).get("props", {}):
            extras.pop(key, None)
        metadata = _bim_extras(obj, tool)
        if obj in product_ids:
            metadata.setdefault("GlobalId", product_ids[obj])
        extras.update(metadata)
        if spatial is not None:
            extras["lumoraLevel"] = level
            if room:
                extras["lumoraRoom"] = room
            if room_id:
                extras["lumoraRoomId"] = room_id
        for field, value in ifc_identity.revit_fields(bim.properties(obj)).items():
            extras["Lumora_Revit." + field] = value
        for key in tuple(extras):
            if key.startswith((structural_panel.PREFIX, "Lumora_Propiedades." + structural_panel.PREFIX)):
                del extras[key]
        extras.update(structural_panel.properties(obj))
    return _json_chunk(raw, size, doc, output)


def _json_chunk(raw, size, doc, output=None):
    chunk = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    chunk += b" " * (-len(chunk) % 4)
    total = len(raw) - size + len(chunk)
    if total > 0xffffffff or (output is not None and total > glb_transfer.LIMIT):
        raise LinkError("INTERIOR_CHUNK_LIMIT")
    head = (raw[:8], total.to_bytes(4, "little"), len(chunk).to_bytes(4, "little"), b"JSON", chunk)
    if output is not None:
        output.writelines(head)
        for pos in range(20 + size, len(raw), glb_transfer.BLOCK):
            output.write(raw[pos:pos + glb_transfer.BLOCK])
        return
    return b"".join((*head, memoryview(raw)[20 + size:]))


INTERIOR_GLB_BYTES = 512 * 1024 * 1024


def _glb_bytes(selected: bool = False, *, interior=False, output=None, spatial=None):
    """Binary glTF of the visible scene, or only of the selected objects (families)."""
    if spatial is None:
        cad_live.sync(bpy.context.scene)
        if not selected:
            from .bim_ai import restore_view
            restore_view()
    if selected and not bpy.context.selected_objects:
        raise LinkError("NOTHING_SELECTED")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "modelo.glb")
        window = bpy.context.window_manager.windows[0] if bpy.context.window_manager.windows else None
        override = {"window": window} if window else {}
        with bpy.context.temp_override(**override):
            if selected:
                # Applying modifiers in the exporter discards shape keys.
                selection = list(bpy.context.selected_objects)
                added = set()
                try:
                    for root in selection:
                        if root.get("lumora_generated") and root.type in ("ARMATURE", "EMPTY"):
                            for child in root.children_recursive:
                                if child.visible_get() and not child.select_get():
                                    child.select_set(True)
                                    added.add(child)
                    morphs = any(getattr(obj.data, "shape_keys", None) for obj in selection + list(added))
                    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True,
                                              export_apply=not morphs, export_morph=True, export_skins=True)
                finally:
                    for child in added:
                        child.select_set(False)
            else:
                bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_visible=True,
                                          use_selection=spatial is not None, export_extras=True)
        if output is not None:
            import mmap
            if os.path.getsize(path) > glb_transfer.LIMIT:
                raise LinkError("INTERIOR_CHUNK_LIMIT")
            with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as raw:
                return _with_bim_metadata(raw, output=output, spatial=spatial)
        if interior and os.path.getsize(path) > INTERIOR_GLB_BYTES:
            raise LinkError("INTERIOR_GLB_LIMIT")
        with open(path, "rb") as fh:
            raw = fh.read()
            return _with_bim_metadata(raw, selected=selected)


def _spatial_snapshot(output):
    from . import glb_spatial
    from .bim_ai import restore_view
    cad_live.sync(bpy.context.scene)
    restore_view()
    return glb_spatial.snapshot(output, _glb_bytes, _bonsai_file)


def export(message: Dict[str, Any]) -> Dict[str, Any]:
    fmt = message.get("format")
    base = os.path.splitext(_document())[0]
    if fmt == "ifc":
        data, name, mime = ifc_bytes(), base + ".ifc", "application/x-step"
    elif fmt == "glb":
        selected = message.get("selected") is True
        if not selected and message.get("transfer") == "interior-glb-v1":
            data = _glb_bytes(interior=True)
            if len(data) > INTERIOR_GLB_BYTES:
                raise LinkError("INTERIOR_GLB_LIMIT")
            return {"name": base[:196] + ".glb", "binary": data}
        data = _glb_bytes(selected)
        name = (_selection_name() if selected else base) + ".glb"
        mime = "model/gltf-binary"
    else:
        raise LinkError("EXPORT_UNSUPPORTED")
    if len(data) > model_files.MAX_BYTES:
        raise LinkError("FILE_TOO_LARGE")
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


def import_family(message: Dict[str, Any]) -> Dict[str, Any]:
    """Append a GLB from the Interiorismo library at the 3D cursor."""
    raw = model_files.decode(message.get("base64"))
    if not raw.startswith(b"glTF"):
        raise LinkError("INVALID_FILE")
    # Animated GLBs are transferred intact. Never resolve companion paths on the host.
    try:
        size = int.from_bytes(raw[12:16], "little")
        if raw[16:20] != b"JSON" or size > len(raw) - 20:
            raise ValueError
        doc = json.loads(raw[20:20 + size])
        for kind in ("buffers", "images"):
            if any("uri" in item for item in doc.get(kind, [])):
                raise ValueError
    except (ValueError, TypeError, AttributeError) as exc:
        raise LinkError("INVALID_FILE") from exc
    name = message.get("name")
    name = name.strip()[:100] if isinstance(name, str) else ""
    name = name or "Familia de Lumora"
    context = bpy.context
    window = context.window
    if window is None and context.window_manager.windows:
        window = context.window_manager.windows[0]
    override = {"window": window} if window else {}
    before = set(bpy.data.objects)
    try:
        with tempfile.TemporaryDirectory() as tmp, context.temp_override(**override):
            path = os.path.join(tmp, "familia.glb")
            with open(path, "wb") as fh:
                fh.write(raw)
            if "FINISHED" not in bpy.ops.import_scene.gltf(filepath=path):
                raise LinkError("INVALID_FILE")
            added = [obj for obj in bpy.data.objects if obj not in before]
            if not any(obj.type == "MESH" for obj in added):
                raise LinkError("NO_ELEMENTS")
            scene = context.scene
            collection = scene.collection.children.get("Familias Lumora")
            if collection is None:
                collection = bpy.data.collections.new("Familias Lumora")
                scene.collection.children.link(collection)
            roots = set(added)
            anchor = None
            if any(o.type == "ARMATURE" or getattr(o.data, "shape_keys", None) for o in added):
                # Offset the entire hierarchy without changing animation channels.
                from mathutils import Vector
                context.view_layer.update()
                bounds = [o.matrix_world @ Vector(corner) for o in added if o.type == "MESH"
                          for corner in o.bound_box]
                center = Vector([(min(v[i] for v in bounds) + max(v[i] for v in bounds)) / 2
                                 for i in range(3)])
                center.z = min(v.z for v in bounds)
                anchor = bpy.data.objects.new(name, None)
                collection.objects.link(anchor)
                anchor.location = scene.cursor.location - center
                anchor["lumora_generated"] = True
            for obj in added:
                collection.objects.link(obj)
                for other in list(obj.users_collection):
                    if other != collection:
                        other.objects.unlink(obj)
                if obj.parent not in roots:
                    if anchor:
                        obj.parent = anchor
                    else:
                        obj.location += scene.cursor.location
                        obj.name = name
                if obj.type == "MESH" and isinstance(message.get("ifcClass"), str):
                    obj["ifc_class"] = message["ifcClass"][:80]
            return {"message": f"{name} se añadió en el cursor 3D.", "objects": len(added)}
    except Exception:
        for obj in list(bpy.data.objects):
            if obj not in before:
                bpy.data.objects.remove(obj, do_unlink=True)
        raise


HANDLERS = {
    "lumoraScene": lumora_scene.handle,
    "info": info,
    "takeoff": takeoff,
    "export": export,
    "glbStart": lambda msg: glb_transfer.start(msg, _document(), _spatial_snapshot if msg.get("spatialVersion") == 1 else _glb_bytes),
    "glbPart": glb_transfer.part,
    "glbRelease": glb_transfer.release,
    "import": import_model,
    "importFamily": import_family,
    "openUrl": open_url,
}
