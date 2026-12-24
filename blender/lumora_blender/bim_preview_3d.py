"""Depth-resolved, navigable before/after preview without adding scene objects."""
import json
import math

import bpy
from mathutils import Quaternion, Vector
import numpy as np

from . import bim_ai, bim_compare
from .link import LinkError
from .bim_preview_selection import PreviewSelection
from .bim_preview_area import Gesture


def _geometry_shader(gpu, exchange=False):
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', 'projectionView')
    info.push_constant('VEC3', 'eye')
    info.sampler(0, 'FLOAT_2D', 'albedo')
    info.sampler(1, 'FLOAT_2D', 'rowFlags')
    interface = gpu.types.GPUStageInterfaceInfo("lumora_preview_surface")
    for index, (kind, attr) in enumerate((('VEC3', 'point'), ('VEC3', 'surfaceNormal'),
                                          ('VEC2', 'texCoord'), ('VEC4', 'tint'))):
        info.vertex_in(index, kind, attr)
        interface.smooth(kind, "v_" + attr)
    info.vertex_in(4, 'VEC2', 'identity')
    interface.flat('VEC2', 'v_identity')
    if exchange:
        info.sampler(2, 'FLOAT_2D', 'placement')
        info.sampler(3, 'FLOAT_2D', 'otherAlbedo')
        info.push_constant('INT', 'sourceLayer')
        interface.flat('FLOAT', 'otherMaterial')
    info.vertex_out(interface)
    info.fragment_out(1, 'VEC4', 'piece')
    info.fragment_out(0, 'VEC4', 'fragColor')
    if exchange:
        info.vertex_source("""
            void main() {
                int index = int(identity.x) - 1;
                int width = textureSize(placement, 0).x / 8;
                ivec2 p = ivec2((index % width) * 8, index / width);
                vec4 nx = texelFetch(placement, p + ivec2(4,0), 0);
                if (int(nx.w) != sourceLayer) {
                    gl_Position = vec4(2., 2., 2., 1.);
                    return;
                }
                vec4 ny = texelFetch(placement, p + ivec2(5,0), 0);
                vec4 nz = texelFetch(placement, p + ivec2(6,0), 0);
                mat4 model = mat4(texelFetch(placement, p, 0),
                                  texelFetch(placement, p + ivec2(1,0), 0),
                                  texelFetch(placement, p + ivec2(2,0), 0),
                                  texelFetch(placement, p + ivec2(3,0), 0));
                vec4 world = model * vec4(point, 1.);
                gl_Position = projectionView * world;
                v_point = world.xyz;
                v_surfaceNormal = mat3(nx.xyz, ny.xyz, nz.xyz) * surfaceNormal;
                v_texCoord = texCoord;
                v_identity = nz.w > 0.5 ? vec2(0.) : identity;
                otherMaterial = ny.w;
                v_tint = ny.w > 0.5 ? texelFetch(placement, p + ivec2(7,0), 0) : tint;
            }""")
    else:
        info.vertex_source("""
            void main() {
                gl_Position = projectionView * vec4(point, 1.0);
                v_identity = identity;
                v_point = point;
                v_surfaceNormal = surfaceNormal;
                v_texCoord = texCoord;
                v_tint = tint;
            }""")
    extra = "if (otherMaterial > 0.5) texel = texture(otherAlbedo, fract(v_texCoord));" if exchange else ""
    info.fragment_source("""
        void main() {
            int idx = int(v_identity.x) - 1;
            int width = textureSize(rowFlags, 0).x;
            if (idx >= 0 && texelFetch(rowFlags, ivec2(idx % width, idx / width), 0).r < 0.25) discard;
            uint code = uint(v_identity.x);
            piece = vec4(float(code & 255u), float((code >> 8u) & 255u),
                         float(code >> 16u), v_identity.y) / 255.0;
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
            """ + extra + """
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
    info.sampler(2, 'FLOAT_2D', 'oldIds')
    info.sampler(3, 'FLOAT_2D', 'newIds')
    info.sampler(4, 'FLOAT_2D', 'rowFlags')
    info.push_constant('INT', 'differences')
    info.push_constant('INT', 'outlineOnly')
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
        int code(vec4 id) {
            return int(dot(round(id.rgb * 255.0), vec3(1., 256., 65536.)));
        }
        vec4 shade(vec4 c, sampler2D ids, bool prior) {
            ivec2 size = textureSize(ids, 0);
            ivec2 p = clamp(ivec2(uv * vec2(size)), ivec2(0), size-1);
            vec4 id = texelFetch(ids, p, 0);
            if (c.a == 0.0 || code(id) == 0) return c;
            int status = int(round(id.a * 255.0));
            float light = 0.65 + 0.35 * dot(c.rgb, vec3(0.299,0.587,0.114));
            if (differences != 0) {
                vec3 tone = status == 2 ? vec3(0.22,1.,0.60)
                    : status == 3 ? vec3(1.,0.21,0.27)
                    : status == 4 ? vec3(1.,0.68,0.08)
                    : status == 1 ? (prior ? vec3(1.,0.34,0.42) : vec3(1.,0.71,0.16))
                    : vec3(0.56,0.63,0.72);
                c.rgb = mix(c.rgb, tone * light, 0.86);
            }
            int focusId = code(id);
            int idx = focusId - 1;
            int width = textureSize(rowFlags, 0).x;
            if (texelFetch(rowFlags, ivec2(idx % width, idx / width), 0).r > 0.75) {
                if (outlineOnly == 0) c.rgb = mix(c.rgb, vec3(0.07,0.86,1.), 0.27);
                ivec2 dx = ivec2(2,0), dy = ivec2(0,2);
                if (code(texelFetch(ids, max(p-dx, ivec2(0)), 0)) != focusId ||
                    code(texelFetch(ids, min(p+dx, size-1), 0)) != focusId ||
                    code(texelFetch(ids, max(p-dy, ivec2(0)), 0)) != focusId ||
                    code(texelFetch(ids, min(p+dy, size-1), 0)) != focusId)
                    c.rgb = vec3(0.10,0.91,1.);
            }
            return c;
        }
        void main() {
            vec4 c = mix(shade(texture(oldView, uv),oldIds,true),
                         shade(texture(newView, uv),newIds,false), amount);
            fragColor = vec4(c.rgb / max(0.0001, c.a), c.a);
        }""")
    return gpu.shader.create_from_info(info)


class _Target:
    """Depth, material and exact row ID use the same visible fragment."""
    def __init__(self, gpu, size):
        self.color = gpu.types.GPUTexture(size, format="RGBA8")
        self.ids = gpu.types.GPUTexture(size, format="RGBA8")
        self.depth = gpu.types.GPUTexture(size, format="DEPTH_COMPONENT32F")
        self.buffer = gpu.types.GPUFrameBuffer(depth_slot=self.depth, color_slots=(self.color, self.ids))

    def pick(self, x, y):
        with self.buffer.bind():
            sample = self.buffer.read_color(x, y, 1, 1, 4, 1, 'UBYTE')
            sample.dimensions = 4
            return sample[0] + 256*sample[1] + 65536*sample[2] - 1


def _batches(folder, side, report, shader, white, statuses, textures, alternate=None):
    import gpu
    from gpu_extras.batch import batch_for_shader

    def texture(layer, key):
        if key == "solid":
            return white
        if (layer, key) not in textures:
            pixels = np.load(folder / (layer + "-" + str(int(key)) + ".npy"), allow_pickle=False)
            data = gpu.types.Buffer('FLOAT', pixels.size, pixels.astype(np.float32).ravel())
            textures[layer, key] = gpu.types.GPUTexture((pixels.shape[1], pixels.shape[0]), format='RGBA8', data=data)
        return textures[layer, key]

    if not report["batches"]:
        return []
    mesh = np.memmap(folder / (side + ".bin"), mode="r", dtype=np.float32).reshape(-1, 12)
    result = []
    # Pair the two possible albedo maps once. Changing a choice updates the
    # per-row lookup texture only, even when materials and UVs come from
    # different versions. Multi-slot meshes always keep their own bindings.
    groups = {}
    other = "after" if side == "before" else "before"
    for key, spans in report["batches"].items():
        for span in spans:
            row = span[2]
            peer = alternate[row][0] if alternate and row in alternate else "solid"
            groups.setdefault((key, peer), []).append(span)
    for (key, peer), spans in groups.items():
        chunk = np.concatenate([mesh[start:start+n] for start, n, _ in spans])
        identity = np.empty((len(chunk), 2), np.float32)
        offset = 0
        for _, n, row in spans:
            if not 0 <= row < 0xffffff:
                raise ValueError("Invalid preview row")
            identity[offset:offset+n] = (row + 1, statuses.get(row, 0))
            offset += n
        batch = batch_for_shader(shader, "TRIS", {
            "identity": identity, "point": chunk[:, :3], "surfaceNormal": chunk[:, 3:6],
            "texCoord": chunk[:, 6:8], "tint": chunk[:, 8:],
        })
        result.append((batch, texture(side, key), texture(other, peer)))
    return result


class InteractivePreview(bim_compare.Viewport):
    def __init__(self, folder, groups=None, exchange=None):
        import gpu
        from gpu_extras.batch import batch_for_shader

        super().__init__(bim_ai._viewport()[1])
        self.exchange = exchange
        self.lookup = {}
        self.shader = _geometry_shader(gpu, exchange is not None)
        self.mix = _mix_shader(gpu)
        self.quad = batch_for_shader(self.mix, 'TRI_STRIP', {'corner': [(-1,-1),(1,-1),(-1,1),(1,1)]})
        self.size = self.last_view = None
        self.targets = []
        self.side = 'after'
        self.opacity = .5
        self.selection = self.flags = None
        self.groups = groups
        self.selection_hint = None
        self.clicks = []
        self.load(folder)

    def load(self, folder):
        """Build new GPU batches first so a failed edit keeps the prior view usable."""
        import gpu

        white = gpu.types.GPUTexture((1, 1), format='RGBA8', data=gpu.types.Buffer('FLOAT', 4, [1.0]*4))
        layers, names = [], {}
        result = folder / "result.json"
        info = json.loads(result.read_text(encoding="utf-8")) if result.exists() else {}
        details = info.get("details", [])
        palette = ({"modified": 4, "added": 2, "missing": 3} if info.get("exchange")
                   else {"modified": 1, "recovered": 2})
        statuses = {d["id"]: palette.get(d["status"], 0) for d in details}
        bounds = []
        textures = {}
        for index, name in enumerate(('before', 'after')):
            report = json.loads((folder / (name + ".json")).read_text(encoding='utf-8'))
            names.update({int(k): v for k, v in report["names"].items()})
            alternate = self.exchange.appearance[1-index] if self.exchange else None
            layers.append(_batches(folder, name, report, self.shader, white, statuses, textures, alternate))
            if report["batches"]:
                bounds.append((report["low"], report["high"]))
        if self.exchange:
            names.pop(len(details), None)  # geometry outside the editable review
            self.low, self.high = self.exchange.extent(names, "overlay")
        else:
            self.low = np.min([b[0] for b in bounds], axis=0)
            self.high = np.max([b[1] for b in bounds], axis=0)
        self.layers, self.names = layers, names
        self.selection = PreviewSelection(names, details, self.selection, self.groups)
        self.drag = None
        self.last_view = self.flags = None
        self.clicks.clear()

    def inspect(self, message):
        selection = self.selection
        previous, version = selection.matches, selection.version
        result = None
        if message.get("operation") == "projectGroup":
            if not selection.groups:
                raise LinkError("BLEND_GROUP_IO")
            result = selection.groups.project(message, selection)
        else:
            selection.update(message)
        if version != selection.version:
            self.drag = None
            if previous is not selection.matches:
                # Visibility has to be applied before depth testing so the
                # revealed geometry is both visible and pickable.
                self.last_view = None
            self.flags = None
            area = bim_compare._area(self.pointer)
            if area:
                area.tag_redraw()
        return result if result is not None else selection.report(message.get("since"))

    def _row_flags(self, gpu):
        # R8 per row: hidden, visible, selected. Changing a selection only
        # refreshes this small lookup texture, never the geometry buffers.
        if self.flags is None:
            count = max(self.names) + 1
            width = min(count, 4096)
            height = (count + width - 1) // width
            values = np.zeros(width * height, np.float32)
            if self.selection.matches is self.selection.all:
                values.fill(.5)
            else:
                values[list(self.selection.matches)] = .5
            values[list(self.selection.rows)] = 1.
            data = gpu.types.Buffer("FLOAT", values.size, values)
            self.flags = gpu.types.GPUTexture((width, height), format="R8", data=data)
        return self.flags

    def _pick(self, amount, u, v, extend):
        x, y = (min(n-1, max(0, int(f*n))) for f, n in zip((u, v), self.size))
        # Prefer the most visible side. A second click cycles overlapping
        # pieces. A zero-opacity layer must never capture a click.
        hits = []
        for i in ((1, 0) if amount >= .5 else (0, 1)):
            if (amount if i else 1-amount) > 0:
                row = self.targets[i].pick(x, y)
                if row in self.selection.matches and row not in hits:
                    hits.append(row)
        if extend == "subtract":
            self.selection.select(hits[:1], "subtract")
        else:
            self.selection.pick(hits, extend)
        self.flags = None

    def show(self, side, opacity=.5, action=None):
        if (side not in ('before', 'after', 'overlay', 'result') or (side == 'result' and not self.exchange)
                or type(opacity) not in (float, int)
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
            bounds = self.exchange.extent(self.selection.matches, side, environment=True, reserve=True) if self.exchange else None
            self.frame(area, *(bounds or (self.low, self.high)), "POST_PIXEL")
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
                self.targets.append(_Target(gpu, size))
            self.size = size
            self.last_view = None
        matrix = rv.perspective_matrix
        combined = self.side == "result"
        view = (combined, tuple(tuple(row) for row in matrix))
        if view == self.last_view:
            return
        eye = rv.view_matrix.inverted().translation
        # Combined geometry must share one depth and picking buffer.
        for index, layer in enumerate(self.layers):
            target = self.targets[0 if combined else index]
            with target.buffer.bind():
                gpu.state.viewport_set(0, 0, *size)
                gpu.state.depth_mask_set(True)
                gpu.state.depth_test_set('LESS_EQUAL')
                gpu.state.blend_set('NONE')
                if not combined or index == 0:
                    gpu.state.active_framebuffer_get().clear(color=(0.,0.,0.,0.), depth=1.)
                self.shader.bind()
                self.shader.uniform_float('projectionView', matrix)
                self.shader.uniform_float('eye', eye)
                self.shader.uniform_sampler('rowFlags', self._row_flags(gpu))
                if self.exchange:
                    key = "result" if combined else index
                    if key not in self.lookup:
                        table = self.exchange.result if combined else self.exchange.sources[index]
                        self.lookup[key] = self.exchange.texture(gpu, table)
                    self.shader.uniform_sampler("placement", self.lookup[key])
                    self.shader.uniform_int("sourceLayer", index)
                for batch, texture, alternate in layer:
                    if self.exchange:
                        self.shader.uniform_sampler("otherAlbedo", alternate)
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
            amount = {"before": 0., "after": 1., "overlay": self.opacity, "result": 0.}[self.side]
            for click in self.clicks:
                if isinstance(click, Gesture):
                    layers = [t for t, alpha in zip(self.targets, (1-amount, amount)) if alpha > 0]
                    ids = click.hits(self.size, layers)
                    if ids is not None:
                        self.selection.select(ids, click.mode)
                        self.flags = None
                else:
                    self._pick(amount, *click)
            self.clicks.clear()
            self.mix.bind()
            self.mix.uniform_sampler("oldView", self.targets[0].color)
            second = self.targets[0 if self.side == "result" else 1]
            self.mix.uniform_sampler("newView", second.color)
            self.mix.uniform_sampler("oldIds", self.targets[0].ids)
            self.mix.uniform_sampler("newIds", second.ids)
            self.mix.uniform_sampler("rowFlags", self._row_flags(gpu))
            self.mix.uniform_int("differences", int(self.selection.colors and self.side != "result"))
            self.mix.uniform_float("amount", amount)
            self.mix.uniform_int("outlineOnly", int(self.side == "result"))
            self.quad.draw(self.mix)
            if self.drag:
                self.drag.draw(gpu)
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
        caption = {"before":"Antes", "after":"Después", "result":"Resultado combinado",
                   "overlay":f"Antes {1-self.opacity:.0%}    /    Después {self.opacity:.0%}"}[self.side]
        caption = "LUMORA    /    " + caption
        if self.selection.tool != 'click':
            caption += '    /    ' + ('Rectángulo' if self.selection.tool == 'box' else 'Lazo')
        if len(self.selection.rows) > 1:
            caption += f"    /    {len(self.selection.rows)} seleccionadas"
        elif self.selection.active is not None:
            caption += "    /    " + self.names[self.selection.active][:45]
        if self.selection.isolated is not None or self.selection.filter != "all":
            caption += f"    /    {len(self.selection.matches)} de {len(self.names)}"
        blf.position(0, (context.region.width-blf.dimensions(0, caption)[0])/2, context.region.height-57, 0)
        blf.color(0, .92, .95, 1., 1.)
        blf.draw(0, caption)
        if self.selection_hint:
            text = self.selection_hint()
            if text:
                x = max(6, (context.region.width - blf.dimensions(0, text)[0]) / 2)
                blf.position(0, x, context.region.height - 80, 0)
                blf.color(0, .5, .92, 1., 1.)
                blf.draw(0, text)

    def close(self):
        if not self.handler:
            return
        self.drag = None
        self.clicks.clear()
        super().close()
        self.targets.clear()
        self.layers.clear()
        self.lookup.clear()
        self.shader = self.mix = self.quad = self.flags = None
