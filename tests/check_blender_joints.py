"""Run the native operator on the existing three-storey continuity example."""

import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Reuse the complete 0.258 workflow, including undo-free replay of the preview.
from check_blender_continuity import (
    ctx,
    folder,
    op,
    resize_panel,
    frame_link,
    frame_panel,
    rebar_panel,
    steel_checks,
)
from lumora_blender import frame_ifc, steel_joints
import bpy

before = frame_link.inspect({"product": "ETABS"})["frame"]
if folder:
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Antes.blend"), copy=True, compress=True)
ctx.scene.lumora_steel.joint_mechanical = True
assert op(action="JOINTS") == {"FINISHED"}
preview = resize_panel.PLAN
print("JOINTS", preview["stop"], preview["changed"], flush=True)
assert len(preview["changed"]) == 24
assert before == frame_link.inspect({"product": "ETABS"})["frame"]
assert op(action="APPLY") == {"FINISHED"}
after = frame_link.inspect({"product": "ETABS"})["frame"]
report = after["columnContinuity"]
assert after["steelReview"]["outside"] == 0
assert sum(r["joint"]["rows"] for r in report) == 48
assert all(r["joint"]["clashes"] == 0 for r in report)
model = frame_panel.solved(ctx)
cages = rebar_panel.collect(ctx.scene, model)
assert sum(len(c.get("devices", ())) for c in cages.values()) == 216
assert sum(1 for c in cages.values() for edge in steel_joints.outlines(c, model["basis"])) == 216 * 28
if folder:
    import csv

    (folder / "Nudos.ifc").write_bytes(frame_ifc.snapshot(model, cages))
    (folder / "Lineas.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(folder / "Controles.csv", "w", encoding="utf-8-sig", newline="") as dst:
        writer = csv.writer(dst, delimiter=";")
        writer.writerow(["Pieza", "Nudo", "Control", "Estado", "Detalle", "Referencia"])
        for r in steel_checks.audit(model, cages)["rows"]:
            writer.writerow(
                [r.get(k, "") for k in ("host", "support", "item", "state", "detail", "source")]
            )
    from math import dist

    with open(folder / "Dispositivos.csv", "w", encoding="utf-8-sig", newline="") as dst:
        writer = csv.writer(dst, delimiter=";")
        writer.writerow(
            ["Pieza de inicio", "Dispositivo preliminar", "Barra (mm)", "Ø exterior (mm)", "Largo (mm)"]
        )
        for n, c in sorted(cages.items()):
            for role, d, points, db in c.get("devices", ()):
                writer.writerow([n, role, db, d, round(dist(*points), 3)])
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Nudos.blend"), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(folder / "Nudos.blend"))
    assert frame_link.inspect({"product": "ETABS"})["frame"]["columnContinuity"] == report
assert op(action="JOINTS") == {"FINISHED"}
assert not resize_panel.PLAN["changed"]
print("PASS · 48 rows, 216 envelopes, confirmed and replayed")
