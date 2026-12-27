"""Run in a disposable Blender process with --background --factory-startup."""
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy
from mathutils import Vector

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_review as review, revit_mesh

doc = "revit-mesh-repair"


def part(key, faces):
    return dict(id=key, name="Panel", revision="rev1", level="PB", category="IfcPlate",
                vertices=[[10, 20, 1], [11, 20, 1], [12, 20, 1], [10, 22, 1],
                          [11, 20, 1], [600, 300, 1]],
                color=[30, 30, 30], properties={"Revit.Id": key[-1], "Marca": "A"},
                finishes=[dict(name="A", color=[30, 30, 30]), dict(name="B", color=[20, 60, 80])],
                faces=faces, faceFinishes=[i % 2 for i in range(len(faces))],
                uvs=[k / 8 for k in range(6 * len(faces))])


def stage(rows):
    data = io.BytesIO(b"".join((json.dumps(p)+"\n").encode() for p in rows))
    review.stage(data, len(rows), doc)
    session = review._session
    session.ticket = ticket
    session.choose(range(len(rows)), True)
    return session


def geometry():
    return [obj for obj in bpy.context.scene.objects if obj.get(link.DOCUMENT) == doc]


addon.register()
try:
    with tempfile.TemporaryDirectory() as root:
        ticket = Path(root) / ("model." + "a"*32 + ".sent")
        ticket.touch()
        receipt = ticket.with_suffix(".applied")
        scene = bpy.context.scene
        scene.unit_settings.scale_length = .01
        # Collinear corners, coincident points with different indices,
        # two opposite sides with different UVs, one valid thin panel.
        mixed = part("revit-1", [[0, 1, 2], [1, 3, 0], [3, 1, 0], [1, 4, 3]])
        broken = part("revit-2", [[0, 1, 2], [1, 4, 3]])
        thin = part("revit-3", [[0, 1, 3]])
        thin["vertices"][3][1] = 20.0000001
        original = deepcopy(mixed)
        session = stage([mixed, broken, thin])
        assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
        assert session.report.repaired == {"revit-1": (2, 1, 3)}
        data = json.loads(receipt.read_text())
        assert data["results"] == {"revit-1": "", "revit-2": "REVIT_MESH", "revit-3": ""}
        assert data["repaired"] == ["revit-1"] and len(geometry()) == 2
        assert "Mallas reparadas 1" in review._last_result["summary"]
        obj = next(obj for obj in geometry() if obj[link.IDENTITY] == "revit-1")
        assert tuple(obj.location) == (1000, 2000, 100)
        assert obj[link.REMOTE] == link.fingerprint(mixed) and obj["Marca"] == "A"
        assert [f.material_index for f in obj.data.polygons] == [1, 0]
        assert [n for uv in obj.data.uv_layers.active.data for n in uv.uv] == mixed["uvs"][6:18]
        assert obj.data.polygons[0].normal.dot(obj.data.polygons[1].normal) < -.999
        for face, indices in zip(obj.data.polygons, mixed["faces"][1:3]):
            for v, src in zip(face.vertices, indices):
                xyz = (obj.matrix_world @ obj.data.vertices[v].co) * scene.unit_settings.scale_length
                assert (xyz - Vector(mixed["vertices"][src])).length < 1e-5
        before = obj.data.as_pointer()
        # Replaying the original input must keep the repaired mesh, even
        # though its vertex and face counts differ from the source.
        assert link._publish([mixed, thin], doc)["kept"] == 2
        assert mixed == original and obj.data.as_pointer() == before

        receipt.unlink()
        bad_update = dict(broken, id="revit-1", revision="rev2")
        corrected = dict(mixed, id="revit-2", revision="rev2")
        session = stage([bad_update, corrected])
        result = session.apply()
        assert (result["created"], result["updated"], result["repaired"], result["failed"]) == (1, 0, 1, 1)
        assert obj.data.as_pointer() == before and obj[link.REVISION] == "rev1"
        assert len(geometry()) == 3 and len(link.history.read(scene, doc)) == 3
        review.cancel(applied=True)

        # A transient builder failure gets one clean rebuild. Persistent
        # failure must leave no temporary datablocks and no success receipt.
        build = link._build_mesh
        calls = []

        def transient(mesh, item, scale):
            calls.append(mesh.name)
            if len(calls) == 1:
                mesh.from_pydata([(0, 0, 0)], [], [])
                raise RuntimeError("interrupted first attempt")
            return build(mesh, item, scale)

        stable = dict(thin, id="revit-1", revision="rev3")
        with patch.object(link, "_build_mesh", transient):
            result = link._publish([stable], doc)
        assert len(calls) == 2 and result["updated"] == result["repaired"] == 1
        assert len(geometry()) == 3 and obj[link.REVISION] == "rev3"
        count = len(bpy.data.meshes)
        with patch.object(link, "_build_mesh", side_effect=RuntimeError("invalid")) as mock:
            report = link.revit_feedback.Report(ticket)
            result = link._publish([mixed], doc, report=report)
        assert mock.call_count == 2 and len(bpy.data.meshes) == count
        assert result["repaired"] == 0 and report.failed == {"revit-1": "REVIT_MESH"}
        assert obj[link.REVISION] == "rev3"

        try:
            revit_mesh.rebuild(mixed, 5)
            raise AssertionError("exceeded repair vertex budget")
        except link.LinkError as ex:
            assert ex.code == "REVIT_PIECE_LIMIT"
        print("PASS · repaired and unrecoverable triangles, winding, UV, slots, tiny faces, rollback, idempotency")
finally:
    addon.unregister()
