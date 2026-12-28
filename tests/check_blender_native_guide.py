"""Headless native guide, approval and stale proposal regression tests."""
import sys
from pathlib import Path
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import native_guide as guide, rebar_preview, bim

addon.register()
ctx = bpy.context
opt = guide.options(ctx)
obj = ctx.active_object
obj.name = "C-01"
obj.dimensions = (.4, .45, 3)
ctx.view_layer.update()
op = bpy.ops.lumora
run = guide.RUN


def step(action="NEXT", success=True):
    result = op.guide_step(action=action)
    assert result == ({"FINISHED"} if success else {"CANCELLED"}), (action, result, run.get("error"))


def reject(fn, payload):
    try:
        fn(payload)
    except guide.LinkError:
        return
    raise AssertionError("Accepted invalid or expired reply")


def ask(mode):
    opt.mode = mode
    opt.prompt = "Propón una edición"
    step("ASK")
    req = guide.poll(session)
    assert guide.poll(session) == {}
    return req


def answer(req, **values):
    payload = dict(session, requestId=req["requestId"], plan=dict(summary="Propuesta", **values))
    assert guide.reply(payload) == {"received": True}
    reject(guide.reply, payload)


def confirm(token, ok=True):
    r = op.guide_confirm(token=token)
    assert r == ({"FINISHED"} if ok else {"CANCELLED"}), r


assert not guide.connected()
step("START")
step()
opt.cover = 250
step(success=False)
assert run["step"] == 1
opt.cover = 40
step()
opt.start_n = 250
step(success=False)
assert run["step"] == 2
opt.start_n = 5
step()
assert "draft" in rebar_preview.LIVE and not obj.children and not bim.edits(obj)
stale = run["approval"]
step("BACK")
assert "draft" in rebar_preview.LIVE
opt.pitch=175
assert rebar_preview.LIVE["draft"]["pitch"]==175
step()
confirm(stale, False)
step("CANCEL")
assert not rebar_preview.LIVE and not obj.children
session = guide.connect({})
req = ask("rebar")
assert req["guidance"]["host"]["kind"] == "IfcColumn"
answer(req, changes=[dict(key="vertical_d", value=20)])
assert opt.vertical_d == 20 and ctx.scene.lumora_steel.vertical_d != 20
step()
step()
step()
token = run["approval"]
obj.location.z = 2
confirm(token, False)
assert not obj.children
obj.location.z = 0
confirm(token)
confirm(token, False)
ctx.view_layer.update()
assert len(obj.children) == 2 and bim.current(obj)[0] == "IfcColumn"
assert not rebar_preview.LIVE
print("PASS native rebar, validation, selection drift, cancellation and one-shot confirmation")
req = ask("coach")
answer(req, checkpoints=[dict(target="MESH", instruction="Elige la pieza"),
                         dict(target="MANUAL", instruction="Comprueba los planos")])
obj.select_set(False)
step(success=False)
obj.select_set(True)
step()
step(success=False)
opt.acknowledged = True
step()
assert not run.get("stage")
req = ask("draw")
answer(req, fields=[dict(label="Desplazamiento", hint="Longitud", suggested="0.5", unit="m")])
assert opt.answer0 == "0.5"
opt.answer0 = "no"
step(success=False)
opt.answer0 = "0,8"
step()
second = guide.poll(session)
assert second["guidance"]["answers"][0]["value"] == "0,8"
change = dict(action="MOVE", meters=[0, 0, .8], targetId=req["objects"][0]["id"])
answer(second, operations=[change])
step()
assert obj.location.z == 0
confirm(run["approval"])
assert abs(obj.location.z - .8) < 1e-5
req = ask("draw")
obj.select_set(False)
reject(guide.reply, dict(session, requestId=req["requestId"], plan=dict(summary="Mover", operations=[change])))
assert not run.get("stage")
req = ask("draw")
part = dict(name="Pieza", shape="BOX", size=[1, 2, .1], position=[0, 0, .05], rotation=[0, 0, 0])
group = dict(name="Conjunto", offset=[0, 0, 0], parts=[part])
n = len(ctx.scene.objects)
answer(req, operations=[], assemblies=[group])
step()
assert len(ctx.scene.objects) == n
ctx.scene.cursor.location.x += 1
confirm(run["approval"], False)
assert len(ctx.scene.objects) == n
step("CANCEL")
req = ask("draw")
answer(req, assemblies=[group])
step()
confirm(run["approval"])
assert len(ctx.scene.objects) == n + 2
req = ask("coach")
reject(guide.reply, dict(session, requestId=req["requestId"], plan=dict(summary="Salir",
       checkpoints=[dict(target="bpy.ops.wm.quit_blender", instruction="Cerrar")])))
assert not run.get("stage")
req = ask("draw")
step("CANCEL")
reject(guide.reply, dict(session, requestId=req["requestId"], plan=dict(summary="Crear", assemblies=[group])))
guide.close(session)
reject(guide.poll, session)
addon.unregister()
assert not hasattr(ctx.window_manager, "lumora_guide")
print("PASS native typed questions, revalidation, editable operations, insertion, manual checks and expired replies")
