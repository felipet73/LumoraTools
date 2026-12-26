"""Run with FRAME_DEMO after the iterative sizing example. No external provider needed."""

import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_link, frame_panel, resize_panel, steel_compare
from lumora_blender.link import LinkError

folder = Path(os.environ["FRAME_DEMO"])
ctx = bpy.context
addon.register()
op = bpy.ops.lumora.steel_resize
read = frame_link.HANDLERS["steelBrief"]
start = frame_link.HANDLERS["steelOptimizeStart"]
step = frame_link.HANDLERS["steelOptimizeStep"]


def check_error(action, code):
    try:
        action()
        raise AssertionError("unexpectedly succeeded")
    except LinkError as error:
        assert error.code == code, error.code


def pair(a, b):
    return dict(
        reason="Usar secciones distintas por planta y verificar apoyos.",
        moves=[dict(slots=[9, 11], option=a), dict(slots=[10, 12], option=b)],
    )


def turn(packet, proposals):
    return step(dict(runId=packet["runId"], turn=packet["turn"], proposals=proposals))


bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-065.blend"))
state = ctx.scene[frame_panel.KEY]
brief = read({})
ticket = dict(ticket=brief["ticket"], priority="balanced", limit=3)
session = start(ticket)
check_error(lambda: start(ticket), "STEEL_BUSY")
choices = [pair("width10", "depth10"), pair("depth10", "width10")]
check_error(lambda: turn(session, [choices[0], choices[0]]), "STEEL_INVALID")
opts = ctx.scene.lumora_steel
opts.extra_growth = 20
check_error(lambda: turn(session, choices), "STEEL_STALE")
opts.extra_growth = 50
first = turn(session, choices)
assert 1.75 < first["peak"] < 1.76 and first["completed"] == 1
check_error(lambda: turn(session, choices), "STEEL_STALE")
assert op(action="RECHECK") == {"CANCELLED"}
second = turn(first, choices)
assert 1.71 < second["peak"] < 1.72
assert "Columna" not in json.dumps(second) and "Viga" not in json.dumps(second)
end = turn(second, choices)
print("Progress", brief["brief"]["maxBiaxial"], first["peak"], second["peak"], end["stop"], flush=True)
assert end["packet"] is None and end["peak"] == second["peak"]
assert ctx.scene[frame_panel.KEY] == state
assert op(action="ACCEPT") == {"CANCELLED"}
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="PICK", index=1) == {"FINISHED"}
assert op(action="RECHECK") == {"CANCELLED"}
assert op(action="PICK", index=0) == {"FINISHED"}
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="ACCEPT") == {"FINISHED"}
trace = frame_panel.solved(ctx)["resize"]
assert len(trace["history"]) == 2 and trace["attempts"] == 6
assert trace["after"]["outside"] == 16 and trace["after"]["pending"] == 102
assert trace["comparison"]["optimization"]["history"][-1]["winner"] is None
for route in ("OPEN_BIM", "TRADITIONAL"):
    ctx.scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        assert json.loads(z.read("verificacion-acero.json"))["resize"] == trace
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Portico-067.blend"), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-067.blend"))
assert op(action="REVIEW") == {"FINISHED"} and resize_panel.LAST["comparison"] == trace["comparison"]
print("OK · combined updates, guardrails, reports and reopen", flush=True)
bpy.ops.wm.open_mainfile(filepath=str(folder / "Vano-inicial.blend"))
ctx.scene.lumora_steel.rounds = 1
assert op(action="PREVIEW") == {"FINISHED"}
brief = read({})
assert brief["preview"] and brief["brief"]["errors"] == 4
request = dict(ticket=brief["ticket"], priority="concrete", limit=4)
session = start(request)
assert step(dict(runId=session["runId"], finish=True))["closed"] and not steel_compare.SESSION
session = start(request)
beams = [v["slot"] for v in session["packet"]["optimization"]["members"] if v["kind"] == "beam"]
end = turn(
    session,
    [
        dict(reason="Comparar ampliación y cuantías.", moves=[dict(slots=beams, option=code)])
        for code in ("width20", "depth20")
    ],
)
print("Vano", end["amounts"], flush=True)
assert end["outside"] == 0 and end["pending"] == 53 and end["completed"] == 1
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="ACCEPT") == {"FINISHED"}
trace = frame_panel.solved(ctx)["resize"]
assert trace["before"]["outside"] == 32 and trace["after"]["outside"] == 0
assert trace["comparison"]["preview"]
assert trace["comparison"]["alternatives"][0]["choice"]["local"]
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Vano-067.blend"), compress=True)
addon.unregister()
print("OK · preview retained, local savings, stop on zero evaluated failures")
