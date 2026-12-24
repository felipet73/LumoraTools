"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_cad_fabrication.py"""

import json
import math
from pathlib import Path
import sys
import tempfile

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_live, cad_plan, cad_ports, cad_live_geometry as geometry, scene

addon.register()
scale = bpy.context.scene.unit_settings.scale_length = 0.1
pipe = dict(
    id="A",
    layer="Agua",
    category="IfcPipeSegment",
    kind="path",
    points=[[0, 0, 0], [3, 0, 0]],
    width=0.08,
    height=0.08,
    offset=1.0,
)
turn = dict(pipe, points=[[0, 0, 0], [3, 0, 0], [3, 3, 0], [4, 4, 0]])
duct = dict(
    turn,
    category="IfcDuctSegment",
    width=0.3,
    height=0.18,
    points=[[0, 0, 0], [2, 0, 0], [2, 0, 2], [4, 0, 2]],
)


def build(*items):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    r = cad_plan.build(dict(items=list(items)))
    bpy.ops.object.select_all(action="SELECT")
    active("A")
    return r


def active(handle):
    obj = next(o for o in bpy.context.scene.objects if o["CAD.Handle"] == handle)
    bpy.context.view_layer.objects.active = obj
    return obj


def verify(count):
    pairs = {}
    for obj in bpy.context.scene.objects:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        assert all(e.is_manifold and e.is_contiguous for e in bm.edges)
        assert bm.calc_volume(signed=True) > 0
        bm.free()
        for key, position in cad_ports.world_ports(obj, obj.matrix_world, scale):
            pairs.setdefault(key, []).append(position)
    assert len(pairs) == count, pairs
    for a, b in pairs.values():
        assert math.dist(a, b) < 0.00001, (a, b)


plan = build(turn)
main = active("A")
mat = main.active_material
assert bpy.ops.lumora.cad_water(mode="PRESSURE", bore=55) == {"FINISHED"}
assert bpy.ops.lumora.cad_boundary(start="ROOT", start_value=3, end="FLOW", end_value=1) == {"FINISHED"}
assert main["CAD.Hydraulic.Status"] != "OK"
assert bpy.ops.lumora.cad_fabricate(kind="BEND", series="1.5", reference=80, k=0.45) == {"FINISHED"}
elbows = list(bpy.context.selected_objects)
assert len(elbows) == 2 and len(bpy.context.scene.objects) == 5
assert {o["CAD.MEP.Angle"] for o in elbows} == {45, 90}
for obj in elbows:
    assert obj["ifc_class"] == "IfcPipeFitting" and obj.active_material == mat
    assert abs(obj["CAD.MEP.RadiusMm"] - 120) < 0.001
    assert abs(obj["CAD.MEP.ArcLengthM"] - 0.12 * math.radians(obj["CAD.MEP.Angle"])) < 1e-5
assert all(obj["CAD.Hydraulic.Status"] == "OK" for obj in bpy.context.scene.objects)
verify(4)
elbows[0].location.z += 2
r = cad_live.refresh(plan)
assert r["parts"] == 2 and r["connections"] == 4 and not r["hydraulics"]["warnings"], r
verify(4)
for obj in bpy.context.scene.objects:
    assert abs(obj["CAD.Hydraulic.FlowLps"] - 1) < 1e-5
    assert obj["CAD.Hydraulic.LossM"] > 0
source = scene.ifc_bytes()
assert source.count(b"IFCPIPEFITTING(") == 2 and source.count(b"IFCRELCONNECTSPORTS(") == 4
assert b"CAD.Hydraulic.MinBar" in source and b"CAD.MEP.RadiusMm" in source
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "parts.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert cad_live.refresh(plan)["hydraulics"]["warnings"] == 0
    verify(4)
plan = build(dict(turn, width=0.1143))
assert bpy.ops.lumora.cad_fabricate(kind="BEND", series="LR", dn="80") == {"CANCELLED"}
assert bpy.ops.lumora.cad_fabricate(kind="BEND", series="LR", dn="100") == {"FINISHED"}
verify(4)
assert all(o["CAD.MEP.RadiusMm"] == 152 for o in bpy.context.selected_objects)
# Opposite cut faces may be closer than the original drawing tolerance.
plan = build(dict(pipe, width=0.015, points=[[0, 0, 0], [1, 0, 0], [2, 1, 0]]))
assert bpy.ops.lumora.cad_fabricate(kind="BEND", series="1.5") == {"FINISHED"}
verify(2)

plan = build(duct)
assert bpy.ops.lumora.cad_fabricate(kind="BEND", series="CUSTOM", radius=500) == {"FINISHED"}
verify(4)
assert scene.ifc_bytes().count(b"IFCDUCTFITTING(") == 2
assert len(bpy.context.selected_objects) == 2
for obj in bpy.context.selected_objects:
    assert obj["CAD.MEP.RadiusMm"] == 500

# No partial cuts if one selected run is too short or was edited by hand.
plan = build(turn, dict(pipe, id="B", points=[[10, 0, 0], [11, 0, 0], [11, 0.05, 0]]))
signatures = [geometry.signature(obj.data) for obj in bpy.context.scene.objects]
assert bpy.ops.lumora.cad_fabricate(kind="BEND") == {"CANCELLED"}
assert signatures == [geometry.signature(obj.data) for obj in bpy.context.scene.objects]
for kind in ("VALVE", "SLEEVE", "TEE", "REDUCER"):
    items = [pipe]
    if kind == "TEE":
        items.append(dict(pipe, id="B", points=[[1, 0, 0], [1, 2, 0]]))
    if kind == "REDUCER":
        items.append(dict(pipe, id="B", width=0.05, points=[[3, 0, 0], [5, 0, 0]]))
    plan = build(*items)
    bpy.ops.lumora.cad_water(mode="PRESSURE", bore=40)
    bpy.ops.lumora.cad_boundary(
        start="ROOT", start_value=3, end="NONE" if kind == "REDUCER" else "FLOW", end_value=1
    )
    if len(items) > 1:
        active("B")
        bpy.ops.lumora.cad_boundary(end="FLOW", end_value=0.5)
    assert bpy.ops.lumora.cad_fabricate(kind=kind, length=250) == {"FINISHED"}
    (fitting,) = bpy.context.selected_objects
    assert fitting["CAD.MEP.Part"] == kind and fitting["CAD.MEP.OpenEnds"] == 0
    assert fitting["ifc_class"] == ("IfcValve" if kind == "VALVE" else "IfcPipeFitting")
    verify(3 if kind == "TEE" else 2)
    assert not cad_live.refresh(plan)["hydraulics"]["warnings"]
    if kind == "TEE":
        assert fitting["CAD.Hydraulic.FlowLps"] == 1.5
    fitting.location.z += 1.0
    cad_live.refresh(plan)
    verify(3 if kind == "TEE" else 2)

plan = build(dict(pipe, points=[[0, 0, 1], [8, 0, 0.84]]))
obj = active("A")
bpy.ops.lumora.cad_water(mode="GRAVITY", bore=75, min_grade=1)
bpy.ops.lumora.cad_boundary(start="FLOW", start_value=1.2, end="ROOT")
assert obj["CAD.Hydraulic.Status"] == "OK"
assert abs(obj["CAD.Hydraulic.SlopePct"] - 2) < 0.001
assert obj["CAD.Hydraulic.CapacityLps"] > 1.2
bpy.ops.lumora.cad_boundary(start="FLOW", start_value=40, end="ROOT")
assert "capacidad" in obj["CAD.Hydraulic.Status"]
assert "CAD.Hydraulic.FillPct" not in obj
bpy.ops.lumora.cad_water(mode="OFF")
assert "CAD.Hydraulic.CapacityLps" not in obj
addon.unregister()
print("PASS separate fittings, tee, reducer, valve, pressure, gravity, save, reload, IFC ports")
