"""Lumora para Blender: vínculo con LumoraNet e IFC con Python y Bonsai."""

bl_info = {
    "name": "Lumora",
    "author": "Lumora",
    "version": (0, 2, 0),
    "blender": (3, 6, 0),
    "location": "Vista 3D › Barra lateral (N) › Lumora",
    "description": "Vincula Blender con LumoraNet: cuantifica, crea IFC con Bonsai/IfcOpenShell, guarda modelos en Archivos y renderiza Interiorismo.",
    "category": "Import-Export",
}

import os  # noqa: E402
import webbrowser  # noqa: E402

import bpy  # noqa: E402
from bpy.props import BoolProperty, StringProperty  # noqa: E402
from bpy_extras.io_utils import ExportHelper  # noqa: E402

from . import interior, interior_plan, model_files, scene  # noqa: E402
from .link import LinkServer, MainThreadQueue  # noqa: E402

_queue = MainThreadQueue()
_server = None


def _prefs():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def _web_url() -> str:
    prefs = _prefs()
    return (prefs.web_url if prefs and prefs.web_url else None) or os.environ.get(
        "LUMORA_WEB_URL", "http://127.0.0.1:4305/tools/"
    )


def _drain():
    _queue.drain()
    return 0.1 if _server is not None else None


def start_link() -> LinkServer:
    global _server
    if _server is None:
        server = LinkServer(
            "blender",
            "Blender",
            {**scene.HANDLERS, **interior.HANDLERS},
            web_url=_web_url(),
            # Cycles renders can take long; the panel waits up to an hour.
            dispatch=lambda fn: _queue.submit(fn, timeout=3600),
            max_body=model_files.LINK_BODY,
        )
        server.start()
        _server = server
        if not bpy.app.timers.is_registered(_drain):
            bpy.app.timers.register(_drain, first_interval=0.1, persistent=True)
    return _server


def stop_link():
    global _server
    if _server is not None:
        _server.stop()
    _server = None
    if bpy.app.timers.is_registered(_drain):
        bpy.app.timers.unregister(_drain)


class LUMORA_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    web_url: StringProperty(
        name="Dirección de LumoraNet",
        description="URL HTTPS de LumoraNet (o http://127.0.0.1:4305/tools/ en desarrollo)",
        default="",
    )

    allow_scripts: BoolProperty(
        name="Permitir scripts de Interiorismo",
        description="Deja que Interiorismo ejecute scripts escritos por la IA después de que los revises en el panel",
        default=False,
    )

    def draw(self, context):
        self.layout.prop(self, "web_url")
        self.layout.label(text="Vacío: usa LUMORA_WEB_URL o el servidor local de desarrollo.")
        self.layout.prop(self, "allow_scripts")
        self.layout.label(text="Los scripts se revisan en el navegador y aquí se vuelven a validar.")


class LUMORA_OT_open(bpy.types.Operator):
    bl_idname = "lumora.open"
    bl_label = "Abrir Lumora"
    bl_description = "Abre el panel de LumoraNet en el navegador, vinculado con esta sesión de Blender"

    def execute(self, context):
        try:
            server = start_link()
            webbrowser.open(server.panel_url())
        except Exception as exc:  # shown in the status bar
            self.report({"ERROR"}, f"No se pudo abrir el vínculo: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Lumora vinculado en el puerto {server.port}")
        return {"FINISHED"}


class LUMORA_OT_open_interior(bpy.types.Operator):
    bl_idname = "lumora.open_interior"
    bl_label = "Abrir Interiorismo"
    bl_description = "Abre Interiorismo de LumoraNet vinculado con Blender para renders de producción"

    def execute(self, context):
        try:
            server = start_link()
            webbrowser.open(interior_plan.interior_url(server.web_url, server.port, server.token))
        except Exception as exc:
            self.report({"ERROR"}, f"No se pudo abrir Interiorismo: {getattr(exc, 'code', exc)}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Interiorismo vinculado en el puerto {server.port}")
        return {"FINISHED"}


class LUMORA_OT_copy_code(bpy.types.Operator):
    bl_idname = "lumora.copy_code"
    bl_label = "Copiar código"
    bl_description = "Copia el código de vínculo para pegarlo en Interiorismo (Blender › Vincular)"

    def execute(self, context):
        if _server is None:
            return {"CANCELLED"}
        context.window_manager.clipboard = interior_plan.link_code(_server.port, _server.token)
        self.report({"INFO"}, "Código copiado")
        return {"FINISHED"}


class LUMORA_OT_stop(bpy.types.Operator):
    bl_idname = "lumora.stop"
    bl_label = "Cerrar vínculo"
    bl_description = "Cierra el vínculo local; el panel del navegador deja de tener acceso a Blender"

    def execute(self, context):
        stop_link()
        return {"FINISHED"}


class LUMORA_OT_export_ifc(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.export_ifc"
    bl_label = "Crear IFC"
    bl_description = "Crea un IFC 4 de la escena (o exporta el proyecto activo de Bonsai)"
    filename_ext = ".ifc"
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def execute(self, context):
        try:
            data = scene.ifc_bytes()
        except Exception as exc:
            code = getattr(exc, "code", str(exc))
            msg = {
                "IFC_UNAVAILABLE": "Instala Bonsai (o IfcOpenShell) para crear IFC.",
                "NO_ELEMENTS": "La escena no tiene mallas visibles.",
            }.get(code, code)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        with open(self.filepath, "wb") as fh:
            fh.write(data)
        self.report({"INFO"}, f"IFC guardado en {self.filepath}")
        return {"FINISHED"}


class LUMORA_PT_panel(bpy.types.Panel):
    bl_label = "Lumora"
    bl_idname = "LUMORA_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Lumora"

    def draw(self, context):
        col = self.layout.column(align=True)
        col.operator(LUMORA_OT_open.bl_idname, icon="URL")
        col.operator(LUMORA_OT_open_interior.bl_idname, icon="SHADING_RENDERED")
        if _server is not None:
            col.label(text=f"Vínculo activo · puerto {_server.port}", icon="LINKED")
            col.operator(LUMORA_OT_copy_code.bl_idname, icon="COPYDOWN")
            col.operator(LUMORA_OT_stop.bl_idname, icon="UNLINKED")
        prefs = _prefs()
        col.label(
            text="Scripts de IA: " + ("permitidos" if prefs and prefs.allow_scripts else "desactivados"),
            icon="SCRIPT",
        )
        col.separator()
        col.operator(LUMORA_OT_export_ifc.bl_idname, icon="EXPORT")
        box = self.layout.box()
        box.label(text="Clases IFC por nombre:")
        box.label(text="muro, losa, columna, viga, puerta,")
        box.label(text="ventana, cubierta, escalera…")
        box.label(text="Colecciones = niveles.")


classes = (
    LUMORA_Preferences,
    LUMORA_OT_open,
    LUMORA_OT_open_interior,
    LUMORA_OT_copy_code,
    LUMORA_OT_stop,
    LUMORA_OT_export_ifc,
    LUMORA_PT_panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    interior.allow_scripts = lambda: bool(_prefs() and _prefs().allow_scripts)


def unregister():
    stop_link()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
