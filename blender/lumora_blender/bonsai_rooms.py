"""Native IfcSpace schedules and IfcZone apartment membership in Bonsai."""
import json
from pathlib import Path
from importlib import import_module

import bpy
from bpy.props import BoolProperty, FloatProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import bonsai_tracking, room_data, scene


class Edit:
    def __init__(self,file,packet):
        self.active=file
        self.changes=room_data.prepare(file,packet)
        self.token=bonsai_tracking.digest([file.by_type("IfcProject")[0].GlobalId,
                                          room_data.schedule(file),packet])

    def write(self):
        room_data.apply(self.active,self.changes)


def send(message):
    tool,file=scene._bonsai_file()
    if not file or file.schema not in ("IFC4","IFC4X3"):
        raise ValueError("Abre un proyecto IFC4 o IFC4.3 en Bonsai.")
    if message.get("action")=="read":
        return room_data.schedule(file)
    edit=Edit(file,message["package"])
    count=len(edit.changes)
    summary=dict(token=edit.token,count=count,new=sum(not obj for obj,_,_ in edit.changes))
    if not message.get("confirm") or not count:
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

    def execute(self,context):
        try:
            packet=send(dict(action="read"))
            room_data.clean(packet)
            Path(self.filepath).write_text(json.dumps(packet,ensure_ascii=False,indent=2),encoding="utf-8")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class LUMORA_OT_rooms_in(bpy.types.Operator,ImportHelper):
    bl_idname="lumora.rooms_in"
    bl_label="Importar habitaciones"
    filename_ext=".json"
    filter_glob: StringProperty(default="*.json",options={"HIDDEN"})

    def execute(self,context):
        try:
            if Path(self.filepath).stat().st_size>8388608:
                raise ValueError("Máximo 8 MB")
            packet=json.loads(Path(self.filepath).read_text(encoding="utf-8-sig"))
            result=send(dict(package=packet))
            if not result["count"]:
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

    def invoke(self,context,event):
        return context.window_manager.invoke_props_dialog(self,width=380)

    def draw(self,context):
        self.layout.label(text=f"Nuevas {self.new} · Cambios {self.count-self.new}")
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


def draw(ui,context):
    header,box=ui.panel("lm_bonsai_rooms",default_closed=True)
    header.label(text="Habitaciones y departamentos")
    if box:
        box.operator("lumora.room",text="Crear en cursor 3D",icon="ADD").create=True
        box.operator("lumora.room",text="Editar o agrupar selección",icon="GROUP").create=False
        line=box.row(align=True)
        line.operator("lumora.rooms_in",text="Importar")
        line.operator("lumora.rooms_out",text="Exportar")


CLASSES=(LUMORA_OT_room,LUMORA_OT_rooms_in,LUMORA_OT_rooms_out,LUMORA_OT_rooms_confirm)
