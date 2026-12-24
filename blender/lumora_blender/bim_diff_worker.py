"""Read two verified copies in background Blender. Never save or run file scripts."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import bpy
import numpy as np


def _value(value):
    if isinstance(value, bpy.types.ID):
        return value.name_full
    if isinstance(value, float):
        return round(value, 6) if np.isfinite(value) else str(value)
    if isinstance(value, (int, str, bool)) or value is None:
        return value
    if hasattr(value, "items"):
        return {k: _value(v) for k, v in value.items()}
    try:
        return [_value(v) for v in value]
    except TypeError:
        return type(value).__name__


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _properties(obj, identity_only=False):
    props = {k: _value(v) for k, v in obj.items() if k not in {"_RNA_UI", "_lumora_bim"}}
    try:
        edits = json.loads(obj.get("_lumora_bim", "{}"))
        if isinstance(edits, dict):
            for k in ("class", "level"):
                if k in edits:
                    props["BIM." + k] = edits[k]
            if isinstance(edits.get("props"), dict):
                props.update({"BIM." + k: v for k, v in edits["props"].items()})
    except (ValueError, TypeError):
        props["_lumora_bim"] = _value(obj.get("_lumora_bim"))
    if identity_only:
        return props
    props["Blender.collections"] = sorted(c.name for c in obj.users_collection)
    props["Blender.parent"] = obj.parent.name if obj.parent else None
    props["Blender.hide_render"] = obj.hide_render
    props["Blender.hide_viewport"] = obj.hide_viewport
    props["Blender.type"] = obj.type
    if obj.data:
        props.update({"Data." + k: _value(v) for k, v in obj.data.items() if k != "_RNA_UI"})
    if obj.type in {"CAMERA", "LIGHT", "FONT"}:
        for key in ("type", "lens", "ortho_scale", "energy", "color", "size", "body"):
            if hasattr(obj.data, key):
                props["Data." + key] = _value(getattr(obj.data, key))
    return props


def _persistent_id(props):
    for key in ("GlobalId", "IfcGlobalId", "ifc_guid", "ifc_global_id", "globalId",
                "lumoraId", "lumora_id", "uuid", "BIM.GlobalId", "BIM.IfcGlobalId"):
        val = props.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _texture(image):
    # Only embedded bytes represent historical content. Never follow arbitrary
    # external paths on the machine running a comparison.
    packed = sorted((getattr(p, "tile_number", 0), sha256(p.packed_file.data).hexdigest())
                    for p in image.packed_files)
    path = image.filepath.replace("\\", "/")
    return (image.name, image.colorspace_settings.name, image.alpha_mode, image.source,
            path.rsplit("/", 1)[-1] if packed else path, packed)


def _nodes(tree, images, textures, seen):
    if not tree or tree in seen:
        return None
    seen.add(tree)
    nodes = {}
    for node in tree.nodes:
        inputs = [(s.identifier, _value(s.default_value)) for s in node.inputs if hasattr(s, "default_value")]
        outputs = [(s.identifier, _value(s.default_value)) for s in node.outputs
                   if hasattr(s, "default_value") and node.type in {"RGB", "VALUE"}]
        settings = {key: _value(getattr(node, key)) for key in (
            "operation", "blend_type", "interpolation", "extension", "projection",
            "mute", "uv_map", "attribute_name", "noise_dimensions", "vector_type", "is_active_output"
        ) if hasattr(node, key)}
        if hasattr(node, "color_ramp"):
            settings["ramp"] = [(e.position, tuple(e.color)) for e in node.color_ramp.elements]
        image = getattr(node, "image", None)
        if image:
            if image not in images:
                images[image] = _texture(image)
            textures.append((tree.name, node.name, images[image]))
        group = _nodes(getattr(node, "node_tree", None), images, textures, seen)
        nodes[node.name] = (node.bl_idname, inputs, outputs, settings, group)
    links = sorted((l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                   for l in tree.links)
    return nodes, links


def _node_parameters(tree, params, prefix=""):
    if not tree:
        return
    for name, (_, inputs, outputs, settings, group) in tree[0].items():
        key = prefix + name + " · "
        for identifier, value in inputs + outputs:
            params[key + identifier] = value
        for setting, value in settings.items():
            params[key + setting] = value
        _node_parameters(group, params, key)


def _appearance(obj, materials, images, *, content_only=False):
    slots, textures, parameters = [], [], {}
    for slot in obj.material_slots:
        mat = slot.material
        if not mat:
            slots.append(None)
            continue
        if mat not in materials:
            refs = []
            tree = _nodes(mat.node_tree, images, refs, set()) if mat.use_nodes else None
            params = {key: _value(getattr(mat, key)) for key in
                      ("diffuse_color", "roughness", "metallic", "use_backface_culling")}
            params.update({"Custom · " + k: _value(v) for k, v in mat.items() if k != "_RNA_UI"})
            _node_parameters(tree, params)
            materials[mat] = (_digest((None if content_only else mat.name, params, tree)), refs, params)
        signature, refs, params = materials[mat]
        slots.append(signature)
        textures.extend(refs)
        parameters[mat.name] = params
    return slots, textures, parameters


def _array(data, attr, width, dtype=np.float32):
    values = np.empty(len(data) * width, dtype=dtype)
    data.foreach_get(attr, values)
    return values.reshape(-1, width)


def _box(low, high):
    points = np.array([[x,y,z] for x in (low[0], high[0]) for y in (low[1], high[1])
                       for z in (low[2], high[2])])
    faces = [(0,1,3,2), (4,6,7,5), (0,4,5,1), (2,3,7,6), (0,2,6,4), (1,5,7,3)]
    return points[[tri for a,b,c,d in faces for tri in ((a,b,c),(a,c,d))]]


class Capture:
    def __init__(self, stream):
        self.stream = stream
        self.budget = 1500000
        self.materials = {}
        self.images = {}

    def object(self, obj, graph, scale, *, components=False):
        evaluated = obj.evaluated_get(graph)
        matrix = np.asarray(evaluated.matrix_world, dtype=np.float64)[:3] * scale
        slots, refs, parameters = _appearance(obj, self.materials, self.images, content_only=components)
        geometry = sha256()
        assignment = sha256()
        uv = sha256()
        def signatures():
            # Appending a private copy renames materials and node trees. Compare
            # their contents, not Blender's temporary .001 suffixes.
            return {
                "geometry": geometry.hexdigest(),
                "position": matrix[:, 3].round(6).tolist(),
                "transform": matrix[:, :3].round(6).tolist(),
                "materials": (slots, assignment.hexdigest()),
                "textures": (_digest([(node, image[1:]) for _, node, image in refs]), uv.hexdigest()),
                "properties": _properties(obj),
                "name": obj.name,
            }

        low = high = matrix[:, 3]
        triangles = None
        mesh = None
        try:
            if obj.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"}:
                mesh = evaluated.to_mesh()
            if mesh and mesh.vertices:
                vertices = _array(mesh.vertices, "co", 3)
                indices = _array(mesh.loop_triangles, "vertices", 3, np.int32)
                geometry.update(vertices)
                geometry.update(indices)
                geometry.update(_array(mesh.edges, "vertices", 2, np.int32))
                if len(slots) > 1:
                    assignment.update(_array(mesh.polygons, "material_index", 1, np.int32))
                for layer in mesh.uv_layers:
                    uv.update(layer.name.encode())
                    uv.update(_array(layer.data, "uv", 2))
                if self.stream is None and not components:
                    return _digest((matrix.round(6).tolist(), geometry.hexdigest(), slots,
                                    assignment.hexdigest(), refs, uv.hexdigest(), _properties(obj)))
                if components:
                    return signatures()
                world = vertices @ matrix[:, :3].T + matrix[:, 3]
                low, high = world.min(axis=0), world.max(axis=0)
                if 0 < len(indices) <= self.budget:
                    self.budget -= len(indices)
                    triangles = world[indices]
        finally:
            if mesh is not None:
                evaluated.to_mesh_clear()
        if components:
            return signatures()
        if self.stream is None:
            return _digest((matrix.round(6).tolist(), slots, refs, _properties(obj)))
        if not np.isfinite([low, high]).all():
            raise ValueError("Invalid bounds")
        proxy = triangles is None
        if proxy:
            margin = max(.025, float((high-low).max())*.002)
            triangles = _box(low-margin, high+margin)
        normals = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-10)
        shading = .48 + .52*np.abs(normals @ [-.35, -.45, .82])
        start = self.stream.tell() // 16
        data = np.empty((len(triangles)*3, 4), np.float32)
        data[:, :3] = triangles.reshape(-1, 3)
        data[:, 3] = shading.repeat(3)
        data.tofile(self.stream)
        props = _properties(obj)
        return {
            "name": obj.name, "uid": _persistent_id(props), "properties": props,
            "geometry": geometry.hexdigest(), "transform": matrix.round(6).tolist(),
            "materials": (slots, assignment.hexdigest()), "textures": (_digest(refs), uv.hexdigest()),
            "materialNames": [s.name for s in obj.material_slots],
            "parameters": parameters,
            "imageNames": sorted({ref[2][0] for ref in refs}),
            "packed": {ref[2][0]: ref[2][-1] for ref in refs if ref[2][-1]},
            "external": any(not ref[2][-1] and ref[2][4] for ref in refs),
            "draw": {"start": start, "count": len(data), "proxy": proxy},
        }


def _read(path, scene_name, stream):
    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    if "FINISHED" not in result or scene_name not in bpy.data.scenes:
        raise ValueError("Scene unavailable")
    if bpy.context.scene.name != scene_name:
        bpy.context.window.scene = bpy.data.scenes[scene_name]
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    capture = Capture(stream)
    return [capture.object(obj, graph, scene.unit_settings.scale_length or 1.)
            for obj in sorted(scene.objects, key=lambda obj: obj.name)]


def _pairs(before, after):
    # IDs survive renames. Duplicated custom IDs are not unique identifiers.
    remaining = set(range(len(before)))
    matches = {}
    for key in ("uid", "name"):
        counts = Counter(row[key] for row in after)
        old_counts = Counter(row[key] for row in before)
        lookup = {before[i][key]: i for i in remaining if old_counts[before[i][key]] == 1}
        for index, row in enumerate(after):
            value = row[key]
            if index in matches or not value or counts[value] != 1 or value not in lookup:
                continue
            i = lookup[value]
            if row["uid"] and before[i]["uid"] and before[i]["uid"] != row["uid"]:
                continue
            matches[index] = before[i]
            remaining.remove(i)
    for index, row in enumerate(after):
        yield matches.get(index), row
    for index in sorted(remaining):
        yield before[index], None


def _label(value):
    if isinstance(value, str):
        return value[:160]
    return json.dumps(value, ensure_ascii=False, sort_keys=True)[:160]


def _fields(row, a, b, prefix=""):
    for key in sorted(a.keys() | b.keys()):
        if key in a and key in b and a[key] == b[key]:
            continue
        row["fieldCount"] = row.get("fieldCount", 0) + 1
        if row["fieldCount"] <= 30:
            row.setdefault("fields", []).append([
                (prefix + key)[:160], _label(a[key]) if key in a else None,
                _label(b[key]) if key in b else None,
            ])


def compare(before, after):
    rows = []
    for old, new in _pairs(before, after):
        actual = new or old
        row = {"name": actual["name"], "draw": actual["draw"], "changes": []}
        if old and new:
            changes = [k for k in ("name", "transform", "geometry", "properties", "materials", "textures")
                       if old[k] != new[k]]
            row.update(status="modified" if changes else "unchanged", changes=changes)
            if "name" in changes:
                row["previousName"] = old["name"]
            if "properties" in changes:
                _fields(row, old["properties"], new["properties"])
            if "materials" in changes:
                a, b = old["parameters"], new["parameters"]
                for material in sorted(a.keys() & b.keys()):
                    _fields(row, a[material], b[material], material + " · ")
                row["assignmentChanged"] = old["materials"][1] != new["materials"][1]
            if "textures" in changes:
                a, b = old["packed"], new["packed"]
                row["contentChanged"] = [k for k in sorted(a.keys() & b.keys()) if a[k] != b[k]][:12]
                row["uvChanged"] = old["textures"][1] != new["textures"][1]
            for change, label in (("materials", "materialNames"), ("textures", "imageNames")):
                if change in changes:
                    row[label] = [old[label][:12], new[label][:12]]
        else:
            row["status"] = "added" if new else "removed"
        rows.append(row)
    return rows


def run(root):
    scene = (root / "scene.txt").read_text(encoding="utf-8")
    with (root / "triangles.bin").open("wb") as stream:
        before = _read(root / "base.blend", scene, stream)
        after = _read(root / "target.blend", scene, stream)
    result = {"rows": compare(before, after), "external": any(row["external"] for row in before + after)}
    (root / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    run(Path(sys.argv[-1]))
