"""Run in Blender with --factory-startup --python-exit-code 1."""

import base64
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import revit_link as link

key = "a" * 32
scene = bpy.context.scene
item = dict(
    id="uno",
    name="Puerta",
    category="IfcDoor",
    level="Piso 2",
    color=[30, 50, 100],
    properties={"Marca": "Cubierta Ø"},
    vertices=[[1, 0, 0], [1, 1, 0], [1, 0, 1]],
    faces=[[0, 1, 2]],
)
raw = (json.dumps(item, ensure_ascii=False) + "\n").encode()


def send(op, index, size, data=b"", count=1, transfer=key):
    return link.batch(
        dict(
            format=link.FORMAT,
            units="m",
            batch=dict(
                op=op,
                index=index,
                bytes=size,
                transfer=transfer,
                count=count,
                data=base64.b64encode(data).decode(),
            ),
        )
    )


def failed(code, *args):
    try:
        send(*args)
        raise AssertionError("Accepted invalid batch")
    except link.LinkError as exc:
        assert exc.code == code, exc.code


def state():
    return tuple(len(getattr(bpy.data, k)) for k in ("collections", "meshes", "objects", "materials"))


before = state()
send("append", 0, 0, raw)
failed("REVIT_BUSY", "append", 0, 0, raw, 1, "b" * 32)
failed("REVIT_SEQUENCE", "append", 2, len(raw), raw)
send("append", 0, 0, raw)
failed("REVIT_SEQUENCE", "commit", 1, len(raw), b"", 2)
send("append", 0, 0, raw * 2)
failed("REVIT_DUPLICATE", "commit", 1, len(raw) * 2, b"", 2)
send("append", 0, 0, raw)
scene.unit_settings.scale_length = 0.5
failed("REVIT_SEQUENCE", "commit", 1, len(raw))
send("append", 0, 0, raw)
send("abort", 1, len(raw))
failed("REVIT_SEQUENCE", "commit", 1, len(raw))
send("append", 0, 0, raw)
link._transfer["last"] -= 301
link.expire()
assert link._transfer is None and state() == before
for j, i in enumerate(range(0, len(raw), 7)):
    assert send("append", j, i, raw[i : i + 7])["bytes"] == min(i + 7, len(raw))
assert state() == before
r = send("commit", j + 1, len(raw))
assert r["count"] == 1 and link._transfer is None
obj = bpy.data.collections[r["collection"]].objects[0]
assert obj["Marca"] == "Cubierta Ø" and obj["ifc_storey"] == "Piso 2" and obj.location.x == 2
assert obj.select_get()
print("OK · lotes de Revit")
