"""Convert evaluated Blender materials and scene lights to portable IFC values."""
from mathutils import Vector


def _unit(value):
    return min(1.0, max(0.0, float(value)))


def _rgb(linear):
    def channel(value):
        x = _unit(value)
        return round(12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055, 6)
    return tuple(channel(c) for c in linear[:3])


def _input(socket, fallback):
    if not socket:
        return fallback
    if not socket.is_linked:
        return socket.default_value
    node = socket.links[0].from_node
    if node.type in ("RGB", "VALUE"):
        return socket.links[0].from_socket.default_value
    # A representative albedo is more useful than a white placeholder when
    # the receiving BIM viewer does not support Blender UVs or shader nodes.
    if node.type == "TEX_IMAGE" and node.image and node.image.has_data:
        image = node.image
        width, height = image.size
        pixels = image.pixels
        if width and height and len(pixels) == width * height * 4:
            samples = []
            for y in range(8):
                for x in range(8):
                    index = 4 * (int((y + .5) * height / 8) * width + int((x + .5) * width / 8))
                    samples.append(pixels[index:index + 4])
            mean = [sum(c) / len(samples) for c in zip(*samples)]
            return mean[3] if socket.links[0].from_socket.name == "Alpha" else mean
    return fallback


def surface(material, obj):
    color = material.diffuse_color if material else obj.color
    alpha = color[3]
    if material and material.use_nodes and material.node_tree:
        output = next((n for n in material.node_tree.nodes
                       if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        if output and output.inputs["Surface"].is_linked:
            shader = output.inputs["Surface"].links[0].from_node
            if shader.type in ("BSDF_PRINCIPLED", "BSDF_DIFFUSE", "BSDF_GLASS", "EMISSION"):
                base = shader.inputs.get("Base Color") or shader.inputs.get("Color")
                value = _input(base, color)
                if hasattr(value, "__len__"):
                    color = value
                opacity = _input(shader.inputs.get("Alpha"), alpha)
                alpha = opacity if isinstance(opacity, (int, float)) else opacity[0]
    return (*_rgb(color), round(_unit(alpha), 6))


def faces_by_material(obj, mesh, cache):
    # Keep the triangle order so mirrored transformations and modifiers use
    # precisely the same material indices as the exported faces.
    indices = [triangle.material_index for triangle in mesh.loop_triangles]
    slots = {}
    for index in set(indices):
        mat = obj.material_slots[index].material if index < len(obj.material_slots) else None
        if mat is None and index < len(mesh.materials):
            mat = mesh.materials[index]
        if mat and mat not in cache:
            cache[mat] = surface(mat, obj)
        slots[index] = (mat.name if mat else None, cache[mat] if mat else surface(None, obj))
    return indices, slots


def lights(scene, scale):
    for obj in scene.objects:
        if obj.type != "LIGHT" or obj.hide_render or not obj.visible_get():
            continue
        light = obj.data
        if light.energy <= 0:
            continue
        direction = obj.matrix_world.to_quaternion() @ Vector((0, 0, -1))
        yield {
            "name": obj.name, "type": light.type,
            "position": tuple(c * scale for c in obj.matrix_world.translation),
            "direction": tuple(direction), "color": _rgb(light.color),
            "energy": float(light.energy),
            "radius": max(.001, float(light.cutoff_distance * scale)),
            "spread": getattr(light, "spot_size", 0.) / 2,
            "blend": getattr(light, "spot_blend", 0.),
            "size": getattr(light, "size", 0.) * scale,
        }


def unstyled_body(obj, entity, cache):
    # Never replace authored IFC styles, material layers or shared mapped
    # geometry based on a viewport approximation.
    if len(obj.material_slots) != 1 or not obj.active_material:
        return None
    bodies = [rep for rep in entity.Representation.Representations
              if rep.RepresentationIdentifier == "Body"]
    if len(bodies) != 1 or any(part.is_a("IfcMappedItem") or part.StyledByItem for part in bodies[0].Items):
        return None
    mat = obj.active_material
    if mat not in cache:
        cache[mat] = surface(mat, obj)
    return mat.name, cache[mat]
