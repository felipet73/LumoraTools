"""Temporary guidance for Blender RNA controls. Never execute operator names from AI."""
from functools import wraps
import bpy

FIELDS = {"LOCATION": "Ubicación", "ROTATION": "Rotación", "SCALE": "Escala",
          "DIMENSIONS": "Dimensiones", "CURSOR": "Ubicación del cursor 3D"}
TOGGLES = {"SNAP": ("use_snap", "Ajuste"), "GIZMO": ("show_gizmo", "Gizmos"),
           "OVERLAYS": ("show_overlays", "Superposiciones"), "XRAY": ("show_xray", "Rayos X")}
SHADING = {"SOLID": "Sólido", "WIREFRAME": "Estructura", "MATERIAL": "Previsualización de material"}
LABELS = {"OBJECT": "Modo Objeto", **FIELDS, **SHADING,
          **{key + "_" + suffix: verb + " · " + title for key, (_, title) in TOGGLES.items()
             for suffix, verb in (("ON", "Activar"), ("OFF", "Desactivar"))}}
ACTIVE = {}


def prop(ctx, target):
    obj = ctx.active_object
    if target == "CURSOR":
        return ctx.scene.cursor, "location"
    if target == "ROTATION" and obj:
        return obj, {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
            obj.rotation_mode, "rotation_euler")
    if target in FIELDS:
        return obj, target.lower()
    if target == "OBJECT":
        return None, "object.mode_set"
    if target.startswith("SNAP_"):
        return ctx.tool_settings, "use_snap"
    view = ctx.space_data
    if not view or view.type != "VIEW_3D":
        return None, ""
    if target in SHADING:
        return view.shading, "type"
    key = target.split("_")[0]
    if key == "XRAY":
        return view.shading, "show_xray_wireframe" if view.shading.type == "WIREFRAME" else "show_xray"
    return (view.overlay if key == "OVERLAYS" else view), TOGGLES[key][0]


def check(ctx, target, acknowledged):
    if target == "OBJECT":
        if ctx.mode != "OBJECT":
            raise ValueError("Cambia a modo Objeto.")
        return
    owner, attr = prop(ctx, target)
    if target in FIELDS:
        if not owner or (target != "CURSOR" and not owner.select_get()):
            raise ValueError("Selecciona un objeto activo para revisar el campo.")
        if not acknowledged:
            raise ValueError("Comprueba los valores del campo antes de continuar.")
        return
    if not owner:
        raise ValueError("Verifica este paso desde la vista 3D.")
    if target.startswith("XRAY_") and owner.type not in ("SOLID", "WIREFRAME"):
        raise ValueError("Usa el sombreado Sólido o Estructura para comprobar Rayos X.")
    if getattr(owner, attr) != (target if target in SHADING else target.endswith("_ON")):
        raise ValueError("Revisa el control indicado · " + LABELS[target])


def mirror(layout, ctx, target):
    """The same live property also works for C-drawn controls like Item > Dimensions."""
    owner, attr = prop(ctx, target)
    if not owner or (target in FIELDS and target != "CURSOR" and not owner.select_get()):
        return
    row = layout.row(align=True)
    row.alert = True
    row.label(text="", icon="TRIA_RIGHT")
    if target in SHADING:
        row.prop_enum(owner, attr, target, text=LABELS[target])
    else:
        row.prop(owner, attr, text="" if target in FIELDS else LABELS[target])


def header_field(panel, ctx):
    if ACTIVE.get("target") == "DIMENSIONS" and ctx.mode == "OBJECT":
        mirror(panel.layout, ctx, "DIMENSIONS")


class _Layout:
    """Decorate only matching controls in the original Python draw function."""
    def __init__(self, layout, target, owner, attr):
        self.__dict__.update(layout=layout, target=target, owner=owner, attr=attr)

    def __setattr__(self, key, value):
        setattr(self.layout, key, value)

    def __getattr__(self, key):
        method = getattr(self.layout, key)
        if key in {"row", "column", "box", "split", "grid_flow", "column_flow"}:
            return lambda *a, **kw: _Layout(method(*a, **kw), self.target, self.owner, self.attr)
        if key not in {"prop", "operator", "operator_menu_enum"}:
            return method

        def control(*args, **kwargs):
            matches = (len(args) >= 2 and args[1] == self.attr and args[0] == self.owner if key == "prop"
                       else args and args[0] == ("view3d.toggle_xray" if self.target.startswith("XRAY_") else self.attr))
            if not matches:
                return method(*args, **kwargs)
            row = self.layout.row(align=True)
            row.alert = True
            row.label(text="", icon="TRIA_RIGHT")
            if self.target in SHADING:
                # Preserve the native group, with the requested mode indicated separately in the guide.
                row.label(text=LABELS[self.target])
            return getattr(row, key)(*args, **kwargs)
        return control


class _Panel:
    def __init__(self, panel, layout):
        self.panel = panel
        self.layout = layout

    def __getattr__(self, name):
        return getattr(self.panel, name)


def decorate(original, target):
    @wraps(original)
    def draw(panel, ctx):
        if ACTIVE.get("target") != target:
            return original(panel, ctx)
        layout = _Layout(panel.layout, target, *prop(ctx, target))
        return original(_Panel(panel, layout), ctx)
    return draw


def sync(ctx, target=None):
    """Restore the original callback in place, preserving other extensions and their order."""
    if target not in LABELS:
        target = None
    if ACTIVE.get("target") == target:
        return
    if ACTIVE.get("target") == "DIMENSIONS":
        bpy.types.VIEW3D_HT_header.remove(header_field)
    if "slot" in ACTIVE:
        funcs, wrapper, original = ACTIVE["slot"]
        if wrapper in funcs:
            funcs[funcs.index(wrapper)] = original
    ACTIVE.clear()
    if target:
        ACTIVE["target"] = target
        if target == "DIMENSIONS":
            bpy.types.VIEW3D_HT_header.prepend(header_field)
        else:
            name = ("VIEW3D_PT_view3d_cursor" if target == "CURSOR" else
                    "OBJECT_PT_transform" if target in FIELDS else "VIEW3D_HT_header")
            panel = getattr(bpy.types, name, None)
            if panel and hasattr(panel, "draw"):
                # Blender versions without this list still show the RNA control in the guide.
                panel.append(header_field)
                panel.remove(header_field)
                funcs = getattr(panel.draw, "_draw_funcs", ())
                if isinstance(funcs, list):
                    for i, fn in enumerate(funcs):
                        if (getattr(fn, "__module__", "").startswith("bl_ui.")
                                and getattr(fn, "__qualname__", "") == name + ".draw"):
                            wrapper = decorate(fn, target)
                            ACTIVE["slot"] = funcs, wrapper, fn
                            funcs[i] = wrapper
                            break
    if ctx and ctx.screen:
        for area in ctx.screen.areas:
            if area.type in {"PROPERTIES", "VIEW_3D"}:
                area.tag_redraw()
