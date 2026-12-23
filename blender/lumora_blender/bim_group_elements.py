"""Export exact project-group members and append them into a separate local collection."""
import hashlib
import json
from pathlib import Path
import tempfile

import bpy

from . import bim_activity, bim_ai, bim_draft, bim_editable, bim_element_library as library, model_files
from .link import LinkError


def _snapshot(source, key, graph, created):
    if source.type not in {"MESH", "CURVE", "SURFACE", "FONT"} or source.is_instancer:
        raise LinkError("BLEND_GROUP_UNSUPPORTED")
    obj = source.evaluated_get(graph)
    mesh = bpy.data.meshes.new_from_object(obj, preserve_all_data_layers=True, depsgraph=graph)
    if not mesh:
        raise LinkError("BLEND_GROUP_UNSUPPORTED")
    created.append(mesh)
    if not mesh.vertices:
        raise LinkError("BLEND_GROUP_UNSUPPORTED")
    mesh.id_properties_clear()
    # Drop unused slots. Material overrides may live on the object instead of its mesh.
    if obj.material_slots:
        slots = [slot.material.original if slot.material else None for slot in obj.material_slots]
        used = sorted({p.material_index for p in mesh.polygons})
        if used and used[-1] >= len(slots):
            raise LinkError("BLEND_GROUP_UNSUPPORTED")
        for i in reversed(range(len(mesh.materials))):
            if i not in used:
                mesh.materials.pop(index=i)
            else:
                mesh.materials[i] = slots[i]
    piece = bpy.data.objects.new("Lumora", mesh)
    created.append(piece)
    piece[library.NAME] = source.name
    piece[library.KEY] = key
    piece.color = source.color
    piece.matrix_world = obj.matrix_world
    # Preserve any shear from a scaled parent without including that parent.
    piece.matrix_basis = piece.matrix_world
    if piece.matrix_basis != obj.matrix_world:
        mesh.transform(piece.matrix_basis.inverted_safe() @ obj.matrix_world)
    return piece


def package(message):
    from .bim_blend import _PackingJob
    if message.get("confirmed") is not True or message.get("model") != bim_draft.model_key():
        raise LinkError("BIM_DRAFT_CHANGED")
    matches = bim_activity.resolve(message.get("members"))
    if len(matches) != len(message["members"]) or None in matches.values():
        raise LinkError("BLEND_GROUP_MISSING")
    editable = message.get("editable") is True
    created = []
    tmp = tempfile.TemporaryDirectory()
    try:
        if editable:
            pieces = bim_editable.closure(matches.values())
            if len(pieces) > 2 * len(matches):
                raise ValueError("Select the required rigs")
            records = bim_editable.describe(matches)
            (Path(tmp.name) / "members.json").write_text(json.dumps(records), encoding="utf-8")
        else:
            graph = bpy.context.evaluated_depsgraph_get()
            pieces = {_snapshot(obj, key, graph, created) for key, obj in matches.items()}
        blocks = library.dependencies(pieces, packed=False, editable=editable)
        for item in blocks:
            if isinstance(item, bpy.types.Image) and item.is_dirty:
                raise LinkError("BLEND_UNSAVED_IMAGES")
        path = Path(tmp.name) / "source.blend"
        bpy.data.libraries.write(str(path), blocks, path_remap="ABSOLUTE", compress=False)
        if path.stat().st_size > model_files.MAX_BYTES:
            raise LinkError("FILE_TOO_LARGE")
        selection = bim_draft._digest([message["model"], sorted(matches)])
        prefix = "Editables-" if editable else "Piezas-"
        job = _PackingJob(tmp, prefix + selection + ".blend", "Lumora", {"count": 0, "names": []},
                          None, worker=library.__file__)
        tmp = None
        return job
    except (ValueError, TypeError, RuntimeError, OSError):
        raise LinkError("BLEND_GROUP_UNSUPPORTED") from None
    finally:
        if created:
            bpy.data.batch_remove(ids=created)
        if tmp:
            tmp.cleanup()


def insert(message):
    bim_activity.check(message.get("document"))
    total = message.get("total")
    name = message.get("group")
    if (message.get("confirmed") is not True or type(total) is not int or not 1 <= total <= 400000
            or not isinstance(name, str) or not name.strip() or len(name) > 64):
        raise LinkError("BLEND_GROUP_STALE")
    editable = message.get("editable") is True
    prefix = "Editables-" if editable else "Piezas-"
    raw = model_files.decode(message.get("base64"))
    if (not raw.startswith(b"BLENDER") or len(raw) != message.get("size")
            or hashlib.sha256(raw).hexdigest() != message.get("digest")):
        raise LinkError("BLEND_INTEGRITY")
    window, area, region = bim_ai._viewport()
    context = bpy.context
    with context.temp_override(window=window, area=area, region=region):
        if context.space_data.local_view or not context.space_data.show_object_viewport_mesh:
            raise LinkError("BIM_NO_VIEWPORT")
        before = set(bpy.data.user_map())
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "pieces.blend"
                path.write_bytes(raw)
                pieces, _ = library.append(path, total, editable=editable)
            selected = [obj for obj in pieces if obj[library.KEY]]
            keys = sorted(obj[library.KEY] for obj in selected)
            selection = bim_draft._digest([message.get("model"), keys])
            if len(keys) != total or len(set(keys)) != total or message.get("name") != prefix + selection + ".blend":
                raise ValueError("Selection mismatch")
            collection = bpy.data.collections.new("Lumora · " + name.strip())
            context.scene.collection.children.link(collection)
            for obj in pieces:
                obj.name = obj[library.NAME]
                del obj[library.KEY], obj[library.NAME]
                collection.objects.link(obj)
            context.view_layer.update()
            if not set(selected).issubset(context.selectable_objects):
                raise ValueError("Hidden pieces")
            bim_activity.frame(context, selected)
        except (ValueError, RuntimeError, AttributeError, TypeError, OSError, LinkError):
            added = set(bpy.data.user_map()) - before
            if added:
                bpy.data.batch_remove(ids=added)
            raise LinkError("BLEND_GROUP_IMPORT_FAILED") from None
        if bpy.ops.ed.undo_push.poll():
            bpy.ops.ed.undo_push(message="Importar grupo de Lumora")
        return {"selected": total, "total": total, "missing": 0, "ambiguous": 0, "blocked": 0,
                "collection": collection.name}
