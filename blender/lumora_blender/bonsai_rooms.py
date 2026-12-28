"""Native IfcSpace schedules and IfcZone apartment membership in Bonsai."""
import csv
import json
from pathlib import Path
from importlib import import_module

import bpy
from bpy.props import BoolProperty, FloatProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import bonsai_tracking, room_data, scene, room_takeoff, room_ifc, department_costs


class Edit:
    def __init__(self,file,packet):
        self.active=file
        self.changes=room_data.prepare(file,packet)
        before=room_ifc.saved(file)
        current={r["id"]:r for r in room_data.schedule(file)["rooms"]}
        current.update((r["id"],r) for r in packet["rooms"])
        incoming=packet.get("takeoff")
        self.takeoff=None
        if before or incoming:
            combined={}
            for section in ("finishes","shared"):
                previous={v["id"]:v for v in before.get(section,[])}
                items=incoming.get(section,[]) if incoming else []
                if len({v["id"] for v in items})!=len(items):
                    raise ValueError("Hay identificadores duplicados en la medición.")
                previous.update((v["id"],v) for v in items)
                combined[section]=list(previous.values())
            combined["finishes"]=[r for r in combined["finishes"] if r["id"] in current]
            data=room_takeoff.calculate(list(current.values()),combined)
            if data!=before:
                self.takeoff=data
        self.token=bonsai_tracking.digest([file.by_type("IfcProject")[0].GlobalId,
                                          room_data.schedule(file),packet,before])

    def write(self):
        room_data.apply(self.active,self.changes)
        if self.takeoff:
            room_ifc.write(self.active,self.takeoff)


def send(message):
    tool,file=scene._bonsai_file()
    if not file or file.schema not in ("IFC4","IFC4X3"):
        raise ValueError("Abre un proyecto IFC4 o IFC4.3 en Bonsai.")
    if message.get("action")=="measure":
        return room_ifc.packet(file)
    if message.get("action")=="read":
        return room_data.schedule(file)
    edit=Edit(file,message["package"])
    count=len(edit.changes)
    summary=dict(token=edit.token,count=count,new=sum(not obj for obj,_,_ in edit.changes))
    if edit.takeoff:
        summary["measured"]=len(edit.takeoff["finishes"])
        summary["distributed"]=len(edit.takeoff["shared"])
    if not message.get("confirm") or not (count or edit.takeoff):
        return summary
    if edit.token!=message["confirm"]:
        raise ValueError("Cambió el cuadro o el IFC. Vuelve a revisar.")
    store=import_module("bonsai.bim.ifc").IfcStore
    bonsai_tracking.commit(edit,store)
    summary["applied"]=True
    try:
        if hasattr(tool.Blender,"get_bim_props"):
            tool.Blender.get_bim_props().is_dirty=True
        import_module("bonsai.bim.handler").refresh_ui_data()
    except Exception:
        summary["reload"]=True
    return summary


def handle(message):
    try:
        return send(message)
    except Exception as exc:
        return {"error":str(exc)[:240]}


def selected(context):
    tool,f=scene._bonsai_file()
    if not f:
        raise ValueError("Abre el IFC en Bonsai.")
    rooms=[]
    for obj in context.selected_objects:
        ent=tool.Ifc.get_entity(obj)
        if ent and ent.is_a("IfcSpace"):
            rooms.append(room_data.read(ent))
    return rooms


class LUMORA_OT_room(bpy.types.Operator):
    bl_idname="lumora.room"
    bl_label="Habitaciones y departamentos"
    bl_description="Crea un espacio en el cursor 3D o edita las habitaciones IFC seleccionadas"
    create: BoolProperty()
    number: StringProperty(name="Número")
    name: StringProperty(name="Nombre")
    level: StringProperty(name="Nivel IFC")
    unit: StringProperty(name="Departamento",description="Vacío retira la asignación de Lumora")
    width: FloatProperty(name="Ancho (m)",default=3,min=.1,max=1000)
    depth: FloatProperty(name="Fondo (m)",default=4,min=.1,max=1000)
    height: FloatProperty(name="Altura (m)",default=2.7,min=.1,max=1000)

    def invoke(self,context,event):
        try:
            self.rooms=[] if self.create else selected(context)
            if self.create:
                import ifcopenshell.guid
                _,f=scene._bonsai_file()
                if not f:
                    raise ValueError("Abre un IFC en Bonsai.")
                levels=f.by_type("IfcBuildingStorey")
                self.level=levels[0].Name or "" if len(levels)==1 else ""
                self.guid=ifcopenshell.guid.new()
            elif not self.rooms:
                raise ValueError("Selecciona una o varias habitaciones IfcSpace.")
            else:
                row=self.rooms[0]
                self.name,self.number,self.unit=row["name"],row["number"],row["unit"]
                if len({r["unit"] for r in self.rooms})>1:
                    self.unit=""
            return context.window_manager.invoke_props_dialog(self,width=340)
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}

    def draw(self,context):
        ui=self.layout
        if self.create or len(self.rooms)==1:
            ui.prop(self,"number")
            ui.prop(self,"name")
        else:
            ui.label(text=f"{len(self.rooms)} habitaciones seleccionadas")
        ui.prop(self,"unit")
        if self.create:
            ui.label(text="Cursor 3D · centro del piso en coordenadas IFC")
            ui.prop(self,"level")
            for prop in ("width","depth","height"):
                ui.prop(self,prop)
        else:
            ui.label(text="Vacío quita el departamento de la selección")

    def execute(self,context):
        try:
            if self.create:
                point=context.scene.cursor.location*(context.scene.unit_settings.scale_length or 1)
                rows=[dict(id=self.guid,number=self.number,name=self.name,level=self.level,unit=self.unit,
                           point=list(point),size=[self.width,self.depth,self.height])]
            else:
                if selected(context)!=self.rooms:
                    raise ValueError("Cambió la selección. Revisa otra vez.")
                rows=[dict(r,unit=self.unit) for r in self.rooms]
                if len(rows)==1:
                    rows[0].update(number=self.number,name=self.name)
            packet=dict(format=room_data.FORMAT,rooms=rows)
            result=send(dict(package=packet))
            send(dict(package=packet,confirm=result["token"]))
            self.report({"INFO"},"Guarda y recarga el IFC para ver las habitaciones nuevas." if self.create
                        else f"Habitaciones actualizadas · {result['count']}")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_rooms_out(bpy.types.Operator,ExportHelper):
    bl_idname="lumora.rooms_out"
    bl_label="Exportar habitaciones"
    filename_ext=".json"
    measured: BoolProperty(name="Incluir acabados y costos compartidos",default=False)

    def execute(self,context):
        try:
            packet=send(dict(action="measure" if self.measured else "read"))
            room_data.clean(packet)
            Path(self.filepath).write_text(json.dumps(packet,ensure_ascii=False,indent=2),encoding="utf-8")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_room_costs(bpy.types.Operator):
    bl_idname="lumora.room_costs"
    bl_label="Comparar costos por departamento"
    bl_description="Lee el corte de Presupuestos sin modificar cantidades ni escribir costos en el IFC"
    filepath: StringProperty(options={"HIDDEN"})
    search: StringProperty(name="Buscar")
    grouping: bpy.props.EnumProperty(name="Ver", items=[
        ("department","Departamento",""), ("room","Habitación",""),
        ("line","Rubro",""), ("detail","Habitación y rubro","")])
    page: bpy.props.IntProperty(name="Página",min=1,default=1)

    def invoke(self,context,event):
        try:
            path=Path(self.filepath)
            if path.stat().st_size>8388608:
                raise ValueError("Máximo 8 MB")
            self.doc=json.loads(path.read_text(encoding="utf-8-sig"))
            self.groupings={k:department_costs.summarize(self.doc,k) for k in ("department","room","line","detail")}
            return context.window_manager.invoke_props_dialog(self,width=680)
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}

    def draw(self,context):
        def money(value):
            return "Pendiente" if value is None else f"{value/100:,.2f}"
        ui=self.layout
        ui.label(text=f"{self.doc.get('budgetName','')} · v{self.doc.get('version')} · {self.doc.get('through') or 'Sin corte'}")
        ui.label(text="USD · Corte de Lumora. Los consumos se prorratean por medición.",icon="INFO")
        bar=ui.row()
        bar.prop(self,"search")
        bar.prop(self,"page")
        ui.prop(self,"grouping",expand=True)
        matches=[r for r in self.groupings[self.grouping] if self.search.casefold() in (r["unit"] or "Sin asignar").casefold()]
        pages=max(1,(len(matches)+5)//6)
        page=min(pages,self.page)
        ui.label(text=f"{len(matches)} grupos · Página {page} de {pages}")
        for r in matches[(page-1)*6:page*6]:
            box=ui.box()
            box.label(text=f"{r['unit'] or 'Sin asignar'} · Presupuesto {money(r['budget'])} · Real {money(r['actual'])} · Δ {money(r['delta'])}")
            box.label(text=f"Materiales APU {money(r['materials'])} · Usados en obra {money(r['stock'])}")
            if r["labor"] is not None:
                box.label(text=f"Mano de obra {money(r['labor'])} · Equipos {money(r['equipment'])} · Gastos {money(r['expense'])}")
            if r["laborMinutes"] is not None or r["equipmentMinutes"] is not None:
                def hours(n):
                    return "—" if n is None else f"{n//60}:{n%60:02d}"
                box.label(text=f"Partes · h:mm · Personal {hours(r['laborMinutes'])} · Equipos {hours(r['equipmentMinutes'])}")
        ui.label(text="Si faltan respaldos, revisa el corte en Lumora. El IFC se conserva intacto.")

    def execute(self,context):
        return {"FINISHED"}


class LUMORA_OT_rooms_in(bpy.types.Operator,ImportHelper):
    bl_idname="lumora.rooms_in"
    bl_label="Importar habitaciones o consultar costos"
    filename_ext=".json"
    filter_glob: StringProperty(default="*.json",options={"HIDDEN"})

    def execute(self,context):
        try:
            if Path(self.filepath).stat().st_size>8388608:
                raise ValueError("Máximo 8 MB")
            packet=json.loads(Path(self.filepath).read_text(encoding="utf-8-sig"))
            if packet.get("format")==department_costs.FORMAT:
                return bpy.ops.lumora.room_costs("INVOKE_DEFAULT",filepath=self.filepath)
            result=send(dict(package=packet))
            if not result["count"] and "measured" not in result:
                self.report({"INFO"},"Sin cambios")
                return {"FINISHED"}
            return bpy.ops.lumora.rooms_confirm("INVOKE_DEFAULT",filepath=self.filepath,**result)
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_rooms_confirm(bpy.types.Operator):
    bl_idname="lumora.rooms_confirm"
    bl_label="Actualizar habitaciones IFC"
    filepath: StringProperty()
    token: StringProperty()
    count: bpy.props.IntProperty()
    new: bpy.props.IntProperty()
    measured: bpy.props.IntProperty()
    distributed: bpy.props.IntProperty()

    def invoke(self,context,event):
        return context.window_manager.invoke_props_dialog(self,width=380)

    def draw(self,context):
        self.layout.label(text=f"Nuevas {self.new} · Cambios {self.count-self.new}")
        if self.measured or self.distributed:
            self.layout.label(text=f"Acabados {self.measured} · Elementos a repartir {self.distributed}")
        self.layout.label(text="Se conservan las geometrías y niveles existentes.")

    def execute(self,context):
        try:
            packet=json.loads(Path(self.filepath).read_text(encoding="utf-8-sig"))
            send(dict(package=packet,confirm=self.token))
            self.report({"INFO"},"Guarda y recarga el IFC en Bonsai.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_room_share(bpy.types.Operator):
    bl_idname="lumora.room_share"
    bl_label="Distribuir un elemento compartido"
    bl_description="Selecciona un muro, losa o instalación y los espacios a los que sirve"
    basis: bpy.props.EnumProperty(name="Por",items=[
        ("area","Área de piso","Área de las habitaciones beneficiarias"),
        ("equal","Departamentos","Una participación por departamento")])
    uom: bpy.props.EnumProperty(name="Unidad",items=[(s,s,s) for s in ("u","m","m²","m³")])
    quantity: StringProperty(name="Cantidad total")
    cost: StringProperty(name="Costo total USD",description="Vacío si todavía no existe costo")

    def invoke(self,context,event):
        try:
            tool,f=scene._bonsai_file()
            rooms=selected(context)
            objects=[tool.Ifc.get_entity(o) for o in context.selected_objects]
            obj,=[x for x in objects if x and room_ifc.item_kind(x)]
            if not rooms:
                raise ValueError()
            self.packet=send(dict(action="measure"))
            self.fingerprint=bonsai_tracking.digest(self.packet)
            items=self.packet["takeoff"]["shared"]
            self.item=next((r for r in items if r["id"]==obj.GlobalId),None)
            if not self.item:
                self.item=dict(id=obj.GlobalId,kind=room_ifc.item_kind(obj),name=obj.Name or obj.is_a(),
                               quantity=1,uom="u",basis="area",cost=None)
                items.append(self.item)
            self.item["rooms"]=[r["id"] for r in rooms]
            self.quantity=str(self.item["quantity"])
            self.uom,self.basis=self.item["uom"],self.item["basis"]
            self.cost="" if self.item["cost"] is None else str(self.item["cost"])
            return context.window_manager.invoke_props_dialog(self,width=375)
        except (ValueError,AttributeError):
            self.report({"WARNING"},"Selecciona un solo muro, losa o instalación y sus habitaciones IFC.")
            return {"CANCELLED"}

    def draw(self,context):
        self.layout.label(text=self.item["name"])
        self.layout.label(text=f"Reemplazar destinos · {len(self.item['rooms'])} habitaciones")
        for prop in ("quantity","uom","cost","basis"):
            self.layout.prop(self,prop)

    def execute(self,context):
        try:
            if bonsai_tracking.digest(send(dict(action="measure")))!=self.fingerprint:
                raise ValueError("Cambió el IFC. Revisa de nuevo.")
            self.item.update(quantity=float(self.quantity.replace(",",".")),uom=self.uom,
                             cost=float(self.cost.replace(",",".")) if self.cost.strip() else None,basis=self.basis)
            check=send(dict(package=self.packet))
            send(dict(package=self.packet,confirm=check["token"]))
            self.report({"INFO"},"Reparto actualizado. Guarda el IFC.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_takeoff(bpy.types.Operator):
    bl_idname="lumora.room_takeoff"
    bl_label="Cuantificar acabados y repartir costos"
    bl_description="Revisa las cantidades antes de actualizar el IFC. Los importes se guardan en el archivo"
    def invoke(self,context,event):
        try:
            self.packet=send(dict(action="measure"))
            self.check=send(dict(package=self.packet))
            return context.window_manager.invoke_props_dialog(self,width=410)
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}

    def draw(self,context):
        data=self.packet["takeoff"]
        ui=self.layout
        ui.label(text=f"Habitaciones {len(data['finishes'])} · Elementos {len(data['shared'])}")
        for key,label in zip(room_takeoff.FIELDS,("Piso m²","Cielo m²","Paredes m²","Rodapié m")):
            values=[r[key] for r in data["finishes"] if r[key] is not None]
            ui.label(text=f"{label} · {sum(values):.3f}   Pendientes {len(data['finishes'])-len(values)}")
        totals={}
        for a in data["allocations"]:
            if a["cost"] is not None:
                totals[a["unit"]]=totals.get(a["unit"],0)+room_takeoff.scaled(a["cost"],100)
        for key,value in sorted(totals.items())[:10]:
            ui.label(text=f"{key or 'Sin asignar'} · USD {value/100:.2f}")
        ui.label(text="Sin costo · "+str(sum(i["cost"] is None for i in data["shared"])))
        ui.label(text="Revisa vanos y superficies brutas en el CSV.",icon="INFO")
        ui.label(text="El IFC incluirá costos. No se modifican los presupuestos.")

    def execute(self,context):
        try:
            if self.packet!=send(dict(action="measure")):
                raise ValueError("Cambió el modelo. Vuelve a cuantificar.")
            send(dict(package=self.packet,confirm=self.check["token"]))
            self.report({"INFO"},"Revisión terminada. Guarda el IFC en Bonsai.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_takeoff_csv(bpy.types.Operator,ExportHelper):
    bl_idname="lumora.room_takeoff_csv"
    bl_label="Mediciones y reparto CSV"
    filename_ext=".csv"

    def execute(self,context):
        try:
            packet=send(dict(action="measure"))
            with open(self.filepath,"w",encoding="utf-8-sig",newline="") as out:
                writer=csv.writer(out,delimiter=";")
                for row in room_takeoff.csv_rows(packet):
                    writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","@","+","-"))
                                     else v for v in row])
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


def draw(ui,context):
    header,box=ui.panel("lm_bonsai_rooms",default_closed=True)
    header.label(text="Habitaciones y departamentos")
    if box:
        box.operator("lumora.room",text="Crear en cursor 3D",icon="ADD").create=True
        box.operator("lumora.room",text="Editar o agrupar selección",icon="GROUP").create=False
        box.operator("lumora.room_share",text="Repartir selección",icon="GROUP")
        box.operator("lumora.room_takeoff",text="Cuantificar y repartir",icon="DRIVER_DISTANCE")
        box.operator("lumora.room_takeoff_csv",icon="EXPORT")
        box.operator("lumora.rooms_in",text="Costos de Presupuestos · JSON",icon="FILE_FOLDER")
        line=box.row(align=True)
        line.operator("lumora.rooms_in",text="Importar")
        line.operator("lumora.rooms_out",text="Exportar")


CLASSES=(LUMORA_OT_room_costs,LUMORA_OT_room_share,LUMORA_OT_takeoff,LUMORA_OT_takeoff_csv,LUMORA_OT_room,LUMORA_OT_rooms_in,LUMORA_OT_rooms_out,LUMORA_OT_rooms_confirm)
