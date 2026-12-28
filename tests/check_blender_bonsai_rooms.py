"""Real IFC graph, transaction, rollback and repeated room edits in Blender."""
import sys,unittest
from types import SimpleNamespace as Box
from pathlib import Path
import bpy
assert bpy.app.background and "--factory-startup" in sys.argv
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"blender"),str(Path(__file__).resolve().parent)]
import test_rooms
import lumora_blender as addon
from lumora_blender import bonsai_rooms as rooms,scene
assert unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromModule(test_rooms)).wasSuccessful()
addon.register()
store=Box(current_transaction=None,begin_transaction=lambda op:None,end_transaction=lambda op:None,
    add_transaction_operation=lambda op,**cb:store.__dict__.update(cb))
rooms.import_module=lambda name:Box(IfcStore=store,refresh_ui_data=lambda:None)
f=test_rooms.project("IFC4")
scene._bonsai_file=lambda:(Box(Blender=Box()),f)
packet=test_rooms.example()
preview=rooms.send(dict(package=packet))
assert preview["count"]==preview["new"]==2 and not f.by_type("IfcSpace")
assert "error" in rooms.handle(dict(package=packet,confirm="replayed"))
assert rooms.send(dict(package=packet,confirm=preview["token"]))["applied"]
assert rooms.send(dict(package=packet))["count"]==0
store.rollback(None)
assert not f.by_type("IfcSpace")
store.commit(None)
assert len(rooms.send(dict(action="read"))["rooms"])==2
addon.unregister()
print("PASS IfcSpace · IfcZone · preview and undo")
