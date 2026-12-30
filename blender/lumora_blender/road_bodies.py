"""Parametric civil works for the selected alternative. Local coordinates in metres."""

import math


def sleeve(a, b, inner, outer, shift=0, header=None):
    # Vertical cut planes at the two stations. A headwall uses the external
    # rectangular profile and a through opening matching the barrel.
    u, v = b[0] - a[0], b[1] - a[1]
    length = math.hypot(u, v)
    if length < 1e-8:
        return [], []
    nx, ny = -v / length, u / length
    angles = [math.tau * i / 32 for i in range(32)]
    if header:
        half, top, bottom = header
        angles = sorted(
            {
                round(angle, 10)
                for angle in angles
                + [math.atan2(z, x) % math.tau for z in (top, -bottom) for x in (half, -half)]
            }
        )
    n = len(angles)
    verts = []
    for end in (a, b):
        for inside in (False, True):
            for angle in angles:
                x, z = math.cos(angle), math.sin(angle)
                r = inner if inside else outer
                if header and not inside:
                    r = 1 / max(abs(x) / half, z / top, -z / bottom)
                verts.append((end[0] + nx * (shift + r * x), end[1] + ny * (shift + r * x), end[2] + r * z))
    faces = []
    for i in range(n):
        j = (i + 1) % n
        for k, l in ((0, 2 * n), (3 * n, n), (n, 0), (2 * n, 3 * n)):
            faces.append((k + i, k + j, l + j, l + i))
    return verts, faces


def line(a, b, r, t, shift, width, cut):
    def at(f):
        return tuple(x + (y - x) * f for x, y in zip(a, b))

    yield sleeve(a, b, r, r + t, shift)
    m = width / math.dist(a[:2], b[:2])
    # Header segments are inside the installed pipe length and share the external bore.
    half = r + t + 0.15
    for start, end, extra in ((0, m, 0), (1 - m, 1, cut)):
        yield sleeve(at(start), at(end), r + t, 0, shift, (half, half, half + extra))


def barrier(row):
    # Extend from the toe toward the slope, following the terrain at each station.
    verts = []
    faces = []
    for p, c in zip(row["path"], row["crest"]):
        n = len(verts)
        if row["kind"] == "wall":
            f = row["base"] / math.dist(p[:2], c[:2])
            q = (p[0] + (c[0] - p[0]) * f, p[1] + (c[1] - p[1]) * f, p[2])
            verts.extend([p, q, (*q[:2], q[2] + row["height"]), (*p[:2], p[2] + row["height"])])
            if n:
                for j in range(4):
                    a = n + j
                    b = n + (j + 1) % 4
                    faces.append((a - 4, b - 4, b, a))
            else:
                faces.append((3, 2, 1, 0))
        else:
            verts.extend([p, c])
            if n:
                faces.extend([(n - 2, n, n + 1), (n - 2, n + 1, n - 1)])
    if row["kind"] == "wall":
        faces.append(tuple(range(n, n + 4)))
    return verts, faces


def geometry(w, works, ground, *, shell=None):
    if "network" in works:
        from .road_runoff_mesh import network

        yield from network(works["culverts"], works["network"], shell=shell)
    for row in works["culverts"]:
        h = row["hydrology"]
        pk = row["pk"]
        r, t = row["diameter"] / 2, row["thickness"]
        a, b = [(x, y, z + r) for x, y, z in row["path"]]
        for j in range(row["count"]):
            shift = (j - (row["count"] - 1) / 2) * (2 * (r + t) + 0.3)
            for name, shape in zip(
                ("Alcantarilla", "Cabezal entrada", "Cabezal salida"),
                line(a, b, r, t, shift, w["headWidth"], h["cutoff"]),
            ):
                yield (
                    f"{name} · PK {pk:g} · {j + 1}",
                    shape,
                    [],
                    dict(pk=pk, length=math.dist(a, b), diameter=2 * r, flow=row["flow"], control=h["control"], cutoff=h["cutoff"]),
                )
        basin = h["basin"]
        if basin:
            from .road_geometry import orient, _height

            verts = {}
            edges = []
            points = []

            def node(i, j):
                if (i, j) not in verts:
                    x, y = [v + k * basin["step"] for v, k in zip(basin["origin"], (i, j))]
                    level = a[2]
                    for tri in ground.query((x, y, x, y)):
                        if min(orient(s, t, (x, y)) for s, t in zip(tri, tri[1:] + tri[:1])) >= -1e-6:
                            level = _height(tri, (x, y))
                            break
                    verts[i, j] = len(points)
                    points.append((x, y, level + 0.1))
                return verts[i, j]

            for i, j, k, l in basin["outline"]:
                edges.append((node(i, j), node(k, l)))
            yield f"Cuenca · PK {pk:g}", (points, []), edges, dict(pk=pk, area=h["area"], rain=h["rain"])
    for row in works["treatments"]:
        label = str(row["index"] + 1) + (" · Izq." if not row["side"] else " · Der.")
        info = dict(fs=row["fs"], length=row["length"], height=row["height"])
        if row["kind"] in ("wall", "mesh", "both"):
            name = "Muro" if row["kind"] == "wall" else "Refuerzo"
            yield name + " · " + label, barrier(row), [], info
        if row["kind"] in ("drain", "both"):
            verts, faces = [], []
            r = w["drainDiameter"] / 2
            for a, b in zip(row["path"], row["path"][1:]):
                pt = lambda p: (p[0], p[1], p[2] - 2 * r)
                v, f = sleeve(pt(a), pt(b), r * 0.9, r)
                faces.extend(tuple(i + len(verts) for i in tri) for tri in f)
                verts.extend(v)
            yield "Subdrén · " + label, (verts, faces), [], info


def prepare(ctx, uid, w, works, tin, site, *, shell=None):
    from .road_geometry import terrain

    found = {}
    for obj in ctx.scene.objects:
        if obj.get("Lumora.ObraFisica") != uid:
            continue
        key = obj.get("Lumora.Componente")
        if key in found or not obj.get("Lumora.Sello") or site._stamp(obj) != obj["Lumora.Sello"]:
            raise ValueError("Se conserva una obra editada o duplicada. Revisa la copia local.")
        found[key] = obj
    rows = []
    if w:
        scale = ctx.scene.unit_settings.scale_length
        ground = terrain(
            [tuple(v * scale for v in tin.matrix_world @ pt.co) for pt in tin.data.vertices],
            [tuple(poly.vertices) for poly in tin.data.polygons],
        )
        rows = list(geometry(w, works, ground, shell=shell))
    return found, rows


def install(ctx, uid, revision, site, prepared):
    import bpy, bmesh
    from .road_grade import check

    found, rows = prepared
    scale = ctx.scene.unit_settings.scale_length
    models = []
    try:
        for label, (vertices, faces), edges, info in rows:
            mesh = bpy.data.meshes.new(label)
            models.append((label, mesh, info))
            mesh.from_pydata([tuple(q / scale for q in p) for p in vertices], edges, faces)
            check(not mesh.validate(), "Geometría de obra inválida. Revisa el cruce o el talud.")
            if faces:
                bm = bmesh.new()
                try:
                    bm.from_mesh(mesh)
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    bm.to_mesh(mesh)
                finally:
                    bm.free()
            mesh.update()
    except Exception:
        for _, mesh, _ in models:
            bpy.data.meshes.remove(mesh)
        raise
    current = []
    for label, mesh, info in models:
        obj = found.pop(label, None)
        if obj:
            old = obj.data
            obj.data = mesh
            if not old.users:
                bpy.data.meshes.remove(old)
        else:
            obj = bpy.data.objects.new(label, mesh)
            ctx.collection.objects.link(obj)
        obj["Lumora.ObraFisica"] = uid
        obj["Lumora.Componente"] = label
        obj["Lumora.Revision"] = revision
        for k, v in info.items():
            obj["Lumora." + k] = v
        obj.show_in_front = True
        obj.color = (
            (0.1, 0.65, 1, 1)
            if label.startswith(("Alcantarilla", "Cuenca", "Subdrén", "Cuneta", "Bajante"))
            else (0.94, 0.46, 0.12, 1)
        )
        if label.startswith(("Armado · ", "MEF · ")):
            obj.color = (0.12, 0.8, 0.55, 1) if info["ok"] else (1, 0.05, 0.03, 1)
        if label.startswith("Inundación"):
            obj.color = {
                0.01: (0.15, 0.75, 1, 0.6),
                0.1: (0.04, 0.34, 0.92, 0.7),
                0.3: (0.66, 0.1, 0.6, 0.8),
            }[info["threshold"]]
        current.append(obj)
    for obj in found.values():
        old = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if not old.users:
            bpy.data.meshes.remove(old)
    ctx.view_layer.update()
    for obj in current:
        obj["Lumora.Sello"] = site._stamp(obj)
