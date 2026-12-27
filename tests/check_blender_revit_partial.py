"""Blender --background --factory-startup --python-exit-code 1 -P this_file."""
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
from lumora_blender import revit_link as link, revit_review as review, revit_feedback

doc = "test-revit-partial"
keys = ["revit-A", "revit-B", "revit-C", "revit-D"]


def pieces(z):
    for i, key in enumerate(keys):
        row = dict(id=key, name=key, category="IfcBuildingElementProxy", level="PB", revision=str(z),
                   vertices=[[i, 0, z], [i, 1, z], [i+1, 0, z]], faces=[[0, 1, 2]],
                   color=[i * 40, 0, 0], properties={"Revit.Id": str(100+i)})
        if i == 0 and z == 2:
            row["vertices"].append([i, 2, z])
            row["faces"].append([0, 1, 3])
        if i < 2:
            row["relations"] = dict(typeId="t", levelId="pb", ports=[], start=[0, 0, z],
                                    kind="door" if i else "wall", links=[] if i else [keys[1]],
                                    hostId=keys[0] if i else None, end=None if i else [4, 0, z])
        yield row


def stage(z):
    data = io.BytesIO(b"".join((json.dumps(p)+"\n").encode() for p in pieces(z)))
    review.stage(data, 4, doc)
    s = review._session
    s.ticket = ticket
    s.choose(range(4), True)
    return s


def inventory():
    return (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials))


addon.register()
try:
    with tempfile.TemporaryDirectory() as root:
        ticket = Path(root) / ("model." + "a"*32 + ".sent")
        ticket.touch()
        receipt = ticket.with_suffix(".applied")
        scene = bpy.context.scene
        assert link._publish(pieces(0), doc)["created"] == 4
        before = inventory()
        objects = [scene.objects[k] for k in keys]
        meshes = [o.data.as_pointer() for o in objects]
        record = link.history.record

        def fail_door(obj, *args, **kwargs):
            if kwargs.get("key") == keys[1]:
                raise RuntimeError("failed after replacing the host and door meshes")
            return record(obj, *args, **kwargs)

        s = stage(2)
        objects[2].location.y = 7  # Local edit after choosing the incoming update.
        with patch.object(link.history, "record", fail_door):
            result = s.apply()
        assert result["updated"] == 1 and result["failed"] == 3 and result["applicationReceipt"]
        assert [o.location.z for o in objects] == [0, 0, 0, 2] and objects[2].location.y == 7
        assert [o.data.as_pointer() for o in objects[:3]] == meshes[:3]
        assert result["repaired"] == 0 and json.loads(receipt.read_text())["repaired"] == []
        assert inventory() == before
        assert json.loads(receipt.read_text())["results"] == {
            keys[0]: "REVIT_RELATED", keys[1]: "REVIT_OBJECT", keys[2]: "REVIT_STALE", keys[3]: ""}
        assert [link.history.read(scene, doc)[k]["revision"] for k in keys] == ["0", "0", "0", "2"]
        review.cancel(applied=True)
        receipt.unlink()

        s = stage(3)
        with patch.object(link.history, "save", side_effect=OSError("storage unavailable")):
            try:
                s.apply()
                raise AssertionError("Storage failure must roll back the entire commit")
            except OSError:
                pass
        assert not receipt.exists() and inventory() == before
        assert [o.location.z for o in objects] == [0, 0, 0, 2] and objects[2].location.y == 7
        with patch.object(link, "_build_mesh", side_effect=link.LinkError("REVIT_MESH")):
            result = s.apply()
        assert result["failed"] == 4 and not result["updated"] and not result["created"]
        assert json.loads(receipt.read_text())["results"] == dict.fromkeys(keys, "REVIT_MESH")
        assert inventory() == before
        review.cancel(applied=True)
        receipt.unlink()

        s = stage(4)
        with patch.object(revit_feedback, "deliver", side_effect=PermissionError()):
            assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
        assert not receipt.exists() and not review.active()
        assert bpy.ops.lumora.revit_decide(action="receipt") == {"FINISHED"}
        assert json.loads(receipt.read_text())["results"] == dict.fromkeys(keys, "")
        assert all(obj.location.z == 4 for obj in objects) and inventory() == before
        assert link._publish(pieces(4), doc)["kept"] == 4
        print("PASS · related rollback, stale piece, independent apply, global rollback, all failed, receipt retry")
finally:
    addon.unregister()
