"""Blender smoke test for group libraries containing a skinned, animated mesh."""
from pathlib import Path
import json
import sys
import tempfile
import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import bim_blend, bim_draft, bim_group_elements, character, bim
from lumora_blender.link import LinkError

with tempfile.TemporaryDirectory() as folder:
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(folder)/"Character.blend"))
    mesh = bpy.data.objects["Cube"]
    mesh.name = "Face"
    mesh["_lumora_bim"] = json.dumps({"class":"IfcWall","level":"Mezzanine","props":{"Cost":75}})
    mesh["Tag"] = "BIM-32"
    mesh["GlobalId"] = "piece"
    mesh.modifiers.new("Soft edges", "BEVEL").width = .04
    image = bpy.data.images.new("Skin", width=16, height=16)
    image.generated_color = (.6, .4, .3, 1.)
    image.filepath_raw = "//Skin.png"
    image.file_format = "PNG"
    image.save()
    texture = Path(folder) / "Skin.png"
    expected = texture.read_bytes()
    mat = bpy.data.materials.new("Portrait")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    photo = nodes.new("ShaderNodeTexImage")
    photo.image = image
    mat.node_tree.links.new(photo.outputs[0], nodes["Principled BSDF"].inputs[0])
    mesh.data.materials.clear()
    mesh.data.materials.append(mat)
    mesh.shape_key_add(name="Basis")
    for key in ["Blink.L","Blink.R","Smile","BrowsUp"]:
        mesh.shape_key_add(name=key).data[0].co.z += .1
    rig = bpy.data.objects.new("Skeleton", bpy.data.armatures.new("Skeleton"))
    bpy.context.collection.objects.link(rig)
    mesh.parent = rig
    pieces = [("head",mesh)]
    for i, role in enumerate(character.PARENTS):
        if role == "head":
            continue
        obj = bpy.data.objects.new("Private"+str(i), bpy.data.meshes.new("Private"))
        bpy.context.collection.objects.link(obj)
        obj.parent = rig
        obj.location.z = i+3
        obj.data.from_pydata([(-1,0,-1),(1,0,1)],[(0,1)],[])
        pieces.append((role,obj))
    bpy.context.view_layer.update()
    character.build_rig(bpy.context,rig,pieces)
    character.animate(bpy.context,rig,pieces,"greet")
    msg = dict(confirmed=True, model=bim_draft.model_key(), editable=True,
               members=[bim_draft._digest(["MESH","piece",None])])
    def denied():
        try:
            bim_group_elements.package(msg)
        except LinkError as error:
            assert error.code=="BLEND_GROUP_UNSUPPORTED"
            return
        raise AssertionError("Unexpected export")
    foreign = mesh.modifiers.new("Unrelated","BOOLEAN")
    foreign.object = pieces[-1][1]
    denied()
    mesh.modifiers.remove(foreign)
    mesh.driver_add("rotation_euler",0)
    denied()
    mesh.driver_remove("rotation_euler",0)
    mesh.animation_data_clear()
    packed = bim_blend.finish(bim_group_elements.package(msg))
    assert packed["name"].startswith("Editables-")
    assert "_lumora_group_member" not in mesh
    bpy.ops.wm.read_factory_settings(use_empty=True)
    texture.unlink()
    doc = bim_blend.bim_activity.status()["document"]
    result = bim_blend.handle(dict(packed, operation="importElements", group="Editable", total=1,
                            document=doc, confirmed=True, model=msg["model"], editable=True))
    assert result["selected"] == 1 and len(bpy.data.objects)==2
    face = bpy.context.active_object
    assert face.active_material.node_tree.nodes["Image Texture"].image.packed_file.data == expected
    rig = face.parent
    assert rig.type=="ARMATURE" and len(rig.data.bones)==15
    assert face.modifiers[0].type=="BEVEL" and face.modifiers[1].object==rig
    assert face.vertex_groups["head"].weight(0)==1
    assert face["Tag"]=="BIM-32" and bim.metadata(face)==("IfcWall","Mezzanine")
    assert bim.properties(face)["Cost"]==75
    assert face.data.shape_keys.animation_data.action and rig.animation_data.action
    bpy.context.scene.frame_set(39)
    assert face.data.shape_keys.key_blocks["Smile"].value>.65
    assert rig.pose.bones["upper_arm.L"].rotation_quaternion.angle>.5
print("PASS editable group, BIM, modifiers, automatic rig closure, gestures and face animation")
