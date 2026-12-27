"""Transient, scene-scoped 3D review. No geometry in the .blend or IFC."""
from itertools import product
import bpy

_handle=None
_scene=None
_lines=None


def segments(path):
    return [p for edge in zip(path,path[1:]) for p in edge]


def outline(box):
    corners=list(product(*zip(*box)))
    return [p for i,c in enumerate(corners) for d in (1,2,4) if not i&d for p in (c,corners[i|d])]


def geometry(review, scale):
    layers=[[],[],[],[]]
    for original, resolved, obstacles, taps in review:
        layers[0].extend(segments(original))
        if resolved:
            layers[1].extend(segments(resolved))
        for bounds,steel in obstacles:
            layers[2 if steel else 3].extend(outline(bounds))
        for tap in taps:
            layers[3].extend(outline(([q-.05 for q in tap],[q+.05 for q in tap])))
    return [[tuple(v/scale for v in p) for p in layer] for layer in layers]


def _draw():
    if not _lines or bpy.context.scene!=_scene:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader=gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    depth=gpu.state.depth_test_get()
    blend=gpu.state.blend_get()
    try:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('ALPHA')
        for points,color,width in zip(_lines,[(1,.08,.04,.9),(0,1,.9,1),(1,.18,.65,.8),(1,.67,.05,.75)],(4,4,1,2)):
            if not points:
                continue
            shader.bind()
            shader.uniform_float("viewportSize",gpu.state.viewport_get()[2:])
            shader.uniform_float("lineWidth",width)
            shader.uniform_float("color",color)
            batch_for_shader(shader,'LINES',{"pos":points}).draw(shader)
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)


def _refresh():
    for w in bpy.context.window_manager.windows:
        for area in w.screen.areas:
            if area.type=="VIEW_3D":
                area.tag_redraw()


def clear(*_):
    global _handle,_lines,_scene
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle,'WINDOW')
        _handle=None
    _lines=_scene=None
    if clear in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(clear)
    _refresh()
    return dict(count=0)


def show(scene, scale, review):
    global _handle,_lines,_scene
    clear()
    if review:
        _lines=geometry(review,scale)
        _scene=scene
        if not bpy.app.background:
            _handle=bpy.types.SpaceView3D.draw_handler_add(_draw,(),'WINDOW','POST_VIEW')
            bpy.app.handlers.load_pre.append(clear)
        _refresh()
    return dict(count=len(review))
