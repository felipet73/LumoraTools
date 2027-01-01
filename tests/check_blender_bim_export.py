"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_export.py"""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import scene


class EmptyBonsai:
    def by_type(self, kind):
        assert kind == "IfcElement"
        return []


scene._bonsai_file = lambda: (None, EmptyBonsai())
cube = bpy.context.active_object
cube.name = "Muro Norte"
cube["Codigo"] = 71
bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
bpy.context.active_object.name = "Mesa"
data = scene.ifc_bytes()
assert b"IFCWALL(" in data and b"IFCFURNITURE(" in data and b"Codigo" in data
bpy.context.active_object["Nivel"] = "Planta alta"
bpy.context.active_object["ifc_class"] = "IfcFurnishingElement"
glb = scene._glb_bytes()
assert len(glb) == int.from_bytes(glb[8:12], "little") and len(glb) % 4 == 0
assert "lumoraClass" not in cube
doc = json.loads(glb[20:20 + int.from_bytes(glb[12:16], "little")])
nodes = [node for node in doc["nodes"] if "mesh" in node]
assert len(nodes) == 2 and any(n.get("extras", {}).get("Codigo") == 71 for n in nodes)
by_name = {n["name"]: n["extras"] for n in nodes}
assert by_name["Muro Norte"]["lumoraClass"] == "IfcWall"
assert by_name["Muro Norte"]["lumoraLevel"] == cube.users_collection[0].name
assert by_name["Mesa"]["lumoraClass"] == "IfcFurnishingElement"
assert by_name["Mesa"]["lumoraLevel"] == "Planta alta"
import hashlib
from uuid import uuid4

transfer = {"transferId": str(uuid4())}
# Seek over a sparse region to test a distant offset without reading a gigabyte.
block = scene.glb_transfer.BLOCK
assert scene.glb_transfer.LIMIT == 4095 * 1024 * 1024
far = 256 * block
class LargeSnapshot:
    def __len__(self):
        return 2 ** 32 - 8


try:
    scene._json_chunk(LargeSnapshot(), 0, {"extras": {"GlobalId": "test"}}, output=True)
except scene.LinkError as exc:
    assert exc.code == "INTERIOR_CHUNK_LIMIT"
else:
    raise AssertionError("Unsigned length overflow after BIM enrichment")
def oversized(*, output):
    output.seek(scene.glb_transfer.LIMIT)
    output.write(b"X")


try:
    scene.glb_transfer.start(transfer, "test.blend", oversized)
except scene.LinkError as exc:
    assert exc.code == "INTERIOR_CHUNK_LIMIT"
else:
    raise AssertionError("Oversized transfer accepted")
import tempfile
import time
with tempfile.TemporaryFile() as file:
    file.seek(far)
    file.write(b"test")
    key = transfer["transferId"]
    info = {"size": far + 4, "digest": "fixture"}
    scene.glb_transfer._snapshots[key] = (file, info, time.monotonic() + 30)
    try:
        assert scene.glb_transfer.part({**transfer, "index": 256, "digest": "fixture"})["binary"] == b"test"
    finally:
        scene.glb_transfer.release(transfer)
try:
    scene.glb_transfer.BLOCK = 256
    meta = scene.HANDLERS["glbStart"](transfer)
    assert meta["size"] > 512
    cube.name = "Otra versión"
    assert scene.HANDLERS["glbStart"](transfer) == meta
    content = []
    for index in range((meta["size"] + 255) // 256):
        msg = {**transfer, "digest": meta["digest"], "index": index}
        result = scene.HANDLERS["glbPart"](msg)
        assert result == scene.HANDLERS["glbPart"](msg)
        assert hashlib.sha256(result["binary"]).hexdigest() == result["digest"]
        content.append(result["binary"])
    received = b"".join(content)
    assert len(received) == meta["size"] and hashlib.sha256(received).hexdigest() == meta["digest"]
    assert b"Muro Norte" in received and b"lumoraClass" in received
    for bad, code in [({"index": -1}, "BAD_REQUEST"), ({"digest": "changed"}, "GLB_SNAPSHOT_CHANGED")]:
        try:
            scene.HANDLERS["glbPart"]({**msg, **bad})
        except scene.LinkError as exc:
            assert exc.code == code
        else:
            raise AssertionError("Invalid block accepted")
    scene.HANDLERS["glbRelease"](transfer)
    try:
        scene.HANDLERS["glbPart"](msg)
    except scene.LinkError as exc:
        assert exc.code == "GLB_SNAPSHOT_EXPIRED"
    else:
        raise AssertionError("Released snapshot still available")
finally:
    scene.glb_transfer.BLOCK = block
    scene.glb_transfer.clear()
legacy = scene.export({"format": "glb"})
assert "base64" in legacy and "binary" not in legacy
limit = scene.model_files.MAX_BYTES
try:
    scene.model_files.MAX_BYTES = 1
    payload = {"format": "glb", "transfer": "interior-glb-v1"}
    binary = scene.export(payload)
    assert binary["binary"].startswith(b"glTF") and "base64" not in binary
    for msg in ({"format": "glb"}, {**payload, "selected": True}):
        try:
            scene.export(msg)
        except scene.LinkError as exc:
            assert exc.code == "FILE_TOO_LARGE"
        else:
            raise AssertionError("Only Interiorismo may exceed the legacy limit")
finally:
    scene.model_files.MAX_BYTES = limit
# Exercise the actual add-on with small boundaries so the sample crosses
# multiple room exports and the same resumable link as large buildings.
from lumora_blender import glb_spatial as spatial
import struct
cube.name = "Muro Norte"
objs = [obj for obj in bpy.context.visible_objects if obj.type == "MESH"]
assert len(objs)==2
saved = [(obj,obj.select_get(),obj.matrix_world.copy()) for obj in objs]
active = bpy.context.view_layer.objects.active
objs[0]["Habitación"]="Sala"
objs[1]["Room"]="Estudio"
original_target = spatial.TARGET
spatial.TARGET = 128
scene.glb_transfer.BLOCK = 512
msg = {"transferId":str(uuid4()),"spatialVersion":1}
try:
    info = scene.HANDLERS["glbStart"](msg)
    assert info["zones"]==2 and info["name"].endswith(".lglb")
    assert scene.HANDLERS["glbStart"](msg)==info
    payload=b"".join(scene.HANDLERS["glbPart"]({**msg,"index":i,"digest":info["digest"]})["binary"]
                      for i in range((info["size"]+511)//512))
    assert hashlib.sha256(payload).hexdigest()==info["digest"]
    assert struct.unpack_from("<4sIQII",payload)==(b"LGLB",1,len(payload),2,0)
    start=40
    found={}
    total=0
    for i in range(2):
        length, binary=struct.unpack_from("<II",payload,24+i*8)
        data=json.loads(payload[start:start+length])
        total+=binary
        start+=length
        nodes=[v for v in data["nodes"] if "mesh" in v]
        assert len(nodes)==1, nodes
        node=nodes[0]
        props=node["extras"]
        assert props["GlobalId"]==by_name[node["name"]]["GlobalId"]
        assert props["lumoraLevel"]==by_name[node["name"]]["lumoraLevel"]
        found[node["name"]]=props["lumoraRoom"]
    assert start+total==len(payload) and set(found.values())=={"Sala","Estudio"}
    assert bpy.context.view_layer.objects.active==active
    assert all(obj.select_get()==sel and obj.matrix_world==matrix for obj,sel,matrix in saved)
    print("PASS spatial GLB", info["zones"], "members",found)
finally:
    scene.HANDLERS["glbRelease"](msg)
    spatial.TARGET=original_target
    scene.glb_transfer.BLOCK=block

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
try:
    scene.ifc_bytes()
except scene.LinkError as exc:
    assert exc.code == "NO_ELEMENTS"
else:
    raise AssertionError("Empty IFC exported")
print("PASS empty Bonsai, two Blender meshes, IFC and GLB properties")
