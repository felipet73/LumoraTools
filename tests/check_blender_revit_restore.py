"""Native restoration metadata must survive a .blend and stay scoped to its accepted revision."""
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import revit_link as link, revit_history as history
from lumora_blender.link import LinkError

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
doc = "rvt-probe"
native = dict(document=doc, id="revit-a", revision="r1", kind="family", typeId="original", typeRevision="t1",
              levelId="level", hostId="revit-b", hostType="wall", family="Window", typeName="W100",
              parameters=[dict(key=11, name="Altura", storage="Double", value="2.25")],
              ports=[], start=[1,2,3], axis=[1,0,0], up=[0,0,1])
piece = dict(id="revit-a", name="W100", category="IfcWindow", level="PB", vertices=[[0,0,0],[1,0,0],[0,1,0]],
             faces=[[0,1,2]], color=[128,20,44], properties={"Marca":"A"}, revision="r1", native=native)


def reject(fn):
    try:
        fn()
        raise AssertionError("invalid restoration accepted")
    except LinkError as exc:
        assert exc.code == "REVIT_STALE"


def export(action=history.ACTION):
    return list(link._export(dict(type=action, selected=False), doc, streaming=True))[0]


for change in (dict(document="rvt-other"), dict(id="revit-z"), dict(revision="r0"), dict(ports=[{}]*129)):
    reject(lambda: link._publish([dict(piece, native=dict(native, **change))], doc))
assert not history.read(bpy.context.scene, doc)
link._publish([piece], doc)
with tempfile.TemporaryDirectory() as temp:
    path = str(Path(temp) / "revit.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
scene = bpy.context.scene
assert export()["native"] == native and "native" not in export("lumora.blender.revitTransfer3")
obj = scene.objects["W100"]
obj["Marca"] = "B"
obj.location.z += 1
bpy.context.view_layer.update()
item = export()
assert item["edited"] and item["native"] == native and "native" not in item["properties"]
rows = [dict(id=item["id"], revision="r2", before="r1", deleted=False, stamp=item["stamp"], native=native)]
msg = dict(format=link.FORMAT, batch=dict(op="commit", document=doc, scope=item["scope"], rows=rows))
reject(lambda: history.control(msg))
assert export()["revision"] == "r1"
rows[0]["native"] = dict(native, revision="r2", start=[1,2,4])
history.control(msg)
assert export()["native"] == rows[0]["native"] and not export()["edited"]
data = history.read(scene, doc)
data["revit-a"]["native"]["start"][2] = 100
history.save(scene, doc, data)
reject(export)
print("PASS · native restore roundtrip, foreign/stale snapshots, .blend persistence, receipt and tamper detection")
