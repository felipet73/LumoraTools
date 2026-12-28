"""Blender --background --factory-startup --python-exit-code 1 -P this_file."""
import io
import json
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_review as review
from lumora_blender.revit_progress import Progress

doc = "test-revit-progress"
size = 300


def stage(z, omitted=0):
    rows = [dict(id=f"revit-{i}", name=f"Pieza {i}", category="IfcBeam", level="PB",
                 vertices=[[i, 0, z], [i+1, 0, z], [i, 1, z]], faces=[[0, 1, 2]],
                 color=[40, 100, 150], revision=str(z), properties={"Revit.Id": str(6000+i)})
            for i in range(size)]
    file = io.BytesIO(b"".join((json.dumps(p)+"\n").encode() for p in rows))
    review.stage(file, size, doc, omitted=omitted)
    session = review._session
    session.choose(range(size), True)
    session.ticket = ticket
    return session


def inventory():
    return tuple(len(k) for k in (bpy.data.collections, bpy.data.objects, bpy.data.meshes, bpy.data.materials))


def interrupt(session, target):
    job = review._progress = Progress(session)
    before = inventory()
    original = link.history.read(session.scene, doc)
    while job.advance() is None:
        if job.phase == target and (job.done or target == "save"):
            if job.key is not None:
                assert job.numbers[job.key] == str(6000 + job.done)
            review._stop_progress()
            break
    else:
        raise AssertionError("No rollback checkpoint")
    assert not review.applying() and session is review._session and session.total == size
    assert inventory() == before and not receipt.exists() and not session.file.closed
    assert link.history.read(session.scene, doc) == original


addon.register()
try:
    with tempfile.TemporaryDirectory() as root:
        ticket = Path(root) / ("model." + "a"*32 + ".sent")
        ticket.touch()
        receipt = ticket.with_suffix(".applied")
        scene = bpy.context.scene
        session = stage(0)
        for stage_name in ("mesh", "install", "save"):
            interrupt(session, stage_name)
        job = Progress(session)
        stages = {job.phase: job.done}
        while (result := job.advance()) is None:
            assert job.done >= stages.get(job.phase, 0)
            stages[job.phase] = job.done
            assert not receipt.exists() and not link.history.read(scene, doc)
        job.close()
        assert list(stages) == ["check", "validate", "mesh", "install", "save"]
        assert result["created"] == size and len(json.loads(receipt.read_text())["results"]) == size
        review.cancel(applied=True)
        receipt.unlink()
        before = [scene.objects[f"Pieza {i}"].data.as_pointer() for i in range(size)]
        session = stage(1, omitted=7)
        interrupt(session, "install")
        assert [scene.objects[f"Pieza {i}"].data.as_pointer() for i in range(size)] == before
        assert all(scene.objects[f"Pieza {i}"].location.z == 0 for i in range(size))
        session.choose([0], False)
        assert bpy.ops.lumora.revit_apply() == {"FINISHED"}
        summary = review._last_result
        assert summary["counts"] == ["Registros recibidos · 300", "Marcados · 299",
                                     "Sin marcar · 1", "Fallidas en Revit · 7"]
        assert "Actualizados 299" in summary["summary"] and "Pendientes 0" in summary["summary"]
        assert len([o for o in scene.objects if o.get(link.DOCUMENT) == doc]) == size
        assert len(json.loads(receipt.read_text())["results"]) == size - 1
        print("PASS · staged progress, mesh and installation rollback, unpublished history, retry, counts")
finally:
    addon.unregister()
