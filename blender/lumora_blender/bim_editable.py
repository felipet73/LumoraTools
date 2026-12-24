"""Closure of an editable group. Included by the isolated library packer as well."""

import bpy


def closure(members):
    """Only required deformation rigs may accompany the explicitly selected objects."""
    objects = set(members)
    for obj in members:
        if obj.type not in {"MESH", "CURVE", "SURFACE", "ARMATURE", "EMPTY"} or obj.is_instancer:
            raise ValueError("Unsupported group member")
        if obj.parent and obj.parent.type == "ARMATURE":
            objects.add(obj.parent)
        for mod in obj.modifiers:
            if mod.type == 'ARMATURE' and mod.object:
                objects.add(mod.object)
    for obj in objects:
        if obj.parent and obj.parent not in objects:
            raise ValueError("Include the parent in the selection")
        if obj.instance_collection or getattr(obj, "particle_systems", ()):
            raise ValueError("Unsupported instance")
        for mod in obj.modifiers:
            # Only self-contained, data-based modifiers. External caches and
            # executable/custom node graphs must not piggyback on a selection.
            if mod.type not in MODIFIERS:
                raise ValueError("Unsupported modifier")
    return objects


MODIFIERS = frozenset("""
ARMATURE ARRAY BEVEL BOOLEAN BUILD CAST CORRECTIVE_SMOOTH CURVE DATA_TRANSFER DECIMATE
EDGE_SPLIT HOOK LAPLACIANSMOOTH MASK MIRROR NORMAL_EDIT REMESH SCREW SHRINKWRAP SIMPLE_DEFORM
SMOOTH SOLIDIFY SUBSURF TRIANGULATE UV_PROJECT UV_WARP WARP WAVE WEIGHTED_NORMAL WELD
WIREFRAME VERTEX_WEIGHT_EDIT VERTEX_WEIGHT_MIX VERTEX_WEIGHT_PROXIMITY
""".split())


def validate_animation(block):
    animation = getattr(block, "animation_data", None)
    if animation and animation.drivers:
        raise ValueError("Drivers cannot be shared")
    if isinstance(block, bpy.types.Action) and len(getattr(block, 'slots', ())) > 1:
        raise ValueError("Multi-object actions need separate slots")


def describe(matches):
    from .scene import _bim_extras, _bonsai_file
    tool, _ = _bonsai_file()
    return {obj.name: {"key": key, "bim": _bim_extras(obj, tool) if obj.type == "MESH" else {}}
            for key, obj in matches.items()}


def prepare(objects, records, key, name):
    # This changes only the isolated copy. Never attach the source IFC database.
    if not set(records).issubset(o.name for o in objects):
        raise ValueError("Missing object")
    for obj in objects:
        record = records.get(obj.name)
        obj[key] = record["key"] if record else ""
        obj[name] = obj.name
        obj.hide_viewport = obj.hide_select = False
        if record and record["bim"]:
            extras = record["bim"]
            obj["lumoraClass"] = extras["lumoraClass"]
            obj["lumoraLevel"] = extras["lumoraLevel"]
            for field, value in extras.items():
                if field not in {"lumoraClass", "lumoraLevel"} and not field.startswith("Lumora_Propiedades."):
                    obj[field] = value
        # A Bonsai instance id is local to its originating IFC document.
        for block in (obj, obj.data):
            if block is not None:
                for field in ("BIMObjectProperties", "BIMMeshProperties"):
                    if field in block:
                        del block[field]
