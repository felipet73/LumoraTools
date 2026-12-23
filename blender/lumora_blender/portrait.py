"""Local MediaPipe portrait geometry, packed photographic map and animatable shape keys."""
from array import array
import base64
from math import exp, isfinite

import bpy

from .link import LinkError

SIDE = 512
EXPRESSIONS = ("Smile", "JawOpen", "Blink.L", "Blink.R", "BrowsUp", "Pucker")


def validate(data):
    def matrix(values, rows, columns, check):
        return (isinstance(values, list) and len(values) == rows and
                all(isinstance(row, list) and len(row) == columns and
                    all(check(value) for value in row) for row in values))

    def scalar(n):
        return type(n) in (int, float) and -1 <= n <= 1 and isfinite(n)

    if not (isinstance(data, dict) and data.keys() == {"vertices", "uv", "faces", "rgb"}
            and matrix(data["vertices"], 649, 3, scalar)
            and matrix(data["uv"], 649, 2, lambda n: scalar(n) and n >= 0)
            and matrix(data["faces"], 1294, 3, lambda n: type(n) is int and 0 <= n < 649)
            and isinstance(data["rgb"], str) and len(data["rgb"]) == SIDE * SIDE * 4):
        raise LinkError("AI_INVALID_EDITS")
    edges = {(face[i], face[(i+1) % 3]) for face in data["faces"] for i in range(3)}
    if len(edges) != 1294 * 3 or any(a == b or (b, a) not in edges for a, b in edges):
        raise LinkError("AI_INVALID_EDITS")
    try:
        if len(base64.b64decode(data["rgb"], validate=True)) != SIDE * SIDE * 3:
            raise ValueError()
    except ValueError:
        raise LinkError("AI_INVALID_EDITS") from None


def make_mesh(mesh, data, size):
    points = [tuple(x * span for x, span in zip(point, size)) for point in data["vertices"]]
    mesh.from_pydata(points, [], data["faces"])
    mesh.update()
    if mesh.validate():
        raise LinkError("AI_INVALID_EDITS")
    uv = mesh.uv_layers.new(name="Portrait")
    for poly in mesh.polygons:
        # Sample skin at the cheek for the unseen scalp, without stretching
        # the eyes or mouth around the seam at the edge of the portrait.
        scalp = any(v >= 468 for v in poly.vertices)
        for i in poly.loop_indices:
            uv.data[i].uv = data["uv"][205 if scalp else mesh.loops[i].vertex_index]
        poly.use_smooth = True


def finish(obj, data, size, rollback):
    # Only the masked crop is embedded. No source paths or URL loading.
    image = bpy.data.images.new("Lumora Portrait", width=SIDE, height=SIDE, alpha=False)
    rollback.append(lambda: bpy.data.images.remove(image))
    image.colorspace_settings.name = "sRGB"
    raw = base64.b64decode(data["rgb"], validate=True)
    pixels = array("f", [1]) * (4 * SIDE * SIDE)
    for channel in range(3):
        pixels[channel::4] = array("f", (v / 255 for v in raw[channel::3]))
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    nodes = obj.active_material.node_tree
    tex = nodes.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = 'EXTEND'
    nodes.links.new(tex.outputs["Color"], nodes.nodes.get("Principled BSDF").inputs["Base Color"])
    obj.shape_key_add(name="Basis", from_mix=False)
    keys = {name: obj.shape_key_add(name=name, from_mix=False) for name in EXPRESSIONS}
    points = data["vertices"]
    for i, (x, y, z) in enumerate(points[:468]):
        def near(index, w, h):
            cx, _, cz = points[index]
            return exp(-(((x - cx) / w) ** 2 + ((z - cz) / h) ** 2))

        def delta(name, dx=0, dy=0, dz=0):
            v = keys[name].data[i].co
            v.x += dx * size.x
            v.y += dy * size.y
            v.z += dz * size.z

        corner = near(61, .15, .09) + near(291, .15, .09)
        delta("Smile", .14 * x * corner, 0, .054 * corner)
        jaw = max(0, min(1, (points[13][2] - z) / max(.05, points[13][2] - points[14][2] + .045)))
        delta("JawOpen", 0, .03 * jaw, -.085 * jaw)
        pout = near(13, .27, .11)
        delta("Pucker", -.27 * x * pout, -.065 * pout)
        delta("BrowsUp", dz=.038 * (near(105, .17, .055) + near(334, .17, .055)))
        for name, upper, lower in (("Blink.R", 159, 145), ("Blink.L", 386, 374)):
            middle = (points[upper][2] + points[lower][2]) / 2
            delta(name, dz=(middle - z) * min(1, 1.6 * near(upper, .14, .078)))
