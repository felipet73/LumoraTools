"""Reconcile Lumora's budget, work plan and resources with an open IFC4.

Build a detached IFC graph for preview. Only the confirmed, unchanged graph
can enter the Bonsai transaction. Products are references, never copied.
"""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from importlib import import_module
import json
import math
import uuid

import bpy

from . import scene

RESOURCE = {"MO": "IfcLaborResource", "EQ": "IfcConstructionEquipmentResource",
            "MAT": "IfcConstructionMaterialResource", "TR": "IfcConstructionEquipmentResource",
            "OTH": "IfcConstructionProductResource"}
SEQUENCE = {"FS": "FINISH_START", "SS": "START_START", "FF": "FINISH_FINISH", "SF": "START_FINISH"}
UNITS = {
    "m": ("Length", "METRE", "LENGTHUNIT", 1), "m2": ("Area", "SQUARE_METRE", "AREAUNIT", 1),
    "m3": ("Volume", "CUBIC_METRE", "VOLUMEUNIT", 1), "kg": ("Weight", "GRAM", "MASSUNIT", 1),
    "h": ("Time", "SECOND", "TIMEUNIT", 3600),
}


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)


def digest(value):
    return sha256(dump(value).encode()).hexdigest()


def number(value):
    n = float(value)
    if not math.isfinite(n) or abs(n) > 1e15:
        raise ValueError("Cantidad o precio inválido")
    return n


def stamp(value, finish=False):
    if value:
        return date.fromisoformat(value[:10]).isoformat() + ("T23:59:59" if finish else "T00:00:00")


def fingerprint(entity):
    def plain(item):
        if isinstance(item, tuple):
            return [plain(x) for x in item]
        if hasattr(item, "is_a"):
            return item.GlobalId if item.is_a("IfcRoot") else [item.is_a(), plain(tuple(item))]
        return item
    return digest([entity.is_a(), plain(tuple(entity))])


def lookup(f, key):
    try:
        return f.by_guid(key)
    except RuntimeError:
        return None


class Preview:
    def __init__(self, active, data):
        import ifcopenshell
        projects = active.by_type("IfcProject")
        if active.schema not in ("IFC4", "IFC4X3") or len(projects) != 1 or not data["scope"]:
            raise ValueError("Abre un único proyecto IFC4 o IFC4.3 en Bonsai")
        self.active, self.project = active, projects[0]
        self.f = ifcopenshell.file(schema=active.schema)
        self.prefix = [self.project.GlobalId, data["scope"]]
        self.external = {self.project.GlobalId: self.project}
        self.by_gid = {}
        self.proxies, self.roots, self.before, self.stale, self.manifests = {}, {}, {}, {}, {}
        self.missing, self.conflicts = set(), []
        self.resolved = {}
        self.products = self.f.createIfcProject(GlobalId=self.project.GlobalId)
        self.items, self.resources = {}, {}
        self.uses = 0
        for budget in data["budgets"]:
            self.document(budget, False)
        if data.get("schedule"):
            self.document(data["schedule"], True)
        warehouse=None
        if data.get("warehouse") is not None:
            from .bonsai_consumption import build
            warehouse=build(self,data)
        if not self.manifests:
            raise ValueError("Elige un presupuesto o una planificación")
        self.reconcile()
        self.summary = dict(project=self.project.Name or "IFC", guid=self.project.GlobalId,
                            budgets=len(data["budgets"]), items=len(self.items), resources=len(self.resources),
                            tasks=len(self.f.by_type("IfcTask")), assignments=self.uses,
                            matched=len(self.external)-1, missing=len(self.missing), examples=sorted(self.missing)[:5],
                            conflicts=len(self.conflicts), details=self.conflicts[:5],
                            removed=sum(x.is_a("IfcObject") for x in self.stale.values()),
                            token=digest([self.prefix, data, self.before, self.resolved]))
        if warehouse is not None:
            self.summary["warehouse"]=warehouse

    def guid(self, *key):
        from ifcopenshell.guid import compress
        return compress(uuid.uuid5(uuid.NAMESPACE_URL, dump(["lumora-tracking-v1", *self.prefix, self.doc, *key])).hex)

    def root(self, kind, key, **kw):
        gid = self.guid(kind, key)
        if gid in self.roots:
            raise ValueError("Identificador de seguimiento repetido")
        obj = self.f.create_entity(kind, GlobalId=gid, **kw)
        self.roots[gid] = obj
        self.current[gid] = (obj, key)
        return obj

    def properties(self, obj, fields):
        props = []
        for name, val in fields.items():
            if val is None or val == "":
                continue
            value = self.f.createIfcText(val if isinstance(val, str) else dump(val))
            props.append(self.f.createIfcPropertySingleValue(name, None, value, None))
        if props:
            pset = self.root("IfcPropertySet", obj.GlobalId, Name="Lumora_Seguimiento", HasProperties=props)
            self.root("IfcRelDefinesByProperties", obj.GlobalId, RelatedObjects=[obj], RelatingPropertyDefinition=pset)

    def quantity(self, unit, amount):
        n = number(amount)
        spec = UNITS.get(unit.strip().lower().replace("²", "2").replace("³", "3"))
        if spec:
            kind, name, dim, factor = spec
            u = self.f.createIfcSIUnit(UnitType=dim, Name=name, Prefix="KILO" if kind=="Weight" else None)
            return self.f.create_entity("IfcQuantity"+kind, unit, None, u, n * factor)
        # A count in IFC4.3 must be integral. Preserve fractional custom units
        # as a number with their original symbol instead of rounding.
        if self.f.schema=="IFC4X3" and not n.is_integer():
            return self.f.createIfcQuantityNumber(unit or "u", None, None, n)
        return self.f.createIfcQuantityCount(unit or "u", None, None, int(n) if self.f.schema=="IFC4X3" else n)

    def price(self, value, unit):
        basis = self.quantity(unit, 1)
        price = self.f.createIfcCostValue(Name="USD/"+unit, AppliedValue=self.f.createIfcMonetaryMeasure(number(value)))
        if basis.Unit:
            price.UnitBasis = self.f.createIfcMeasureWithUnit(self.f.createIfcReal(float(basis[3])), basis.Unit)
        self.f.remove(basis)
        return price

    def product(self, ref):
        if ref in self.proxies:
            return self.proxies[ref]
        product = None
        if isinstance(ref, str) and len(ref)==22:
            product = lookup(self.active, ref)
        elif isinstance(ref, str) and ref.startswith("#") and ref[1:].isdigit():
            try:
                product = self.active.by_id(int(ref[1:]))
            except RuntimeError:
                pass
        if not product or not product.is_a("IfcProduct"):
            self.missing.add(str(ref))
            return None
        gid = product.GlobalId
        self.external[gid] = product
        self.resolved[ref] = gid
        if gid not in self.by_gid:
            self.by_gid[gid] = self.f.createIfcBuildingElementProxy(GlobalId=gid)
        self.proxies[ref] = self.by_gid[gid]
        return self.proxies[ref]

    def control(self, item, targets, key):
        if targets:
            self.root("IfcRelAssignsToControl", key, RelatingControl=item, RelatedObjects=targets)

    def document(self, doc, plan):
        self.doc = ["schedule" if plan else "budget", doc["id"]]
        self.current = {}
        name = dict(Name=doc["name"], Identification=doc["code"] or doc["id"])
        if plan:
            header = self.root("IfcWorkSchedule", "main", **name, PredefinedType="PLANNED",
                               StartTime=stamp(doc["start"]), FinishTime=stamp(doc["finish"], True),
                               CreationDate=stamp(doc["created"]))
        else:
            header = self.root("IfcCostSchedule", "main", **name, PredefinedType="BUDGET", UpdateDate=stamp(doc["updated"]))
        self.properties(header, dict(Documento=doc["id"], Archivo=doc["file"], Version=doc["version"],
                                     FechaCorte=doc.get("status"), Moneda="USD", Total=doc["total"],
                                     Avance=doc.get("progress"), Planificado=doc.get("planned")))
        declared = [header]
        for res in doc["resources"]:
            resource = self.root(RESOURCE[res["kind"]], res["id"], Name=res["name"], Identification=res["code"],
                                 BaseCosts=[self.price(res["price"], res["unit"])])
            if res.get("planned") is not None:
                amount = number(res["planned"])
                resource.BaseQuantity = self.quantity(res["unit"], amount)
                if res["unit"].lower()=="h" and amount>=0:
                    resource.Usage = self.f.createIfcResourceTime(ScheduleWork=f"PT{round(amount*3600)}S")
            if res["id"] in self.resources:
                raise ValueError("Recurso duplicado")
            self.resources[res["id"]] = resource
            declared.append(resource)
            self.properties(resource, dict(Recurso=res["id"], Clase=res["kind"], Unidad=res["unit"],
                                           PrecioUnitario=res["price"], CantidadPlanificada=res.get("planned"),
                                           Disponibilidad=res.get("availability")))
        nodes, children, outputs, allocations = {}, defaultdict(list), defaultdict(dict), defaultdict(list)
        for row in doc["rows"]:
            key = row["id"]
            name = dict(Name=row["name"], Identification=row["code"] or key)
            if plan:
                timing = self.f.createIfcTaskTime(
                    DurationType="WORKTIME", ScheduleDuration="P%uD" % row["duration"],
                    ScheduleStart=stamp(row["start"]), ScheduleFinish=stamp(row["finish"], True),
                    ActualStart=stamp(row["actualStart"]), ActualFinish=stamp(row["actualFinish"], True),
                    IsCritical=bool(row["critical"]), Completion=number(row["progress"])/100)
                if not 0 <= timing.Completion <= 1:
                    raise ValueError("Avance fuera del intervalo 0–100")
                obj = self.root("IfcTask", key, **name, IsMilestone=row["kind"]=="MILESTONE", TaskTime=timing)
            else:
                obj = self.root("IfcCostItem", key, **name)
                self.items[doc["id"], key] = obj
                if row["kind"]=="CHAPTER":
                    obj.CostValues = [self.f.createIfcCostValue(Category="*")]
                else:
                    obj.CostQuantities = [self.quantity(row["unit"], row["quantity"])]
                    obj.CostValues = [self.price(row["price"], row["unit"])]
            nodes[key] = obj
            children[row["parent"]].append(obj)
            products = {p.GlobalId:p for ref in row["products"] if (p:=self.product(ref))}
            used = []
            for entry in row["uses"]:
                resource = self.resources[entry["id"]]
                used.append(resource)
                if plan:
                    q = self.f.createIfcMeasureWithUnit(self.f.createIfcReal(number(entry["quantity"])),
                                                        self.f.createIfcContextDependentUnit(
                                                            self.f.createIfcDimensionalExponents(0,0,0,0,0,0,0),
                                                            "USERDEFINED", entry["unit"] or "u"))
                    self.root("IfcRelAssignsToProcess", [key, entry["id"]], RelatingProcess=obj,
                              RelatedObjects=[resource], QuantityInProcess=q)
                    self.uses += 1
            if plan:
                for gid in products:
                    outputs[gid][key] = obj
                for share in row["shares"]:
                    allocations[(share["budgetId"], share["lineId"])].append(obj)
            else:
                self.control(obj, [*products.values(), *used], ["line", key])
            self.properties(obj, dict(Id=key, Cantidad=row.get("quantity"), Unidad=row.get("unit"),
                                      Importe=row["cost"], Recursos=row["uses"] or None, Rubros=row.get("shares") or None,
                                      Responsable=row.get("responsible"), LineaBase=row.get("baseline"),
                                      Avance=row.get("progress"), Historial=row.get("log") or None))
        for parent, group in children.items():
            if parent is None:
                self.control(header, group, "main")
            else:
                self.root("IfcRelNests", parent, RelatingObject=nodes[parent], RelatedObjects=group)
        for gid, tasks in outputs.items():
            product = self.by_gid[gid]
            self.root("IfcRelAssignsToProduct", gid, RelatingProduct=product, RelatedObjects=list(tasks.values()))
        for item, tasks in allocations.items():
            self.control(self.items[item], list(dict.fromkeys(tasks)), ["share", *item])
        if plan:
            for row in doc["rows"]:
                for pred in row["predecessors"]:
                    days = int(pred["lag"])
                    lag = self.f.createIfcLagTime(LagValue=self.f.createIfcDuration(("-" if days<0 else "")+f"P{abs(days)}D"),
                                                   DurationType="WORKTIME") if days else None
                    self.root("IfcRelSequence", [pred["activityId"],row["id"]], TimeLag=lag,
                              RelatingProcess=nodes[pred["activityId"]], RelatedProcess=nodes[row["id"]],
                              SequenceType=SEQUENCE[pred["type"]])
        if plan:
            self.tasks=nodes
            self.schedule=header
        self.declare(doc,declared)

    def declare(self,doc,declared):
        index = {x.GlobalId:[key, fingerprint(x)] for x,key in self.current.values()}
        manifest = self.root("IfcRelDeclares", "index", Name="Lumora · seguimiento",
                             Description=dump(dict(version=doc["version"], source=self.doc, declared=sorted(x.GlobalId for x in declared), index=index)),
                             RelatingContext=self.products, RelatedDefinitions=declared)
        self.manifests[manifest.GlobalId] = manifest

    def reconcile(self):
        known = set()
        for gid, record in self.manifests.items():
            previous = lookup(self.active, gid)
            if previous is None:
                continue
            if not previous.is_a("IfcRelDeclares") or previous.RelatingContext != self.project:
                raise ValueError("Conflicto con una declaración IFC")
            old = json.loads(previous.Description)
            if old["version"] > json.loads(record.Description)["version"]:
                self.conflicts.append("Existe una versión posterior en el IFC")
            if sorted(x.GlobalId for x in previous.RelatedDefinitions)!=old["declared"]:
                self.conflicts.append("Se modificaron las declaraciones del proyecto")
            self.before[gid] = fingerprint(previous)
            known.add(gid)
            self.doc = old["source"]
            if self.guid("IfcRelDeclares", "index") != gid:
                raise ValueError("Referencia de seguimiento inválida")
            for key, (identity,expected) in old["index"].items():
                obj = lookup(self.active, key)
                if (not obj or obj.is_a("IfcProduct") or obj.is_a("IfcContext") or
                        self.guid(obj.is_a(), identity)!=key or fingerprint(obj)!=expected):
                    self.conflicts.append((obj.Name if obj else None) or key)
                    continue
                known.add(key)
                self.before[key] = expected
                if key not in self.roots:
                    self.stale[key] = obj
        for key, obj in self.roots.items():
            existing = lookup(self.active, key)
            if existing and (key not in known or existing.is_a()!=obj.is_a()):
                if (obj.Name or key) not in self.conflicts:
                    self.conflicts.append(obj.Name or key)
        for obj in self.stale.values():
            if any(getattr(x,"GlobalId",None) not in known for x in self.active.get_inverse(obj)):
                self.conflicts.append("Vínculos externos · "+(obj.Name or obj.GlobalId))

    def write(self):
        if self.conflicts:
            raise ValueError("Hay cambios locales pendientes en Bonsai")
        f = self.active
        actual = dict(self.external)
        for gid, obj in self.roots.items():
            actual[gid] = lookup(f, gid) or f.create_entity(obj.is_a(), GlobalId=gid)

        def copy(v):
            if isinstance(v, tuple):
                return tuple(copy(x) for x in v)
            if hasattr(v,"is_a"):
                return actual[v.GlobalId] if v.is_a("IfcRoot") else f.add(v)
            return v

        unused = set()
        for gid, obj in self.roots.items():
            if self.before.get(gid)==fingerprint(obj):
                continue
            dest = actual[gid]
            for i, v in enumerate(obj):
                if v is not None or dest[i] is not None:
                    for old in dest[i] if isinstance(dest[i],tuple) else (dest[i],):
                        if hasattr(old,"is_a") and old.id() and not old.is_a("IfcRoot"):
                            unused.add(old.id())
                    dest[i] = copy(v)
        for obj in self.stale.values():
            for v in obj:
                for old in v if isinstance(v,tuple) else (v,):
                    if hasattr(old,"is_a") and old.id() and not old.is_a("IfcRoot"):
                        unused.add(old.id())
            f.remove(obj)
        from ifcopenshell.util.element import remove_deep2
        for identifier in unused:
            try:
                old = f.by_id(identifier)
            except RuntimeError:
                continue
            if not f.get_total_inverses(old):
                remove_deep2(f, old)


_pending = None


class LUMORA_OT_tracking(bpy.types.Operator):
    bl_idname = "lumora.bonsai_tracking"
    bl_label = "Actualizar seguimiento de Lumora"
    bl_options = {"UNDO", "INTERNAL"}

    def execute(self, context):
        if not _pending:
            return {"CANCELLED"}
        view, store = _pending
        f = view.active
        store.begin_transaction(self)
        try:
            f.begin_transaction()
            try:
                view.write()
            except Exception:
                f.discard_transaction()
                raise
            f.end_transaction()
            callback = getattr(store, "get_ifc_file_undo_callback", None)
            store.add_transaction_operation(self,
                rollback=callback("UNDO") if callback else lambda _: f.undo(),
                commit=callback("REDO") if callback else lambda _: f.redo())
        finally:
            store.end_transaction(self)
        return {"FINISHED"}


def commit(view,store):
    global _pending
    from . import bonsai_colors
    if view.active.transaction is not None or store.current_transaction or _pending:
        raise ValueError("Finaliza la edición de Bonsai antes de continuar.")
    bonsai_colors.clear()
    _pending = view, store
    try:
        if "FINISHED" not in bpy.ops.lumora.bonsai_tracking():
            raise ValueError("Bonsai no aplicó los cambios.")
    finally:
        _pending = None


def handle(message):
    tool, f = scene._bonsai_file()
    if not f:
        return {"error":"Abre un IFC en Bonsai antes de enviar el seguimiento."}
    try:
        store = import_module("bonsai.bim.ifc").IfcStore
        if f.transaction is not None or store.current_transaction or _pending:
            return {"error":"Finaliza la edición actual de Bonsai y vuelve a revisar."}
        view = Preview(f, message["data"])
        if message["mode"]=="preview":
            return view.summary
        if message["mode"]!="apply" or view.conflicts or message.get("token")!=view.summary["token"]:
            return {"error":"Cambió el IFC o hay ediciones locales. Vuelve a revisar."}
        commit(view,store)
        try:
            if hasattr(tool.Blender, "get_bim_props"):
                tool.Blender.get_bim_props().is_dirty = True
            import_module("bonsai.bim.handler").refresh_ui_data()
        except Exception:
            view.summary["refresh"] = True
        return dict(view.summary, applied=True)
    except Exception as exc:
        return {"error":"No se pudo importar el seguimiento. "+str(exc)[:240]}
