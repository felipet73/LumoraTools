"""Split linked runs at tangent planes. All layout calculations are in world metres."""

import json
import math
from uuid import uuid4

import bpy
from mathutils import Vector, Matrix

from . import bim, cad_clearance, cad_live, cad_live_geometry as geometry, cad_ports

RUNS = {"IfcPipeSegment", "IfcDuctSegment"}
KIND = "CAD.MEP.Part"
K = "CAD.MEP.K"
LABEL = {
    "BEND": "Codo",
    "TEE": "T",
    "SLEEVE": "Manguito",
    "VALVE": "Válvula",
    "PUMP": "Bomba",
    "REDUCER": "Reducción",
    "STRAIGHT": "Tramo",
}


# Nominal long-radius references in mm (outside diameter, centreline R).
# Exact centre-to-end dimensions and tolerances depend on the supplier.
LR = {
    25: (33.4, 38),
    32: (42.2, 48),
    40: (48.3, 57),
    50: (60.3, 76),
    65: (73.0, 95),
    80: (88.9, 114),
    100: (114.3, 152),
    125: (141.3, 190),
    150: (168.3, 229),
    200: (219.1, 305),
    250: (273.0, 381),
    300: (323.9, 457),
}


def arc(a, p, b, radius):
    """Return the centreline of a circular elbow tangent to both legs."""
    u, v = (p - a).normalized(), (b - p).normalized()
    angle = u.angle(v, 0.0)
    degrees = round(math.degrees(angle))
    if degrees not in (45, 90):
        raise ValueError("Se necesitan giros de 45° o 90°")
    setback = radius * math.tan(angle / 2)
    normal = u.cross(v).normalized()
    start = p - u * setback
    center = start + normal.cross(u) * radius
    count = math.ceil(degrees / 5)
    path = [
        center + Matrix.Rotation(angle * i / count, 3, normal) @ (start - center) for i in range(count + 1)
    ]
    path[0], path[-1] = start, p + v * setback
    return path, degrees, angle * radius


def _elbow(path, width, height, u, v, side):
    # Rotate the true inlet outline around the bend axis. Matching tangent
    # planes and corner order are essential for rectangular vertical elbows.
    n = 4 if height else 16
    ring = cad_clearance.sweep([path[0], path[0] + u], width, height, side=side)[0][:n]
    axis = u.cross(v).normalized()
    angle = u.angle(v)
    faces = [tuple(reversed(range(n)))]
    vertices = []
    for i, center in enumerate(path):
        rot = Matrix.Rotation(angle * i / (len(path) - 1), 3, axis)
        vertices.extend(center + rot @ (p - path[0]) for p in ring)
        if i:
            faces.extend(list(geometry.prism_faces((i - 1) * n, n))[2:])
    faces.append(tuple(range(len(vertices) - n, len(vertices))))
    return (vertices, faces), rot @ side


def _body(a, b, dia, other, kind):
    """Axially symmetric sleeves, valve bodies and concentric transitions."""
    axis = (b - a).normalized()
    r = dia / 2
    if kind == "PUMP":
        rings = [
            (t, r * f)
            for t, f in [
                (0, 1),
                (0.08, 1),
                (0.08, 1.55),
                (0.14, 1.55),
                (0.14, 1),
                (0.23, 1),
                (0.26, 2.4),
                (0.32, 2.6),
                (0.49, 2.6),
                (0.55, 1.6),
                (0.78, 1.6),
                (0.8, 1),
                (0.86, 1),
                (0.86, 1.55),
                (0.92, 1.55),
                (0.92, 1),
                (1, 1),
            ]
        ]
    elif kind == "REDUCER":
        rings = [(0, r), (0.15, r), (0.85, other / 2), (1, other / 2)]
    else:
        body = 1.5 if kind == "VALVE" else 1.12
        rings = [
            (0, r),
            (0.1, r),
            (0.14, 1.18 * r),
            (0.22, 1.18 * r),
            (0.26, r),
            (0.38, body * r),
            (0.62, body * r),
            (0.74, r),
            (0.78, 1.18 * r),
            (0.86, 1.18 * r),
            (0.9, r),
            (1, r),
        ]
    side = Vector((0, 0, 1)).cross(axis).normalized()
    if not side.length:
        side = Vector((1, 0, 0))
    up = axis.cross(side)
    verts, faces = [], []
    for t, radius in rings:
        verts.extend(
            a.lerp(b, t) + radius * (side * math.cos(i * math.pi / 8) + up * math.sin(i * math.pi / 8))
            for i in range(16)
        )
        if t:
            faces.extend(list(geometry.prism_faces(len(verts) - 32, 16))[2:])
    faces.extend([tuple(reversed(range(16))), tuple(range(len(verts) - 16, len(verts)))])
    return verts, faces


def _tee(center, x, y, radius, length):
    """Three equal circular ends sharing the actual cylinder intersection seam."""
    z = x.cross(y).normalized()
    vertices, indices, faces = [], {}, []

    def vertex(a, b, c):
        key = tuple(round(v, 7) for v in (a, b, c))
        if key not in indices:
            indices[key] = len(vertices)
            vertices.append(center + x * a + y * b + z * c)
        return indices[key]

    for arm in (1, -1, 0):
        seam, end = [], []
        for i in range(16):
            u, v = radius * math.cos(i * math.pi / 8), radius * math.sin(i * math.pi / 8)
            if arm:
                seam.append(vertex(arm * max(0, u), u, v))
                end.append(vertex(arm * length, u, v))
            else:
                seam.append(vertex(u, abs(u), v))
                end.append(vertex(u, length, v))
        if arm != 1:
            seam.reverse()
            end.reverse()
        faces.append(tuple(end))
        for i in range(16):
            faces.append((seam[i - 1], seam[i], end[i], end[i - 1]))
    return vertices, faces


class Run:
    def __init__(self, obj, scale):
        self.obj = obj
        self.data = data = json.loads(obj[cad_live.SOURCE])
        if (
            obj.modifiers
            or obj.constraints
            or obj.animation_data
            or obj.children
            or obj.parent
            or geometry.protected(obj, data)
            or bim.metadata(obj)[0] != data["category"]
        ):
            raise ValueError(f"{obj.name} · Tramo protegido o editado")
        points = geometry.run(obj, data, scale)
        if not points or data["kind"] != "path":
            raise ValueError("Selecciona recorridos abiertos")
        self.path = list(map(Vector, points["points"]))
        self.tolerance = data["tolerance"]
        self.width, self.height = cad_clearance.profile(obj, scale)
        self.taps = [Vector(p) for _, p in cad_ports.world_ports(obj, obj.matrix_world, scale)]
        self.side = None
        self.parts = []

    def straight(self, a, b):
        if (b - a).length <= self.tolerance:
            raise ValueError("No queda longitud recta suficiente entre accesorios")
        shape = cad_clearance.sweep([a, b], self.width, self.height, side=self.side)
        if not shape:
            raise ValueError("Tramo inválido")
        self.parts.append(("STRAIGHT", [a, b], shape, {}))

    def bend(self, ratio, reference, custom, dn):
        if dn:
            od, r = LR[dn]
            if self.height or abs(self.width * 1000 - od) > 0.5:
                raise ValueError(f"{self.obj.name} · DN {dn} requiere Ø exterior {od:g} mm")
            custom = r / 1000
        path = self.path
        start = path[0]
        verts = self.obj.data.vertices
        # First cap vertex 0 is on the positive side of a circular run.
        basis = self.obj.matrix_world.to_3x3()
        self.side = (
            basis @ ((verts[1].co - verts[0].co) if self.height else (verts[0].co - verts[8].co))
        ).normalized()
        for a, p, b in zip(path, path[1:], path[2:]):
            u, v = (p - a).normalized(), (b - p).normalized()
            if u.dot(v) > 0.999999:
                continue
            size = self.width
            if self.height:
                radial = u.cross(v).cross(u).normalized()
                size = (
                    abs(radial.dot(self.side)) * self.width
                    + abs(radial.dot(u.cross(self.side))) * self.height
                )
            radius = custom or (reference or size) * ratio
            if radius <= size / 2:
                raise ValueError("El radio al eje debe superar la mitad de la sección en el giro")
            curve, angle, length = arc(a, p, b, radius)
            if (curve[0] - start).dot(u) <= self.tolerance or (b - curve[-1]).dot(v) <= self.tolerance:
                raise ValueError(f"{self.obj.name} · No cabe R {radius * 1000:g} mm. Amplía los tramos")
            if any((q - p).length < (curve[0] - p).length + self.tolerance for q in self.taps):
                raise ValueError("Hay una toma dentro del codo. Separa la derivación del giro")
            self.straight(start, curve[0])
            props = {"RadiusMm": round(radius * 1000, 4), "Angle": angle, "ArcLengthM": length}
            props["SetbackMm"] = round((curve[0] - p).length * 1000, 3)
            props["Series"] = f"LR DN {dn}" if dn else ("Custom" if custom else f"{ratio:g}D")
            shape, self.side = _elbow(curve, self.width, self.height, u, v, self.side)
            self.parts.append(("BEND", [curve[0], curve[-1]], shape, props))
            start = curve[-1]
        if self.parts:
            self.straight(start, path[-1])

    def inline(self, kind, length, fraction):
        a, b = self.path
        axis = (b - a).normalized()
        center = a.lerp(b, fraction)
        left, right = center - axis * length / 2, center + axis * length / 2
        if min((left - a).dot(axis), (b - right).dot(axis)) <= self.tolerance:
            raise ValueError("El accesorio no cabe en esa posición")
        if any((p - center).length < length / 2 + self.tolerance for p in self.taps):
            raise ValueError("Ya hay una toma en esa posición")
        self.straight(a, left)
        self.parts.append((kind, [left, right], _body(left, right, self.width, self.width, kind), {}))
        self.straight(right, b)


def _junction(runs, kind, length):
    if len(runs) != 2:
        raise ValueError("Selecciona los dos tramos unidos")
    trunk, branch = runs
    if branch.data["id"] not in trunk.obj.get("CAD.MEP.Neighbors", "").split(", "):
        raise ValueError("Selecciona tramos conectados directamente")
    half = length / 2
    if kind == "REDUCER":
        a, b = trunk.path
        c, d = branch.path
        i, j = min(
            ((i, j) for i in (0, 1) for j in (0, 1)),
            key=lambda ij: (trunk.path[ij[0]] - branch.path[ij[1]]).length,
        )
        a, b = trunk.path[1 - i], trunk.path[i]
        c, d = branch.path[j], branch.path[1 - j]
        axis = (b - a).normalized()
        if (
            (b - c).length > 0.0001
            or (d - c).normalized().dot(axis) < 0.999999
            or abs(trunk.width - branch.width) < 0.0001
        ):
            raise ValueError("La reducción requiere dos diámetros distintos en un mismo eje")
        if min((b - a).length, (d - c).length) <= half + trunk.tolerance:
            raise ValueError("No cabe la reducción")
        left, right = b - axis * half, c + axis * half
        trunk.straight(*((a, left) if i else (left, a)))
        branch.straight(*((right, d) if j == 0 else (d, right)))
        shape = _body(left, right, trunk.width, branch.width, kind)
        ports, center = [left, right], b
    else:
        if abs(trunk.width - branch.width) > 0.00001 or half <= trunk.width / 2:
            raise ValueError("La T requiere diámetros iguales y longitud mayor al diámetro")
        for trunk, branch in (runs, runs[::-1]):
            a, b = trunk.path
            x = (b - a).normalized()
            for j, p in enumerate(branch.path):
                d = branch.path[1 - j]
                y = (d - p).normalized()
                if (
                    abs(x.dot(y)) < 0.00001
                    and (p - a).cross(x).length < 0.0001
                    and min((p - a).dot(x), (b - p).dot(x), (d - p).length) > half + trunk.tolerance
                ):
                    break
            else:
                continue
            break
        else:
            raise ValueError("La T requiere un ramal perpendicular al interior del tramo principal")
        center = p
        left, right, tap = p - x * half, p + x * half, p + y * half
        trunk.straight(a, left)
        trunk.straight(right, b)
        branch.straight(*((tap, d) if j == 0 else (d, tap)))
        ports = [left, right, tap]
        shape = _tee(p, x, y, trunk.width / 2, half)
    for run in runs:
        if sum((q - center).length < half + run.tolerance for q in run.taps) != 1:
            raise ValueError("Hay otras tomas en la zona del accesorio")
    trunk.parts.append((kind, ports, shape, {"OutletMm": round(branch.width * 1000, 4)}))


def _write(run, scale, k):
    src = run.obj
    batch = src[cad_live.BATCH]
    data = run.data
    level = bim.metadata(src)[1]
    segments = [i for i, p in enumerate(run.parts) if p[0] == "STRAIGHT"]
    # Copy input values once. Only the original outside ends retain a boundary.
    hydraulic = json.loads(src.get("_lumora_cad_water", "{}"))
    entities = []
    for i, (kind, points, (verts, faces), extra) in enumerate(run.parts):
        straight = kind == "STRAIGHT"
        category = (
            data["category"]
            if straight
            else (
                "IfcPump"
                if kind == "PUMP"
                else "IfcValve"
                if kind == "VALVE"
                else "IfcDuctFitting"
                if run.height
                else "IfcPipeFitting"
            )
        )
        uid = data["id"] if i == 0 else data["id"].split("~")[0] + "~" + str(uuid4().int)
        name = f"{LABEL[kind]} · {src['CAD.Handle']} · {i + 1:02}"
        mesh = bpy.data.meshes.new(name)
        if i == 0:
            obj = src
            inv = obj.matrix_world.inverted_safe()
            coords = [inv @ (v / scale) for v in verts]
        else:
            obj = bpy.data.objects.new(name, mesh)
            obj.location = points[0] / scale
            coords = [(v - points[0]) / scale for v in verts]
            for collection in src.users_collection:
                collection.objects.link(obj)
            obj["ifc_class"], obj["ifc_storey"] = category, level
            for key in src.keys():
                if key.startswith("CAD.") and not key.startswith("CAD.MEP."):
                    obj[key] = src[key]
            if straight and src.get("_lumora_bim"):
                obj["_lumora_bim"] = src["_lumora_bim"]
        mesh.from_pydata(coords, [], faces)
        mesh.update()
        for material in src.data.materials:
            mesh.materials.append(material)
        if i == 0:
            obj.data = mesh
            for key in list(obj.keys()):
                if key.startswith("CAD.MEP.") or key in ("_lumora_cad_ports", "_lumora_cad_routing"):
                    del obj[key]
        obj[KIND] = kind
        obj["CAD.MEP.WidthMm"] = round(run.width * 1000, 4)
        if run.height:
            obj["CAD.MEP.HeightMm"] = round(run.height * 1000, 4)
        if not straight:
            obj["CAD.MEP.Ports"] = len(points)
            obj["CAD.MEP.LengthM"] = round(extra.get("ArcLengthM", (points[1] - points[0]).length), 6)
            for key, value in extra.items():
                obj["CAD.MEP." + key] = value
            if not run.height:
                obj[K] = k
        elif hydraulic:
            config = dict(hydraulic)
            if i != segments[0]:
                config.pop("start", None)
            if i != segments[-1]:
                config.pop("end", None)
            obj["_lumora_cad_water"] = cad_live._json(config)
        item = dict(
            id=uid,
            kind="path" if straight else "block",
            category=category,
            points=points,
            ports=[] if straight else points,
            source_system=data["system"],
            system=data["assigned"],
            order=data["order"],
            fabricated=True,
        )
        cad_live.bind(obj, item, batch, dict(toleranceMm=data["tolerance"] * 1000), scale)
        # Keep clash inspection active but never re-route through fabricated cuts.
        if data.get("routing"):
            if straight:
                cad_live.configure(
                    obj, dict(mode="CHECK", clearanceMm=data["routing"]["clearanceMm"], slope=0)
                )
            else:
                obj[cad_live.SOURCE] = cad_live._json(dict(json.loads(obj[cad_live.SOURCE]), checkBody=True))
                obj["_lumora_cad_routing"] = True
        obj["CAD.MEP.System"] = data["assigned"]
        obj["CAD.MEP.Network"] = ""
        entities.append(obj)
    return entities


def fabricate(context, kind, ratio, reference, custom, length, fraction, k, dn):
    selected = [
        obj for obj in context.selected_objects if obj.get(cad_live.BATCH) and bim.metadata(obj)[0] in RUNS
    ]
    if not selected or len({o[cad_live.BATCH] for o in selected}) != 1:
        raise ValueError("Selecciona tramos vinculados de una misma planta")
    batch = selected[0][cad_live.BATCH]
    cad_live.refresh({"batch": batch})
    scale = context.scene.unit_settings.scale_length or 1.0
    runs = [Run(obj, scale) for obj in selected]
    if kind != "BEND" and any(r.height or len(r.path) != 2 for r in runs):
        raise ValueError("Elige tuberías rectas para intercalar este accesorio")
    if kind in ("TEE", "REDUCER"):
        _junction(runs, kind, length)
    else:
        for run in runs:
            if kind == "BEND":
                run.bend(ratio, reference, custom, dn)
            else:
                run.inline(kind, length, fraction)
    if not any(run.parts for run in runs):
        raise ValueError("La selección no tiene giros interiores de 45° o 90°")
    # All size, tap and setback checks precede changes to source geometry.
    parts = [obj for run in runs if run.parts for obj in _write(run, scale, k)]
    context.view_layer.update()
    cad_live.refresh({"batch": batch})
    bpy.ops.object.select_all(action="DESELECT")
    fittings = [obj for obj in parts if obj[KIND] != "STRAIGHT"]
    for obj in fittings:
        obj.select_set(True)
    context.view_layer.objects.active = fittings[0]
    return fittings


class LUMORA_OT_cad_fabricate(bpy.types.Operator):
    bl_idname = "lumora.cad_fabricate"
    bl_label = "Generar piezas MEP"
    bl_description = "Separar accesorios y recortar los tramos seleccionados en las tomas"
    bl_options = {"REGISTER", "UNDO"}

    kind: bpy.props.EnumProperty(
        name="Piezas",
        items=[
            ("BEND", "Codos de 45° y 90°", "Separar los giros del recorrido"),
            ("SLEEVE", "Manguito", "Intercalar en una tubería recta"),
            ("PUMP", "Bomba en línea", "Configura su curva después de insertar"),
            ("VALVE", "Válvula", "Intercalar en una tubería recta"),
            ("REDUCER", "Reducción concéntrica", "Dos tuberías colineales de diámetros distintos"),
            ("TEE", "T igual", "Tramo principal y ramal perpendicular"),
        ],
    )
    series: bpy.props.EnumProperty(
        name="Radio al eje",
        default="1.5",
        items=[
            ("LR", "Serie LR por DN", "Comprobar el diámetro exterior de cada tubo"),
            ("1", "Corto · 1 D", ""),
            ("1.5", "Largo · 1,5 D", ""),
            ("3", "Curva · 3 D", ""),
            ("5", "Curva · 5 D", ""),
            ("CUSTOM", "Ficha del fabricante", "Radio exacto en mm"),
        ],
    )
    dn: bpy.props.EnumProperty(
        name="Tubería",
        default="100",
        items=[
            (str(dn), f"DN {dn} · Ø {od:g} · R {r:g} mm", "Confirmar con la ficha del fabricante")
            for dn, (od, r) in LR.items()
        ],
    )
    reference: bpy.props.FloatProperty(name="D nominal (mm)", default=0, min=0, max=10000)
    radius: bpy.props.FloatProperty(name="Radio (mm)", default=152, min=1, max=50000)
    length: bpy.props.FloatProperty(name="Longitud total (mm)", default=200, min=1, max=20000)
    position: bpy.props.FloatProperty(name="Posición (%)", default=50, min=1, max=99)
    k: bpy.props.FloatProperty(name="Pérdida local K", default=0.3, min=0, max=10000, precision=3)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and cad_live._routable(context.active_object)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=385)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "kind")
        if self.kind == "BEND":
            layout.prop(self, "series")
            if self.series == "LR":
                layout.prop(self, "dn")
                layout.label(text="Confirma las medidas con el proveedor.", icon="INFO")
            elif self.series == "CUSTOM":
                layout.prop(self, "radius")
            else:
                layout.prop(self, "reference")
                layout.label(text="D = 0 usa el ancho de la sección en el giro.")
        else:
            layout.prop(self, "length")
            if self.kind in ("SLEEVE", "VALVE", "PUMP"):
                layout.prop(self, "position")
            else:
                layout.label(text="Selecciona los dos tramos conectados.")
        if any(bim.metadata(o)[0] == "IfcPipeSegment" for o in context.selected_objects):
            layout.prop(self, "k")
            layout.label(text="Verifica K en la ficha técnica. En T se usa por brazo.")
        layout.label(text="Se dividirá la selección en tramos y accesorios.", icon="INFO")

    def execute(self, context):
        custom = self.series == "CUSTOM"
        try:
            parts = fabricate(
                context,
                self.kind,
                0 if custom or self.series == "LR" else float(self.series),
                self.reference / 1000,
                self.radius / 1000 if custom else 0,
                self.length / 1000,
                self.position / 100,
                self.k,
                int(self.dn) if self.series == "LR" else None,
            )
        except ValueError as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Accesorios generados · {len(parts)}")
        return {"FINISHED"}
