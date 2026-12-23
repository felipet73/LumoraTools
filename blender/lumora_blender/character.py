"""Character geometry and FK rig. All coordinates are local to the generated model."""
from math import exp

import bpy
from mathutils import Vector

PARENTS = {"hips": None, "spine": "hips", "head": "spine"}
for side in (".L", ".R"):
    for parent, chain in (("spine", ("upper_arm", "forearm", "hand")),
                          ("hips", ("thigh", "shin", "foot"))):
        for name in chain:
            PARENTS[name + side] = parent
            parent = name + side


def face_point(x, y, z, features):
    """Normalized head, facing -Y. Keep in sync with BlenderAssemblyPreview."""
    nose, eyes, jaw, lips = features
    x *= 1 - (1 - jaw) * max(0, 1 - z / 0.44)
    if y >= 0:
        return x, y, z

    def bump(cx, cz, w, h):
        return exp(-(((abs(x) - cx) / w) ** 2 + ((z - cz) / h) ** 2))

    relief = (nose * (bump(0, 0.32, 0.088, 0.06) + 0.55 * bump(0, 0.42, 0.065, 0.14))
              + 0.036 * bump(eyes, 0.57, 0.17, 0.045) - 0.05 * bump(eyes, 0.5, 0.13, 0.06)
              + 0.042 * bump(0.24, 0.38, 0.18, 0.095)
              + 0.044 * bump(0, lips, 0.17, 0.04) - 0.017 * bump(0, lips, 0.16, 0.009)
              + 0.057 * bump(0, 0.084, 0.17, 0.065))
    return x, y - relief * min(1, -y * 3), z


def build_rig(context, root, parts):
    # First occurrence is the anatomical segment. Extra meshes (hair, clothing,
    # accessories) follow that segment without moving its pivot.
    segments = {}
    for role, obj in parts:
        segments.setdefault(role, obj)

    def end(role, sign):
        obj = segments[role]
        return obj.matrix_local @ Vector((0, 0, sign * obj.dimensions.z / 2))

    previous = list(context.selected_objects)
    active = context.view_layer.objects.active
    for obj in previous:
        obj.select_set(False)
    root.select_set(True)
    context.view_layer.objects.active = root
    try:
        bpy.ops.object.mode_set(mode="EDIT")
        bones = root.data.edit_bones
        for role, parent in PARENTS.items():
            bone = bones.new(role)
            if parent:
                bone.parent = bones[parent]
            if role in ("hips", "spine", "head"):
                start = bones[parent].tail.copy() if parent else end(role, -1)
                finish = end(role, 1)
            else:
                start = end(role, 1) if parent in ("hips", "spine") else bones[parent].tail.copy()
                finish = end(role, -1)
                if role.startswith("foot"):
                    foot = segments[role]
                    finish = foot.matrix_local @ Vector((0, -foot.dimensions.y / 2, 0))
            if (finish - start).length < 1e-6:
                raise ValueError("Degenerate character segment")
            bone.head, bone.tail = start, finish
            bone.use_connect = parent is not None and role.split(".")[0] not in ("upper_arm", "thigh")
    finally:
        if root.mode == "EDIT":
            bpy.ops.object.mode_set(mode="OBJECT")
        root.select_set(False)
        for obj in previous:
            obj.select_set(True)
        context.view_layer.objects.active = active

    root.show_in_front = True
    root.data.display_type = "STICK"
    for role, obj in parts:
        group = obj.vertex_groups.new(name=role)
        group.add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
        modifier = obj.modifiers.new("Lumora · Rig", 'ARMATURE')
        modifier.object = root
        modifier.use_deform_preserve_volume = True
