"""Live, confirmed and repeatable placement from a shared water report."""
from pathlib import Path
import sys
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
assert placement.place(dict(batch=batch)) == dict(count=2, created=True)
assert len(scene.objects) == 4
assert {o["LM.Guard.Part"] for o in scene.objects} == {"BRANCH", "BODY"}
assert placement.place(dict(batch=batch)) == dict(count=2, created=False)
layout["revision"] += 1
rejected("WATER_EXISTS")
assert len(scene.objects) == 4
addon.unregister()
print("Blender combined placement OK")
