"""Lumora para Blender: vínculo con LumoraNet e IFC con Python y Bonsai."""

bl_info = {
    "name": "Lumora",
    "author": "Lumora",
    "version": (0, 275, 0),
    "blender": (3, 6, 0),
    "location": "Vista 3D › Barra lateral (N) › Lumora",
    "description": "Vincula Blender con LumoraNet para exportar IFC y GLB, importar familias y renderizar Interiorismo.",
    "category": "Import-Export",
}

import os  # noqa: E402
import webbrowser  # noqa: E402

import bpy  # noqa: E402
from bpy.props import BoolProperty, IntProperty, StringProperty  # noqa: E402
from bpy_extras.io_utils import ExportHelper  # noqa: E402

from . import frame_link, structural_panel, technical, bim_sheets, revit_link, revit_review, cad_plan, cad_live, cad_fabrication, cad_water, cad_protection, bim, bim_ai, bim_blend, bim_compare, bim_draft, bim_restore, catalog, character, docs, interior, interior_plan, model_files, scene, scene_edit, lumora_scene, scene_preview, studio, web_pane  # noqa: E402
from . import coordination_ui  # noqa: E402
from . import bonsai_project, bonsai_tracking, bonsai_colors, bonsai_rooms, site_review, bim_parameters, native_guide, cad_balance, cad_balance_place, cad_water_trial  # noqa: E402
from .link import LinkServer, MainThreadQueue  # noqa: E402

_queue = MainThreadQueue()
_server = None
_pane = None


def _prefs():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def _web_url() -> str:
    prefs = _prefs()
    return (prefs.web_url if prefs and prefs.web_url else None) or os.environ.get(
        "LUMORA_WEB_URL", "http://127.0.0.1:4305/tools/"
    )


def _drain():
    if revit_review.applying() or bonsai_project.running() or bonsai_project.queued():
        return 0.1
    revit_link.expire()
    scene.glb_transfer.expire()
    interior.panorama_jobs.expire()
    _queue.drain()
    return 0.1 if _server is not None else None


def start_link() -> LinkServer:
    global _server
    if _server is None:
        revit_link.history.bootstrap(bpy.context.scene)
        interior.panorama_jobs.batch.web_url = _web_url()
        server = LinkServer(
            "blender",
            "Blender",
            {
                "revitBatch": revit_link.batch, "revitPush": revit_link.receive, "revitPull": revit_link.send,
                "revitRead": revit_link.read, "revitSync": revit_link.batch,
                "revitReview": revit_link.batch, "revitTransfer": revit_link.transfer,
                "revitTransfer2": revit_link.transfer, "revitTransfer3": revit_link.transfer,
                "revitTransfer4": revit_link.transfer, "revitTransfer5": revit_link.transfer,
                "revitTransfer6": revit_link.transfer, "revitTransfer7": revit_link.transfer,
                "revitTransfer8": revit_link.transfer, "revitTransfer9": revit_link.transfer,
                "revitTransfer10": revit_link.transfer, "revitTransfer11": revit_link.transfer,
                "revitTransfer14": revit_link.transfer, "revitTransfer15": revit_link.transfer,
                "revitTransfer16": revit_link.transfer, "revitTransfer17": revit_link.transfer,
                "revitTransfer18": revit_link.transfer, "revitTransfer19": revit_link.transfer,
                "revitTransfer20": revit_link.transfer, "revitTransfer21": revit_link.transfer,
                "revitTransfer22": revit_link.transfer, "revitTransfer23": revit_link.transfer,
                "revitTransfer24": revit_link.transfer, "revitTransfer25": revit_link.transfer,
                "revitTransfer26": revit_link.transfer, "revitTransfer27": revit_link.transfer,
                "bonsaiTracking": bonsai_tracking.handle,
                "bonsaiColors": bonsai_colors.handle,
                "bonsaiRooms": bonsai_rooms.handle,
                "revitTransfer12": revit_link.transfer, "revitTransfer13": revit_link.transfer,
                "revitRetriangulate": revit_link.transfer,
                "bimParameters": bim_parameters.sync,
                "siteReview": site_review.review,
                "revitHistory": revit_link.history.control,
                "waterBalance": cad_balance.check,
                "waterTrial": cad_water_trial.check,
                "waterCursor": cad_balance_place.cursor,
                "waterOutlet": cad_balance_place.preview,
                "waterPlace": cad_balance_place.place,
                "cadBuild": cad_plan.build, "cadInspect": cad_plan.inspect, "cadRevision": cad_plan.revision,
                "cadRefresh": cad_live.refresh, "cadRelink": cad_plan.relink,
                **frame_link.HANDLERS, **bim_ai.HANDLERS, **bim_blend.HANDLERS, **catalog.HANDLERS, **technical.HANDLERS,
                **scene.HANDLERS, **docs.HANDLERS, **interior.HANDLERS, **scene_edit.HANDLERS, **native_guide.HANDLERS,
            },
            web_url=_web_url(),
            # Cycles renders can take long; the panel waits up to an hour.
            dispatch=lambda fn: bim_blend.finish(_queue.submit(fn, timeout=3600)),
            max_body=model_files.LINK_BODY,
        )
        server.start()
        _server = server
        if not bpy.app.timers.is_registered(_drain):
            bpy.app.timers.register(_drain, first_interval=0.1, persistent=True)
    return _server


def stop_link():
    scene.glb_transfer.clear()
    interior.panorama_jobs.clear()
    native_guide.disconnect()
    revit_review.cancel()
    revit_link.revit_retessellate.clear()
    revit_link.reset()
    frame_link.member_sync.reset()
    global _server
    bim_ai.reset()
    bim_compare.reset()
    bim_restore.reset()
    scene_preview.reset()
    lumora_scene.discard_snapshot()
    _close_pane()
    if _server is not None:
        _server.stop()
    _server = None
    if bpy.app.timers.is_registered(_drain):
        bpy.app.timers.unregister(_drain)


def _close_pane():
    global _pane
    if _pane is not None:
        bim_ai.restore_view()
        bim_compare.reset()
        bim_restore.reset()
        scene_preview.reset()
        _pane.close()
        _pane = None


def _pane_tick():
    if _pane is None:
        return None
    try:
        prefs = _prefs()
        if _pane.update(bpy.context.window_manager.windows, prefs.panel_width if prefs else web_pane.DEFAULT_WIDTH):
            return 0.1
    except (AttributeError, OSError, ReferenceError):
        pass
    _close_pane()
    return None


def _open_web(context, url, title, external):
    global _pane
    addon_can_embed = context.window and context.area and context.area.type == "VIEW_3D"
    binary = web_pane.executable() if not external and addon_can_embed else None
    if binary is None:
        if not webbrowser.open(url):
            raise RuntimeError("No se pudo iniciar el navegador del sistema.")
        return "Abierto en el navegador"
    if _pane is None or _pane.process.poll() is not None or not _pane.owns(context):
        _close_pane()
        _pane = web_pane.WebPane(binary, context)
    try:
        _pane.open(url, title)
    except OSError:
        _close_pane()
        raise RuntimeError("No se pudo iniciar WebView2.") from None
    if not bpy.app.timers.is_registered(_pane_tick):
        bpy.app.timers.register(_pane_tick, first_interval=0.0, persistent=True)
    return "Abierto dentro de Blender"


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

    panel_width: IntProperty(
        name="Ancho del panel en la vista 3D",
        description="Porcentaje de la vista 3D que ocupa el panel integrado",
        subtype="PERCENTAGE",
        min=30,
        max=80,
        default=web_pane.DEFAULT_WIDTH,
    )

    def draw(self, context):
        self.layout.prop(self, "web_url")
        self.layout.label(text="Vacío: usa LUMORA_WEB_URL o el servidor local de desarrollo.")
        if web_pane.executable():
            self.layout.prop(self, "panel_width", slider=True)
        elif web_pane.supports_platform():
            self.layout.label(text="Para el panel integrado, instala lumora_blender_windows_x64.zip.", icon="INFO")
        self.layout.prop(self, "allow_scripts")
        self.layout.label(text="Los scripts se revisan en el navegador y aquí se vuelven a validar.")


class LUMORA_OT_open(bpy.types.Operator):
    bl_idname = "lumora.open"
    bl_label = "Abrir Lumora"
    bl_description = "Abre LumoraNet vinculado con esta sesión de Blender"
    site: BoolProperty(default=False, options={"SKIP_SAVE"})
    scenes: BoolProperty(default=False, options={"SKIP_SAVE"})
    docs_open: BoolProperty(default=False, options={"SKIP_SAVE"})
    docs: BoolProperty(default=False, options={"SKIP_SAVE"})
    autodesk: BoolProperty(default=False, options={"SKIP_SAVE"})
    external: BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, context):
        try:
            server = start_link()
            url = server.panel_url()
            if self.docs_open:
                url = url.replace("#", "?view=docs-open#", 1)
            elif self.docs:
                url = url.replace("#", "?view=docs#", 1)
            elif self.autodesk:
                url = url.replace("#", "?view=autodesk#", 1)
            elif self.site:
                url = url.replace("#", "?view=site#", 1)
            elif self.scenes:
                url = url.replace("#", "?view=scenes#", 1)
            location = _open_web(context, url, "Lumora", self.external)
        except Exception as exc:  # shown in the status bar
            self.report({"ERROR"}, f"No se pudo abrir el vínculo: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, location)
        return {"FINISHED"}


class LUMORA_OT_open_interior(bpy.types.Operator):
    bl_idname = "lumora.open_interior"
    bl_label = "Abrir Interiorismo"
    bl_description = "Abre Interiorismo de LumoraNet vinculado con Blender para renders de producción"
    external: BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, context):
        try:
            server = start_link()
            url = interior_plan.interior_url(server.web_url, server.port, server.token)
            location = _open_web(context, url, "Lumora · Interiorismo", self.external)
        except Exception as exc:
            self.report({"ERROR"}, f"No se pudo abrir Interiorismo: {getattr(exc, 'code', exc)}")
            return {"CANCELLED"}
        self.report({"INFO"}, location)
        return {"FINISHED"}


class LUMORA_OT_open_ai(bpy.types.Operator):
    bl_idname = "lumora.open_ai"
    classify: BoolProperty(default=False, options={"SKIP_SAVE"})
    structural: BoolProperty(default=False, options={"SKIP_SAVE"})
    cycle_tests: BoolProperty(default=False, options={"SKIP_SAVE"})
    bl_label = "Crear y modificar con IA"
    bl_description = "Propone objetos nuevos o cambios sobre la selección y permite revisarlos antes de aplicar"

    def execute(self, context):
        try:
            base, fragment = start_link().panel_url().split("#", 1)
            view = "cycle-tests" if self.cycle_tests else "structural-ai" if self.structural else "bim-ai" if self.classify else "ai"
            location = _open_web(context, base + "?view=" + view + "#" + fragment, "Lumora · IA", False)
        except Exception as exc:
            self.report({"ERROR"}, f"No se pudo abrir la edición con IA: {getattr(exc, 'code', exc)}")
            return {"CANCELLED"}
        self.report({"INFO"}, location)
        return {"FINISHED"}


class LUMORA_OT_toggle_panel(bpy.types.Operator):
    bl_idname = "lumora.toggle_panel"
    bl_label = "Ocultar / mostrar panel"
    bl_description = "Alterna el panel integrado y conserva la página que está abierta"

    @classmethod
    def poll(cls, context):
        return (_pane is not None and context.window is not None and context.area is not None
                and _pane.process.poll() is None and _pane.owns(context))

    def execute(self, context):
        try:
            _pane.send(action="toggle")
        except OSError:
            _close_pane()
            self.report({"WARNING"}, "El panel se cerró. Puedes abrirlo de nuevo.")
            return {"CANCELLED"}
        return {"FINISHED"}


class LUMORA_OT_copy_code(bpy.types.Operator):
    bl_idname = "lumora.copy_code"
    bl_label = "Copiar código"
    bl_description = "Activa el vínculo y copia el código para Revit, AutoCAD o Interiorismo"

    def execute(self, context):
        try:
            server = start_link()
        except (OSError, ValueError, RuntimeError):
            self.report({"ERROR"}, "No se pudo iniciar el vínculo de Blender")
            return {"CANCELLED"}
        context.window_manager.clipboard = interior_plan.link_code(server.port, server.token)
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
                "IFC_INVALID_GEOMETRY": "El IFC contiene coordenadas inválidas. Revisa las mallas de la escena.",
                "NO_ELEMENTS": "La escena no tiene mallas visibles.",
            }.get(code, code)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        with open(self.filepath, "wb") as fh:
            fh.write(data)
        self.report({"INFO"}, f"IFC guardado en {self.filepath}")
        return {"FINISHED"}


class LUMORA_OT_export_glb(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.export_glb"
    bl_label = "Crear GLB"
    bl_description = "Exporta la escena visible con clasificación y propiedades BIM"
    filename_ext = ".glb"
    filter_glob: StringProperty(default="*.glb", options={"HIDDEN"})

    def execute(self, context):
        try:
            data = scene._glb_bytes()
            with open(self.filepath, "wb") as fh:
                fh.write(data)
        except (OSError, RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, f"No se pudo guardar el GLB. {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"GLB guardado en {self.filepath}")
        return {"FINISHED"}


class LUMORA_OT_native_record(bpy.types.Operator):
    bl_idname = "lumora.native_record"
    bl_label = "Revisar respaldo nativo de Revit"
    bl_description = "Comprueba el registro de la pieza activa antes de eliminarla en Revit"

    def execute(self, context):
        obj = context.active_object
        key = obj.get(revit_link.IDENTITY) if obj else None
        document = obj.get(revit_link.DOCUMENT) if obj else None
        if not key or not document:
            return {"CANCELLED"}
        history = revit_link.history
        try:
            entries = history.read(context.scene, document)
            row = entries.get(key, {})
            piece = dict(id=key, revision=row.get("revision"))
            history.attach_native(piece, row, document)
            revit_link.revit_rfa.Pack().export(piece, context.scene, document)
        except revit_link.LinkError:
            self.report({"ERROR"}, "Registro incompatible. Vuelve a enviar la pieza desde Revit.")
            return {"CANCELLED"}
        data = piece.get("native")
        if not data:
            self.report({"WARNING"}, "Sin respaldo nativo. Envía la pieza compatible desde Revit antes de eliminarla.")
            return {"CANCELLED"}
        lines = [f'{data.get("family", "")} · {data.get("typeName", "")}', f'Nivel · {row["level"]}',
                 f'Parámetros · {len(data["parameters"])}', f'Conectores · {len(data["ports"])}']
        notes = data.get("notes", [])
        lines.append("Familia RFA incluida" if data.get("rfa") else "Requiere el tipo cargado en Revit")
        lines.append(f'Cotas y restricciones · {sum(n.get("kind") != "tag" for n in notes)}')
        if data.get("bars"):
            bars = data["bars"]
            names = {"Single": "Individual", "FixedNumber": "Número fijo", "NumberWithSpacing": "Número y separación",
                     "MaximumSpacing": "Separación máxima", "MinimumClearSpacing": "Separación libre mínima",
                     "CustomSpacing": "Separación personalizada", "FreeForm": "Forma libre"}
            lines.append(f'Armadura · {bars["count"]} posiciones · {names.get(bars["layout"],bars["layout"])}')
            if bars.get("free"):
                if bars["free"].get("varying"):
                    lines.append("Longitudes variables por posición")
                g = bars["free"].get("generator")
                if g:
                    label = {"Aligned": "Alineado", "Surface": "Superficie", "Path3D": "Trayectoria 3D",
                             "Morphed": "Adaptado", "External": "Externo"}[g["kind"]]
                    lines.append(f'Generador · {label} · {len(g["rules"])} reglas · Ciclo {g["cycle"]}')
                    lines.append(f'Distribución · {names[g["layout"]]} · {len(g["parameters"])} parámetros vinculados')
                    if g.get("formula"):
                        lines.append("Fórmula en pies de Revit · " + g["formula"][:60])
                    if g["kind"] == "External":
                        lines.append("Requiere el generador instalado en Revit · " + g["server"])
                else:
                    lines.append("Solo curvas · Sin reglas del generador original")
                    if bars["free"].get("omittedServer"):
                        lines.append("Reglas sin respaldo · Conserva el original en Revit")
            if bars.get("formula"):
                lines.append("Fórmula en pies de Revit · " + bars["formula"][:60])
            if bars.get("excluded") or bars.get("moves"):
                lines.append(f'Excluidas · {len(bars.get("excluded", []))}    Desplazadas · {len(bars.get("moves", []))}')
            if data.get("splice"):
                chain = data["splice"]
                mixed = "mixtos " if revit_link.history.mixed_chain(chain) else ""
                lines.append(f'Empalmes {mixed}· {len(chain["cuts"])} · Incluye los {len(chain["keys"])} tramos')
                try:
                    summary = history.chain_summary(entries, document, chain)
                except revit_link.LinkError:
                    summary = None
                if summary is None:
                    lines.append("Respaldo incompleto o en conflicto · Revisa todos los tramos")
                else:
                    dims, tags, locks, joints = summary
                    lines.append(f'Cadena · {dims} cotas y restricciones · {tags} etiquetas')
                    lines.append(f'Cadena · {locks} restricciones de cota · {joints} acopladores')
                lines.append("Revit comprueba los vínculos actuales antes de sustituir los tramos.")
                lines.append("Revisa los nuevos ID físicos al confirmar la reconstrucción.")
            if data.get("couplers"):
                joints = data["couplers"]
                count = sum(bool(c.get("rfa")) for c in joints)
                lines.append(f'Acopladores · {len(joints)} · Con RFA · {count}')
                for joint in joints:
                    port = next(t for t in joint["sockets"] if t["key"] == key)
                    file = joint.get("rfa")
                    title = (file["family"] + " · " + file["name"]) if file else "Sin RFA · Conserva el tipo en Revit"
                    lines.append(f'Extremo {port["end"] + 1} · {title}')
                    mapping = port.get("positions")
                    if mapping and mapping["reversed"]:
                        numbers = ", ".join(str(i + 1) for i in mapping["reversed"][:12])
                        if len(mapping["reversed"]) > 12:
                            numbers += "…"
                        lines.append(f'En extremo {2 - port["end"]} para posiciones · {numbers}')
            direct = history.coupler_notes(data)
            if direct:
                dims, tags, locks = history.note_counts(direct)
                lines.append(f'En acopladores · {dims} cotas y restricciones · {tags} etiquetas')
                lines.append(f'Restricciones en acopladores · {locks} · Incluye las barras conectadas')
            lines.append("Selecciona las referencias para incluir barras conectadas y anfitriones.")
        composite = sum(n.get("kind") == "rebarAnnotation" for n in notes)
        elevations = sum(n.get("kind") == "elevation" for n in notes)
        finishes = [n["finish"] for n in notes if n.get("finish")]
        if composite:
            lines.append(f'Anotaciones de armadura · {composite} · Conserva los estilos en Revit')
        if elevations:
            lines.append(f'Cotas de elevación · {elevations}')
        if finishes:
            lines.append(f'Etiquetas de material · {len(finishes)} · Con pintura · {sum(f["painted"] for f in finishes)}')
        angles = sum(n.get("kind") == "angular" for n in notes)
        radii = sum(n.get("kind") in ("radial", "diameter") for n in notes)
        viewless = sum(n.get("context") is not None and not n.get("viewId") for n in notes)
        if angles or radii:
            lines.append(f'Angulares · {angles}    Radios y diámetros · {radii}')
        if viewless:
            lines.append(f'Restricciones sin vista · {viewless} · Revisa el destino en Revit')
        tags = [n for n in notes if n.get("kind") == "tag"]
        backed = sum(bool(n.get("rfa")) for n in tags)
        lines.append(f'Etiquetas · {len(tags)} · Con RFA · {backed}')
        groups = [n for n in tags if n.get("group")]
        if groups:
            lines.append(f'Etiquetas múltiples · {len(groups)} · Referencias · {sum(len(n["references"]) for n in groups)}')
        if backed < len(tags):
            lines.append("Conserva los tipos de etiqueta sin RFA en el proyecto.")
        if data.get("omitted"):
            lines.append(f'Advertencia · {data["omitted"]} referencias sin respaldo')
        if data.get("hostId"):
            lines.append(f'Anfitrión · {data["hostId"]}')
        lines.append("Guarda el .blend. En Revit usa Recibir de Blender → Solo nativos y familias.")

        def draw(menu, _context):
            for line in lines:
                menu.layout.label(text=line)
        context.window_manager.popup_menu(draw, title="Respaldo nativo · Revit", icon="INFO")
        return {"FINISHED"}


class LUMORA_OT_annotation_targets(bpy.types.Operator):
    bl_idname = "lumora.annotation_targets"
    bl_label = "Seleccionar referencias de cotas y etiquetas"
    bl_description = "Añade a la selección las piezas visibles que comparten anotaciones, las barras conectadas y sus anfitriones"
    bl_options = {"UNDO"}

    def execute(self, context):
        try:
            targets, skipped = revit_link.history.annotation_targets(context)
        except (revit_link.LinkError, revit_link.SyncError):
            self.report({"ERROR"}, "Revisa el respaldo y las identidades duplicadas del vínculo.")
            return {"CANCELLED"}
        if not targets:
            self.report({"INFO"}, "Sin referencias visibles en este vínculo.")
            return {"CANCELLED"}
        for obj in targets:
            obj.select_set(True)
        self.report({"INFO"}, f"Piezas seleccionadas · {len(targets)} · No disponibles · {skipped}")
        return {"FINISHED"}


class LUMORA_OT_close_route_view(bpy.types.Operator):
    bl_idname = "lumora.close_route_view"
    bl_label = "Cerrar vista previa MEP"
    bl_description = "Oculta el trazado provisional sin aplicar los cambios de AutoCAD"

    def execute(self, context):
        from . import cad_route_view
        cad_route_view.clear()
        return {"FINISHED"}


class LUMORA_PT_panel(bpy.types.Panel):
    bl_label = "Lumora"
    bl_idname = "LUMORA_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Lumora"

    def draw(self, context):
        if bonsai_project.running():
            bonsai_project.draw(self.layout, context)
            return
        native_guide.draw(self.layout, context)
        revit_review.draw(self.layout, context)
        if revit_review.applying():
            return
        bonsai_project.draw(self.layout, context)
        bonsai_rooms.draw(self.layout, context)
        bonsai_colors.draw(self.layout, context)
        col = self.layout.column(align=True)
        if web_pane.executable():
            col.operator(LUMORA_OT_open.bl_idname, text="Lumora en Blender", icon="WINDOW")
            col.operator(LUMORA_OT_open_interior.bl_idname, text="Interiorismo en Blender", icon="SHADING_RENDERED")
            if LUMORA_OT_toggle_panel.poll(context):
                col.operator(LUMORA_OT_toggle_panel.bl_idname, icon="HIDE_OFF")
            browser = col.row(align=True)
            browser.operator(LUMORA_OT_open.bl_idname, text="Lumora ↗", icon="URL").external = True
            browser.operator(LUMORA_OT_open_interior.bl_idname, text="Interiorismo ↗").external = True
        else:
            if web_pane.supports_platform():
                col.label(text="Panel integrado no instalado", icon="INFO")
            col.operator(LUMORA_OT_open.bl_idname, icon="URL")
            col.operator(LUMORA_OT_open_interior.bl_idname, icon="SHADING_RENDERED")
        coordination_ui.draw(col, context)
        col.operator(LUMORA_OT_open.bl_idname, text="Terreno y CAD 3D", icon="WORLD").site = True
        col.operator(LUMORA_OT_open.bl_idname, text="Subir a Autodesk · SVF2", icon="EXPORT").autodesk = True
        col.operator(LUMORA_OT_open.bl_idname, text="Abrir IFC de Autodesk Docs", icon="IMPORT").docs_open = True
        col.operator(LUMORA_OT_open.bl_idname, text="Subir a Autodesk Docs", icon="FILE_FOLDER").docs = True
        col.operator(LUMORA_OT_copy_code.bl_idname, text="Copiar código · Revit / AutoCAD", icon="COPYDOWN")
        if context.active_object and context.active_object.get(revit_link.DOCUMENT):
            col.operator(LUMORA_OT_native_record.bl_idname, icon="FILE_TICK")
            if context.mode == "OBJECT":
                col.operator(LUMORA_OT_annotation_targets.bl_idname, icon="RESTRICT_SELECT_OFF")
        bim_sheets.draw(col, context.scene)
        col.operator(LUMORA_OT_open_ai.bl_idname, icon="MODIFIER")
        if context.active_object and context.mode == "OBJECT":
            from . import rebar_panel, rebar_preview
            target = rebar_panel.host(context.active_object)
            if target and rebar_preview.active(context, target) and "draft" not in rebar_preview.LIVE:
                box = col.box()
                box.label(text="Vista previa de armado", icon="HIDE_OFF")
                structural_panel._line(box, "Abre Estructuras → Hormigón armado para ajustar y aplicar.")
                box.operator("lumora.rebar_stop", icon="X")
        col.operator(studio.LUMORA_OT_studio.bl_idname, icon="LIGHT_SPOT")
        col.operator(LUMORA_OT_open.bl_idname, text="LumoraScene", icon="SCENE_DATA").scenes = True
        active = context.active_object
        cad_live.draw(self.layout, active)
        if character.selected_rig(context):
            col.operator(character.LUMORA_OT_motion.bl_idname, icon="ACTION")
        if active:
            for part in [active, *active.children]:
                keys = getattr(part.data, "shape_keys", None)
                if keys and "Blink.L" in keys.key_blocks:
                    box = self.layout.box()
                    box.label(text="Expresiones · I para animar")
                    for key in keys.key_blocks[1:]:
                        box.prop(key, "value", text=key.name, slider=True)
                    break
        if scene_preview.active():
            scene_preview.draw_conflicts(col)
            col.operator(scene_preview.LUMORA_OT_close_scene_preview.bl_idname, icon='X')
        if bim_restore.LUMORA_OT_hide_restore_preview.poll(context):
            col.operator(bim_restore.LUMORA_OT_hide_restore_preview.bl_idname, icon='X')
        from . import cad_route_view
        if cad_route_view._lines:
            self.layout.operator(LUMORA_OT_close_route_view.bl_idname, icon="X")
        if bim_compare.active():
            col.operator(bim_compare.LUMORA_OT_close_comparison.bl_idname, icon='X')
        if _server is not None:
            col.label(text=f"Vínculo activo · puerto {_server.port}", icon="LINKED")
            col.operator(LUMORA_OT_stop.bl_idname, icon="UNLINKED")
        prefs = _prefs()
        col.label(
            text="Scripts de IA: " + ("permitidos" if prefs and prefs.allow_scripts else "desactivados"),
            icon="SCRIPT",
        )
        col.separator()
        row = col.row(align=True)
        row.operator(LUMORA_OT_export_ifc.bl_idname, icon="EXPORT")
        row.operator(LUMORA_OT_export_glb.bl_idname, icon="EXPORT")


classes = (
    LUMORA_Preferences,
    LUMORA_OT_close_route_view,
    LUMORA_OT_open,
    LUMORA_OT_open_interior,
    LUMORA_OT_open_ai,
    studio.LUMORA_OT_studio,
    character.LUMORA_OT_motion,
    scene_edit.LUMORA_OT_apply_ai_edits,
    *coordination_ui.CLASSES,
    *native_guide.CLASSES,
    bim_ai.LUMORA_OT_apply_bim,
    bim_ai.LUMORA_OT_restore_bim_view,
    bim_compare.LUMORA_OT_close_comparison,
    bim_restore.LUMORA_OT_restore_elements,
    bim_restore.LUMORA_OT_hide_restore_preview,
    bim_restore.LUMORA_OT_pick_restore_preview,
    scene_preview.LUMORA_OT_close_scene_preview,
    scene_preview.LUMORA_OT_resolve_scene,
    scene_preview.LUMORA_OT_scene_choices,
    LUMORA_OT_toggle_panel,
    LUMORA_OT_copy_code,
    LUMORA_OT_stop,
    *bonsai_project.CLASSES,
    bonsai_tracking.LUMORA_OT_tracking,
    *bonsai_colors.CLASSES,
    *bonsai_rooms.CLASSES,
    LUMORA_OT_export_ifc,
    LUMORA_OT_export_glb,
    cad_live.LUMORA_OT_cad_refresh,
    cad_live.LUMORA_OT_cad_route,
    cad_live.LUMORA_OT_cad_clashes,
    cad_fabrication.LUMORA_OT_cad_fabricate,
    cad_water.LUMORA_OT_cad_pump,
    cad_water.LUMORA_OT_cad_stack,
    cad_water.LUMORA_OT_cad_surge,
    cad_water.LUMORA_OT_cad_network_surge,
    technical.LUMORA_OT_technical_apply,
    cad_protection.LUMORA_OT_guard_size,
    cad_protection.LUMORA_OT_guard_place,
    cad_protection.LUMORA_OT_guard_remove,
    bim_sheets.LUMORA_OT_sheet,
    bim_sheets.LUMORA_OT_sheet_svg,
    bim_sheets.LUMORA_OT_sheet_remove,
    cad_water.LUMORA_OT_cad_water,
    cad_water.LUMORA_OT_cad_boundary,
    cad_water.LUMORA_OT_cad_validate,
    cad_water.LUMORA_OT_cad_set_k,
    *revit_review.CLASSES,
    LUMORA_OT_native_record,
    LUMORA_OT_annotation_targets,
    LUMORA_PT_panel,
    *structural_panel.CLASSES,
    bim.LUMORA_OT_classify,
    bim.LUMORA_OT_property,
    bim.LUMORA_OT_interaction,
    bim.LUMORA_PT_bim,
)


def _review_handlers():
    return (bpy.app.handlers.save_pre, bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre)


def register():
    bpy.app.handlers.load_pre.append(revit_link.new_session)
    bpy.app.handlers.load_pre.append(bim_draft.new_file)
    bpy.app.handlers.load_pre.append(bim_blend.reset_recovery)
    for handlers in _review_handlers():
        handlers.append(bonsai_project.stop)
        handlers.append(bim_ai.restore_view)
        handlers.append(bim_compare.reset)
        handlers.append(bim_restore.reset)
        handlers.append(scene_preview.reset)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.lumora_control = bpy.props.PointerProperty(type=coordination_ui.LUMORA_PG_control)
    bonsai_project.install(True)
    bonsai_colors.install(True)
    revit_review.install(True)
    structural_panel.install(True)
    native_guide.install(True)
    cad_live.install(True)
    bim_restore.register_pick()
    interior.allow_scripts = lambda: bool(_prefs() and _prefs().allow_scripts)


def unregister():
    bonsai_project.stop()
    from . import cad_route_view
    cad_route_view.clear()
    del bpy.types.Scene.lumora_control
    bonsai_project.install(False)
    bonsai_colors.install(False)
    revit_review.install(False)
    native_guide.install(False)
    structural_panel.install(False)
    cad_live.install(False)
    bim_restore.unregister_pick()
    stop_link()
    bim_blend.reset_recovery()
    if bim_blend.reset_recovery in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(bim_blend.reset_recovery)
    if revit_link.new_session in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(revit_link.new_session)
    if bim_draft.new_file in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(bim_draft.new_file)
    for handlers in _review_handlers():
        if scene_preview.reset in handlers:
            handlers.remove(scene_preview.reset)
        if bim_restore.reset in handlers:
            handlers.remove(bim_restore.reset)
        if bim_compare.reset in handlers:
            handlers.remove(bim_compare.reset)
        if bonsai_project.stop in handlers:
            handlers.remove(bonsai_project.stop)
        if bim_ai.restore_view in handlers:
            handlers.remove(bim_ai.restore_view)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
