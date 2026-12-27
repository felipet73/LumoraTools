"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_cad.py"""
import sys
from pathlib import Path
import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import cad_plan, scene
from lumora_blender.link import LinkError

bpy.context.scene.unit_settings.scale_length = .1
wall = dict(id="A+B", layer="A-WALL", kind="path", points=[[0, 0, 0], [5, 0, 0]],
            category="IfcWall", width=.15, height=3, offset=0)
door = dict(wall, kind="block", block="PUERTA", dynamic=True, parameters={"Estado": "Abierto"},
            distancesM={"Ancho": .9}, scale=[-1, 1, 1], useDynamic=True,
            points=[[3, 0, 0]], id="C", category="IfcDoor", height=2.1)
pipe = dict(wall, category="IfcPipeSegment", id="D", points=[[0, 1, 1], [2, 1, 2], [2, 1, 3]])
slab = dict(wall, category="IfcSlab", kind="contour", id="E", points=[[0,0,0],[0,2,0],[3,2,0],[3,0,0]])
cable = dict(wall, category="IfcCableSegment", id="F")
counts = lambda: tuple(len(getattr(bpy.data, k)) for k in ("meshes","objects","collections","materials"))
before = counts()
try:
    cad_plan.build({"items":[wall, dict(wall, width=-1)]})
    raise AssertionError("invalid dimension")
except LinkError:
    assert counts() == before
assert cad_plan.build({"items":[wall, door, pipe, slab, cable], "level":"P1"})["count"] == 5
obj = next(o for o in bpy.context.scene.objects if o.get("CAD.Handle") == "C")
assert obj["CAD.parameters.Estado"] == "Abierto" and abs(obj.dimensions.x - 9) < .001
assert obj["ifc_storey"] == "P1" and obj["ifc_class"] == "IfcDoor"
raw = scene.ifc_bytes()
assert all(b"IFC" + x + b"(" in raw for x in [b"PIPESEGMENT",b"CABLESEGMENT",b"WALL",b"SLAB",b"DOOR"])
print("PASS metric CAD mesh generation, dynamic block, rollback, IFC classes")

# Two coincident candidates must never redirect an explicit CAD–BIM host.
from uuid import uuid4
exchange = dict(packageId=str(uuid4()), revision=9, storey="Planta superior",
                sourceHandles=["10", "11"], layer="Muros")
one = wall | exchange | dict(id=str(uuid4()))
two = dict(one, id=str(uuid4()))
frame = dict(door, id=str(uuid4()), hostId=one["id"], centered=True) | exchange
msg = {"items": [one, two, frame], "drawingId": str(uuid4())}
items, _, report = cad_plan._prepare(msg)
assert items[0].get("cuts") and not items[1].get("cuts"), report
assert cad_plan.build(msg)["count"] == 3
opening = next(o for o in bpy.context.scene.objects if o.get("CAD.Handle") == frame["id"])
assert opening["CAD.HostId"] == one["id"] and opening["ifc_storey"] == "Planta superior"
assert opening["CAD.Revision"] == 9 and opening["CAD.SourceHandles"] == "10, 11"
assert not cad_plan._prepare({"items": [two, frame]})[0][0].get("cuts")
print("PASS explicit CAD–BIM hosts, missing host, level and revision")
