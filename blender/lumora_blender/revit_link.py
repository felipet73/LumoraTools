"""Explicit, local model transfers. Only data is accepted on the Blender main thread."""

import base64
import binascii
import json
import tempfile
import time
import math
from uuid import uuid4

import bpy
from mathutils import Vector

from . import bim
from .link import LinkError

FORMAT = "lumora-mesh/1"
IDENTITY = "_lumora_revit_id"
MAX_ELEMENTS = 5000
MAX_VERTICES = 300000
MAX_FACES = 500000


def _check(ok):
    if not ok:
        raise LinkError("REVIT_INVALID")


def _validate(message, *, single=False):
    _check(message.get("format") == FORMAT and message.get("units") == "m")
    items = message.get("elements")
    _check(isinstance(items, list) and items)
    ids = set()
    nv = nf = 0
    for item in items:
        _check(isinstance(item, dict))
        for k in ("id", "name", "category", "level"):
            value = item.get(k)
            _check(isinstance(value, str) and 0 < len(value) <= 256 and "\0" not in value)
        _check(item["id"] not in ids)
        ids.add(item["id"])
        vertices, faces = item.get("vertices"), item.get("faces")
        _check(isinstance(vertices, list) and isinstance(faces, list) and faces)
        nv += len(vertices)
        nf += len(faces)
        if single:
            if len(items) != 1 or nv > 1500000 or nf > 2500000:
                raise LinkError("REVIT_PIECE_LIMIT")
        elif nv > MAX_VERTICES or nf > MAX_FACES or len(items) > MAX_ELEMENTS:
            raise LinkError("REVIT_LIMIT")
        for p in vertices:
            _check(
                isinstance(p, list)
                and len(p) == 3
                and all(type(x) in (float, int) and -100000 <= x <= 100000 for x in p)
            )
        for face in faces:
            _check(
                isinstance(face, list)
                and len(face) == 3
                and all(type(i) is int and 0 <= i < len(vertices) for i in face)
                and len(set(face)) == 3
            )
        color = item.get("color")
        _check(
            isinstance(color, list)
            and len(color) == 3
            and all(type(x) is int and 0 <= x <= 255 for x in color)
        )
        props = item.get("properties")
        _check(
            isinstance(props, dict)
            and len(props) <= 64
            and all(
                0 < len(k.encode()) <= 63
                and not k.startswith("_")
                and "\0" not in k
                and isinstance(v, str)
                and len(v) <= 512
                and "\0" not in v
                for k, v in props.items()
            )
        )
    return items


def receive(message):
    return _publish(_validate(message))


def _publish(items):
    ctx = bpy.context
    if ctx.mode != "OBJECT":
        raise LinkError("REVIT_OBJECT_MODE")
    scale = ctx.scene.unit_settings.scale_length or 1
    collection = bpy.data.collections.new("Revit · Lumora")
    meshes, materials = [], {}
    try:
        for it in items:
            mesh = bpy.data.meshes.new(it["name"])
            meshes.append(mesh)
            origin = Vector(it["vertices"][0])
            mesh.from_pydata([(Vector(v) - origin) / scale for v in it["vertices"]], [], it["faces"])
            if mesh.validate() or not mesh.polygons:
                raise LinkError("REVIT_INVALID")
            mesh.update()
            obj = bpy.data.objects.new(it["name"], mesh)
            collection.objects.link(obj)
            obj.location = origin / scale
            color = tuple(it["color"])
            if color not in materials:
                mat = materials[color] = bpy.data.materials.new("Revit · #%02X%02X%02X" % color)
                mat.diffuse_color = (*((x / 255) ** 2.2 for x in color), 1)
            mesh.materials.append(materials[color])
            for k, v in it["properties"].items():
                obj[k] = v
            obj[IDENTITY] = it["id"]
            obj["ifc_class"], obj["ifc_storey"] = it["category"], it["level"]
        ctx.scene.collection.children.link(collection)
    except Exception:
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)
        for mesh in meshes:
            bpy.data.meshes.remove(mesh)
        for mat in materials.values():
            bpy.data.materials.remove(mat)
        raise
    ctx.view_layer.update()
    for obj in ctx.selected_objects:
        obj.select_set(False)
    for obj in collection.objects:
        obj.select_set(True)
    ctx.view_layer.objects.active = collection.objects[0]
    return {"count": len(meshes), "collection": collection.name}


# One anonymous, bounded spool per local link. No partial collection is
# attached to the active scene until the sender confirms the whole stream.
_transfer = None
BLOCK = 4 * 1024**2
LINE = 160 * 1024**2
LIMIT = 2 * 1024**3


def reset():
    global _transfer
    if _transfer is not None:
        _transfer["file"].close()
        _transfer = None


def expire():
    if _transfer is not None and time.monotonic() - _transfer["last"] > 300:
        reset()


def _pieces(stream, count):
    ids = set()
    stream.seek(0)
    while line := stream.readline(LINE + 1):
        if len(line) > LINE or not line.endswith(b"\n") or len(ids) >= count:
            raise LinkError("REVIT_SEQUENCE")
        try:
            item = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise LinkError("REVIT_INVALID") from exc
        _validate(dict(format=FORMAT, units="m", elements=[item]), single=True)
        if item["id"] in ids:
            raise LinkError("REVIT_DUPLICATE")
        ids.add(item["id"])
        yield item
    if len(ids) != count:
        raise LinkError("REVIT_SEQUENCE")


def batch(message):
    global _transfer
    expire()
    b = message.get("batch")
    _check(message.get("format") == FORMAT and message.get("units") == "m" and isinstance(b, dict))
    key, index, op = b.get("transfer"), b.get("index"), b.get("op")
    _check(isinstance(key, str) and len(key) == 32 and type(index) is int and index >= 0)
    if _transfer is not None and _transfer["key"] != key:
        raise LinkError("REVIT_BUSY")
    if op == "abort":
        reset()
        return {"aborted": True}
    try:
        scene = bpy.context.scene
        if bpy.context.mode != "OBJECT":
            raise LinkError("REVIT_OBJECT_MODE")
        if _transfer is None and op == "append" and index == 0:
            _transfer = dict(
                key=key,
                index=0,
                scene=scene,
                scale=scene.unit_settings.scale_length,
                last=time.monotonic(),
                file=tempfile.TemporaryFile(),
            )
        t = _transfer
        if (
            not t
            or t["index"] != index
            or t["scene"] != scene
            or t["scale"] != scene.unit_settings.scale_length
            or type(b.get("bytes")) is not int
            or b["bytes"] != t["file"].tell()
        ):
            raise LinkError("REVIT_SEQUENCE")
        stream = t["file"]
        if op == "append":
            data = b.get("data")
            _check(isinstance(data, str) and 0 < len(data) <= 4 * ((BLOCK + 2) // 3))
            try:
                raw = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise LinkError("REVIT_INVALID") from exc
            if len(raw) > BLOCK or stream.tell() + len(raw) > LIMIT:
                raise LinkError("REVIT_TRANSFER_LIMIT")
            stream.write(raw)
            t["index"] += 1
            t["last"] = time.monotonic()
            return {"bytes": stream.tell()}
        _check(op == "commit" and type(b.get("count")) is int and 1 <= b["count"] <= 100000)
        try:
            return _publish(_pieces(stream, b["count"]))
        finally:
            reset()
    except OSError as exc:
        reset()
        raise LinkError("REVIT_STORAGE") from exc
    except Exception:
        reset()
        raise


def send(message):
    ctx = bpy.context
    if ctx.mode != "OBJECT":
        raise LinkError("REVIT_OBJECT_MODE")
    _check(type(message.get("selected")) is bool)
    candidates = ctx.selected_objects if message["selected"] else ctx.visible_objects
    scale = ctx.scene.unit_settings.scale_length or 1
    graph = ctx.evaluated_depsgraph_get()
    elements = []
    # Blender duplicates copy custom properties. Keep the identity on the
    # original and give each copy its own key even on a selection-only pull.
    owners = {}
    for existing in ctx.scene.objects:
        if isinstance(existing.get(IDENTITY), str):
            owners.setdefault(existing[IDENTITY], existing)
    nv = nf = 0
    for obj in candidates:
        if obj.type not in {"MESH", "CURVE", "FONT", "SURFACE"}:
            continue
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            if not mesh.loop_triangles:
                continue
            nv += len(mesh.vertices)
            nf += len(mesh.loop_triangles)
            if nv > MAX_VERTICES or nf > MAX_FACES or len(elements) >= MAX_ELEMENTS:
                raise LinkError("REVIT_LIMIT")
            mw = evaluated.matrix_world
            vertices = [[round(x * scale, 7) for x in mw @ v.co] for v in mesh.vertices]
            flip = mw.to_3x3().determinant() < 0
            faces = [list(t.vertices)[:: -1 if flip else 1] for t in mesh.loop_triangles]
        finally:
            evaluated.to_mesh_clear()
        identity = obj.get(IDENTITY)
        if not identity or owners.get(identity) != obj:
            identity = "blend-" + uuid4().hex
            if not obj.library:
                obj[IDENTITY] = identity
        category, level = bim.metadata(obj)
        mat = obj.active_material
        color = (
            [round(255 * min(1, max(0, x)) ** (1 / 2.2)) for x in mat.diffuse_color[:3]] if mat else [185] * 3
        )
        props = {
            k: str(v)[:512]
            for k, v in bim.properties(obj).items()
            if 0 < len(k.encode()) <= 63
            and not k.startswith("_")
            and (not isinstance(v, float) or math.isfinite(v))
        }
        from . import technical, ifc_technical, structural_panel

        if sheet := technical.stored(obj):
            # Keep the transfer limit. Send a brief identification, never inspection evidence.
            info = ifc_technical.groups(sheet)
            short = {
                "LM.Spec.Code": sheet["spec"]["code"],
                "LM.Spec.Title": sheet["spec"]["title"],
                "LM.Spec.Discipline": sheet["discipline"],
            }
            for group in ifc_technical.FIELDS:
                short.update({"LM.IFC." + k: v for k, v in info.get(group, {}).items()})
            props = {**props, **short}
        # Place current structural warnings before the generic 64-field cutoff.
        current = {k: str(v)[:512] for k, v in structural_panel.properties(obj).items()}
        props = {**current, **{k: v for k, v in props.items() if not k.startswith(structural_panel.PREFIX)}}
        elements.append(
            dict(
                id=identity,
                name=obj.name,
                category=category,
                level=level,
                vertices=vertices,
                faces=faces,
                color=color,
                properties=dict(list(props.items())[:64]),
                section=_section(obj, category, vertices),
                fitting=_fitting(obj, category, scale),
            )
        )
    if not elements:
        raise LinkError("REVIT_EMPTY")
    result = dict(format=FORMAT, units="m", elements=elements)
    _validate(result)
    return result


def _section(obj, category, vertices):
    """Recover the two end sections of a straight MEP run in evaluated world metres.

    Do not replace an elbow, offset, taper, distorted or incomplete ring by
    the line between its ports. A missing descriptor retains the mesh.
    """
    if category not in ("IfcPipeSegment", "IfcDuctSegment", "IfcPump", "IfcValve", "IfcTank"):
        return None
    guard = obj.get("LM.Guard.Device") if obj.get("LM.Guard.Part") == "BODY" else None
    equipment = category in ("IfcPump", "IfcValve", "IfcTank")
    if (
        equipment
        and not guard
        and obj.get("CAD.MEP.Inline", obj.get("CAD.MEP.Part")) not in ("PUMP", "VALVE")
    ):
        return None
    if len(vertices) > 2048 or len(vertices) < 8:
        return None
    pts = list(map(Vector, vertices))

    def center(ring):
        return sum(ring, Vector()) / len(ring)

    if equipment:
        if len(pts) % 16 or len(pts) < 48:
            return None
        start, end = center(pts[:16]), center(pts[-16:])
        axis = (end - start).normalized()
        profile = []
        for i in range(0, len(pts), 16):
            ring = pts[i : i + 16]
            distance = (center(ring) - start).dot(axis)
            c = start + distance * axis
            radius = (ring[0] - c).length
            if any(abs((p - c).length - radius) > 0.0001 or abs((p - c).dot(axis)) > 0.0001 for p in ring):
                return None
            profile.append([round(distance, 6), round(radius, 6)])
        if (end - start).length < 0.005:
            return None
        from .cad_water import PUMP

        reverse = category == "IfcPump" and json.loads(obj.get(PUMP, "{}")).get("reverse") is True
        return dict(
            start=list(start),
            end=list(end),
            width=profile[0][1] * 2,
            height=0,
            profile=profile,
            reverse=reverse,
            protection=dict(
                kind=guard,
                liters=obj.get("LM.Guard.CapacityL", 0),
                precharge=obj.get("LM.Guard.PrechargeBar", 0),
                setting=obj.get("LM.Guard.SettingBar", 0),
                outDn=obj.get("LM.Guard.ExhaustDNmm", 0),
            )
            if guard
            else None,
        )
    # Plane normals of cap triangles also work for ordinary Blender cylinders
    # whose vertices are interleaved instead of ordered by ring.
    if len(pts) % 2:
        return None
    n = len(pts) // 2
    if (category == "IfcPipeSegment" and n < 8) or (category == "IfcDuctSegment" and n != 4):
        return None
    candidates = [center(pts[n:]) - center(pts[:n])]
    if n >= 8:
        for i in range(min(len(pts) - 2, 8)):
            candidates.append((pts[i + 1] - pts[i]).cross(pts[i + 2] - pts[i]))
        # In a cylinder an axial edge can also give the axis directly.
        candidates.extend(p - pts[0] for p in pts[1:5])
    for axis in candidates:
        if not axis.length:
            continue
        axis.normalize()
        projected = sorted(((p - pts[0]).dot(axis), i) for i, p in enumerate(pts))
        if (
            projected[-1][0] - projected[0][0] < 0.005
            or projected[n - 1][0] - projected[0][0] > 0.0001
            or projected[-1][0] - projected[n][0] > 0.0001
        ):
            continue
        lo = [pts[i] for _, i in projected[:n]]
        hi = [pts[i] for _, i in projected[n:]]
        a, b = center(lo), center(hi)
        if (b - a).cross(axis).length > 0.0001:
            continue
        offsets = [p - a for p in lo] + [p - b for p in hi]
        if category == "IfcPipeSegment":
            r = offsets[0].length
            if r < 0.0005 or any(abs(p.length - r) > 0.0001 for p in offsets):
                continue
            width, height = 2 * r, 0
        else:
            side = Vector((0, 0, 1)).cross(axis)
            if side.length < 1e-5:
                side = Vector((1, 0, 0))
            side.normalize()
            up = axis.cross(side)
            width, height = 2 * abs(offsets[0].dot(side)), 2 * abs(offsets[0].dot(up))
            if min(width, height) < 0.001 or any(
                abs(2 * abs(p.dot(side)) - width) > 0.0001 or abs(2 * abs(p.dot(up)) - height) > 0.0001
                for p in offsets
            ):
                continue
        return dict(
            start=list(a),
            end=list(b),
            width=width,
            height=height,
            branchOf=obj.get("LM.Guard.Host") if obj.get("LM.Guard.Part") == "BRANCH" else None,
        )
    return None


def _fitting(obj, category, scale):
    from . import cad_live, cad_live_geometry

    part = obj.get("CAD.MEP.Part")
    if (
        category not in ("IfcPipeFitting", "IfcDuctFitting")
        or part not in ("TEE", "BEND", "REDUCER")
        or obj.modifiers
    ):
        return None
    data = json.loads(obj.get(cad_live.SOURCE, "{}"))
    if data.get("kind") != "block" or data.get("category") != category:
        return None
    result = cad_live_geometry.run(obj, data, scale)
    if not result or len(result["ports"]) != (3 if part == "TEE" else 2):
        return None
    return dict(kind=part, ports=result["ports"])
