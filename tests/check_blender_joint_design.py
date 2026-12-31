"""Packaged Blender, detached trial, confirmation, saved file and IFC round trip."""

import json
import os
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
if filename := os.environ.get("FRAME_JOINTS"):
    import lumora_blender

    lumora_blender.register()
    bpy.ops.wm.open_mainfile(filepath=filename)
else:
    import check_blender_joints
from lumora_blender import frame_link, frame_panel, frame_ifc, rebar_panel, steel_checks, resize_panel
from lumora_blender.link import LinkError
from test_joint_design import PROJECT, CONTEXT, RULES, documents

ctx = bpy.context
action = frame_link.HANDLERS["jointCatalog"]
source = dict(projectId=PROJECT, contextId=CONTEXT)
before = action(dict(source, operation="read"))
files = documents()
if evidence := os.environ.get("FRAME_JOINT_FILES"):
    files = json.loads(Path(evidence).read_text(encoding="utf-8"))
payload = dict(source, revision=before["revision"], files=files, rules=RULES)
market = any(f["kind"] == "market" for f in files)
if market:
    from datetime import date, timedelta

    payload["terms"] = dict(
        order=date.today().isoformat(), need=(date.today() + timedelta(days=8)).isoformat(), priority="cost"
    )
original = ctx.scene[frame_panel.KEY]
trial = action(dict(payload, operation="design"))
while "turn" in trial:
    print(trial["progress"], flush=True)
    request = dict(source, revision=before["revision"], operation="step", turn=trial["turn"])
    trial = action(request)
assert ctx.scene[frame_panel.KEY] == original and resize_panel.PLAN["changed"], trial.get("blocked")
assert trial["summary"]["pending"] == 27
commit = dict(payload, operation="confirmDesign", proof=trial["proof"])


def stale(request):
    try:
        action(request)
    except LinkError as exc:
        assert exc.code == "JOINT_STALE", exc.code
    else:
        raise AssertionError("stale proposal accepted")


stale(request)
stale(dict(commit, rules=dict(RULES, ciclos=45)))
stale(dict(commit, proof="bogus"))
if market:
    stale(dict(commit, terms=dict(payload["terms"], priority="speed")))
    supply = trial["review"]["supply"]
    assert supply["cents"] == 65250 and supply["quantity"] == 216
    assert all(len([o for o in line["offers"] if o["units"]]) == 2 for line in supply["lines"])
assert action(commit) == trial
stale(commit)
if folder := os.environ.get("FRAME_DEMO"):
    example_file = Path(folder) / "Comercial.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(example_file), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(example_file))
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    report = steel_checks.audit(model, cages)
    assert report["summary"] == trial["summary"]
    (Path(folder) / "Comercial.ifc").write_bytes(frame_ifc.snapshot(model, cages))
    (Path(folder) / "Resultado.json").write_text(
        json.dumps(trial, ensure_ascii=False, indent=2), encoding="utf-8"
    )
updated = action(dict(source, operation="read"))
assert updated["linked"] and updated["count"] == before["count"] == 216
assert len(updated["sources"]) == len(files) and updated["sources"][0]["extraction"]["reviewed"]
assert updated["review"] == trial["review"]
if market:
    demand = updated["procurement"]
    assert sum(line["quantity"] for line in demand["lines"]) == 216
    assert "offers" not in str(demand) and "cents" not in str(demand)
    if folder:
        (Path(folder) / "MRP.json").write_text(json.dumps(demand), encoding="utf-8")
    assert updated["terms"] == payload["terms"]
    assert updated["sources"][-1]["source"]["shelf"] == files[-1]["source"]["shelf"]
    # New delivery priorities can change the allocation without replacing any geometry.
    originalObjects = {x.as_pointer() for x in ctx.scene.objects}
    from uuid import uuid4

    bids = [
        dict(
            quoteId=str(uuid4()),
            supplierId=str(uuid4()),
            version=2,
            days=days,
            capacity=cap,
            minimum=1,
            taxBp=0,
            freight=0,
            orderMin=0,
            tiers=[],
            cents=cents,
            until="2027-01-03",
        )
        for days, cap, cents in [(5, 40, 250), (2, 60, 350), (8, 60, 100)]
    ]
    book = dict(
        pricing=2,
        today="2027-01-01",
        need=demand["need"],
        rows=[
            dict(part=p, gap=60 if p["quantity"] == 120 else 0, bids=bids if p["quantity"] == 120 else [])
            for p in demand["lines"]
        ],
    )
    live = dict(
        source,
        operation="quotes",
        revision=updated["revision"],
        modelId=demand["modelId"],
        modelRevision=demand["revision"],
        order=book["today"],
        book=book,
    )
    assert updated["quoteVersion"] == 4
    assert action(dict(live, priority="cost"))["cents"] == 17000
    assert action(dict(live, priority="speed"))["cents"] == 21000
    bids[0].update(minimum=30, freight=750, taxBp=1500, tiers=[dict(bp=1000, **{"from": 40})])
    bids[1].update(freight=500, taxBp=1500, tiers=[dict(bp=500, **{"from": 20})])
    placed = action(dict(live, priority="cost"))
    assert (placed["base"], placed["discount"], placed["vat"], placed["shipping"], placed["cents"]) == (
        17000,
        1350,
        2348,
        1250,
        19248,
    )
    print("PASS · delivered bids · 60 units · USD 192.48")
    book.update(pricing=3, advance=0)
    scheduled = next(r for r in book["rows"] if r["gap"])
    scheduled.update(
        windows=[dict(date="2027-01-03", units=20), dict(date="2027-01-07", units=40)],
        bids=[dict(bids[1], staged=True, minimum=1, taxBp=0, tiers=[], freight=500)],
    )
    split = action(dict(live, priority="cost"))
    assert [x["units"] for x in split["picks"]] == [20, 40] and split["shipping"] == 1000
    book["advance"] = 4
    joined = action(dict(live, priority="cost"))
    assert (
        joined["picks"][0]["arrival"] == "2027-01-03"
        and joined["units"] == 60
        and joined["shipping"] == 500
    )
    print("PASS · weekly shipments · two deliveries vs one · 60 units")
    book.update(pricing=4, storage=dict(daily=100, limits=[dict(date=book["today"], free=40)]))
    stored = action(dict(live, priority="cost"))
    assert (
        stored["unitDays"] == 160
        and stored["storageCents"] == 160
        and stored["cents"] == joined["cents"] + 160
    )
    book["storage"]["limits"][0]["free"] = 39
    restricted = action(dict(live, priority="cost"))
    assert (
        restricted["spaceLimited"] and restricted["cents"] == split["cents"] and restricted["unitDays"] == 0
    )
    print("PASS · warehouse · 40 slots vs 39 · 160 unit-days")
    again = dict(payload, revision=updated["revision"], terms=dict(payload["terms"], priority="speed"))
    another = action(dict(again, operation="design"))
    while "turn" in another:
        another = action(dict(source, revision=updated["revision"], operation="step", turn=another["turn"]))
    assert not another["design"]["changed"] and another["review"]["supply"]["cents"] == 75600
    assert action(dict(again, operation="confirmDesign", proof=another["proof"])) == another
    assert action(dict(source, operation="read"))["procurement"] == demand
    assert originalObjects == {x.as_pointer() for x in ctx.scene.objects}
    print("PASS · price USD 652.50 · speed USD 756.00 · no duplicate objects")
assert [g["length"] for g in updated["review"]["groups"]] == [90, 13, 16]
print("PASS · commercial joint design · 216 devices · 27 reviews · no new failures")
