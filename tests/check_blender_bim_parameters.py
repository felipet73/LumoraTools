"""Real Blender data blocks, stale review, idempotence and native bridge round trip."""
import json
import sys
from pathlib import Path
import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim, bim_parameters as api, revit_link as link, scene
from lumora_blender.link import LinkError

assert bpy.app.background and "--factory-startup" in sys.argv
addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()

def piece(i):
    return dict(id="bar-"+str(i), name="Barra "+str(i), category="IfcReinforcingBar", level="Planta baja",
                revision="v1", color=[100,100,100], properties={
                    "Revit.TypeId":"rvt:demo-T16","Revit.IfcGUID":str(i)+"mnD2VT3z2S9D7o0sWZ__9"},
                vertices=[[0,0,0],[1,0,0],[1,0,2],[0,0,2]],faces=[[0,1,2],[0,2,3]])

link.receive(dict(format=link.FORMAT, units="m", document="demo", elements=[piece(1),piece(2)]))
a,b = (bpy.data.objects["Barra "+str(i)] for i in (1,2))
def field(obj,key,value,unit="",scope="instance"):
    return dict(guid=obj["Revit.IfcGUID"], typeKey="rvt:demo-T16",
                field=dict(name=key,kind="number" if unit else "text",value=value,scope=scope,unit=unit))

package=dict(format="lumora.bim-parameters/1",document="demo",changes=[
    field(a,"Longitud nominal","150","mm","type"),field(b,"Longitud nominal","150","mm","type"),
    field(a,"Control","0012")])
if "--" in sys.argv:
    package=json.loads(Path(sys.argv[-1]).read_text())

def reject(message):
    try:
        api.sync(message)
        raise AssertionError("Invalid batch accepted")
    except LinkError:
        pass

message=dict(package=package)
preview=api.sync(message)
assert preview["count"]==2 and not bim.edits(a)
a[bim._KEY]=json.dumps({"level":"PB"})
reject(dict(message,confirm=preview["token"]))
assert not bim.edits(b)
preview=api.sync(message)
api.sync(dict(message,confirm=preview["token"]))
assert api.sync(message)["count"]==0
assert bim.properties(a)["Control"]=="0012" and "Control" not in bim.properties(b)
assert bim.properties(b)["Longitud nominal"]==150
assert next(f for f in link._parameters(b) if f["name"]=="Longitud nominal")["unit"]=="mm"
assert "Lumora_Sync" in scene.ifc_bytes().decode()
assert bim.edits(a)["level"]=="PB"
before=a[bim._KEY],b[bim._KEY]
reject(dict(package=dict(package,document="foreign")))
reject(dict(package=dict(package,changes=[field(a,"longitud nominal","2","kg","type")])))
reject(dict(package=dict(package,changes=[field(a,"Peso","2","kg","type"),field(b,"peso","3","kg","type")])))
reject(dict(package=dict(package,changes=[field(a,"Área","2","bad")])))
clone=a.copy()
bpy.context.collection.objects.link(clone)
reject(message)
assert (a[bim._KEY],b[bim._KEY])==before
bpy.data.objects.remove(clone,do_unlink=True)
update=dict(package=dict(package,changes=[field(a,"longitud nominal","25","cm","type")]))
api.sync(dict(update,confirm=api.sync(update)["token"]))
assert bim.properties(b)["Longitud nominal"]==25 and len(bim.edits(b)["props"])==1
assert json.loads(api.metadata(b)["Campos"])[0]["unit"]=="cm"
addon.unregister()
print("PASS · lote, tipo, unidades, identidad, revisión obsoleta, repetición y vuelta a IFC")
