"""Read material swatches and direct Principled color maps without modifying source data."""
import base64

import bpy

from .link import LinkError


def _hex(linear):
    def channel(x):
        v = min(1, max(0, x))
        return round(255 * (12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055))
    return "#" + "".join(f"{channel(c):02x}" for c in linear[:3])


def _uid(mat):
    return str(getattr(mat, "session_uid", mat.as_pointer()))


def _texture(image):
    # Only use a loaded color image, never a path supplied by the panel.
    if not image or not image.has_data or image.source not in ("GENERATED", "FILE"):
        return None
    w, h = image.size
    if not w or not h or w * h > 16777216 or image.channels != 4:
        return None
    import numpy as np
    pixels = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    if image.is_float:
        rgb = pixels.reshape(-1, 4)[:, :3]
        np.clip(rgb, 0, 1, out=rgb)
        rgb[:] = np.where(rgb <= .0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - .055)
    copy = bpy.data.images.new("Lumora swatch", width=w, height=h, alpha=True)
    try:
        copy.pixels.foreach_set(pixels)
        if max(w, h) > 1024:
            k = 1024 / max(w, h)
            copy.scale(max(1, round(w*k)), max(1, round(h*k)))
        copy.update()
        copy.pack()
        return base64.b64encode(copy.packed_file.data).decode("ascii")
    finally:
        bpy.data.images.remove(copy)


def materials(message):
    selected = {s.material for obj in bpy.context.selected_objects for s in obj.material_slots if s.material}
    return [{"id": _uid(m), "name": m.name, "selected": m in selected}
            for m in sorted(bpy.data.materials, key=lambda m: (m not in selected, m.name.casefold()))
            if not m.is_grease_pencil]


def material(message):
    mat = next((m for m in bpy.data.materials if _uid(m) == message.get("materialId")), None)
    if not mat:
        raise LinkError("NOTHING_SELECTED")
    tree = mat.node_tree if mat.use_nodes else None
    surface = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None) if tree else None
    links = surface.inputs["Surface"].links if surface else []
    shader = links[0].from_node if links and links[0].from_node.type == 'BSDF_PRINCIPLED' else None

    def value(key, default):
        socket = shader.inputs.get(key) if shader else None
        return socket.default_value if socket else default

    color = value("Base Color", mat.diffuse_color)
    base = shader.inputs["Base Color"] if shader else None
    source = base.links[0].from_node if base and base.is_linked else None
    png = _texture(source.image) if source and source.type == 'TEX_IMAGE' else None
    return {"name": mat.name, "color": "#ffffff" if png else _hex(color),
            "roughness": value("Roughness", mat.roughness), "metalness": value("Metallic", mat.metallic),
            "clearcoat": value("Coat Weight", 0), "transmission": value("Transmission Weight", 0),
            "opacity": value("Alpha", mat.diffuse_color[3]), "ior": min(2.5, max(1, value("IOR", 1.5))),
            "png": png, "approximate": bool((source and not png) or (tree and not shader) or
            (shader and any(s.is_linked and s.name != "Base Color" for s in shader.inputs)))}


HANDLERS = {"catalogMaterials": materials, "catalogMaterial": material}
