"""Metric section sweeps and scene-local clash checks. No temporary Blender objects."""
import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import bim, cad_spatial

OBSTACLES = ("IfcWall", "IfcBeam", "IfcColumn", "IfcSlab", "IfcFooting", "IfcPile", "IfcReinforcingBar", "IfcPipe", "IfcDuct", "IfcCable",
             "IfcValve", "IfcFlow", "IfcSanitary", "IfcLightFixture", "IfcElectric", "IfcOutlet",
             "IfcAirTerminal", "IfcPump", "IfcFan", "IfcDistribution", "IfcChiller")


def obstacle(obj):
    if obj.get("_lumora_rebar_group") and obj.type == 'CURVE':
        return True
    return obj.type == 'MESH' and (bim.metadata(obj)[0].startswith(OBSTACLES)
                                   or obj.name.startswith(OBSTACLES))


def profile(obj, scale):
    """The start cap is always square to the axis, even after a mitred turn."""
    mw = obj.matrix_world.to_3x3()
    verts = obj.data.vertices

    def size(i):
        return (mw @ (verts[i].co-verts[0].co)).length*scale

    if bim.metadata(obj)[0] == "IfcPipeSegment":
        return size(8), None
    return size(1), size(3)


def sweep(path, width, height, gap=0., side=None):
    """Parallel transport an upright profile. Adjacent spans share one cut ring."""
    pts = list(map(Vector, path))
    axes = [(b-a).normalized() for a,b in zip(pts,pts[1:])]
    if not axes or any(not axis.length for axis in axes):
        return None
    if side is None:
        side = Vector((0,0,1)).cross(axes[0]).normalized()
    if not side.length:
        side = Vector((1,0,0))
    up = axes[0].cross(side)
    w = width/2 + gap
    if height is None:
        offsets = [(side*math.cos(k*math.pi/8)+up*math.sin(k*math.pi/8))*w for k in range(16)]
    else:
        h = height/2 + gap
        offsets = [side*x + up*y for x,y in ((-w,-h),(w,-h),(w,h),(-w,h))]
    n = len(offsets)
    vertices = [pts[0]+v-axes[0]*gap for v in offsets]
    faces = [tuple(reversed(range(n)))]
    for i, axis in enumerate(axes):
        end = pts[i+1]
        if i+1 == len(axes):
            ring = [end + v + axis*gap for v in offsets]
        else:
            after = axes[i+1]
            bisector = axis+after
            denom = axis.dot(bisector)
            if denom < .0001:
                return None
            ring = [end + v - axis*(v.dot(bisector)/denom) for v in offsets]
            rotate = axis.rotation_difference(after)
            offsets = [rotate @ v for v in offsets]
        if any(axis.dot(v-u) <= 1e-6 for u,v in zip(vertices[-n:], ring)):
            return None  # Inverted inside faces at a turn tighter than its section.
        vertices.extend(ring)
        for k in range(n):
            a, b = i*n+k, i*n+(k+1)%n
            faces.append((a,b,b+n,a+n))
    faces.append(tuple(range(len(vertices)-n,len(vertices))))
    return vertices, faces


def _bounds(vertices):
    coords = list(zip(*vertices))
    return tuple(map(min,coords)), tuple(map(max,coords))


def _inside(tree, point):
    # Surface intersection misses solids entirely inside another closed solid.
    # Odd/even ray test does not depend on mirrored objects' face orientation.
    ray = Vector((.831,.347,.431)).normalized()
    for i in range(128):
        hit, _, _, _ = tree.ray_cast(point, ray)
        if hit is None:
            return i % 2 == 1
        point = hit + ray*.00001
    return True


class Scene:
    """Broad phase on bounds, triangle BVHs only for nearby evaluated meshes."""
    def __init__(self, scene, scale):
        self.scale = scale
        self.graph = bpy.context.evaluated_depsgraph_get()
        self.boxes, self.trees, self.changed = {}, {}, set()
        for obj in scene.objects:
            if obstacle(obj):
                evaluated = obj.evaluated_get(self.graph) if obj.type=="CURVE" or obj.modifiers or obj.data.shape_keys else obj
                self.boxes[obj] = _bounds([(evaluated.matrix_world @ Vector(p))*scale
                                           for p in evaluated.bound_box])
        self._index()

    def _index(self):
        self.index = cad_spatial.Index([(lo,hi,0,obj) for obj,(lo,hi) in self.boxes.items()], 3)
        self.changed.clear()

    def replace(self, obj, vertices):
        self.boxes[obj] = _bounds(vertices)
        self.trees.pop(obj, None)
        self.changed.add(obj)
        if len(self.changed) >= max(32, len(self.boxes)**.5):
            self._index()

    def _tree(self, obj):
        if obj not in self.trees:
            other = obj.evaluated_get(self.graph) if obj.type=="CURVE" or obj.modifiers or obj.data.shape_keys else obj
            convert = obj.type=="CURVE"
            mesh = other.to_mesh() if convert else other.data
            try:
                if not mesh or not mesh.polygons:
                    return None, None
                verts = [(other.matrix_world @ v.co)*self.scale for v in mesh.vertices]
                self.trees[obj] = (BVHTree.FromPolygons(verts, [p.vertices[:] for p in mesh.polygons]), verts[0])
            finally:
                if convert:
                    other.to_mesh_clear()
        return self.trees[obj]

    def hits(self, shape, ignore):
        vertices, faces = shape
        lo, hi = _bounds(vertices)
        tree, hits = None, []
        for obj in (set(self.index.intersect(lo,hi)) | self.changed) - ignore:
            a,b = self.boxes[obj]
            if any(y<u or x>v for x,y,u,v in zip(lo,hi,a,b)):
                continue
            other, first = self._tree(obj)
            if other is None:
                continue
            if tree is None:
                tree = BVHTree.FromPolygons(vertices, faces)
            if tree.overlap(other) or _inside(other,vertices[0]) or _inside(tree,first):
                hits.append(obj)
        return sorted(hits, key=lambda o:o.name)


def outside_joints(path, width, height, gap, contacts, other, scale):
    """Check a connected neighbour too, except locally at its actual takeoffs."""
    other_width, other_height = profile(other, scale)
    reach = (math.hypot(width, height or 0) + math.hypot(other_width, other_height or 0))/2 + 2*gap + .001
    for start, end in zip(path,path[1:]):
        a, b = Vector(start), Vector(end)
        length, axis = (b-a).length, (b-a).normalized()
        intervals = []
        for p in contacts:
            offset = Vector(p)-a
            t = offset.dot(axis)
            if (offset - axis*t).length < reach:
                intervals.append((t-reach, t+reach))
        cursor = 0
        for lo,hi in sorted(intervals)+[(length,length)]:
            if min(lo,length) > cursor+.0001:
                yield sweep([a+axis*cursor, a+axis*min(lo,length)],width,height,gap)
            cursor = max(cursor,hi)
            if cursor >= length:
                break
