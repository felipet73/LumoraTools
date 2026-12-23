"""Reversible, view-layer-local visibility and BIM review colors."""
import bpy

from .link import LinkError
from .scene_edit import _uid


# Linear viewport colors. No materials, mesh data or IFC attributes are edited.
COLORS = {
    "conflict": (0.95, 0.025, 0.055, 1.0),
    "low": (1.0, 0.39, 0.01, 1.0),
    "level": (0.45, 0.085, 1.0, 1.0),
}


class ReviewView:
    def __init__(self):
        self.scene_id = _uid(bpy.context.scene)
        self.layer_id = bpy.context.view_layer.as_pointer()
        self.visibility = {}
        self.colors = {}
        self.shading = None

    def check_layer(self):
        if bpy.context.view_layer.as_pointer() != self.layer_id:
            raise LinkError("BIM_VIEW_LAYER")

    def status(self):
        return {"colored": bool(self.colors), "changed": bool(self.visibility or self.colors)}

    def _set_hidden(self, obj, hidden):
        if obj.hide_get() == hidden:
            return
        uid = _uid(obj)
        self.visibility.setdefault(uid, (obj.hide_get(), obj.select_get()))
        obj.hide_set(hidden)

    def _restore_visibility(self):
        if not self.visibility:
            return
        scene = next((s for s in bpy.data.scenes if _uid(s) == self.scene_id), None)
        layer = scene and next((v for v in scene.view_layers if v.as_pointer() == self.layer_id), None)
        if layer:
            for obj in layer.objects:
                saved = self.visibility.get(_uid(obj))
                if saved is None:
                    continue
                hidden, was_selected = saved
                if obj.hide_get(view_layer=layer) != hidden:
                    obj.hide_set(hidden, view_layer=layer)
                    if was_selected and not hidden:
                        obj.select_set(True, view_layer=layer)
            layer.update()
        self.visibility.clear()

    def visibility_action(self, operation, targets, space):
        self.check_layer()
        layer = bpy.context.view_layer
        available = [o for o in targets if layer.objects.get(o.name) == o]
        if operation == "isolate":
            self._restore_visibility()
        for obj in available:
            self._set_hidden(obj, operation == "hide")
        layer.update()
        if operation == "hide":
            return len(targets) - len(available)
        # Do not change global disable-in-viewport, collection or local-view flags.
        visible = {o for o in available if o.visible_get(view_layer=layer, viewport=space)}
        if operation == "isolate":
            if not visible:
                self._restore_visibility()
                raise LinkError("BIM_NOT_VISIBLE")
            for obj in layer.objects:
                if obj.type == "MESH" and obj not in visible and obj.visible_get(view_layer=layer, viewport=space):
                    self._set_hidden(obj, True)
            layer.update()
        return len(targets) - len(visible)

    def _restore_colors(self):
        if self.colors:
            for obj in bpy.data.objects:
                saved = self.colors.get(_uid(obj))
                if saved and tuple(obj.color) == saved[1]:
                    obj.color = saved[0]
            self.colors.clear()
        if self.shading:
            pointer, mode, source = self.shading
            for screen in bpy.data.screens:
                for area in screen.areas:
                    for space in area.spaces:
                        if space.type == "VIEW_3D" and space.as_pointer() == pointer:
                            shading = space.shading
                            if shading.color_type == "OBJECT":
                                shading.color_type = source
                            if shading.type == "SOLID":
                                shading.type = mode
                            area.tag_redraw()
            self.shading = None

    def highlight(self, targets, space):
        self.check_layer()
        self._restore_colors()
        if not targets:
            return
        shading = space.shading
        self.shading = (space.as_pointer(), shading.type, shading.color_type)
        shading.type = "SOLID"
        shading.color_type = "OBJECT"
        for obj, issue in targets:
            original = tuple(obj.color)
            obj.color = COLORS[issue]
            self.colors[_uid(obj)] = (original, tuple(obj.color))

    def restore(self):
        self._restore_colors()
        self._restore_visibility()
