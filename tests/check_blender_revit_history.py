"""Exercise two-sided revisions in a factory Blender without touching an existing scene."""
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_history as history, revit_link as link, revit_review as review
from lumora_blender.link import LinkError

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
doc = "rvt-hist"
scene = bpy.context.scene


def piece(i, rev="r1"):
    return dict(id="revit-" + str(i), name=f"Pieza {i}", category="IfcWall", level="PB",
                vertices=[[i, 0, 0], [i+1, 0, 0], [i, 1, 0]], faces=[[0,1,2]], color=[128,20,44],
                properties={"Marca": f"M{i}"}, revision=rev)


def deletion(i, rev="r1"):
    return dict(piece(i, rev), properties={}, vertices=[], faces=[], deleted=True, scope=link.scene_scope(scene))


def receive(*items, allow=True):
    raw = b"".join((json.dumps(row)+"\n").encode() for row in items)
    return review.Review(io.BytesIO(raw), len(items), doc, allow_deletes=allow)


def export(selected=False):
    return list(link._export(dict(type=history.ACTION, selected=selected), doc, streaming=True))


def control(op, rows=None):
    return history.control(dict(format=link.FORMAT, batch=dict(op=op, document=doc,
                           scope=link.scene_scope(scene), rows=rows)))


def reject(fn, code):
    try:
        fn()
        raise AssertionError("unexpected success")
    except LinkError as error:
        assert error.code == code, error.code


link._publish([piece(i) for i in range(7)], doc)
# Upgrade a pre-0.131 scene with surviving linked objects.
del scene[history._key(doc)]
history.bootstrap(scene)
assert len(control("inventory")["versions"]) == 7
assert not history.read(scene, "other")
scene.objects["Pieza 4"].hide_set(True)
scene.objects["Pieza 3"].location.z += 1
scene.objects["Pieza 1"]["Marca"] = "local"
bpy.data.objects.remove(scene.objects["Pieza 2"], do_unlink=True)
bpy.data.objects.remove(scene.objects["Pieza 6"], do_unlink=True)
bpy.context.view_layer.update()
assert not any(p.get("deleted") for p in export(True))
assert {p["id"] for p in export() if p.get("deleted")} == {"revit-2", "revit-6"}
assert link._publish([piece(2)], doc)["conflicts"] == 1
assert scene.objects.get("Pieza 2") is None
reject(lambda: receive(deletion(0), allow=False), "REVIT_SEQUENCE")
for scope in (dict(omitted=1), dict(retry_only=True)):
    data = io.BytesIO((json.dumps(deletion(0))+"\n").encode())
    reject(lambda: review.stage(data, 1, doc, allow_deletes=True, **scope), "REVIT_SEQUENCE")
    assert not review.active() and scene.objects.get("Pieza 0")
reject(lambda: receive(dict(deletion(0), scope="wrong")), "REVIT_SEQUENCE")
assert receive(deletion(0, "stale")).rows[0].status == "LOCK"
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder)/"history.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    assert len(history.read(scene, doc)) == 7
    rows = [deletion(0), deletion(1), piece(2, "r2"), piece(3, "r2"), piece(5), piece(6)]
    s = receive(*rows)
    assert [r.status for r in s.rows] == ["DELETE","DELETE_EDIT","RESTORE_EDIT","BOTH","SAME","RESTORE"], s.rows
    wm = bpy.context.window_manager
    wm.lm_revit_filter = "CONFLICTS"
    assert s.filtered(wm) == [1,2,3]
    wm.lm_revit_filter = "DELETIONS"
    s.choose(s.filtered(wm), True)
    assert s.total == 2
    s.choose([1], False)
    s.choose([2,3], True)
    scene.objects["Pieza 0"].location.y = 1
    reject(s.apply, "REVIT_STALE")
    assert scene.objects.get("Pieza 0") and not scene.objects.get("Pieza 2")
    scene.objects["Pieza 0"].location.y = 0
    with patch.object(history, "save", side_effect=LinkError("REVIT_STALE")):
        reject(s.apply, "REVIT_STALE")
    assert scene.objects.get("Pieza 0") and not scene.objects.get("Pieza 2")
    s = receive(*rows)
    s.choose([0,2,3], True)
    result = s.apply()
    assert (result["created"], result["updated"], result["deleted"]) == (1,1,1), result
    assert not scene.objects.get("Pieza 0") and scene.objects["Pieza 1"]["Marca"] == "local"
    assert scene.objects["Pieza 3"].location.z == 0
    assert link._publish([piece(2,"r2")], doc)["kept"] == 1
    tombstone, = [p for p in export() if p.get("deleted")]
    assert tombstone["id"] == "revit-6"
    receipt = dict(id="revit-6", before="r1", deleted=True)
    assert control("verify", [receipt])["count"] == 1
    restored = receive(piece(6))
    restored.choose([0], True)
    restored.apply()
    reject(lambda: control("verify", [receipt]), "REVIT_STALE")
    bpy.data.objects.remove(scene.objects["Pieza 6"], do_unlink=True)
    control("commit", [receipt])
    assert not any(p.get("deleted") for p in export())
    current = next(p for p in export() if p["id"] == "revit-1")
    ack = dict(id=current["id"], before="r1", revision="r3", stamp=current["stamp"], deleted=False)
    scene.objects["Pieza 1"]["Marca"] = "Cambio durante la revisión"
    control("commit", [ack])
    current = next(p for p in export() if p["id"] == "revit-1")
    assert current["revision"] == "r3" and current["edited"] is True
    assert receive(piece(1, "r4")).rows[0].status == "BOTH"
    reject(lambda: control("commit", [ack]), "REVIT_STALE")
    renamed = scene.objects["Pieza 5"]
    renamed.name = "Otro nombre"
    renamed["_lumora_bim"] = json.dumps({"level":"Otro nivel","props":{"Marca":"manual"}})
    change = receive(piece(5, "r2"))
    assert change.rows[0].status == "BOTH"
    change.choose([0], True)
    change.apply()
    assert renamed.name == "Pieza 5" and not link.bim.edits(renamed)
    bpy.ops.object.select_all(action="DESELECT")
    renamed.select_set(True)
    bpy.ops.object.delete()
    assert any(p.get("deleted") and p["id"] == "revit-5" for p in export())
    bpy.ops.object.select_all(action="SELECT")
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    assert all(p.get("deleted") for p in export())
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.active_object
    source, = export(True)
    assert source["id"].startswith("blend-")
    control("commit", [dict(id=source["id"], before=None, revision="cube-1", stamp=source["stamp"], deleted=False)])
    same, = export(True)
    assert same["edited"] is False and same["revision"] == "cube-1"
    cube.location.x = 4
    incoming = dict(piece(8, "cube-2"), id=source["id"])
    assert receive(incoming).rows[0].status == "BOTH"
    assert receive(dict(deletion(8, "cube-1"), id=source["id"])).rows[0].status == "DELETE_EDIT"
print("PASS · saved history, filtered decisions, explicit deletions, restores, stale decisions, rollback and receipts")
addon.unregister()
