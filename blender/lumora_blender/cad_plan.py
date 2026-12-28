"""Turn reviewed metric CAD evidence into editable meshes. No DWG or script execution."""
import math
import re
from uuid import uuid4
import unicodedata

import bpy
from mathutils import Vector, Matrix

from .link import LinkError
from . import cad_openings, cad_mep, cad_live, cad_live_geometry, cad_routing

ROUND = {"IfcPipeSegment", "IfcCableSegment", "IfcPipeFitting", "IfcPump", "IfcValve"}
RUN = ROUND | {"IfcDuctSegment", "IfcDuctFitting", "IfcCableCarrierSegment"}
SOLID = {"IfcStair", "IfcWall", "IfcSlab", "IfcFooting", "IfcBeam", "IfcColumn", "IfcBuildingElementProxy",
         "IfcDoor", "IfcWindow", "IfcOutlet", "IfcSwitchingDevice", "IfcElectricDistributionBoard",
         "IfcLightFixture", "IfcSanitaryTerminal", "IfcSpace", "IfcGridAxis"}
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


def _reviewed(item):
    # Rebuild the approved geometry from an allow-list. No caller-supplied cut
    # rectangles or connections may bypass the spatial checks.
    out = {key: item[key] for key in ("id", "layer", "category", "kind")}
    out["id"] = _label(out["id"])
    out["layer"] = _label(out["layer"])
    if not out["id"] or out["kind"] not in ("block", "path", "contour") or out["category"] not in RUN | SOLID:
        raise LinkError("CAD_INVALID")
    for key in ("attributes", "parameters", "distancesM", "structuralFields", "manufacturerFields"):
        values = item.get(key, {})
        if key in ("structuralFields", "manufacturerFields") and values is None:
            continue
        if not isinstance(values, dict) or len(values) > 512:
            raise LinkError("CAD_INVALID")
        out[key] = values
    points = [_point(p) for p in item["points"]]
    if not {"block": 1, "path": 2, "contour": 3}[out["kind"]] <= len(points) <= 2048:
        raise LinkError("CAD_INVALID")
    if out["kind"] == "block" and len(points) != 1:
        raise LinkError("CAD_INVALID")
    if out["category"] == "IfcSpace" and out["kind"] != "contour":
        raise LinkError("CAD_INVALID")
    if out["category"] == "IfcGridAxis" and (out["kind"] != "path" or len(points) != 2
            or abs(points[0][2] - points[1][2]) > .002 or math.dist(*points) < .1):
        raise LinkError("CAD_INVALID")
    for key in ("storey", "cadLabel"):
        if item.get(key) is not None:
            out[key] = _label(item[key]).strip()
    ports = item.get("ports") or []
    if not isinstance(ports, list) or len(ports) > 32:
        raise LinkError("CAD_INVALID")
    width = _number(item["width"], .001, 100)
    height = _number(item["height"], .001, 100)
    scale = _point(item.get("scale", [1, 1, 1]))
    depth = .08 if out["category"] in cad_openings.OPENINGS else width
    if out["kind"] == "block" and item.get("useDynamic"):
        names = ("ancho", "width", "diametro", "diameter", "longitud", "length")
        if out["category"] in ("IfcPump", "IfcValve"):
            names = ("diametro", "diameter", "dn")
        width = _distance(item, names, scale[0], width)
        height = _distance(item, ("alto", "altura", "height"), scale[2], height)
        depth = _distance(item, ("fondo", "profundidad", "espesor", "depth", "thickness"), scale[1], depth)
    if item.get("sectionDepth") is not None:
        if out["category"] != "IfcColumn" or out["kind"] != "block":
            raise LinkError("CAD_INVALID")
        depth = _number(item["sectionDepth"], .001, 100)
        width = _number(item["width"], .001, 100)
        height = _number(item["height"], .001, 100)
    if out["category"] == "IfcStair":
        n = item.get("risers")
        if (type(n) is not int or not 5 <= n <= 30 or out["kind"] != "path" or len(points) != 2
                or abs(points[0][2] - points[1][2]) > .002
                or not .20 <= math.dist(*points)/(n-1) <= .41):
            raise LinkError("CAD_INVALID")
        out["risers"] = n
    if item.get("cadHandles") is not None:
        handles = item["cadHandles"]
        if (not isinstance(handles, list) or not 2 <= len(handles) <= 30 or handles[0] != out["id"]
                or any(not isinstance(h, str) or not 1 <= len(h) <= 16
                       or not set(h) <= set("0123456789ABCDEF") for h in handles)
                or len(handles) != len(set(handles)) or item.get("packageId")):
            raise LinkError("CAD_INVALID")
        if out.get("risers") and len(handles) != out["risers"]:
            raise LinkError("CAD_INVALID")
        out["sourceHandles"] = ", ".join(handles)
    out.update(points=points, width=width, height=height, depth=depth, scale=scale,
               offset=_number(item["offset"], -100, 100), rotation=_number(item.get("rotation", 0)),
               block=_label(item.get("block", "")), dynamic=bool(item.get("dynamic")),
               centered=bool(item.get("centered")), ports=[_point(p) for p in ports],
               system=_label(item.get("system", "")))
    if item.get("xref") is not None:
        ref = item["xref"]
        if not isinstance(ref, dict) or item.get("packageId"):
            raise LinkError("CAD_INVALID")
        scope = _label(ref["instance"])
        handles = item.get("xrefHandles", [ref["handle"]])
        if (not re.fullmatch(r"[0-9A-F]{1,16}(?:/[0-9A-F]{1,16}){0,7}", scope)
                or not isinstance(handles, list) or not 1 <= len(handles) <= 30
                or any(not re.fullmatch("[0-9A-F]{1,16}", _label(h)) for h in handles)
                or len(set(handles)) != len(handles) or handles[0] != ref["handle"]):
            raise LinkError("CAD_INVALID")
        out.update(xrefScope=scope, xrefName=_label(ref["name"]), xrefHandles=", ".join(handles))
    if item.get("packageId"):
        # Keep the reviewed CAD-BIM identity separate from the DWG handles.
        from uuid import UUID
        out["packageId"] = str(UUID(str(item["packageId"])))
        out["revision"] = int(_number(item["revision"], 1, 2147483647))
        out["storey"] = _label(item["storey"])
        out["sourceHandles"] = ", ".join(_label(v) for v in item["sourceHandles"][:16])
        if item.get("hostId"):
            out["hostId"] = str(UUID(str(item["hostId"])))
    out["routing"] = cad_routing.options(item)
    return out


def _prepare(message, *, full_issues=None):
    try:
        raw = message.get("items")
        if not isinstance(raw, list) or not 0 < len(raw) <= 10000:
            raise LinkError("CAD_INVALID")
        if sum(len(o["points"]) for o in raw) > 80000:
            raise LinkError("CAD_INVALID")
        items = [_reviewed(o) for o in raw]
        if len({o["id"] for o in items}) != len(items):
            raise LinkError("CAD_INVALID")
        if any(item["routing"] for item in items) and not (
                message.get("connectMep", True) and message.get("autoUpdate", True)):
            raise LinkError("CAD_INVALID")
        tolerance = _number(message.get("toleranceMm", 20), 1, 100) / 1000
        issues = []
        if message.get("cutOpenings", True):
            cad_openings.resolve(items, tolerance, issues)
        links, networks, loose = cad_mep.resolve(items, tolerance, issues) if message.get("connectMep", True) else ([], 0, 0)
        if full_issues is not None:
            # Unconnected MEP ports remain editable warnings, as in the inspector.
            full_issues.update(str(uid).upper() for uid, reason in issues
                               if reason in {"host", "ambiguous", "overlap", "empty", "span", "crowded"})
        return items, links, cad_live.report(items, links, issues, networks, loose)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise LinkError("CAD_INVALID") from exc


def inspect(message):
    return _prepare(message)[2]


def _geometry(item, origin, units):
    kind, category = item["kind"], item["category"]
    width, height, offset = item["width"], item["height"], item["offset"]
    raw = item["points"]
    anchor = raw[0]
    position = [(anchor[i] - origin[i] + (offset if i == 2 else 0)) / units for i in range(3)]
    # Subtract survey coordinates in double precision before entering Blender's float space.
    points = [Vector([c - anchor[i] for i, c in enumerate(p)]) for p in raw]
    if kind == "contour" and (points[-1] - points[0]).length < 1e-6:
        points.pop()
    if len(points) < {"path": 2, "contour": 3, "block": 1}[kind]:
        raise LinkError("CAD_INVALID")
    verts, faces = [], []

    def prism(base, delta):
        n, i = len(base), len(verts)
        verts.extend(base)
        verts.extend(p + delta for p in base)
        faces.extend(cad_live_geometry.prism_faces(i, n))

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

    if category == "IfcStair":
        # Transverse lines mark risers. End the top riser with a short lip,
        # leaving any full landing to be modelled separately.
        n = item["risers"]
        axis = points[1].copy()
        axis.z = 0
        pitch = axis.length/(n-1)
        axis.normalize()
        up = Vector((0, 0, 1))
        side = up.cross(axis)
        profile = [-side*width/2]
        for i in range(n):
            front = axis*(i*pitch) - side*width/2 + up*(height*(i+1)/n)
            profile.extend((front, front + axis*(pitch if i < n-1 else .03)))
        profile.append(profile[-1]-up*height)
        prism(profile, side*width)
    elif (kind == "block" and category in {"IfcPump", "IfcValve"} and len(item["ports"]) == 2
            and math.dist(*item["ports"]) >= .005):
        # Use ordered CAD sockets instead of a vertical proxy at the insertion point.
        from .cad_fabrication import _body

        ends = [Vector([c - anchor[i] for i, c in enumerate(p)]) for p in item["ports"]]
        item["inline"] = "PUMP" if category == "IfcPump" else "VALVE"
        verts, faces = _body(*ends, width, width, item["inline"])
    elif kind == "block":
        scale = item["scale"]
        rotation = Matrix.Rotation(item["rotation"], 3, 'Z')
        depth = item["depth"]
        if category in ROUND:
            # A fitting's insertion elevation is its centre, as for the pipe axes.
            bottom = -height/2 if category in cad_mep.FITTINGS else 0
            segment(Vector((0, 0, bottom)), Vector((0, 0, bottom + height)))
        else:
            # Door/window insertion is often at the jamb rather than at the centre.
            shift = math.copysign(width / 2, scale[0]) if category in {"IfcDoor", "IfcWindow"} and not item["centered"] else 0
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
                box(0, -height/2 if category in cad_mep.FITTINGS else 0, width, height)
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
        for i, (p, q) in enumerate(zip(points, points[1:] + (points[:1] if kind == "contour" else []))):
            cuts = item.get("cuts", {}).get(i)
            if not cuts:
                segment(p, q)
                continue
            axis = (q-p).normalized()
            normal = Vector((-axis.y, axis.x, 0))
            length = math.dist(raw[i][:2], raw[(i+1) % len(raw)][:2])
            vertices, panels = cad_openings.cut_segment(length, width, height, cuts)
            first = len(verts)
            verts.extend(p + axis*x + normal*y + Vector((0, 0, z)) for x, y, z in vertices)
            faces.extend(tuple(first+j for j in panel) for panel in panels)
    if not faces:
        raise LinkError("CAD_INVALID")
    return position, [v / units for v in verts], faces


def revision(message):
    from . import cad_revision
    return cad_revision.handle(message)


def build(message, *, _stage=None, _first=False):
    if _stage is None and not _first and message.get("drawingId"):
        # Older panels may create a new drawing, never blindly append a revision.
        from . import cad_revision
        return cad_revision.first_import(message)

    if bpy.context.mode != "OBJECT":
        raise LinkError("CAD_INVALID")
    items, links, report = _prepare(message)
    origin = _point(message.get("origin", [0, 0, 0]))
    units = bpy.context.scene.unit_settings.scale_length or 1.
    title = _label(message.get("name", "AutoCAD"))
    level = _label(message.get("level", "")).strip()
    created, meshes, materials, collections = [], [], {}, {}
    root = bpy.data.collections.new("CAD · " + title)
    try:
        batch = _stage["batch"] if _stage is not None else uuid4().hex
        ports = cad_live.paired_ports(batch, links)
        linked = False
        warnings = dict(report["issues"])
        for order, item in enumerate(items):
            item["order"] = order
            location, vertices, faces = _geometry(item, origin, units)
            bypass=(_stage or {}).get("bypasses",{}).get(item["id"].upper())
            if bypass:
                from .cad_clearance import sweep
                shape=sweep(bypass,item["width"],None if item["category"]=="IfcPipeSegment" else item["height"])
                if not shape:
                    raise LinkError("CAD_INVALID")
                vertices,faces=shape
                vertices=[v/units for v in vertices]
                item["jointRings"]=list(range(len(bypass)))
            category = item["category"]
            layer, ident = _label(item["layer"]), _label(item["id"])
            block = _label(item.get("block", ""))
            name = f"{category[3:]} · {item.get('cadLabel') or block or layer} · {ident}"
            mesh = bpy.data.meshes.new(name)
            meshes.append(mesh)
            mesh.from_pydata(vertices, [], faces)
            if mesh.validate():
                raise LinkError("CAD_INVALID")
            mesh.update()
            obj = bpy.data.objects.new(name, mesh)
            created.append(obj)
            obj.location = location
            if category in {"IfcSpace", "IfcGridAxis"}:
                # Preserve editable model geometry without obscuring the occupied space.
                obj.display_type = 'WIRE'
                obj.hide_render = True
                obj.color = (.18, .77, .61, 1) if category == "IfcSpace" else (.99, .61, .12, 1)
                if category == "IfcSpace":
                    pts = item["points"]
                    x, y, _ = pts[0]
                    obj["CAD.AreaM2"] = abs(sum((p[0]-x)*(q[1]-y) - (q[0]-x)*(p[1]-y)
                                                for p, q in zip(pts, pts[1:] + pts[:1]))) / 2
            if item.get("cadLabel"):
                obj["CAD.Label"] = item["cadLabel"]
            obj["ifc_class"] = category
            obj["ifc_storey"] = level or item.get("storey") or f"Z {round(item['points'][0][2], 3):g} m"
            obj["CAD.Handle"], obj["CAD.Layer"], obj["CAD.Block"] = ident, layer, block
            if item.get("inline"):
                obj["CAD.MEP.Inline"] = item["inline"]
            obj["CAD.Drawing"] = _label(message.get("drawingId", ""))
            if item.get("sourceHandles"):
                obj["CAD.SourceHandles"] = item["sourceHandles"]
            if category == "IfcStair":
                obj["CAD.Risers"] = item["risers"]
                obj["CAD.RiseM"] = item["height"]/item["risers"]
                obj["CAD.TreadM"] = math.dist(*item["points"])/(item["risers"]-1)
            if item.get("packageId"):
                obj["CAD.Package"] = item["packageId"]
                obj["CAD.Revision"] = item["revision"]
                if item.get("hostId"):
                    obj["CAD.HostId"] = item["hostId"]
            if item.get("xrefScope"):
                obj["CAD.Xref.Instance"] = item["xrefScope"]
                obj["CAD.Xref.Name"] = item["xrefName"]
                obj["CAD.Xref.Handles"] = item["xrefHandles"]
            obj["CAD.Dynamic"] = bool(item.get("dynamic"))
            obj["CAD.OriginM"] = ", ".join(str(v) for v in origin)
            if "domain" in item or category in cad_openings.OPENINGS | {"IfcWall"}:
                anchor = item["points"][0]
                cad_live.attributes(obj, item, ports.get(ident, ()),
                                    lambda p: [(v-anchor[k]-(item["offset"] if k == 2 else 0))/units
                                               for k, v in enumerate(p)])
                if message.get("autoUpdate", True) and cad_live.eligible(item, message):
                    cad_live.bind(obj, item, batch, message, units, ports.get(ident, ()), origin)
                    linked = True
                    if ident in warnings:
                        obj[cad_live.ISSUE] = warnings[ident]
            for source in ("parameters", "attributes", "distancesM"):
                values = item.get(source, {})
                if not isinstance(values, dict) or len(values) > 512:
                    raise LinkError("CAD_INVALID")
                for key, v in values.items():
                    prop = f"CAD.{source}.{key}".encode()[:63].decode(errors="ignore")
                    obj[prop] = _label(v) if isinstance(v, str) else v if type(v) is bool else _number(v)
            if item.get("structuralFields"):
                from .structural_panel import CAD_FIELDS
                tags = item["structuralFields"]
                if not isinstance(tags, dict):
                    raise LinkError("CAD_INVALID")
                for key in set(CAD_FIELDS).intersection(tags):
                    val = _number(tags[key])
                    if not 0 <= val <= 10000:
                        raise LinkError("CAD_INVALID")
                    obj["CAD.Struct." + CAD_FIELDS[key]] = val
            if item.get("manufacturerFields"):
                from .ifc_technical import FIELDS
                tags = item["manufacturerFields"]
                if not isinstance(tags, dict):
                    raise LinkError("CAD_INVALID")
                for key in set.union(*FIELDS.values()).intersection(tags):
                    obj["CAD.IFC." + key] = _label(tags[key])
            if category not in materials:
                mat = materials[category] = bpy.data.materials.new("CAD · " + category[3:])
                mat.diffuse_color = (*COLORS.get(category, (.27, .53, .51)), 1)
            mesh.materials.append(materials[category])
            if layer not in collections:
                collections[layer] = bpy.data.collections.new(layer)
                root.children.link(collections[layer])
            collections[layer].objects.link(obj)
        if _stage is not None:
            _stage.update(objects=created, root=root, children=list(collections.values()),
                          materials=list(materials.values()), linked=linked)
            return report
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
    if any(item["routing"] for item in items):
        report = cad_live.refresh({"batch": batch})
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Levantar plano AutoCAD")
    return {"count": len(created), "collection": root.name, "batch": batch if linked else None,
            "stretchMep": bool(linked and message.get("connectMep", True) and message.get("stretchMep", True)), **report}


def relink(message):
    """Attach original CAD evidence to an existing import without replacing any object."""
    active = bpy.context.active_object
    if (bpy.context.mode != "OBJECT" or not active or not active.select_get()
            or active.get("CAD.Drawing") != message.get("drawingId")):
        raise LinkError("CAD_SELECT_PLAN")
    roots = [root for root in bpy.context.scene.collection.children
             if root.name.startswith("CAD · ") and active.name in root.all_objects]
    if len(roots) != 1:
        raise LinkError("CAD_SELECT_PLAN")
    root = roots[0]
    items, _, _ = _prepare(message)
    units = bpy.context.scene.unit_settings.scale_length or 1.
    objects = {}
    for obj in root.all_objects:
        if "CAD.Handle" not in obj:
            continue
        if obj["CAD.Handle"] in objects or cad_live.BATCH in obj:
            raise LinkError("CAD_PLAN_MISMATCH")
        objects[obj["CAD.Handle"]] = obj
    if objects.keys() != {item["id"] for item in items}:
        raise LinkError("CAD_PLAN_MISMATCH")

    # Older files did not store the wall axes or unconnected sockets. Verify
    # original local geometry first. Object-level moves and renames are safe.
    targets = []
    for order, item in enumerate(items):
        if not cad_live.eligible(item, message):
            continue
        obj = objects[item["id"]]
        if (obj.type != 'MESH' or obj.library or obj.get("CAD.Drawing") != message["drawingId"]
                or obj.get("ifc_class") != item["category"] or obj.get("CAD.Layer") != item["layer"]):
            raise LinkError("CAD_PLAN_MISMATCH")
        _, vertices, faces = _geometry(item, (0,0,0), units)
        mesh = obj.data
        if (len(mesh.vertices) != len(vertices) or len(mesh.polygons) != len(faces)
                or any((v.co-co).length * units > .00001 for v, co in zip(mesh.vertices, vertices))
                or any(tuple(p.vertices) != tuple(face) for p, face in zip(mesh.polygons, faces))):
            raise LinkError("CAD_PLAN_MISMATCH")
        item["order"] = order
        targets.append((obj, item))
    if not targets:
        raise LinkError("CAD_PLAN_MISMATCH")
    batch = uuid4().hex
    for obj, item in targets:
        cad_live.bind(obj, dict(item, routing=None), batch, message, units)
    # Discover actual sockets after any object-level moves before routing.
    if any(item["routing"] for obj,item in targets):
        cad_live.refresh({"batch": batch})
        for obj, item in targets:
            if item["routing"]:
                cad_live.configure(obj, item["routing"])
    result = cad_live.refresh({"batch": batch})
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Vincular planta AutoCAD")
    return dict(result, count=len(targets), batch=batch, collection=root.name,
                stretchMep=bool(message.get("connectMep", True) and message.get("stretchMep", True)))
