"""Real IFC graph, transaction, rollback and repeated room edits in Blender."""
import sys,unittest
from types import SimpleNamespace as Box
from pathlib import Path
import bpy
assert bpy.app.background and "--factory-startup" in sys.argv
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"blender"),str(Path(__file__).resolve().parent)]
import test_rooms
import lumora_blender as addon
from lumora_blender import bonsai_rooms as rooms,scene
assert unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromModule(test_rooms)).wasSuccessful()
addon.register()
store=Box(current_transaction=None,begin_transaction=lambda op:None,end_transaction=lambda op:None,
    add_transaction_operation=lambda op,**cb:store.__dict__.update(cb))
rooms.import_module=lambda name:Box(IfcStore=store,refresh_ui_data=lambda:None)
f=test_rooms.project("IFC4")
scene._bonsai_file=lambda:(Box(Blender=Box()),f)
packet=test_rooms.example()
preview=rooms.send(dict(package=packet))
assert preview["count"]==preview["new"]==2 and not f.by_type("IfcSpace")
assert "error" in rooms.handle(dict(package=packet,confirm="replayed"))
assert rooms.send(dict(package=packet,confirm=preview["token"]))["applied"]
assert rooms.send(dict(package=packet))["count"]==0
store.rollback(None)
assert not f.by_type("IfcSpace")
store.commit(None)
assert len(rooms.send(dict(action="read"))["rooms"])==2
import ifcopenshell, ifcopenshell.validate
import ifcopenshell.api.root as root
import ifcopenshell.api.pset as pset
from lumora_blender import room_ifc
for schema in ("IFC4","IFC4X3"):
    f=test_rooms.project(schema)
    packet=test_rooms.example()
    packet["rooms"][1].update(size=[3,4,2.8],unit="B")
    def commit(p):
        check=rooms.send(dict(package=p))
        assert rooms.send(dict(package=p,confirm=check["token"]))["applied"]
    commit(packet)
    a,b=f.by_type("IfcSpace")
    door=root.create_entity(f,ifc_class="IfcDoor")
    door.OverallWidth,door.OverallHeight=1000.,2000.
    wall=root.create_entity(f,ifc_class="IfcWall")
    slab=root.create_entity(f,ifc_class="IfcSlab")
    pipe=root.create_entity(f,ifc_class="IfcPipeSegment")
    for obj in (wall,slab,pipe):
        props=pset.add_pset(f,product=obj,name="Lumora_Costos")
        pset.edit_pset(f,pset=props,properties={"CostoTotalUSD":100.01})
    for space in [a,b]:
        for obj in [door,door,slab,wall,wall]:
            f.createIfcRelSpaceBoundary(ifcopenshell.guid.new(),None,None,None,space,obj,None,"PHYSICAL","INTERNAL")
        f.createIfcRelReferencedInSpatialStructure(ifcopenshell.guid.new(),None,None,None,[pipe],space)
    report=rooms.send(dict(action="measure"))
    result=report["takeoff"]
    assert len(result["shared"])==3 and len(result["allocations"])==6
    assert round(sum(r["cost"] for r in result["allocations"]),2)==300.03
    first=result["finishes"][0]
    assert (first["floor"],first["ceiling"],first["walls"],first["base"])==(20,20,48.4,17),first
    net=pset.add_qto(f,product=a,name="Qto_SpaceBaseQuantities")
    pset.edit_qto(f,qto=net,properties={"NetWallArea":46.7})
    report=rooms.send(dict(action="measure"))
    assert report["takeoff"]["finishes"][0]["walls"]==46.7
    commit(report)
    net_id=net.id()
    f=ifcopenshell.file.from_string(f.to_string())
    log=ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f,log)
    assert not log.statements,log.statements[:1]
    assert room_ifc.saved(f)==report["takeoff"]
    assert rooms.send(dict(action="measure"))==report
    assert not rooms.send(dict(package=report)).get("measured")
    report["rooms"][1]["unit"]="A"
    commit(report)
    assert len(room_ifc.saved(f)["allocations"])==3
    # Persist one edited measure, without freezing the other measurements.
    report["takeoff"]["finishes"][0].update(base=16.2,overrides=["base"])
    commit(report)
    pset.edit_qto(f,qto=f.by_id(net_id),properties={"NetWallArea":45.8})
    updated=rooms.send(dict(action="measure"))["takeoff"]["finishes"][0]
    assert (updated["base"],updated["walls"])==(16.2,45.8)
    report["takeoff"]["finishes"][0].pop("overrides")
    commit(report)
    assert rooms.send(dict(action="measure"))["takeoff"]["finishes"][0]["base"]==17
    print("PASS",schema,"net areas, door once per face, shared assets and idempotent reassignment")

addon.unregister()
print("PASS IfcSpace · IfcZone · preview and undo")
