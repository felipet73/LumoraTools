"""Write evaluated world-space triangles and material samples in the isolated worker."""
import json
from pathlib import Path

import bpy
import numpy as np

from .bim_diff_worker import _array, _box


class MeshWriter:
    def __init__(self, folder: Path, side):
        self.folder = folder
        self.side = side
        self.budget = 1_500_000
        self.pixels = 4 * 1024 * 1024
        self.textures = {}
        self.surfaces = {}
        self.batches = {}
        self.names = {}
        self.proxies = 0
        self.low = np.full(3, np.inf)
        self.high = -self.low
        self.approximate = False

    def texture(self, image):
        if image in self.textures:
            return self.textures[image]
        # Limit CPU, GPU and disk usage for large or tiled images. Studio
        # mode remains available for procedural shaders, UDIM and full maps.
        self.textures[image] = None
        if not image or image.source not in {"FILE", "GENERATED"}:
            return None
        w, h = image.size
        if not w or not h or w * h > 4096**2:
            return None
        stride = max(1, (max(w, h) + 1023) // 1024)
        if self.pixels < ((w+stride-1)//stride) * ((h+stride-1)//stride):
            return None
        values = np.empty(w*h*4, np.float32)
        image.pixels.foreach_get(values)
        sample = values.reshape(h, w, 4)[::stride, ::stride]
        self.pixels -= sample.shape[0] * sample.shape[1]
        key = str(len(self.textures))
        self.textures[image] = key
        np.save(self.folder / (self.side + "-" + key + ".npy"),
                np.clip(sample, 0, 1).astype(np.float16))
        return key

    def surface(self, mat):
        if mat in self.surfaces:
            return self.surfaces[mat]
        color = mat.diffuse_color[:3] if mat else (.62, .64, .68)
        roughness = mat.roughness if mat else .55
        key = None
        if mat and mat.use_nodes and mat.node_tree:
            output = next((n for n in mat.node_tree.nodes
                           if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
            links = output.inputs["Surface"].links if output else []
            shader = links[0].from_node if links else None
            if shader and shader.type == 'BSDF_PRINCIPLED':
                base = shader.inputs["Base Color"]
                color = base.default_value[:3]
                roughness = shader.inputs["Roughness"].default_value
                if base.is_linked:
                    node = base.links[0].from_node
                    if node.type == 'TEX_IMAGE':
                        key = self.texture(node.image)
                    if key:
                        color = (1., 1., 1.)
                    else:
                        self.approximate = True
            else:
                self.approximate = True
        result = (key or "solid", (*color, roughness))
        self.surfaces[mat] = result
        return result

    def write(self, stream, positions, normals, uv, surface):
        texture, tint = surface
        count = len(positions)
        if not count:
            return
        self.low = np.minimum(self.low, positions.min(axis=0))
        self.high = np.maximum(self.high, positions.max(axis=0))
        data = np.empty((count, 12), np.float32)
        data[:, :3] = positions
        data[:, 3:6] = normals
        data[:, 6:8] = uv
        data[:, 8:] = tint
        self.batches.setdefault(texture, []).append((stream.tell() // 48, count, self.row))
        data.tofile(stream)

    def mesh(self, stream, mesh, matrix, slots):
        n = len(mesh.loop_triangles)
        if not n or n > self.budget:
            return False
        self.budget -= n
        vertices = _array(mesh.vertices, "co", 3) @ matrix[:3, :3].T + matrix[:3, 3]
        tri = mesh.loop_triangles
        indices = _array(tri, "vertices", 3, np.int32)
        corners = _array(tri, "loops", 3, np.int32)
        materials = _array(tri, "material_index", 1, np.int32).ravel()
        uv_layer = next((layer for layer in mesh.uv_layers if layer.active_render), mesh.uv_layers.active)
        uv = _array(uv_layer.data, "uv", 2) if uv_layer else None
        normal_matrix = np.linalg.pinv(matrix[:3, :3])
        smooth = hasattr(mesh, "corner_normals") and len(mesh.corner_normals) == len(mesh.loops)
        normals = (_array(mesh.corner_normals, "vector", 3) if smooth
                   else _array(tri, "normal", 3)) @ normal_matrix
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-10)
        for index in np.unique(materials):
            mask = materials == index
            loops = corners[mask].ravel()
            slot = slots[int(index)] if 0 <= index < len(slots) else None
            mat = slot.material if slot else None
            self.write(stream, vertices[indices[mask].ravel()],
                       normals[loops] if smooth else normals[mask].repeat(3, axis=0),
                       uv[loops] if uv is not None else 0., self.surface(mat))
        return True

    def save(self, objects, indices=None, *, evaluate=True, local_rows=0):
        graph = bpy.context.evaluated_depsgraph_get() if evaluate else None
        with (self.folder / (self.side + ".bin")).open("wb") as stream:
            for offset, obj in enumerate(objects):
                self.row = indices[offset] if indices is not None else offset
                if not obj:
                    continue
                self.names[self.row] = obj.name
                evaluated = obj.evaluated_get(graph) if evaluate else obj
                # Exchange rows can mix geometry and placement independently.
                matrix = (np.eye(4) if self.row < local_rows else
                          np.asarray(evaluated.matrix_world, dtype=np.float64))
                if obj.type in {"MESH", "CURVE", "SURFACE", "META", "FONT"}:
                    mesh = evaluated.to_mesh() if evaluate else obj.data
                    try:
                        if mesh and self.mesh(stream, mesh, matrix, evaluated.material_slots):
                            continue
                    finally:
                        if evaluate:
                            evaluated.to_mesh_clear()
                self.proxies += 1
                corners = np.asarray(evaluated.bound_box) @ matrix[:3, :3].T + matrix[:3, 3]
                if np.all(np.asarray(evaluated.bound_box) == -1):
                    corners = matrix[:3, 3][None, :]
                points = _box(corners.min(axis=0)-.025, corners.max(axis=0)+.025)
                faces = np.cross(points[:, 1]-points[:, 0], points[:, 2]-points[:, 0])
                faces /= np.maximum(np.linalg.norm(faces, axis=1, keepdims=True), 1e-10)
                self.write(stream, points.reshape(-1, 3), faces.repeat(3, axis=0), 0., self.surface(None))
        report = {"names": self.names, "batches": self.batches, "proxies": self.proxies, "approximate": self.approximate}
        if self.batches:
            report.update(low=self.low.tolist(), high=self.high.tolist())
        (self.folder / (self.side + ".json")).write_text(json.dumps(report, allow_nan=False), encoding="utf-8")
        return self.proxies
