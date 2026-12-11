"""Lumora para Blender: vínculo con LumoraNet e IFC con Python y Bonsai."""

bl_info = {
    "name": "Lumora",
    "author": "Lumora",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "Vista 3D › Barra lateral (N) › Lumora",
    "description": "Vincula Blender con LumoraNet: cuantifica, crea IFC con Bonsai/IfcOpenShell y guarda modelos en Archivos.",
    "category": "Import-Export",
}

import os  # noqa: E402
import webbrowser  # noqa: E402

import bpy  # noqa: E402
from bpy.props import StringProperty  # noqa: E402
from bpy_extras.io_utils import ExportHelper  # noqa: E402

from . import model_files, scene  # noqa: E402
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
            scene.HANDLERS,
            web_url=_web_url(),
            dispatch=lambda fn: _queue.submit(fn),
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

    def draw(self, context):
        self.layout.prop(self, "web_url")
        self.layout.label(text="Vacío: usa LUMORA_WEB_URL o el servidor local de desarrollo.")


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
        if _server is not None:
            col.label(text=f"Vínculo activo · puerto {_server.port}", icon="LINKED")
            col.operator(LUMORA_OT_stop.bl_idname, icon="UNLINKED")
        col.separator()
        col.operator(LUMORA_OT_export_ifc.bl_idname, icon="EXPORT")
        box = self.layout.box()
        box.label(text="Clases IFC por nombre:")
        box.label(text="muro, losa, columna, viga, puerta,")
        box.label(text="ventana, cubierta, escalera…")
        box.label(text="Colecciones = niveles.")


classes = (LUMORA_Preferences, LUMORA_OT_open, LUMORA_OT_stop, LUMORA_OT_export_ifc, LUMORA_PT_panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    stop_link()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
