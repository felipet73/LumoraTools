"""Run in a factory Blender with FRAME_DEMO set to an output directory."""

import json
import base64
import os
import sys
from pathlib import Path
import bpy
import bmesh

folder = Path(os.environ["FRAME_DEMO"])
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import metal_space_ui as ui, frame_link

addon.register()
ctx = bpy.context
scene = ctx.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene.lumora_struct_view = "STEEL"
scene.lumora_space.expanded = True
op = bpy.ops.lumora.space_steel
braced = os.environ.get("FRAME_BRACED") == "1"
assert op(action="BRACED" if braced else "EXAMPLE") == {"FINISHED"}
shared = os.environ.get("FRAME_SHARED")
foundation = bool(shared) or os.environ.get("FRAME_FOUNDATION") == "1"
if foundation:
    props = scene.lumora_space
    if not braced:
        props.pedestal = 800
        props.pedestalLimit = 1600
    props.foundation = True
    props.allowable = 220
    props.soilUlt = 660
    props.soilMu = 0.5
    props.liveMax = 1.5
special = os.environ.get("FRAME_TRANSFER") == "1"
if special:
    assert braced and shared
    props.resizeAnchors = True
    props.optimizeSTM = os.getenv("FRAME_STM") == "1"
    props.pedestalLimit = 2400
    props.maxAnchors = 16
    props.optimizeClosures = os.getenv("FRAME_CLOSURES") == "1"
    props.positionCoupler = os.getenv("FRAME_COMMERCIAL") == "1"
    if props.positionCoupler:
        props.cycleProject = "DEMO-PORTICO-085"
    props.jacket = os.getenv("FRAME_JACKET") == "1"
    if props.jacket:
        props.jacketSide = float(os.getenv("FRAME_SIDE", "55"))
        props.jacketHeight = float(os.getenv("FRAME_HEIGHT", "900"))
    props.hookReserve = float(os.getenv("FRAME_RESERVE", "0"))
if shared:
    props.sharedMode = shared
    props.footMaxH = 2000
    # Illustrative head and block ratings, never set by the add-in.
    props.pileD = 750
    props.pileTie = True
    props.pileLength = 16
    props.pileArm = 0.8
    props.pileEfficiency = 0.85
    props.pileC = 4800
    props.pileT = 3000
    props.pileV = 1450
    props.pileCs = 2100
    props.pileTs = 1200
    props.pileVs = 520
    props.blockC = 40000
    props.blockT = 22000
    props.blockV = 12000
scene.lumora_space.arm = 3.0
assert op(action="CALCULATE") == {"FINISHED"}
s = ui.inspect(scene)
assert s["bars"] == 8 and len(s["panels"]) == 4 and len(s["bases"]) == 4
if braced:
    assert len(s["braces"]) == 8 and {d["axis"] for d in s["braces"]} == {"X", "Y"}
    assert all(d["peak"] <= 1 for d in s["braces"])
    assert sum(g.get("kind") == "MOMENT" and "error" not in g for g in s["joints"]) == 2, s["joints"]
    assert any("Calificar" in note for note in s["reviews"])
else:
    assert s["pending"] == 2 + int(foundation) + int(bool(shared)) and "Eje Y" in s["reviews"][0]
    assert len(s["torsion"]) == 10 and max(t["bimoment"] for t in s["torsion"]) > 0
    assert sum(j.get("kind") == "WEB" and "error" not in j for j in s["joints"]) == 2
    assert len([b for b in s["bases"] if b.get("peak", 2) <= 1]) == 4
print(s["revision"], s["nodes"], s["cases"], s["pending"], s["bases"][0], flush=True)
assert op(action="PREVIEW") == {"FINISHED"}
view = ctx.scene
assert view != scene
assert all("search" in b and b["count"] == len(b["centers"]) for b in s["bases"])
for tag, key in (("Anclaje", "count"), ("Longitudinal_mm", "count"), ("Estribo_mm", "ties")):
    assert sum(tag in ob for ob in view.objects) == sum(
        (b if tag == "Anclaje" else b["cage"])[key] for b in s["bases"]
    )
if shared:
    info = s["shared"]
    assert info["selected"] is not None, info["error"]
    choice = info["alternatives"][info["selected"]]
    assert not choice["error"]
    assert not any(ob.get("Parrilla_mm") or ob.get("lumora_stm") for ob in view.objects)
    assert bpy.ops.lumora.metal(view=13) == {"FINISHED"}
    assert bpy.ops.lumora.metal(view=14) == {"FINISHED"}
    assert any(ob.get("Cimentacion_conjunta") for ob in view.objects)
    if braced:
        assert len(info["local"]) == 4 and choice["key"] == "PILE"
        if special:
            if props.optimizeClosures:
                assert sum("Manguito_mm" in ob for ob in view.objects) == sum(
                    b["transfer"]["links"]["sleeve"]["count"] for b in s["bases"]
                )
                assert all(
                    b["transfer"]["optimization"]["chosen"]["closureKN"]
                    <= b["transfer"]["optimization"]["lightest"]["closureKN"]
                    for b in s["bases"]
                )
            if props.jacket:
                assert sum("Chapa_lateral_mm" in ob for ob in view.objects) == 8
                assert sum("CJP_lateral_mm" in ob for ob in view.objects) == 16
                assert bpy.ops.lumora.metal(view=19) == {"FINISHED"}
            for b in s["bases"]:
                audit = b["transfer"]["audit"]
                assert audit["available"] == 1000 * choice["h"]
                assert audit["margin"] >= props.hookReserve
                assert audit["synthetic"] == 64 and audit["missing"]
                if props.optimizeClosures:
                    result = b["transfer"]["optimization"]
                    best, light = result["chosen"], result["lightest"]
                    assert best["kg"] <= light["kg"] * (1 + result["budget"] / 100)
                    assert all(best[k] <= light[k] for k in ("ratio", "rangeKN", "closureKN"))
                    assert abs(best["closureKN"] - audit["minimumKN"]) < 1e-6
                    assert b["transfer"]["links"]["sleeve"]["clearance"] >= 25
                assert any(r["ratio"] > 1 for r in audit["rows"] if r["group"] == "Hormigón")
            assert all(
                0 < b["transfer"]["ratio"] <= 1 < b["checks"]["Hormigón · T + V"] for b in s["bases"]
            )
            assert all(
                b["transfer"]["peak"] <= 1 and b["foundation"]["hairpins"]["peak"] <= 1 for b in s["bases"]
            )
            assert sum("Horquilla_mm" in ob for ob in view.objects) == 2 * sum(
                b["count"] for b in s["bases"]
            )
            assert sum("Cerco_llave_mm" in ob for ob in view.objects) == sum(
                a["rows"] * len(a["spans"]) for b in s["bases"] for a in [b["transfer"]["links"]]
            )
            assert all("Caso" in ob and "Cabeza_mm" in ob for ob in view.objects if ob.get("Anclaje"))
            if props.jacket:
                seats = [
                    end
                    for bay in s["capacity"]["bays"]
                    for end in bay["ends"]
                    if end["support"] == "Chapa lateral"
                ]
                assert len(seats) == 4 and all(
                    e["face"] == 160 and e["gap"] + e["depth"] <= props.jacketHeight for e in seats
                ), seats
            if props.optimizeSTM and not any("stmNote" in b["transfer"] for b in s["bases"]):
                assert all(b["transfer"]["stm"]["reference"]["kg"] > b["kg"] for b in s["bases"])
                assert sum("Collar_mm" in ob for ob in view.objects) == sum(b["count"] for b in s["bases"])
                assert bpy.ops.lumora.metal(view=17) == {"FINISHED"}
                fans = [ob for ob in view.objects if ob.get("Abanico_3D")]
                assert len(fans) == 84 and not any(ob.hide_render for ob in fans)
                assert abs(sum(ob.get("Fz_kN", 0) for ob in fans)) < 1e-6
                assert bpy.ops.lumora.metal(view=18) == {"FINISHED"}
                assert all(ob.hide_render for ob in fans)
                assert sum(bool(ob.get("Cajon")) and not ob.hide_render for ob in view.objects) == 44
                assert all(ob.hide_render for ob in view.objects if ob.get("Tapa_cajon"))
            elif props.optimizeSTM:
                assert props.jacket and all(
                    "stm" in b["transfer"] or "stmNote" in b["transfer"] for b in s["bases"]
                )
            assert bpy.ops.lumora.metal(view=16) == {"FINISHED"}
            if props.optimizeClosures:
                sleeves = [x for x in view.objects if x.get("Manguito_mm")]
                assert len(sleeves) == sum(b["transfer"]["links"]["sleeve"]["count"] for b in s["bases"])
                assert all(not x.hide_render and x.get("Demanda_rama_kN", 0) > 0 for x in sleeves)
            assert all(
                not ob.hide_render
                for ob in view.objects
                if ob.get("Horquilla_mm") or ob.get("Cerco_llave_mm")
            )
            assert all(ob.hide_render for ob in view.objects if ob.get("Longitudinal_mm"))
            assert all(
                not ob.hide_render for ob in view.objects if ob.get("Tapa_cajon") or ob.get("Collar_mm")
            )
            assert bpy.ops.lumora.metal(view=14) == {"FINISHED"}
            assert all(not ob.hide_render for ob in view.objects if ob.get("Longitudinal_mm"))
        piles = [ob for ob in view.objects if ob.get("Pilote")]
        assert len(piles) == choice["groups"][0]["count"]
        assert min(ob["Axial_kN"] for ob in piles) < 0 < max(ob["Axial_kN"] for ob in piles)
        assert all(ob.hide_render for ob in piles)
        assert bpy.ops.lumora.metal(view=15) == {"FINISHED"}
        assert not any(ob.hide_render for ob in piles)
    elif shared == "BEAM":
        assert sum(ob.get("ifc_class") == "IfcBeam" and "Sistema" in ob for ob in view.objects) == 2
elif foundation:
    assert all("foundation" in b for b in s["bases"])
    if braced:
        assert all("contacto" in b["foundation"]["error"] for b in s["bases"])
        assert not any(o.get("lumora_stm") for o in view.objects)
    else:
        assert all(not b["foundation"]["error"] for b in s["bases"])
        assert sum("Horquilla_mm" in ob for ob in view.objects) == sum(b["count"] for b in s["bases"])
        assert sum("Parrilla_mm" in ob for ob in view.objects) == 2 * sum(
            b["foundation"]["pad"]["grid"]["count"] for b in s["bases"]
        )
        stm = [ob for ob in view.objects if ob.get("lumora_stm")]
        assert len(stm) == 60 and all(ob.hide_render for ob in stm)
        assert bpy.ops.lumora.metal(view=12) == {"FINISHED"}
        assert all(not ob.hide_render and not ob.hide_viewport for ob in stm)
        assert sum("Axial_kN" in ob for ob in stm) == 40
        assert abs(sum(ob.get("Fz_kN", 0) for ob in stm)) < 1e-5
        assert all(ob.hide_render for ob in view.objects if "Parrilla_mm" in ob)
        view.lumora_space.hideRebar = False
        assert all(not ob.hide_render for ob in view.objects if "Parrilla_mm" in ob)
        assert bpy.ops.lumora.metal(view=11) == {"FINISHED"}
        assert all(ob.hide_render and ob.hide_viewport for ob in stm)
assert bpy.ops.lumora.metal(view=9) == {"FINISHED"}
assert all(ob.hide_render and ob.hide_viewport for ob in view.objects if ob.get("lumora_cover"))
if not braced:
    assert sum("Llave_mm" in ob for ob in view.objects) == 4
    assert bpy.ops.lumora.metal(view=10) == {"FINISHED"}
assert bpy.ops.lumora.metal(view=3) == {"FINISHED"}
assert not any(ob.hide_render or ob.hide_viewport for ob in view.objects if ob.get("lumora_cover"))
if braced:
    assert len([ob for ob in view.objects if "Solape_mm" in ob]) == 8
    assert len([ob for ob in view.objects if "Eje_PEAC" in ob]) == 16
    assert len(view.lumora_space.overlay.data.edges) == 16
    assert len([ob for ob in view.objects if "Filete_mm" in ob and "Vano_PEAC" in ob]) == 32
    assert len([ob for ob in view.objects if "Cruce_MPa" in ob]) == 8
    assert len([ob for ob in view.objects if "H1_PEAC" in ob]) == 4
    assert s["capacity"]["cases"] == 112 and not s["capacity"]["failed"]
    assert all(b["peak"] > 1 and "7.5" in b["case"] for b in s["bases"])
    for i in (5, 6, 7, 8):
        assert bpy.ops.lumora.metal(view=i) == {"FINISHED"} and view.camera.get("lumora_bridge_camera") == i
else:
    assert len([ob for ob in view.objects if "Demanda_capacidad" in ob]) == 4
    assert bpy.ops.lumora.metal(view=4) == {"FINISHED"} and view.camera.get("lumora_bridge_camera") == 4
bpy.ops.lumora.metal(view=1)
assert len([ob for ob in view.objects if "radius_mm" in ob]) == 4
wire = view.lumora_space.overlay
assert wire and len(wire.data.vertices) == 8
view.lumora_space.step = 1
v = [list(a.co) for a in wire.data.vertices]
view.lumora_space.factor = 150
assert v != [list(a.co) for a in wire.data.vertices]
view.lumora_space.step = 10
view.lumora_space.factor = 50
for ob in view.objects:
    if ob.type == "MESH" and ob != wire:
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        assert all(e.is_manifold for e in bm.edges), ob.name
        bm.free()
ctx.window.scene = scene
pdf = folder / "Acero-3D.pdf"
assert bpy.ops.lumora.space_pdf(filepath=str(pdf)) == {"FINISHED"}
model = folder / "Acero-3D.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(model))
if special and ctx.scene.lumora_space.positionCoupler:
    assert bpy.ops.lumora.cycles_template(filepath=str(folder / "Ensayos.json")) == {"FINISHED"}
    data = json.loads((folder / "Ensayos.json").read_text())
    assert data["project"] == "DEMO-PORTICO-085" and len(data["supports"]) == 4
    for row in data["supports"].values():
        assert row["sleeve"]["product"] == "EL25P8"
        row.update(bolt=None, sleeve=None, protocol="prueba", demandSource="prueba")
    path = folder / "partial.json"
    path.write_text(json.dumps(data))
    assert bpy.ops.lumora.cycles_load(filepath=str(path)) == {"FINISHED"}
    key = ui.metal_cyclic.storage(data["project"])
    assert len(ui.metal_cyclic.parse(ctx.scene[key], data["project"])) == 4
    assert bpy.ops.lumora.cycles_clear() == {"FINISHED"} and key not in ctx.scene
info = frame_link.inspect(dict(product="ETABS"))
assert info["space"]["revision"] == s["revision"]
message = dict(product="ETABS", format="space", revision=s["revision"])
assert base64.b64decode(frame_link.package(message)["base64"]) == pdf.read_bytes()
if special and ctx.scene.lumora_space.optimizeSTM:
    for key in (
        "jacket",
        "jacketSide",
        "optimizeClosures",
        "positionCoupler",
        "closureBudget",
        "sleeveOD",
        "sleeveLength",
        "jacketHeight",
        "hookReserve",
        "cyclicRange",
        "linkResistance",
        "stretchLength",
        "roughJoint",
    ):
        opts = ctx.scene.lumora_space
        original = getattr(opts, key)
        setattr(opts, key, not original if isinstance(original, bool) else original + 1)
        assert frame_link.inspect(message)["spaceStale"]
        setattr(opts, key, original)
    ctx.scene.lumora_space.optimizeSTM = False
    assert frame_link.inspect(dict(product="ETABS")).get("spaceStale")
    ctx.scene.lumora_space.optimizeSTM = True
before = ctx.scene.lumora_space.resizeAnchors
ctx.scene.lumora_space.resizeAnchors = not before
assert frame_link.inspect(message)["spaceStale"]
ctx.scene.lumora_space.resizeAnchors = before
for prop in (
    "maxRodIn",
    "maxBasePlate",
    "maxKeySide",
    "sharedEdge",
    "pileD",
    "footLimit",
    "footMaxH",
    "pedestalLimit",
    "slideFS",
    "cover",
    "maxAnchors",
    "grout",
    "cageFy",
    "anchorMode",
):
    original = getattr(ctx.scene.lumora_space, prop)
    setattr(
        ctx.scene.lumora_space,
        prop,
        "RODS" if prop == "anchorMode" else original + 0.25 if prop == "slideFS" else original - 1,
    )
    assert frame_link.inspect(message)["spaceStale"]
    setattr(ctx.scene.lumora_space, prop, original)
    assert frame_link.inspect(message)["space"]["revision"] == s["revision"]
if braced:
    ctx.scene.lumora_space.gussetMax = 36
    assert frame_link.inspect(message)["spaceStale"]
    ctx.scene.lumora_space.gussetMax = 100
    ctx.scene.lumora_space.braceAxes = "X"
    assert frame_link.inspect(message)["spaceStale"]
    ctx.scene.lumora_space.braceAxes = "XY"
    ctx.scene.lumora_space.jointK = 10
    assert frame_link.inspect(message)["spaceStale"]
    ctx.scene.lumora_space.jointK = 40
    assert frame_link.inspect(message)["space"]["revision"] == s["revision"]
ctx.scene.lumora_space.arm = 5
assert frame_link.inspect(message)["spaceStale"]
ctx.scene.lumora_space.arm = 3
ctx.scene.objects[s["joints"][0]["name"]].lumora_steel_ends.mode = "BOTH"
assert frame_link.inspect(message)["spaceStale"]
ctx.scene.objects[s["joints"][0]["name"]].lumora_steel_ends.mode = "DEFAULT"
assert frame_link.inspect(message)["space"]["revision"] == s["revision"]
ctx.scene.lumora_space.windY += 1
assert frame_link.inspect(message)["spaceStale"]
try:
    frame_link.package(message)
except frame_link.LinkError:
    pass
else:
    raise AssertionError("Memoria antigua")
print("OK · acero espacial")
addon.unregister()
