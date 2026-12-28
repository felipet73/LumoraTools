"""Real Blender and IfcOpenShell. Only the Bonsai UI registry is substituted."""
import sys
import io
import json
from pathlib import Path
from types import SimpleNamespace
import bpy
import ifcopenshell
from ifcopenshell.util.element import get_pset, get_container

assert bpy.app.background and "--factory-startup" in sys.argv
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import scene, revit_link as link, bonsai_project as bridge, ifc_identity

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
row = dict(id="41", name="Sección", raw="1", display="304,8 mm", spec="length", unit="mm", readOnly=True)
data = dict(quantities={"Volume":1.25,"Area":4.5,"Length":2.11}, elevationM=3, level="Planta alta",
            instance=[row, dict(row,id="42")], type=[dict(row,display="Tipo A")], omitted=0)
piece = dict(id="revit-slab", name="Losa", category="IfcSlab", level="PB", revision="v1", color=[100]*3,
             properties={"Revit.Category":"Pisos","Revit.Family":"Losa propia","Revit.Type":"L-20"},
             vertices=[[0,0,3],[1,0,3],[1,1,3],[0,1,3]], faces=[[0,1,2],[0,2,3]], revitData=data)
link.receive(dict(format=link.FORMAT, units="m", document="demo",
                  elements=[piece, dict(piece,id="revit-two",name="Losa B")]))
objects = bridge.candidates(bpy.context.scene.objects)
assert len(objects)==2
export = ifcopenshell.file.from_string(scene.ifc_bytes().decode())
assert all(get_pset(e, "Qto_Revit")["Volume"]==1.25 for e in export.by_type("IfcSlab"))
api = bridge.ifc_builder._api().api
f = api.project.create_file(version="IFC4")
root = api.root.create_entity(f, ifc_class="IfcProject")
api.unit.assign_unit(f)
model = api.context.add_context(f,context_type="Model")
body = api.context.add_context(f,context_type="Model",context_identifier="Body",target_view="MODEL_VIEW",parent=model)
building = api.root.create_entity(f, ifc_class="IfcBuilding")
api.aggregate.assign_object(f,products=[building],relating_object=root)
# Like Bonsai, keep numeric IDs. IFC wrappers for removed representations
# are invalid after a body swap and must never be compared or dereferenced.
registry, reverse = {}, {}


def register_element(entity, obj):
    registry[obj] = entity.id()
    if isinstance(obj, bpy.types.Object):
        reverse[entity.id()] = obj


def get_entity(obj):
    if obj in registry:
        try:
            return f.by_id(registry[obj])
        except RuntimeError:
            return None


Ifc = SimpleNamespace(get=lambda:f, link=register_element, get_entity=get_entity,
                      get_object=lambda e:reverse.get(e.id()))
tool = SimpleNamespace(Ifc=Ifc, Geometry=SimpleNamespace(record_object_position=lambda o:None))
floors = {}
def make_collection(empty):
    collection = bpy.data.collections.new(empty.name)
    bpy.context.scene.collection.children.link(collection)
    floors[empty] = collection
tool.Blender = SimpleNamespace(get_object_bim_props=lambda empty:SimpleNamespace(collection=floors.get(empty)))
tool.Collector = SimpleNamespace(assign=make_collection)
scene._bonsai_file = lambda:(tool, f)
manual = api.root.create_entity(f,ifc_class="IfcSlab")
Ifc.link(manual,objects[1])
p = api.pset.add_pset(f,product=manual,name="Revit_Instancia")
api.pset.edit_pset(f,pset=p,properties={"Sección":"Local"})
for repeat in range(2):
    job=bridge.Conversion(bpy.context,tool,f,objects)
    for obj in objects:
        job.step(bpy.context)
    print(job.report("OK"))
    assert job.created == 1-repeat and len(f.by_type("IfcSlab"))==2
    assert len(f.by_type("IfcBuildingStorey")) == 1
    a=Ifc.get_entity(objects[0])
    assert a.Representation and get_container(a).Name == "Planta alta"
    assert abs(get_container(a).Elevation-3000)<1e-5
    assert abs(get_pset(a,"Qto_Revit")["Length"]-2110)<1e-6
    assert get_pset(a, "Revit_Tipo")["Sección"] == "Tipo A"
    assert get_pset(manual,"Revit_Instancia")["Sección"]=="Local"
    assert get_pset(manual,"Revit_Instancia")["Sección · 42"]=="304,8 mm"
    assert get_container(manual)==get_container(a)
    original = floors[Ifc.get_object(get_container(manual))]
    assert all(o.name in original.objects for o in objects)
    assert get_pset(manual,"Lumora_Revit")["Familia"]=="Losa propia"
    assert objects[0][ifc_identity.KEY] == a.GlobalId
reopened=ifcopenshell.file.from_string(f.to_string())
assert get_pset(reopened.by_guid(manual.GlobalId),"Qto_Revit")["Area"] == 4.5
# A resend may have a changed mesh. Data-only import must never replace the local mesh.
from lumora_blender import revit_review, revit_ifc_data
old_mesh = objects[1].data
old_guid = manual.GlobalId
old_position = objects[1].location.copy()
objects[1].location.x += .75
new_data = dict(data, level="Segundo piso", elevationM=6,
                instance=data["instance"]+[dict(row,id="555",name="Marca adicional",display="Revisión")])
incoming = dict(piece,id="revit-two",revision="v2",revitData=new_data,
                vertices=[[3,0,3],[4,0,3],[4,1,3],[3,1,3]])
del objects[1][revit_ifc_data.KEY]
revit_review.stage(io.BytesIO((json.dumps(incoming)+"\n").encode()),1,"demo")
try:
    job = bridge.Conversion(bpy.context,tool,f,[objects[1]], True)
    job.step(bpy.context)
    assert job.created==0 and job.existing==1, job.issues
    assert objects[1].data==old_mesh and objects[1].location.x==old_position.x+.75
    assert get_container(manual).Name=="Segundo piso" and manual.GlobalId==old_guid
    assert objects[1].name not in original.objects
    assert objects[1].name in floors[Ifc.get_object(get_container(manual))].objects
    assert any(c.get(link.DOCUMENT)=="demo" for c in objects[1].users_collection)
    assert get_pset(manual,"Revit_Instancia")["Marca adicional"]=="Revisión"
    assert get_pset(manual,"Revit_Instancia")["Sección"]=="Local"
finally:
    revit_review.cancel()
assert len(f.by_type("IfcSlab"))==2

# Drive the actual post-commit queue and registered operator. The headless
# driver has no event loop, so fire the registered timer explicitly.
from unittest.mock import patch
from lumora_blender import bonsai_sync
from ifcopenshell.util.placement import get_local_placement


class Store:
    current_transaction = None

    def begin_transaction(self, op):
        self.current_transaction = op

    def add_transaction_operation(self, op, **callbacks):
        assert self.current_transaction == op

    def end_transaction(self, op):
        assert self.current_transaction == op
        self.current_transaction = None


store = Store()
imports = {"bonsai.tool": tool, "bonsai.bim.ifc": SimpleNamespace(IfcStore=store),
           "bonsai.bim.handler": SimpleNamespace(refresh_ui_data=lambda: None)}


def flush(count=1):
    assert bridge.queued() and bpy.app.timers.is_registered(bridge.start_pending)
    bpy.app.timers.unregister(bridge.start_pending)
    bridge.start_pending()
    assert not bridge.running() and not bridge.queued() and not f.transaction and not store.current_transaction
    assert bridge.REPORT in bpy.context.scene, bpy.context.scene.get(bridge.NOTICE)
    report = json.loads(bpy.context.scene[bridge.REPORT])
    print(report)
    assert report["done"] == report["total"] == count
    return report


def review(*items):
    raw = b"".join((json.dumps(i)+"\n").encode() for i in items)
    revit_review.stage(io.BytesIO(raw),len(items),"auto")
    return revit_review._session


with patch.object(bridge, "import_module", imports.__getitem__):
    assert bpy.context.scene.lm_revit_bonsai
    incoming = dict(piece, id="revit-auto", name="Automático")
    other = dict(piece, id="revit-rejected", name="Descartada")
    session = review(incoming, other)
    assert not bridge.queued()
    session.choose([0], True)
    assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
    assert flush()["created"] == 1
    assert not bpy.data.objects.get("Descartada")
    obj = bpy.data.objects["Automático"]
    product = Ifc.get_entity(obj)
    guid = product.GlobalId
    assert product.is_a("IfcSlab") and get_container(product).Name == data["level"]
    assert get_pset(product,"Revit_Tipo")["Sección"] == "Tipo A"

    # Change a quantity and delete a parameter locally, with unrelated remote changes.
    qto = f.by_id(get_pset(product,"Qto_Revit")["id"])
    api.pset.edit_qto(f,qto=qto,properties={"Area": 8.75})
    props = f.by_id(get_pset(product,"Revit_Instancia")["id"])
    api.pset.edit_pset(f,pset=props,properties={"Sección":None})
    changed = dict(new_data, quantities={"Area":6., "Volume":2., "Length":5.},
                   type=[dict(row, display="Tipo B")])
    second = dict(incoming, revitData=changed, category="IfcBeam", revision="v2",
                  vertices=[[0,0,6],[5,0,6],[5,1,6],[0,1,6]])
    assert link._publish([second], "auto")["updated"] == 1
    report = flush()
    assert report["existing"] == 1 and len(report["issues"]) == 1
    product = Ifc.get_entity(obj)
    assert product.GlobalId == guid and product.is_a("IfcBeam"), report
    assert get_container(product).Name == "Segundo piso"
    assert get_pset(product,"Qto_Revit")["Volume"] == 2.
    assert get_pset(product,"Qto_Revit")["Length"] == 5000.
    assert get_pset(product,"Qto_Revit")["Area"] == 8.75
    assert get_pset(product,"Revit_Tipo")["Sección"] == "Tipo B"
    assert "Sección" not in get_pset(product,"Revit_Instancia")
    assert get_pset(product,"Revit_Instancia")["Marca adicional"] == "Revisión"
    assert Ifc.get_entity(obj.data) == product.Representation.Representations[0]
    assert abs(get_local_placement(product.ObjectPlacement)[2,3] - 6000) < 1e-4
    assert get_pset(product,"Qto_LumoraCantidades")["GrossSurfaceArea"] == 5.
    assert link._publish([second], "auto")["kept"] == 1 and not bridge.queued()

    # Type fields can change even with the same Revit instance version.
    local = api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="Piso local")
    api.spatial.assign_container(f, products=[product], relating_structure=local)
    third = dict(second,revitData=dict(changed,level="Tercero", type=[dict(row,display="Tipo C")],
                                      quantities={"Area":7.,"Length":7.}))
    session = review(third)
    assert session.rows[0].status == "CHANGE", session.rows
    session.choose([0],True)
    assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
    report = flush()
    assert "nivel de Bonsai" in str(report["issues"])
    assert get_container(product) == local and product.GlobalId == guid
    assert get_pset(product,"Revit_Tipo")["Sección"] == "Tipo C"
    measured = get_pset(product,"Qto_Revit")
    assert "Volume" not in measured and measured["Area"] == 8.75 and measured["Length"] == 7000.
    assert len(f.by_type("IfcElement")) == 3
    assert not any(e.Name=="Tercero" for e in f.by_type("IfcBuildingStorey"))
    assert json.loads(obj[bonsai_sync.KEY])["guid"] == guid
    assert review(third).rows[0].status == "SAME"
    revit_review.cancel()
    obj.location.z += 1.
    assert link._publish([dict(third, revision="v3")],"auto")["conflicts"] == 1
    assert not bridge.queued()
    # An older manually linked 0.192 object has a source marker, but no per-field baseline.
    old = objects[0]
    old_id = old[link.IDENTITY]
    del old[bonsai_sync.KEY]
    source = Ifc.get_entity(old)
    before = source.GlobalId
    api.pset.edit_qto(f,qto=f.by_id(get_pset(source,"Qto_Revit")["id"]),properties={"Length":9000.})
    assert link._publish([dict(piece,id=old_id,revision="v2",revitData=changed)],"demo")["updated"] == 1
    assert flush()["existing"] == 1
    assert Ifc.get_entity(old).GlobalId == before
    assert get_pset(source,"Qto_Revit")["Length"] == 9000.
    assert get_pset(source,"Qto_Revit")["Volume"] == 2.
    assert get_pset(source,"Revit_Tipo")["Sección"] == "Tipo B"
    # Recover a missing object mapping only by project, GUID and both source keys.
    del reverse[registry.pop(obj)]
    job = bridge.Conversion(bpy.context, tool, f, [obj])
    job.step(bpy.context)
    assert job.existing == 1 and job.created == 0 and Ifc.get_entity(obj) == product
    assert len(f.by_type("IfcElement")) == 3
    # A bare IFC already owns the key. Losing .blend history cannot create a second occurrence.
    assert "revit-auto" in bonsai_sync.occupied("auto")
    assert "revit-auto" not in bonsai_sync.occupied("demo")
    bpy.context.scene.lm_revit_bonsai = False
    link._publish([other], "auto")
    assert not bridge.queued() and not Ifc.get_entity(bpy.data.objects["Descartada"])
    bpy.context.scene.lm_revit_bonsai = True
    assert link._publish([other],"auto")["kept"] == 1
    assert flush()["created"] == 1
    assert len(f.by_type("IfcElement")) == 4
    # Saving and re-reading the IFC must keep a single occurrence and the local area.
    reloaded = ifcopenshell.file.from_string(f.to_string())
    assert len(reloaded.by_type("IfcElement")) == 4
    assert reloaded.by_guid(guid).is_a("IfcBeam")
    assert get_pset(reloaded.by_guid(guid), "Qto_Revit")["Area"] == 8.75

    # Cross several spatial relationship buckets and replace many bodies in one transaction.
    size = 120
    batch = [dict(piece, id=f"revit-group-{i}", name=f"Losa {i}") for i in range(size)]
    assert link._publish(batch, "multi")["created"] == size
    assert not flush(size)["issues"]
    guids = {o[link.IDENTITY]: Ifc.get_entity(o).GlobalId for o in bridge.candidates(bpy.context.scene.objects)
             if o[link.DOCUMENT] == "multi"}
    bpy.data.objects["Losa 0"].location.x += 1.
    revised = [dict(i, revision="v2", vertices=second["vertices"], revitData=changed) for i in batch]
    result = link._publish(revised, "multi")
    assert result["conflicts"] == 1 and result["updated"] == size-1
    assert not flush(size-1)["issues"]
    assert link._publish(revised, "multi")["kept"] == size-1 and not bridge.queued()
    assert len(f.by_type("IfcElement")) == size+4
    assert len(guids) == len(set(guids.values())) == size
    assert sum(get_container(f.by_guid(g)).Name == "Segundo piso" for g in guids.values()) == size-1
    assert all(Ifc.get_entity(o).GlobalId == guids[o[link.IDENTITY]]
               for o in bridge.candidates(bpy.context.scene.objects) if o[link.DOCUMENT] == "multi")

    # Native return reads live IFC data even when a property is the only change.
    from lumora_blender import bonsai_return, revit_history
    from ifcopenshell.api.root import reassign_class
    editable = dict(row, readOnly=False)
    outgoing = dict(piece, id="revit-return", name="Retorno",
                    revitData=dict(data, ifcClass="IfcBeam", originType=[dict(row,display="Sección original")],
                                   instance=[editable,dict(row,id="99")],
                                   type=[dict(editable, name="Tipo")]))
    assert link._publish([outgoing], "reverse")["created"] == 1
    assert flush()["created"] == 1
    target = bpy.data.objects["Retorno"]
    product = Ifc.get_entity(target)
    assert product.is_a("IfcBeam")
    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)

    def pull():
        bpy.context.view_layer.update()
        packet, = link._export(dict(type=bonsai_return.ACTION, selected=True), "reverse", streaming=True)
        return packet

    def edit(group, key, value):
        props = f.by_id(get_pset(product,group)["id"])
        api.pset.edit_pset(f,pset=props,properties={key:value})

    first = pull()
    assert get_pset(product, "Revit_OrigenTipo")["Sección"] == "Sección original"
    assert not first["edited"] and "bonsai" not in first
    edit("Revit_Instancia", "Sección", "609,6 mm")
    field, = pull()["bonsai"]["fields"]
    assert field["id"] == "41" and field["raw"] == "1"
    edit("Revit_Tipo", "Tipo", "914,4 mm")
    edit("Lumora_Propiedades", "Inspección", "Lista")
    api.spatial.assign_container(f, products=[product], relating_structure=local)
    product = reassign_class(f, product=product, ifc_class="IfcMember")
    Ifc.link(product, target)
    target.location.x += .5
    result = pull()
    delta = result["bonsai"]
    assert delta["targetClass"] == delta["category"] == "IfcMember" and delta["level"] == "Piso local"
    legacy, = link._export(dict(type=bonsai_return.LEGACY, selected=True), "reverse", streaming=True)
    assert "targetClass" not in legacy["bonsai"]
    delta["nativeId"] = "replacement-01"
    assert delta["move"] == [.5,0.,0.] and "issue" not in delta, delta
    assert [v["scope"] for v in delta["fields"]] == ["instance","type"]
    assert result["customParameters"][0]["value"] == "Lista"
    # A late edit belongs to the next submission, even if the first receipt is delayed.
    edit("Revit_Instancia", "Sección", "1219,2 mm")
    delta["fields"][0]["raw"] = "2"
    delta["fields"][1]["raw"] = "3"

    def commit(packet, revision):
        ack = dict(id=packet["id"], before=packet["revision"], revision=revision,
                   stamp=packet["stamp"], bonsai=packet["bonsai"], bonsaiCustom=packet.get("customParameters"))
        revit_history.control(dict(format=link.FORMAT, batch=dict(document="reverse", scope=packet["scope"],
                                                                 op="commit", rows=[ack])))

    commit(result, "v2")
    later = pull()
    field, = later["bonsai"]["fields"]
    assert later["revision"] == "v2" and field["value"] == "1219,2 mm" and field["raw"] == "2"
    assert not set(later["bonsai"]).intersection({"move","level","category","shape"})
    assert "customParameters" not in later
    commit(later, "v3")
    final = pull()
    assert final["revision"] == "v3" and not final["edited"] and "bonsai" not in final
    target.lm_bonsai_choose = True
    target.lm_bonsai_family = "  Perfil B "
    target.lm_bonsai_type = "250 × 450"
    target.lm_bonsai_source = "LIBRARY"
    target.lm_bonsai_code = "  COL-25 "
    choice = pull()
    hint = choice["bonsai"]
    assert hint["familySource"] == "LIBRARY" and hint["catalogCode"] == "COL-25"
    v16, = link._export(dict(type=bonsai_return.V16, selected=True), "reverse", streaming=True)
    assert "catalogCode" not in v16["bonsai"] and "familySource" not in v16["bonsai"]
    assert hint["targetClass"] == "IfcMember" and hint["preferredFamily"] == "Perfil B"
    assert hint["preferredType"] == "250 × 450" and len(hint["typeRequest"]) == 64
    old, = link._export(dict(type=bonsai_return.V15, selected=True), "reverse", streaming=True)
    assert "bonsai" not in old
    target.lm_bonsai_type = "300 × 450"
    hint.update(assignedFamily="Perfil B", assignedType="B-250", assignedSource="Lumora · COL-25 · v3")
    commit(choice, "v3-type")
    assert pull()["bonsai"]["preferredType"] == "300 × 450"
    state = json.loads(target[bridge.bonsai_sync.KEY])
    assert state["assignedSource"] == "Lumora · COL-25 · v3"
    assert state["assignedType"] == "B-250" and state["assignedFamily"] == "Perfil B"
    target.lm_bonsai_type = "250 × 450"
    assert "bonsai" not in pull()
    target.lm_bonsai_source = "GENERATE"
    assert pull()["bonsai"]["familySource"] == "GENERATE"
    previous, = link._export(dict(type=bonsai_return.V17, selected=True), "reverse", streaming=True)
    assert "0.198" in previous["bonsai"]["issue"] and "design" not in previous["bonsai"]
    target.lm_bonsai_source = "TEMPLATE"
    changed_source = pull()["bonsai"]
    assert changed_source["typeRequest"] != hint["typeRequest"]
    assert changed_source["familySource"] == "TEMPLATE" and "catalogCode" not in changed_source
    target.lm_bonsai_choose = False
    target.lm_bonsai_choose = True
    assert pull()["bonsai"]["typeRequest"] != hint["typeRequest"]
    target.lm_bonsai_choose = False
    target.data.vertices[0].co.x += .1
    changed = pull()["bonsai"]
    assert changed["shape"] and "move" not in changed
    assert changed["familySource"] == "AUTO" and "catalogCode" not in changed
    assert changed["targetClass"] == "IfcMember" and changed["nativeId"] == "replacement-01"
    # An actual modifier stack is evaluated without applying it on the source.
    mod = target.modifiers.new("Ensayo","SOLIDIFY")
    mod.thickness = .2
    solid = pull()
    assert solid["bonsai"]["modified"] and "issue" not in solid["bonsai"]
    assert len(solid["faces"]) > 2 and len(target.data.polygons) == 2
    legacy20, = link._export(dict(type=bonsai_return.V20, selected=True), "reverse", streaming=True)
    assert "sections" not in legacy20["bonsai"]["design"]
    legacy19, = link._export(dict(type=bonsai_return.V19, selected=True), "reverse", streaming=True)
    assert legacy19["bonsai"]["design"]["adaptive"] and "mapped" not in legacy19["bonsai"]["design"]
    legacy18, = link._export(dict(type=bonsai_return.V18, selected=True), "reverse", streaming=True)
    assert "adaptive" not in legacy18["bonsai"].get("design", {})
    commit(solid,"v4")
    assert "bonsai" not in pull()
    mod.thickness = .4
    assert pull()["bonsai"]["evaluated"] != solid["bonsai"]["evaluated"]
    target.modifiers.remove(mod)
    assert pull()["bonsai"]["modified"] is False
    # Explicit IFC edges must resolve in the same document.
    peer = Ifc.get_entity(objects[0])
    edge = f.create_entity("IfcRelConnectsElements", GlobalId=ifcopenshell.guid.new(),
                           RelatingElement=product, RelatedElement=peer)
    blocked = pull()["bonsai"]
    assert "sin vínculo" in blocked["issue"]
    same_project = {}
    bonsai_return._dependencies(product,"demo",same_project,[])
    assert same_project["peerKeys"] == [objects[0][link.IDENTITY]]
    f.remove(edge)
    edit("Revit_Instancia","Sección · 99","25 mm")
    assert "solo lectura" in pull()["bonsai"]["issue"]
    assert len(f.by_type("IfcElement")) == size+5

addon.unregister()
print("PASS · IFC4 · automático, revisión parcial, sin duplicados y conflictos locales")
