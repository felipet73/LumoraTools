"""Orthogonal doglegs, with tangent quarter bends swept in the actual section."""
import math

from mathutils import Matrix, Vector

from .link import LinkError
from .revit_relations import TOL


def plan(r, a, b):
    size = r.get("runSize")
    if not size:
        raise LinkError("REVIT_BRANCH", "Falta la sección del tramo. Actualiza el vínculo con Revit.")
    start, end = Vector(r["start"]) + a, Vector(r["end"]) + b
    axis = (Vector(r["end"]) - Vector(r["start"])).normalized()
    along = (end - start).dot(axis)
    lateral = end - start - axis * along
    if lateral.length <= TOL:
        return None
    # Keep both connector directions. Decompose compound offsets into a
    # horizontal and a vertical leg for a rectangular duct without twisting.
    up = Vector(r["runUp"])
    up = (up - up.dot(axis) * axis).normalized()
    if up.length < .99:
        raise LinkError("REVIT_BRANCH", "No se reconoce la orientación de la sección.")
    width, height = size
    lift = up * lateral.dot(up)
    steps = [lateral] if not height else [v for v in (lateral - lift, lift) if v.length > TOL]
    radius = max(size) * 1.5
    # Two offsets in different planes need a straight return between them.
    # Otherwise a third bend would leave the far rectangular socket twisted.
    if (along < len(steps) * (2 * radius + .02)
            or any(v.length < 2 * radius + .01 for v in steps)):
        raise LinkError("REVIT_BRANCH", "Sin espacio para los codos. Aumenta el desplazamiento o la longitud.")
    corners = []
    for step in steps:
        origin = corners[-1] if corners else start
        fraction = (.5 if corners else .25) if len(steps) == 2 else .5
        corners.extend([origin + axis * (along * fraction), origin + axis * (along * fraction) + step])
    return [start, *corners, end]


def sweep(r, path, data):
    """Transport the section frame around each elbow, keeping seams continuous."""
    width, height = r["runSize"]
    radius = max(width, height) * 1.5
    if height:
        section = [(x*width/2, y*height/2) for x, y in ((1,1),(-1,1),(-1,-1),(1,-1))]
    else:
        section = [(math.cos(i*math.tau/24)*width/2, math.sin(i*math.tau/24)*width/2) for i in range(24)]
    vertices, faces = [], []
    size = len(section)
    origin = Vector(data["origin"])
    axis = (path[1] - path[0]).normalized()
    right = Vector(r["runUp"]).cross(axis).normalized()

    def ring(center, tangent, side):
        up = tangent.cross(side).normalized()
        offset = len(vertices)
        vertices.extend((center + x*side + y*up)/data["scale"] - origin for x, y in section)
        if offset:
            for i in range(size):
                j = (i + 1) % size
                faces.append((offset-size+i, offset-size+j, offset+j, offset+i))

    ring(path[0], axis, right)
    for prev, corner, following in zip(path, path[1:], path[2:]):
        out = (following - corner).normalized()
        normal = axis.cross(out).normalized()
        centre = corner + (out - axis)*radius
        for i in range(9):
            turn = Matrix.Rotation(math.pi*i/16, 3, normal)
            ring(centre - (turn @ out)*radius, turn @ axis, turn @ right)
        axis, right = out, turn @ right
    ring(path[-1], axis, right)
    faces.extend([tuple(reversed(range(size))), tuple(range(len(vertices)-size, len(vertices)))])
    return vertices, faces
