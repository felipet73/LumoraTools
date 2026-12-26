"""Run in a disposable Blender process with --background --factory-startup."""
import base64
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_exchange as ex, revit_link as link, revit_review as review
from lumora_blender.link import LinkError

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene = bpy.context.scene
scene.unit_settings.scale_length = .01
doc = "survey-01"
site = dict(location="Obra", name="Quito", crs="UTM84-17S", epsg=32717, definition="UTM",
            origin=[785321.123456, 9978123.654321, 2810.02], x=[0, 1], y=[-1, 0],
            angle=math.pi/2, latitude=-.004, longitude=-1.37, elevation=2810, timeZone=-5,
            projectBase=[1, 2, 3], survey=[20, 12, 7])
png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
digest = hashlib.sha256(base64.b64decode(png)).hexdigest()
pbr = dict(roughness=.4, metallic=.7, opacity=.75, maps={
    kind: dict(hash=digest, scaleX=2, scaleY=3, offsetX=.125, offsetY=-.5, angle=.25, invert=kind == "roughness",
               channel={"roughness":"g", "metallic":"b", "opacity":"alpha"}.get(kind, "color"),
               strength=.5 if kind == "normal" else 1, distance=.125 if kind == "height" else 1)
    for kind in ex.CHANNELS})
piece = dict(id="revit-b", name="Hormigón", category="IfcWall", level="Nivel 1", properties={"Marca": "B"},
             color=[100, 110, 90], finishes=[dict(name="Piedra", color=[100, 110, 90], pbr=pbr)],
             vertices=[[12, -3, 4], [13, -3, 4], [12, -1, 4], [13, -1, 4]],
             faces=[[0, 1, 2], [1, 3, 2]], faceFinishes=[0, 0], revision="1",
             uvs=[0, 0, 1, 0, 0, 1, .25, .5, 1, 1, .25, 1])


def stage(*rows):
    data = io.BytesIO(b"".join((json.dumps(row)+"\n").encode() for row in rows))
    return review.Review(data, len(rows), doc)


def check_export():
    item, = list(link._export(dict(type="lumora.blender.revitTransfer2", selected=True), doc, streaming=True))
    assert item["edited"] is False, item
    assert item["site"] == site
    assert item["images"] == {digest: png} and item["uvs"] == piece["uvs"]
    assert item["finishes"][0]["pbr"]["maps"] == pbr["maps"]
    assert math.dist(item["vertices"][0], [12, -3, 4]) < 1e-5, item["vertices"][0]
    assert ex.shared(site, [12,-3,4]) == (785324.123456, 9978135.654321, 2814.02)


s = stage(dict(piece, id="revit-a", images={digest: png}, site=site), piece)
assert not scene.objects and s.site_changed
s.choose([1], True)
assert s.apply()["created"] == 1
obj, = scene.objects
assert obj[link.IDENTITY] == "revit-b" and ex.read_site(scene, "other") is None
assert obj[link.LOCAL] and obj[link.LOCAL] == link._local_state(obj)
assert len([n for n in obj.active_material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image.packed_file]) == 6
check_export()
with tempfile.TemporaryDirectory() as directory:
    path = str(Path(directory) / "survey.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    obj, = scene.objects
    check_export()
    scene.unit_settings.scale_length = 1
    try:
        ex.read_site(scene, doc)
        raise AssertionError("Accepted a changed Blender unit scale")
    except LinkError as error:
        assert error.code == "REVIT_SITE"
    scene.unit_settings.scale_length = .01
    before = obj.data.as_pointer()
    site = dict(site, origin=[100, 200, 5])
    next_piece = dict(piece, images={digest: png}, site=site)
    s = stage(next_piece)
    assert s.site_changed and s.rows[0].status == "SAME"
    s.apply()
    assert ex.read_site(scene, doc) == site and obj.data.as_pointer() == before
    for bad in [dict(next_piece, uvs=[1]), dict(next_piece, images={digest: "bad!"}),
                dict(next_piece, site=dict(site, x=[1, 0])), dict(next_piece, images={})]:
        try:
            link._publish([bad], doc)
            raise AssertionError("Accepted broken resources")
        except LinkError:
            assert obj.data.as_pointer() == before and ex.read_site(scene, doc) == site
    layer = obj.data.uv_layers.active.data
    layer[0].uv.x = .5
    assert link._local_state(obj) != obj[link.LOCAL]
    layer[0].uv.x = 0
    graph = obj.active_material.node_tree
    next(n for n in graph.nodes if n.type == "MAPPING").inputs["Scale"].default_value.x = 4
    assert link._publish([dict(next_piece, revision="2")], doc)["conflicts"] == 1
    assert obj.data.as_pointer() == before
print("PASS · partial review, packed PBR, UV seams, saved .blend, shared coordinates, site-only update and conflicts")
addon.unregister()
