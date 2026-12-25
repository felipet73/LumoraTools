"""Headless test with the commercial steel sample. All certificates here are synthetic."""

import os
import json
import sys
from copy import deepcopy
from pathlib import Path
import bpy

folder = Path(os.environ["FRAME_DEMO"])
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import cycle_link, metal_space_ui as ui, metal_cycle_compare as vendors
from lumora_blender.link import LinkError

addon.register()
bpy.ops.wm.open_mainfile(filepath=str(folder / "Acero-3D.blend"))
scene = bpy.context.scene
pid = "10000000-0000-4000-8000-000000000001"
file = "20000000-0000-4000-8000-000000000002"


def run(operation, **values):
    return cycle_link.review(dict(operation=operation, projectId=pid, **values))


def fails(req, code):
    try:
        cycle_link.review(req)
    except LinkError as e:
        assert e.code == code, e
    else:
        raise AssertionError(code)


active = run("read")
assert len(active["supports"]) == 4 and not active["bound"]
proofs = []
for key in ("bolt", "sleeve"):
    for i, row in enumerate(active["supports"]):
        block = dict(cycles=6, minKN=0, maxKN=600 if key == "bolt" else 170)
        cite = dict(field="test", page=4, quote="SYNTHETIC", edited=False)
        ref = dict(id=file, digest="f" * 64, name="Prueba.pdf", version=3, kind="test", citations=[cite])
        rec = dict(
            product="DEMO",
            grade="Demo",
            lot=str(i),
            report="Test only",
            evidence=dict(projectId=pid, refs=[ref]),
            protocol="Synthetic",
            slipMM=0.1,
            slipLimitMM=0.4,
            designKN=900,
            residualKN=850,
            demand=[block],
            test=[dict(block, cycles=3 if i == 1 else 6)],
        )
        rec.update(row["expected"][key])
        if key == "bolt":
            rec["freeMM"] = 520
        else:
            rec["requiredGrade"] = "Demo"
        proofs.append(
            dict(
                component=key,
                supports=[dict(name=row["name"], detail=row["detail"])],
                record=rec,
                requiredProtocol="Synthetic",
                demandSource="Test",
            )
        )
payload = dict(changes=proofs, project=active["project"], revision=active["revision"])
scene_old = scene[ui.KEY]
# Exercise the vendor path on the same scene before applying any data.
offers = []
picks = []
for key in ("bolt", "sleeve"):
    for supplier in ("A", "B"):
        items = [p for p in proofs if p["component"] == key]
        item = deepcopy(items[0])
        item["supports"] = [p["supports"][0] for p in items]
        rec = item["record"]
        rec.update(manufacturer=supplier, testedManufacturer=supplier, testedProduct=rec["product"])
        rec["evidence"]["refs"] = [
            dict(ref, kind=kind, citations=[dict(cite, field=k) for k in sorted(fields)])
            for kind, fields in (("sheet", vendors.SHEET | {"designKN"}), ("test", vendors.TEST))
        ]
        if supplier == "A":
            rec["test"][0]["cycles"] = 1
        else:
            picks.extend(
                dict(name=d["name"], component=key, candidate=len(offers)) for d in item["supports"]
            )
        offers.append(item)
compare = dict(payload, changes=offers)
groups = run("compare", **compare)["groups"]
assert len(groups) == 8 and all(
    g["options"][0]["issues"] and not g["options"][1]["issues"] for g in groups
), groups
assert scene[ui.KEY] == scene_old
badpick = dict(projectId=pid, operation="preview", picks=[dict(picks[0], candidate=0)], **compare)
fails(badpick, "CYCLE_INPUT")
chosen = run("preview", picks=picks, **compare)
assert all(r["bolt"]["manufacturer"] == r["sleeve"]["manufacturer"] == "B" for r in chosen["checks"])
assert scene[ui.KEY] == scene_old
print("OK · dos fabricantes · cuatro apoyos · bloqueo de alternativa insuficiente")
preview = run("preview", **payload)
assert preview["checks"][1]["sleeve"]["failed"] == [1]
assert not preview["checks"][0]["bolt"]["issues"]
req = dict(projectId=pid, operation="apply", proof=preview["proof"], confirmed=True, **payload)
wrong = deepcopy(req)
wrong["changes"][0]["record"]["designKN"] = 500
fails(wrong, "CYCLE_STALE")
fails(dict(req, revision="other"), "CYCLE_STALE")
fails(dict(req, confirmed=False), "CYCLE_STALE")
assert scene[ui.KEY] == scene_old
result = run("apply", picks=picks, proof=chosen["proof"], confirmed=True, **compare)["space"]
assert result["revision"] != active["revision"] and len(result["shared"]["local"]) == 4
assert result["bases"][0]["transfer"]["audit"]["cycles"]["bolt"]["sources"][0]["pages"] == [4]
fails(req, "CYCLE_STALE")
fails(dict(operation="read", projectId=file), "CYCLE_PROJECT")
output = Path(os.environ["FRAME_CLOUD_TEST"]) / "cycle-test.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(output))
assert run("read")["bound"]
assert all(r["bolt"]["manufacturer"] == r["sleeve"]["manufacturer"] == "B" for r in run("read")["supports"])
assert bpy.ops.lumora.cycles_template(filepath=str(output.with_suffix(".json")), include_records=True) == {
    "FINISHED"
}
saved = json.loads(output.with_suffix(".json").read_text())
assert saved["supports"][active["supports"][0]["name"]]["bolt"]["evidence"]["refs"][0]["id"] == file
print("OK · LumoraCloud · cuatro apoyos · ocho componentes · recálculo y persistencia")
