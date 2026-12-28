"""Run a single Revit review transaction cooperatively on Blender's UI thread."""
import time

import bpy


_PHASES = {
    "check": "Revisando vínculos",
    "links": "Comprobando dependencias",
    "validate": "Validando selección",
    "mesh": "Preparando mallas y materiales",
    "install": "Aplicando piezas",
    "remove": "Procesando bajas",
    "save": "Guardando historial y resultado",
}


class Progress:
    """Counters describe completed work in this phase, never committed objects."""

    def __init__(self, review):
        self.review = review
        self.numbers = {r.key: r.number for r in review.rows}
        self.steps = review.apply_steps()
        self.start = time.monotonic()
        self.stage = 1
        self.phase, self.done, self.total, self.key = "check", 0, len(review.rows), None
        self.timer = self.handler = self.wm = None

    def open(self, context):
        self.wm = context.window_manager
        self.timer = self.wm.event_timer_add(.035, window=context.window)
        self.handler = bpy.types.SpaceView3D.draw_handler_add(self.paint, (), "WINDOW", "POST_PIXEL")
        self.wm.progress_begin(0, 100)

    def advance(self):
        # Yield even for trivial records. Always paint a new stage before
        # starting its work, especially the final indivisible history write.
        until = time.monotonic() + .025
        for _ in range(1024 if self.phase in {"check", "links", "validate"} else 256):
            previous = self.phase
            try:
                self.phase, self.done, self.total, self.key = next(self.steps)
            except StopIteration as end:
                return end.value
            if self.phase != previous:
                self.stage += 1
                break
            if time.monotonic() >= until:
                break
        if self.wm:
            self.wm.progress_update(self.percent)
        return None

    def close(self):
        try:
            # GeneratorExit runs the same rollback as a failed history save.
            self.steps.close()
        finally:
            # Blender may retain the registered operator for undo. Release
            # the per-piece map, PBR resources and preview samples now.
            self.numbers.clear()
            self.review = None
            if self.handler is not None:
                bpy.types.SpaceView3D.draw_handler_remove(self.handler, "WINDOW")
                self.handler = None
            if self.timer is not None:
                self.wm.event_timer_remove(self.timer)
                self.timer = None
                self.wm.progress_end()

    @property
    def percent(self):
        return 100 * self.done // max(1, self.total) if self.phase != "save" else 100

    @property
    def elapsed(self):
        seconds = int(time.monotonic() - self.start)
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    @property
    def counter(self):
        if self.phase == "save":
            return f"Marcadas · {self.review.total}"
        return f"{self.done} de {self.total}  ·  {self.percent} %"

    def panel(self, box):
        box.label(text=f"Revit → Blender · Etapa {self.stage}", icon="TIME")
        box.label(text=_PHASES[self.phase])
        if hasattr(box, "progress"):
            box.progress(factor=self.percent / 100, type="BAR", text=self.counter)
        else:
            box.label(text=self.counter)
        box.label(text=f"Tiempo · {self.elapsed}")
        if self.key in self.numbers:
            box.label(text=f"ID de Revit · {self.numbers[self.key]}")
        if self.review.report and self.review.report.failed:
            box.label(text=f"Incidencias · {len(self.review.report.failed)}", icon="ERROR")
        if self.phase != "save":
            box.label(text="Esc · Volver a la revisión")

    def paint(self):
        # Also visible when the N panel is collapsed or scrolled down.
        import blf
        import gpu
        from gpu_extras.batch import batch_for_shader

        context = bpy.context
        if context.scene != self.review.scene:
            return
        scale = context.preferences.system.ui_scale
        width = min(358, context.region.width / scale - 24)
        if width < 290 or context.region.height < 140 * scale:
            return
        left = (context.region.width - width * scale) / 2
        bottom = context.region.height - 130 * scale
        shader = gpu.shader.from_builtin("UNIFORM_COLOR" if bpy.app.version >= (4, 0) else "2D_UNIFORM_COLOR")

        def rect(x, y, w, h, color):
            pts = [(left + u * scale, bottom + v * scale)
                   for u, v in ((x, y), (x+w, y), (x+w, y+h), (x, y+h))]
            batch = batch_for_shader(shader, "TRIS", {"pos": pts}, indices=((0, 1, 2), (0, 2, 3)))
            shader.bind()
            shader.uniform_float("color", color)
            batch.draw(shader)

        def label(x, y, text, size, color):
            if bpy.app.version < (4, 0):
                blf.size(0, round(size * scale), 72)
            else:
                blf.size(0, round(size * scale))
            blf.color(0, *color, 1)
            blf.position(0, left + x * scale, bottom + y * scale, 0)
            blf.draw(0, text)

        blend = gpu.state.blend_get()
        try:
            gpu.state.blend_set("ALPHA")
            rect(0, 0, width, 96, (.025, .034, .046, .96))
            rect(16, 33, width-32, 6, (.16, .21, .25, 1))
            rect(16, 33, (width-32)*self.percent/100, 6, (.13, .76, .9, 1))
            label(16, 73, f"REVIT  →  BLENDER    /    ETAPA {self.stage}", 11, (.42, .86, 1))
            label(width-60, 73, self.elapsed, 12, (.78, .84, .91))
            label(16, 50, _PHASES[self.phase], 14, (1, 1, 1))
            label(16, 12, self.counter, 12, (.8, .88, .94))
            if self.key in self.numbers:
                number = str(self.numbers[self.key])
                if len(number) <= 11:
                    label(width-110, 12, "ID " + number, 12, (.8, .88, .94))
        finally:
            gpu.state.blend_set(blend)
