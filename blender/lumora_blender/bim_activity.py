"""Frame a verified project selection in the actual scene, outside preview mode."""
import re

import bpy

from . import bim_ai, bim_compare, bim_draft, bim_restore
from .bim_diff_worker import _persistent_id, _properties
from .bim_preview_groups import _key
from .link import LinkError
from .scene_edit import _uid


def status():
    # Never export a local path. Loading a different file under the same name
    # also invalidates an in-flight focus request.
    return {"model": bim_draft.model_key(),
            "document": bim_draft._digest([bim_draft._session, bpy.data.filepath, _uid(bpy.context.scene)]),
            "importElements": True, "editableElements": True, "busy": bim_compare.active() or bim_restore._current is not None}


def check(document):
    state = status()
    if state["busy"]:
        raise LinkError("BLEND_ACTIVITY_BUSY")
    if document != state["document"]:
        raise LinkError("BIM_DRAFT_CHANGED")
    if bpy.context.mode != "OBJECT":
        raise LinkError("AI_OBJECT_MODE")
    return state


def resolve(keys):
    if (not isinstance(keys, list)
            or not 1 <= len(keys) <= 400000
            or any(not isinstance(k, str) or not re.fullmatch("[a-f0-9]{64}", k) for k in keys)
            or len(set(keys)) != len(keys)):
        raise LinkError("BLEND_GROUP_STALE")

    context = bpy.context
    wanted = set(keys)
    matches = {}
    for obj in context.scene.objects:
        uid = _persistent_id(_properties(obj, identity_only=True))
        key = _key({"name": obj.name, "type": obj.type, "uid": uid})
        if key in wanted:
            # A duplicated identifier must not resolve via collection visibility.
            matches[key] = obj if key not in matches else None

    return matches


def focus(message):
    state = check(message.get("document"))
    if state["model"] != message.get("model"):
        raise LinkError("BLEND_GROUP_STALE")
    keys = message.get("members")
    matches = resolve(keys)
    context = bpy.context
    window, area, region = bim_ai._viewport()
    with context.temp_override(window=window, area=area, region=region):
        allowed = set(context.selectable_objects)
        selected = [obj for obj in matches.values() if obj is not None and obj in allowed
                    and not obj.hide_select and obj.visible_get(viewport=context.space_data)]
        ambiguous = sum(obj is None for obj in matches.values())
        counts = {"selected": len(selected), "total": len(keys),
                  "missing": len(keys) - len(matches), "ambiguous": ambiguous,
                  "blocked": len(matches) - ambiguous - len(selected)}
        if not selected:
            return counts
        frame(context, selected)
        return counts


def frame(context, selected):
    if not context.region_data or not bpy.ops.view3d.view_selected.poll():
        raise LinkError("BIM_NO_VIEWPORT")
    old = list(context.selected_objects)
    active = context.view_layer.objects.active
    perspective = context.region_data.view_perspective
    try:
        if perspective == "CAMERA":
            context.region_data.view_perspective = "PERSP"
        for obj in old:
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = selected[0]
        if "FINISHED" not in bpy.ops.view3d.view_selected(use_all_regions=False):
            raise RuntimeError
    except RuntimeError:
        for obj in selected:
            obj.select_set(False)
        for obj in old:
            obj.select_set(True)
        context.view_layer.objects.active = active
        context.region_data.view_perspective = perspective
        raise LinkError("BIM_NO_VIEWPORT") from None
    context.area.tag_redraw()
