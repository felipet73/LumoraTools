"""Integration test with two levels, rotated solids and real Blender objects."""
import sys
from pathlib import Path
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import native_guide as guide, floor_guide as ui, floor_plan as plan, rebar_panel as bars
from lumora_blender import rebar_preview as preview, bim

addon.register()
ctx = bpy.context
opt = guide.options(ctx)
opt.mode = "floor"
ops = bpy.ops.lumora
run = guide.RUN
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx.scene.unit_settings.scale_length = .1


def host(name, kind, z, xyz, level="PB"):
    mesh = bpy.data.meshes.new(name)
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    ctx.collection.objects.link(obj)
    obj.scale = [v*10 for v in xyz]
    obj.location = (len(ctx.scene.objects)*40, 0, z*10)
    obj.rotation_euler.z = .28
    if kind:
        obj["ifc_class"] = kind
    if level:
        obj["Nivel"] = level
    return obj


def step(action, index=0):
    result = ops.floor_step(action=action, index=index)
    assert result == {"FINISHED"}, (action, run.get("error"))


def apply(state, batch, success=True, token=None):
    result = ops.floor_apply(token=token or state["version"], batch=batch)
    assert result == ({"FINISHED"} if success else {"CANCELLED"}), (result, run.get("error"))


def answer(req, items):
    return guide.reply(dict(session, requestId=req["requestId"], plan=dict(
        summary="Planta", operations=[], notes=[], proposals=items)))


def proposals(req):
    rows = req["guidance"]["hosts"]
    return [dict(id=r["id"], kind=r["host"]["kind"],
                 decision="REVIEW" if r["inferred"] else "PROPOSE", reason="Revisar el plano",
                 changes=([dict(key="vertical_d", value=20)] if not r["inferred"] and
                          r["host"]["kind"] == "IfcColumn" else [])) for r in reversed(rows)]


columns = [host(f"C{i:02}", "IfcColumn", 1.5, (.45, .4, 3)) for i in range(41)]
anonymous = host("Solid", None, 1.5, (.45, .4, 3), None)
foot = host("Z", "IfcFooting", -.3, (2, 2, .6))
beam = host("B", "IfcBeam", 2.75, (4, .3, .5), "P1")
slab = host("S", "IfcSlab", 2.9, (4, 3, .2), None)
wall = host("W", "IfcWall", 4.5, (4, .3, 3), "P1")
wall.lumora_frame.shear_wall = True
host("Tabique", "IfcWall", 1.5, (5, .3, 3))
host("Mesa", "IfcFurniture", 1, (3, .2, .4))
host("Viga de acero", "IfcBeam", 2, (5, .3, .4))
hidden = host("Oculta", "IfcColumn", 1.5, (.4, .4, 3))
hidden.hide_viewport = True
step("SCAN")
state = run["floor"]
assert state["names"] == ["PB", "P1"] and state["total"] == 46, (state["names"], state["total"], state["issues"])
assert state["ignored"] == 1 and len(state["issues"]) == 2
rows = ui.group(state)
assert any(r["estimated"] and r["inferred"] for r in rows)
assert any(r["estimated"] and r["kind"] == "IfcSlab" for r in state["levels"]["P1"])
for row in ui.all_rows(state):
    assert plan.ready(row), (row["name"], row["issue"])
    data = preview.geometry(plan.layout(row), row["shape"][1], .1, lines=True)
    assert data[0] == "LINES" and len(data[1]) > 0
assert not any(o.get(bars.TAG) for o in ctx.scene.objects)
print("PASS two levels, BIM and height, inferred prism, five host types, visibility and preview")
session = guide.connect({})
opt.floor_all = True
step("ASK")
req = guide.poll(session)
assert len(req["objects"]) == 40
bad = proposals(req)
bad[0]["id"] = bad[1]["id"]
answer(req, bad)
assert run["stage"] == "floor" and all(r["source"] == "Local" for r in rows)
step("ASK")
for i, n in enumerate([40, 3, 3]):
    req = guide.poll(session)
    g = req["guidance"]
    assert g["batch"] == i+1 and g["batches"] == 3 and len(req["objects"]) == n
    assert g["level"] == ("P1" if i==2 else "PB") and g["mode"] == "floor"
    answer(req, proposals(req))
assert run["stage"] == "floor" and state["processed"] == 46
assert all(r["source"] == "IA" for r in ui.all_rows(state))
step("ALL")
assert len(ui.chosen(state, True)) == 42
assert all(not r["marked"] for r in rows if r["inferred"])
assert not any(o.get(bars.TAG) for o in ctx.scene.objects)
print("PASS bounded AI batches, duplicate rejected, out-of-order IDs and no implicit approval")
step("NONE")
step("FOCUS", 0)
assert ctx.active_object == columns[0] and rows[0]["draft"]["vertical_d"] == 20
token = state["version"]
step("MARK", 0)
apply(state, False, False, token)
apply(state, False)
assert rows[0]["done"] and bars.children(columns[0]) and not bars.children(columns[1])
for i in (1, 2):
    step("MARK", i)
for k, v in rows[1]["values"].items():
    setattr(opt, k, v)
opt.vertical_d = 18
assert ops.floor_edit(token=state["version"],batch=True) == {"FINISHED"}
assert rows[1]["values"]["vertical_d"] == rows[2]["values"]["vertical_d"] == 18
assert rows[3]["values"]["vertical_d"] == 20 and not bars.children(columns[1])
columns[1].location.z += 1
apply(state, True, False)
assert not bars.children(columns[1]) and not bars.children(columns[2])
assert rows[1]["stale"] and not rows[1]["marked"] and rows[2]["marked"]
columns[1].location.z -= 1
step("FOCUS", 1)
step("REFRESH")
step("MARK", 1)
before = bars.place
def fail(obj, *args):
    if obj == columns[2]:
        raise RuntimeError("simulated rollback")
    return before(obj, *args)
bars.place = fail
apply(state, True, False)
bars.place = before
assert not bars.children(columns[1]) and bars.KEY not in columns[1]
apply(state, True)
assert sum(r["done"] for r in rows) == 3
assert not any(r["done"] for r in state["levels"]["P1"])
step("LEVEL", 1)
step("ALL")
apply(state, True)
for row in ui.group(state):
    assert row["done"]
    assert sum(c["Cantidad"] for c in bars.children(ctx.scene.objects[row["name"]])) == row["count"]
step("LEVEL", -1)
assert sum(r["done"] for r in ui.group(state)) == 3
print("PASS partial approvals, stale and failed batch rollback, other levels preserved")
step("CLOSE")
opt.floor_selected = True
step("SCAN")
state = run["floor"]
assert state["total"] == 1 and ui.group(state)[0]["existing"]
step("ALL")
assert not ui.chosen(state, True)
n = len(bars.children(columns[1]))
apply(state, False)
assert len(bars.children(columns[1])) == n
step("CLOSE")
columns[1].select_set(False)
anonymous.select_set(True)
step("SCAN")
state = run["floor"]
step("ASK")
req = guide.poll(session)
guide.close(session)
assert run["stage"] == "floor" and not bim.edits(anonymous)
apply(state, False)
assert bim.current(anonymous)[0] == "IfcColumn"
step("CLOSE")
assert not run.get("floor")
print("PASS explicit replacement, no duplicates, disconnected draft, confirmed classification")
addon.unregister()
