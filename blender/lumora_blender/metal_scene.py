"""Editable profiles, hardware and conceptual bridge. Coordinates in metres."""

from math import atan2, cos, sin, pi, tan
from random import Random

import bpy
import bmesh
from mathutils import Vector, Matrix

X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def material(name, rgb, metal=0, rough=0.4, bump=0, frequency=1):
    mat = bpy.data.materials.new("LM · " + name)
    mat.diffuse_color = (*rgb, 1)
    mat.metallic = metal
    mat.roughness = rough
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    if bump:
        coord = tree.nodes.new("ShaderNodeTexCoord")
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = frequency
        noise.inputs["Detail"].default_value = 5
        node = tree.nodes.new("ShaderNodeBump")
        node.inputs["Distance"].default_value = bump
        node.inputs["Strength"].default_value = 0.55
        tree.links.new(coord.outputs["Object"], noise.inputs["Vector"])
        tree.links.new(noise.outputs["Fac"], node.inputs["Height"])
        tree.links.new(node.outputs["Normal"], shader.inputs["Normal"])
    return mat


def axes(direction):
    x = Vector(direction).normalized()
    y = (Z.cross(x) if abs(x.z) < 0.99 else Y).normalized()
    return Matrix((x, y, x.cross(y))).transposed()


class Kit:
    def __init__(self, scene, origin, animate=False):
        self.scene = scene
        self.scale = scene.unit_settings.scale_length
        self.origin = Vector(origin)
        self.root = bpy.data.collections.new("Lumora · Acero estructural")
        scene.collection.children.link(self.root)
        self.group = self.root
        self.animate = animate
        self.phase = 0
        self.dark = material("Perfil grafito", (0.052, 0.085, 0.118), 0.69, 0.32, 0.00016, 760)
        self.satin = material("Inox satinado", (0.52, 0.57, 0.62), 0.94, 0.235, 0.000045, 1200)
        self.polish = material("Inox pulido", (0.70, 0.76, 0.82), 0.98, 0.15)
        self.paint = material("Pintura marfil", (0.86, 0.825, 0.72), 0.26, 0.29)
        self.seal = material("Neopreno", (0.012, 0.018, 0.026), 0.12, 0.52)
        self.concrete = material("Hormigón", (0.54, 0.48, 0.407), 0, 0.81, 0.003, 46)
        self.line = material("Cobre", (0.85, 0.31, 0.056), 0.57, 0.34)

    def collection(self, name, phase=0):
        self.group = bpy.data.collections.new(name)
        self.root.children.link(self.group)
        self.phase = phase

    def part(self, name, points, faces, pos, mat, kind, bevel=0.002, rot=None, smooth=False):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([Vector(v) / self.scale for v in points], [], faces)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        if smooth:
            for f in mesh.polygons:
                f.use_smooth = len(f.vertices) == 4
        mesh.materials.append(mat)
        o = bpy.data.objects.new(name, mesh)
        self.group.objects.link(o)
        o.location = self.origin + Vector(pos) / self.scale
        if rot:
            o.rotation_euler = rot.to_euler()
        o["ifc_class"], o["ifc_storey"] = kind, self.group.name
        o["Estado"] = "Conceptual · verificar ingeniería y fabricación"
        if hasattr(o, "lumora_frame"):
            o.lumora_frame.exclude = True
        if bevel:
            mod = o.modifiers.new("Aristas mecanizadas", "BEVEL")
            mod.width = bevel / self.scale
            mod.segments = 3
            mod.harden_normals = True
            o.modifiers.new("Normales", "WEIGHTED_NORMAL")
        if self.animate and self.phase:
            start = self.phase
            finish = o.location.copy()
            o.location.z += min(4, 1 + 0.035 * start) / self.scale
            o.keyframe_insert("location", frame=start)
            o.location = finish
            o.keyframe_insert("location", frame=start + 25)
            for attr in ("hide_render", "hide_viewport"):
                setattr(o, attr, True)
                o.keyframe_insert(attr, frame=start - 1)
                setattr(o, attr, False)
                o.keyframe_insert(attr, frame=start)
        return o

    def extrude(self, name, center, length, polygon, mat, kind, rot=None, bevel=0.002, smooth=False):
        n = len(polygon)
        pts = [(x, y, z) for x in (-length / 2, length / 2) for y, z in polygon]
        faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
        faces.extend((i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n))
        return self.part(name, pts, faces, center, mat, kind, bevel, rot, smooth)

    def box(self, name, center, size, mat, kind="IfcPlate", rot=None, bevel=0.002):
        l, b, h = size
        return self.extrude(
            name,
            center,
            l,
            [(i * b / 2, j * h / 2) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))],
            mat,
            kind,
            rot,
            bevel,
        )

    def rod(self, name, a, b, r, mat=None, n=32, kind="IfcMechanicalFastener", bevel=0.0008):
        a, b = Vector(a), Vector(b)
        return self.extrude(
            name,
            (a + b) / 2,
            (b - a).length,
            [(r * cos(2 * pi * i / n), r * sin(2 * pi * i / n)) for i in range(n)],
            mat or self.satin,
            kind,
            axes(b - a),
            bevel,
            n > 10,
        )

    def profile(self, a, b, height, width, flange, web, mat, kind="IfcBeam"):
        a, b = Vector(a), Vector(b)
        w, h, t = width / 2, height / 2, web / 2
        poly = [(-w, -h), (w, -h), (w, -h + flange), (t, -h + flange), (t, h - flange), (w, h - flange)]
        obj = self.extrude(
            "Perfil I",
            (a + b) / 2,
            (a - b).length,
            poly + [(-y, -z) for y, z in poly],
            mat,
            kind,
            axes(b - a),
            0.002,
        )
        for k, v in zip(
            ("Canto", "Ancho", "Ala", "Alma", "Longitud"), (height, width, flange, web, (a - b).length)
        ):
            obj[k + "_mm"] = round(1000 * v, 2)
        return obj

    def bolt(self, center, direction, d, grip):
        from .metal_finish import fastener

        fastener(self, center, direction, d, grip)

    def splice(self, p, rotation, d):
        from .metal_finish import bead, perforated

        p = Vector(p)
        v = rotation @ X
        ys = (-0.094, 0.094)
        zs = (-0.278, -0.112, 0.112, 0.278)
        hole = d + (0.003 if d >= 0.024 else 0.002)
        for sign in (-1, 1):
            perforated(
                self,
                "Placa de extremo",
                p + sign * 0.014 * v,
                rotation,
                0.32,
                0.65,
                0.027,
                ys,
                zs,
                hole,
                self.paint,
            )
            for side in (-1, 1):
                bead(
                    self,
                    p + rotation @ Vector((sign * 0.0275, -0.12, side * 0.23)),
                    rotation @ Y,
                    sign * v,
                    rotation @ (side * Z),
                    0.24,
                    0.007,
                )
                r = Matrix((Y, X, -Z)).transposed()
                self.extrude(
                    "Cartela",
                    p + rotation @ Vector((0, 0.021 * sign, 0)),
                    0.014,
                    [
                        (0.028 * sign, -side * 0.21),
                        (0.19 * sign, -side * 0.21),
                        (0.028 * sign, -side * 0.075),
                    ],
                    self.paint,
                    "IfcPlate",
                    rotation @ r,
                )
        perforated(self, "Junta", p, rotation, 0.316, 0.646, 0.001, ys, zs, hole, self.dark)
        for y in ys:
            for z in zs:
                self.bolt(p + rotation @ Vector((0, y, z)), v, d, 0.055)

    def eye(self, name, center, thickness, outline, rot, pin, z):
        # Both perimeters have one point per ray about the pin axis.
        outline = sorted(outline, key=lambda v: atan2(v[1] - z, v[0]))
        angles = [atan2(b - z, a) for a, b in outline]
        radius = pin * 0.5 + 0.00065
        inner = [(radius * cos(u), z + radius * sin(u)) for u in angles]
        n = len(inner)
        pts = [
            (x, y, h) for x in (-thickness / 2, thickness / 2) for loop in (outline, inner) for y, h in loop
        ]
        faces = []
        for i in range(n):
            j = (i + 1) % n
            for a, b in ((0, n), (n, 3 * n), (3 * n, 2 * n), (2 * n, 0)):
                faces.append((a + i, b + i, b + j, a + j))
        self.part(name, pts, faces, center, self.satin, "IfcPlate", 0.0012, rot)

    def hanger(self, base, height, pin, bolt):
        p = Vector(base)
        from .metal_finish import bead, perforated

        perforated(
            self,
            "Placa base",
            p + Z * 0.012,
            axes(Z),
            0.36,
            0.34,
            0.024,
            (-0.133, 0.133),
            (-0.128, 0.128),
            bolt + (0.003 if bolt >= 0.024 else 0.002),
            self.satin,
        )
        for i in (-1, 1):
            for j in (-1, 1):
                bead(self, p + 0.01 * i * X + 0.021 * j * Y + 0.024 * Z, i * X, j * Y, Z, 0.104, 0.007)
                self.bolt(p + Vector((i * 0.128, j * 0.133, 0.002)), Z, bolt, 0.044)
        # Tapered lug and two outer fork plates, with a machined pin.
        r = Matrix((Y, -X, Z)).transposed()
        eye = 0.315
        outline = [(-0.115, 0.024), (0.115, 0.024)] + [
            (0.069 * cos(i * pi / 24), eye + 0.069 * sin(i * pi / 24)) for i in range(25)
        ]
        outline.extend((0.115 * i / 12, 0.024) for i in range(-11, 12))
        for s in (-1, 1):
            outline.extend(
                (s * (0.115 - 0.046 * i / 18), 0.024 + (eye - 0.024) * i / 18) for i in range(1, 18)
            )
        self.eye("Oreja central", p, 0.042, outline, r, pin, eye)
        for s in (-1, 1):
            outline = (
                [(-0.036, eye + 0.162)]
                + [(0.073 * cos(i * pi / 24), eye + 0.073 * sin(i * pi / 24)) for i in range(24, 49)]
                + [(0.036, eye + 0.162)]
            )
            outline.extend((0.036 * i / 8, eye + 0.162) for i in range(-7, 8))
            for side in (-1, 1):
                outline.extend(
                    (side * (0.073 - 0.037 * i / 14), eye + 0.162 * i / 14) for i in range(1, 14)
                )
            self.eye("Horquilla", p + s * 0.043 * Y, 0.034, outline, r, pin, eye)
            self.extrude(
                "Rigidizador",
                p,
                0.019,
                [(0.021 * s, 0.024), (0.112 * s, 0.024), (0.021 * s, 0.168)],
                self.satin,
                "IfcPlate",
            )
            for name, u, v, rad, mat in (
                ("Separador", 0.021, 0.026, 0.041, self.dark),
                ("Arandela", 0.060, 0.067, 0.049, self.satin),
                ("Retén", 0.067, 0.073, 0.039, self.dark),
                ("Tapa", 0.073, 0.081, 0.034, self.polish),
            ):
                self.rod(name, p + s * u * Y + eye * Z, p + s * v * Y + eye * Z, rad, mat, 48)
        rod = self.rod("Pasador", p - 0.087 * Y + eye * Z, p + 0.087 * Y + eye * Z, pin / 2, self.satin, 48)
        rod["Diametro_mm"] = round(pin * 1000)
        for name, a, b, rad, n in (
            ("Cuerpo", 0.448, 0.524, 0.070, 48),
            ("Casquillo", 0.524, 0.649, 0.045, 48),
            ("Contratuerca", 0.649, 0.684, 0.046, 6),
            ("Péndola", 0.684, height, 0.025, 32),
        ):
            self.rod(name, p + a * Z, p + b * Z, rad, self.satin, n, "IfcMember", 0.002)

    def camera(self, name, where, target, lens, focus=0):
        cam = bpy.data.cameras.new(name)
        ob = bpy.data.objects.new(name, cam)
        self.scene.collection.objects.link(ob)
        ob.location = Vector(where)
        direction = Vector(target) - ob.location
        ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        ob["lumora_bridge_camera"] = int(name[:2])
        cam.lens = lens
        cam.clip_start = 0.01
        if focus:
            cam.dof.use_dof = True
            cam.dof.focus_distance = direction.length
            cam.dof.aperture_fstop = focus
        return ob

    def bridge(self, L, bolt, pin):
        scene = self.scene
        self.collection("Riberas")
        water = material("Agua", (0.013, 0.084, 0.11), 0.43, 0.19, 0.012, 4)
        grass = material("Ribera", (0.114, 0.18, 0.057), 0, 0.92, 0.03, 11)
        self.box("Canal", (0, 0, -2.66), (L + 100, 180, 0.2), water, "IfcSite")
        rng = Random(71)
        rocks = [
            material("Escollera " + str(i), (c, c * 0.97, c * 0.9))
            for i, c in enumerate((0.26, 0.36, 0.48, 0.19))
        ]
        for side in (-1, 1):
            x = side * (L / 2 + 0.40)
            self.box("Margen", (x + side * 20, 0, -1.5), (40, 120, 3.3), grass, "IfcSite")
            self.box("Acceso", (x + side * 8, 0, 0.161), (16, 4.1, 0.038), self.concrete, "IfcSlab")
            self.box(
                "Estribo de puente",
                (x - side * 0.38, 0, -1.4),
                (1.44, 6.4, 3.0),
                self.concrete,
                "IfcFooting",
                bevel=0.04,
            )
            for i in range(220):
                y = rng.uniform(-17, 17)
                u = rng.uniform(0.08, 2.6)
                self.box(
                    "Escollera",
                    (x - side * u, y, -0.22 - u * 0.88),
                    (rng.uniform(0.52, 1.1), rng.uniform(0.51, 0.92), rng.uniform(0.56, 0.93)),
                    rng.choice(rocks),
                    "IfcSite",
                    Matrix.Rotation(rng.random() * pi, 3, Vector((1, 2, 3))),
                    0.21,
                )
        # Break up the bank with procedural turf and riprap.
        nodes = grass.node_tree
        noise = next(n for n in nodes.nodes if n.type == "TEX_NOISE")
        texture = nodes.nodes.new("ShaderNodeTexNoise")
        texture.inputs["Scale"].default_value = 0.7
        texture.inputs["Detail"].default_value = 8
        nodes.links.new(noise.inputs["Vector"].links[0].from_socket, texture.inputs["Vector"])
        ramp = nodes.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.32
        ramp.color_ramp.elements[0].color = (0.016, 0.042, 0.014, 1)
        ramp.color_ramp.elements[1].position = 0.68
        ramp.color_ramp.elements[1].color = (0.24, 0.275, 0.074, 1)
        nodes.links.new(texture.outputs[0], ramp.inputs[0])
        nodes.links.new(ramp.outputs[0], nodes.nodes.get("Principled BSDF").inputs["Base Color"])
        height = L * 0.205

        def z(x):
            return 0.30 + height * (1 - (2 * x / L) ** 2)

        self.collection("Vigas longitudinales", 1)
        for y in (-1.68, 1.68):
            self.profile((-L / 2, y, -0.57), (L / 2, y, -0.57), 0.42, 0.29, 0.022, 0.014, self.dark)
        for i in range(1, 10):
            x = (i - 5) * L / 10
            self.collection(f"Travesaño {i:02}", 8 + i * 2)
            self.profile((x, -2.74, -0.18), (x, 2.74, -0.18), 0.36, 0.36, 0.02, 0.014, self.dark)
            self.collection(f"Péndolas {i:02}", 76 + 2 * abs(i - 5))
            for side in (-1, 1):
                self.hanger((x, side * 2.45, 0), z(x) - 0.21, pin, bolt)
                self.box(
                    "Anclaje superior", (x, side * 2.45, z(x) - 0.247), (0.13, 0.13, 0.064), self.satin
                )
        for i in range(10):
            self.collection(f"Tablero {i + 1:02}", 28 + i * 2)
            x = (i - 4.5) * L / 10
            self.box(
                "Losa", (x, 0, 0.09), (L / 10 - 0.012, 4.10, 0.18), self.concrete, "IfcSlab", bevel=0.007
            )
        self.collection("Barandillas", 102)
        for side in (-1, 1):
            y = side * 1.96
            for i in range(21):
                x = (i - 10) * L / 20
                self.box("Montante", (x, y, 0.74), (0.045, 0.052, 1.12), self.dark, "IfcRailing")
                self.box("Pie", (x, y, 0.19), (0.14, 0.135, 0.02), self.satin)
            for k in range(5):
                self.rod(
                    "Cable",
                    (-L / 2, y, 0.34 + 0.18 * k),
                    (L / 2, y, 0.34 + 0.18 * k),
                    0.006,
                    self.satin,
                    12,
                    "IfcRailing",
                )
            self.rod("Pasamanos", (-L / 2, y, 1.3), (L / 2, y, 1.3), 0.032, self.satin, 32, "IfcRailing")
            for i in range(10):
                self.collection(f"Arco {side:+} · {i + 1:02}", 50 + 3 * min(i, 9 - i))
                a, b = (i - 5) * L / 10, (i - 4) * L / 10
                start, end = Vector((a, side * 2.45, z(a))), Vector((b, side * 2.45, z(b)))
                unit = (end - start).normalized()
                member = self.profile(start, end, 0.46, 0.24, 0.021, 0.014, self.paint)
                # Mitre each end against its own tangent plate.
                for vert in member.data.vertices:
                    sign = 1 if vert.co.x > 0 else -1
                    aa = b if sign > 0 else a
                    delta = atan2(8 * height * aa, L * L) - atan2(-unit.z, unit.x)
                    vert.co.x -= sign * 0.0275 / cos(delta) + vert.co.z * tan(delta)
                member.data.update()
                if i:
                    self.splice(start, Matrix.Rotation(atan2(8 * height * a, L * L), 3, "Y"), bolt)
                else:
                    self.box("Apoyo de arco", start - 0.21 * Z, (0.54, 0.51, 0.18), self.dark)
                    self.box(
                        "Apoyo de arco", Vector((L / 2, side * 2.45, 0.09)), (0.54, 0.51, 0.18), self.dark
                    )
            self.collection("Barandilla", 102)
        scene.camera = self.camera("01 · Conjunto", (0.91 * L, -1.06 * L, 0.88 * L), (0, 0, 1.35), 43)
        self.camera("02 · Horquilla", (0.99, -3.71, 0.76), (0, -2.45, 0.28), 51, 9)
        self.camera("03 · Empalme", (1.25, -4.0, z(0) - 0.45), (0, -2.45, z(0)), 57, 10)
        scene.world = bpy.data.worlds.new("Cielo de la ribera")
        scene.world.use_nodes = True
        tree = scene.world.node_tree
        sky = tree.nodes.new("ShaderNodeTexSky")
        sky_types = sky.bl_rna.properties["sky_type"].enum_items
        sky.sky_type = "NISHITA" if "NISHITA" in sky_types else "MULTIPLE_SCATTERING"
        sky.sun_elevation = 0.61
        sky.sun_rotation = 2.1
        sky.sun_size = 0.012
        bg = tree.nodes.get("Background")
        bg.inputs["Strength"].default_value = 0.17
        scene.view_settings.exposure = -1.15
        scene.view_settings.look = "AgX - Medium High Contrast"
        tree.links.new(sky.outputs[0], bg.inputs[0])
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 24
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 1600
        scene.render.resolution_y = 1000
        scene.render.resolution_percentage = 100
        scene.render.fps = 24
        scene.frame_end = 150
        scene.frame_set(140)
        for f, label in [
            (1, "Vigas"),
            (28, "Tablero"),
            (50, "Arcos"),
            (76, "Péndolas"),
            (102, "Barandillas"),
            (130, "Conjunto"),
        ]:
            scene.timeline_markers.new(label, frame=f)
