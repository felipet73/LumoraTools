"""Keep the imported mesh intact while showing derived geometry on its object."""
import json

import bpy

from .link import LinkError

SOURCE = "_lm_revit_source_mesh"
DIGEST = "_lm_revit_preview_hash"
ROUTE = "_lm_revit_route"
CUTS = "_lm_revit_cuts"


def original(mesh):
    return mesh.get(SOURCE) or mesh


def intact(mesh):
    from .revit_relations import mesh_digest
    return not mesh.get(SOURCE) or mesh.get(DIGEST) == mesh_digest(mesh).hexdigest()


def replace(changes):
    """Validate every replacement before swapping a coupled set of meshes."""
    from .revit_relations import mesh_digest
    swaps, created = [], []
    try:
        for obj, shape, key, payload in changes:
            current = obj.data
            base = original(current)
            if not intact(current) or current.users != 1 or base.users != 1:
                raise LinkError("REVIT_RELATED", "Hay una malla compartida o editada.")
            if shape is None:
                if current != base:
                    swaps.append((obj, current, base))
                continue
            state = json.dumps(payload, separators=(",", ":"))
            if current.get(key) == state:
                continue
            vertices, faces = shape
            mesh = bpy.data.meshes.new(base.name + " · Lumora")
            created.append(mesh)
            mesh.from_pydata(vertices, [], faces)
            if mesh.validate() or not mesh.polygons:
                raise LinkError("REVIT_INVALID", "No se pudo generar la geometría del conjunto.")
            mesh.update()
            for material in current.materials:
                mesh.materials.append(material)
            mesh[SOURCE] = base
            mesh[key] = state
            mesh[DIGEST] = mesh_digest(mesh).hexdigest()
            swaps.append((obj, current, mesh))
        for obj, _, mesh in swaps:
            obj.data = mesh
    except Exception:
        for obj, current, _ in reversed(swaps):
            if obj.data != current:
                obj.data = current
        for mesh in created:
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        raise
    for _, mesh, _ in swaps:
        if not mesh.users and mesh.get(SOURCE):
            bpy.data.meshes.remove(mesh)
