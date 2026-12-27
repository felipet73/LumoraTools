"""Factory-startup only. Reopen the saved target, then resume before publishing."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy

if not bpy.app.background or "--factory-startup" not in sys.argv or bpy.data.filepath:
    raise RuntimeError("Run in a disposable background process with --factory-startup")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_review as review

item = dict(id="revit-p", name="Pieza", category="IfcWall", level="PB", properties={"Marca": "P-02"},
            vertices=[[2, 3, 0], [10, 3, 0], [2, 3, 4], [10, 3, 4]], faces=[[0, 1, 2], [1, 3, 2]],
            color=[10, 20, 30], finishes=[{"name": "A", "color": [10, 20, 30]},
                                        {"name": "B", "color": [40, 50, 60]}], faceFinishes=[0, 1])
raw = (json.dumps(item) + "\n").encode()
packet = dict(document="model", direction="push", selected=False, review=True, total=len(raw),
              count=1, transfer="4" * 32, digest=hashlib.sha256(raw).hexdigest())


def send(op, **options):
    return link.transfer(dict(selected=False, format=link.FORMAT, units="m", batch=dict(packet, op=op, **options)))


def reject_scope():
    try:
        send("status")
        raise AssertionError("wrong destination accepted")
    except link.LinkError as exc:
        assert exc.code == "REVIT_SCOPE"


addon.register()
try:
    with tempfile.TemporaryDirectory() as folder, patch.object(link, "_cache", return_value=Path(folder) / "parts"):
        path = str(Path(folder) / "prueba.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        assert send("begin")["bytes"] == 0
        send("append", index=0, bytes=0, data=base64.b64encode(raw).decode())
        bpy.context.scene.unit_settings.scale_length = .01
        reject_scope()
        bpy.context.scene.unit_settings.scale_length = 1
        bpy.context.scene.name = "Otra"
        reject_scope()
        old_session = link._session_id
        bpy.ops.wm.open_mainfile(filepath=path)
        assert link._session_id != old_session
        assert send("status")["bytes"] == len(raw)
        assert send("commit", index=1, bytes=len(raw))["result"]["pending"]
        assert send("commit", index=1, bytes=len(raw))["result"]["pending"]
        assert not bpy.data.objects.get("Pieza")
        send("close")
        review._session.choose([0], True)
        assert review._session.apply()["created"] == 1
        review.cancel()
        obj = bpy.data.objects["Pieza"]
        assert tuple(obj.location) == (2, 3, 0)
        assert obj["Marca"] == "P-02" and obj.data.polygons[1].material_index == 1
        assert link._publish([item], "model")["kept"] == 1
        obj.data.polygons[1].material_index = 0
        assert link._publish([dict(item, level="Piso 2")], "model")["conflicts"] == 1
        assert sum(o.get(link.IDENTITY) == item["id"] for o in bpy.data.objects) == 1
        print("PASS · saved blend, scene and scale guards, staged review, material conflict and deduplication")
finally:
    addon.unregister()
