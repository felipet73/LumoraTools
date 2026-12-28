"""Real Blender and IFCs, substituting only the Bonsai transaction/UI registry."""
import sys
from pathlib import Path
from types import SimpleNamespace
import bpy
import ifcopenshell
import ifcopenshell.validate
from ifcopenshell.util.element import get_pset

assert bpy.app.background and "--factory-startup" in sys.argv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"blender"))
import lumora_blender as addon
from lumora_blender import bonsai_tracking as tracking

addon.register()
def fixture(wall):
    doc = dict(code="A", version=1, file="f1", updated="2026-01-01", total="60")
    resource = dict(id="MO", code="MO", name="Albañil", kind="MO", price="5",unit="h",planned=12)
    uses = [dict(id="MO",quantity=12,unit="h")]
    line = dict(id="L", code="01", name="Muro", kind="ITEM", unit="m²", quantity="10", price="6",
                cost="60", products=[wall.GlobalId,"no asignado"], uses=uses,parent="C")
    chapter = dict(line,id="C",code="1",parent=None,name="Albañilería",kind="CHAPTER",uses=[],products=[])
    budget = dict(doc,id="b", name="Presupuesto de obra", resources=[resource,dict(resource,id="MAT",
        kind="MAT",name="Cemento",unit="kg",code="MAT")], rows=[chapter,line])
    task = dict(id="T", code="01.01", name="Ejecución",kind="TASK",parent=None, start="2026-01-01",
        finish="2026-01-03",duration=3, critical=True,actualStart="2026-01-01", actualFinish=None,
        progress=25, cost="60", uses=uses, products=[wall.GlobalId], predecessors=[],
        shares=[dict(budgetId="b",lineId="L",quantity=10)],log=[dict(date="2026-01-01",progress=25)])
    end = dict(task,id="F",code="02",name="Entrega", kind="MILESTONE",progress=0,actualStart=None,
        start="2026-01-03",duration=0, uses=[],shares=[],products=[],log=[],
        predecessors=[dict(activityId="T",type="FS",lag=1)])
    plan = dict(doc,id="s",name="Plan de obra",start=task["start"],finish=end["finish"],created=doc["updated"],
                resources=[],rows=[task,end])
    return dict(scope="empresa", budgets=[budget],schedule=plan)


store = SimpleNamespace(current_transaction=None, begin_transaction=lambda _:None, end_transaction=lambda _:None,
    add_transaction_operation=lambda op,**callbacks: store.__dict__.update(callbacks))
tracking.import_module = lambda name: SimpleNamespace(IfcStore=store,refresh_ui_data=lambda:None)
tracking.scene._bonsai_file = lambda:(SimpleNamespace(Blender=SimpleNamespace()), f)
def apply(data):
    response = tracking.handle(dict(mode="preview",data=data))
    assert not response.get("error") and not response["conflicts"], response
    result = tracking.handle(dict(mode="apply",data=data,token=response["token"]))
    assert result.get("applied"),result
    return result


for schema in ["IFC4","IFC4X3"]:
    f = ifcopenshell.file(schema=schema)
    f.createIfcProject(GlobalId=ifcopenshell.guid.new(),Name="Seguimiento de obra")
    wall = f.createIfcWall(GlobalId=ifcopenshell.guid.new(), Name="Muro de prueba")
    guid = wall.GlobalId
    data = fixture(wall)
    before = f.to_string()
    assert tracking.handle(dict(mode="apply",data=data,token="expired")).get("error")
    assert before==f.to_string()
    result = apply(data)
    assert (result["matched"],result["missing"],result["assignments"])==(1,1,1)
    assert f.by_type("IfcRelAssignsToProduct")[0].RelatingProduct==wall
    store.rollback(None)
    assert not f.by_type("IfcTask")
    store.commit(None)
    first = {x.GlobalId for x in f.by_type("IfcRoot")}
    f = ifcopenshell.file.from_string(f.to_string())
    logger=ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f,logger)
    assert not logger.statements,logger.statements[:2]
    apply(data)
    assert len(first)==len(f.by_type("IfcRoot")) and len(f.by_type("IfcLaborResource"))==1
    assert f.by_type("IfcLaborResource")[0].Usage.ScheduleWork=="PT43200S"
    assert len(f.by_type("IfcRelSequence"))==1
    assert f.by_type("IfcRelAssignsToProcess")[0].QuantityInProcess.ValueComponent.wrappedValue==12
    task = next(t for t in f.by_type("IfcTask") if not t.IsMilestone)
    assert task.TaskTime.Completion==.25
    data["schedule"]["rows"][0]["progress"]=60
    data["schedule"]["version"]=2
    apply(data)
    assert task.TaskTime.Completion==.6 and get_pset(task,"Lumora_Seguimiento")["Avance"]=="60"
    assert len(f.by_type("IfcTaskTime"))==2 and first=={x.GlobalId for x in f.by_type("IfcRoot")}
    data["schedule"]["rows"].pop()
    apply(data)
    assert not f.by_type("IfcRelSequence") and f.by_guid(guid).Name=="Muro de prueba"
    task.Name="Edición local"
    assert tracking.Preview(f,data).conflicts
    assert tracking.handle(dict(mode="apply",data=data,token="invalid")).get("error")
    assert task.Name=="Edición local"
    print("PASS",schema,"APU, tasks, resources, products, updates, stale links, undo and local edits")
addon.unregister()
