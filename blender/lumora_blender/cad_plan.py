"""Turn reviewed metric CAD evidence into editable meshes. No DWG or script execution."""
import math
import unicodedata

import bpy
from mathutils import Vector, Matrix

from .link import LinkError

ROUND = {"IfcPipeSegment", "IfcCableSegment", "IfcPipeFitting", "IfcValve"}
RUN = ROUND | {"IfcDuctSegment", "IfcDuctFitting", "IfcCableCarrierSegment"}
SOLID = {"IfcWall", "IfcSlab", "IfcFooting", "IfcBeam", "IfcColumn", "IfcBuildingElementProxy",
         "IfcDoor", "IfcWindow", "IfcOutlet", "IfcSwitchingDevice", "IfcElectricDistributionBoard",
         "IfcLightFixture", "IfcSanitaryTerminal"}
COLORS = {"IfcPipeSegment": (.05, .35, .65), "IfcCableSegment": (.9, .35, .04),
          "IfcColumn": (.38, .44, .52), "IfcWall": (.8, .77, .69), "IfcBeam": (.32, .37, .45),
          "IfcDoor": (.45, .19, .08), "IfcWindow": (.28, .62, .8), "IfcSlab": (.45, .47, .52)}


def _number(v, low=-1e9, high=1e9):
    if type(v) not in (int, float) or not low <= v <= high:
        raise LinkError("CAD_INVALID")
    return float(v)


def _point(p):
    if not isinstance(p, list) or len(p) != 3:
        raise LinkError("CAD_INVALID")
    return tuple(_number(c) for c in p)


def _label(value):
    if not isinstance(value, str) or len(value) > 1024 or "\0" in value:
        raise LinkError("CAD_INVALID")
    return value[:255]


def _distance(item, names, scale, fallback):
    for key, value in item.get("distancesM", {}).items():
        name = unicodedata.normalize("NFD", key.lower().strip()).encode("ascii", "ignore").decode()
        if name in names and type(value) in (float, int) and .001 <= value * abs(scale) <= 100:
            return value * abs(scale)
    return fallback


def _geometry(item, origin, units):
    kind, category = item.get("kind"), item.get("category")
    if kind not in ("block", "path", "contour") or category not in RUN | SOLID:
        raise LinkError("CAD_INVALID")
    width = _number(item.get("width"), .001, 100)
    height = _number(item.get("height"), .001, 100)
    offset = _number(item.get("offset"), -100, 100)
    raw = item["points"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 2048:
        raise LinkError("CAD_INVALID")
    anchor = _point(raw[0])
    position = [(anchor[i] - origin[i] + (offset if i == 2 else 0)) / units for i in range(3)]
    # Subtract survey coordinates in double precision before entering Blender's float space.
    points = [Vector([c - anchor[i] for i, c in enumerate(_point(p))]) for p in raw]
    if kind == "contour" and (points[-1] - points[0]).length < 1e-6:
        points.pop()
    if len(points) < {"path": 2, "contour": 3, "block": 1}[kind]:
        raise LinkError("CAD_INVALID")
    verts, faces = [], []

    def prism(base, delta):
        n, i = len(base), len(verts)
        verts.extend(base)
        verts.extend(p + delta for p in base)
        faces.append(tuple(range(i + n - 1, i - 1, -1)))
        faces.append(tuple(range(i + n, i + n * 2)))
        for a in range(n):
            b = (a + 1) % n
            faces.append((i + a, i + b, i + b + n, i + a + n))

    def segment(p, q):
        delta = q - p
        if delta.length < .00001:
            return
        tangent = delta.normalized()
        side = Vector((0, 0, 1)).cross(tangent)
        if side.length < 1e-5:
            side = Vector((1, 0, 0))
        side.normalize()
        up = tangent.cross(side)
        if category in ROUND:
            ring = [p + width / 2 * (side * math.cos(i * math.pi / 8) + up * math.sin(i * math.pi / 8))
                    for i in range(16)]
        else:
            center = p if category in RUN else p + up * (height / 2)
            ring = [center + side * (x * width / 2) + up * (y * height / 2)
                    for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        prism(ring, delta)

    if kind == "block":
        scale = _point(item.get("scale", [1, 1, 1]))
        rotation = Matrix.Rotation(_number(item.get("rotation", 0)), 3, 'Z')
        depth = .08 if category in {"IfcDoor", "IfcWindow"} else width
        if item.get("useDynamic"):
            width = _distance(item, ("ancho", "width", "diametro", "diameter", "longitud", "length"), scale[0], width)
            height = _distance(item, ("alto", "altura", "height"), scale[2], height)
            depth = _distance(item, ("fondo", "profundidad", "espesor", "depth", "thickness"), scale[1], depth)
        if category in ROUND:
            segment(Vector(), Vector((0, 0, height)))
        else:
            # Door/window insertion is often at the jamb rather than at the centre.
            shift = math.copysign(width / 2, scale[0]) if category in {"IfcDoor", "IfcWindow"} else 0
            def box(x, z, w, h):
                prism([rotation @ Vector((shift + x + u * w / 2, v * depth / 2, z))
                       for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))], Vector((0, 0, h)))
            if category in {"IfcWindow", "IfcDoor"}:
                t = min(.06, width / 4, height / 4)
                for sign in (-1, 1):
                    box(sign * (width - t) / 2, 0, t, height)
                box(0, height - t, width - 2 * t, t)
                if category == "IfcWindow":
                    box(0, 0, width - 2 * t, t)
            else:
                box(0, 0, width, height)
    elif kind == "contour" and category not in RUN | {"IfcWall", "IfcBeam"}:
        if max(abs(v.z) for v in points) > .005:
            raise LinkError("CAD_INVALID")
        area = sum(p.x * q.y - p.y * q.x for p, q in zip(points, points[1:] + points[:1]))
        if abs(area) < 1e-8:
            raise LinkError("CAD_INVALID")
        prism(points if area > 0 else points[::-1], Vector((0, 0, height)))
    else:
        if category == "IfcSlab":
            raise LinkError("CAD_INVALID")
        for p, q in zip(points, points[1:] + (points[:1] if kind == "contour" else [])):
            segment(p, q)
    if not faces:
        raise LinkError("CAD_INVALID")
    return position, [v / units for v in verts], faces


def build(message):
    items = message.get("items")
    if not isinstance(items, list) or not 0 < len(items) <= 10000 or bpy.context.mode != "OBJECT":
        raise LinkError("CAD_INVALID")
    origin = _point(message.get("origin", [0, 0, 0]))
    units = bpy.context.scene.unit_settings.scale_length or 1.
    title = _label(message.get("name", "AutoCAD"))
    level = _label(message.get("level", "")).strip()
    created, meshes, materials, collections = [], [], {}, {}
    root = bpy.data.collections.new("CAD · " + title)
    try:
        total = 0
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("points"), list):
                raise LinkError("CAD_INVALID")
            total += len(item["points"])
            if total > 80000:
                raise LinkError("CAD_INVALID")
            location, vertices, faces = _geometry(item, origin, units)
            category = item["category"]
            layer, ident = _label(item["layer"]), _label(item["id"])
            block = _label(item.get("block", ""))
            name = f"{category[3:]} · {block or layer} · {ident}"
            mesh = bpy.data.meshes.new(name)
            meshes.append(mesh)
            mesh.from_pydata(vertices, [], faces)
            if mesh.validate():
                raise LinkError("CAD_INVALID")
            mesh.update()
            obj = bpy.data.objects.new(name, mesh)
            created.append(obj)
            obj.location = location
            obj["ifc_class"] = category
            obj["ifc_storey"] = level or f"Z {round(item['points'][0][2], 3):g} m"
            obj["CAD.Handle"], obj["CAD.Layer"], obj["CAD.Block"] = ident, layer, block
            obj["CAD.Drawing"] = _label(message.get("drawingId", ""))
            obj["CAD.Dynamic"] = bool(item.get("dynamic"))
            obj["CAD.OriginM"] = ", ".join(str(v) for v in origin)
            for source in ("parameters", "attributes", "distancesM"):
                values = item.get(source, {})
                if not isinstance(values, dict) or len(values) > 512:
                    raise LinkError("CAD_INVALID")
                for key, v in values.items():
                    prop = f"CAD.{source}.{key}".encode()[:63].decode(errors="ignore")
                    obj[prop] = _label(v) if isinstance(v, str) else v if type(v) is bool else _number(v)
            if category not in materials:
                mat = materials[category] = bpy.data.materials.new("CAD · " + category[3:])
                mat.diffuse_color = (*COLORS.get(category, (.27, .53, .51)), 1)
            mesh.materials.append(materials[category])
            if layer not in collections:
                collections[layer] = bpy.data.collections.new(layer)
                root.children.link(collections[layer])
            collections[layer].objects.link(obj)
        bpy.context.scene.collection.children.link(root)
    except Exception as exc:
        for obj in created:
            bpy.data.objects.remove(obj, do_unlink=True)
        for data in meshes:
            bpy.data.meshes.remove(data)
        for mat in materials.values():
            bpy.data.materials.remove(mat)
        for collection in collections.values():
            bpy.data.collections.remove(collection)
        bpy.data.collections.remove(root)
        raise LinkError("CAD_INVALID") from exc
    bpy.context.view_layer.update()
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Levantar plano AutoCAD")
    return {"count": len(created), "collection": root.name}
