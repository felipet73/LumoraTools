"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_compare.py"""
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim_blend, bim_compare, bim_draft
from lumora_blender.link import LinkError


def check_error(code, message):
    try:
        bim_compare.handle(message)
        raise AssertionError(code)
    except LinkError as e:
        assert e.code == code, (e.code, code)


def cube(name, location):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    return obj


def copy_file(path):
    bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False)
    raw = path.read_bytes()
    return ({"name": path.name, "scene": bpy.context.scene.name, "size": len(raw),
             "digest":hashlib.sha256(raw).hexdigest()}, base64.b64encode(raw).decode("ascii"))


def texture(path, color):
    image = bpy.data.images.new("Acabado", width=16, height=16)
    image.generated_color = color
    image.filepath_raw = str(path)
    image.file_format = 'PNG'
    image.save()
    image.pack()
    return image


def versions(folder):
    path = folder / "Prueba.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    gone = cube("Demolido", (-4, 0, 0))
    wall = cube("Muro", (0, 0, 0))
    wall["GlobalId"] = "ABC123"
    wall["_lumora_bim"] = json.dumps({"class":"IfcWall", "level":"PB", "props":{"Costo":10}})
    cube("Igual", (4, 4, 0))
    surface = cube("Material", (-4, 4, 0))
    mat = bpy.data.materials.new("Pintura")
    surface.data.materials.append(mat)
    mat.use_nodes = True
    photo = cube("Imagen", (0, 4, 0))
    textured = bpy.data.materials.new("Porcelanato")
    photo.data.materials.append(textured)
    textured.use_nodes = True
    node = textured.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = texture(folder / "acabado.png", (1,0,0,1))
    deformed = cube("Pieza", (0, 8, 0))
    moved = cube("Puerta", (-4, 8, 0))
    first = copy_file(path)
    bpy.data.objects.remove(gone, do_unlink=True)
    cube("Nuevo", (4,0,0))
    wall.name = "Muro revisado"
    wall["_lumora_bim"] = json.dumps({"class":"IfcWall", "level":"P1", "props":{"Costo":15}})
    mat.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value = .2
    bpy.data.images.remove(node.image)
    node.image = texture(folder / "acabado.png", (0,0,1,1))
    deformed.data.vertices[0].co.x += .4
    moved.location.z += 1
    return first, copy_file(path)


def check(folder):
    first, second = versions(folder)
    model = bim_draft.model_key()
    before = (bpy.data.filepath, bpy.data.is_dirty, len(bpy.data.objects))
    start = {"operation":"begin", "model":model, "base":first[0], "target":second[0]}
    token = bim_compare.handle(start)
    check_error("BIM_DRAFT_CHANGED",{**token, "operation":"stage","side":"to"})
    check_error("BLEND_INTEGRITY",{**token,"operation":"stage","side":"from","base64":second[1]})
    check_error("BIM_DRAFT_CHANGED",{**start,"model":"invalid"})
    bim_compare.handle({**token,"operation":"stage","side":"from","base64":first[1]})
    job = bim_compare.handle({**token,"operation":"stage","side":"to","base64":second[1]})
    assert bim_blend.finish(job)["ready"]
    del job
    result = bim_compare.handle({**token,"operation":"preview"})
    data = {r["name"]:r for r in result["rows"]}
    assert result["unchanged"] == 1, result
    assert data["Nuevo"]["status"] == "added"
    assert data["Demolido"]["status"] == "removed"
    assert data["Material"]["changes"] == ["materials"], data
    assert ["Pintura · Principled BSDF · Roughness", "0.5", "0.2"] in data["Material"]["fields"], data["Material"]
    assert data["Imagen"]["changes"] == ["textures"], data
    assert data["Imagen"]["contentChanged"] == ["Acabado"]
    assert not data["Imagen"]["uvChanged"]
    assert data["Pieza"]["changes"] == ["geometry"]
    assert data["Puerta"]["changes"] == ["transform"]
    assert data["Muro revisado"]["previousName"] == "Muro"
    assert ["BIM.Costo","10","15"] in data["Muro revisado"]["fields"]
    assert ["BIM.level","PB","P1"] in data["Muro revisado"]["fields"]
    assert str(folder) not in json.dumps(result)
    root = bim_compare._current.root
    assert all(r["draw"]["count"] == 36 for r in bim_compare._current.rows)
    assert not list(root.glob("*.blend"))
    bim_compare.handle({"operation":"close","token":"stale"})
    assert root.exists()
    bim_compare.handle({**token,"operation":"close"})
    assert not root.exists()
    assert before == (bpy.data.filepath, bpy.data.is_dirty, len(bpy.data.objects))
    print("PASS private comparison, added, removed, renamed, BIM, geometry, transform, shader and same-name packed image")


if __name__ == "__main__":
    addon.register()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
    addon.unregister()
