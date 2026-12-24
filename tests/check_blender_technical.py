"""Run in Blender 4.3 or newer via --background --factory-startup --python-exit-code 1."""

from pathlib import Path
import sys
import json
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import technical, scene, revit_link
from lumora_blender.link import LinkError

addon.register()
ctx = bpy.context
ctx.scene.unit_settings.scale_length = 0.1
ctx.scene.cursor.location = (10, 20, 30)
base = ctx.active_object
control = dict(
    id="test",
    stage="ACCEPTANCE",
    activity="Recepción",
    test="Inspección",
    criterion="Sin daños",
    frequency="Por pieza",
    standard="",
    responsible="Inspector",
)


def field(group, name, value):
    return dict(group=group, name=name, value=value, type="TEXT", unit="")


fields = [
    field("Pset_ManufacturerTypeInformation", "Manufacturer", "Proveedor de prueba"),
    field("Pset_ManufacturerOccurrence", "SerialNumber", "001"),
    field("Pset_ManufacturerOccurrence", "AcquisitionDate", "2026-02-28"),
    dict(field("Diseño", "DN", "80"), type="NUMBER", unit="mm"),
]
spec = dict(
    code="E-01",
    title="Gabinete",
    standard="PRIVADA",
    unit="u",
    sections=[dict(key="IDENTITY", title="Ficha", content="<p>Ejemplo</p>", properties=fields)],
    quality=[control],
)
parts = [
    dict(shape="BOX", size=[1, 0.4, 2], center=[0, 0, 1]),
    dict(shape="CYLINDER", size=[0.5, 0.5, 0.2], center=[0, 0, 2.1]),
    dict(shape="SPHERE", size=[0.4, 0.4, 0.4], center=[0, 0, 2.4]),
]
sheet = dict(
    spec=spec,
    discipline="Electricidad",
    category="IfcElectricDistributionBoard",
    results={},
    parts=parts,
    notes=[],
)
value = technical.apply(dict(sheet=sheet, target=""))
ctx.view_layer.update()
obj = ctx.active_object
assert obj != base and obj.location == ctx.scene.cursor.location and abs(obj.dimensions.z - 26) < 1e-4
assert value["category"] == sheet["category"]
obj["CAD.Hydraulic.FlowLps"] = 2.6
sheet["results"]["test"] = dict(test=control["test"], result="Sin defectos", passed=True, reference="A-02")
target = value["target"]
assert technical.apply(dict(sheet=sheet, target=target))["water"]["CAD.Hydraulic.FlowLps"] == 2.6
assert technical.read(dict(active=True))["sheet"] == sheet
assert obj.data == ctx.active_object.data
transfer = revit_link.send(dict(selected=True))["elements"][0]["properties"]
assert transfer["LM.Spec.Code"] == "E-01" and transfer["LM.IFC.SerialNumber"] == "001"
ctx.view_layer.objects.active = base
base.select_set(True)
try:
    technical.apply(dict(sheet=sheet, target=target))
    raise AssertionError("target changed")
except LinkError:
    pass
ctx.view_layer.objects.active = obj
base.select_set(False)
assert b"Pset_ManufacturerOccurrence.SerialNumber" in scene._glb_bytes()
assert b"Proveedor de prueba" not in scene._glb_bytes(selected=True)
content = scene.ifc_bytes()
assert b"Pset_ManufacturerOccurrence" in content and b"Lumora_ControlCalidad" in content
parts[0]["size"][0] = -1
try:
    technical.apply(dict(sheet=sheet, target=target))
    raise AssertionError("negative size")
except LinkError:
    pass
addon.unregister()
print("PASS technical families, units, inspections, GLB privacy and Blender selection")
