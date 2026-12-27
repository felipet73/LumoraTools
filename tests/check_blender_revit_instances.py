"""Six repeated families, a two-sided panel and a partial acceptance."""
from pathlib import Path
import io
import json
import math
import sys
from unittest.mock import patch

import bpy
from mathutils import Vector

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_review as review

doc = "rvt-roof"


def pergola(i):
    angle = math.radians(26 if i < 3 else -64)
    c, s = math.cos(angle), math.sin(angle)
    xyz = [12 + i * 6.0, 18 + (i % 3)*3.1, 23 + (i // 3)*4]
    points = [[xyz[0]+c*x-s*y, xyz[1]+s*x+c*y, xyz[2]+z]
              for x,y,z in [(0,0,0),(4.648,0,0),(4.648,2.743,0),(0,2.743,0),(0,0,2.743)]]
    key = f"revit-roof-{i}"
    native = dict(document=doc, id=key, revision="r1", kind="family", typeId="Pergola Modern",
                  typeRevision="t1", levelId="green", parameters=[], ports=[], start=xyz, axis=[c,s,0], up=[0,0,1])
    return dict(id=key, name="Pergola", properties={"Revit.Id": str(7100+i)}, revision="r1",
                category="IfcFurnishingElement", level="Green Roof Hardscape", native=native,
                vertices=points, faces=[[0,1,2],[0,2,3],[2,1,0],[0,1,4]], color=[30,30,30],
                finishes=[dict(name="Metal",color=[30,30,30]),dict(name="White",color=[255,255,255])],
                faceFinishes=[0,0,1,0], uvs=[0,0,1,0,0,1]*4)


def stage(items):
    data = io.BytesIO(b"".join((json.dumps(p)+"\n").encode() for p in items))
    review.stage(data, len(items), doc)
    return review._session


addon.register()
try:
    scene, wm = bpy.context.scene, bpy.context.window_manager
    scene.unit_settings.scale_length = .01
    items = [pergola(i) for i in range(6)]
    s = stage(items)
    assert s.overview and len(s.samples) == 6
    assert s.extent[0][0] < 1201 and s.extent[1][0] > 4200
    assert len({p[0] for p in s.samples.values()}) == 6
    wm.lm_revit_overlay = False
    decide = bpy.ops.lumora.revit_decide
    decide(action="single")
    assert wm.lm_revit_overlay and not s.overview
    decide(action="all_views")
    assert s.overview
    decide(action="new")
    decide(action="toggle", index=4)
    assert s.total == 5
    with patch.object(link, "_build_mesh", side_effect=link.LinkError("REVIT_MESH")):
        wm.lm_revit_overlay = False
        try:
            bpy.ops.lumora.revit_apply()
        except RuntimeError as error:
            assert "REVIT_MESH" in str(error)
        assert review.active() and s.total == 5 and not link.history.read(scene,doc)
        assert "7100" in s.problem[0] and wm.lm_revit_overlay
    decide(action="skip_error")
    assert s.total == 4 and not s.rows[0].accept
    decide(action="toggle", index=0)
    decide(action="refresh")
    assert review._session.total == 5
    assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
    assert len(link.history.read(scene,doc)) == 5
    s = stage([items[4]])
    decide(action="new")
    assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
    bpy.context.view_layer.update()
    objects = [o for o in scene.objects if o.get(link.DOCUMENT) == doc]
    assert len(objects) == 6
    for obj in objects:
        i = int(obj["Revit.Id"]) - 7100
        assert obj[link.IDENTITY] == items[i]["id"]
        assert len(obj.data.polygons) == 4 and obj.data.polygons[2].material_index == 1
        assert len(obj.data.uv_layers.active.data) == 12
        for poly, face in zip(obj.data.polygons, items[i]["faces"]):
            for vertex, k in zip(poly.vertices, face):
                position = (obj.matrix_world @ obj.data.vertices[vertex].co)*scene.unit_settings.scale_length
                assert (position - Vector(items[i]["vertices"][k])).length < 1e-4
    assert link._publish(items,doc)["kept"] == 6
    print("PASS · six distinct transforms, preview recovery, five plus one, duplicate triangles, face slots and UV")
finally:
    addon.unregister()
