"""Occurrence-scoped three-way merge. Keep ownership in the .blend, not in public IFC fields."""
import json
from hashlib import sha256

from . import bim, bim_parameters, ifc_builder, ifc_identity, revit_ifc_data, revit_link, scene

KEY = "_lumora_bonsai_sync"
PROJECT = "_lumora_bonsai_project"


def occupied(document):
    """An IFC reopened on its own may already own the IDs, without any .blend history."""
    _, f = scene._bonsai_file()
    if not f or f.schema not in {"IFC4", "IFC4X3"}:
        return set()
    from ifcopenshell.util.element import get_property_definition
    result = set()
    for group in f.by_type("IfcPropertySet"):
        if group.Name == "Lumora_Sync":
            values = get_property_definition(group)
            if values.get("Documento") == document and isinstance(values.get("Elemento"), str):
                result.add(values["Elemento"])
    return result


def migrate(obj):
    """Recover the pre-update source values for entities created by the 0.192 bridge."""
    if obj.get(KEY) or not obj.get(ifc_identity.KEY):
        return None
    tool, f = scene._bonsai_file()
    if not f or len(f.by_type("IfcProject")) != 1:
        return None
    from ifcopenshell.util.element import get_pset, get_container
    entity = tool.Ifc.get_entity(obj)
    if not entity or not entity.is_a("IfcElement") or entity.GlobalId != obj[ifc_identity.KEY]:
        return None
    sync = dict(bim_parameters.metadata(obj), Elemento=obj[revit_link.IDENTITY])
    mark = get_pset(entity, "Lumora_Sync", should_inherit=False) or {}
    origin = get_pset(entity, "Lumora_Origen", should_inherit=False) or {}
    if origin.get("Programa") != "Blender" or any(mark.get(k) != sync.get(k) for k in ("Documento", "Elemento")):
        return None
    category, name = bim.metadata(obj)
    item = dict(properties=bim.properties(obj), storey=name, sync=sync, revit_data=revit_ifc_data.read(obj))
    state = dict(fields=revit_ifc_data.groups(f, item, existing=True))
    level = get_container(entity)
    if level and level.Name == name:
        state["level"] = storey(level)
    if entity.is_a() == ifc_builder.classify(obj.name, category):
        state["category"] = entity.is_a()
    return encode(state, f.by_type("IfcProject")[0].GlobalId, entity, sync)


def load(obj, project, entity, sync):
    from ifcopenshell.util.element import get_pset
    state = json.loads(obj.get(KEY, "{}"))
    if state and (state.get("project") != project or not entity or state.get("guid") != entity.GlobalId
                  or state.get("source") != [sync["Documento"], sync["Elemento"]]):
        raise ValueError("Recupera el vínculo con el IFC original")
    if entity:
        mark = get_pset(entity, "Lumora_Sync", should_inherit=False) or {}
        if any(mark.get(k) not in (None, sync[k]) for k in ("Elemento", "Documento")):
            raise ValueError("El IFC corresponde a otra pieza de Revit")
    return state


def encode(state, project, entity, sync):
    state.update(project=project, guid=entity.GlobalId, source=[sync["Documento"], sync["Elemento"]])
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def storey(level):
    return [level.GlobalId, level.Name] if level else None


def mesh_fields(item):
    quantities = {"GrossSurfaceArea": float(item["area"])}
    if item["volume"] is not None:
        quantities["GrossVolume"] = float(item["volume"])
    return {"Qto_LumoraCantidades": quantities,
            "Lumora_Origen": dict(Coleccion=item["storey"][:255], NombreOriginal=item["name"][:255],
                                  Cerrado=bool(item["closed"]))}


def frame(obj, scale):
    """Compare geometry separately from displacement, with the scene scale in metres."""
    digest = revit_link.relations.mesh_digest(obj.data)
    digest.update(str([[v*scale for v in row] for row in obj.matrix_world.to_3x3()]).encode())
    return digest.hexdigest(), [v*scale for v in obj.matrix_world.translation]


def shape(obj):
    digest = revit_link.relations.mesh_digest(obj.data)
    digest.update(str([list(row) for row in obj.matrix_world]).encode())
    digest.update(bytes(p.material_index for p in obj.data.polygons))
    digest.update(str([(m.get("_lumora_revit_name"), list(m.diffuse_color)) for m in obj.data.materials if m]).encode())
    return digest.hexdigest()


def body_stamp(f, product):
    """Track placement, body, styles and material, independent of the spatial container."""
    from ifcopenshell.util.element import get_material
    from ifcopenshell.util.placement import get_local_placement
    rep = product.Representation
    if not rep or len(rep.Representations) != 1:
        return None
    body, = rep.Representations
    if body.RepresentationIdentifier != "Body" or f.get_total_inverses(rep) != 1 or f.get_total_inverses(body) != 1:
        return None
    matrix = get_local_placement(product.ObjectPlacement)
    digest = sha256(str(matrix.round(7).tolist()).encode())
    digest.update(str(get_material(product)).encode())
    for part in body.Items:
        for node in f.traverse(part):
            digest.update(str(node).encode())
        for styled in getattr(part, "StyledByItem", ()):
            for style in styled.Styles:
                for node in f.traverse(style):
                    digest.update(str(node).encode())
    return digest.hexdigest()


def remember(job, obj, entity, level, item):
    fields = revit_ifc_data.groups(job.f, item, existing=True)
    fields.update(mesh_fields(item))
    mesh, origin = frame(obj, job.scale)
    return dict(fields=fields, mesh=mesh, origin=origin, category=entity.is_a(), level=storey(level), name=entity.Name,
                shape=shape(obj), body=body_stamp(job.f, entity))


def reclassify(job, entity, category, state, problems):
    from ifcopenshell.util.element import get_type
    category = ifc_builder.classify(entity.Name or "", category)
    if category == entity.is_a():
        return entity
    # Reassigning a typed occurrence would also reclassify all of its siblings.
    if (state.get("category") != entity.is_a() or get_type(entity)
            or getattr(entity, "PredefinedType", None) not in {None, "NOTDEFINED"}
            or any(getattr(entity, attr, ()) for attr in ("HasOpenings", "FillsVoids", "Nests", "Decomposes"))):
        problems.append("Se conserva la clase de Bonsai")
        return entity
    entity = job.api.root.reassign_class(job.f, product=entity, ifc_class=category)
    state["category"] = entity.is_a()
    return entity


def refresh_body(job, context, obj, entity, state, item, problems):
    """Never replace a manual, edited, instanced or shared IFC body."""
    import numpy as np

    if not state.get("body"):
        if not entity.Representation:
            problems.append("Revisa la representación IFC")
        elif not job.tool.Ifc.get_entity(obj.data):
            problems.append("Revisa la geometría de la asignación previa")
        return
    f, api, tool = job.f, job.api, job.tool
    if (getattr(tool.Ifc, "is_edited", lambda _: False)(obj)
            or state["body"] != body_stamp(f, entity)
            or obj.data.users != 1 or obj.modifiers or obj.parent or obj.constraints
            or not obj.get(revit_link.LOCAL) or revit_link._local_state(obj) != obj[revit_link.LOCAL]):
        problems.append("Se conserva la geometría local")
        return
    stamp = shape(obj)
    current, = entity.Representation.Representations
    if stamp != state["shape"]:
        collected = scene.collect(context, only=[obj])["objects"]
        if not collected:
            raise ValueError("Malla sin caras")
        incoming = ifc_builder.describe(collected)[0]
        incoming["storey"] = item["storey"]
        origin = [v * job.scale for v in obj.matrix_world.translation]
        local = [[v[i] - origin[i] for i in range(3)] for v in incoming["vertices"]]
        body = ifc_builder.mesh_body(f, incoming, job.body, local, job.cache["styles"], {})
        matrix = np.eye(4)
        matrix[:3, 3] = origin
        api.geometry.edit_object_placement(f, product=entity, matrix=matrix)
        entity.Representation.Representations = (body,)
        api.geometry.remove_representation(f, representation=current)
        current = body
        state.update(body=body_stamp(f, entity), shape=stamp)
        state["mesh"], state["origin"] = frame(obj, job.scale)
        item["mesh_groups"] = mesh_fields(incoming)
    if entity.Name == state.get("name"):
        entity.Name = state["name"] = obj.name[:255]
    # Even a parameter-only revision can install a fresh Blender Mesh.
    tool.Ifc.link(current, obj.data)
    tool.Geometry.record_object_position(obj)
    if hasattr(tool.Geometry, "record_object_materials"):
        tool.Geometry.record_object_materials(obj)
