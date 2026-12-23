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
    base = send("publish")
    rev = dict(name="Stand", sceneId=str(uuid4()), version=1)
    send("mark", revision=rev)
    old.hide_viewport = True
    cube.location.z = 2
    bpy.ops.mesh.primitive_cube_add(location=(5,0,0))
    added = bpy.context.object
    target = send("publish")
    bpy.data.objects.remove(added, do_unlink=True)
    old.hide_viewport = False
    cube.location.z = 0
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
    p = send("compare", preview=True, ticket=send("baseline",revision=rev,**base)["ticket"], **incoming)
    assert p["preview"] and set(bpy.data.objects) == prior
    ids = {row["kind"]: i for i, row in enumerate(p["rows"])}
    assert set(ids) == {"added","missing","modified"}
    def view(**args):
        return send("preview",ticket=p["ticket"],**args)
    first = view(show=True, side="overlay")
    redraw()
    preview = scene_preview.active()
    assert preview.last_view and view(since=first["version"]) == {"unchanged":True}
    def pick(x, z=0, extend=False):
        pt = location_3d_to_region_2d(region, rv, Vector((x,0,z)))
        preview.clicks.append((pt.x/region.width, pt.y/region.height, extend))
        redraw()
        return view()["selected"]
    assert pick(-5) == [ids["missing"]]
    assert pick(5,extend=True) == sorted([ids["missing"],ids["added"]])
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
    assert view(hide=True)["closed"]
    assert state() == original
    assert set(bpy.data.objects) == prior and cube.location.z == 0 and not old.hide_viewport
    view(show=True)
    redraw()
    try:
        send("preview",ticket="invalid",selected=[0])
        raise AssertionError()
    except LinkError:
        pass
    assert scene_preview.active()
    send("apply",ticket=p["ticket"],choices={cube["lumoraSceneId"]:["transform"]},**incoming)
    assert not scene_preview.active() and state()==original
    assert cube.location.z==2 and cube.modifiers["Editable"] and not old.hide_viewport
    assert set(bpy.data.objects)==prior
    print("PASS exchange preview, GPU picking, multiple selection, filter, focus, disposal and selective apply")


if __name__ == "__main__":
    assert not bpy.app.background and not bpy.data.filepath and "--factory-startup" in sys.argv
    addon.register()
    check()
    addon.unregister()
    bpy.ops.wm.quit_blender()
