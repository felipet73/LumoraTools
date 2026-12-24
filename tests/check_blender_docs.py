"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_docs.py"""
import base64
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import docs, scene

source = dict(connection="conn", folderId="folder", location="Hub / Proyecto / Carpeta",
              name="Sitio.IFC", itemId="it", versionId="v1", versionNumber=1)
raw = scene.ifc_bytes()
message = dict(source=source, base64=base64.b64encode(raw).decode("ascii"))
active = None


def fails(handler, payload, code):
    try:
        handler(payload)
    except scene.LinkError as error:
        assert error.code == code, error.code
    else:
        raise AssertionError(code)


class Load(bpy.types.Operator):
    bl_idname = "bim.load_project"
    bl_label = "Simulated Bonsai"
    filepath: bpy.props.StringProperty()
    should_start_fresh_session: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        global active
        assert not self.should_start_fresh_session
        active = Path(self.filepath)
        return {"FINISHED"}


class Export:
    def __init__(self, path):
        self.path = Path(path)

    def export(self):
        assert self.path != active
        self.path.write_bytes(raw + b"changed")


tool = SimpleNamespace(__name__="fake.tool", Ifc=SimpleNamespace(get_path=lambda: str(active)),
                       Project=SimpleNamespace(get_project_props=lambda: None))
sys.modules["fake.bim.export_ifc"] = SimpleNamespace(IfcExporter=Export,
    IfcExportSettings=SimpleNamespace(factory=lambda context, path, logger: path))
scene._bonsai_file = lambda: (tool, object()) if active else (None, None)
with tempfile.TemporaryDirectory() as directory:
    scene._models_folder = lambda: directory
    assert not docs.current({})
    fails(docs.open_version, message, "DOCS_BONSAI_REQUIRED")
    bpy.utils.register_class(Load)
    fails(docs.open_version, dict(message, base64="YWJj"), "INVALID_FILE")
    first = docs.open_version(message)
    assert docs.current({}) == first
    assert active.read_bytes() == raw
    assert bpy.data.objects.get("Cube") is not None
    fails(docs.open_version, message, "IFC_PROJECT_OPEN")
    payload = dict(linkId=first["linkId"], versionId="v1")
    assert base64.b64decode(docs.export_version(payload)["base64"]) == raw + b"changed"
    assert active.read_bytes() == raw
    posted = dict(itemId="it", versionId="v4", versionNumber=4, created=False)
    fails(docs.published, dict(payload, published=dict(posted, itemId="other")), "DOCS_SOURCE_CHANGED")
    updated = docs.published(dict(payload, published=posted))
    assert updated["versionId"] == "v4" and updated == docs.current({})
    fails(docs.export_version, payload, "DOCS_SOURCE_CHANGED")
    file = active
    active = None
    second = docs.open_version(message)
    assert file != active and first["linkId"] != second["linkId"]
    fails(docs.export_version, payload, "DOCS_SOURCE_CHANGED")
    active = file
    assert docs.current({}) == updated
    bpy.utils.unregister_class(Load)
print("PASS isolated working copies, preserved original, linked version and scene change")
