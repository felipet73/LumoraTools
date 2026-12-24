"""Read the current CAD meshes in world metres and rebuild only intact wall bases."""
from array import array
import math
import zlib

from mathutils import Matrix, Vector
from mathutils.geometry import box_fit_2d

from . import cad_mep
from .cad_spatial import edges


def signature(mesh):
    """Fingerprint the editable base, never the evaluated result of a modifier."""
    checksum = 0
    for seq, attr, size, kind in ((mesh.vertices, 'co', 3, 'f'), (mesh.edges, 'vertices', 2, 'i'),
                                  (mesh.loops, 'vertex_index', 1, 'i'), (mesh.polygons, 'loop_start', 1, 'i')):
        values = array(kind, [0]) * (len(seq)*size)
        seq.foreach_get(attr, values)
        checksum = zlib.crc32(values, checksum)
    return checksum


def _socket_basis(mesh):
    # A generated accessory block is one prism. Express its ports in the
    # prism's own axes so Apply Transform / Set Origin cannot move them.
    n = len(mesh.vertices)//2
    if n not in (4, 16):
        return None
    start = mesh.vertices[0].co
    dx = mesh.vertices[1 if n == 4 else 8].co - start
    dy = mesh.vertices[3 if n == 4 else 4].co - start
    dz = mesh.vertices[n].co - start
    basis = Matrix((dx, dy, dz)).transposed().to_4x4()
    basis.translation = start
    return basis if basis.determinant() else None


def source(item, mesh, units):
    """Persist local design data that cannot be inferred after a cut or a disconnection."""
    category = item["category"]
    data = dict(kind=item["kind"], category=category)
    anchor = item["points"][0]

    def local(p):
        return [(x-a)/units for x, a in zip(p, anchor)]

    if category == "IfcWall":
        data.update(points=[local(p) for p in item["points"]], width=item["width"]/units,
                    height=item["height"]/units, signature=signature(mesh))
    elif category in cad_mep.DOMAINS:
        data.update(system=item["source_system"], assigned=item["system"],
                    ports=[local(p) for p in item["ports"]], count=len(mesh.vertices))
        if item["kind"] == "block" and not item.get("fabricated"):
            basis = _socket_basis(mesh)
            if basis is not None:
                inverse = basis.inverted()
                data["sockets"] = [list(inverse @ Vector(p)) for p in data["ports"] or [(0,0,0)]]
                data.pop("ports")
    return data


def frame(obj, scale):
    # Measure the oriented footprint of the actual frame. This also covers
    # applied transforms and edits made to only one jamb or the lintel.
    verts = obj.data.vertices
    if not verts:
        return None
    rotation = obj.matrix_world.to_3x3()
    points = [rotation @ v.co for v in verts]
    angle = -box_fit_2d([p.xy for p in points])
    u = Vector((math.cos(angle), math.sin(angle), 0))
    v = Vector((-u.y, u.x, 0))
    xs, ys = [p.dot(u) for p in points], [p.dot(v) for p in points]
    width, depth = max(xs)-min(xs), max(ys)-min(ys)
    bottom = min(p.z for p in points)
    height = max(p.z for p in points) - bottom
    if min(width, depth, height)*scale < .0001:
        return None
    center = obj.matrix_world.translation + u*((min(xs)+max(xs))/2) + v*((min(ys)+max(ys))/2)
    center.z += bottom
    return dict(kind="block", points=[tuple(center*scale)], centered=True, offset=0.,
                rotation=angle if width >= depth else angle+math.pi/2, scale=(1,1,1),
                width=max(width, depth)*scale, height=height*scale)


def wall(obj, data, scale):
    mw = obj.matrix_world
    up = mw.to_3x3().col[2]
    if up.z <= 0 or up.xy.length > 1e-5 or abs(mw.to_3x3().determinant()) < 1e-12:
        return None
    points = [tuple((mw @ Vector(p))*scale) for p in data["points"]]
    widths = []
    for a, b in edges(data["points"], data["kind"]):
        normal = Vector((a[1]-b[1], b[0]-a[0], 0)).normalized()
        widths.append((mw.to_3x3() @ normal).length * data["width"] * scale)
    return dict(kind=data["kind"], points=points, offset=0., width=data["width"]*scale,
                widths=widths, height=data["height"]*up.z*scale)


def local_cuts(wall, data):
    ratios = [math.dist(a[:2], b[:2]) for a, b in edges(data["points"], data["kind"])]
    result = {}
    for i, (a, b) in enumerate(edges(wall["points"], wall["kind"])):
        if i not in wall.get("cuts", {}):
            continue
        sx = ratios[i]/math.dist(a[:2], b[:2])
        sz = data["height"]/wall["height"]
        result[i] = [(l*sx, r*sx, low*sz, high*sz) for l, r, low, high in wall["cuts"][i]]
    return result


def protected(obj, data):
    # A recut changes face indices. Never discard painted UVs, face assignments,
    # shape keys or user topology, nor mutate another object's linked mesh.
    mesh = obj.data
    return (obj.mode != "OBJECT" or obj.library or mesh.library or mesh.users > 1 or mesh.shape_keys or obj.vertex_groups
            or mesh.uv_layers or any(p.material_index or p.use_smooth for p in mesh.polygons)
            or any(not a.name.startswith(".") and a.name not in {"position", "sharp_face", "material_index"}
                   for a in mesh.attributes)
            or signature(mesh) != data["signature"])


def recut(obj, data, cuts):
    from .cad_plan import _geometry
    base = dict(data, offset=0, cuts=cuts)
    _, verts, faces = _geometry(base, (0,0,0), 1.)
    mesh = obj.data
    mesh.clear_geometry()
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.update_tag()
    data["signature"] = signature(mesh)


def run(obj, data, scale):
    """Read centres of the generated end rings, including vertical and sloping runs."""
    mw, verts = obj.matrix_world, obj.data.vertices
    if not verts or abs(mw.to_3x3().determinant()) < 1e-12:
        return None
    category = data["category"]
    if (category in ("IfcPump", "IfcValve") and obj.get("CAD.MEP.Inline", obj.get("CAD.MEP.Part")) in ("VALVE", "PUMP")
            and len(verts) >= 48 and len(verts) == data["count"]):
        # Read both caps after object transforms or changes of origin.
        ports = [tuple((mw @ (sum((verts[j].co for j in range(i, i+16)), Vector()) / 16))*scale)
                 for i in (0, len(verts)-16)]
        points = [ports[0]]
    elif "sockets" in data:
        basis = _socket_basis(obj.data)
        if basis is None or len(verts) != data["count"]:
            return None
        world = mw @ basis
        coords = [tuple((world @ Vector(p))*scale) for p in data["sockets"]]
        points, ports = [coords[0]], coords
    elif data["kind"] == "block" or category in cad_mep.FITTINGS:
        points = [tuple(mw.translation * scale)]
        ports = [tuple((mw @ Vector(p))*scale) for p in data["ports"]]
    else:
        n = 16 if category == "IfcPipeSegment" else 4
        if len(verts) != data["count"] or len(verts) % (n if data.get("knots") else 2*n):
            return None
        ports, points = [], []
        for k in range(0, len(verts), n):
            center = sum((verts[i].co for i in range(k,k+n)), Vector())/n
            pt = tuple((mw @ center) * scale)
            if not data.get("knots") and k % (2*n) == 0 and points:
                if math.dist(points[-1], pt) > .0001:
                    return None  # Never invent a bridge across a broken polyline.
            else:
                points.append(pt)
    return dict(points=points, kind=data["kind"], ports=ports, offset=0., system=data["system"])


def prism_faces(first, n):
    yield tuple(range(first+n-1, first-1, -1))
    yield tuple(range(first+n, first+2*n))
    for k in range(n):
        u, v = first+k, first+(k+1)%n
        yield u, v, v+n, u+n


def _turn(old, new):
    # Keep the rectangular duct's top face upright when the slope changes.
    z = Vector((0, 0, 1))
    if min(old.xy.length, new.xy.length) < 1e-5:
        return old.rotation_difference(new).to_matrix()

    def frame(axis):
        side = z.cross(axis).normalized()
        return Matrix((axis, side, axis.cross(side))).transposed()

    return frame(new) @ frame(old).transposed()


def reshape(obj, data, old, points, sections, scale):
    """Rotate each original ring onto its new axis without scaling its profile."""
    mesh = obj.data
    if (obj.mode != "OBJECT" or obj.library or mesh.library or mesh.users != 1
            or mesh.shape_keys or obj.modifiers or signature(mesh) != data.get("signature")):
        return False
    split = len(sections) != len(old)-1
    if split and protected(obj, data):
        return False
    n = 16 if data["category"] == "IfcPipeSegment" else 4
    if len(mesh.vertices) != 2*n*(len(old)-1):
        return False
    mw = obj.matrix_world
    inverse = mw.inverted_safe()
    vertices, faces = [], []
    for j, i in enumerate(sections):
        if split:
            faces.extend(prism_faces(j*2*n, n))
        if points[j] == old[i] and points[j+1] == old[i+1]:
            # Leave distant spans byte-for-byte unchanged.
            vertices.extend(mesh.vertices[k].co.copy() for k in range(i*2*n, (i+1)*2*n))
            continue
        a, b = Vector(points[j]), Vector(points[j+1])
        tangent = (Vector(old[i+1]) - Vector(old[i])).normalized()
        direction = (b-a).normalized()
        if not tangent.length or not direction.length:
            return False
        turn = _turn(tangent, direction)
        transform = inverse.to_3x3() @ turn @ mw.to_3x3()
        for side, center in enumerate((a,b)):
            k = (i*2+side)*n
            ring = [mesh.vertices[k+r].co for r in range(n)]
            pivot = sum(ring, Vector())/n
            local = inverse @ (center / scale)
            vertices.extend(local + transform @ (v-pivot) for v in ring)
    if split:
        mesh.clear_geometry()
        mesh.from_pydata(vertices, [], faces)
        data["count"] = len(vertices)
    else:
        for v, co in zip(mesh.vertices, vertices):
            v.co = co
    mesh.update()
    mesh.update_tag()
    data["signature"] = signature(mesh)
    return True
