"""Compose exchange snapshots without re-importing or editing Blender objects."""
from pathlib import Path

import bpy
import numpy as np

from .bim_preview_mesh import MeshWriter
from .link import LinkError


class _Layer(MeshWriter):
    def texture(self, image):
        # Never load arbitrary external paths referenced by imported files.
        if image and (image.has_data or image.packed_file or image.source == 'GENERATED'):
            return super().texture(image)
        return None


def placement(matrix):
    # Seven columns per mesh. A normal matrix is needed for non-uniform scale.
    result = np.zeros((7, 4), np.float32)
    result[:4] = matrix.T
    result[4:7, :3] = np.linalg.pinv(matrix[:3, :3])
    return result


class SceneResult:
    """Immutable source buffers, plus a small per-row GPU lookup for the result."""

    def __init__(self, rows, decisions):
        self.rows = rows
        self.decisions = decisions
        self.safe = {r["id"]: set(r["fields"]) - set(r["conflicts"]) for r in rows}
        self.checked = {}
        self.context = True
        self.approximate = False
        self.proxies = 0
        self.environment = None
        self.hidden = set()
        self.sources = []
        self.appearance = []
        self.bounds = []
        self.cache = None
        self.result = None

    def capture(self, folder: Path, local, remote):
        n = len(self.rows)
        existing = {local.get(r["id"]) for r in self.rows}
        surroundings = [obj for obj in bpy.context.scene.objects
                        if obj.type == "MESH" and obj not in existing and obj.visible_get()]
        for layer, (side, objects) in enumerate((("before", local), ("after", remote))):
            writer = _Layer(folder, side)
            items = [objects.get(r["id"]) for r in self.rows]
            # Keep one sentinel for all unchanged meshes. Their baked world
            # coordinates and materials are only drawn in the context pass.
            extra = [] if layer else surroundings
            indices = [*range(n), *([n] * len(extra))]
            self.proxies += writer.save(items + extra, indices, evaluate=not layer, local_rows=n)
            self.approximate |= writer.approximate
            table = np.zeros((n + 1, 8, 4), np.float32)
            table[:, 4, 3] = -1  # Geometry source, or absent
            surfaces, boxes = {}, {}
            for i, obj in enumerate(items):
                if obj is None:
                    continue
                if not layer and not obj.visible_get():
                    self.hidden.add(i)
                matrix = np.asarray(obj.matrix_world, dtype=np.float64)
                table[i, :7] = placement(matrix)
                table[i, 4, 3] = layer
                slots = obj.material_slots
                surfaces[i] = writer.surface(slots[0].material if slots else None)
                boxes[i] = np.asarray(obj.bound_box, dtype=np.float64)
            if extra:
                low = np.full(3, np.inf)
                high = -low
                for obj in extra:
                    matrix = np.asarray(obj.matrix_world)
                    box = np.asarray(obj.bound_box) @ matrix[:3, :3].T + matrix[:3, 3]
                    low = np.minimum(low, box.min(axis=0))
                    high = np.maximum(high, box.max(axis=0))
                self.environment = np.array([low, high])
            self.sources.append(table)
            self.appearance.append(surfaces)
            self.bounds.append(boxes)
        self.refresh()

    def configure(self, message):
        context = message.get("context", self.context)
        checked = message.get("checked", self.checked)
        if type(context) is not bool or not isinstance(checked, dict):
            raise LinkError("SCENE_INVALID")
        if checked is not self.checked:
            if any(k not in self.safe or not isinstance(values, list) or not values or
                   any(not isinstance(field, str) or field not in self.safe[k] for field in values)
                   for k, values in checked.items()):
                raise LinkError("SCENE_INVALID")
            self.checked = checked
        self.context = context

    def refresh(self):
        version = self.decisions.version if self.decisions else 0
        if self.cache == (version, self.checked, self.context):
            return False
        self.cache = (version, self.checked, self.context)
        choices = self.decisions.choices if self.decisions else {}
        plan = self.sources[0].copy()
        for i, row in enumerate(self.rows):
            key = row["id"]
            take = set(self.checked.get(key, ()))
            take.update(k for k, value in choices.get(key, {}).items() if value == "incoming")
            if i in self.hidden or "hide" in take or (row["kind"] == "added" and "add" not in take):
                plan[i, 4, 3] = -1
                continue
            geometry = int("add" in take or "geometry" in take)
            material = int("add" in take or "material" in take)
            if "add" in take or "transform" in take:
                plan[i] = self.sources[1][i]
            plan[i, 4, 3] = geometry
            if material != geometry:
                # Cross-side edits are guarded against multiple material slots
                # by the same dependency checks used when creating the plan.
                plan[i, 5, 3] = 1
                plan[i, 7] = self.appearance[material][i][1]
        if self.environment is not None and self.context:
            plan[-1, :7] = placement(np.eye(4))
            plan[-1, 6, 3] = 1
        self.result = plan
        return True

    def extent(self, rows, side, environment=False, reserve=False):
        boxes = []
        if side == "result" and environment and self.context and self.environment is not None:
            boxes.append(self.environment)
        for i in rows:
            layers = self.sources
            if side == "result":
                if self.result[i, 4, 3] < 0:
                    continue
                # Fit the path of a move only on explicit framing, keeping
                # orbit and zoom stable as decisions change.
                move = reserve and "transform" in self.rows[i]["fields"]
                layers = (*self.sources, self.result) if move else (self.result,)
            for layer in layers:
                geometry = int(layer[i, 4, 3])
                if geometry < 0:
                    continue
                matrix = layer[i, :4]
                boxes.append(self.bounds[geometry][i] @ matrix[:3, :3] + matrix[3, :3])
        if boxes:
            points = np.concatenate(boxes)
            return points.min(axis=0), points.max(axis=0)
        return None

    @staticmethod
    def texture(gpu, table):
        # Each record is eight RGBA texels. Keep records on a single scanline.
        width = min(512, len(table))
        height = (len(table) + width - 1) // width
        data = np.zeros((width * height, 8, 4), np.float32)
        data[:len(table)] = table
        buffer = gpu.types.Buffer("FLOAT", data.size, data.ravel())
        return gpu.types.GPUTexture((8 * width, height), format="RGBA32F", data=buffer)
