"""Headless follow-up on the synthetic .blend from check_blender_cycle_cloud, FRAME_REDESIGN=1."""

import json
import sys
import os
from pathlib import Path
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import cycle_link, metal_space_ui as ui
from lumora_blender.link import LinkError

addon.register()
folder = Path(os.environ["FRAME_CLOUD_TEST"])
bpy.ops.wm.open_mainfile(filepath=os.environ.get("FRAME_PEDESTAL", str(folder / "redesign.blend")))
source = bpy.context.scene
prior = source[ui.KEY]


def call(op, **kw):
    return cycle_link.review(dict(operation=op, projectId="10000000-0000-4000-8000-000000000001", **kw))


study = call("read")
request = dict(project=study["project"], revision=study["revision"])
names = [item["name"] for item in study["supports"]]
assert len(names) == 4
try:
    call("savedDesign", supports=["Unknown"], **request)
except LinkError as e:
    assert e.code == "DESIGN_RECORDS"
else:
    raise AssertionError("unknown support")
changes = call("savedDesign", supports=names, **request)["changes"]
plan = call("planDesign", changes=changes, **request)
assert len(plan["runs"]) == 1, plan
payload = dict(request, changes=changes, index=0, strategy="MARGIN", pedestal="MARGIN")
optimize = os.environ.get("FRAME_CAP") == "1"
nodal = os.environ.get("FRAME_NODAL") == "1"
if optimize:
    assert study["cap"]["limit"] == 2000 and study["cap"]["supports"] == 4
    payload["cap"] = "MARGIN"
    if os.environ.get("FRAME_ROUTE") == "1":
        assert study["cap"]["routing"] == dict(base=750, diameters=[800, 850, 900], documented=False)
        if nodal:
            assert study["cap"]["nodal"]
        payload["route"] = "NODAL" if nodal else "CLEARANCE"
coordinate = os.environ.get("FRAME_CAGE") == "1"
if coordinate:
    assert study["cage"]["limit"] == 2400 and nodal
    payload.update(cage="ECONOMY", pedestal="MASS", explore=True)
preview = call("trialDesign", **payload)
(folder / "trial.json").write_text(
    json.dumps(dict(changes=changes, plan=plan, preview=preview), ensure_ascii=False)
)
print("Trial", preview["issues"], len(preview["concreteAlerts"]), preview["pending"], flush=True)
assert source[ui.KEY] == prior and not preview["issues"] and len(preview["concreteAlerts"]) == 12
for d in preview["details"]:
    region = d["after"]["pedestalSTM"]
    assert not region["issues"] and region["required"] <= region["available"] and region["peak"] <= 1
    assert region["passing"] and region["residual"] < 1e-4
    print(d["name"], region["peak"], region["kg"], region["cases"], flush=True)
payload.update(proof=preview["proof"])
view = call("viewDesign", **payload)
assert source[ui.KEY] == prior
scene = bpy.context.scene
if coordinate:
    assert scene["Simulacion_lado_maximo_mm"] == 2400
    assert sum(bool(ob.get("Exterior_horquillas")) for ob in scene.objects) == 96
    assert preview["takeoff"]["before"]["kg"] > preview["takeoff"]["after"]["kg"]
    assert preview["takeoff"]["before"]["volume"] < preview["takeoff"]["after"]["volume"]
    for detail in preview["details"]:
        new = detail["after"]
        assert new["side"] == 2850 and new["hollow"] and new["keyRows"] == 8
        assert all(r["developed"] for r in new["breakout"]["rings"])
parts = [ob for ob in scene.objects if ob.get("Transferencia_pedestal")]
diagram = [ob for ob in parts if ob.get("lumora_stm")]
assert len(parts) - len(diagram) == sum(
    d["after"]["pedestalSTM"]["count"] + 2 * d["after"]["pedestalSTM"]["rings"] for d in preview["details"]
)
assert {ob["Apoyo"] for ob in diagram} == set(names)
scene.lumora_space.showSTM = True
assert all(not ob.hide_viewport for ob in diagram)
assert all(d["after"]["breakout"]["leg"]["missed"] == 0 for d in preview["details"])
path = preview["pileSTM"]
assert (
    path["piles"] == (20 if optimize else 15)
    and path["cases"] == 207
    and path["issues"]
    and (path["peak"] <= 1 if nodal else path["peak"] > 1)
)
assert "diagram" not in path
if optimize:
    opt = path["optimization"]
    if payload.get("route"):
        assert len(opt["diameters"]) == 4 and opt["diameter"] == 750
        route = path["rebar"]["routing"]
        assert route["after"]["pairs"] < route["before"]["pairs"] and route["rerouted"] > 0
    if nodal:
        info = opt["nodes"]
        assert info["accepted"] and info["original"]["ratio"] > 1
        assert info["pairs"] > 0 and route["after"]["pairs"] < info["pairs"]
        assert (
            path["residual"] < 1.0e-5
            and path["rebar"]["unplaced"] == 0
            and path["rebar"]["unsupported"] == 0
        )
        assert sum(bool(ob.get("Redistribucion_nodal")) for ob in scene.objects) == path["piles"]
        print("Nudos", info["pairs"], route["after"], flush=True)
    assert opt["selected"]["bearing"] < opt["before"]["bearing"] and opt["selected"]["h"] <= 2
    ties = [ob for ob in scene.objects if ob.get("lumora_cap_tie")]
    assert len(ties) == path["rebar"]["bars"] > 0 and all(ob.hide_viewport for ob in ties)
    scene.lumora_space.showCapTies = True
    scene.lumora_space.tieFilter = "MOVE"
    assert sum(not ob.hide_viewport for ob in ties) == path["rebar"]["relocate"]
    assert nodal or path["rebar"]["relocate"] > 0
    if payload.get("route"):
        assert sum(bool(ob["Trazado_modificado"]) for ob in ties) == route["rerouted"]
        for key in ("Cruce_tirantes", "Cruce_malla", "Cruce_fuste"):
            scene.lumora_space.tieFilter = key
            assert nodal or any(ob[key] for ob in ties)
            assert all(ob.hide_viewport != bool(ob[key]) for ob in ties)
    scene.lumora_space.tieFilter = "ALL"
objects = [ob for ob in scene.objects if ob.get("lumora_pile_stm")]
assert objects and all(ob.hide_viewport for ob in objects)
scene.lumora_space.showPileSTM = True
assert all(not ob.hide_viewport and ob["Caso"] == path["case"] for ob in objects)
scene.lumora_space.pathPile = 3
if optimize:
    assert all(ob.hide_viewport == (ob["P1"] != 3) for ob in ties)
assert any(not ob.hide_viewport for ob in objects)
assert all(ob.hide_viewport == (3 not in (ob["P1"], ob["P2"])) for ob in objects)
print("3D", len(parts), len(diagram), flush=True)
bpy.context.window.scene = source
bpy.data.scenes.remove(scene)
if coordinate:
    try:
        call("applyDesign", confirmed=True, **payload)
    except LinkError as e:
        assert e.code == "DESIGN_LIMIT"
    else:
        raise AssertionError("A simulation must never overwrite the project")
    assert source[ui.KEY] == prior
    print("OK · cage simulation, 3D preview and original limits")
else:
    result = call("applyDesign", confirmed=True, **payload)["space"]
    assert result["revision"] == view["view"] and result["revision"] != study["revision"]
    assert all(x["anchorage"]["hasStudy"] and not x["stale"] for x in call("read")["supports"])
    path = folder / "pedestal.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    r = ui.inspect(bpy.context.scene, True)
    assert ui.report.summary(r)["revision"] == view["view"]
    assert set(result["shared"]["local"]) == set(names)
    (folder / "pedestal.pdf").write_bytes(ui.report.document(r))
    print("OK · repeatable 3D study, stored records and PDF")
