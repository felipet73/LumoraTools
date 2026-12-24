"""Run in headless Blender. Emit a real textured IFC for viewer/IFC validation."""
import bpy
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import scene

cube = bpy.context.active_object
cube.name = 'Muro'
cube.scale.x = -1
cube.data.materials.clear()
mat = bpy.data.materials.new('Damero')
mat.use_nodes = True
cube.data.materials.append(mat)
tree = mat.node_tree
image = bpy.data.images.new('Azulejos', 64, 64)
image.pixels[:] = [v for y in range(64) for x in range(64)
                   for v in ((.01, .13, .7, 1) if (x // 4 + y // 4) % 2 else (1, .65, .05, 1))]
image.update()
node = tree.nodes.new('ShaderNodeTexImage')
node.image = image
tree.links.new(node.outputs['Color'], tree.nodes.get('Principled BSDF').inputs['Base Color'])
bpy.context.view_layer.update()
data = scene.collect(textures=True)['objects'][0]
assert data['uvs'][0][1] == tuple(tuple(cube.data.uv_layers.active.data[i].uv)
                                   for i in reversed(cube.data.loop_triangles[0].loops))
mapping = tree.nodes.new('ShaderNodeMapping')
mapping.inputs['Scale'].default_value = (2, 2, 1)
source = tree.nodes.new('ShaderNodeTexCoord')
tree.links.new(source.outputs['UV'], mapping.inputs['Vector'])
tree.links.new(mapping.outputs['Vector'], node.inputs['Vector'])
bpy.context.view_layer.update()
scaled = scene.collect(textures=True)['objects'][0]
assert scaled['uvs'][0][1] == tuple((u * 2, v * 2) for u, v in data['uvs'][0][1])
raw = scene.ifc_bytes()
assert raw.count(b'IFCIMAGETEXTURE(') == 1 and b'data:image/png;base64,' in raw
assert raw.count(b'IFCINDEXEDTRIANGLETEXTUREMAP(') == 2
assert raw.count(b'IFCSTYLEDITEM(') == 2 and raw.count(b'IFCWALL(') == 1
if os.environ.get('LUMORA_IFC_TEST'):
    Path(os.environ['LUMORA_IFC_TEST']).write_bytes(raw)
print('PASS Blender UV, mirrored mesh, texture and fallback')
