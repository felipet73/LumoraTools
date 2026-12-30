"""Civil corridor and work evidence carried in the IFC occurrence, in metres."""

import json
from math import dist, pi, isfinite, hypot, cos, sin
from urllib.parse import quote
from . import road_geometry, road_materials


def ribbon(points):
    """Left edge, crown and right edge, in the same XYZ metres as the IFC mesh."""
    return [[round(c, 6) for c in p] for p in (points[0], points[len(points) // 2], points[-1])]


def corridor(sections, origin=0.0):
    data = road_geometry.quantities(sections)
    road_materials.breakdown(sections, data, {})
    profiles = []
    for section in sections:
        paths = {}
        for key in ("top", "datum"):
            paths[key] = [[round(x, 6), round(z + origin, 6)] for x, _, _, z in section[key]]
        axis = min(section["top"], key=lambda p: abs(p[0])) if section["top"] else None
        center = [round(v, 5) for v in axis[1:3]] if axis else None
        profiles.append(
            dict(
                center=center,
                # Top stores (offset, x, y, z). Survey heights above include origin,
                # while the geometry exported to IFC uses local elevations.
                ribbon=ribbon([p[1:4] for p in section["top"]]) if section["top"] else None,
                pk=section["pk"],
                region=section["region"],
                **paths,
                areas=[[v["code"], v["area"]] for v in section.get("layers", {}).values()]
            )
        )
    intervals = []
    for entry in data["intervals"]:
        intervals.append(
            dict(
                index=entry["index"],
                warning=(
                    entry["warning"]
                    if entry.get("warning") in ("overlap", "section")
                    else entry.get("layerWarning")
                ),
                quantities=[
                    [m["code"], m["volume"]] for m in entry["materials"] if m["key"].startswith("layer/")
                ],
            )
        )
    return dict(profiles=profiles, intervals=intervals)


def bars(vertices, edges, diameter, links=False):
    """Render swept axes as capped octagons, measure the axes, never the display tessellation."""
    points, faces = [], []
    kg = 0.0
    # road_bridge_steel.axes emits one contiguous chain per bar. Closed
    # paths with links enabled are the 10 mm hoops in beam() and column().
    chain = []

    def draw(path):
        nonlocal kg
        r = (10 if links and dist(path[0], path[-1]) < 1e-6 else diameter) / 2000
        for a, b in zip(path, path[1:]):
            length = dist(a, b)
            if length < 1e-9:
                continue
            kg += 7850 * pi * r * r * length
            x, y, z = [(t - s) / length for s, t in zip(a, b)]
            h = hypot(x, y)
            u = (-y / h, x / h, 0) if h > 1e-10 else (1, 0, 0)
            v = (-z * u[1], z * u[0], x * u[1] - y * u[0])
            index = len(points)
            for p in (a, b):
                for j in range(8):
                    angle = j * pi / 4
                    points.append(
                        tuple(p[k] + r * (u[k] * cos(angle) + v[k] * sin(angle)) for k in range(3))
                    )
            for j in range(8):
                m, n = index + j, index + (j + 1) % 8
                faces.extend([(m, n, n + 8), (m, n + 8, m + 8)])
            for j in range(1, 7):
                faces.extend([(index, index + j + 1, index + j), (index + 8, index + j + 8, index + j + 9)])

    for i, j in edges:
        if not chain or chain[-1] != i:
            if chain:
                draw([vertices[k] for k in chain])
            chain = [i]
        chain.append(j)
    if chain:
        draw([vertices[k] for k in chain])
    return points, faces, kg


def ditch_panels(vertices, faces, stations):
    """Sum the actual triangles between each pair of consecutive station rings."""
    from .ifc_builder import mesh_metrics

    n = len(stations)
    if n < 2 or not all(map(isfinite, stations)) or any(a >= b for a, b in zip(stations, stations[1:])):
        raise ValueError("Progresivas de cuneta")
    size, remainder = divmod(len(vertices), n)
    if remainder or size not in (3, 4):
        raise ValueError("Sección de cuneta")
    strips = [[] for _ in range(n - 1)]
    for face in faces:
        ring = min(face) // size
        if ring < 0 or ring >= n - 1 or max(face) // size != ring + 1:
            raise ValueError("Panel de cuneta")
        strips[ring].append(tuple(i - ring * size for i in face))
    result = []
    for j, strip in enumerate(strips):
        points = vertices[j * size : (j + 2) * size]
        if sum(len(face) - 2 for face in strip) != 2 * (size - 1):
            raise ValueError("Cuneta incompleta")
        result.append((stations[j], stations[j + 1], mesh_metrics(points, strip)["area"]))
    return result


def pipe_axis(path, diameter, crossing_pk=None):
    """Station along the installed 3D centreline, independent of the road PK."""
    if len(path) < 2 or any(len(p) != 3 or not all(map(isfinite, p)) for p in path):
        raise ValueError("Eje de tubería")
    length = sum(dist(a, b) for a, b in zip(path, path[1:]))
    if not isfinite(length) or length < 0.001:
        raise ValueError("Longitud de tubería")
    return length, dict(
        points=[[round(v, 6) for v in p] for p in path],
        diameterMm=round(1000 * diameter, 3) if diameter and diameter > 0 else None,
        crossingPk=crossing_pk,
    )


def sleeve_axis(vertices):
    """Read the two outer and two inner rings emitted by road_bodies.sleeve."""
    if not vertices or len(vertices) % 128:
        raise ValueError("Sección de tubería desconocida")
    path = []
    for i in range(0, len(vertices), 128):
        ends = []
        for j in (i, i + 64):
            a, b = vertices[j], vertices[j + 16]
            ends.append([(x + y) / 2 for x, y in zip(a, b)])
        if path and dist(path[-1], ends[0]) > 0.001:
            raise ValueError("Subdrén discontinuo")
        if not path:
            path.append(ends[0])
        path.append(ends[1])
    return path, dist(vertices[0], vertices[16])


def encode(document):
    return quote(json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False), safe="")


def evidence(scene, obj, props, vertices, faces, edges=()):
    """Returns IFC-only geometry for axis objects, leaving the scene untouched."""
    label = str(obj.get("Lumora.Componente", ""))
    key = str(obj.get("Lumora.Elemento", ""))
    manual = props.get("Lumora.RubroVial")
    if not (key.startswith(("CORRIDOR/", "NETWORK/")) or label or manual):
        return None
    from . import ifc_builder, site_review

    doc = dict(
        source=key or label or obj.name,
        drawing=obj.get("Lumora.DWG") or obj.get("Lumora.ObraFisica") or "",
        revision=obj.data.get("Lumora.Revision", obj.get("Lumora.Revision", 0)),
        hash=obj.data.get("Lumora.Huella", ""),
        items=[],
    )

    def number(key):
        try:
            x = float(props.get("Lumora." + key))
            return x if isfinite(x) else None
        except (ValueError, TypeError):
            return None

    pk = number("pk")
    start = number("Desde")
    end = number("Hasta")

    def add(name, unit, qty, method):
        if qty is not None and isfinite(qty) and qty > 0:
            doc["items"].append(
                dict(
                    name=name,
                    unit=unit,
                    quantity=qty,
                    method=method,
                    start=start if start is not None else pk,
                    end=end if end is not None else pk,
                )
            )
        else:
            doc["warning"] = "Cantidad pendiente. Revisa geometría, dimensiones y unidad."

    def pipe(name, path, diameter, method):
        length, guide = pipe_axis(path, diameter, pk)
        add(name, "m", length, method)
        doc["items"][-1].update(start=0, end=length, pipe=guide)

    generated = None
    try:
        meta = json.loads(obj.data.get("Lumora.Civil", "{}"))
        if manual:
            unit = props.get("Lumora.UnidadVial", "u")
            qty = number("CantidadVial")
            add(str(manual), unit, qty, "Declarada en Blender")
        elif meta.get("sections") or meta.get("route"):
            from .road_control import _intact

            if not _intact(scene, obj):
                doc["warning"] = (
                    "La geometría cambió en Blender. Actualiza las secciones o la red de Civil 3D."
                )
            elif meta.get("sections"):
                frame = json.loads(obj.data["Lumora.Marco"])
                doc.update(corridor(meta["sections"], frame["origin"][2]))
            elif meta.get("kind") in ("pipe", "pressure"):
                path = meta["route"]
                pipe("Tubería · " + obj.name, path, meta.get("diameter"), "Eje Civil 3D")
                if not faces and meta.get("diameter"):
                    generated = bars(
                        path, list(zip(range(len(path) - 1), range(1, len(path)))), 1000 * meta["diameter"]
                    )[:2]
        elif label.startswith("Armado · ") and not faces and edges and number("bar"):
            pts, tri, kg = bars(vertices, edges, number("bar"), bool(number("links")))
            generated = pts, tri
            add("Acero de puente", "kg", kg, "Ejes modelados · 7850 kg/m³ · cercos Ø10")
        elif label.startswith(("Alcantarilla", "Bajante", "Subdrén")):
            path, outer_diameter = sleeve_axis(vertices)
            pipe(
                label.split(" · ")[0] + " · tubería", path,
                number("diameter") or outer_diameter, "Longitud de eje",
            )
        elif label.startswith("Cuneta"):
            stations = obj.get("Lumora.estacionesCuneta")
            if stations is not None:
                panels = ditch_panels(vertices, faces, list(stations))
                width = len(vertices) // len(stations)
                rings = [ribbon(vertices[i:i + width]) for i in range(0, len(vertices), width)]
                for j, (start, end, area) in enumerate(panels):
                    add("Revestimiento de cuneta", "m²", area, "Superficie por panel de cuneta")
                    if area > 0:
                        doc["items"][-1]["ribbons"] = rings[j:j + 2]
            else:
                area = ifc_builder.mesh_metrics(vertices, faces)["area"]
                add("Revestimiento de cuneta", "m²", area, "Superficie desarrollada")
        elif label.startswith(
            (
                "Sección de puente",
                "Cabezal",
                "Estribo",
                "Viga ",
                "Pila ",
                "Pilote ",
                "Encepado",
                "Disipador",
                "Muro",
            )
        ):
            bridge = not label.startswith(("Cabezal entrada", "Cabezal salida", "Disipador", "Muro"))
            add(
                (
                    "Hormigón de puente"
                    if bridge
                    else "Hormigón de drenaje" if not label.startswith("Muro") else "Hormigón de muro"
                ),
                "m³",
                ifc_builder.mesh_metrics(vertices, faces)["volume"],
                "Volumen cerrado",
            )
        elif key.startswith("CORRIDOR/"):
            doc["warning"] = "El corredor requiere secciones Top y Datum con áreas por código."
        else:
            return None
        if (
            label
            and obj.get("Lumora.Sello")
            and site_review._stamp(obj) != obj["Lumora.Sello"]
            and not manual
        ):
            doc.update(
                items=[], warning="Obra editada después del cálculo. Confirma su medición en Blender."
            )
    except (KeyError, TypeError, ValueError, IndexError, RuntimeError):
        doc.update(items=[], warning="Revisa los datos de origen de Civil 3D.")
    props["VialDatos"] = encode(doc)
    return generated
