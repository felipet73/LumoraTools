"""Link existing Revit meshes to the active Bonsai model, including manual assignments."""
from collections import Counter
from importlib import import_module
import json
from time import monotonic

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from . import bonsai_sync, bim, bim_parameters, ifc_builder, ifc_identity, revit_ifc_data, revit_link, revit_review, scene

_job = None
REPORT = "_lumora_bonsai_report"


NOTICE = "_lumora_bonsai_notice"
_pending = None


def queued():
    return _pending is not None


def _new_type_request(obj, context):
    if obj.lm_bonsai_choose:
        from uuid import uuid4
        obj["_lumora_type_request"] = uuid4().hex


def install(enable):
    if enable:
        bpy.types.Object.lm_bonsai_choose = BoolProperty(
            name="Revisar familia y tipo en Revit", update=_new_type_request,
            description="Solicita elegir el tipo al recibir esta pieza. Deja las sugerencias vacías para ver las opciones compatibles")
        bpy.types.Object.lm_bonsai_source = EnumProperty(
            name="Si falta en Revit", default="AUTO",
            description="Origen para completar la selección de familia y tipo en Revit",
            items=(("AUTO", "Biblioteca, plantilla e IA", "Busca en Lumora y en las plantillas antes de generar desde la geometría"),
                   ("GENERATE", "Generar con IA", "Propone una familia paramétrica local a partir de la malla y las relaciones IFC. Requiere confirmación en Revit"),
                   ("LIBRARY", "Biblioteca de Lumora", "Busca familias RFA que puedes usar con tu sesión de Revit"),
                   ("TEMPLATE", "Plantilla local", "Usa las bases configuradas en el equipo con Revit"),
                   ("PROJECT", "Solo proyecto", "Usa los tipos y bases del RVT actual")))
        bpy.types.Object.lm_bonsai_surface = EnumProperty(
            name="Superficie", default="AUTO", update=_new_type_request,
            description="Reconstrucción del cuerpo en la familia de Revit",
            items=(("AUTO","Detectar con IA","Propone curvas para perfiles redondeados y conserva otras aristas"),
                   ("SMOOTH","Continua","Ajusta curvas a secciones planas, incluso inclinadas. Requiere revisión en Revit"),
                   ("MESH","Mantener facetas","Conserva el método por tramos y diagonales de la malla")))
        bpy.types.Object.lm_bonsai_native = BoolProperty(
            name="Familia nativa de Revit",default=True,update=_new_type_request,
            description="Elige una plantilla o prepara una base desde las instaladas en Revit. Guarda cotas y fórmulas en la familia. Si Revit no admite el perfil, la propuesta quedará pendiente. Desactiva para regenerar con Lumora")
        bpy.types.Object.lm_bonsai_angles = EnumProperty(
            name="Inclinación y giro", default="AUTO", update=_new_type_request,
            description="Controles de instancia de Revit para secciones no paralelas. El cero conserva la forma original",
            items=(("AUTO","Detectar con IA","Activa los dos ángulos al detectar planos no paralelos en una superficie continua"),
                   ("REQUIRE","Exigir ángulos editables","Solicita una propuesta con ángulos. Una superficie incompatible queda pendiente"),
                   ("FIXED","Ángulos fijos","Mantiene la forma inicial y solicita únicamente las cotas lineales")))
        bpy.types.Object.lm_bonsai_nesting = EnumProperty(
            name="Cuerpo de la familia", default="AUTO", update=_new_type_request,
            description="La familia principal conserva el alojamiento, el corte y los puertos. Revit verifica la forma interior antes de aceptar",
            items=(("AUTO","Automático · IA","En muros y equipos prueba una familia anidada adaptativa y la generación directa. Mantiene ángulos continuos"),
                   ("ADAPTIVE","Exigir anidada adaptativa","Vincula dimensiones, inclinación y giro al cuerpo interior. Requiere una plantilla compatible"),
                   ("STEPS","Anidada · 9 posiciones","Alternativa para bases convencionales. Dimensiones fijas y tres pasos por ángulo. Solo al elegir esta opción"),
                   ("DIRECT","Sin anidar","Usa únicamente la generación directa de la versión 0.204"),
                   ("CONTINUOUS","Continua · plantillas restrictivas","Prueba la anidación nativa y, si la plantilla la rechaza, recalcula el cuerpo interior con Lumora al cambiar los ángulos en Revit. Mantiene el vano y las bocas fijas"),
                   ("NATIVE_SIZE","Medidas nativas · sin Lumora","Exige largo X, ancho Y y altura Z en la familia principal. Revit probará el cuerpo, el vano y las bocas. Si no son compatibles, conserva el original")))
        bpy.types.Object.lm_bonsai_fit_mm = FloatProperty(
            name="Tolerancia (mm)",default=10,min=.1,max=100,precision=1,update=_new_type_request,
            description="Máxima desviación admitida en las muestras de verificación del sólido en Revit")
        bpy.types.Object.lm_bonsai_cut = StringProperty(
            name="Perfil del vano",update=_new_type_request,
            description="Curva o malla cerrada de 6 a 64 puntos en el plano del muro. Vacío usa la sección de la pieza")
        bpy.types.Object.lm_bonsai_scale_ports = BoolProperty(
            name="Escalar puertos libres", default=True, update=_new_type_request,
            description="Adapta la sección de los puertos de familias nuevas a las dimensiones de su cara. Los puertos ya conectados mantienen su tamaño")
        bpy.types.Object.lm_bonsai_code = StringProperty(
            name="Código o SKU", maxlen=120, description="Identificador opcional de la familia en la Biblioteca de Lumora")
        bpy.types.Object.lm_bonsai_family = StringProperty(
            name="Familia", maxlen=255, description="Familia sugerida. Revit comprobará la categoría y el anfitrión")
        bpy.types.Object.lm_bonsai_type = StringProperty(
            name="Tipo", maxlen=255, description="Tipo sugerido. La elección final se confirma en Revit")
        bpy.types.Scene.lm_revit_bonsai = BoolProperty(
            name="Vincular a Bonsai al aplicar Revit", default=True,
            description="Sincroniza las piezas aceptadas con el IFC activo o crea un proyecto si Bonsai está activo")
    else:
        del bpy.types.Object.lm_bonsai_choose
        del bpy.types.Object.lm_bonsai_source
        del bpy.types.Object.lm_bonsai_nesting
        del bpy.types.Object.lm_bonsai_angles
        del bpy.types.Object.lm_bonsai_native
        del bpy.types.Object.lm_bonsai_surface
        del bpy.types.Object.lm_bonsai_fit_mm
        del bpy.types.Object.lm_bonsai_cut
        del bpy.types.Object.lm_bonsai_scale_ports
        del bpy.types.Object.lm_bonsai_code
        del bpy.types.Object.lm_bonsai_family
        del bpy.types.Object.lm_bonsai_type
        del bpy.types.Scene.lm_revit_bonsai


def notify(owner, text):
    if REPORT in owner:
        del owner[REPORT]
    owner[NOTICE] = text
    revit_review.redraw()


def on_commit(owner, document, keys):
    """Queue committed occurrences, never selections, previews, failed groups or deletions."""
    global _pending
    if not keys or not getattr(owner, "lm_revit_bonsai", False):
        return
    try:
        tool = import_module("bonsai.tool")
        f = tool.Ifc.get()
        if _pending is None:
            bpy.app.timers.register(start_pending, first_interval=.05)
            _pending = (owner, f, set())
        if _pending[:2] != (owner, f):
            raise ValueError("Cambió el proyecto activo")
        _pending[2].update((document, key) for key in keys)
        notify(owner, f'Pendientes de vincular · {len(_pending[2])}')
    except Exception as exc:
        reason = "Activa Bonsai para vincular" if isinstance(exc, ImportError) else str(exc)
        notify(owner, f"{reason} · {len(keys)} piezas")


def start_pending():
    global _pending
    if not _pending:
        return
    if running() or revit_review.applying():
        return .1
    owner, f, keys = _pending
    try:
        if not owner.lm_revit_bonsai or revit_review.active():
            raise ValueError("Vinculación automática pausada")
        if import_module("bonsai.tool").Ifc.get() is not f:
            raise ValueError("Cambió el IFC activo")
        window = next(w for w in bpy.context.window_manager.windows if w.scene == owner)
        area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
        region = next(r for r in area.regions if r.type == "WINDOW")
        with bpy.context.temp_override(window=window, area=area, region=region):
            if not bpy.ops.lumora.bonsai_project.poll():
                raise ValueError("Activa el modo Objeto")
            result = bpy.ops.lumora.bonsai_project("EXEC_DEFAULT", automatic=True)
            if "RUNNING_MODAL" not in result and "FINISHED" not in result:
                raise ValueError("Vinculación pendiente")
    except Exception as exc:
        notify(owner, f"{str(exc).strip() or 'Abre una vista 3D'} · {len(keys)} piezas")
    finally:
        _pending = None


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
        self.project = f.by_type("IfcProject")[0].GlobalId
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
        prior = bonsai_sync.migrate(obj)
        if self.review:
            row = self.rows[identity]
            if doc != self.review.document or not row.snapshot or row.snapshot[0] != obj.as_pointer():
                raise ValueError("Identidad de Revit no confirmada")
            incoming = self.review.item(row)
            data = incoming.get("revitData")
            if not data or incoming.get("deleted") or not revit_ifc_data.valid(data):
                raise ValueError("No hay ficha actual de Revit. Actualiza el complemento emisor")
        else:
            data = revit_ifc_data.read(obj)
        self.legacy += not bool(data)
        self.measured += bool(data.get("quantities"))
        category, name = bim.metadata(obj)
        if not bim.edits(obj).get("class") and data.get("ifcClass") in ifc_builder.IFC_CLASSES:
            category = data["ifcClass"]
        name = bim.edits(obj).get("level") or data.get("level") or name
        name = name if name and name not in {"—","-"} else "Sin nivel de Revit"
        sync = dict(bim_parameters.metadata(obj), Elemento=identity)
        entity = self.tool.Ifc.get_entity(obj)
        if entity is None and obj.get(bonsai_sync.KEY):
            # A lost Blender registry entry is recoverable only with both identities.
            from ifcopenshell.util.element import get_pset
            guid = json.loads(obj[bonsai_sync.KEY]).get("guid")
            if guid in self.cache["reserved"]:
                known = self.f.by_guid(guid)
                owner = get_pset(known, "Lumora_Sync", should_inherit=False) or {}
                if (known.is_a("IfcElement") and not self.tool.Ifc.get_object(known)
                        and owner.get("Documento") == doc and owner.get("Elemento") == identity):
                    bonsai_sync.load(obj, self.project, known, sync)
                    self.tool.Ifc.link(known, obj)
                    entity = known
        if entity is not None and (not entity.is_a("IfcElement") or self.tool.Ifc.get_object(entity) != obj):
            raise ValueError("El vínculo actual pertenece a otro elemento")
        elevation = data.get("elevationM")
        if elevation is None:
            elevation = self.fallback.get(name, 0.0)
        problems = []
        state = bonsai_sync.load(obj, self.project, entity, sync)
        if prior:
            state = json.loads(prior)
        if self.review:
            obj[revit_ifc_data.KEY] = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if entity is not None:
            current = get_container(entity)
            level_owned = "level" in state and state["level"] == bonsai_sync.storey(current)
            if any(getattr(entity, attr, ()) for attr in ("Decomposes", "Nests", "VoidsElements")):
                if current is None or current.Name != name:
                    problems.append("Nivel dependiente del anfitrión")
            elif (current is None and (not state or self.move)
                  or current is not None and current.is_a("IfcBuildingStorey") and current.Name != name
                  and (self.move or level_owned)):
                level = self.level(name, elevation)
                self.api.spatial.assign_container(self.f, products=[entity], relating_structure=level)
                self.place_in_tree(obj, level, current)
                state["level"] = bonsai_sync.storey(level)
            elif current is None or current.Name != name:
                problems.append("Se conserva el nivel de Bonsai")
            item = dict(properties=bim.properties(obj), storey=name, sync=sync, revit_data=data)
            if not self.review:
                original_class = entity.is_a()
                entity = bonsai_sync.reclassify(self, entity, category, state, problems)
                if entity.is_a() != original_class:
                    self.tool.Ifc.link(entity, obj)
                bonsai_sync.refresh_body(self, context, obj, entity, state, item, problems)
            local = []
            count, conflict = revit_ifc_data.fill(self.f, entity, item, existing=True,
                                                  baseline=state.setdefault("fields", {}), problems=local)
            self.existing += 1
            self.added += count
            if conflict:
                problems.append(f"{conflict} valores locales conservados · " + ", ".join(local))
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
            item.update(ifcGlobalId=guid, storey=name, sync=sync, ifc_class=ifc_builder.classify(obj.name, category))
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
            state = bonsai_sync.remember(self, obj, entity, level, item)
            self.created += 1
            self.place_in_tree(obj, level)
        assigned = get_container(entity)
        if (assigned and assigned.Name == name and data.get("elevationM") is not None
                and getattr(assigned, "Elevation", None) is not None
                and abs(assigned.Elevation*self.unit - elevation) > .001):
            problems.append("Revisa la cota del nivel compartido")
        obj[bonsai_sync.KEY] = bonsai_sync.encode(state, self.project, entity, sync)
        obj[bonsai_sync.PROJECT] = self.project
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


@bpy.app.handlers.persistent
def stop(*_, status="Interrumpido"):
    global _job, _pending
    if _pending and not _job:
        notify(_pending[0], "Vinculación pausada · vuelve a vincular")
        if bpy.app.timers.is_registered(start_pending):
            bpy.app.timers.unregister(start_pending)
        _pending = None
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
    automatic: BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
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
            if getattr(self, "automatic", False):
                if not _pending or _pending[0] != context.scene or _pending[1] is not tool.Ifc.get() or revit_review.active():
                    raise ValueError("La importación ya no está activa")
                objects = [o for o in objects if source(o) in _pending[2]]
                if len(objects) != len(_pending[2]) or {source(o) for o in objects} != _pending[2]:
                    raise ValueError("Revisa los identificadores repetidos o ausentes")
            elif review := revit_review._session:
                keys = {r.key for r in review.rows if r.snapshot and r.status not in revit_review.DELETIONS}
                objects = [o for o in objects if source(o)[0] == review.document and source(o)[1] in keys]
            if not objects:
                raise ValueError("No hay mallas recibidas de Revit en este alcance")
            documents = {source(o)[0] for o in objects}
            linked = {o[bonsai_sync.PROJECT] for o in candidates(context.scene.objects)
                      if o.get(bonsai_sync.PROJECT) and source(o)[0] in documents}
            active = tool.Ifc.get()
            if linked and (not active or linked != {p.GlobalId for p in active.by_type("IfcProject")}):
                raise ValueError("Abre el IFC original del vínculo de Revit")
            if not active:
                if getattr(tool.Blender, "is_default_scene", lambda: False)():
                    raise ValueError("Crea primero el proyecto en Bonsai para conservar los objetos iniciales")
                scale = context.scene.unit_settings.scale_length
                try:
                    if "FINISHED" not in bpy.ops.bim.create_project():
                        raise ValueError("Crea primero un proyecto IFC4 en Bonsai")
                finally:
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
            if NOTICE in context.scene:
                del context.scene[NOTICE]
            if hasattr(tool.Blender, "get_bim_props"):
                props = tool.Blender.get_bim_props()
                if hasattr(props, "is_dirty"):
                    props.is_dirty = True
            # IfcStore.link_element attaches callbacks to the last history step.
            # Create this step before the first level or product is linked.
            store.add_transaction_operation(self, rollback=lambda _: True, commit=lambda _: True)
            job.wm.progress_begin(0, len(objects))
            if bpy.app.background:
                for _ in objects:
                    job.step(context)
                stop(status="Finalizado con avisos" if job.issues else "Finalizado")
                return {"FINISHED"}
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
    box.prop(context.scene, "lm_revit_bonsai")
    if context.scene.get(NOTICE):
        box.label(text=context.scene[NOTICE], icon="INFO")
    button = "Solo datos Revit → Bonsai" if revit_review.active() else "Vincular Revit a Bonsai"
    box.operator(LUMORA_OT_bonsai_project.bl_idname, text=button, icon="LINKED")
    obj = context.active_object
    if obj and all(source(obj)):
        tool, f = scene._bonsai_file()
        entity = bim.linked_entity(obj, tool)
        box.label(text=f"Bonsai · {entity.is_a()} #{entity.id()}" if entity else "Sin vínculo IFC activo")
        if entity and obj.get(bonsai_sync.KEY):
            box.prop(obj, "lm_bonsai_choose")
            if obj.lm_bonsai_choose:
                box.prop(obj, "lm_bonsai_family")
                box.prop(obj, "lm_bonsai_type")
                box.prop(obj, "lm_bonsai_source")
                if obj.lm_bonsai_source in {"AUTO", "GENERATE"}:
                    box.prop(obj, "lm_bonsai_surface")
                    if obj.lm_bonsai_surface!="MESH":
                        box.prop(obj, "lm_bonsai_native")
                        if obj.lm_bonsai_native:
                            restrictive = obj.lm_bonsai_angles!="FIXED" and obj.lm_bonsai_nesting=="CONTINUOUS"
                            if not restrictive:
                                box.label(text="Editar sin Lumora",icon="CHECKMARK")
                            box.label(text="Plantilla automática · IA",icon="FILE_BLEND")
                            box.prop(obj, "lm_bonsai_angles")
                            box.prop(obj, "lm_bonsai_nesting")
                            if obj.lm_bonsai_nesting=="NATIVE_SIZE":
                                box.label(text="Largo X · Ancho Y · Altura Z",icon="DRIVER_DISTANCE")
                                box.label(text="Vano y bocas según perfil")
                                box.label(text="Si falla, se conserva el original")
                            if obj.lm_bonsai_angles!="FIXED":
                                box.label(text="0° conserva el perfil original")
                                if restrictive:
                                    box.label(text="Ángulos continuos · bocas fijas",icon="INFO")
                                    box.label(text="Si Revit limita la plantilla,",icon="INFO")
                                    box.label(text="Lumora recalcula al editar.")
                                    box.label(text="Revisa el modo en Revit.")
                                if obj.lm_bonsai_nesting=="STEPS":
                                    box.label(text="Medidas fijas · pasos −1, 0, 1",icon="INFO")
                                    box.label(text="Inclinación ±2° · Giro ±4°")
                                if (obj.lm_bonsai_angles=="REQUIRE" or obj.lm_bonsai_nesting in {"ADAPTIVE","STEPS","CONTINUOUS","NATIVE_SIZE"}) and obj.lm_bonsai_source=="AUTO":
                                    box.label(text="Se generará con IA",icon="INFO")
                            if entity.is_a() in {"IfcDoor","IfcWindow"}:
                                box.label(text="Vano en muro")
                            elif entity.is_a("IfcDistributionElement"):
                                box.label(text="Base con puertos MEP")
                            else:
                                box.label(text="Por nivel o adaptativa")
                        else:
                            box.label(text="Requiere Lumora al editar",icon="ERROR")
                        box.prop(obj, "lm_bonsai_fit_mm")
                    if obj.lm_bonsai_surface=="SMOOTH" and entity.is_a() in {"IfcDoor","IfcWindow"}:
                        box.prop_search(obj,"lm_bonsai_cut",context.scene,"objects")
                        box.label(text="Vacío usa la sección",icon="INFO")
                    if entity.is_a("IfcDistributionElement"):
                        if not (obj.lm_bonsai_native and obj.lm_bonsai_nesting in {"STEPS","CONTINUOUS"} and obj.lm_bonsai_angles!="FIXED" and obj.lm_bonsai_surface!="MESH"):
                            box.prop(obj, "lm_bonsai_scale_ports")
                if obj.lm_bonsai_source in {"AUTO", "LIBRARY"}:
                    box.prop(obj, "lm_bonsai_code")
            try:
                state = json.loads(obj[bonsai_sync.KEY])
                if state.get("guid") == entity.GlobalId and state.get("assignedType"):
                    box.label(text="Última asignación en Revit", icon="CHECKMARK")
                    box.label(text=state["assignedFamily"])
                    box.label(text=state["assignedType"])
                    if state.get("assignedSource"):
                        box.label(text=state["assignedSource"], icon="INFO")
            except (ValueError, TypeError, KeyError, AttributeError):
                box.label(text="Revisa el vínculo IFC", icon="ERROR")
    if REPORT not in context.scene:
        return
    r = json.loads(context.scene[REPORT])
    box.label(text=f'{r["status"]} · {r["done"]} / {r["total"]}')
    box.label(text=f'Nuevos {r["created"]} · Existentes {r["existing"]}')
    box.label(text=f'Campos actualizados · {r["added"]}')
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
            for line in msg.split(" · "):
                box.label(text=line)
    box.label(text="Guarda el IFC en Bonsai y el .blend.")


CLASSES = (LUMORA_OT_bonsai_project, LUMORA_OT_bonsai_issues)
