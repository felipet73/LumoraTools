"""Small scene previews for private review versions. Never change the user's camera."""
import base64
import math
import struct
import zlib

import bpy
import bpy.utils.previews
from mathutils import Vector


def _png(width, height, pixels):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    stride = width * 4
    rows = b"".join(b"\0" + pixels[y*stride:(y+1)*stride] for y in reversed(range(height)))
    header = struct.pack(">2I5B", width, height, 8, 6, 0, 0, 0)
    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    encoded = base64.b64encode(raw).decode("ascii")
    return encoded if len(encoded) <= 160000 else None


def embedded(path):
    previews = bpy.utils.previews.new()
    try:
        preview = previews.load("saved", str(path), "BLEND", force_reload=True)
        width, height = preview.image_size
        if 0 < width <= 256 and 0 < height <= 256:
            data = b"".join(
                struct.pack("=I", pixel & 0xffffffff) for pixel in preview.image_pixels)
            if len(data) == width * height * 4 and any(data[3::4]):
                return _png(width, height, data)
    finally:
        bpy.utils.previews.remove(previews)


def _overview():
    # Background Blender and some user preferences omit the built-in thumbnail.
    # Draw a bounded axonometric overview from mesh faces, using boxes for dense
    # meshes. No scripts, GPU, external libraries, or changes to scene data.
    from mathutils import Matrix
    axes = Matrix(((.8, .6, 0), (-.3, .4, .866), (.52, -.693, .5)))
    boxes = ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
             (3, 2, 6, 7), (0, 3, 7, 4), (1, 5, 6, 2))
    faces = []
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or not obj.data.polygons or obj.hide_viewport:
            continue
        if len(faces) >= 12000:
            break
        mesh = obj.data
        transform = axes.to_4x4() @ obj.matrix_world
        if len(mesh.vertices) <= 5000 and len(mesh.polygons) <= 2000 and len(mesh.loops) <= 12000:
            points = [transform @ v.co for v in mesh.vertices]
            polygons = (p.vertices for p in mesh.polygons)
        else:
            points = [transform @ Vector(co) for co in obj.bound_box]
            polygons = boxes
        for indices in polygons:
            verts = [points[i] for i in indices]
            normal = (verts[1] - verts[0]).cross(verts[2] - verts[0]).normalized()
            shade = int(105 + 95 * abs(-.4*normal.x + .8*normal.y + .44*normal.z))
            faces.append((sum(v.z for v in verts)/len(verts), verts,
                          bytes((shade-29, shade, shade+32, 255))))
    if not faces:
        return None
    width, height = 224, 160
    xs = [v.x for _, face, _ in faces for v in face]
    ys = [v.y for _, face, _ in faces for v in face]
    cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    scale = min((width-16)/max(1e-8, max(xs)-min(xs)), (height-16)/max(1e-8, max(ys)-min(ys)))
    out = bytearray(width*height*4)
    for _, face, color in sorted(faces, key=lambda f: f[0]):
        pts = [((v.x-cx)*scale+width/2, (v.y-cy)*scale+height/2) for v in face]
        edges = list(zip(pts, pts[1:] + pts[:1]))
        for y in range(math.ceil(min(p[1] for p in pts)), math.ceil(max(p[1] for p in pts))):
            hits = sorted(round(a+(y-b)*(c-a)/(d-b)) for (a, b), (c, d) in edges
                          if (b <= y < d or d <= y < b))
            for x1, x2 in zip(hits[::2], hits[1::2]):
                start = 4*(y*width + x1)
                out[start:start+4*(x2-x1)] = color*(x2-x1)
    return _png(width, height, out)


def capture(path):
    try:
        image = embedded(path)
        if image:
            return image
    except (RuntimeError, OSError, ValueError):
        pass
    try:
        return _overview()
    except (RuntimeError, ArithmeticError, ValueError, ReferenceError):
        # A broken mesh must not prevent the file and review from being saved.
        return None
