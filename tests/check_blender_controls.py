"""Exercise the four connectors together using Blender --background --factory-startup."""

import base64
import csv
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
root = Path(__file__).parent
sys.path.insert(0, os.getenv("FRAME_ADDON", str(root.parent / "blender")))
import lumora_blender as addon
from lumora_blender import site_review as site, member_sync as sync, coordination_check as checks
from lumora_blender.link import LinkError

addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene = ctx.scene
scene.unit_settings.scale_length = 0.01
p = scene.lumora_control
p.name = "Implantación"
p.epsg = 32717
p.datum = "Referencia del piloto"
p.a = "785321.1 9978123.65 2810"
p.b = "785321.1 9978133.65 2810"
p.c = "785311.1 9978123.65 2810"
assert bpy.ops.lumora.control_action() == {"FINISHED"}
frame = site.review(dict(action="frames"))["frames"][0]
assert abs(frame["control"]["angle"] - 90) < 1e-6 and max(frame["control"]["errors"]) < 0.01


def apply(name, source, reference):
    raw = (root / "coordination" / name).read_bytes()
    req = dict(name=name, source=source, revision=1, frame=reference, base64=base64.b64encode(raw).decode())
    report = site.review(dict(req, action="preview"))
    keys = [r["key"] for r in report["rows"]]
    assert site.review(dict(req, action="apply", selected=keys, token=report["token"]))["created"] == len(
        keys
    )
    assert all(r["state"] == "same" for r in site.review(dict(req, action="preview"))["rows"])


apply("Terreno-R1.xml", "Terreno", frame["id"])
apply("Pilares-R1.lmcad", "Pilares", "local")
tin = next(x for x in scene.objects if x.get(site.PART) == "TIN/B2")
p.source = "Tekla"
p.model = "Torre"
assert bpy.ops.lumora.control_action() == {"FINISHED"}
p.source = "ETABS"
p.a, p.b, p.c = "0 0 0", "10 0 0", "0 10 0"
p.epsg = 0
assert bpy.ops.lumora.control_action() == {"FINISHED"}


def batch(source):
    a = [785321100, 9978123650, 2810000] if source == "Tekla" else [0, 0, 0]
    bar = dict(
        id=source[0],
        name="C1",
        material="A36",
        profile="I",
        section=[580, 320, 20, 26],
        start=a,
        end=[*a[:2], a[2] + 3000],
        normal=[-1, 0, 0] if source == "Tekla" else [0, 1, 0],
    )
    return dict(
        scope=("a" if source == "Tekla" else "e") * 64,
        packet=dict(schema="lumora.members/1", source=source, model="Torre", units="mm", members=[bar]),
    )


def open_batch(req, state):
    review = sync.stage(req)
    assert review["rows"][0]["state"] == state, review
    return dict(revision=review["revision"], ids=[review["rows"][0]["id"]])


def bar(key):
    return next(o for o in scene.objects if o.get("Identificador") == key)


scene.cursor.location = (400, 700, 900)
tek, eta = map(batch, ("Tekla", "ETABS"))
for req in (tek, eta):
    result = sync.pull(open_batch(req, "new"))
    assert result["rows"][0]["state"] == "same"
    open_batch(req, "same")
assert len([o for o in scene.objects if sync.STAMP in o]) == 2
assert (bar("T").location - bar("E").location).length < 0.0001
read = open_batch(tek, "same")
sample = dict(id="T", station=0.5, caseName="U1", step="Max", values=[1, 2, 3, 4, 5, 6])
args = dict(read, operation="preview", samples=[sample])
preview = sync.results(args)
sync.results(dict(args, operation="save", proof=preview["proof"]))
comparison = sync.results(dict(open_batch(eta, "same"), operation="read"))
assert any(r["host"] == "Tekla" and r["id"] == "E" for r in comparison["items"]), comparison
moved = sync.move(dict(open_batch(tek, "same"), delta=[0, 1000, 0]))
assert moved["rows"][0]["state"] == "outgoing"
assert abs((bar("T").location - bar("E").location).x - 100) < 0.001
native = sync.fetch(open_batch(tek, "outgoing"))["members"][0]
assert math.dist(native["start"], [785321100, 9978124650, 2810000]) < 0.05
bpy.ops.object.select_all(action="DESELECT")
bar("T").select_set(True)
bar("E").select_set(True)
ctx.view_layer.objects.active = bar("T")
assert sync.copy_axis(ctx) == "ETABS"
assert math.dist(sync.fetch(open_batch(eta, "outgoing"))["members"][0]["start"], [1000, 0, 0]) < 0.05
for k in ("start", "end"):
    tek["packet"]["members"][0][k][1] += 2000
conflict = open_batch(tek, "conflict")
try:
    sync.pull(conflict)
    raise AssertionError("unconfirmed overwrite")
except LinkError as exc:
    assert exc.code == "MEMBER_SELECTION"
assert sync.pull(dict(conflict, overwrite=True))["rows"][0]["state"] == "same"
ctx.view_layer.objects.active = tin
tin.select_set(True)
rows, flagged = checks.survey(ctx, 5, 0, False)
assert {row[0] for row in rows} == {"ETABS", "Tekla", "AutoCAD"}
assert all(r[-1] == "Dentro" for r in rows if r[0] != "AutoCAD"), rows
bar("T").location.z += 2
assert bpy.ops.lumora.control_action(action="review") == {"FINISHED"}
assert bar("T").select_get() and not bar("E").select_get()
with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "control.csv"
    assert bpy.ops.lumora.control_csv(filepath=str(file)) == {"FINISHED"}
    with file.open(encoding="utf-8-sig") as inp:
        records = list(csv.DictReader(inp, delimiter=";"))
    test = next(r for r in records if r["Aplicación"] == "Tekla")
    assert abs(float(test["Desvío mm"]) - 20) < 0.01 and test["EPSG"] == "32717", test
    assert test["Datum vertical"] == p.datum
    assert any(r["Estado"] == "Sin cobertura" and r["Aplicación"] == "AutoCAD" for r in records)
    bar("T").location.x += 25000
    assert any(r[-1] == "Sin cobertura" for r in checks.survey(ctx, 5, 0, False)[0])
    bar("T").location.x -= 25000
    p.model = "Archivo"
    assert bpy.ops.lumora.control_action() == {"FINISHED"}
    data = dict(batch("ETABS")["packet"], model=p.model)
    path = Path(folder) / "ETABS.json"
    path.write_text(json.dumps(data))

    def receive():
        assert bpy.ops.lumora.members_in(filepath=str(path), update_linked=True) == {"FINISHED"}
        (only,) = [o for o in ctx.scene.objects if o.get("Modelo") == "Archivo"]
        return only

    ob = receive()
    assert receive() == ob
    for k in ("start", "end"):
        data["members"][0][k][0] += 500
    path.write_text(json.dumps(data))
    assert abs(receive().location.x - 50) < 0.01
    ob = receive()
    try:
        sync.stage(dict(packet=data, scope="d" * 64))
        raise AssertionError("mixed live and offline scopes")
    except LinkError as exc:
        assert exc.code == "MEMBER_MODEL"
    ob.location.y += 100
    for k in ("start", "end"):
        data["members"][0][k][0] += 500
    path.write_text(json.dumps(data))
    assert receive() == ob and abs(ob.location.y - 100) < 0.01
    sync.reset()
    blend = str(Path(folder) / "saved.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    assert site.review(dict(action="frames"))["frames"][0] == frame
    open_batch(eta, "outgoing")
    assert abs(receive().location.y - 100) < 0.01
print("PASS · AutoCAD + Civil 3D + ETABS + Tekla · hitos, giros, cota, conflicto, JSON y reapertura")
addon.unregister()
