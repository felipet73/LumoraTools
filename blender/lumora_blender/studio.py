"""Studio presets built from standard, GLB-compatible Blender objects."""
from math import cos, pi, sin

import bpy
from bpy.props import EnumProperty
from mathutils import Vector


def bounds(context):
    objects = set(context.selected_objects)
    for obj in tuple(objects):
        if obj.type in {"ARMATURE", "EMPTY"}:
            objects.update(obj.children_recursive)
    graph = context.evaluated_depsgraph_get()
    corners = []
    for obj in objects:
        if obj.type in {"MESH", "CURVE", "SURFACE", "FONT"} and obj.visible_get():
            evaluated = obj.evaluated_get(graph)
            corners.extend(evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box)
    if not corners:
        return None
    low = Vector(tuple(map(min, zip(*corners))))
    high = Vector(tuple(map(max, zip(*corners))))
    return (low + high) * .5, high - low


def studio(scene, center, dimensions, night):
    scale = max(*dimensions, .01)
    collection = bpy.data.collections.new("Lumora · " + ("Neón" if night else "Retrato"))
    scene.collection.children.link(collection)

    def place(data, position):
        obj = bpy.data.objects.new(data.name, data)
        collection.objects.link(obj)
        obj.location = center + Vector(position) * scale
        return obj

    # Seamless cyclorama. The return curve is part of the mesh so the shape
    # survives interchange without a subdivision modifier.
    profile = [(-4, 0)]
    for i in range(25):
        angle = i * pi / 48
        profile.append((1 + .6 * sin(angle), .6 * (1 - cos(angle))))
    profile.append((1.6, 4))
    mesh = bpy.data.meshes.new("Fondo continuo")
    mesh.from_pydata([(x*scale, y*scale, z*scale) for y, z in profile for x in (-5, 5)],
                     [], [(i, i+1, i+3, i+2) for i in range(0, 2*len(profile)-2, 2)])
    for face in mesh.polygons:
        face.use_smooth = True
    mat = bpy.data.materials.new("Fondo mate")
    mat.use_nodes = True
    mat.diffuse_color = (.024, .032, .08, 1) if night else (.43, .48, .57, 1)
    shader = next(node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = .78
    mesh.materials.append(mat)
    place(mesh, (0, 0, -.5 * dimensions.z / scale - .002))
    for name, position, normal, neon, energy in (
        ("Principal", (-.75, -1, 1), (1, .85, .74), (.96, .81, 1), 105),
        ("Relleno", (.85, -.75, .35), (.66, .83, 1), (.08, .6, 1), 45),
        ("Contraluz", (.35, .85, .75), (1, .94, .86), (1, .06, .48), 145),
    ):
        light = bpy.data.lights.new(name, 'POINT')
        light.color = neon if night else normal
        light.energy = energy * scale**2
        light.shadow_soft_size = scale * .22
        place(light, position)
    camera = bpy.data.cameras.new("Cámara de estudio")
    camera.lens = 55
    frame = camera.view_frame(scene=scene)
    half = min(abs(v / frame[0].z) for v in frame[0][:2])
    distance = .5 * dimensions.y / scale + .66 / max(.01, half)
    camera.clip_start, camera.clip_end = .005 * scale, (distance + 10) * scale
    obj = place(camera, (0, -distance, .06 * distance))
    obj.rotation_euler = (center - obj.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = obj


class LUMORA_OT_studio(bpy.types.Operator):
    bl_idname = "lumora.studio"
    bl_label = "Crear estudio para selección"
    bl_description = "Añade fondo, cámara activa y tres luces alrededor de la selección en la escena actual"
    bl_options = {'REGISTER', 'UNDO'}
    style: EnumProperty(name="Estudio", items=(
        ("PORTRAIT", "Retrato", "Fondo claro y luces cálidas"),
        ("NEON", "Neón", "Fondo nocturno con contraste azul y magenta"),
    ))

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(context.selected_objects)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        target = bounds(context)
        if not target:
            self.report({'ERROR'}, "Selecciona un personaje o una pieza visible.")
            return {'CANCELLED'}
        studio(context.scene, *target, self.style == 'NEON')
        self.report({'INFO'}, "Estudio añadido. Usa la vista de cámara para revisar el encuadre.")
        return {'FINISHED'}
