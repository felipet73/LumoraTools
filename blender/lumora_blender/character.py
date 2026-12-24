"""Character geometry and FK rig. All coordinates are local to the generated model."""
import json
from math import ceil, cos, exp, pi, radians, sin

import bpy
from bpy.props import EnumProperty, FloatProperty
from mathutils import Euler, Vector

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


MOTIONS = {
    "idle": "Respiración", "greet": "Saludo", "present": "Presentar a la izquierda",
    "nod": "Asentir", "walk": "Caminar en el sitio", "advance": "Caminar hacia delante",
}


_RANGES = "_lumora_motion_frames"


def _ranges(action):
    try:
        rows = json.loads(action.get(_RANGES, "[]"))
    except (ValueError, TypeError, RecursionError):
        return []
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, list) and len(row) == 3
            and isinstance(row[0], str) and row[0] in MOTIONS
            and type(row[1]) is int and type(row[2]) is int
            and -1048574 <= row[1] < row[2] <= 1048574]


def export_camera_anchors(doc, scene):
    """Tag joints by role, so renamed/re-exported bones keep their camera anchors."""
    nodes = doc.get("nodes", [])
    parents = {child: node for node in nodes for child in node.get("children", [])}
    for skin in doc.get("skins", []):
        joints = {nodes[i].get("name"): i for i in skin.get("joints", [])}
        if "hips" not in joints or "head" not in joints:
            continue
        parent = parents.get(joints["hips"], {})
        armature = scene.objects.get(parent.get("name", ""))
        if not armature or armature.type != "ARMATURE" or not armature.get("lumora_generated"):
            continue
        hips = armature.data.bones.get("hips")
        head = armature.data.bones.get("head")
        if not hips or not head:
            continue
        # The head joint starts at the neck. Normalize its eye offset by the
        # torso length to stay independent of units and model scaling.
        torso = (head.head_local - hips.head_local).length
        if torso < 1e-6:
            continue
        ratio = round(min(0.75, 0.56 * head.length / torso), 6)
        nodes[joints["hips"]].setdefault("extras", {})["lumoraCamera"] = {"role": "hips"}
        nodes[joints["head"]].setdefault("extras", {})["lumoraCamera"] = {
            "role": "head", "eyeRatio": ratio}
        # Joint roles survive glTF name sanitization and duplicate rig suffixes.
        # Only emit known anatomical labels, including for private family GLBs.
        for name in PARENTS:
            if name in joints and "." in name:
                nodes[joints[name]].setdefault("extras", {})["lumoraJoint"] = name


def export_motion_ranges(doc, scene):
    """Store sections of each body action in source seconds. Leave the keys intact."""
    fps = scene.render.fps / scene.render.fps_base
    for clip in doc.get("animations", []):
        clip.get("extras", {}).pop(_RANGES, None)
        action = bpy.data.actions.get(clip.get("name", ""))
        if action is None or _RANGES not in action:
            continue
        segments = [{"id": kind, "start": start / fps, "end": end / fps}
                    for kind, start, end in _ranges(action)]
        if segments:
            clip.setdefault("extras", {})["lumoraMotions"] = segments


def _walk(rig, rotate, frame, seconds, advance):
    """Alternating stance/swing phases, in the generated character's local -Y direction."""
    cycles = max(1, round(seconds / 1.15))
    steps = 16 * cycles
    curves = {role + side: [] for side in (".L", ".R")
              for role in ("thigh", "shin", "foot", "upper_arm", "forearm")}
    spine = []
    hips = rig.pose.bones["hips"]
    basis = hips.bone.matrix_local.to_quaternion().inverted()
    leg = sum(rig.data.bones[role + ".L"].length for role in ("thigh", "shin"))
    origin = rig.location.copy()
    # Distance follows leg length and rig scale. Use the same eased ramp for
    # the forward travel and the leg swing, starting and ending at rest.
    stride = rig.matrix_basis.to_3x3() @ Vector((0, -4 * leg * sin(radians(19)), 0))
    for index in range(steps + 1):
        t = 4 * index / steps
        phase = 2 * pi * index / 16
        ramp = min(index, steps - index, 4) / 4
        for side, sign in ((".L", 1), (".R", -1)):
            swing = sign * cos(phase) * ramp
            lift = max(0, -sign * sin(phase)) * ramp
            thigh = -19 * swing - 10 * lift
            knee = 5 * ramp + 41 * lift
            curves["thigh" + side].append((t, thigh, 0, 0))
            curves["shin" + side].append((t, knee, 0, 0))
            curves["foot" + side].append((t, -thigh - knee + 9 * lift, 0, 0))
            curves["upper_arm" + side].append((t, 16 * swing, -sign * 4 * ramp, 0))
            curves["forearm" + side].append((t, -11 * ramp + 6 * swing, 0, 0))
        spine.append((t, 3 * ramp, -2 * sin(phase) * ramp, 4 * cos(phase) * ramp))
        hips.location = basis @ Vector((.026 * leg * sin(phase), 0, -.048 * leg * cos(phase)**2)) * ramp
        hips.keyframe_insert("location", frame=frame(t), group="hips")
        if advance:
            progress = (index - 2 if 4 <= index <= steps - 4 else
                        index**2 / 8 if index < 4 else steps - 4 - (steps - index)**2 / 8)
            rig.location = origin + stride * (progress / 16)
            rig.keyframe_insert("location", frame=frame(t), group="Recorrido")
    for name, values in curves.items():
        rotate(name, values)
    rotate("spine", spine)


def animate(context, rig, parts, motion, seconds=4.0, start_frame=None):
    """Key a gesture in a normalized four-second window at the scene's actual FPS."""
    scene = context.scene
    fps = scene.render.fps / scene.render.fps_base
    first = scene.frame_current if start_frame is None else start_frame

    def frame(t):
        return first + round(t * seconds * fps / 4)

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

    new_action = not (rig.animation_data and rig.animation_data.action)
    start, end = (0, 0, 0, 0), (4, 0, 0, 0)
    if motion in ("walk", "advance"):
        _walk(rig, rotate, frame, seconds, motion == "advance")
    else:
        rotate("spine", [start, (1.65, -2.2, 0, 1.2), end])
    if motion == "greet":
        rotate("head", [start, (.7, 4, -5, 3), (1.5, -2, -3, 1), end])
        rotate("upper_arm.L", [start, (.75, -18, -63, 0), (2.35, -17, -60, 0), (3.4, 0, 0, 0), end])
        rotate("forearm.L", [start, (.8, -29, -103, 0), (2.55, -23, -109, 0), end])
        rotate("hand.L", [start, (.8, 0, -13, 0), (1.2, 0, 18, 0),
                          (1.6, 0, -12, 0), (2, 0, 17, 0), (2.4, 0, -13, 0), end])
    elif motion == "present":
        rotate("head", [start, (.85, 2, 0, 31), (2.15, 4, 0, 25), (3, 0, 0, 3), end])
        rotate("upper_arm.L", [start, (1.15, -15, -55, 0), (2.9, -13, -51, 0), end])
        rotate("forearm.L", [start, (1.3, -27, -41, 0), (2.75, -25, -38, 0), end])
        rotate("hand.L", [start, (1.4, 10, -8, 22), (2.7, -4, -11, 20), end])
    elif motion == "nod":
        rotate("head", [start, (.6, -4, 0, 0), (1, 15, 0, 0), (1.52, -2, 0, 0),
                        (1.92, 10, 0, 0), (2.58, -1, 0, -4), end])
    else:
        rotate("head", [start, (1.4, 1.5, 0, 8), (2.8, -1, 1, -4), end])
    label = "Lumora · " + ("En reposo" if motion == "idle" else MOTIONS[motion])
    if new_action:
        rig.animation_data.action.name = label
    # The whole sequence stays editable as one action. Record frame ranges
    # on that action so duplication, undo and FPS changes remain independent.
    action = rig.animation_data.action
    sections = [row for row in _ranges(action) if row[2] < first]
    action[_RANGES] = json.dumps([*sections, [motion, first, frame(4)]])
    for role, obj in parts:
        keys = getattr(obj.data, "shape_keys", None)
        if role != "head" or not keys:
            continue
        new_face = not (keys.animation_data and keys.animation_data.action)
        for name, high, frames in (
            ("Blink.L", 1, [.48, .56, .67, 2.82, 2.9, 3.03]),
            ("Blink.R", 1, [.48, .56, .67, 2.82, 2.9, 3.03]),
            ("Smile", .82 if motion == "greet" else .48 if motion == "present" else .22, [.2, 1.6, 3.95]),
            ("BrowsUp", .42 if motion in ("greet", "nod") else .1, [.35, 1, 2.4]),
        ):
            key = keys.key_blocks.get(name)
            if key:
                for i, t in enumerate([0, *frames, 4]):
                    key.value = high if i % 3 == 2 and t < 4 else 0
                    key.keyframe_insert("value", frame=frame(t))
        if new_face and keys.animation_data and keys.animation_data.action:
            body = rig.animation_data.action.name
            suffix = body[-4:] if body[-4:-3] == "." and body[-3:].isdigit() else ""
            keys.animation_data.action.name = body.removesuffix(suffix) + " · Rostro" + suffix
    scene.frame_end = max(scene.frame_end, frame(4))
    scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
    return frame(4)


def selected_rig(context):
    obj = context.active_object
    if obj and obj.type == 'MESH':
        obj = obj.parent
    if (obj and obj.type == "ARMATURE" and obj.get("lumora_generated")
            and all(role in obj.pose.bones for role in PARENTS)):
        return obj
    return None


class LUMORA_OT_motion(bpy.types.Operator):
    bl_idname = "lumora.append_motion"
    bl_label = "Añadir movimiento"
    bl_description = "Añade claves después de la última acción de cuerpo y rostro, desde el fotograma actual como mínimo"
    bl_options = {'REGISTER', 'UNDO'}

    motion: EnumProperty(name="Movimiento", items=[(k, v, "") for k, v in MOTIONS.items()], default="greet")
    seconds: FloatProperty(name="Segundos", default=4, min=1, max=20, precision=2)

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'POSE'} and selected_rig(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=345)

    def draw(self, context):
        self.layout.prop(self, "motion")
        self.layout.prop(self, "seconds")
        self.layout.label(text="Se añade después de las claves existentes.", icon="INFO")

    def execute(self, context):
        rig = selected_rig(context)
        faces = [("head", child) for child in rig.children
                 if getattr(child.data, "shape_keys", None) and "Blink.L" in child.data.shape_keys.key_blocks]
        if any(rig.pose.bones[role].rotation_mode != 'QUATERNION' for role in PARENTS):
            self.report({'ERROR'}, "Los movimientos Lumora necesitan huesos con rotación en cuaterniones.")
            return {'CANCELLED'}
        owners = [rig, *(child.data.shape_keys for _, child in faces)]
        first = context.scene.frame_current
        for owner in owners:
            anim = owner.animation_data
            action = anim and anim.action
            if (not getattr(owner, "is_editable", not owner.library) or
                    (anim and (anim.nla_tracks or anim.use_tweak_mode or anim.drivers)) or
                    (action and (not getattr(action, "is_editable", not action.library) or action.users - int(action.use_fake_user) > 1))):
                self.report({'ERROR'}, "Usa una acción local e independiente sin pistas NLA ni controladores.")
                return {'CANCELLED'}
            if action:
                last_key = max(action.frame_range[1], action.curve_frame_range[1])
                first = max(first, ceil(last_key) + 1)
        scene = context.scene
        if first + round(self.seconds * scene.render.fps / scene.render.fps_base) > 1048574:
            self.report({'ERROR'}, "El movimiento excede el límite de fotogramas de Blender.")
            return {'CANCELLED'}
        original = scene.frame_current, scene.frame_subframe
        try:
            scene.frame_set(first)
            last = animate(context, rig, faces, self.motion, self.seconds, first)
        finally:
            scene.frame_set(original[0], subframe=original[1])
        self.report({'INFO'}, f"{MOTIONS[self.motion]} · Fotogramas {first}–{last}")
        return {'FINISHED'}
