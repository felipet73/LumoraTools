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


def animate(context, rig, parts, motion):
    """A four-second FK action on a newly created rig, in the scene's frame rate."""
    from math import radians
    from mathutils import Euler
    scene = context.scene
    fps = scene.render.fps / scene.render.fps_base

    def frame(t):
        return scene.frame_current + round(t * fps)

    def rotate(role, poses):
        bone = rig.pose.bones[role]
        bone.rotation_mode = "QUATERNION"
        basis = bone.bone.matrix_local.to_quaternion()
        previous = bone.rotation_quaternion.copy()
        for t, x, y, z in poses:
            # The AI may place the segments at different rest angles.
            delta = Euler(tuple(radians(v) for v in (x, y, z))).to_quaternion()
            q = basis.inverted() @ delta @ basis
            if q.dot(previous) < 0:
                q.negate()
            bone.rotation_quaternion = q
            bone.keyframe_insert("rotation_quaternion", frame=frame(t), group=role)
            previous = q

    start, end = (0, 0, 0, 0), (4, 0, 0, 0)
    rotate("spine", [start, (1.65, -2.2, 0, 1.2), end])
    if motion == "greet":
        rotate("head", [start, (.7, 4, -5, 3), (1.5, -2, -3, 1), end])
        rotate("upper_arm.L", [start, (.75, -18, -63, 0), (2.35, -17, -60, 0), (3.4, 0, 0, 0), end])
        rotate("forearm.L", [start, (.8, -29, -103, 0), (2.55, -23, -109, 0), end])
        rotate("hand.L", [start, (.8, 0, -13, 0), (1.2, 0, 18, 0),
                          (1.6, 0, -12, 0), (2, 0, 17, 0), (2.4, 0, -13, 0), end])
    else:
        rotate("head", [start, (1.4, 1.5, 0, 8), (2.8, -1, 1, -4), end])
    label = "Lumora · " + ("Saludo" if motion == "greet" else "En reposo")
    rig.animation_data.action.name = label
    for role, obj in parts:
        keys = obj.data.shape_keys
        if role != "head" or not keys:
            continue
        for name, high, frames in (
            ("Blink.L", 1, [.48, .56, .67, 2.82, 2.9, 3.03]),
            ("Blink.R", 1, [.48, .56, .67, 2.82, 2.9, 3.03]),
            ("Smile", .82 if motion == "greet" else .22, [.2, 1.6, 3.95]),
            ("BrowsUp", .42 if motion == "greet" else .1, [.35, 1, 2.4]),
        ):
            key = keys.key_blocks.get(name)
            if key:
                for i, t in enumerate(frames):
                    key.value = high if i % 3 == 1 else 0
                    key.keyframe_insert("value", frame=frame(t))
        if keys.animation_data:
            keys.animation_data.action.name = label + " · Rostro"
