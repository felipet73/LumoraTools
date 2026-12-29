"""Blender bridge for opt-in meshes and independent sight diagnostics."""

import json
from hashlib import sha256
from pathlib import Path
from struct import pack

import bpy
from bpy_extras.io_utils import ImportHelper
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import site_review as site

FLAG = "Lumora.ObstaculoVial"
TAG = "Lumora.Visuales"


def eligible(o):
    return (
        o
        and o.type == "MESH"
        and o.mode == "OBJECT"
        and not o.library
        and not any(key in o for key in (TAG, "Lumora.Masa", "Lumora.Rasante"))
        and not o.get(site.PART, "").startswith(("TIN/", "CORRIDOR/"))
    )


class Obstacles:
    """Build one spatial index per evaluated mesh, once for the entire search."""

    def __init__(self, ctx):
        self.trees = []
        scale = ctx.scene.unit_settings.scale_length
        graph = ctx.evaluated_depsgraph_get()
        digest = sha256()
        for obj in sorted((o for o in ctx.scene.objects if o.get(FLAG)), key=lambda o: o.name):
            if not eligible(obj):
                raise ValueError("Revisa el obstáculo vial en modo Objeto · " + obj.name)
            ev = obj.evaluated_get(graph)
            mesh = ev.data
            mesh.calc_loop_triangles()
            pts = [(ev.matrix_world @ p.co) * scale for p in mesh.vertices]
            faces = [tuple(t.vertices) for t in mesh.loop_triangles]
            if not faces:
                raise ValueError("Obstáculo sin caras · " + obj.name)
            digest.update(obj.name.encode())
            digest.update(pack("<II", len(pts), len(faces)))
            for p in pts:
                digest.update(pack("<fff", *p))
            for f in faces:
                digest.update(pack("<III", *f))
            self.trees.append((obj.name, BVHTree.FromPolygons(pts, faces, all_triangles=True)))
        self.count = len(self.trees)
        self.stamp = digest.hexdigest()

    def cast(self, a, b):
        origin = Vector(a)
        d = Vector(b) - origin
        length = d.length
        if not length:
            return None
        nearest = None
        for name, tree in self.trees:
            distance = tree.ray_cast(origin, d.normalized(), length)[3]
            if distance is not None and (nearest is None or distance / length < nearest[0]):
                nearest = (distance / length, "BIM · " + name)
        return nearest


class LUMORA_OT_sight_obstacle(bpy.types.Operator):
    bl_idname = "lumora.sight_obstacle"
    bl_label = "Obstáculos de visibilidad"
    bl_description = "Incluye o retira las mallas seleccionadas del próximo cálculo vial, incluso ocultas"
    bl_options = {"UNDO"}
    include: bpy.props.BoolProperty(default=True)

    def execute(self, ctx):
        items = [o for o in ctx.selected_objects if eligible(o)]
        if not items:
            return {"CANCELLED"}
        for o in items:
            if self.include:
                o[FLAG] = True
            elif FLAG in o:
                del o[FLAG]
        self.report({"INFO"}, f"{len(items)} mallas · vuelve a calcular la rasante")
        return {"FINISHED"}


def render(ctx, corridor, plan, revision):
    """Replace only unedited diagnostics. Recomputed rays never change the road."""
    sight = plan["grade"]["nevi"]["sight"]
    uid = site._digest([corridor[site.SOURCE], corridor[site.PART], plan["region"]])
    previous = {}
    for obj in ctx.scene.objects:
        if obj.get(TAG) != uid:
            continue
        key = obj.get("Lumora.Estado")
        if key in previous or not site._stamp(obj) or site._stamp(obj) != obj.get("Lumora.Sello"):
            raise ValueError("Se conserva la visual editada. Revisa sus copias o cambios locales.")
        previous[key] = obj
    scale = ctx.scene.unit_settings.scale_length
    groups = {
        "Bloqueada": ((1, 0.07, 0.02, 1), []),
        "Parcial": ((1, 0.55, 0.02, 1), []),
        "Libre": ((0.02, 0.85, 0.44, 1), []),
    }
    for ray in sight["rays"]:
        key = "Bloqueada" if "hit" in ray else "Parcial" if ray["partial"] or not ray["covered"] else "Libre"
        groups[key][1].append(ray)
    for key, (color, rays) in groups.items():
        obj = previous.get(key)
        if not rays:
            if obj:
                obj.hide_viewport = True
                obj["Visuales"] = 0
                obj["Lumora.Rayos"] = "[]"
                obj["Lumora.Revision"] = revision
            continue
        pts, faces = [], []

        def segment(a, b):
            start, end = Vector(a), Vector(b)
            tangent = (end - start).normalized()
            if not tangent.length:
                return
            u = tangent.orthogonal().normalized() * 0.024
            v = tangent.cross(u)
            i = len(pts)
            for point in (start, end):
                pts.extend(tuple((point + d) / scale) for d in (u, v, -u, -v))
            for j in range(4):
                k = (j + 1) % 4
                faces.append((i + j, i + k, i + k + 4, i + j + 4))

        for r in rays:
            segment(r["a"], r.get("hit", r["b"]))
            if "hit" in r:
                pt = Vector(r["hit"])
                for axis in ((0.25, 0, 0), (0, 0.25, 0), (0, 0, 0.25)):
                    segment(pt - Vector(axis), pt + Vector(axis))
        mesh = bpy.data.meshes.new("Visibilidad · " + key)
        mesh.from_pydata(pts, [], faces)
        material = bpy.data.materials.get("Lumora · Visual " + key)
        if material is None or tuple(round(x, 2) for x in material.diffuse_color) != color:
            material = bpy.data.materials.new("Lumora · Visual " + key)
            material.diffuse_color = color
        mesh.materials.append(material)
        mesh.update()
        if obj:
            old = obj.data
            obj.data = mesh
            if not old.users:
                bpy.data.meshes.remove(old)
        else:
            obj = bpy.data.objects.new("Visibilidad · " + key + " · " + plan["region"], mesh)
            ctx.collection.objects.link(obj)
        obj.hide_viewport = False
        obj.color = color
        obj.show_in_front = True
        obj.hide_render = True
        obj[TAG] = uid
        obj["Lumora.Estado"] = key
        obj["Lumora.Revision"] = revision
        obj["Lumora.Rayos"] = json.dumps(rays, ensure_ascii=False)
        obj["Visuales"] = len(rays)
        ctx.view_layer.update()
        obj["Lumora.Sello"] = site._stamp(obj)
    return sight


class LUMORA_OT_sight_review(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.sight_review"
    bl_label = "Revisar visibilidad 3D"
    bl_description = (
        "Comprueba el JSON de diagnóstico o de masas y dibuja visuales independientes en la escena"
    )
    bl_options = {"UNDO"}
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        from .mass_chart import draw

        try:
            path = Path(self.filepath)
            if path.stat().st_size > 4194304:
                raise ValueError("Archivo demasiado grande.")
            plan = json.loads(path.read_text(encoding="utf-8-sig"))
            if not plan["config"]["grade"]["nevi"]["sight"]:
                raise ValueError("Activa la visibilidad 3D.")
            s = draw(ctx, plan, diagnostic=True)
            self.report(
                {"INFO"}, f"{len(s['rays'])} visuales · {s['blocked']} bloqueadas · {s['partial']} parciales"
            )
            return {"FINISHED"}
        except (
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            ValueError,
            ArithmeticError,
            RuntimeError,
            OSError,
        ) as exc:
            self.report({"WARNING"}, "Revisa el diagnóstico de visibilidad · " + str(exc))
            return {"CANCELLED"}
