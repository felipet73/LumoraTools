"""GPU smoke test. Run blender --factory-startup --python-exit-code 1 --python tests/check_blender_preview_viewport.py"""
from pathlib import Path
import json
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import bim_ai
from lumora_blender.bim_preview_mesh import MeshWriter
from lumora_blender.bim_preview_3d import InteractivePreview
from lumora_blender.bim_preview_area import Gesture, _inside
from lumora_blender.bim_preview_groups import SelectionGroups
from lumora_blender.bim_preview_selection import PreviewSelection
from lumora_blender.link import LinkError


def check(folder):
    cube = bpy.data.objects["Cube"]
    MeshWriter(folder, "before").save([cube], [0])
    cube.location.x = 2
    MeshWriter(folder, "after").save([cube], [65538])
    cube.location.x = 0
    space = bim_ai._viewport()[1].spaces.active
    rv = space.region_3d

    def state():
        return (rv.view_rotation[:], rv.view_location[:], rv.view_distance, rv.view_perspective,
                space.overlay.show_overlays, space.show_object_viewport_mesh, space.lens,
                space.clip_start, space.clip_end, space.shading.type, space.show_gizmo)

    original = state()
    objects = set(bpy.data.objects)
    (folder / "result.json").write_text(json.dumps({"details":[
        {"id":0, "status":"modified", "changes":["geometry", "materials"]},
        {"id":65538, "status":"recovered", "changes":[]},
    ]}))
    preview = InteractivePreview(folder)
    try:
        preview.show("overlay", .25)
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        assert preview.last_view and len(preview.targets) == 2
        assert not space.show_object_viewport_mesh
        frame = state()
        # Pick through the actual framebuffer, including the zero row and
        # an ID spanning all three encoded bytes.
        from bpy_extras.view3d_utils import location_3d_to_region_2d
        from mathutils import Vector
        region = bim_ai._viewport()[2]

        def click(x, extend=False):
            point = location_3d_to_region_2d(region, rv, Vector((x, 0, 0)))
            preview.clicks.append((point.x / region.width, point.y / region.height, extend))
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            return preview.inspect({})["row"]

        def area(shape, mode, points):
            drag = Gesture(shape, mode, (region.width, region.height), points[0])
            for point in points[1:]:
                drag.move(point)
            preview.drag = drag
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            preview.drag = None
            preview.clicks.append(drag)
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            return preview.inspect({})["rows"]

        all_box = [(region.width, region.height), (-10, -10)]
        loop = [(0, 0), (region.width, 0), (region.width, region.height), (0, region.height)]
        assert area("box", "replace", all_box) == [0, 65538]
        preview.show("overlay", 1.)
        assert area("lasso", "subtract", loop) == [0]
        assert area("lasso", "replace", loop) == [65538]
        preview.show("overlay", 0.)
        assert area("box", "add", all_box) == [0, 65538]
        preview.inspect({"filter": "recovered"})
        assert area("box", "replace", all_box) == []
        preview.show("overlay", .5)
        assert area("lasso", "replace", loop) == [65538]
        preview.inspect({"reset": True})
        assert area("box", "replace", [(1, 1), (4, 4)]) == []
        assert preview.inspect({"tool": "lasso"})["tool"] == "lasso"
        preview.inspect({"colors": True})
        preview.show("before")
        assert click(0) == 0
        preview.show("after")
        assert click(2) == 65538
        preview.show("overlay", .5)
        assert click(1) == 0
        assert click(1) == 65538
        preview.show("overlay", 0.)
        assert click(1) == 0
        preview.show("overlay", 1.)
        assert click(1) == 65538
        preview.show("overlay", .5)
        assert click(1, True) == 0
        status = preview.inspect({})
        assert status["rows"] == [0, 65538]
        assert preview.inspect({"since":status["version"]}) == {"unchanged":True}
        assert click(0, True) == 65538
        assert preview.inspect({"isolate":True})["matches"] == [65538]
        assert click(0) is None
        assert click(1) == 65538
        assert preview.inspect({"selection":"clear"})["rows"] == []
        assert preview.inspect({"selection":"all"})["rows"] == [65538]
        preview.inspect({"isolate":False})
        assert preview.inspect({"filter":"geometry"})["matches"] == [0]
        assert preview.inspect({})["rows"] == []
        assert click(2) is None
        assert click(1) == 0
        assert preview.inspect({"filter":"materials"})["rows"] == [0]
        assert preview.inspect({"filter":"unchanged"})["matches"] == []
        assert click(1) is None
        preview.inspect({"reset": True})
        preview.inspect({"selection":"all"})
        preview.load(folder)
        assert preview.inspect({})["rows"] == [0, 65538]
        assert preview.selection.tool == "lasso"
        assert state() == frame and preview.selection.colors
        preview.clicks.append((.02, .02, False))
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        assert not preview.selection.rows
        preview.show("overlay", .75, "left")
        preview.show("overlay", .75, "in")
        moved = state()
        assert moved[0] != frame[0] and moved[2] < frame[2]
        assert preview.opacity == .75
        for side in ("before", "after", "overlay"):
            preview.show(side)
            assert state() == moved
        preview.show("overlay", .5, "frame")
        assert state() == frame
    finally:
        preview.close()
    assert not preview.handler and not preview.targets
    assert original == state() and objects == set(bpy.data.objects)
    print("PASS 3D preview buffers, navigation, shared view and cleanup", flush=True)


def check_groups():
    # Same model in another revision, reordered rows, renamed persistent object,
    # a recycled name with a new UID, and a duplicate source identifier.
    from uuid import uuid4
    space = uuid4().hex
    rows = [dict(type="MESH", uid=uid, name=name) for uid, name in
            [("wall", "Wall"), (None, "Glass"), ("a", "Door"), ("b", "Stairs")]]
    def load(workspace, objects):
        groups = SelectionGroups(workspace, "scene", objects)
        return PreviewSelection(range(len(objects)), [], groups=groups)
    def command(state, action, name="Planta baja"):
        state.update({"group": {"action": action, "name": name, "version": state.version}})
    original = load(space, rows)
    try:
        original.update({"selection": "all"})
        command(original, "save")
        assert load(space + "-other", rows).report()["groups"] == []
        assert SelectionGroups(space, "other", rows).groups == {}
        other = load(space, [rows[1], dict(rows[0], name="Brick"), dict(rows[2], uid="c"), rows[3], rows[3]])
        assert other.report()["groups"] == [dict(name="Planta baja", total=4, present=2, visible=2)]
        # A project copy resolves across users without ever writing the recipient's private file.
        peer = load(space + "-other", [rows[1], dict(rows[0], name="Brick"), rows[3], rows[3]])
        saved = original.groups.project(dict(action="share", version=original.version, name="Planta baja"), original)
        def project(action, **data):
            return peer.groups.project(dict(action=action, version=peer.version, **data), peer)
        version = peer.version
        assert project("use", **saved) == dict(visible=2, present=2, total=4)
        assert peer.rows == {0, 1} and not peer.groups.groups and not peer.groups.path.exists()
        assert project("update")["members"] == saved["members"][1::-1]
        peer.update({"row": 0})
        peer.update({"isolate": True})
        assert project("add", **saved)["visible"] == 1
        assert project("use", members=saved["members"][2:])["visible"] == 0 and peer.rows == {0}
        for invalid in [dict(action="update", version=version),
                        dict(action="use", version=peer.version, members=["x"]),
                        dict(action="use", version=peer.version, members=["a"*64]*2)]:
            try:
                peer.groups.project(invalid, peer)
                assert False
            except LinkError:
                pass
        assert peer.rows == {0} and not peer.groups.groups
        command(other, "load")
        assert other.rows == {0, 1}
        other.update({"row": 1})
        other.update({"isolate": True})
        assert other.report()["groups"][0]["visible"] == 1
        command(other, "load")
        assert other.rows == {1}
        other.update({"reset": True})
        other.update({"row": 2})
        command(other, "add")
        assert other.rows == {0, 1, 2}
        for name in [" ", "planta BAJA", "x"*65]:
            try:
                command(other, "save", name)
                assert False
            except LinkError:
                pass
        command(other, "replace")
        assert load(space, rows).report()["groups"][0]["total"] == 3
        try:
            command(original, "delete")
            assert False
        except LinkError:
            pass
        command(other, "delete")
        assert load(space, rows).report()["groups"] == []
    finally:
        original.groups.path.unlink(missing_ok=True)
    print("PASS named Blender selections: persist, reorder, scope, ambiguous IDs, isolate and conflicts")


def check_cloud_groups():
    from uuid import uuid4
    # Two independent profile directories with the same model, regenerated row IDs
    # and only a partial set of objects on the second machine.
    left, right = uuid4().hex, uuid4().hex
    model = uuid4().hex
    rows = [dict(name="Wall", uid="id1", type="MESH"), dict(name="Door", uid="id2", type="MESH")]
    def load(profile, objects=rows):
        return PreviewSelection(range(len(objects)), [], groups=SelectionGroups(profile, model, objects))
    def edit(state, action, name="Sala"):
        state.update({"group": dict(name=name, action=action, version=state.version)})
    def merge(state, remote):
        return state.groups.sync(dict(action="merge", **remote))
    def upload(state, remote, ack=True):
        result = merge(state, remote)
        write = result["upload"]
        assert write["expected"] == remote["revision"]
        if ack:
            assert not state.groups.sync(dict(action="ack", revision=write["revision"]))["dirty"]
        return dict(revision=write["revision"], groups=write["groups"])
    a, b = load(left), load(right, [dict(rows[1], name="New door")])
    try:
        a.update({"selection": "all"})
        edit(a, "save")
        # Pre-0.30 on-disk format, imported on first contact.
        a.groups.path.write_text(json.dumps({"version": 1, "groups": a.groups.groups}))
        a = load(left)
        cloud = upload(a, dict(revision=None, groups=[]))
        assert "Wall" not in json.dumps(cloud) and "id1" not in json.dumps(cloud)
        assert "upload" not in merge(b, cloud)
        assert b.report()["groups"] == [dict(name="Sala", total=2, present=1, visible=1)]
        edit(b, "load")
        assert b.rows == {0}
        b = load(right, rows[::-1])
        edit(b, "load")
        assert b.rows == {0, 1}
        # Simultaneous edits to different groups are merged. A lost reply
        # must not roll back the next offline deletion after reopening.
        edit(a, "delete")
        edit(b, "save", "Otra")
        cloud = upload(b, cloud)
        cloud = upload(load(left), cloud, ack=False)
        a = load(left)
        edit(a, "delete", "Otra")
        cloud = upload(load(left), cloud)
        assert not cloud["groups"]
        assert "upload" not in merge(b, cloud)
        assert not load(right).groups.groups
        a = load(left)
        a.update({"row": 0})
        edit(a, "save")
        b.update({"row": 0})
        edit(b, "save")
        cloud = upload(a, cloud)
        result = merge(b, cloud)
        assert result["conflicts"] == 1
        assert set(b.groups.groups) == {"Sala", "Sala (copia)"}
        assert b.groups.groups["Sala"] != b.groups.groups["Sala (copia)"]
        assert merge(b, cloud)["upload"] == result["upload"]
        edit(b, "delete", "Sala (copia)")
        assert b.groups.sync(dict(action="ack", revision=result["upload"]["revision"]))["dirty"]
        same = dict(unchanged=True, revision=result["upload"]["revision"])
        cloud = upload(b, same)
        assert len(cloud["groups"]) == 1
        assert "upload" not in merge(b, dict(unchanged=True, revision=cloud["revision"]))
        for invalid in (dict(revision=None, groups=[]), dict(revision=None, groups=[dict(name="X", members=[1])]),
                        dict(revision="x", groups=[]), dict(unchanged=True, revision="1"*32)):
            try:
                merge(b, invalid)
                assert False
            except LinkError:
                pass
        assert load(right).groups.groups == b.groups.groups
    finally:
        for profile in (a, b):
            profile.groups.path.unlink(missing_ok=True)
    print("PASS selection groups across profiles and versions, offline changes, lost ACK and competing edits")


if __name__ == "__main__":
    assert not bpy.app.background and not bpy.data.filepath and "--factory-startup" in sys.argv
    check_groups()
    check_cloud_groups()
    polygon = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)]
    mask = _inside(polygon, 0, 0, 10, 10)
    assert mask.sum() == 64 and not mask[5, 5] and mask[9, 2] and mask[1, 9]
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
    bpy.ops.wm.quit_blender()
