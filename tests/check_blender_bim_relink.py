"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_relink.py"""
import base64
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
from unittest.mock import patch
import wave

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim_ai, bim_blend, bim_resources
from lumora_blender.link import LinkError


def call(operation, **values):
    return bim_blend.handle({"operation": operation, "token": token, **values})


def reject(code, operation, **values):
    try:
        call(operation, **values)
    except LinkError as e:
        assert e.code == code, e.code
    else:
        raise AssertionError(code)


def data(name, raw):
    return {"name": name, "size": len(raw), "digest": hashlib.sha256(raw).hexdigest(),
            "base64": base64.b64encode(raw).decode("ascii")}


addon.register()
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    path = root / "Casa.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    for i in range(13):
        image = bpy.data.images.new(f"Árbol{i}", width=32, height=32)
        image.generated_color = (0.3, 0.6, 0.9, 1)
        image.filepath_raw = f"//Árbol{i}.png"
        image.file_format = "PNG"
        image.save()
        image.use_fake_user = True
    image.pack()
    # Two different missing resources with the same basename must stay unresolved.
    for sub in ["a", "b"]:
        im = bpy.data.images.load(str(root / "Árbol1.png"), check_existing=False)
        im.filepath_raw = f"//{sub}/same.png"
        im.use_fake_user = True
    capture = bim_ai.capture_model({"syncSelection": True})
    model = capture["source"]["model"]
    copy = bim_blend.handle(dict(operation="copy", model=model, snapshot=capture["snapshot"]))
    with patch.object(bpy.utils, "user_resource", return_value=folder), \
            patch.object(bim_blend, "_check_open", return_value="ok"):
        opened = bim_blend.handle(dict(copy, operation="open", current="ok", confirmed=True, model=model))
    token = opened["linkToken"]
    saved = Path(bpy.data.filepath)
    raw = (root / "Árbol1.png").read_bytes()
    assert opened["resources"]["missing"]["count"] == 14, opened
    reject("BIM_DRAFT_CHANGED", "locate", token="previous")
    first = call("locate")
    assert len(first["names"]) == 12 and "same.png" not in first["names"], first
    transfer = first["transfer"]
    for invalid in ("../Árbol1.png", "C:\\file.png", "example.py", "other.png", "Árbol12.png", "same.png"):
        reject("INVALID_FILE", "stage", transfer=transfer, **data(invalid, raw))
    reject("BLEND_INTEGRITY", "stage", transfer=transfer, **{**data("Árbol1.png", raw), "digest": "0"*64})
    reject("INVALID_FILE", "stage", transfer=transfer, **data("Árbol1.png", b"not an image"))
    call("cancelRelink", transfer=transfer)
    transfer = call("locate")["transfer"]
    images = set(bpy.data.images.keys())
    reject("INVALID_FILE", "preview", transfer=transfer, **data("../Árbol1.png", raw))
    reject("INVALID_FILE", "preview", transfer=transfer, **data("Árbol1.png", b"invalid"))
    preview = call("preview", transfer=transfer, **data("Árbol1.png", raw))
    assert (preview["width"], preview["height"]) == (32, 32)
    assert base64.b64decode(preview["png"]).startswith(b"\x89PNG")
    assert set(bpy.data.images.keys()) == images
    assert bpy.data.images["Árbol1"].filepath == "//Árbol1.png"
    assert not list(saved.parent.glob(".lumora-*"))
    assert call("relink", transfer=transfer)["linked"] == 0
    transfer = call("locate")["transfer"]
    call("stage", transfer=transfer, **data("Árbol1.png", raw))
    call("cancelRelink", transfer=transfer)
    assert not list(saved.parent.glob(".lumora-*"))
    reject("BIM_DRAFT_CHANGED", "relink", transfer=transfer)
    transfer = call("locate")["transfer"]
    call("stage", transfer=transfer, **data("Árbol1.png", raw))
    (saved.parent / "Árbol1.png").write_bytes(raw)
    reject("BIM_DRAFT_CHANGED", "relink", transfer=transfer)
    assert (saved.parent / "Árbol1.png").read_bytes() == raw
    transfer = call("locate")["transfer"]
    for name in ("Árbol0.png", "Árbol11.png"):
        call("stage", transfer=transfer, **data(name, raw))
    result = call("relink", transfer=transfer)
    assert result["linked"] == 2 and result["resources"]["missing"]["count"] == 11, result
    assert bpy.data.images["Árbol1"].filepath == "//Árbol1.png"
    assert bpy.data.images["Árbol12"].packed_file
    assert bpy.data.images["Árbol0"].size[:] == (32, 32)
    assert saved.read_bytes() == base64.b64decode(copy["base64"])
    assert bpy.data.images["Árbol0"].filepath.startswith("//Lumora-")
    restored = call("locate")
    assert "Árbol0.png" not in restored["names"] and len(restored["names"]) == 9
    call("stage", transfer=restored["transfer"], **data("Árbol2.png", raw))
    bpy.ops.wm.save_as_mainfile(filepath=str(saved))
    bpy.ops.wm.open_mainfile(filepath=str(saved), load_ui=False, use_scripts=False)
    reject("BIM_DRAFT_CHANGED", "relink", transfer=restored["transfer"])
    assert not list(saved.parent.glob(".lumora-*"))
    assert bpy.data.images["Árbol0"].size[:] == (32, 32)
    assert bim_resources.report()["missing"]["count"] == 11
    # UDIMs share their path. A partial set must not change the image.
    for number in (1001, 1002):
        (saved.parent / f"tiles.{number}.png").write_bytes(raw)
    tiles = bpy.data.images.load(str(saved.parent / "tiles.1001.png"))
    tiles.source = "TILED"
    tiles.filepath = "//tiles.<UDIM>.png"
    tiles.tiles.new(1002)
    tiles.use_fake_user = True
    hdr = bpy.data.images.new("Light", width=768,height=256,float_buffer=True)
    hdr.filepath_raw="//light.exr"
    hdr.file_format="OPEN_EXR"
    hdr.save()
    hdr.use_fake_user=True
    wav_path = saved.parent / "sound.wav"
    with wave.open(str(wav_path), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(1024))
    sound = bpy.data.sounds.load(str(wav_path))
    sound.use_fake_user = True
    wav = wav_path.read_bytes()
    bpy.ops.wm.save_as_mainfile(filepath=str(saved))
    wav_path.unlink()
    hdr_bytes = (saved.parent / "light.exr").read_bytes()
    (saved.parent / "light.exr").unlink()
    for number in (1001, 1002):
        (saved.parent / f"tiles.{number}.png").unlink()
    copy = data(saved.name, saved.read_bytes())
    with patch.object(bpy.utils, "user_resource", return_value=folder), \
            patch.object(bim_blend, "_check_open", return_value="ok"):
        opened = bim_blend.handle(dict(copy, operation="open", current="ok", confirmed=True, model=model,
                                       scene=bpy.context.scene.name))
    token = opened["linkToken"]
    transfer = call("locate")["transfer"]
    preview = call("preview", transfer=transfer, **data("light.exr", hdr_bytes))
    assert (preview["width"],preview["height"]) == (768,256)
    assert struct.unpack(">II",base64.b64decode(preview["png"])[16:24]) == (384,128)
    call("stage", transfer=transfer, **data("tiles.1001.png", raw))
    result = call("relink", transfer=transfer)
    assert result["linked"] == 0
    assert bpy.data.images["tiles.1001.png"].filepath == "//tiles.<UDIM>.png"
    transfer = call("locate")["transfer"]
    for name in ("tiles.1001.png", "tiles.1002.png"):
        call("stage", transfer=transfer, **data(name, raw))
    call("stage", transfer=transfer, **data("sound.wav", wav))
    result = call("relink", transfer=transfer)
    assert result["linked"] == 3 and result["resources"]["missing"]["count"] == opened["resources"]["missing"]["count"] - 3, result
    assert bpy.data.images["tiles.1001.png"].size[:] == (32, 32)
    assert Path(bpy.path.abspath(bpy.data.sounds[0].filepath)).read_bytes() == wav
addon.unregister()
print("PASS guarded recovery, duplicates, cancellation, partial repair and reopen")
