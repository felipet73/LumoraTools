"""Headless follow-up on the synthetic .blend from check_blender_cycle_cloud, FRAME_REDESIGN=1."""

import sys
import os
from pathlib import Path
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import cycle_link, metal_space_ui as ui
from lumora_blender.link import LinkError

addon.register()
folder = Path(os.environ["FRAME_CLOUD_TEST"])
bpy.ops.wm.open_mainfile(filepath=os.environ.get("FRAME_PEDESTAL", str(folder / "redesign.blend")))
source = bpy.context.scene
prior = source[ui.KEY]


def call(op, **kw):
    return cycle_link.review(dict(operation=op, projectId="10000000-0000-4000-8000-000000000001", **kw))


study = call("read")
request = dict(project=study["project"], revision=study["revision"])
names = [item["name"] for item in study["supports"]]
assert len(names) == 4
try:
    call("savedDesign", supports=["Unknown"], **request)
except LinkError as e:
    assert e.code == "DESIGN_RECORDS"
else:
    raise AssertionError("unknown support")
changes = call("savedDesign", supports=names, **request)["changes"]
plan = call("planDesign", changes=changes, **request)
assert len(plan["runs"]) == 1, plan
payload = dict(request, changes=changes, index=0, strategy="MARGIN", pedestal="MARGIN")
payload.update(
    cage="FAN",
    fanStrength=float(os.environ.get("FRAME_MPA", study["cage"]["strength"])),
    cap="MARGIN",
    route="NODAL",
    pedestal="MASS",
)
preview = call("trialDesign", **payload)
for detail in preview["details"]:
    after = detail["after"]
    assert after["side"] <= study["cage"]["limit"]
    assert after["pedestalSTM"]["residual"] <= 1e-4
    assert after["breakout"]["faceOnly"] > 1
assert source[ui.KEY] == prior
try:
    call("applyDesign", confirmed=True, proof=preview["proof"], **payload)
except LinkError as e:
    assert e.code == "DESIGN_LIMIT"
else:
    raise AssertionError("A simulation cannot be applied")
call("viewDesign", proof=preview["proof"], **payload)
scene = bpy.context.scene
assert scene.camera["lumora_bridge_camera"] == 20
assert sum(bool(ob.get("Desvio_llave")) for ob in scene.objects) == 48 * len(names)
assert sum(bool(ob.get("Ruta_llave")) and not ob.hide_viewport for ob in scene.objects) >= 16 * len(names)
assert sum(bool(ob.get("Biela_de_apertura")) for ob in scene.objects) >= 4 * len(names)
assert source[ui.KEY] == prior
print("OK · Abanico 3D de la llave al encepado", preview["issues"][:2])
