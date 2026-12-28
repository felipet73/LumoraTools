"""Link existing Revit meshes to the active Bonsai model, including manual assignments."""
from collections import Counter
from importlib import import_module
import json
from time import monotonic

import bpy
from bpy.props import BoolProperty

from . import bim, bim_parameters, ifc_builder, ifc_identity, revit_ifc_data, revit_link, revit_review, scene

_job = None
REPORT = "_lumora_bonsai_report"


def running():
    return _job is not None


def source(o):
    return o.get(revit_link.DOCUMENT), o.get(revit_link.IDENTITY)


def candidates(objects):
    return [o for o in objects if o.type == "MESH" and all(source(o))]


class Conversion:
    def __init__(self, context, tool, f, objects, move=False):
        import ifcopenshell.util.unit
        if f.schema not in {"IFC4", "IFC4X3"} or len(f.by_type("IfcProject")) != 1:
            raise ValueError("Abre un único proyecto IFC4 o IFC4X3 en Bonsai")
        self.scene, self.tool, self.f = context.scene, tool, f
        self.move = move
        self.review = revit_review._session
        self.rows = {r.key: r for r in self.review.rows} if self.review else {}
        self.api = ifc_builder._api().api
        self.scale = context.scene.unit_settings.scale_length
        self.unit = ifcopenshell.util.unit.calculate_unit_scale(f)
        self.body = next((c for c in f.by_type("IfcGeometricRepresentationContext")
                          if c.ContextType == "Model" and c.ContextIdentifier == "Body"), None)
        if self.body is None:
            raise ValueError("Crea el contexto Model / Body del proyecto IFC")
        self.levels = {}
        for level in f.by_type("IfcBuildingStorey"):
            self.levels[level.Name] = None if level.Name in self.levels else level
        self.objects = objects
        self.counts = Counter(source(o) for o in candidates(context.scene.objects))
        self.cache = dict(reserved={root.GlobalId for root in f.by_type("IfcRoot")}, materials={}, styles={})
        self.n = self.created = self.existing = self.added = self.generic = self.legacy = self.measured = 0
        self.issues = []
        self.fallback = {}
        for obj in objects:
            name = bim.metadata(obj)[1]
            if name not in self.levels:
                from mathutils import Vector
                z = min((obj.matrix_world @ Vector(v)).z for v in obj.bound_box)*self.scale
                self.fallback[name] = min(z, self.fallback.get(name, z))
        self.current = ""

    def level(self, name, z):
        import numpy as np
        if name in self.levels:
            if self.levels[name] is None:
                raise ValueError("Varios pisos con ese nombre")
            return self.levels[name]
        buildings = self.f.by_type("IfcBuilding")
        if len(buildings) != 1:
            raise ValueError("Define el edificio y el nivel en Bonsai")
        lvl = self.api.root.create_entity(self.f, ifc_class="IfcBuildingStorey", name=name)
        lvl.Elevation = float(z) / self.unit
        self.api.aggregate.assign_object(self.f, relating_object=buildings[0], products=[lvl])
        m = np.eye(4)
        m[2,3] = z
        self.api.geometry.edit_object_placement(self.f, product=lvl, matrix=m)
        self.levels[name] = lvl
        empty = bpy.data.objects.new("IfcBuildingStorey/"+name, None)
        self.scene.collection.objects.link(empty)
        empty.location.z = z/self.scale
        self.tool.Ifc.link(lvl, empty)
        self.tool.Geometry.record_object_position(empty)
        if hasattr(self.tool, "Collector"):
            self.tool.Collector.assign(empty)
        return lvl

    def place_in_tree(self, obj, level, previous=None):
        # Keep the source Revit collections. Only move membership of the
        # specific spatial collection that was explicitly reassigned.
        get_props = getattr(getattr(self.tool, "Blender", None), "get_object_bim_props", None)
        if not get_props:
            return

        def collection(entity):
            empty = self.tool.Ifc.get_object(entity) if entity is not None else None
            return getattr(get_props(empty), "collection", None) if empty else None

        target = collection(level)
        if target is None:
            return
        if obj.name not in target.objects:
            target.objects.link(obj)
        old = collection(previous)
        if old and old != target and obj.name in old.objects:
            old.objects.unlink(obj)

    def convert(self, context, obj):
        from ifcopenshell.util.element import get_container
        if self.counts[source(obj)] != 1 or obj.library or not obj.is_editable:
            raise ValueError("Copia con ID repetido o de solo lectura")
        doc, identity = source(obj)
        if self.review:
            row = self.rows[identity]
            if doc != self.review.document or not row.snapshot or row.snapshot[0] != obj.as_pointer():
                raise ValueError("Identidad de Revit no confirmada")
            incoming = self.review.item(row)
            data = incoming.get("revitData")
            if not data or incoming.get("deleted") or not revit_ifc_data.valid(data):
                raise ValueError("No hay ficha actual de Revit. Actualiza el complemento emisor")
            obj[revit_ifc_data.KEY] = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        else:
            data = revit_ifc_data.read(obj)
        self.legacy += not bool(data)
        self.measured += bool(data.get("quantities"))
        category, name = bim.metadata(obj)
        name = bim.edits(obj).get("level") or data.get("level") or name
        name = name if name and name not in {"—","-"} else "Sin nivel de Revit"
        sync = dict(bim_parameters.metadata(obj), Elemento=identity)
        entity = self.tool.Ifc.get_entity(obj)
        if entity is not None and (not entity.is_a("IfcElement") or self.tool.Ifc.get_object(entity) != obj):
            raise ValueError("El vínculo actual pertenece a otro elemento")
        elevation = data.get("elevationM")
        if elevation is None:
            elevation = self.fallback.get(name, 0.0)
        problems = []
        if entity is not None:
            # A manual class assignment already has a representation and identity.
            # Complement missing data without rebuilding it or its typed properties.
            current = get_container(entity)
            if any(getattr(entity, attr, ()) for attr in ("Decomposes", "Nests", "VoidsElements")):
                if current is None or current.Name != name:
                    problems.append("Nivel dependiente del anfitrión")
            elif current is None or (self.move and current.is_a("IfcBuildingStorey") and current.Name != name):
                level = self.level(name, elevation)
                self.api.spatial.assign_container(self.f, products=[entity], relating_structure=level)
                self.place_in_tree(obj, level, current)
            elif current.Name != name:
                problems.append("Se conserva el nivel de Bonsai")
            item = dict(properties=bim.properties(obj), storey=name, sync=sync, revit_data=data)
            count, conflict = revit_ifc_data.fill(self.f, entity, item, existing=True)
            self.existing += 1
            self.added += count
            if conflict:
                problems.append(f"{conflict} valores locales conservados")
            if not entity.Representation:
                problems.append("Revisa la representación IFC")
        else:
            guid = obj.get(ifc_identity.KEY) or ifc_identity.source_id(obj) or ifc_identity.derived(doc, identity)
            if not ifc_identity.valid(guid) or guid in self.cache["reserved"]:
                raise ValueError("GlobalId ocupado. Revisa el vínculo en Bonsai")
            if obj.data.users != 1 or obj.modifiers or obj.parent or obj.constraints or any(
                    abs(obj.matrix_world[i][j]-int(i==j)) > 1e-5 for i in range(3) for j in range(3)):
                raise ValueError("Revisa la malla compartida, modificadores o transformación local")
            collected = scene.collect(context, only=[obj])["objects"]
            if not collected:
                raise ValueError("Malla sin caras")
            item = ifc_builder.describe(collected)[0]
            item.update(ifcGlobalId=guid, storey=name, sync=sync)
            level = self.level(name, elevation)
            self.cache.update(origin=tuple(v*self.scale for v in obj.matrix_world.translation), product=None)
            try:
                ifc_builder.append_meshes(self.f, [item], self.body, {name: level}, live=self.cache)
            except Exception:
                if self.cache["product"] is not None:
                    self.api.root.remove_product(self.f, product=self.cache["product"])
                self.cache["reserved"].discard(guid)
                self.cache.update(materials={}, styles={})
                raise
            entity = self.cache["product"]
            self.tool.Ifc.link(entity, obj)
            self.tool.Ifc.link(entity.Representation.Representations[0], obj.data)
            self.tool.Geometry.record_object_position(obj)
            if hasattr(self.tool.Geometry, "record_object_materials"):
                self.tool.Geometry.record_object_materials(obj)
            if self.tool.Ifc.get_entity(obj) != entity or self.tool.Ifc.get_object(entity) != obj:
                raise ValueError("Bonsai no confirmó el vínculo")
            self.created += 1
            self.place_in_tree(obj, level)
        obj[ifc_identity.KEY] = entity.GlobalId
        self.generic += entity.is_a("IfcBuildingElementProxy")
        if data.get("omitted"):
            problems.append(f'{data["omitted"]} parámetros inaccesibles')
        if problems:
            self.issues.append([obj.name, " · ".join(problems)])

    def step(self, context):
        if self.scene != context.scene or self.tool.Ifc.get() is not self.f:
            raise ValueError("Cambió el proyecto activo")
        obj = self.objects[self.n]
        self.current = obj.name
        try:
            self.convert(context, obj)
        except Exception as exc:
            self.issues.append([self.current, str(exc)[:190] or type(exc).__name__])
        self.n += 1

    def report(self, status):
        return dict(status=status, total=len(self.objects), done=self.n, created=self.created,
                    existing=self.existing, added=self.added, generic=self.generic, legacy=self.legacy, measured=self.measured,
                    issues=self.issues)


def stop(*_, status="Interrumpido"):
    global _job
    job, _job = _job, None
    if not job:
        return
    try:
        job.scene[REPORT] = json.dumps(job.report(status), ensure_ascii=False)
        job.wm.progress_end()
        if job.timer:
            job.wm.event_timer_remove(job.timer)
    finally:
        try:
            job.f.end_transaction()
            f = job.f
            callback = getattr(job.store, "get_ifc_file_undo_callback", None)
            job.store.add_transaction_operation(job.operator,
                rollback=callback("UNDO") if callback else lambda _: f.undo(),
                commit=callback("REDO") if callback else lambda _: f.redo())
        finally:
            job.store.end_transaction(job.operator)
        import_module("bonsai.bim.handler").refresh_ui_data()


class LUMORA_OT_bonsai_project(bpy.types.Operator):
    bl_idname = "lumora.bonsai_project"
    bl_label = "Vincular Revit a Bonsai"
    bl_description = "Crea entidades IFC y completa las propiedades de las ya asignadas. Incluye piezas ocultas"
    bl_options = {"UNDO", "BLOCKING"}
    selection: BoolProperty(name="Solo selección", default=False, options={"SKIP_SAVE"})
    move: BoolProperty(name="Usar niveles de Revit en piezas ya clasificadas", default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and not running() and not revit_review.applying()

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=430)

    def draw(self, context):
        ui = self.layout
        ui.label(text="Completar IFC activo" if scene._bonsai_file()[1] else "Crear proyecto en Bonsai")
        if revit_review.active():
            ui.label(text="Solo fichas de piezas existentes del reenvío.")
            ui.label(text="La revisión de geometría queda abierta.")
        ui.prop(self, "selection")
        ui.prop(self, "move")
        ui.label(text="Conserva propiedades y clases asignadas manualmente.")
        ui.label(text="Esc detiene el proceso y conserva lo vinculado.")

    def execute(self, context):
        global _job
        try:
            tool = import_module("bonsai.tool")
            store = import_module("bonsai.bim.ifc").IfcStore
            objects = candidates(context.selected_objects if self.selection else context.scene.objects)
            if review := revit_review._session:
                keys = {r.key for r in review.rows if r.snapshot and r.status not in revit_review.DELETIONS}
                objects = [o for o in objects if source(o)[0] == review.document and source(o)[1] in keys]
            if not objects:
                raise ValueError("No hay mallas recibidas de Revit en este alcance")
            if not tool.Ifc.get():
                scale = context.scene.unit_settings.scale_length
                if "FINISHED" not in bpy.ops.bim.create_project():
                    raise ValueError("Crea primero un proyecto IFC4 en Bonsai")
                context.scene.unit_settings.scale_length = scale
            f = tool.Ifc.get()
            if not f or f.transaction is not None or store.current_transaction:
                raise ValueError("Finaliza la edición del IFC antes de vincular")
            if getattr(getattr(context.scene, "BIMGeoreferenceProperties", None), "has_blender_offset", False):
                raise ValueError("Verifica el desplazamiento del IFC antes de vincular")
            job = Conversion(context, tool, f, objects, self.move)
            job.wm, job.timer, job.store, job.operator = context.window_manager, None, store, self
            store.begin_transaction(self)
            try:
                f.begin_transaction()
            except Exception:
                store.end_transaction(self)
                raise
            _job = self._job = job
            if hasattr(tool.Blender, "get_bim_props"):
                props = tool.Blender.get_bim_props()
                if hasattr(props, "is_dirty"):
                    props.is_dirty = True
            # IfcStore.link_element attaches callbacks to the last history step.
            # Create this step before the first level or product is linked.
            store.add_transaction_operation(self, rollback=lambda _: True, commit=lambda _: True)
            job.wm.progress_begin(0, len(objects))
            job.timer = job.wm.event_timer_add(.04, window=context.window)
            if job.wm.modal_handler_add(self) is False:
                raise RuntimeError("No se pudo iniciar el progreso de Blender")
            return {"RUNNING_MODAL"}
        except Exception as exc:
            stop(status="Error")
            reason = "Activa Bonsai para vincular las piezas" if isinstance(exc, ImportError) else str(exc)
            self.report({"ERROR"}, reason)
            return {"CANCELLED"}

    def modal(self, context, event):
        if _job is not self._job:
            return {"FINISHED"}
        if event.type == "ESC":
            stop(status="Detenido")
            return {"FINISHED"}
        if event.type == "TIMER":
            try:
                until = monotonic()+.025
                while _job.n < len(_job.objects):
                    _job.step(context)
                    if monotonic() >= until:
                        break
                _job.wm.progress_update(_job.n)
                if context.area:
                    context.area.tag_redraw()
                if _job.n == len(_job.objects):
                    stop(status="Finalizado con avisos" if _job.issues else "Finalizado")
                    return {"FINISHED"}
            except Exception as exc:
                stop(status="Interrumpido")
                self.report({"WARNING"}, str(exc))
                return {"FINISHED"}
        return {"RUNNING_MODAL"}

    def cancel(self, context):
        stop()


class LUMORA_OT_bonsai_issues(bpy.types.Operator):
    bl_idname = "lumora.bonsai_issues"
    bl_label = "Seleccionar avisos"
    def execute(self, context):
        names = {v[0] for v in json.loads(context.scene[REPORT])["issues"]}
        for obj in context.view_layer.objects:
            obj.select_set(obj.name in names)
        return {"FINISHED"}


def draw(ui, context):
    box = ui.box()
    if _job:
        box.label(text="Vinculando a Bonsai")
        box.progress(factor=_job.n / len(_job.objects), text=f"{_job.n} / {len(_job.objects)}")
        box.label(text=_job.current)
        box.label(text=f"Avisos {len(_job.issues)} · Esc para detener")
        return
    button = "Solo datos Revit → Bonsai" if revit_review.active() else "Vincular Revit a Bonsai"
    box.operator(LUMORA_OT_bonsai_project.bl_idname, text=button, icon="LINKED")
    obj = context.active_object
    if obj and all(source(obj)):
        tool, f = scene._bonsai_file()
        entity = bim.linked_entity(obj, tool)
        box.label(text=f"Bonsai · {entity.is_a()} #{entity.id()}" if entity else "Sin vínculo IFC activo")
    if REPORT not in context.scene:
        return
    r = json.loads(context.scene[REPORT])
    box.label(text=f'{r["status"]} · {r["done"]} / {r["total"]}')
    box.label(text=f'Nuevos {r["created"]} · Existentes {r["existing"]}')
    box.label(text=f'Campos añadidos a existentes · {r["added"]}')
    box.label(text=f'Con cantidades de Revit · {r["measured"]}')
    if r["legacy"]:
        box.label(text=f'Sin ficha de Revit · {r["legacy"]}', icon="INFO")
        box.label(text="Reenvía desde Revit para completar.")
    if r["generic"]:
        box.label(text=f'Clase genérica · {r["generic"]}')
    if r["issues"]:
        box.operator(LUMORA_OT_bonsai_issues.bl_idname, text=f'Seleccionar avisos · {len(r["issues"])}')
        for name, msg in r["issues"][:3]:
            box.label(text=name, icon="ERROR")
            box.label(text=msg)
    box.label(text="Guarda el IFC en Bonsai y el .blend.")


CLASSES = (LUMORA_OT_bonsai_project, LUMORA_OT_bonsai_issues)
