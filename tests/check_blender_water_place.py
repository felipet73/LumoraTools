"""Live, confirmed and repeatable placement from a shared water report."""
from pathlib import Path
import sys
import json
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lumora_blender as addon
from lumora_blender import cad_balance_place as placement
from test_cad_hydraulics import SharedSurgeTest

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene = bpy.context.scene
scene.unit_settings.scale_length = .1
data = SharedSurgeTest().scenario()
data["nodes"][1]["motion"] = dict(delay=.02, ramp=0)
data["surge"].update(separation=True, protect=True, combine=True, duration=.8)
axis = dict(pipe=0, host="pipe", points=[[0,0,0], [100,0,0]])
layout = dict(networkId="A"*64, revision=1, axes=[axis])
batch = dict(network=data, format="lumora-water/4", layout=layout)


def rejected(reason):
    try:
        placement.place(dict(batch=batch))
        raise AssertionError("unexpected placement")
    except placement.LinkError as e:
        assert str(e) == reason, e


rejected("WATER_CONFIRM")
batch["confirm"] = True
axis["points"][1][0] = 99
rejected("WATER_INVALID")
assert not scene.objects
axis["points"][1][0] = 100
def preview():
    report = placement.preview(dict(batch=batch))
    batch["outletCheck"] = report["outletCheck"]
    return report["plan"]


assert preview()["status"]=="MISSING"
rejected("WATER_OUTLET")
layout["outlet"] = dict(target=[100,2,.4],approved=False,maxBar=.6,maxSpeed=3,flowLps=.8,
                        clearanceMm=50,roughnessMm=.045,elbowK=.9,gapMm=150)
assert preview()["status"]=="UNCONFIRMED"
rejected("WATER_OUTLET")
layout["outlet"]["approved"] = True
proposal = preview()
assert proposal["feedback"]["high"]>proposal["feedback"]["freeHigh"]
assert proposal["feedback"]["peakLps"]<proposal["feedback"]["freePeakLps"]
print(proposal)
assert proposal["status"]=="SIZED"
bpy.ops.mesh.primitive_cube_add(size=1,location=(1000,20,3))
rejected("WATER_OUTLET")
assert preview()["status"]=="BLOCKED"
bpy.data.objects.remove(bpy.context.object,do_unlink=True)
assert preview()==proposal
rejected("WATER_MISSING")
assert not scene.objects
batch["createMain"] = True
assert placement.place(dict(batch=batch)) == dict(count=2, created=True, connections=12)
assert len(scene.objects) == 13
from lumora_blender import scene as exchange
assert exchange.ifc_bytes().count(b"IFCRELCONNECTSPORTS(") == 12
assert sum(o.get("LM.Guard.Outlet")=="ATMOSPHERE" for o in scene.objects)==1
assert placement.place(dict(batch=batch)) == dict(count=2, created=False, connections=12)
layout["revision"] += 1
rejected("WATER_EXISTS")
assert len(scene.objects) == 13
layout["revision"] -= 1
main = next(o for o in scene.objects if o["LM.Guard.Part"]=="MAIN")
main.location.y += .3
bpy.context.view_layer.update()
rejected("WATER_EXISTS")
# Exercise the normal path with a real mesh already attached to the RVT id.
for obj in list(scene.objects):
    if obj != main:
        bpy.data.objects.remove(obj,do_unlink=True)
for k in list(main.keys()):
    if k.startswith("LM.Guard.") or k == "_lumora_guard_ports":
        del main[k]
main["_lumora_revit_id"] = "pipe"
batch["createMain"] = False
batch["format"] = "lumora-water/5"
data["surge"]["catalog"] = json.loads((Path(__file__).parents[1]/"docs/catalogo-protecciones-ejemplo.json").read_text(encoding="utf8"))
data["surge"]["pairsOnly"] = True
assert preview()["status"]=="SIZED"
rejected("WATER_HOST")
assert len(scene.objects)==1
main.location.y = 0
bpy.context.view_layer.update()
assert preview()["status"]=="SIZED"
# A failed integrity check rolls back host ports and every new mesh.
plumbing = placement.cad_guard_connections
original = plumbing.intact
plumbing.intact = lambda *args: False
try:
    rejected("WATER_SITE")
finally:
    plumbing.intact = original
assert len(scene.objects)==1 and "_lumora_guard_ports" not in main
assert placement.place(dict(batch=batch))["connections"]==12
assert len(json.loads(main["_lumora_guard_ports"]))==2
assert exchange.ifc_bytes().count(b"IFCRELCONNECTSPORTS(")==12
assert {o.get("LM.Guard.sku") for o in scene.objects if o.get("LM.Guard.Part")=="BODY"}=={"R-15-B","V-008"}
# A real manufacturer curve uses the same hydraulic path and survives placement.
for obj in list(scene.objects):
    if obj!=main:
        bpy.data.objects.remove(obj,do_unlink=True)
del main["_lumora_guard_ports"]
data["surge"]["catalog"] = json.loads((Path(__file__).parents[1]/"docs/catalogo-curvas-agua-ejemplo.json").read_text(encoding="utf8"))
batch["format"]="lumora-water/6"
proposal=preview()
assert proposal["status"]=="SIZED" and proposal["feedback"]["curve"]
assert proposal["feedback"]["high"]>proposal["feedback"]["freeHigh"]
assert placement.place(dict(batch=batch))["created"]
valve=next(o for o in scene.objects if o.get("LM.Guard.Curve"))
assert valve["LM.Guard.sku"]=="RVDT150T-PV"
assert json.loads(valve["LM.Guard.Discharge"])["feedback"]==proposal["feedback"]
addon.unregister()
print("Blender combined placement OK")
