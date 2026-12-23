"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_resources.py"""
import base64
import hashlib
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim_ai, bim_blend, bim_resources
from lumora_blender.link import LinkError


def texture(name):
    image = bpy.data.images.new(name, width=64, height=64)
    image.generated_color = (0.15, 0.6, 0.9, 1)
    image.filepath_raw = f"//{name}.png"
    image.file_format = "PNG"
    image.save()
    image.use_fake_user = True
    return image


addon.register()
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    original = root / "Local Ñ.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(original))
    wood = texture("Roble")
    material = bpy.data.materials.new("Suelo")
    material.use_nodes = True
    material.node_tree.nodes.new("ShaderNodeTexImage").image = wood
    bpy.context.object.data.materials.append(material)
    pixels = (root / "Roble.png").read_bytes()
    texture("Metal").pack()
    (root / "Metal.png").unlink()
    capture = bim_ai.capture_model({"syncSelection": True})
    request = dict(operation="copy", model=capture["source"]["model"], snapshot=capture["snapshot"])
    clean = bim_blend.finish(bim_blend.handle(dict(request, packResources=True)))
    assert clean["resources"]["packed"] == 2
    assert not any(clean["resources"][key]["count"] for key in ("missing", "external", "edited"))
    assert not wood.packed_file
    texture("Mármol")
    (root / "Mármol.png").unlink()
    sequence = texture("Video001")
    sequence.source = "SEQUENCE"
    bpy.ops.wm.save_as_mainfile(filepath=str(original))
    before = original.read_bytes()
    plain = bim_blend.handle(dict(request, packResources=False))["resources"]
    assert plain["packed"] == 1 and not plain["requested"], plain
    assert plain["external"]["count"] == 2 and plain["missing"]["names"] == ["Mármol.png"], plain
    job = bim_blend.handle(dict(request, packResources=True))
    result = bim_blend.finish(job)
    report = result["resources"]
    assert report["requested"] and report["packed"] == 2, report
    assert report["missing"] == {"count": 1, "names": ["Mármol.png"]}, report
    assert report["external"] == {"count": 1, "names": ["Video001.png"]}, report
    assert not Path(job.tmp.name).exists() and original.read_bytes() == before
    assert bpy.data.filepath == str(original) and wood.filepath == "//Roble.png" and not wood.packed_file
    with patch.object(bim_blend.subprocess, "run", side_effect=OSError()):
        failed = bim_blend.handle(dict(request, packResources=True))
        try:
            bim_blend.finish(failed)
        except LinkError as exc:
            assert exc.code == "BLEND_PACK_FAILED"
        else:
            raise AssertionError("Failed pack must not fall back to uploading an external copy")
        assert not Path(failed.tmp.name).exists()
    raw = base64.b64decode(result["base64"])
    assert len(raw) == result["size"] and hashlib.sha256(raw).hexdigest() == result["digest"]
    (root / "Roble.png").unlink()
    (root / "Video001.png").unlink()
    with patch.object(bpy.utils, "user_resource", return_value=folder), \
            patch.object(bim_blend, "_check_open", return_value="ok"):
        reopened = bim_blend.handle(dict(result, operation="open", current="ok", confirmed=True,
                                         model=request["model"]))["resources"]
    assert bpy.data.images["Roble"].packed_file.data == pixels
    assert reopened["missing"]["count"] == 2 and not reopened["external"]["count"], reopened
    assert bpy.data.images["Metal"].packed_file
    assert len(bim_resources._group({f"/private/{i}.png" for i in range(12)})["names"]) == 10
    # An incomplete UDIM may be reported as a fully packed image by blend_paths.
    for number in [1001, 1002]:
        bpy.data.images.remove(texture(f"Fabric.{number}"))
    saved = Path(bpy.data.filepath).parent / "Fabric.1001.png"
    tiles = bpy.data.images.load(str(saved))
    tiles.source = "TILED"
    tiles.filepath = "//Fabric.<UDIM>.png"
    tiles.tiles.new(1002)
    tiles.use_fake_user = True
    saved.with_name("Fabric.1002.png").unlink()
    try:
        bpy.ops.file.pack_all()
    except RuntimeError:
        pass
    assert "Fabric.1002.png" in bim_resources.report()["missing"]["names"]
    assert "Fabric.1001.png" not in bim_resources.report()["missing"]["names"]

# The library itself can travel even when one of its own assets stays external.
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "Textures.blend"))
    material = bpy.data.materials.new("Paint")
    material.use_nodes = True
    material.node_tree.nodes.new("ShaderNodeTexImage").image = texture("Nested")
    bpy.data.libraries.write(str(root / "Surfaces.blend"), {material})
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "Building.blend"))
    with bpy.data.libraries.load(str(root / "Surfaces.blend"), link=True, relative=True) as (_, target):
        target.materials = ["Paint"]
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.data.materials.append(target.materials[0])
    capture = bim_ai.capture_model({"syncSelection": True})
    request = dict(operation="copy", model=capture["source"]["model"], snapshot=capture["snapshot"],
                   packResources=True)
    result = bim_blend.finish(bim_blend.handle(request))
    assert result["resources"]["packed"] == 1, result["resources"]
    assert result["resources"]["external"]["names"] == ["Nested.png"], result["resources"]
    assert not bpy.data.libraries[0].packed_file
    (root / "Surfaces.blend").unlink()
    (root / "Nested.png").unlink()
    with patch.object(bpy.utils, "user_resource", return_value=folder), \
            patch.object(bim_blend, "_check_open", return_value="ok"):
        reopened = bim_blend.handle(dict(result, operation="open", current="ok", confirmed=True,
                                         model=request["model"]))["resources"]
    assert bpy.data.libraries[0].packed_file and bpy.data.materials["Paint"].use_nodes
    assert reopened["missing"]["names"] == ["Nested.png"], reopened
addon.unregister()
print("PASS isolated portable copy and fresh resource audit")
