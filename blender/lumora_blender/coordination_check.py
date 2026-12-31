"""Sample surveyed terrain without closing holes or changing the reference meshes."""

import csv
import json
import math

from mathutils.bvhtree import BVHTree

from . import member_sync, site_review
from .member_exchange import KEY, packet
from .coordination import check_frame, project_row, rotate


def terrain(obj, scale):
    if not obj or not obj.get(site_review.PART, "").startswith("TIN/") or obj.type != "MESH":
        raise ValueError("Activa una superficie TIN de Civil 3D.")
    mesh = obj.data
    if (
        obj.modifiers
        or mesh.shape_keys
        or not mesh.polygons
        or any(len(f.vertices) != 3 for f in mesh.polygons)
    ):
        raise ValueError("Revisa la triangulación de la superficie activa.")
    points = [tuple(v * scale for v in obj.matrix_world @ p.co) for p in mesh.vertices]
    faces = [tuple(f.vertices) for f in mesh.polygons]
    tree = BVHTree.FromPolygons([(x, y, 0) for x, y, _ in points], faces, all_triangles=True)

    def height(x, y):
        # Adjacent triangles may share the queried edge. Include both, without
        # filling holes. Evaluate in double precision after the float BVH search.
        hits = []
        radius = max(0.00001, max(abs(x), abs(y)) * 2e-7)
        for _, _, index, _ in tree.find_nearest_range((x, y, 0), radius):
            a, b, c = (points[i] for i in faces[index])
            ux, uy = b[0] - a[0], b[1] - a[1]
            vx, vy = c[0] - a[0], c[1] - a[1]
            den = ux * vy - uy * vx
            if abs(den) < 1e-12:
                continue
            dx, dy = x - a[0], y - a[1]
            u, v = (dx * vy - dy * vx) / den, (dy * ux - dx * uy) / den
            if min(u, v, 1 - u - v) >= -1e-7:
                hits.append(a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]))
        if not hits:
            return None, "Sin cobertura"
        if max(hits) - min(hits) > 0.001:
            return None, "Cota ambigua"
        return math.fsum(hits) / len(hits), ""

    return height


def samples(obj, scale):
    if KEY in obj:
        if member_sync.STAMP not in obj:
            raise ValueError("Sin vínculo coordinado")
        meta = json.loads(obj[member_sync.STAMP])
        if not meta.get("frame"):
            raise ValueError("Vínculo sin hitos")
        row = packet(json.loads(obj[KEY]))["members"][0]
        current = member_sync.local_row(obj, row, meta, scale * 1000)
        axis = project_row(current, meta)
        for label, key in [("Inicio", "start"), ("Fin", "end")]:
            other = axis["start" if key == "end" else "end"]
            if math.dist(axis[key][:2], other[:2]) < 1 and axis[key][2] > other[2]:
                continue
            yield label, tuple(v / 1000 for v in axis[key])
    else:
        if obj.type != "MESH" or obj.modifiers or obj.data.shape_keys or not obj.data.vertices:
            raise ValueError("Revisa la geometría CAD")

        # The lowest vertices are actual CAD points, never the corners of a bounding box.
        def vertices():
            for p in obj.data.vertices:
                yield tuple(v * scale for v in obj.matrix_world @ p.co)

        base = min(p[2] for p in vertices())
        seen = set()
        for i, point in enumerate(vertices()):
            if abs(point[2] - base) < 0.0001 and point not in seen:
                seen.add(point)
                yield "Base " + str(i + 1), point


def checked_frame(scene, obj):
    scale = scene.unit_settings.scale_length
    ledger = json.loads(scene["_lm_terrain_" + obj[site_review.SOURCE][:32]])
    stamp = ledger["parts"][obj[site_review.PART]]["stamp"]
    if ledger["scale"] != scale or not stamp or site_review._stamp(obj) != stamp:
        raise ValueError("La referencia o la escala cambió en Blender. Revisa el TIN de referencia.")
    frame = check_frame(json.loads(obj.data["Lumora.Marco"]))
    if (
        frame != ledger["frame"]
        or ledger["parts"][obj[site_review.PART]]["revision"] != obj.data["Lumora.Revision"]
    ):
        raise ValueError("La revisión o el marco de la referencia cambió.")
    return frame


def checked_terrain(scene, tin):
    height = terrain(tin, scene.unit_settings.scale_length)
    return height, checked_frame(scene, tin)


def survey(ctx, tolerance, target, selected):
    if ctx.mode != "OBJECT":
        raise ValueError("Vuelve al modo Objeto.")
    ctx.view_layer.update()
    tin = ctx.active_object
    scale = ctx.scene.unit_settings.scale_length
    height, frame = checked_terrain(ctx.scene, tin)
    rows, flagged = [], set()
    objects = ctx.selected_objects if selected else ctx.view_layer.objects
    for obj in objects:
        if KEY not in obj and not (
            site_review.PART in obj and not obj[site_review.PART].startswith("TIN/")
        ):
            continue
        if obj.type == "MESH" and "Lumora.Civil" in obj.data:
            continue  # Civil axes and networks are not solid CAD foundations.
        if not obj.visible_get():
            continue
        identity = [
            obj.get("Origen", "AutoCAD"),
            obj.get("Modelo", obj.get("Lumora.Origen", "")),
            obj.get("Identificador", obj.get(site_review.PART, "")),
            obj.name,
            obj.get("Lumora.DWG", ""),
            obj.get("Lumora.Xref", ""),
            obj.data.get("Lumora.Revision", "") if obj.data else "",
        ]
        try:
            for label, point in samples(obj, scale):
                if len(rows) >= 50000:
                    raise RuntimeError("Selecciona un lote de hasta 50.000 puntos de control.")
                ground, state = height(*point[:2])
                delta = None if ground is None else (point[2] - ground) * 1000 - target
                if delta is not None:
                    state = "Dentro" if abs(delta) <= tolerance else "Revisar"
                if state != "Dentro":
                    flagged.add(obj.name)
                xyz = [v + o for v, o in zip(rotate(point, frame, True), frame["origin"])]
                rows.append(
                    [
                        *identity,
                        label,
                        *xyz,
                        None if ground is None else ground + frame["origin"][2],
                        delta,
                        state,
                    ]
                )
        except (ValueError, TypeError, ArithmeticError, KeyError, IndexError) as exc:
            flagged.add(obj.name)
            rows.append([*identity, "", None, None, None, None, None, str(exc)])
    if not rows:
        raise ValueError("Elige barras o piezas CAD visibles junto con la superficie activa.")
    return rows, flagged


def write_csv(path, scene, tin, rows, tolerance, target):
    frame = json.loads(tin.data["Lumora.Marco"])
    datum = ""
    if frame["document"].startswith(site_review.SITE_PREFIX):
        datum = json.loads(scene[frame["document"]])["datum"]
    header = [
        "Aplicación",
        "Modelo",
        "ID",
        "Objeto",
        "DWG",
        "Xref",
        "Revisión CAD",
        "Control",
        "Este m",
        "Norte m",
        "Cota m",
        "Cota TIN m",
        "Desvío mm",
        "Estado",
        "Superficie",
        "Origen TIN",
        "Revisión TIN",
        "Huella TIN",
        "EPSG",
        "Datum vertical",
        "Objetivo mm",
        "Tolerancia mm",
    ]
    context = [
        tin[site_review.PART],
        tin["Lumora.Origen"],
        tin.data["Lumora.Revision"],
        tin.data["Lumora.Huella"],
        frame["epsg"] or "",
        datum,
        target,
        tolerance,
    ]

    def cell(v):
        if isinstance(v, float):
            if not math.isfinite(v):
                raise ValueError("Coordenada no válida.")
            return round(v, 6)
        if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + v
        return v

    with open(path, "w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out, delimiter=";")
        writer.writerow(header)
        for row in rows:
            writer.writerow([cell(v) for v in row + context])
