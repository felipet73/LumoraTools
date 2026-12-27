"""Steel profiles, assemblies at the 3D cursor and a self-contained bridge study."""

import bpy
from mathutils import Matrix


def insert(ctx):
    from .metal_scene import Kit

    scene = ctx.scene
    o = scene.lumora_steel
    shape = o.metal_type
    bridge = shape == "BRIDGE"
    if bridge:
        scene = bpy.data.scenes.new("Lumora · Puente de acero")
        scene.unit_settings.system = "METRIC"
    kit = Kit(scene, scene.cursor.location, bridge)
    bolt, pin = o.metal_bolt / 1000, o.metal_pin / 1000
    try:
        if bridge:
            kit.bridge(o.metal_span, bolt, pin)
            scene.lumora_steel.metal_open = True
            scene.lumora_struct_view = "STEEL"
            ctx.window.scene = scene
            camera(ctx, 1)
        elif shape == "SPLICE":
            kit.splice((0, 0, 0), Matrix.Identity(3), bolt)
            for sign in (-1, 1):
                kit.profile(
                    (0.0275 * sign, 0, 0),
                    (o.metal_length * sign, 0, 0),
                    0.46,
                    0.24,
                    0.021,
                    0.014,
                    kit.paint,
                )
        elif shape == "HANGER":
            kit.profile((0, -0.5, -0.18), (0, 0.5, -0.18), 0.36, 0.36, 0.02, 0.014, kit.dark)
            kit.hanger((0, 0, 0), o.metal_length, pin, bolt)
        else:
            if o.metal_depth <= 2 * o.metal_flange or o.metal_width <= o.metal_web:
                raise ValueError("La sección debe dejar espacio para el alma y las dos alas.")
            column = shape == "COLUMN"
            end = (0, 0, o.metal_length) if column else (o.metal_length, 0, 0)
            kit.profile(
                (0, 0, 0),
                end,
                o.metal_depth / 1000,
                o.metal_width / 1000,
                o.metal_flange / 1000,
                o.metal_web / 1000,
                kit.dark,
                "IfcColumn" if column else "IfcBeam",
            )
    except Exception:
        if bridge:
            ctx.window.scene = o.id_data
            bpy.data.scenes.remove(scene)
        for obj in list(kit.root.all_objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for child in list(kit.root.children):
            bpy.data.collections.remove(child)
        bpy.data.collections.remove(kit.root)
        raise
    if not bridge:
        ctx.view_layer.update()
        for obj in ctx.selected_objects:
            obj.select_set(False)
        for obj in kit.root.all_objects:
            obj.select_set(True)
        ctx.view_layer.objects.active = kit.root.objects[0]


def camera(ctx, index):
    scene = ctx.scene
    obj = next(
        (x for x in scene.objects if x.type == "CAMERA" and x.get("lumora_bridge_camera") == index), None
    )
    if not obj:
        raise ValueError("Falta la cámara del puente")
    scene.camera = obj
    if scene.get("lumora_space_view"):
        # Restore the exact pre-isolation visibility before changing views.
        for part in scene.objects:
            if "lm_before_fan" in part:
                part.hide_viewport, part.hide_render = map(bool, part["lm_before_fan"])
                del part["lm_before_fan"]
        scene.lumora_space.exposeCage = index in (9, 10, 11, 12, 14, 16, 17, 18)
        scene.lumora_space.showSTM = index == 12
        scene.lumora_space.hideRebar = index in (12, 17, 18)
        if index in (17, 18, 20):
            for part in scene.objects:
                if part.type != "MESH":
                    continue
                part["lm_before_fan"] = [int(part.hide_viewport), int(part.hide_render)]
                visible = (
                    (part.get("lumora_stm") and part.get("Transferencia_pedestal"))
                    if index == 20
                    else part.get("Abanico_3D" if index == 17 else "Cajon")
                )
                part.hide_viewport = part.hide_render = not visible
        if index == 16:
            for part in scene.objects:
                if part.get("ifc_class") == "IfcReinforcingBar" and part.get("Apoyo"):
                    if not (
                        part.get("Horquilla_mm") or part.get("Cerco_llave_mm") or part.get("Collar_mm")
                    ):
                        part.hide_viewport = part.hide_render = True
    for area in ctx.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.camera = obj
            space.region_3d.view_perspective = "CAMERA"
            space.shading.color_type = "MATERIAL"
            area.tag_redraw()


class LUMORA_OT_metal(bpy.types.Operator):
    bl_idname = "lumora.metal"
    bl_label = "Elementos de acero estructural"
    bl_description = "Elige un perfil o una unión y configura sus dimensiones para crear el detalle en la escena"
    bl_options = {"UNDO"}
    view: bpy.props.IntProperty(default=0, options={"SKIP_SAVE"})

    def execute(self, ctx):
        if ctx.mode != "OBJECT":
            self.report({"WARNING"}, "Vuelve al modo Objeto")
            return {"CANCELLED"}
        try:
            if self.view:
                camera(ctx, self.view)
            else:
                insert(ctx)
        except (ValueError, RuntimeError, TypeError, AttributeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def draw(ui, ctx):
    from .structural_panel import _line

    o = ctx.scene.lumora_steel
    box = ui.box()
    box.prop(
        o,
        "metal_open",
        text="Acero estructural · Perfiles y uniones",
        icon="TRIA_DOWN" if o.metal_open else "TRIA_RIGHT",
        emboss=False,
    )
    if not o.metal_open:
        return
    if ctx.scene.get("lumora_detail"):
        box.label(text="Detalle · " + ctx.scene["lumora_detail"])
        for i, title in enumerate(("Unión completa", "Rosca y filete", "Placas de extremo"), 1):
            box.operator("lumora.metal", text=title, icon="CAMERA_DATA").view = i
        _line(
            box,
            "Vista independiente del empalme. Usa F12 para renderizar y el selector de escenas para volver al pórtico.",
            "INFO",
        )
        return
    box.prop(o, "metal_type", text="")
    bridge = o.metal_type == "BRIDGE"
    box.prop(o, "metal_span" if bridge else "metal_length")
    if o.metal_type in ("BEAM", "COLUMN"):
        for a, b in (("metal_depth", "metal_width"), ("metal_flange", "metal_web")):
            row = box.row()
            row.prop(o, a)
            row.prop(o, b)
    else:
        box.prop(o, "metal_bolt")
        if o.metal_type != "SPLICE":
            box.prop(o, "metal_pin")
    box.operator(
        "lumora.metal",
        text="Crear puente en otra escena" if bridge else "Insertar en cursor 3D",
        icon="ADD",
    ).view = 0
    if ctx.scene.camera and ctx.scene.camera.get("lumora_bridge_camera"):
        row = box.row(align=True)
        for i, title in enumerate(("Conjunto", "Horquilla", "Empalme"), 1):
            row.operator(
                "lumora.metal", text=title, depress=ctx.scene.camera.get("lumora_bridge_camera") == i
            ).view = i
        box.prop(ctx.scene, "frame_current", text="Montaje · 1 a 130")
        row = box.row(align=True)
        row.operator("screen.frame_jump", text="Inicio", icon="REW").end = False
        row.operator(
            "screen.animation_play",
            text="Pausa" if ctx.screen.is_animation_playing else "Reproducir",
            icon="PLAY",
        )
        row.operator("screen.frame_jump", text="Final", icon="FF").end = True
    _line(
        box,
        "El puente es conceptual. Para analizar perfiles I independientes usa Cálculo de acero.",
        "INFO",
    )
