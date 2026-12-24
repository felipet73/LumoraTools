"""Portable diffuse maps and a bounded colour fallback for SVF/IFC readers without UVs."""
import base64
import math
import struct
import zlib
from dataclasses import dataclass


@dataclass(eq=False)
class Texture:
    width: int
    height: int
    pixels: bytes  # RGB8, origin at the bottom left as in Blender
    repeat: bool

    def uri(self):
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        stride = self.width * 3
        rows = b"".join(b"\0" + self.pixels[i:i + stride]
                        for i in range(len(self.pixels) - stride, -1, -stride))
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
               + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
        return "data:image/png;base64," + base64.b64encode(png).decode("ascii")

    def sample(self, uv):
        def coord(axis, size):
            x = math.floor(sum(p[axis] for p in uv) * size / 3)
            return x % size if self.repeat else max(0, min(x, size - 1))
        offset = 3 * (coord(0, self.width) + self.width * coord(1, self.height))
        return self.pixels[offset:offset + 3]


def collect_uvs(obj, mesh, indices, mirrored, cache):
    """Follow active surface and UV sockets only. Never use unconnected or procedural images."""
    result = {}
    if not mesh.uv_layers:
        return result
    from .appearance import _rgb
    from mathutils import Matrix, Euler, Vector
    for slot in set(indices):
        mat = obj.material_slots[slot].material if slot < len(obj.material_slots) else None
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        output = next((n for n in mat.node_tree.nodes
                       if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        if not output or not output.inputs["Surface"].is_linked:
            continue
        shader = output.inputs["Surface"].links[0].from_node
        base = shader.inputs.get("Base Color") or shader.inputs.get("Color")
        if not base or not base.is_linked or base.links[0].from_socket.name != "Color":
            continue
        node = base.links[0].from_node
        if node.type != "TEX_IMAGE" or not node.image or node.projection != "FLAT":
            continue
        vector = node.inputs["Vector"]
        layer = next((uv for uv in mesh.uv_layers if uv.active_render), mesh.uv_layers.active)
        transform = None
        if vector.is_linked and vector.links[0].from_node.type == "MAPPING":
            mapping = vector.links[0].from_node
            if mapping.vector_type not in {"POINT", "TEXTURE", "VECTOR"}:
                continue
            if any(mapping.inputs[k].is_linked for k in ("Location", "Scale", "Rotation")):
                continue
            vector = mapping.inputs["Vector"]
            if not vector.is_linked:
                continue
            rotation = Euler(mapping.inputs["Rotation"].default_value).to_matrix().to_4x4()
            scale = Matrix.Diagonal((*mapping.inputs["Scale"].default_value, 1.))
            transform = rotation @ scale
            if mapping.vector_type != "VECTOR":
                transform = Matrix.Translation(mapping.inputs["Location"].default_value) @ transform
            if mapping.vector_type == "TEXTURE":
                transform = transform.inverted_safe()
        if vector.is_linked:
            link = vector.links[0]
            if link.from_node.type == "UVMAP" and link.from_node.uv_map:
                layer = mesh.uv_layers.get(link.from_node.uv_map)
            elif link.from_socket.name != "UV":
                continue
        image = node.image
        w, h = image.size
        if not layer or not w or not h or image.source not in {"FILE", "GENERATED"}:
            continue
        key = (image, node.extension == "REPEAT")
        if key not in cache:
            factor = min(1, 1024 / max(w, h))
            width, height = max(1, round(w * factor)), max(1, round(h * factor))
            if width * height + sum(t.width * t.height for t in cache.values()) > 8_388_608:
                continue
            pixels = image.pixels
            if len(pixels) != w * h * 4:
                continue
            # Bulk read when possible. Avoid copying a large source to a second Blender image.
            import numpy as np
            if w * h <= 16_777_216:
                buf = np.empty(w * h * 4, dtype=np.float32)
                pixels.foreach_get(buf)
                x = ((np.arange(width) + .5) * w / width).astype(int)
                y = ((np.arange(height) + .5) * h / height).astype(int)
                c = buf.reshape(h, w, 4)[y[:, None], x, :3].clip(0, 1)
                srgb = np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)
                rgb = (srgb * 255).round().astype(np.uint8).tobytes()
                del buf
            else:
                rgb = bytearray()
                for y in range(height):
                    for x in range(width):
                        i = 4 * (int((y + .5) * h / height) * w + int((x + .5) * w / width))
                        rgb.extend(round(v * 255) for v in _rgb(pixels[i:i + 3]))
                rgb = bytes(rgb)
            cache[key] = Texture(width, height, rgb, key[1])
        result[slot] = (cache[key], layer, transform)
    if not result:
        return {}
    uvs = {}
    for i, tri in enumerate(mesh.loop_triangles):
        if tri.material_index in result:
            image, layer, transform = result[tri.material_index]
            coords = tuple(tuple(layer.data[j].uv) for j in tri.loops)
            if transform is not None:
                coords = tuple(tuple((transform @ Vector((*pair, 0.)))[:2]) for pair in coords)
            if all(math.isfinite(v) and abs(v) <= 1e9 for pair in coords for v in pair):
                uvs[i] = (image, coords[::-1] if mirrored else coords)
    return uvs


def prepare(items):
    """Keep quantities on the original mesh. Subdivide only its visual surface in UV space."""
    total = sum(len(item.get("uvs", {})) for item in items)
    if not total:
        return
    depth = min(5, max(0, int(math.log(1 + 48000 / total, 4))))
    for item in items:
        if item.get("uvs"):
            item["vertices"] = list(item["vertices"])
            item["texture_groups"] = _groups(item, depth)


def _groups(item, depth):
    verts = item["vertices"]
    groups, edges, sums = {}, {}, {}

    def midpoint(a, b):
        key = tuple(sorted((a[0], b[0])))
        if key not in edges:
            edges[key] = len(verts)
            verts.append(tuple((x + y) / 2 for x, y in zip(verts[a[0]], verts[b[0]])))
        return edges[key], tuple((x + y) / 2 for x, y in zip(a[1], b[1]))

    def split(a, b, c, n):
        if not n:
            yield (a, b, c)
            return
        ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
        for tri in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)):
            yield from split(*tri, n - 1)

    for i, face in enumerate(item["faces"]):
        name, color = item["surfaces"][item["face_materials"][i]]
        if i not in item["uvs"]:
            groups.setdefault((name, color, None, None), ([], []))[0].append(face)
            continue
        texture, uv = item["uvs"][i]
        for tri in split(*zip(face, uv), depth):
            indices, coords = zip(*tri)
            rgb = texture.sample(coords)
            # A small palette per material limits the number of IFC representation items.
            key = (name, color, texture, tuple(v // 64 for v in rgb))
            sums.setdefault(key, [0, 0, 0])
            for channel in range(3):
                sums[key][channel] += rgb[channel]
            faces, coords_list = groups.setdefault(key, ([], []))
            faces.append(indices)
            coords_list.append(coords)
    result = []
    for key, (faces, coords) in groups.items():
        name, color, image, _ = key
        if image:
            color = (*[v / (255 * len(faces)) for v in sums[key]], color[3])
        result.append((name, color, image, faces, coords))
    return result


def uv_index(coords):
    table = {}
    indices = [[table.setdefault(v, len(table) + 1) for v in tri] for tri in coords]
    return list(table), indices
