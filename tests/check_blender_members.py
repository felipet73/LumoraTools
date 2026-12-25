"""Use the two fixtures produced by dotnet run --project structures/Tests."""

import json
import os
from pathlib import Path
import sys
import bpy

folder = Path(os.environ["MEMBER_DEMO"])
sys.path.insert(0, os.getenv("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import metal_space_ui as ui

addon.register()
ctx = bpy.context
ctx.scene.unit_settings.scale_length = 0.001
ctx.scene.cursor.location = (1000, 2000, 0)
confirmed = None
peer = peer_request = None
for source in ("Tekla", "ETABS"):
    local = source == "ETABS"
    path = folder / (source + ".json")
    assert bpy.ops.lumora.members_in(filepath=str(path), local=local) == {"FINISHED"}
    assert len(ctx.selected_objects) == 2
    col = next(o for o in ctx.selected_objects if o["Identificador"] == "A1")
    axis = next(o for o in ctx.selected_objects if o["Identificador"] == "B2")
    assert len(axis.data.edges) == 1 and len(axis.data.vertices) == 2
    assert col["Origen"] == source
    bars, _ = ui.read(ctx.scene, [col.name])
    assert bars[0]["section"] == [580, 320, 20, 26] and bars[0]["web"] == 0
    assert bars[0]["a"] == ([1000, 2000, 0] if local else [0, 0, 0])
    axis.select_set(False)
    col.location.z += 500
    back = folder / (source + "-subset.json")
    assert bpy.ops.lumora.members_out(filepath=str(back)) == {"FINISHED"}
    from lumora_blender.member_exchange import packet

    assert json.loads(back.read_text())["members"] == packet(json.loads(path.read_text()))["members"][:1]
    from lumora_blender import member_sync as sync
    from lumora_blender.link import LinkError
    from copy import deepcopy

    def fails(action, reason):
        try:
            action()
        except LinkError as error:
            assert error.code == reason, error
        else:
            raise AssertionError(reason)

    data = json.loads(path.read_text())
    request = dict(packet=data, scope=("a" if local else "b") * 64)
    review = sync.stage(request)
    assert [r["state"] for r in review["rows"]] == ["new", "new"]
    selection = dict(ids=["A1", "B2"], revision=review["revision"])
    report = sync.pull(selection)
    assert all(r["state"] == "same" for r in report["rows"])
    fails(lambda: sync.pull(selection), "MEMBER_STALE")
    selection.update(ids=["A1"], revision=report["revision"])
    live = next(x for x in ctx.selected_objects if x["Identificador"] == "A1")
    live["BIM"] = "Preservar"
    live.lock_location[0] = True
    fails(lambda: sync.move(dict(selection, delta=[0, 0, 100])), "MEMBER_LOCKED")
    live.lock_location[0] = False
    report = sync.move(dict(selection, delta=[0, 0, 100]))
    assert report["rows"][0]["state"] == "outgoing"
    selection.update(revision=report["revision"])
    updated = sync.fetch(selection)
    assert abs(updated["members"][0]["start"][2] - 100) < 0.01
    incoming = deepcopy(request)
    for key in ("start", "end"):
        incoming["packet"]["members"][0][key][2] += 200
    report = sync.stage(incoming)
    assert report["rows"][0]["state"] == "conflict"
    selection.update(revision=report["revision"])
    fails(lambda: sync.pull(selection), "MEMBER_SELECTION")
    fails(lambda: sync.fetch(selection), "MEMBER_SELECTION")
    result = sync.pull(dict(selection, overwrite=True))
    assert live["BIM"] == "Preservar" and result["rows"][0]["state"] == "same"
    assert abs(live.location.z - 1800) < 0.1
    assert sync.stage(request)["rows"][0]["state"] == "incoming"
    if local:
        for ob in ctx.selected_objects:
            ob.select_set(False)
        live.location.x += 500
        live.select_set(True)
        peer.select_set(True)
        ctx.view_layer.objects.active = live
        assert bpy.ops.lumora.copy_member_axis() == {"FINISHED"}
        assert abs(peer.location.x - 1500) < 0.01
        peer.location.x -= 500
        peer.data.vertices[0].co.x += 0.5
        assert sync.stage(peer_request)["rows"][0]["state"] == "blocked"
        sync.stage(request)
    else:
        peer, peer_request = live, request
    if local:
        live.data.vertices[0].co.x += 0.5
        assert sync.review({})["rows"][0]["state"] == "blocked"
    sync.reset()
    fails(lambda: sync.review({}), "MEMBER_SESSION")
    batch = deepcopy(data)
    donor = dict(batch["members"][0], id="C3", profile="I 500", material="A36", section=[500, 280, 15, 22])
    batch["members"].append(donor)
    terms = [dict(combo="U1", caseName="D", factor=1.2)]
    req = dict(packet=batch, scope=("c" if local else "d") * 64, terms=terms if not local else [])
    result = sync.stage(req)

    def edit(func, **opts):
        global result
        result = func(dict(revision=result["revision"], **opts))

    edit(sync.pull, ids=["A1", "C3"])
    sample = dict(id="C3", caseName="U1", step="1", station=0.5, values=[-3, 1, 2, None, 4, 5])
    opts = dict(operation="preview", revision=result["revision"], ids=["C3"], samples=[sample])
    preview = sync.results(opts)
    assert preview["items"][0]["values"] == sample["values"]
    for changed in (dict(sample, station=1.1), dict(sample, values=[True] * 6), dict(sample, id="B1")):
        fails(lambda: sync.results(dict(opts, samples=[changed])), "MEMBER_RESULTS")
    fails(lambda: sync.results(dict(opts, samples=[sample, sample])), "MEMBER_RESULTS")
    save = dict(opts, operation="save", proof=preview["proof"])
    fails(lambda: sync.results(dict(save, samples=[dict(sample, station=0.3)])), "MEMBER_STALE")
    sync.results(save)
    fails(lambda: sync.results(save), "MEMBER_STALE")
    view = sync.results(dict(opts, operation="read"))
    assert any(r["host"] == source and r["values"] == sample["values"] for r in view["items"])
    if local:
        # Tekla changed the factor after the first snapshot. Do not show stale forces.
        assert {r["host"] for r in view["items"]} == {"ETABS"} and view["notes"]
        result = sync.stage(confirmed)
        assert result["book"]["state"] == "aligned"
        edit(sync.factors, operation="receive")
        read = dict(opts, revision=result["revision"])
        sync.results(dict(read, operation="save", proof=sync.results(read)["proof"]))
        result = sync.stage(req)
        view = sync.results(dict(opts, operation="read", revision=result["revision"]))
        assert {r["host"] for r in view["items"]} == {"ETABS", "Tekla"}, view
    else:
        assert {r["host"] for r in view["items"]} == {"Tekla"}
    if not local:
        cross = next(x for x in ctx.selected_objects if x["Identificador"] == "C3")
    else:
        for obj in ctx.selected_objects:
            obj.select_set(obj["Identificador"] == "A1")
        cross.select_set(True)
        ctx.view_layer.objects.active = cross
        relay, match, host = sync.equivalent_donor(ctx, "profile")
        assert host == "ETABS" and relay["ids"] == ["A1"] and match["id"] == "C3"
    edit(sync.assign, operation="profile", ids=["A1"], donor="C3")
    assert result["rows"][0]["state"] == "outgoing"
    assert result["rows"][0]["blender"]["section"] == donor["section"]
    assert result["rows"][0]["base"]["profile"] != donor["profile"]
    edit(sync.assign, operation="material", ids=["A1"], donor="C3")
    edit(sync.assign, operation="load", ids=["A1"], key="LL", value=-3.25)
    row = sync.fetch(dict(revision=result["revision"], ids=["A1"]))["members"][0]
    assert row["material"] == "A36" and row["loads"][0]["value"] == -3.25
    edit(sync.factors, operation="receive")
    if not local:
        edit(sync.factors, operation="edit", combo="U1", caseName="D", factor=1.35)
        confirmed = dict(req, terms=[dict(terms[0], factor=1.35)])
        result = sync.stage(dict(req, terms=[dict(terms[0], factor=1.6)]))
        assert result["book"]["state"] == "conflict"
        fails(
            lambda: sync.factors(dict(operation="receive", revision=result["revision"])), "MEMBER_SELECTION"
        )
    else:
        # ETABS must first have matching cases. Tekla may store an initial reference.
        fails(
            lambda: sync.factors(dict(operation="copy", fromScope="d" * 64, revision=result["revision"])),
            "MEMBER_COMBO",
        )
        result = sync.stage(dict(req, terms=terms))
        edit(sync.factors, operation="receive")
        edit(sync.factors, operation="copy", fromScope="d" * 64)
        assert result["book"]["blender"][0]["factor"] == 1.35
    sync.reset()
print("OK · ETABS y Tekla · ida y selección original")
addon.unregister()
