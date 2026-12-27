"""Run with Blender --background --factory-startup --python-exit-code 1."""
import base64
import json
from pathlib import Path
import sys
from uuid import uuid4

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_review as review

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()


def element(i, z=0, rev="1"):
    return dict(id=f"revit-{i}", name=f"Viga {i}", category="IfcBeam", level="Planta alta",
                vertices=[[0, 0, z], [2, 0, z], [1, 1, z]], faces=[[0, 1, 2]], color=[30, 90, 100],
                properties={"Marca": f"Pieza {i}"}, revision=rev)


def stage(*pieces):
    key = uuid4().hex
    raw = b"".join((json.dumps(p, ensure_ascii=False) + "\n").encode() for p in pieces)

    def packet(op, index, offset, chunk=b""):
        return link.batch(dict(type="lumora.blender.revitReview", format=link.FORMAT, units="m",
                               batch=dict(op=op, transfer=key, document="doc", index=index,
                                          bytes=offset, count=len(pieces), data=base64.b64encode(chunk).decode())))
    packet("append", 0, 0, raw[:13])
    packet("append", 1, 13, raw[13:])
    result = packet("commit", 2, len(raw))
    assert result["pending"] and packet("commit", 2, len(raw)) == result
    return review._session


scene = bpy.context.scene
wm = bpy.context.window_manager
decide = bpy.ops.lumora.revit_decide
review1 = stage(element(1), element(2), element(3))
assert len(scene.objects) == 0 and review1.item(review1.rows[1])["id"] == "revit-2"
decide(action="accept")
decide(action="toggle", index=2)
assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
assert not review.active() and review1.file.closed and len(scene.objects) == 2
a, b = list(scene.objects)
assert a[link.IDENTITY] == "revit-1" and b[link.IDENTITY] == "revit-2"
assert all(p["edited"] is False for p in link.send({"selected": False})["elements"])
a.location.x = 4
a.scale.x = 2
bpy.context.view_layer.update()
assert next(p for p in link.send({"selected": False})["elements"] if p["id"] == "revit-1")["edited"]
s = stage(element(1, 2, "2"), element(2, 5, "2"), element(3))
assert [r.status for r in s.rows] == ["BOTH", "CHANGE", "NEW"]
try:
    stage(element(4))
    raise AssertionError("Replaced pending session")
except link.LinkError as ex:
    assert ex.code == "REVIT_REVIEW_BUSY"
wm.lm_revit_filter = "CHANGE"
decide(action="accept")
assert [r.accept for r in s.rows] == [False, True, False]
wm.lm_revit_filter = "ALL"
wm.lm_revit_find = "Viga 3"
decide(action="accept")
assert [r.accept for r in s.rows] == [False, True, True]
before = b.data
b.location.y = 1
try:
    s.apply()
    raise AssertionError("Applied stale choice")
except link.LinkError as ex:
    assert ex.code == "REVIT_STALE"
assert b.data == before and len(scene.objects) == 2
decide(action="cancel")
assert s.file.closed and not review.active()
b.location.y = 0
s = stage(element(1, 2, "2"), element(2, 5, "2"), element(3))
decide(action="toggle", index=0)
decide(action="toggle", index=2)
assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
assert len(scene.objects) == 3 and a.location.z == 2 and a.location.x == 0 and a.scale.x == 1
assert b.data == before and b.location.z == 0 and a[link.REVISION] == "2"
a.modifiers.new("Mantener", "BEVEL")
b.location.x = 9
s = stage(element(1, 6, "3"), element(2), element(3))
assert [r.status for r in s.rows] == ["LOCK", "LOCAL", "SAME"]
decide(action="accept")
assert [r.accept for r in s.rows] == [False, True, False]
decide(action="keep")
assert not any(r.accept for r in s.rows)
addon.unregister()
assert s.file.closed and not review.active()
print("PASS · visual review staging, filters, local preservation, stale guard, batch and cancel")
