"""Screen-space gestures for the staged preview. Coordinates start at bottom left."""
import math

import numpy as np


def _inside(points, x, y, width, height):
    """Even-odd fill at pixel centres. Toggle at each crossing, including on concave paths."""
    crossings = np.zeros((height, width + 1), dtype=np.uint8)
    a = points[-1]
    for b in points:
        (x0, y0), (x1, y1) = (a, b) if a[1] <= b[1] else (b, a)
        a = b
        lo = max(0, math.ceil(y0 - y - .5))
        hi = min(height, math.ceil(y1 - y - .5))
        if hi <= lo:
            continue
        lines = np.arange(lo, hi)
        edge = x0 + (lines + y + .5 - y0) * ((x1 - x0) / (y1 - y0))
        columns = np.clip(np.ceil(edge - x - .5), 0, width).astype(np.intp)
        crossings[lines, columns] ^= 1
    np.bitwise_xor.accumulate(crossings, axis=1, out=crossings)
    return crossings[:, :width].view(np.bool_)


class Gesture:
    def __init__(self, shape, mode, size, start):
        self.shape, self.mode, self.size = shape, mode, size
        self.points = [start, start]

    def move(self, point):
        if self.shape == "lasso" and math.dist(self.points[-2], point) >= 3:
            self.points.append(point)
        else:
            self.points[-1] = point

    def outline(self):
        if self.shape == "lasso":
            return self.points + [self.points[0]]
        (x, y), (u, v) = self.points
        return [(x, y), (u, y), (u, v), (x, v), (x, y)]

    def draw(self, gpu):
        from gpu_extras.batch import batch_for_shader
        shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": [(x, y, 0) for x, y in self.outline()]})
        shader.bind()
        shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        color = (1., .42, .32, 1.) if self.mode == 'subtract' else (.12, .9, 1., 1.)
        for width, tone in ((4., (.02, .07, .11, .85)), (2., color)):
            shader.uniform_float("lineWidth", width)
            shader.uniform_float("color", tone)
            batch.draw(shader)

    def hits(self, size, targets):
        # One bounded readback per visible layer, only on mouse release.
        sx, sy = (n / d for n, d in zip(size, self.size))
        points = [(x*sx, y*sy) for x, y in self.points]
        xs, ys = zip(*points)
        x, y = max(0, math.floor(min(xs))), max(0, math.floor(min(ys)))
        w = min(size[0], math.ceil(max(xs))) - x
        h = min(size[1], math.ceil(max(ys))) - y
        if w <= 0 or h <= 0:
            return set()
        mask = _inside(points, x, y, w, h) if self.shape == "lasso" else None
        if mask is not None and not mask.any():
            return None
        ids = set()
        for target in targets:
            with target.buffer.bind():
                samples = target.buffer.read_color(x, y, w, h, 4, 1, 'UBYTE')
                samples.dimensions = w*h*4
                rgba = np.frombuffer(samples, dtype='<u4').reshape(h, w)
                codes = (rgba if mask is None else rgba[mask]) & 0xffffff
                ids.update(int(code) - 1 for code in np.unique(codes) if code)
        return ids
