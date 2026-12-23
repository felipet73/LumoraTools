"""GPU smoke test. Run blender --factory-startup --python-exit-code 1 --python tests/check_blender_preview_viewport.py"""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import bim_ai
from lumora_blender.bim_preview_mesh import MeshWriter
from lumora_blender.bim_preview_3d import InteractivePreview


def check(folder):
    cube = bpy.data.objects["Cube"]
    MeshWriter(folder, "before").save([cube])
    cube.location.x = 2
    MeshWriter(folder, "after").save([cube])
    cube.location.x = 0
    space = bim_ai._viewport()[1].spaces.active
    rv = space.region_3d

    def state():
        return (rv.view_rotation[:], rv.view_location[:], rv.view_distance, rv.view_perspective,
                space.overlay.show_overlays, space.show_object_viewport_mesh, space.lens,
                space.clip_start, space.clip_end, space.shading.type, space.show_gizmo)

    original = state()
    objects = set(bpy.data.objects)
    preview = InteractivePreview(folder)
    try:
        preview.show("overlay", .25)
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        assert preview.last_view and len(preview.targets) == 2
        assert not space.show_object_viewport_mesh
        frame = state()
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
