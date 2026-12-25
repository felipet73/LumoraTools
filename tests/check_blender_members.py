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
    assert json.loads(back.read_text())["members"] == json.loads(path.read_text())["members"][:1]
print("OK · ETABS y Tekla · ida y selección original")
addon.unregister()
