"""Exercise typed BIM properties through the production Blender bridge."""
import json
from pathlib import Path
import sys
import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'blender'))
import lumora_blender as addon
from lumora_blender import bim, revit_history as history, revit_link as link
from lumora_blender.link import LinkError

assert bpy.app.background and '--factory-startup' in sys.argv
addon.register()
obj = bpy.context.active_object
obj["Control"] = "0012"
obj["Revit.Id"] = "test"
obj["_private"] = 3
obj[bim._KEY] = json.dumps({"props": {"Habilitado": True, "Fase": 5, "Ratio": 1.25}})
def exported():
    return next(link._export(dict(type=history.ACTION, selected=True), "demo", streaming=True))
fields = exported()["customParameters"]
assert link._custom_values(fields) == {"Control":"0012","Habilitado":True,"Fase":5,"Ratio":1.25}
for invalid in (fields*2, [dict(name="Revit.Id",kind="text",value="a")],
                [dict(name="Fase",kind="number",value="nan")], [dict(name="Fase",kind="integer",value="1.2")]):
    try:
        link._custom_values(invalid)
        raise AssertionError(invalid)
    except LinkError:
        pass
bpy.ops.object.delete()
item = dict(id="revit-fixture", name="Ejemplo", category="IfcWall", level="Nivel 1", color=[50,50,50],
            vertices=[[0,0,0],[1,0,0],[0,1,0]], faces=[[0,1,2]], properties={"Marca":"test"},
            customParameters=fields,revision="r1")
link.receive(dict(format=link.FORMAT, units="m", document="demo", elements=[item]))
assert link._custom_values(exported()["customParameters"]) == link._custom_values(fields)
assert exported()["parametersOnly"]
bpy.context.active_object.location.x += 1
bpy.context.view_layer.update()
assert not exported().get("parametersOnly")
addon.unregister()
print("PASS · texto, entero, decimal y sí/no de Lumora y Blender")
