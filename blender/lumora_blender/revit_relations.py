"""Native Revit anchors in metres. Never infer connectivity from close meshes."""
import json
import math
from array import array
from hashlib import sha256

from .link import LinkError
from . import revit_preview as preview

KEY = "_lumora_revit_relations"
LABELS = {"door": "Puerta", "window": "Ventana", "beam": "Viga", "column": "Columna",
          "network": "Red MEP", "wall": "Muro"}
TOL = 1e-4


def validate(r, owner):
    def key(k):
        return isinstance(k, str) and 0 < len(k) <= 256 and "\0" not in k

    def point(v):
        return isinstance(v, list) and len(v) == 3 and all(
            type(x) in (float, int) and -100000 <= x <= 100000 for x in v)

    def port_id(n):
        return type(n) is int and 0 <= n <= 2147483647

    def check(ok):
        if not ok:
            raise LinkError("REVIT_INVALID")

    check(isinstance(r, dict) and isinstance(r.get("kind"), str) and r["kind"] in LABELS)
    check(key(r.get("typeId")) and point(r.get("start")))
    for name in ("levelId", "topLevelId", "hostId", "hostRevision", "orientation", "typeRevision", "wallUniqueId"):
        check(r.get(name) is None or key(r[name]))
    for name in ("end", "delta", "endDelta"):
        check(r.get(name) is None or point(r[name]))
    check(r.get("hostId") != owner and (r["kind"] not in ("door", "window") or r.get("hostId")))
    check(r["kind"] not in ("beam", "column") or r.get("end"))
    links, ports = r.get("links"), r.get("ports")
    check(isinstance(links, list) and len(links) <= 4096 and all(key(k) and k != owner for k in links)
          and len(links) == len(set(links)))
    check(isinstance(ports, list) and len(ports) <= 4096)
    seen = set()
    for p in ports:
        check(isinstance(p, dict) and port_id(p.get("id")) and p["id"] not in seen and point(p.get("point")))
        seen.add(p["id"])
        peer = p.get("peerId")
        check((peer is None and p.get("peerPort") is None) or
              (key(peer) and peer != owner and port_id(p.get("peerPort"))))
        check(p.get("systemId") is None or key(p["systemId"]))
    check((r["kind"] == "network") == bool(ports))
    check(r.get("role") in (None, "run", "fitting"))
    if r.get("role"):
        check(r["kind"] == "network")
    if r.get("role") == "run":
        check(len(ports) == 2 and r.get("end") and math.dist(r["start"], r["end"]) > .003)
        check(r["start"] == ports[0]["point"] and r["end"] == ports[1]["point"])
    if r.get("runSize") is not None:
        size = r["runSize"]
        check(r.get("role") == "run" and isinstance(size, list) and len(size) == 2 and
              all(type(x) in (int, float) and 0 <= x <= 100 for x in size) and size[0] >= .0001
              and point(r.get("runUp")) and abs(math.hypot(*r["runUp"]) - 1) < TOL)
    if r.get("route") is not None:
        check(r.get("runSize") and isinstance(r["route"], list) and len(r["route"]) in (4, 6)
              and all(point(v) for v in r["route"]))
    if r.get("normal") is not None:
        check(r["kind"] == "wall" and point(r["normal"]))
    h = r.get("rehost")
    if h is not None:
        check(isinstance(h, dict) and r["kind"] in ("door", "window") and h.get("id") != r.get("hostId"))
        check(all(key(h.get(k)) for k in ("id", "uniqueId", "revision")))
        check(type(h.get("turn")) in (int, float) and abs(h["turn"]) <= math.pi + 1e-6)



def related(r):
    if not r:
        return ()
    return tuple(dict.fromkeys([*r["links"], *([r["rehost"]["id"]] if r.get("rehost") else []), *([r["hostId"]] if r.get("hostId") else []),
                               *(p["peerId"] for p in r["ports"] if p.get("peerId"))]))


def mesh_digest(mesh):
    digest = sha256()
    for seq, field, size, kind in ((mesh.vertices, "co", 3, "f"), (mesh.loops, "vertex_index", 1, "i"),
                                   (mesh.polygons, "loop_total", 1, "i")):
        buf = array(kind, [0]) * (size * len(seq))
        seq.foreach_get(field, buf)
        digest.update(buf)
    return digest


def store(item, mesh, origin, scale):
    if not item.get("relations"):
        return ""
    return json.dumps(dict(base=item["relations"], origin=list(origin), scale=scale,
                           mesh=mesh_digest(mesh).hexdigest()), separators=(",", ":"))


def read(obj):
    if not obj or not obj.get(KEY):
        return None
    try:
        data = json.loads(obj[KEY])
        validate(data["base"], obj.get("_lumora_revit_id"))
        if "rehost" in data:
            validate(dict(data["base"], rehost=data["rehost"]), obj.get("_lumora_revit_id"))
        if "stretch" in data:
            a, b = data["stretch"]
            validate(dict(data["base"], delta=a, endDelta=b), obj.get("_lumora_revit_id"))
            if data["base"].get("role") != "run" or not a or not b:
                raise LinkError("REVIT_INVALID")
        return data
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise LinkError("REVIT_INVALID") from exc


def export(obj, matrix, scale):
    data = read(obj)
    if not data:
        return None
    # A missing delta tells Revit to protect this instance. Returning the
    # baseline even for unsupported edits prevents a generic mesh fallback.
    r = dict(data["base"], delta=None, endDelta=None)
    if (obj.type != "MESH" or obj.modifiers or obj.data.shape_keys or obj.parent or obj.constraints
            or obj.animation_data or not preview.intact(obj.data)
            or mesh_digest(preview.original(obj.data)).hexdigest() != data.get("mesh")
            or scale != data.get("scale")):
        return r
    # Use the original Blender origin for differences, not the tessellated
    # bounding box. Revit insertion points are often outside the mesh.
    origin = data["origin"]
    linear = [[matrix[i][j] - int(i == j) for j in range(3)] for i in range(3)]
    if "rehost" in data:
        h = data["rehost"]
        c, s = math.cos(h["turn"]), math.sin(h["turn"])
        expected = ((c, -s, 0), (s, c, 0), (0, 0, 1))
        if any(abs(matrix[i][j] - expected[i][j]) > 1e-6 for i in range(3) for j in range(3)):
            return r
        r["rehost"] = h
    elif any(abs(x) > 1e-6 for row in linear for x in row):
        if r["kind"] not in ("column", "beam") or r["links"] or r.get("hostId"):
            return r
        direction = [b - a for a, b in zip(r["start"], r["end"])]
        axis = max(range(3), key=lambda i: abs(direction[i]))
        if (any(abs(d) > TOL for i, d in enumerate(direction) if i != axis)
                or matrix[axis][axis] <= 0
                or any(abs(linear[i][j]) > 1e-6 for i in range(3) for j in range(3) if i != axis or j != axis)):
            return r

    def displacement(point):
        return [round((matrix[i][3] - origin[i]) * scale +
                      sum(linear[i][j] * (point[j] - origin[j] * scale) for j in range(3)), 7)
                for i in range(3)]

    r["delta"] = displacement(r["start"])
    if r.get("end") is not None:
        r["endDelta"] = displacement(r["end"])
        if obj.data.get(preview.ROUTE):
            path = json.loads(obj.data[preview.ROUTE])
            shift = r["delta"]
            r["route"] = [[x+y for x, y in zip(pt, shift)] for pt in path]
            for name, end, original in (("delta", 0, "start"), ("endDelta", -1, "end")):
                r[name] = [x-y for x, y in zip(r["route"][end], r[original])]
        elif "stretch" in data:
            for name, offset in zip(("delta", "endDelta"), data["stretch"]):
                r[name] = [round(x + y, 7) for x, y in zip(r[name], offset)]
    return r


def component(graph, root):
    pending, seen = [root], set()
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            pending.extend(graph.get(key, ()))
    return seen
