"""Headless Blender integration test. FRAME_DEMO exports a reusable two-storey example."""

import base64
import json
import os
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_link, revit_link, scene
from lumora_blender import frame_panel as ui
from lumora_blender.link import LinkError

addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx.scene.unit_settings.scale_length = 0.1
ctx.scene.lumora_struct_view = "FRAME"
site = ctx.scene.lumora_site
site.zone = "4"
site.soil = "D"
site.region = "ANDES"
site.rx = 6
site.ry = 6
opts = ctx.scene.lumora_frame
opts.earthquake = True
opts.beam = 0.5
opts.column = 0.8
theme = {
    "IfcFooting": (0.15, 0.26, 0.38),
    "IfcColumn": (0.05, 0.58, 0.52),
    "IfcSlab": (0.48, 0.65, 0.77),
    "IfcBeam": (0.92, 0.50, 0.13),
}
mats = {}
for key, rgb in theme.items():
    m = bpy.data.materials.new(key)
    m.diffuse_color = (*rgb, 1)
    mats[key] = m


def cube(name, kind, pos, dims, level):
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple(v * 10 for v in pos))
    obj = ctx.active_object
    obj.name = name
    obj.dimensions = tuple(v * 10 for v in dims)
    obj["ifc_class"] = kind
    obj["ifc_storey"] = level
    obj.data.materials.append(mats[kind])
    return obj


for x in (0, 6, 12):
    for y in (0, 4):
        cube(f"Zapata {x}-{y}", "IfcFooting", (x, y, -0.25), (1.8, 1.8, 0.5), "Cimentación")
        col = cube(f"Columna {x}-{y}", "IfcColumn", (x, y, 3), (0.4, 0.4, 6), "Planta baja")
        col.lumora_frame.wx = 2.0
        col.lumora_frame.wy = 3.0
for z in (3, 6):
    floor = f"Piso {z // 3}"
    slab = cube(f"Losa {z}", "IfcSlab", (6, 2, z - 0.1), (12, 4, 0.2), floor)
    slab.lumora_member.usage = "HOME"
    slab.lumora_member.dead = 1.5
    for x in (0, 6, 12):
        cube(f"Viga Y {x}-{z}", "IfcBeam", (x, 2, z - 0.25), (0.3, 3.6, 0.5), floor)
    for y in (0, 4):
        beam = cube(f"Viga X {y}-{z}", "IfcBeam", (6, y, z - 0.25), (11.6, 0.3, 0.5), floor)
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
model = ui.state(ctx, True)
assert len(model["nodes"]) == 18 and len(model["bars"]) == 26
assert len(model["slabs"]) == 2 and not model["warnings"]
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
model = ui.solved(ctx)
assert len(model["result"]["floors"]) == 2
assert model["result"]["modal"]["target"] == 90
assert model["result"]["modal"]["reached"]
assert model["result"]["spectrum"]["damping"] == 0.05
design = model["result"]["nec"]["design"]
assert design["active"] and design["segments"] == 26 and design["limit"] == 0.02
assert design["beams"] == 10 and design["columns"] == 6
assert len(model["result"]["memberSpectrum"]) == 26
assert bpy.ops.lumora.steel_resize(action="DRIFT") == {"FINISHED"}
from lumora_blender import resize_panel
assert not resize_panel.PLAN["changed"] and not resize_panel.PLAN["after"]["spectralOutside"]
assert bpy.ops.lumora.steel_resize(action="CANCEL") == {"FINISHED"}
opts.spectral_design = False
try:
    ui.solved(ctx)
except ValueError:
    pass
else:
    raise AssertionError("Static-only sizing must not reuse a spectral design")
opts.spectral_design = True
opts.modal_target = 95
try:
    ui.solved(ctx)
except ValueError:
    pass
else:
    raise AssertionError("A change to the mass target must invalidate the solved model")
opts.modal_target = 90
assert ui.solved(ctx)["result"]["modal"]["target"] == 90
assert abs(model["result"]["totals"][1] - 192) < 0.001
assert max(model["result"]["balance"]) < 1e-6
assert sum(n["support"] == "FIXED" for n in model["nodes"]) == 6
assert all(x[1] for x in ui.overlay_geometry(model, 0.1, "EX", 55))
if os.environ.get("FRAME_DEMO"):
    folder = Path(os.environ["FRAME_DEMO"])
    for area in ctx.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.region_3d.view_distance = 178
            area.spaces.active.region_3d.view_location = (60, 20, 30)
            area.spaces.active.shading.color_type = "MATERIAL"
            area.spaces.active.show_region_ui = True
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Portico.blend"), compress=True)
    for mode in ("html", "json", "ifc", "zip"):
        target = folder / ("Portico." + mode)
        assert bpy.ops.lumora.frame_export(mode=mode, filepath=str(target)) == {"FINISHED"}
        assert target.is_file()
        if mode == "zip":
            with ZipFile(target) as z:
                assert {"espectro.csv", "modal.csv", "torsion-pdelta.csv", "direcciones.csv"} <= set(z.namelist())
                assert len(z.read("torsion-pdelta.csv").splitlines()) == 1 + 4 * 2 * 2
                assert len(z.read("direcciones.csv").splitlines()) == 1 + 2 * 2 * 2 * 2
                assert len(z.read("espectro.csv").splitlines()) == 1 + 2 * 2 * 2
    comparison = folder / "comparacion-prueba.json"
    from lumora_blender.frame_exchange import exchange_data

    packet = exchange_data(model)
    reaction = [n for n in model["nodes"] if n["support"]][0]
    comparison.write_text(
        json.dumps(
            dict(
                source="Prueba local",
                units="kN,m,rad",
                revision=packet["revision"],
                rows=[dict(id=reaction["id"], case="D", reaction=[a[0] for a in reaction["reactions"]])],
            )
        )
    )
    assert bpy.ops.lumora.frame_compare(filepath=str(comparison)) == {"FINISHED"}
    assert ui.solved(ctx)["comparison"]["count"] == 1
for product in ("ETABS", "SAP2000"):
    info = frame_link.inspect({"product": product})
    assert info["api"] in ("REGISTERED", "NOT_FOUND", "NOT_WINDOWS")
    assert info["frame"]["bars"] == 26
    spectral = info["frame"]["spectral"]
    assert set(spectral["nec"]["cases"]) == {"X+", "X-", "Y+", "Y-"}
    assert len(spectral["nec"]["combined"]["CQC"]["srss"]) == 2
    assert spectral["externalModal"] and min(spectral["coverage"]) >= 90
    assert len(spectral["spectrum"]["directions"]["x"]["CQC"]["shears"]) == 2
    msg = dict(product=product, revision=info["frame"]["revision"])
    for ext, marker in (("ifc", b"IFCSTRUCTURALANALYSISMODEL"), ("html", b"<html")):
        document = frame_link.package(dict(msg, format=ext))
        assert marker in base64.b64decode(document["base64"])
    packet = frame_link.package(msg)
    with ZipFile(BytesIO(base64.b64decode(packet["base64"]))) as z:
        assert json.loads(z.read("frame.json"))["revision"] == msg["revision"]
    response = dict(
        source=product,
        revision=msg["revision"],
        units="kN,m,rad",
        rows=[dict(id=model["nodes"][0]["id"], case="D", reaction=[0] * 6)],
    )
    assert product in frame_link.compare(dict(msg, json=json.dumps(response)))["summary"][0]
    ref = dict(response, source="OpenSees simulación")
    study = frame_link.compare(dict(msg, reference="OpenSees", json=json.dumps(ref)))
    assert product in study["sources"] and "OpenSees simulación" in study["sources"]
    assert study["stats"][0]["compared"] == 6 and study["stats"][0]["missing"]
    assert study["seismic"][0]["groups"][0]["missing"]
    assert study["seismic"][0]["groups"][1]["rows"][0]["state"] == "Pendiente"
    if product == "ETABS":
        request = dict(msg, operation="show", evaluation=study["evaluation"],
                       case="1", pair=[0, 1], kind="reaction")
        shown = frame_link.differences(request)
        assert shown["highlight"]["locations"] == 1
        assert shown["highlight"]["missing"] > 0
        assert opts.diff_kind == "reaction" and opts.diff_pair == 1
        assert bpy.ops.lumora.frame_differences(action="hide") == {"FINISHED"}
        assert "highlight" not in frame_link.inspect(msg)["frame"]["comparison"]
        assert bpy.ops.lumora.frame_differences(action="show") == {"FINISHED"}
        assert frame_link.inspect(msg)["frame"]["comparison"]["highlight"] == shown["highlight"]
        for patch, code in [({"evaluation": "old"}, "CSI_STALE"), ({"pair": [0, 42]}, "CSI_REVIEW")]:
            try:
                frame_link.differences(dict(request, **patch))
                raise AssertionError("Invalid review accepted")
            except LinkError as error:
                assert error.code == code
        force, moment = opts.diff_force, opts.diff_moment
        opts.diff_pp = 0.25
        assert frame_link.inspect(msg)["frame"]["comparison"]["needsRefresh"]
        opts.diff_force = opts.diff_moment = 1e5
        stale = frame_link.inspect(msg)["frame"]["comparison"]
        assert stale["needsRefresh"] and "highlight" not in stale
        assert bpy.ops.lumora.frame_differences(action="show") == {"CANCELLED"}
        fresh = frame_link.differences(dict(request, operation="refresh"))
        assert fresh["evaluation"] != study["evaluation"] and not fresh["needsRefresh"]
        assert "highlight" not in fresh and fresh["stats"][0]["missing"]
        assert fresh["limits"]["pp"] == 0.25 and fresh["seismic"] == study["seismic"]
        opts.diff_pp = 0.5
        opts.diff_force, opts.diff_moment = force, moment
        assert bpy.ops.lumora.frame_differences(action="refresh") == {"FINISHED"}
        assert ui.CACHE["difference"]["result"]["locations"] == 1

    assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
    assert ui.solved(ctx)["comparison"]["sources"] == study["sources"]
    for patch, code in [
        ({"json": json.dumps(ref)}, "CSI_PRODUCT"),
        ({"product": "bad"}, "CSI_PRODUCT"),
        ({"revision": "old"}, "CSI_STALE"),
        ({"json": "[]"}, "CSI_RESULTS"),
        ({"json": json.dumps(dict(response, source="other"))}, "CSI_PRODUCT"),
    ]:
        try:
            frame_link.compare({**msg, **patch})
            raise AssertionError("Unexpected CSI reply")
        except LinkError as error:
            assert error.code == code
assert len(revit_link.send(dict(selected=False))["elements"]) == 24
assert b"IFCSTRUCTURALANALYSISMODEL" not in scene.ifc_bytes()
glb = scene._glb_bytes()
assert b"_lumora_frame" not in glb and b"lumora_frame" not in glb
beam.location.z += 1
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate(solve=True) == {"CANCELLED"}
beam.location.z -= 1
ctx.view_layer.update()
assert ui.solved(ctx)
slab.lumora_member.live = 5
assert bpy.ops.lumora.frame_generate(solve=True) == {"CANCELLED"}
slab.lumora_member.live = 0
# Analysis grid remains consistent when the whole building rotates.
from mathutils import Matrix

for obj in ctx.scene.objects:
    obj.matrix_world = Matrix.Rotation(0.3, 4, "Z") @ obj.matrix_world
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
assert abs(ui.solved(ctx)["result"]["totals"][0] - model["result"]["totals"][0]) < 0.01
addon.unregister()
print("PASS Blender frame, loads, reactions, rotated model, invalidation and authoring exports")
