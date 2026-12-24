"""Compare a verified pair of exchange GLBs with the active, editable document."""
import hashlib
import json
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

import bpy
import numpy as np
from mathutils import Matrix

from . import bim, model_files, scene_preview
from .bim_diff_worker import _appearance, _array, _digest
from .link import LinkError
from .scene_edit import _uid
from .scene_conflicts import Resolutions

_KEY = "lumoraSceneId"
_review = None


def _id(obj):
    value = obj.get(_KEY)
    try:
        return value if isinstance(value, str) and str(UUID(value)) == value else None
    except ValueError:
        return None


def identify(scene):
    """glTF extras survive renames and do not replace BIM IDs or object references."""
    used = set()
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        key = _id(obj)
        if not key or key in used:
            if obj.library or not obj.is_editable:
                continue
            key = obj[_KEY] = str(uuid4())
        used.add(key)


def _geometry(data):
    # GLB splits vertices along UV seams and triangulates quads. Compare the
    # triangles actually exchanged, independent of loop indices and face order.
    data.calc_loop_triangles()
    if not data.loop_triangles:
        return hashlib.sha256(_array(data.vertices, "co", 3).tobytes()).hexdigest()
    indices = _array(data.loops, "vertex_index", 1, np.int32).ravel()
    faces = _array(data.loop_triangles, "loops", 3, np.int32)
    parts = [_array(data.vertices, "co", 3)[indices]]
    if hasattr(data, "corner_normals") and len(data.corner_normals) == len(indices):
        parts.append(_array(data.corner_normals, "vector", 3))
    for layer in data.uv_layers:
        parts.append(_array(layer.data, "uv", 2))
    # Keep each corner's UV and normal together with its position. Index
    # unique corners to keep the sortable triangle array compact.
    values = np.ascontiguousarray(np.rint(np.concatenate(parts, axis=1) * 100000).astype(np.int64))
    records = values.view('V' + str(values.strides[0])).ravel()
    unique, inverse = np.unique(records, return_inverse=True)
    triangles = inverse[faces]
    # Rotate cyclically without erasing winding.
    order = (triangles.argmin(axis=1)[:, None] + np.arange(3)) % 3
    triangles = np.ascontiguousarray(np.take_along_axis(triangles, order, axis=1))
    triangles.view('V' + str(triangles.strides[0])).ravel().sort()
    h = hashlib.sha256(unique)
    h.update(triangles)
    return h.hexdigest()


def _material(slot, materials, images):
    m = slot.material
    if not m:
        return None
    nodes = m.node_tree.nodes if m.use_nodes and m.node_tree else []
    shader = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    # The GLB importer builds a Principled shader even for a simple solid
    # swatch. Its viewport roughness is independent of the actual shader.
    if not nodes or (shader and len(nodes) == 2 and not any(i.is_linked for i in shader.inputs)):
        def parameter(name, default):
            return shader.inputs[name].default_value if shader and name in shader.inputs else default
        color = parameter("Base Color", m.diffuse_color)
        values = [*color[:3], parameter("Alpha", color[3]), parameter("Roughness", m.roughness),
                  parameter("Metallic", m.metallic), parameter("Emission Strength", 0),
                  parameter("Transmission Weight", 0), m.use_backface_culling]
        if parameter("Emission Strength", 0):
            values.extend(parameter("Emission Color", (0, 0, 0, 1)))
        return [round(float(v), 5) for v in values]
    slots, textures, _ = _appearance(slot.id_data, materials, images, content_only=True)
    return (slots, [(node, image[1:]) for node, image in textures])


def _index(scene):
    objects, values = {}, {}
    materials, images, geometry = {}, {}, {}
    skipped = 0
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        key = _id(obj)
        if not key:
            skipped += 1
            continue
        if key in objects:
            raise LinkError("SCENE_DUPLICATE")
        objects[key] = obj
        if obj.data not in geometry:
            geometry[obj.data] = _geometry(obj.data)
        values[key] = {
            "transform": [round(float(n), 5) for row in obj.matrix_world for n in row],
            "geometry": geometry[obj.data],
            "material": _digest([_material(slot, materials, images) for slot in obj.material_slots if slot.material]),
        }
    return objects, values, skipped


def _rig(obj):
    return obj.data.shape_keys or obj.vertex_groups or obj.data.animation_data or any(
        mod.type in {"ARMATURE", "HOOK", "MESH_DEFORM", "SURFACE_DEFORM", "MULTIRES",
                     "LAPLACIANDEFORM", "CLOTH", "SOFT_BODY", "CORRECTIVE_SMOOTH"}
        for mod in obj.modifiers)


def _animated_material(obj):
    return any(m and (m.animation_data or (m.node_tree and m.node_tree.animation_data))
               for m in (slot.material for slot in obj.material_slots))


def _representable(matrix):
    if not matrix.determinant():
        return False
    rebuilt = Matrix.LocRotScale(*matrix.decompose())
    return all(abs(x - y) < 1e-5 for a, b in zip(matrix, rebuilt) for x, y in zip(a, b))


def _locked(field, obj, src):
    if field == "add":
        return bool(_rig(src) or src.animation_data or not _representable(src.matrix_world))
    if obj.library or not obj.is_editable or obj.override_library or len(obj.users_scene) > 1:
        return True
    if field == "hide":
        return bool(obj.children or obj.animation_data)
    if field == "transform":
        # A matrix change would move unselected children or fight keyframes.
        if obj.children or obj.constraints or obj.animation_data or obj.parent_type != "OBJECT":
            return True
        matrix = src.matrix_world
        if obj.parent:
            parent = obj.parent.matrix_world @ obj.matrix_parent_inverse
            if not parent.determinant():
                return True
            matrix = parent.inverted() @ matrix
        return not _representable(matrix)
    if max(len(obj.material_slots), len(src.material_slots)) > 1:
        return True
    if field == "geometry":
        return bool(_rig(obj) or _rig(src))
    return bool(_animated_material(obj) or (not obj.material_slots and _rig(obj)))


def _color(obj):
    material = obj.material_slots[0].material if obj.material_slots else None
    if not material:
        return "—"
    color = material.diffuse_color
    if material.use_nodes and material.node_tree:
        shader = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if shader:
            color = shader.inputs["Base Color"].default_value

    def srgb(value):
        value = min(1, max(0, value))
        return round(255 * (12.92 * value if value < .0031308 else 1.055 * value ** (1 / 2.4) - .055))

    return "#" + "".join(f"{srgb(c):02x}" for c in color[:3])


def _plan(local, remote, base):
    objects, left, skipped = local
    incoming, right, other = remote
    rows = []
    for key in dict.fromkeys([*right, *left]):
        obj, src = objects.get(key), incoming.get(key)
        before, after = left.get(key), right.get(key)
        old = base.get(key) if base is not None else None
        changes = {}
        if not obj:
            changes["add"] = old is not None or bool(skipped)
        elif not src:
            if not other and not obj.hide_viewport and (old is not None or base is None):
                changes["hide"] = old != before
        else:
            for field, value in after.items():
                if before[field] != value and (not old or old[field] != value):
                    changes[field] = not old or old[field] != before[field]
        if not changes:
            continue
        blocked = [f for f in changes if _locked(f, obj, src)]
        rows.append({
            "id": key, "name": (obj or src).name,
            "kind": "added" if not obj else "missing" if not src else "modified",
            "fields": [f for f in changes if f not in blocked],
            "conflicts": [f for f, conflict in changes.items() if conflict],
            "blocked": blocked,
            "sizes": [len(o.data.loop_triangles) for o in (obj, src)] if "geometry" in changes else None,
            "colors": [_color(o) for o in (obj, src)] if "material" in changes else None,
            "before": before and before["transform"][3:12:4],
            "after": after and after["transform"][3:12:4],
        })
    # Include identity as well as values, so undo or deleting and re-creating
    # a mesh while the review is open cannot silently retarget the request.
    stamp = _digest((left, [(key, _uid(o), _uid(o.data), o.name, o.hide_viewport,
                             o.hide_render, _uid(o.parent) if o.parent else None)
                            for key, o in objects.items()], rows))
    return {"rows": rows, "skipped": skipped + other}, stamp


@contextmanager
def _staged(raw):
    # No imported collections, cameras, actions or unused textures should stay
    # in the document after a preview. Keep only dependencies of applied edits.
    window = bpy.context.window
    original = window.scene
    layer = window.view_layer
    existing = set(bpy.data.user_map())
    try:
        temp = bpy.data.scenes.new("Lumora · Comparación")
        window.scene = temp
        with tempfile.TemporaryDirectory() as folder, bpy.context.temp_override(window=window):
            path = Path(folder) / "scene.glb"
            path.write_bytes(raw)
            result = bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True)
            if "FINISHED" not in result or window.scene != temp:
                raise LinkError("SCENE_INVALID")
            bpy.context.view_layer.update()
            snapshot = _index(temp)
        window.scene = original
        window.view_layer = layer
        with bpy.context.temp_override(window=window):
            bpy.context.view_layer.update()
            yield snapshot
    finally:
        window.scene = original
        window.view_layer = layer
        users = bpy.data.user_map()
        remove = set(users) - existing
        # Keep each new ID now used by a pre-existing ID, and its dependencies.
        while True:
            keep = {item for item in remove if users[item] - remove}
            if not keep:
                break
            remove -= keep
        if remove:
            bpy.data.batch_remove(ids=remove)


def _apply(scene, objects, incoming, plan, choices):
    allowed = {r["id"]: r["fields"] for r in plan["rows"]}
    if not isinstance(choices, dict) or not choices or any(
            key not in allowed or not isinstance(fields, list) or not fields or
            any(field not in allowed[key] for field in fields)
            for key, fields in choices.items()):
        raise LinkError("SCENE_INVALID")
    undo = []
    try:
        for key, fields in choices.items():
            obj, src = objects.get(key), incoming.get(key)
            if "add" in fields:
                # Copy just this object. The staging scene may have parents,
                # children, cameras or animations not selected for import.
                added = src.copy()
                added.parent = None
                added.animation_data_clear()
                added.matrix_world = src.matrix_world.copy()
                bim.restore_scene_properties(added)
                scene.collection.objects.link(added)
                undo.append(lambda added=added: scene.collection.objects.unlink(added))
                continue
            if "hide" in fields:
                undo.append(lambda obj=obj: setattr(obj, "hide_viewport", False))
                obj.hide_viewport = True
            if "transform" in fields:
                previous = obj.matrix_basis.copy()
                undo.append(lambda obj=obj, m=previous: setattr(obj, "matrix_basis", m))
                obj.matrix_world = src.matrix_world.copy()
            if "geometry" in fields or ("material" in fields and not obj.material_slots):
                previous = obj.data
                mesh = (src.data if "geometry" in fields else previous).copy()
                mesh.materials.clear()
                for material in (src.data if "material" in fields else previous).materials:
                    mesh.materials.append(material)
                undo.append(lambda obj=obj, data=previous: setattr(obj, "data", data))
                obj.data = mesh
            if "material" in fields and obj.material_slots:
                # Override at object level, leaving linked mesh instances intact.
                slot = obj.material_slots[0]
                def restore(obj=obj, link=slot.link, material=slot.material):
                    obj.material_slots[0].material = material
                    obj.material_slots[0].link = link
                undo.append(restore)
                slot.link = "OBJECT"
                slot.material = src.material_slots[0].material if src.material_slots else None
        bpy.context.view_layer.update()
    except Exception:
        for restore in reversed(undo):
            restore()
        raise


def _remember(**data):
    global _review
    token = uuid4().hex
    _review = dict(token=token, expires=time.monotonic()+600, **data)

    def expire():
        global _review
        scene_preview.close(token)
        if _review and _review["token"] == token:
            _review = None

    bpy.app.timers.register(expire, first_interval=600, persistent=True)
    return token


def handle(message, status, revision, validate, ref_key):
    global _review
    op = message["operation"]
    if op == "apply" and _review and _review.get("decisions"):
        if _review["token"] != message.get("ticket"):
            raise LinkError("BIM_DRAFT_CHANGED")
        _review["decisions"].check(message.get("resolutionVersion"), message.get("choices"))
    scene_preview.reset()
    ref = revision(message.get("revision"))
    active = status["revision"]
    if not active or active["sceneId"] != ref["sceneId"]:
        raise LinkError("BIM_DRAFT_CHANGED")
    raw = model_files.decode(message.get("base64"))
    digest = hashlib.sha256(raw).hexdigest()
    if digest != message.get("digest"):
        raise LinkError("BLEND_INTEGRITY")
    validate(raw)
    scene = bpy.context.scene
    scope = (status["document"], active)
    base = active.get("original", active["version"])
    ticket = message.get("ticket")
    pending = _review
    _review = None
    if op == "baseline":
        if ref["version"] != base:
            raise LinkError("BIM_DRAFT_CHANGED")
        with _staged(raw) as (_, values, missing):
            token = _remember(scope=scope, values=values, missing=missing)
            return {"ticket": token}
    if op == "apply" or base != ref["version"]:
        if not pending or ticket != pending["token"] or pending["scope"] != scope or time.monotonic() > pending["expires"]:
            raise LinkError("BIM_DRAFT_CHANGED")
    else:
        pending = dict(values=None, missing=0)
    with _staged(raw) as remote:
        local = _index(scene)
        plan, stamp = _plan(local, remote, pending["values"])
        if op == "compare":
            # Older panels send only checkboxes. Opt in as a pair so that
            # neither old clients nor old add-ons silently lose selections.
            decisions = Resolutions(plan["rows"]) if message.get("resolveConflicts") is True else None
            if decisions:
                plan["resolution"] = decisions.report()
            token = _remember(scope=scope, stamp=stamp, ref=ref, digest=digest, decisions=decisions,
                              values=pending["values"], missing=pending["missing"])
            preview = message.get("preview") is True and scene_preview.prepare(
                token, plan["rows"], local[0], remote[0], decisions)
            return {**plan, "preview": preview, "combined": preview and decisions is not None,
                    "skipped": plan["skipped"] + pending["missing"], "ticket": token}
        if (pending.get("stamp") != stamp or pending.get("digest") != digest or pending.get("ref") != ref):
            raise LinkError("BIM_DRAFT_CHANGED")
        _apply(scene, local[0], remote[0], plan, message.get("choices"))
        newest = ref if ref["version"] > active["version"] else active
        scene[ref_key] = json.dumps({**newest, "partial": True})
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Actualizar elementos de LumoraScene")

def preview(message):
    if (not _review or _review["token"] != message.get("ticket") or
            _review["scope"][0] != message.get("document") or time.monotonic() > _review["expires"]):
        raise LinkError("BIM_DRAFT_CHANGED")
    decisions = _review.get("decisions")
    if "decision" in message:
        change = message["decision"]
        if not decisions or not isinstance(change, dict):
            raise LinkError("SCENE_INVALID")
        if change.get("version") != decisions.version:
            return {"stale": True, "resolution": decisions.report()}
        decisions.decide(change.get("ids"), change.get("field"), change.get("side"),
                         change.get("version"), change.get("pendingOnly", False))
        scene_preview.redraw()
        return {"resolution": decisions.report()}
    result = scene_preview.inspect(message)
    if decisions and message.get("resolutionVersion") != decisions.version:
        result["resolution"] = decisions.report()
    return result


def last_decisions(message, result):
    # Flush a native pick made just before the panel hid the viewport.
    if (_review and _review["token"] == message.get("ticket") and
            _review["scope"][0] == message.get("document") and time.monotonic() <= _review["expires"]):
        decisions = _review.get("decisions")
        if decisions and decisions.version != message["resolutionVersion"]:
            result["resolution"] = decisions.report()
