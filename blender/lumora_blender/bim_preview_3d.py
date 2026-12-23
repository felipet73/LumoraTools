"""Depth-resolved, navigable before/after preview without adding scene objects."""
import json
import math

import bpy
from mathutils import Quaternion, Vector
import numpy as np

from . import bim_ai, bim_compare
from .link import LinkError


def _geometry_shader(gpu):
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', 'projectionView')
    info.push_constant('VEC3', 'eye')
    info.sampler(0, 'FLOAT_2D', 'albedo')
    interface = gpu.types.GPUStageInterfaceInfo("lumora_preview_surface")
    for index, (kind, attr) in enumerate((('VEC3', 'point'), ('VEC3', 'surfaceNormal'),
                                          ('VEC2', 'texCoord'), ('VEC4', 'tint'))):
        info.vertex_in(index, kind, attr)
        interface.smooth(kind, "v_" + attr)
    info.vertex_out(interface)
    info.fragment_out(0, 'VEC4', 'fragColor')
    info.vertex_source("""
        void main() {
            gl_Position = projectionView * vec4(point, 1.0);
            v_point = point;
            v_surfaceNormal = surfaceNormal;
            v_texCoord = texCoord;
            v_tint = tint;
        }""")
    info.fragment_source("""
        void main() {
            vec3 normal = normalize(v_surfaceNormal);
            vec3 viewDir = normalize(eye - v_point);
            if (dot(normal, viewDir) < 0.0) normal = -normal;
            vec3 keyDir = normalize(vec3(1.0, -1.0, 1.8));
            vec3 halfDir = normalize(keyDir + viewDir);
            float rough = clamp(v_tint.a, 0.04, 1.0);
            float diffuse = 0.26 + 0.66 * max(0.0, dot(normal, keyDir))
                + 0.27 * max(0.0, dot(normal, normalize(vec3(-1.0,-0.5,0.8))));
            float specular = pow(max(0.0, dot(normal, halfDir)), mix(110.0, 5.0, rough))
                * (0.34 - rough * 0.28);
            vec4 texel = texture(albedo, fract(v_texCoord));
            if (texel.a < 0.01) discard;
            vec3 rgb = texel.rgb * v_tint.rgb * diffuse + vec3(specular);
            fragColor = vec4(pow(max(rgb, vec3(0.0)), vec3(1.0/2.2)), 1.0);
        }""")
    return gpu.shader.create_from_info(info)


def _mix_shader(gpu):
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('FLOAT', 'amount')
    info.sampler(0, 'FLOAT_2D', 'oldView')
    info.sampler(1, 'FLOAT_2D', 'newView')
    info.vertex_in(0, 'VEC2', 'corner')
    interface = gpu.types.GPUStageInterfaceInfo("lumora_preview_mix")
    interface.smooth('VEC2', 'uv')
    info.vertex_out(interface)
    info.fragment_out(0, 'VEC4', 'fragColor')
    info.vertex_source("""
        void main() {
            gl_Position = vec4(corner, 0.0, 1.0);
            uv = corner * 0.5 + 0.5;
        }""")
    info.fragment_source("""
        void main() {
            vec4 c = mix(texture(oldView, uv), texture(newView, uv), amount);
            fragColor = vec4(c.rgb / max(0.0001, c.a), c.a);
        }""")
    return gpu.shader.create_from_info(info)


def _batches(folder, side, report, shader, white):
    import gpu
    from gpu_extras.batch import batch_for_shader

    if not report["batches"]:
        return []
    mesh = np.memmap(folder / (side + ".bin"), mode="r", dtype=np.float32).reshape(-1, 12)
    result = []
    for key, spans in report["batches"].items():
        texture = white
        if key != "solid":
            pixels = np.load(folder / (side + "-" + str(int(key)) + ".npy"), allow_pickle=False)
            data = gpu.types.Buffer('FLOAT', pixels.size, pixels.astype(np.float32).ravel())
            texture = gpu.types.GPUTexture((pixels.shape[1], pixels.shape[0]), format='RGBA8', data=data)
        chunk = np.concatenate([mesh[start:start+n] for start, n in spans])
        batch = batch_for_shader(shader, "TRIS", {
            "point": chunk[:, :3], "surfaceNormal": chunk[:, 3:6],
            "texCoord": chunk[:, 6:8], "tint": chunk[:, 8:],
        })
        result.append((batch, texture))
    return result


class InteractivePreview(bim_compare.Viewport):
    def __init__(self, folder):
        import gpu
        from gpu_extras.batch import batch_for_shader

        super().__init__(bim_ai._viewport()[1])
        self.shader = _geometry_shader(gpu)
        self.mix = _mix_shader(gpu)
        self.quad = batch_for_shader(self.mix, 'TRI_STRIP', {'corner': [(-1,-1),(1,-1),(-1,1),(1,1)]})
        white = gpu.types.GPUTexture((1, 1), format='RGBA8', data=gpu.types.Buffer('FLOAT', 4, [1.0]*4))
        self.layers = []
        bounds = []
        for name in ('before', 'after'):
            report = json.loads((folder / (name + ".json")).read_text(encoding='utf-8'))
            self.layers.append(_batches(folder, name, report, self.shader, white))
            if report["batches"]:
                bounds.append((report["low"], report["high"]))
        self.low = np.min([b[0] for b in bounds], axis=0)
        self.high = np.max([b[1] for b in bounds], axis=0)
        self.size = self.last_view = None
        self.targets = []
        self.side = 'after'
        self.opacity = .5

    def show(self, side, opacity=.5, action=None):
        if (side not in ('before', 'after', 'overlay') or type(opacity) not in (float, int)
                or not 0 <= opacity <= 1 or action not in (None, 'frame', 'left', 'right', 'in', 'out')):
            raise LinkError("BLEND_ELEMENTS_CHANGED")
        area = bim_compare._area(self.pointer)
        if not area:
            raise LinkError("BIM_NO_VIEWPORT")
        if self.shader is None:
            raise LinkError("BLEND_PREVIEW_FAILED")
        self.side, self.opacity = side, opacity
        space = area.spaces.active
        rv = space.region_3d
        if not self.handler or action == 'frame':
            self.frame(area, self.low, self.high, "POST_PIXEL")
            rv.view_rotation = Vector((-1.2, 1.8, -1.1)).to_track_quat('-Z', 'Y')
        elif action in ('left', 'right'):
            turn = math.radians(15 if action == 'left' else -15)
            rv.view_rotation = Quaternion((0, 0, 1), turn) @ rv.view_rotation
        elif action in ('in', 'out'):
            distance = rv.view_distance * (.8 if action == 'in' else 1.25)
            rv.view_distance = min(space.clip_end*.8, max(space.clip_start*2, distance))
        area.tag_redraw()

    def _render(self, gpu, region, rv):
        # Each layer has its own depth buffer. Coplanar faces never compete
        # for depth and hidden triangles do not accumulate extra opacity.
        scale = min(1., 2560 / max(region.width, region.height, 1))
        size = (max(1, int(region.width*scale)), max(1, int(region.height*scale)))
        if self.size != size:
            self.targets.clear()
            for _ in self.layers:
                self.targets.append(gpu.types.GPUOffScreen(*size))
            self.size = size
            self.last_view = None
        matrix = rv.perspective_matrix
        view = tuple(tuple(row) for row in matrix)
        if view == self.last_view:
            return
        eye = rv.view_matrix.inverted().translation
        for target, layer in zip(self.targets, self.layers):
            with target.bind():
                gpu.state.viewport_set(0, 0, *size)
                gpu.state.depth_mask_set(True)
                gpu.state.depth_test_set('LESS_EQUAL')
                gpu.state.blend_set('NONE')
                gpu.state.active_framebuffer_get().clear(color=(0.,0.,0.,0.), depth=1.)
                self.shader.bind()
                self.shader.uniform_float('projectionView', matrix)
                self.shader.uniform_float('eye', eye)
                for batch, texture in layer:
                    self.shader.uniform_sampler("albedo", texture)
                    batch.draw(self.shader)
        self.last_view = view

    def draw(self):
        import blf
        import gpu

        context = bpy.context
        if not context.space_data or context.space_data.as_pointer() != self.pointer:
            return
        viewport = gpu.state.viewport_get()
        test, mask, blend = gpu.state.depth_test_get(), gpu.state.depth_mask_get(), gpu.state.blend_get()
        try:
            self._render(gpu, context.region, context.region_data)
            gpu.state.viewport_set(*viewport)
            gpu.state.depth_test_set('NONE')
            gpu.state.depth_mask_set(False)
            gpu.state.blend_set('ALPHA')
            self.mix.bind()
            self.mix.uniform_sampler("oldView", self.targets[0].texture_color)
            self.mix.uniform_sampler("newView", self.targets[1].texture_color)
            amount = {"before": 0., "after": 1., "overlay": self.opacity}[self.side]
            self.mix.uniform_float("amount", amount)
            self.quad.draw(self.mix)
        except (RuntimeError, ValueError, MemoryError, ReferenceError):
            # Remove the draw callback after this frame if a GPU cannot
            # allocate both color/depth buffers. Leave Cycles available.
            bpy.app.timers.register(self.close)
            raise
        finally:
            gpu.state.viewport_set(*viewport)
            gpu.state.blend_set(blend)
            gpu.state.depth_test_set(test)
            gpu.state.depth_mask_set(mask)
        if bpy.app.version < (4,0,0):
            blf.size(0, 14, 72)
        else:
            blf.size(0, 14)
        caption = {"before":"Antes", "after":"Después",
                   "overlay":f"Antes {1-self.opacity:.0%}    /    Después {self.opacity:.0%}"}[self.side]
        caption = "LUMORA    /    " + caption
        blf.position(0, (context.region.width-blf.dimensions(0, caption)[0])/2, context.region.height-57, 0)
        blf.color(0, .92, .95, 1., 1.)
        blf.draw(0, caption)

    def close(self):
        if not self.handler:
            return
        super().close()
        self.targets.clear()
        self.layers.clear()
        self.shader = self.mix = self.quad = None
