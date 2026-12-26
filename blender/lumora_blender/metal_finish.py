"""Procedural hardware and fillet welds, with local axes in metres."""

import bpy
from math import cos, sin, pi, ceil
from mathutils import Vector, Matrix
from .metal_scene import axes, X, Y, Z, Kit, material


def turned(kit, name, center, rotation, profile, mat, facets=48):
    # Closed meridian. Third coordinate blends from circular to hexagonal.
    points = []
    faces = []
    for j, (x, r, hexagon) in enumerate(profile):
        for i in range(facets):
            a = 2 * pi * i / facets
            scale = r * (1 + hexagon * (1 / cos((a % (pi / 3)) - pi / 6) - 1))
            points.append((x, scale * cos(a), scale * sin(a)))
            k = (i + 1) % facets
            n = (j + 1) % len(profile)
            faces.append((j * facets + i, j * facets + k, n * facets + k, n * facets + i))
    o = kit.part(name, points, faces, center, mat, "IfcMechanicalFastener", 0, rotation)
    for poly in o.data.polygons:
        j = poly.index // facets
        a, b = profile[j], profile[(j + 1) % len(profile)]
        poly.use_smooth = a[2] == b[2] == 0 and a[1] == b[1]
    return o


def fastener(kit, center, direction, d, grip, *, head=None):
    p = Vector(center)
    v = Vector(direction).normalized()
    rot = axes(v)
    n = 18 if kit.animate else 48
    for sign in (-1, 1):
        face = p + sign * grip / 2 * v
        if sign < 0 and head:
            kit.rod("Cabeza especial", face - d * v, face, head / 2, kit.satin, n, bevel=0.001)
            continue
        washer = [
            (0, 0.54, 0),
            (0, 0.99, 0),
            (0.024, 1.015, 0),
            (0.142, 1.015, 0),
            (0.166, 0.99, 0),
            (0.166, 0.54, 0),
        ]
        turned(kit, "Arandela", face, rot, [(sign * x * d, r * d, k) for x, r, k in washer], kit.polish, n)
        if sign > 0:
            nut = [
                (0.166, 0.53, 0),
                (0.166, 0.739, 0),
                (0.25, 0.808, 1),
                (0.911, 0.808, 1),
                (0.998, 0.739, 0),
                (0.998, 0.567, 0),
                (0.94, 0.497, 0),
                (0.23, 0.497, 0),
            ]
            turned(
                kit,
                "Tuerca",
                face,
                rot @ Matrix.Rotation(0.18, 3, "X"),
                [(x * d, r * d, k) for x, r, k in nut],
                kit.satin,
                n,
            )
        else:
            kit.rod(
                "Cabeza",
                face - 0.166 * d * v,
                face - 0.81 * d * v,
                0.88 * d,
                kit.satin,
                6,
                bevel=d * 0.038,
            )
    start = grip / 2 + 0.945 * d
    obj = kit.rod(
        "Perno",
        p - (grip / 2 + (0 if head else 0.19 * d)) * v,
        p + start * v,
        d / 2,
        kit.satin,
        n,
        bevel=d * 0.005,
    )
    obj["Diametro_mm"] = round(d * 1000, 2)
    pitch = d * 0.125
    # A continuous helical ridge, with a run-out chamfer on the exposed tip.
    points = []
    faces = []
    steps = 4 if kit.animate else 8
    layers = steps * 4
    for i in range(layers + 1):
        for j in range(n):
            a = 2 * pi * j / n
            u = (i / steps - j / n) % 1
            r = d * (0.435 + 0.066 * min(1, 4 * min(u, 1 - u)))
            r -= d * 0.037 * max(0, 1 - (layers - i) / steps * 2)
            points.append((pitch * i / steps, r * cos(a), r * sin(a)))
            if i:
                k = (j + 1) % n
                faces.append(((i - 1) * n + j, (i - 1) * n + k, i * n + k, i * n + j))
    faces.extend([tuple(range(n)), tuple(range(layers * n, (layers + 1) * n))])
    kit.part(
        "Rosca helicoidal", points, faces, p + start * v, kit.satin, "IfcMechanicalFastener", 0, rot, True
    )

    return obj


def perforated(kit, name, center, rot, width, height, thick, ys, zs, hole, mat, perimeter=False):
    """Fan each quarter of each bore to one corner of its rectangular cell."""
    points, faces = [], []
    ids = {}

    def node(x, y, z):
        key = x, y, z
        if key not in ids:
            ids[key] = len(points)
            points.append(key)
        return ids[key]

    def splits(vals, w):
        return [-w / 2] + [(a + b) / 2 for a, b in zip(vals, vals[1:])] + [w / 2]

    ny, nz = splits(ys, width), splits(zs, height)
    n = 24 if kit.animate else 48
    for i, y in enumerate(ys):
        for j, z in enumerate(zs):
            corner = [(ny[i + u], nz[j + v]) for u, v in [(1, 1), (0, 1), (0, 0), (1, 0)]]
            # Interior cells in a perimeter anchor group do not have bores.
            blank = perimeter and 0 < i < len(ys) - 1 and 0 < j < len(zs) - 1
            sides = []
            for x in (-thick / 2, thick / 2):
                outer = [node(x, b, c) for b, c in corner]
                if blank:
                    faces.append(tuple(outer))
                    continue
                ring = [
                    node(x, y + 0.5 * hole * cos(k * 2 * pi / n), z + 0.5 * hole * sin(k * 2 * pi / n))
                    for k in range(n)
                ]
                for k in range(n):
                    q = k // (n // 4)
                    faces.append((outer[q], ring[k], ring[(k + 1) % n]))
                    if k % (n // 4) == 0:
                        faces.append((outer[q - 1], outer[q], ring[k]))
                sides.append((outer, ring))
            if blank:
                continue
            (a, r), (b, t) = sides
            faces.extend((r[k - 1], r[k], t[k], t[k - 1]) for k in range(n))
            for q, boundary in enumerate((i == len(ys) - 1, j == len(zs) - 1, i == 0, j == 0)):
                if boundary:
                    faces.append((a[q - 1], a[q], b[q], b[q - 1]))
    obj = kit.part(name, points, faces, center, mat, "IfcPlate", 0.00075, rot)
    obj["Taladro_mm"] = round(hole * 1000, 2)
    obj["Espesor_mm"] = round(thick * 1000, 2)
    return obj


def bead(kit, origin, axis, side, normal, length, leg):
    if not hasattr(kit, "weld"):
        kit.weld = material("Cordón · metal de aporte", (0.255, 0.245, 0.217), 0.84, 0.37, 0.00016, 1600)
    count = 4 if kit.animate else max(12, ceil(6 * length / leg))
    points, faces = [], []
    n = 7
    for i in range(count + 1):
        for j in range(n):
            a = (j - 1) / (n - 2)
            if j == 0:
                point = Vector((0, 0, 0))
            else:
                rib = 0.095 * cos(i * 2 * pi / 6 + 4 * (a - 0.5) ** 2) if not kit.animate else 0
                radius = 1 + (0.13 + rib) * sin(a * pi)
                point = (side * a + normal * (1 - a)) * leg * radius
            points.append(axis * length * i / count + point)
            if i:
                k = (j + 1) % n
                faces.append(((i - 1) * n + j, (i - 1) * n + k, i * n + k, i * n + j))
    faces.extend([tuple(range(n)), tuple(range(count * n, count * n + n))])
    obj = kit.part("Filete", points, faces, origin, kit.weld, "IfcDiscreteAccessory", 0, None, True)
    obj["Cateto_mm"] = round(leg * 1000, 2)
    return obj


def splice(kit, section, pattern, span=1.4, seam=0):
    h, b, tw, tf = [x / 1000 for x in section]
    w, H, t, d, hole, leg = [
        pattern[k] / 1000 for k in ("width", "height", "thickness", "diameter", "hole", "weld")
    ]
    ys, zs = ([a / 1000 for a in pattern[k]] for k in ("ys", "zs"))
    oxide = material("Imprimación mineral", (0.34, 0.075, 0.026), 0.48, 0.34, 0.00017, 680)
    for s in (-1, 1):
        p = s * t * X
        perforated(kit, "Placa de extremo", 0.5 * p, Matrix.Identity(3), w, H, t, ys, zs, hole, oxide)
        kit.profile(p, p + s * span * X, h, b, tf, tw, kit.dark)
        for f in (-1, 1):
            bead(
                kit,
                p + f * tw / 2 * Y - (h / 2 - tf - leg) * Z,
                Z,
                s * X,
                f * Y,
                h - 2 * tf - 2 * leg,
                leg,
            )
            bead(kit, p + f * h / 2 * Z - b / 2 * Y, Y, s * X, f * Z, b, leg)
            for a in (-1, 1):
                if seam:
                    start = p + s * leg * X + f * (h / 2 - tf) * Z + a * tw / 2 * Y
                    longitudinal = bead(kit, start, s * X, a * Y, -f * Z, span - leg, seam)
                    longitudinal["Tipo"] = "Alma–ala"
                bead(
                    kit,
                    p + f * (h / 2 - tf) * Z + a * (tw / 2 + leg) * Y,
                    a * Y,
                    s * X,
                    -f * Z,
                    (b - tw) / 2 - leg,
                    leg,
                )
    for y in ys:
        for z in zs:
            fastener(kit, y * Y + z * Z, X, d, 2 * t)


def studio(scene, section, pattern, seam=0):
    kit = Kit(scene, (0, 0, 0))
    kit.collection("Unión · detalle paramétrico")
    splice(kit, section, pattern, seam=seam / 1000)
    h = pattern["height"] / 1000
    t = pattern["thickness"] / 1000
    b = section[1] / 1000
    y = pattern["ys"][0] / 1000
    z = pattern["zs"][-2] / 1000
    kit.collection("Estudio · iluminación")
    floor = material("Pavimento", (0.06, 0.08, 0.11), 0.32, 0.55, 0.0015, 32)
    kit.box("Fondo", (0, 0, -h * 0.67), (24, 24, 0.04), floor, "IfcSite")
    scene.world = bpy.data.worlds.new("Estudio de conexiones")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes.get("Background").inputs["Color"].default_value = (0.19, 0.26, 0.35, 1)
    scene.world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0.48

    def panel(name, pos, size, energy, color):
        light = bpy.data.lights.new(name, "AREA")
        light.shape = "RECTANGLE"
        light.size = size[0] * h
        light.size_y = size[1] * h
        light.energy = energy * h * h
        light.color = color
        ob = bpy.data.objects.new(name, light)
        scene.collection.objects.link(ob)
        ob.location = Vector(pos) * h
        ob.rotation_euler = (-ob.location).to_track_quat("-Z", "Y").to_euler()

    panel("Luz principal", (1.4, -1.35, 2.35), (2.2, 0.75), 220, (1, 0.89, 0.76))
    panel("Franja fría", (-1.2, -1.25, 0.5), (0.25, 2.4), 50, (0.65, 0.82, 1))
    panel("Contraluz", (0, 1.4, 1.2), (0.44, 2.8), 95, (0.72, 0.88, 1))
    panel("Reflejo frontal", (2, -0.4, -0.3), (0.32, 1.8), 56, (1, 0.97, 0.92))
    scene.camera = kit.camera("01 · Unión", (1.96 * h, -2.45 * h, 0.77 * h), (0, -0.03, 0), 56, 10)
    target = Vector((t, y, z))
    dist = pattern["diameter"] / 1000 * 19
    kit.camera("02 · Rosca y filete", target + Vector((0.62, -0.78, -0.10)) * dist, target, 72, 13)
    kit.camera("03 · Placa", (-1.66 * h, -1.87 * h, 0.22 * h), (0, -b / 2, 0), 49, 11)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.sample_clamp_indirect = 3.0
    scene.cycles.adaptive_threshold = 0.018
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 5
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.view_settings.look = "AgX - Medium High Contrast"
    return kit
