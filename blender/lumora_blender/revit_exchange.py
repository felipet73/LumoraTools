"""Revit survey frames and portable texture maps. The model stays near its local origin."""
import base64
import binascii
import json
import math
from hashlib import sha256
from pathlib import Path
import tempfile

import bpy

from .link import LinkError
from . import revit_rfa

MAX_IMAGE = 16 * 1024**2
MAX_TOTAL = 192 * 1024**2
CHANNELS = {"albedo": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
            "normal": "Normal", "height": "Normal", "opacity": "Alpha"}


def _require(ok, code="REVIT_TEXTURE"):
    if not ok:
        raise LinkError(code)


def _number(x, bound=1e9):
    return type(x) in (float, int) and math.isfinite(x) and abs(x) <= bound


def validate_site(data):
    def check(valid):
        _require(valid, "REVIT_SITE")
    check(isinstance(data, dict))
    for name in ("origin", "x", "y", "survey", "projectBase"):
        v = data.get(name)
        check(isinstance(v, list) and len(v) == (2 if name in ("x", "y") else 3) and all(map(_number, v)))
    x, y = data["x"], data["y"]
    check(abs(math.hypot(*x) - 1) <= 1e-8 and abs(y[1] - x[0]) <= 1e-8 and abs(y[0] + x[1]) <= 1e-8)
    for name, bound in (("angle", math.pi + 1e-8), ("latitude", math.pi / 2), ("longitude", math.pi),
                        ("elevation", 1e9), ("timeZone", 24)):
        check(_number(data.get(name), bound))
    for name in ("location", "name", "crs", "definition"):
        s = data.get(name)
        check(isinstance(s, str) and "\0" not in s and len(s) <= (262144 if name == "definition" else 1024))
    check(type(data.get("epsg")) is int and -1 <= data["epsg"] <= 2147483647)
    return data


def shared(site, point):
    x, y, z = point
    a, b, h = site["origin"]
    return (a + site["x"][0]*x + site["y"][0]*y, b + site["x"][1]*x + site["y"][1]*y, h + z)


def site_key(document):
    return "_lumora_site_" + sha256(document.encode()).hexdigest()[:32]


def read_site(scene, document):
    raw = scene.get(site_key(document))
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.pop("_scale", scene.unit_settings.scale_length) != scene.unit_settings.scale_length:
            raise LinkError("REVIT_SITE")
        return validate_site(data)
    except (ValueError, TypeError) as exc:
        raise LinkError("REVIT_SITE") from exc


def save_site(scene, document, site):
    scene[site_key(document)] = json.dumps(dict(site, _scale=scene.unit_settings.scale_length))


def draw_site(layout, site, point=None, cursor=None):
    box = layout.box()
    box.label(text=site["location"] or "Ubicación de Revit", icon="WORLD")
    crs = f'EPSG {site["epsg"]}' if site["epsg"] > 0 else site["crs"] or "Sin CRS asignado"
    box.label(text=crs)
    box.label(text=f'Norte real · {math.degrees(site["angle"]):+.4f}°')
    box.label(text=f'Eje norte local   ({site["x"][1]:+.5f}, {site["y"][1]:+.5f})')
    box.label(text=f'Lat. {math.degrees(site["latitude"]):.6f}°  Lon. {math.degrees(site["longitude"]):.6f}°')
    box.label(text="Origen del objeto · compartidas" if point is not None else "Origen interno · compartidas")
    for axis, v in zip(("Este", "Norte", "Cota"), shared(site, point) if point is not None else site["origin"]):
        box.label(text=f"{axis}   {v:.4f} m")
    if cursor is not None:
        box.label(text="Cursor 3D · compartidas", icon="PIVOT_CURSOR")
        for axis, v in zip(("Este", "Norte", "Cota"), shared(site, cursor)):
            box.label(text=f"{axis}   {v:.4f} m")


def extension(raw):
    _require(24 <= len(raw) <= MAX_IMAGE)
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        w, h = (int.from_bytes(raw[i:i+4], "big") for i in (16, 20))
        _require(0 < w*h <= 67108864)
        return ".png"
    _require(raw.startswith(b"\xff\xd8\xff"))
    return ".jpg"


class Resources:
    def __init__(self):
        self.families = revit_rfa.Pack()
        self.site = None
        self.rows = self.size = 0
        self.images, self.loaded, self.exported = {}, {}, {}

    def add(self, raw):
        extension(raw)
        key = sha256(raw).hexdigest()
        if key not in self.images:
            _require(self.size + len(raw) <= MAX_TOTAL and len(self.images) < 2048, "REVIT_TEXTURE_LIMIT")
            self.images[key] = raw
            self.size += len(raw)
        return key

    def ingest(self, item):
        self.families.ingest(item)
        if item.get("site") is not None:
            _require(self.rows == 0, "REVIT_SITE")
            self.site = validate_site(item["site"])
        self.rows += 1
        images = item.get("images")
        if images is not None:
            _require(isinstance(images, dict))
            for key, encoded in images.items():
                _require(isinstance(encoded, str) and len(encoded) <= 4*((MAX_IMAGE+2)//3))
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error) as exc:
                    raise LinkError("REVIT_TEXTURE") from exc
                _require(self.add(raw) == key)
        uvs = item.get("uvs")
        if uvs is not None:
            _require(isinstance(uvs, list) and len(uvs) == 6 * len(item["faces"]) and all(map(_number, uvs)))
        for finish in item.get("finishes") or []:
            pbr = finish.get("pbr")
            if pbr is None:
                continue
            _require(isinstance(pbr, dict) and isinstance(pbr.get("maps"), dict))
            for name in ("roughness", "metallic", "opacity"):
                _require(_number(pbr.get(name), 1) and pbr[name] >= 0)
            _require(not pbr["maps"] or uvs is not None)
            for kind, node in pbr["maps"].items():
                _require(kind in CHANNELS and isinstance(node, dict)
                         and isinstance(node.get("hash"), str) and node["hash"] in self.images)
                for field in ("scaleX", "scaleY", "offsetX", "offsetY", "angle"):
                    _require(_number(node.get(field), 1e6))
                _require(node.get("channel", "color") in ("color", "r", "g", "b", "alpha"))
                for field in ("strength", "distance"):
                    _require(_number(node.get(field, 1), 1e6) and node.get(field, 1) >= 0)
                _require(node["scaleX"] and node["scaleY"] and type(node.get("invert")) is bool)

    def image(self, key, color):
        pair = (key, color)
        if pair not in self.loaded:
            raw = self.images[key]
            name = key + extension(raw)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / name
                path.write_bytes(raw)
                try:
                    image = bpy.data.images.load(str(path), check_existing=False)
                except RuntimeError as exc:
                    raise LinkError("REVIT_TEXTURE") from exc
                self.loaded[pair] = image
                image.colorspace_settings.name = "sRGB" if color else "Non-Color"
                image.pack()
                image.filepath_raw = "//Lumora/" + name
                image["_lumora_texture"] = key
        return self.loaded[pair]

    def cleanup(self):
        for image in self.loaded.values():
            if image.users == 0:
                bpy.data.images.remove(image)
        self.loaded.clear()

    def send_image(self, image, images):
        if image in self.exported:
            return self.exported[image]
        if image.packed_file and not image.is_dirty:
            raw = image.packed_file.data
        elif image.source == "FILE" and not image.is_dirty:
            path = Path(bpy.path.abspath(image.filepath, library=image.library))
            _require(path.is_file() and path.stat().st_size <= MAX_IMAGE, "REVIT_TEXTURE_MISSING")
            try:
                raw = path.read_bytes()
            except OSError as exc:
                raise LinkError("REVIT_TEXTURE_MISSING") from exc
        else:
            raise LinkError("REVIT_TEXTURE_MISSING")
        size = self.size
        key = self.add(raw)
        self.exported[image] = key
        if self.size > size:
            images[key] = base64.b64encode(raw).decode("ascii")
        return key


def _linked(socket):
    return socket.links[0].from_node if socket and socket.is_linked else None


def material_state(mat):
    # Protect local shader edits during a refresh, including rewired inputs.
    tree = mat.node_tree
    nodes = []
    for n in tree.nodes:
        props = []
        for socket in n.inputs:
            value = getattr(socket, "default_value", None)
            if hasattr(value, "__iter__"):
                value = list(value)
            props.append(str(value))
        image = getattr(n, "image", None)
        if image:
            if image.is_dirty or not image.packed_file:
                return None
            props.append((image.name, image.colorspace_settings.name, image["_lumora_texture"]
                          if "_lumora_texture" in image else ""))
        for prop in ("interpolation", "projection", "extension", "vector_type", "uv_map", "space", "invert", "mode"):
            if hasattr(n, prop):
                props.append(getattr(n, prop))
        nodes.append((n.name, n.type, n.mute, props))
    links = [(l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier) for l in tree.links]
    return sha256(json.dumps([nodes, sorted(links)]).encode()).hexdigest()


def build_material(mat, pbr, resources):
    mat.use_nodes = True
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.location = (500, 0)
    next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL").location = (860, 0)
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    for slot in ("roughness", "metallic", "opacity"):
        shader.inputs[CHANNELS[slot]].default_value = pbr[slot]
    mat.roughness, mat.metallic = pbr["roughness"], pbr["metallic"]
    coord = tree.nodes.new("ShaderNodeTexCoord")
    coord.location = (-1150, 0)
    normal = None
    for i, (kind, mapping) in enumerate(sorted(pbr["maps"].items(), key=lambda kv: kv[0] == "height")):
        y = -350 * i
        transform = tree.nodes.new("ShaderNodeMapping")
        transform.location = (-920, y)
        transform.inputs["Scale"].default_value = (mapping["scaleX"], mapping["scaleY"], 1)
        transform.inputs["Location"].default_value = (mapping["offsetX"], mapping["offsetY"], 0)
        transform.inputs["Rotation"].default_value[2] = mapping["angle"]
        tree.links.new(coord.outputs["UV"], transform.inputs["Vector"])
        node = tree.nodes.new("ShaderNodeTexImage")
        node.location = (-680, y)
        node.label = kind
        node.image = resources.image(mapping["hash"], kind == "albedo")
        tree.links.new(transform.outputs["Vector"], node.inputs["Vector"])
        channel = mapping.get("channel", "color")
        source = node.outputs["Alpha" if channel == "alpha" else "Color"]
        if channel in ("r", "g", "b"):
            sep = tree.nodes.new("ShaderNodeSeparateColor")
            sep.location = (-410, y)
            tree.links.new(source, sep.inputs[0])
            source = sep.outputs["rgb".index(channel)]
        if mapping["invert"]:
            inv = tree.nodes.new("ShaderNodeInvert")
            inv.location = (-350, y)
            tree.links.new(source, inv.inputs["Color"])
            source = inv.outputs["Color"]
        if kind in ("normal", "height"):
            convert = tree.nodes.new("ShaderNodeNormalMap" if kind == "normal" else "ShaderNodeBump")
            convert.location = (-100, y)
            convert.inputs["Strength"].default_value = mapping.get("strength", 1)
            if kind == "height":
                convert.inputs["Distance"].default_value = mapping.get("distance", 1)
            tree.links.new(source, convert.inputs["Color" if kind == "normal" else "Height"])
            if normal:
                tree.links.new(normal, convert.inputs["Normal"])
            source = normal = convert.outputs["Normal"]
        tree.links.new(source, shader.inputs[CHANNELS[kind]])
    mat["_lumora_graph"] = material_state(mat) or ""


def surface(material, resources, images, finish, uv_name):
    if not material:
        return None
    result = dict(roughness=material.roughness, metallic=material.metallic,
                  opacity=material.diffuse_color[3], maps={})
    if not material.use_nodes:
        return result
    output = next((n for n in material.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    shader = _linked(output.inputs.get("Surface")) if output else None
    if not shader or shader.type != "BSDF_PRINCIPLED":
        raise LinkError("REVIT_SHADER")
    base = shader.inputs["Base Color"]
    if not base.is_linked:
        finish["color"] = [round(255 * min(1, max(0, v)) ** (1 / 2.2)) for v in base.default_value[:3]]
    for kind in ("roughness", "metallic", "opacity"):
        result[kind] = shader.inputs[CHANNELS[kind]].default_value

    def capture(kind, socket, strength=1, distance=1):
        source = _linked(socket)
        if not source:
            return
        if kind == "normal" and source.type == "BUMP":
            _require(not source.invert and not source.inputs["Strength"].is_linked
                     and not source.inputs["Distance"].is_linked, "REVIT_SHADER")
            capture("height", source.inputs["Height"], source.inputs["Strength"].default_value,
                    source.inputs["Distance"].default_value)
            capture("normal", source.inputs["Normal"])
            return
        if kind == "normal" and source.type == "NORMAL_MAP":
            _require(source.space == "TANGENT" and not source.inputs["Strength"].is_linked
                     and source.uv_map in ("", uv_name), "REVIT_SHADER")
            strength = source.inputs["Strength"].default_value
            socket = source.inputs["Color"]
            source = _linked(socket)
        invert = bool(source and source.type == "INVERT")
        if invert:
            _require(not source.inputs[0].is_linked and source.inputs[0].default_value == 1, "REVIT_SHADER")
            socket = source.inputs["Color"]
            source = _linked(socket)
        channel = "color"
        if source and source.type in ("SEPARATE_COLOR", "SEPRGB"):
            _require(getattr(source, "mode", "RGB") == "RGB", "REVIT_SHADER")
            channel = "rgb"[list(source.outputs).index(socket.links[0].from_socket)]
            socket = source.inputs[0]
            source = _linked(socket)
        if source and socket.links[0].from_socket.name == "Alpha":
            channel = "alpha"
        _require(source and source.type == "TEX_IMAGE" and source.image and source.projection == "FLAT"
                 and source.extension == "REPEAT" and uv_name, "REVIT_SHADER")
        mapping = dict(hash=resources.send_image(source.image, images), scaleX=1, scaleY=1,
                       offsetX=0, offsetY=0, angle=0, invert=invert)
        mapping.update(channel=channel, strength=strength, distance=distance)
        vector = source.inputs["Vector"]
        coord = _linked(vector)
        if coord and coord.type == "MAPPING":
            _require(coord.vector_type == "POINT" and coord.inputs["Vector"].is_linked
                     and not any(coord.inputs[k].is_linked for k in ("Scale", "Location", "Rotation"))
                     and not any(coord.inputs["Rotation"].default_value[:2]), "REVIT_SHADER")
            x, y, _ = coord.inputs["Scale"].default_value
            a, b, _ = coord.inputs["Location"].default_value
            mapping.update(scaleX=x, scaleY=y, offsetX=a, offsetY=b, angle=coord.inputs["Rotation"].default_value[2])
            vector = coord.inputs["Vector"]
            coord = _linked(vector)
        _require(not coord or (coord.type == "TEX_COORD" and vector.links[0].from_socket.name == "UV")
                 or (coord.type == "UVMAP" and coord.uv_map in ("", uv_name)), "REVIT_SHADER")
        result["maps"][kind] = mapping

    for kind in ("albedo", "roughness", "metallic", "normal", "opacity"):
        capture(kind, shader.inputs[CHANNELS[kind]])
    return result
