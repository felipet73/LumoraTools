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


if __name__ == "__main__":
    assert not bpy.app.background and not bpy.data.filepath and "--factory-startup" in sys.argv
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
    bpy.ops.wm.quit_blender()
