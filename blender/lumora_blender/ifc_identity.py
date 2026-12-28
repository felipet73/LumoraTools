"""Stable occurrence IDs for revisions. Never infer identity from geometry or a family name."""
from uuid import uuid4, uuid5, NAMESPACE_URL

KEY = "_lumora_ifc_global_id"
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
REVIT_FIELDS = {
    "Categoria": "Revit.Category",
    "Familia": "Revit.Family",
    "Tipo": "Revit.Type",
    "Fabricante": "Revit.Manufacturer",
    "Derecho de Autor": "Revit.Copyright",
    "Tipo de Licencia": "Revit.LicenseType",
}


def compressed(value):
    return "".join(ALPHABET[(value.int >> shift) & 63] for shift in range(126, -1, -6))


def valid(value):
    return (isinstance(value, str) and len(value) == 22 and value[0] in "0123"
            and all(c in ALPHABET for c in value) and value != "0"*22)


def derived(scope, key):
    return compressed(uuid5(NAMESPACE_URL, "lumora-ifc/" + scope + "/" + key))


def source_id(props):
    for key in ("Revit.IfcGUID", "GlobalId", "IfcGlobalId", "ifc_guid", "ifc_global_id"):
        value = props.get(key)
        if valid(value):
            return value
    return None


def revit_fields(props):
    if not any(k in props for k in ("Revit.Category", "Revit.Family", "Revit.Type")):
        return {}
    return {field: str(props.get(source) or props.get(field) or "") for field, source in REVIT_FIELDS.items()}


def assign(owner, requested=None, reserved=None, fallback=None):
    """Allocate once. Duplicated Blender objects inherit custom properties."""
    current = owner.get(KEY)
    value = current if valid(current) else requested
    if not valid(value) or reserved is not None and value in reserved:
        value = fallback if fallback and (reserved is None or fallback not in reserved) else compressed(uuid4())
    if current != value and not getattr(owner, "library", None):
        owner[KEY] = value
    if reserved is not None:
        reserved.add(value)
    return value


def blender_ids(scene, bonsai, tool=None):
    # Reserve hidden objects too. Exporting a subset must not let a duplicate
    # take over an existing ID while the original is temporarily hidden.
    project = assign(scene)
    used = {project}
    if bonsai is not None:
        projects = bonsai.by_type("IfcProject")
        if len(projects) == 1:
            project = projects[0].GlobalId
        used.update(root.GlobalId for root in bonsai.by_type("IfcRoot"))
    result = {}
    # Blender may enumerate the clone first if it belongs to a different
    # collection. Prefer the older datablock, then its unsuffixed name.
    meshes = (o for o in scene.objects if o.type == "MESH")
    for obj in sorted(meshes, key=lambda o: (getattr(o, "session_uid", 0), o.name_full)):
        if tool is not None and bonsai is not None:
            from .bim import linked_entity
            entity = linked_entity(obj, tool)
            if entity is not None and getattr(entity, "Representation", None):
                result[obj] = getattr(entity, "GlobalId", None)
                continue
        source = source_id(obj)
        if not source and obj.get("_lumora_revit_id") and obj.get("_lumora_revit_document"):
            source = derived(obj["_lumora_revit_document"], obj["_lumora_revit_id"])
        backup = derived(obj.library.filepath, obj.name_full) if obj.library else None
        result[obj] = assign(obj, source, used, backup)
    return project, result


def prepare(scene):
    project = assign(scene, scene.get("ifcGlobalId"))
    used = {project, derived(project, "site"), derived(project, "building")}
    for obj in scene["objects"]:
        used.add(derived(project, "level/" + (obj.get("storey") or "Nivel 0")))
    for obj in scene["objects"]:
        obj["ifcGlobalId"] = assign(obj, obj.get("ifcGlobalId") or source_id(obj.get("properties") or {}), used)
    return project
