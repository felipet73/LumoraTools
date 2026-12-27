"""Synthetic RFA transport only. No Revit binaries or family content needed."""
import base64
import io
import json
from hashlib import sha256
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import revit_link as link, revit_history as history, revit_review as review, revit_rfa as rfa
from lumora_blender.link import LinkError

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
doc = "rvt-test"
raw = rfa.MAGIC + b"TEST" * 262144
key = sha256(raw).hexdigest()
encoded = base64.b64encode(raw).decode()
meta = dict(hash=key, typeId="symbol", typeRevision="t1", name="D90")
note = dict(id="dimension-1", kind="dimension", references=[dict(key="revit-0"), dict(key="revit-1")],
            segments=[dict(locked=True, value=2.25, prefix="±")], viewId="plan")


def item(index):
    source = f"revit-{index}"
    native = dict(document=doc, id=source, revision="r1", kind="family", typeId="symbol", typeRevision="t1",
                  levelId="PB", parameters=[], ports=[], notes=[note], rfa=meta)
    return dict(id=source, name=f"D{index}", category="IfcDoor", level="PB", revision="r1", native=native,
                vertices=[[0,0,0],[1,0,0],[0,1,0]], faces=[[0,1,2]], color=[55,66,77], properties={})


def fail(fn):
    try:
        fn()
        raise AssertionError("invalid family accepted")
    except LinkError as exc:
        assert exc.code == "REVIT_RESTORE_RFA"


def export(action=history.ACTION):
    return list(link._export(dict(type=action, selected=False), doc, streaming=True))


a = dict(item(0), rfas={key: encoded})
b = item(1)
fail(lambda: link._publish([b], doc))
fail(lambda: link._publish([dict(a, rfas={key: encoded[:-4]})], doc))
fail(lambda: link._publish([dict(a, rfas={"0"*64: encoded})], doc))
assert not bpy.context.scene.objects
stream = io.BytesIO(b"".join((json.dumps(i)+"\n").encode() for i in (a,b)))
session = review.Review(stream, 2, doc, allow_deletes=False)
session.choose([1], True)
assert session.apply()["created"] == 1
assert export()[0]["rfas"] == a["rfas"]
link._publish([a], doc)
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "rfa.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
scene = bpy.context.scene
rows = export()
assert len(rows) == 2 and sum(bool(i.get("rfas")) for i in rows) == 1
assert all(i["native"]["notes"] == [note] for i in rows)
assert all("notes" not in i["native"] and "rfas" not in i for i in export("lumora.blender.revitTransfer4"))
assert sum(k.startswith(rfa.prefix(doc)) for k in scene.keys()) == 1
assert not any(k.startswith(rfa.prefix("other")) for k in scene.keys())
# A new receipt can refer to a file already accepted from another piece.
piece = rows[1]
native = dict(piece["native"], revision="r2")
receipt = dict(id=piece["id"], revision="r2", before="r1", stamp=piece["stamp"], native=native)
history.control(dict(format=link.FORMAT, batch=dict(op="commit", document=doc, scope=piece["scope"], rows=[receipt])))
assert history.read(scene,doc)[piece["id"]]["native"] == native
scene[rfa.prefix(doc) + key[:32]] = encoded[:-4]
fail(export)
print("PASS · RFA deduplication, partial acceptance, dimension locks, saved .blend, checksum and scoped receipt")
