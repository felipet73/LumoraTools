"""Conservative recovery for already validated Revit triangle streams."""
from array import array
import math

from .link import LinkError


def check_surfaces(mesh, count):
    # Mesh.validate can accept triangles with distinct indices but no area.
    # Never let a repair change the correspondence of corners or faces here.
    if not count or len(mesh.polygons) != count or len(mesh.loops) != 3 * count:
        raise LinkError("REVIT_MESH")
    areas = array("f", [0]) * count
    mesh.polygons.foreach_get("area", areas)
    if not all(areas) or not math.isfinite(sum(areas)):
        raise LinkError("REVIT_MESH")


def _collapsed(a, b, c):
    # Test in source metres, before Blender rounds the local coordinates.
    # No weld radius: a thin, non-zero surface may be intentional.
    x, y, z = b[0]-a[0], b[1]-a[1], b[2]-a[2]
    u, v, w = c[0]-a[0], c[1]-a[1], c[2]-a[2]
    return x*v == y*u and y*w == z*v and z*u == x*w


def rebuild(item, limit):
    """Return a replacement geometry view without mutating the source revision."""
    source = item["vertices"]
    vertices, faces = [], []
    slots, uvs = item.get("faceFinishes"), item.get("uvs")
    remap = array("i", [-1]) * len(source)
    # Keep the original object pivot even if the first face disappears
    # but a later surface still uses the anchor. A loose, distant first
    # vertex would instead cause avoidable loss of float32 precision.
    if any(0 in face and not _collapsed(*(source[k] for k in face)) for face in item["faces"]):
        remap[0] = 0
        vertices.append(source[0])
    seen = set()
    removed, separated = 0, 0
    keep = array("I")
    for index, face in enumerate(item["faces"]):
        a, b, c = face
        if _collapsed(source[a], source[b], source[c]):
            removed += 1
            continue
        lo, mid, hi = sorted(face)
        # Indices are bounded by the validated per-piece vertex limit.
        key = (lo * limit + mid) * limit + hi
        if key in seen:
            # Preserve coincident panels, winding, independent UVs and finishes.
            start = len(vertices)
            if start + 3 > limit:
                raise LinkError("REVIT_PIECE_LIMIT")
            vertices.extend(source[i] for i in face)
            faces.append((start, start+1, start+2))
            separated += 1
        else:
            seen.add(key)
            for i in face:
                if remap[i] < 0:
                    if len(vertices) >= limit:
                        raise LinkError("REVIT_PIECE_LIMIT")
                    remap[i] = len(vertices)
                    vertices.append(source[i])
            faces.append((remap[a], remap[b], remap[c]))
        keep.append(index)

    if not faces:
        raise LinkError("REVIT_MESH")
    repaired = dict(item, vertices=vertices, faces=faces)
    if removed and slots is not None:
        repaired["faceFinishes"] = [slots[i] for i in keep]
    if removed and uvs is not None:
        repaired["uvs"] = [uvs[6*i+j] for i in keep for j in range(6)]
    return repaired, (removed, separated, remap.count(-1))
