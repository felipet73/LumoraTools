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
from lumora_blender import bonsai_tracking as tracking, bonsai_colors as colors, bonsai_variance as variance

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

for schema in ["IFC4","IFC4X3"]:
    f=ifcopenshell.file(schema=schema)
    f.createIfcProject(GlobalId=ifcopenshell.guid.new(),Name="Bodega")
    a,b=[f.createIfcWall(GlobalId=ifcopenshell.guid.new(),Name=n) for n in ["Muro A","Muro B"]]
    data=fixture(a)
    gid,other=a.GlobalId,b.GlobalId
    line=data["budgets"][0]["rows"][1]
    line["products"]=[gid,other]
    line["uses"]=[dict(id="MAT",unit="kg",quantity="20")]
    task=data["schedule"]["rows"][0]
    task["uses"]=[dict(id="MAT",unit="kg",quantity="11")]
    task["shares"]=[dict(budgetId="b",lineId="L",quantity=6,measurementIds=["first"])]
    data["schedule"]["rows"].append(dict(task,id="T2",name="B",products=[other],
        uses=[dict(id="MAT",unit="kg",quantity="9")],shares=[dict(budgetId="b",lineId="L",quantity=4,measurementIds=["second"])]))
    event=dict(id="use",day="2026-01-01",quantity="7",cost="20.31",dispatch="E35",invoice="F6")
    stock=dict(id="sku",code="MAT",unit="kg",name="Cemento",events=[event,dict(event,id="use2",day="2026-02-01")])
    source=dict(budgetId="b",lineId="L",stock=[stock],complete=True,measurements=[
        dict(product=gid,quantity=6,path=["first"]),dict(product=other,quantity=4,path=["second"])])
    wh=data["warehouse"]=dict(project="P",model="ifc",through="2026-01-31",lines=[source],allocations={})
    pending=apply(data)["warehouse"]
    assert pending["count"]==pending["pending"]==1
    assert all(r["actual"] is None for r in pending["rows"] if r["level"]!="line")
    wh["allocations"]={"use":dict(resource="MAT",parts=[
        dict(quantity="4",element=gid,task="T"),dict(quantity="3",element=other,task="T2")])}
    summary=apply(data)["warehouse"]
    assert summary["pending"]==0
    for level in ("line","activity","element"):
        rows=[r for r in summary["rows"] if r["level"]==level]
        assert sum(float(r["actual"]) for r in rows)==7
        assert round(sum(float(r["cost"]) for r in rows),2)==20.31
        assert sum(float(r["budgeted"]) for r in rows)==sum(float(r["planned"]) for r in rows)==20
    f=ifcopenshell.file.from_string(f.to_string())
    logger=ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f,logger)
    assert not logger.statements,logger.statements[:2]
    from ifcopenshell.util.element import get_psets
    pset,=[v for k,v in get_psets(f.by_guid(gid)).items() if k.startswith("Lumora_Bodega")]
    assert (pset["Presupuestado"],pset["Planificado"],pset["Ejecutado"],pset["DesvioPlan"])==(12,11,4,-7)
    assert "F6" in pset["Movimientos"]
    # Only product records participate, even though tasks and lines have
    # copies. Use two Blender objects and the real solid view settings.
    assert pset["CostoPresupuestadoUSD"]==60 and pset["CostoPlanificadoUSD"]==55
    mapping=variance.read(f)[summary["mapId"]]["rows"]
    assert set(mapping)=={gid,other} and len(mapping[gid])==1
    move,=variance.movements(mapping[gid][0])
    assert (move["invoice"],move["activity"])==("F6","Ejecución")
    unchanged=f.to_string()
    objects=[bpy.data.objects.new("Test",bpy.data.meshes.new("Test")) for _ in range(2)]
    for obj in objects:
        bpy.context.collection.objects.link(obj)
        obj.color=(.3,.1,.4,.7)
    bpy.context.view_layer.update()
    code=dict(zip(objects,[gid,other]))
    tool=SimpleNamespace(Ifc=SimpleNamespace(get_entity=lambda obj:f.by_guid(code[obj]) if obj in code else None))
    tracking.scene._bonsai_file=lambda:(tool,f)
    shade=next(a.spaces.active.shading for a in bpy.context.screen.areas if a.type=="VIEW_3D")
    saved=(shade.type,shade.color_type,objects[0].color[:])
    msg=dict(action="show",project=f.by_type("IfcProject")[0].GlobalId,mapId=summary["mapId"],
             element=gid,mode="USE_PLAN",tolerance=0)
    assert colors.handle(dict(msg,project="wrong")).get("error")
    assert colors.handle(msg)=={"count":2}
    assert bpy.context.active_object==objects[0] and objects[0].select_get()
    assert shade.color_type=="OBJECT" and objects[0].color[2]>.98
    settings=bpy.context.window_manager.lumora_variance
    settings.mode="PLAN_BUDGET"
    assert colors._session.counts=={"HIGH":1,"LOW":1}
    assert bpy.ops.lumora.bonsai_variance(action="select",status="HIGH")=={"FINISHED"}
    assert bpy.context.active_object==objects[1]
    settings.tolerance=13
    assert colors._session.counts=={"OK":2}
    settings.query="OTHER"
    assert colors._session.counts=={"OTHER":2}
    settings.query="cemento"
    assert colors._session.counts=={"OK":2}
    assert colors.handle(dict(action="clear"))=={"count":0}
    assert (shade.type,shade.color_type,objects[0].color[:])==saved
    assert f.to_string()==unchanged
    for obj in objects:
        bpy.data.objects.remove(obj,do_unlink=True)
    tracking.scene._bonsai_file=lambda:(SimpleNamespace(Blender=SimpleNamespace()), f)
    print("PASS",schema,"Bodega · selection, direction, thresholds, filter, costs, view and IFC intact")
    wh["allocations"]={}
    n=len(f.by_type("IfcRoot"))
    assert apply(data)["warehouse"]["pending"]==0 and len(f.by_type("IfcRoot"))==n
    # Reading a plan without finance cannot clear a previously confirmed use.
    apply({k:v for k,v in data.items() if k!="warehouse"})
    assert len(f.by_type("IfcRoot"))==n
    wh["through"]=""
    assert apply(data)["warehouse"]["pending"]==1
    stock["events"].append(event)
    assert "repetido" in tracking.handle(dict(mode="preview",data=data))["error"]
    stock["events"].pop()
    wh["allocations"]={"use2":dict(resource="MAT",parts=[dict(task="T2",element=other,quantity="8")])}
    assert "sumar" in tracking.handle(dict(mode="preview",data=data))["error"]
    wh["allocations"]={}
    stock["unit"]="m"
    summary=apply(data)["warehouse"]
    assert summary["pending"]==2 and summary["warnings"]
    print("PASS",schema,"Bodega · cut, ambiguity, manual attribution, typed quantities, proration, persistence and units")
addon.unregister()
