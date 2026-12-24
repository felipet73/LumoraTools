"""Run in a graphical Blender with --factory-startup --python-exit-code 1."""
from pathlib import Path
import sys
from uuid import uuid4

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim_ai, scene_preview
from lumora_blender.lumora_scene import handle
from lumora_blender.link import LinkError


def send(op, **extra):
    return handle(dict(operation=op, confirmed=True, document=handle({"operation":"status"})["document"], **extra))


def redraw():
    bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)


def check():
    cube = bpy.data.objects["Cube"]
    cube.modifiers.new("Editable", "BEVEL")
    bpy.ops.mesh.primitive_cube_add(location=(-5,0,0))
    old = bpy.context.object
    bpy.ops.mesh.primitive_cube_add(location=(0,0,6))
    green = bpy.data.materials.new("Local")
    green.diffuse_color = (0,1,0,1)
    cube.data.materials.clear()
    cube.data.materials.append(green)
    base = send("publish")
    rev = dict(name="Stand", sceneId=str(uuid4()), version=1)
    send("mark", revision=rev)
    old.hide_viewport = True
    cube.location.z = 2
    local_mesh = cube.data
    cube.data = cube.data.copy()
    for vertex in cube.data.vertices:
        vertex.co.x *= 2
    red = bpy.data.materials.new("Recibido")
    red.diffuse_color = (1,0,0,1)
    cube.data.materials[0] = red
    bpy.ops.mesh.primitive_cube_add(location=(5,0,0))
    added = bpy.context.object
    target = send("publish")
    bpy.data.objects.remove(added, do_unlink=True)
    old.hide_viewport = False
    cube.data = local_mesh
    cube.location.z = -1
    old.location.z = -.2
    bpy.context.view_layer.update()
    prior = set(bpy.data.objects)
    _, area, region = bim_ai._viewport()
    space = area.spaces.active
    rv = space.region_3d
    def state():
        return (space.show_object_viewport_mesh, space.overlay.show_overlays,
                rv.view_location[:], rv.view_distance, rv.view_rotation[:])
    original = state()
    incoming = dict(revision={**rev, "version":2}, **target)
    p = send("compare", preview=True, resolveConflicts=True, ticket=send("baseline",revision=rev,**base)["ticket"], **incoming)
    assert p["combined"] and p["preview"] and set(bpy.data.objects) == prior
    ids = {row["kind"]: i for i, row in enumerate(p["rows"])}
    assert set(ids) == {"added","missing","modified"}
    def view(**args):
        return send("preview",ticket=p["ticket"],**args)
    assert p["resolution"] == {"version": 0, "choices": {}}
    first = view(show=True, side="overlay", resolutionVersion=0)
    redraw()
    preview = scene_preview.active()
    assert preview.last_view and view(since=first["version"],resolutionVersion=0) == {"unchanged":True}
    def pick(x, z=0, extend=False):
        pt = location_3d_to_region_2d(region, rv, Vector((x,0,z)))
        preview.clicks.append((pt.x/region.width, pt.y/region.height, extend))
        redraw()
        return view()["selected"]
    cid, oid = (obj["lumoraSceneId"] for obj in (cube, old))
    added_id = p["rows"][ids["added"]]["id"]
    # Sample the actual depth/ID and shading buffers, not just the web plan.
    def sample(x, z):
        pt = location_3d_to_region_2d(region, rv, Vector((x,0,z)))
        w,h = preview.size
        u,v = int(pt.x/region.width*w), int(pt.y/region.height*h)
        target = preview.targets[0]
        readings = []
        def read():
            if bpy.context.space_data != space:
                return
            with target.buffer.bind():
                pixel = target.buffer.read_color(u,v,1,1,4,0,'UBYTE')
                pixel.dimensions = 4
                rgb = tuple(pixel)
            readings.append((target.pick(u,v),rgb))
        callback = bpy.types.SpaceView3D.draw_handler_add(read, (), "WINDOW", "POST_PIXEL")
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        finally:
            bpy.types.SpaceView3D.draw_handler_remove(callback, "WINDOW")
        return readings[-1]
    view(side="result",checked={},context=True,action="frame")
    redraw()
    initial = preview.layers[0][0][0]
    assert sample(0,6)[0] == -1 and sample(0,6)[1][3] > 0
    assert sample(0,-1)[0] == ids["modified"] and sample(0,-1)[1][1] > sample(0,-1)[1][0]
    assert sample(5,0)[0] == -1
    view(checked={cid:["material"],added_id:["add"]},context=False)
    redraw()
    assert sample(0,6)[1][3] == 0
    assert sample(0,-1)[1][0] > sample(0,-1)[1][1]
    assert sample(5,0)[0] == ids["added"]
    view(checked={cid:["geometry"]})
    redraw()
    assert sample(0,-1)[1][1] > sample(0,-1)[1][0]
    assert preview.exchange.extent([ids["modified"]],"result")[1][0] > 1.9
    assert pick(0,-1) == [ids["modified"]]
    assert preview.layers[0][0][0] is initial
    assert cube.data == local_mesh and cube.data.materials[0] == green and not old.hide_viewport
    view(side="overlay",checked={},action="frame")
    redraw()
    assert pick(-5) == [ids["missing"]]
    assert pick(5,extend=True) == sorted([ids["missing"],ids["added"]])
    assert pick(0,2,extend=True) == [0,1,2]
    def decide(field, side, version):
        return bpy.ops.lumora.resolve_scene(ticket=p["ticket"], selection=preview.selection.version,
                                            version=version, field=field, side=side)
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.lumora.scene_choices.poll()
    assert "FINISHED" in decide("all","local",0)
    choices = {cid: {"transform":"local"}, oid: {"hide":"local"}}
    assert view()["resolution"] == {"version":1, "choices":choices}
    assert "CANCELLED" in decide("all","incoming",0)
    assert view(decision=dict(version=0,field="all",ids=[oid],side="incoming"))["stale"]
    view(side="result")
    redraw()
    assert sample(0,-1)[0] == ids["modified"]
    camera = state()
    assert "FINISHED" in decide("transform","incoming",1)
    redraw()
    assert state() == camera
    assert sample(0,2)[0] == ids["modified"] and sample(0,-1)[0] == -1
    assert cube.location.z == -1 and cube.data == local_mesh
    assert view()["resolution"]["choices"][oid] == {"hide":"local"}
    assert view(decision=dict(version=2,field="transform",ids=[cid],side="pending"))["resolution"]["choices"] == {oid:{"hide":"local"}}
    redraw()
    assert sample(0,-1)[0] == ids["modified"] and sample(0,2)[0] == -1
    assert view(decision=dict(version=3,field="all",ids=[cid,oid],side="incoming",
                              pendingOnly=True))["resolution"]["version"] == 4
    assert view()["resolution"]["choices"] == {oid:{"hide":"local"},cid:{"transform":"incoming"}}
    assert not old.hide_viewport and cube.location.z == -1
    view(checked={added_id:["add"]})
    redraw()
    print("PASS live result: per-field mesh, material, transform, pending, addition, context, stable camera and GPU IDs")
    assert view(side="before")["selected"] == sorted([ids["modified"],ids["missing"]])
    view(side="overlay")
    assert pick(0,2) == [ids["modified"]]
    view(visible=[ids["added"]])
    redraw()
    assert not pick(-5)
    view(visible=None, side="before")
    redraw()
    assert not pick(5)
    view(side="after")
    redraw()
    assert not pick(-5)
    assert view(selected=[ids["modified"]],action="focus")["active"] == ids["modified"]
    redraw()
    send("preview",ticket="stale",hide=True)
    assert scene_preview.active() == preview
    closed = view(hide=True, resolutionVersion=2)
    assert closed["closed"] and closed["resolution"]["version"] == 4
    assert state() == original
    assert set(bpy.data.objects) == prior and cube.location.z == -1 and not old.hide_viewport
    view(show=True)
    redraw()
    try:
        send("preview",ticket="invalid",selected=[0])
        raise AssertionError()
    except LinkError:
        pass
    assert scene_preview.active()
    for version, edits in [(3,{cid:["transform"]}), (4,{cid:["transform"],oid:["hide"]}), (4,{})]:
        try:
            send("apply",ticket=p["ticket"],resolutionVersion=version,choices=edits,**incoming)
            raise AssertionError("Applied stale or unconfirmed choices")
        except LinkError:
            assert scene_preview.active() and not old.hide_viewport and cube.location.z == -1
    send("apply",ticket=p["ticket"],resolutionVersion=4,choices={cid:["transform"]},**incoming)
    assert not scene_preview.active() and state()==original
    assert cube.location.z==2 and cube.modifiers["Editable"] and not old.hide_viewport
    assert set(bpy.data.objects)==prior
    print("PASS conflict decisions, stale guards, exchange preview, GPU picking, multiple selection, filter, focus, disposal and selective apply")


if __name__ == "__main__":
    assert not bpy.app.background and not bpy.data.filepath and "--factory-startup" in sys.argv
    addon.register()
    check()
    addon.unregister()
    bpy.ops.wm.quit_blender()
