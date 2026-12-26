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

# Repeating append or commit after a lost receipt must not append or apply twice.
first_mesh = obj.data
send("append", 0, 0, raw)
send("append", 0, 0, raw)
receipt = send("commit", 1, len(raw))
assert receipt["kept"] == 1 and receipt["created"] == 0
assert send("commit", 1, len(raw)) == receipt
assert obj.data == first_mesh and len(bpy.data.collections[r["collection"]].objects) == 1


def push(document, *items):
    return link.receive(dict(format=link.FORMAT, units="m", document=document, elements=list(items)))


def read(document, index=0, offset=0, op="read"):
    return link.read(dict(format=link.FORMAT, units="m", selected=False,
                          batch=dict(document=document, op=op, index=index, bytes=offset, transfer=key)))


# Two independent documents can use identical element IDs.
pair = push("project-a", dict(item, id="a"), dict(item, id="b"))
other = push("project-b", dict(item, id="a"))
assert other["created"] == 1 and other["collection"] != pair["collection"]
collection = bpy.data.collections[pair["collection"]]
a, b = collection.objects
changed = dict(item, id="a", level="Piso 3", properties={"Tipo": "Nuevo"}, revision="rev2",
               vertices=[[2, 0, 0], [2, 1, 0], [2, 0, 1]])
assert push("project-a", changed)["updated"] == 1
assert collection.objects[0] == a and a.location.x == 4 and "Marca" not in a and a["Tipo"] == "Nuevo"
assert collection.objects[1] == b and b["ifc_storey"] == "Piso 2"
assert push("project-a", changed)["kept"] == 1
a.location.y = 8
assert push("project-a", dict(changed, level="Piso 4"))["conflicts"] == 1
assert a.location.y == 8 and a["ifc_storey"] == "Piso 3"
b.data.vertices[0].co.x = 9
assert push("project-a", dict(item, id="b", level="Piso 5"))["conflicts"] == 1
assert b.data.vertices[0].co.x == 9
scene.view_layers[0].update()
packet = read("project-a")
rows = [json.loads(line) for line in base64.b64decode(packet["data"]).splitlines()]
assert packet == read("project-a")
assert next(x for x in rows if x["id"] == "a")["revision"] == "rev2"
assert sum(x["id"] == "a" for x in rows) == 1
failed("REVIT_BUSY", "append", 0, 0, raw)
assert read("project-a", op="close")["closed"] and link._snapshot is None
read("project-b")
link._snapshot.last -= 301
link.expire()
assert link._snapshot is None

# A malformed final row cannot update even the first piece in the stream.
bad = (json.dumps(dict(item, level="Piso 9")) + "\n{bad}\n").encode()
before = state()
send("append", 0, 0, bad)
failed("REVIT_INVALID", "commit", 1, len(bad), b"", 2)
assert state() == before and obj.data == first_mesh and obj["ifc_storey"] == "Piso 2"
print("OK · revisiones, conflictos, separación por proyecto, reintentos y atomicidad")
