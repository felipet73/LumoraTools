"""Run in windowed Blender with --factory-startup --python tests/check_blender_cad_events.py."""
import json
from pathlib import Path
import sys
import traceback

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_live_geometry, cad_live

addon.register()
wall = dict(id="A", layer="P", category="IfcWall", kind="path", points=[[0,0,0],[7,0,0]],
            width=.2, height=3, offset=0)
door = dict(wall, id="C", category="IfcDoor", kind="block", points=[[1,0,0]],
            centered=True, width=.8, height=2.1)
pipe = dict(wall, id="1", category="IfcPipeSegment", points=[[0,2,0],[2,2,0]])
other = dict(pipe, id="2", points=[[2,2,0],[4,2,0]])
duct = dict(pipe, id="3", category="IfcDuctSegment", offset=2.6)
elbow = dict(duct, id="4", category="IfcDuctFitting", kind="block", points=[[2,2,0]])
outlet = dict(duct, id="5", points=[[2,2,0],[2,5,0]])


def end(uid, index):
    obj = part(uid)
    points = cad_live_geometry.run(obj, json.loads(obj[cad_live.SOURCE]), 1.)["points"]
    return Vector(points[index])


def part(uid):
    return next(o for o in bpy.context.scene.objects if o.get("CAD.Handle") == uid)


def solid(x):
    return part("A").ray_cast(Vector((x,-1,1)), Vector((0,1,0)))[0]


def steps():
    bpy.ops.object.select_all(action='DESELECT')
    addon.cad_plan.build(dict(items=[wall,door,pipe,other,duct,elbow,outlet]))
    part("C").select_set(True)
    bpy.context.view_layer.objects.active = part("C")
    bpy.ops.ed.undo_push(message="Seleccionar puerta")
    yield
    assert not solid(1) and solid(3)
    bpy.ops.transform.translate('EXEC_DEFAULT', True, value=(2,0,0))
    yield
    assert solid(1) and not solid(3)
    bpy.ops.ed.undo()
    yield
    assert not solid(1) and solid(3)
    bpy.ops.ed.redo()
    yield
    assert solid(1) and not solid(3)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.transform.translate(value=(1,0,0))
    yield
    bpy.ops.object.mode_set(mode='OBJECT')
    yield
    assert solid(3) and not solid(4)
    part("2").location.z += 1
    yield
    assert not part("1")["CAD.MEP.Neighbors"]
    part("2").location.z -= 1
    yield
    assert part("1")["CAD.MEP.Neighbors"] == "2"
    bpy.data.objects.remove(part("C"), do_unlink=True)
    yield
    assert solid(4)
    bpy.ops.object.select_all(action="DESELECT")
    part("4").select_set(True)
    bpy.context.view_layer.objects.active = part("4")
    bpy.ops.ed.undo_push(message="Seleccionar codo")
    yield
    before = end("3",1)
    delta = Vector((.4,.6,.2))
    bpy.ops.transform.translate('EXEC_DEFAULT', True, value=delta)
    yield
    assert (end("3",1)-before-delta).length < .00001
    assert (end("5",0)-part("4").location).length < .00001
    bpy.ops.ed.undo()
    yield
    assert (end("3",1)-before).length < .00001
    bpy.ops.ed.redo()
    yield
    assert (end("3",1)-before-delta).length < .00001
    assert part("4")["CAD.MEP.Neighbors"] == "3, 5"
    print("PASS automatic fitting move + undo and redo")
    # A beam is not part of the linked topology. Moving it must still
    # invalidate active routing, including undo and redo in the actual UI.
    beam = dict(wall, id="B", category="IfcBeam", points=[[1,5,0],[1,6,0]],height=.5,offset=-.2)
    addon.cad_plan.build(dict(items=[beam]))
    bpy.ops.object.select_all(action='DESELECT')
    part("1").select_set(True)
    bpy.context.view_layer.objects.active = part("1")
    bpy.ops.lumora.cad_route(mode="90",gap=10)
    yield
    assert not part("1").get("CAD.MEP.Bends")
    bpy.ops.object.select_all(action='DESELECT')
    part("B").select_set(True)
    bpy.context.view_layer.objects.active = part("B")
    bpy.ops.ed.undo_push(message="Seleccionar viga")
    yield
    bpy.ops.transform.translate('EXEC_DEFAULT', True, value=(0,-3.5,0))
    yield
    assert part("1").get("CAD.MEP.Bends") == "90, 90, 90, 90",part("1").get("CAD.MEP.Bends")
    bpy.ops.ed.undo()
    yield
    assert not part("1").get("CAD.MEP.Bends")
    bpy.ops.ed.redo()
    yield
    assert part("1").get("CAD.MEP.Bends") == "90, 90, 90, 90"
    print("PASS beam movement, automatic routing, undo and redo")
    bpy.ops.object.select_all(action="DESELECT")
    part("1").select_set(True)
    bpy.context.view_layer.objects.active = part("1")
    bpy.ops.ed.undo_push(message="Seleccionar tubería")
    yield
    assert bpy.ops.lumora.cad_fabricate("EXEC_DEFAULT",True,kind="BEND",series="CUSTOM",radius=120)=={"FINISHED"}
    yield
    def bends():
        return [o for o in bpy.context.scene.objects if o.get("CAD.MEP.Part")=="BEND"]
    assert len(bends())==4
    bpy.ops.ed.undo()
    yield
    assert len(bends())==0 and part("1").get("CAD.MEP.Bends")=="90, 90, 90, 90"
    bpy.ops.ed.redo()
    yield
    assert len(bends())==4 and all(o.get("CAD.MEP.OpenEnds")==0 for o in bends())
    print("PASS fabrication + undo/redo and connected fittings")
    print("PASS automatic Blender event loop, transform, undo/redo, edit mode, pipe disconnect/reconnect, deletion")


steps_iter = steps()


def run():
    try:
        next(steps_iter)
        return .7
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    addon.unregister()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(run, first_interval=.8)
