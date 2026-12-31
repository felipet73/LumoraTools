"""Scene data → IFC 4 with IfcOpenShell (no Blender imports, so it can be tested anywhere).

The Blender add-on collects plain data (names, world vertices, faces,
collections, materials, custom properties) and this module builds the IFC:
project, units, contexts, site, building, one storey per collection, one
element per mesh with its class, geometry, material and property sets.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Vec = Tuple[float, float, float]

# Words in the object name that decide its IFC class (Spanish and English).
CLASS_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("IfcCurtainWall", ("muro cortina", "curtain")),
    ("IfcWall", ("muro", "pared", "tabique", "wall", "mamposteria", "mampostería")),
    ("IfcSlab", ("losa", "contrapiso", "slab", "entrepiso", "piso", "floor")),
    ("IfcColumn", ("columna", "pilar", "column")),
    ("IfcBeam", ("viga", "beam", "cadena", "nervio", "vigueta", "joist", "rib")),
    ("IfcDoor", ("puerta", "door")),
    ("IfcWindow", ("ventana", "window")),
    ("IfcRoof", ("cubierta", "techo", "tejado", "roof")),
    ("IfcStair", ("escalera", "stair")),
    ("IfcRailing", ("baranda", "pasamanos", "railing")),
    ("IfcFooting", ("zapata", "cimiento", "cimentacion", "cimentación", "plinto", "footing")),
    ("IfcCovering", ("cielo raso", "cieloraso", "ceiling", "revestimiento", "covering")),
    ("IfcFurniture", ("mueble", "silla", "mesa", "furniture", "chair", "table")),
    ("IfcPlate", ("placa", "plate")),
    ("IfcMember", ("perfil", "correa", "member")),
]
IFC_CLASSES = {c for c, _ in CLASS_RULES} | {"IfcBuildingElementProxy", "IfcGeographicElement", "IfcReinforcingBar", "IfcMechanicalFastener"}
IFC_CLASSES.update({"IfcPipeSegment", "IfcPipeFitting", "IfcDuctSegment", "IfcDuctFitting", "IfcCableSegment", "IfcCableCarrierSegment", "IfcOutlet", "IfcSwitchingDevice", "IfcLightFixture", "IfcElectricDistributionBoard", "IfcSanitaryTerminal", "IfcPump", "IfcValve", "IfcTank"})


def classify(name: str, explicit: Optional[str] = None) -> str:
    """IFC class for an object: an explicit ``ifc_class`` wins, then words in the name."""
    if explicit:
        wanted = explicit.strip()
        if not wanted.lower().startswith("ifc"):
            wanted = "Ifc" + wanted
        if wanted == "IfcFurnishingElement":
            return "IfcFurniture"
        for known in IFC_CLASSES:
            if known.lower() == wanted.lower():
                return known
    text = re.sub(r"[._\-]+", " ", name.lower())
    for ifc_class, words in CLASS_RULES:
        if any(re.search(r"(^|\W)" + re.escape(w), text) for w in words):
            return ifc_class
    return "IfcBuildingElementProxy"


def mesh_metrics(vertices: Sequence[Vec], faces: Sequence[Sequence[int]]) -> Dict[str, Any]:
    """Surface area (m²) and, for closed meshes, enclosed volume (m³)."""
    area = 0.0
    volume = 0.0
    edges: Dict[Tuple[int, int], int] = {}
    for face in faces:
        if len(face) < 3:
            continue
        a = vertices[face[0]]
        for i in range(1, len(face) - 1):
            b, c = vertices[face[i]], vertices[face[i + 1]]
            ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            cross = (
                ab[1] * ac[2] - ab[2] * ac[1],
                ab[2] * ac[0] - ab[0] * ac[2],
                ab[0] * ac[1] - ab[1] * ac[0],
            )
            area += 0.5 * math.sqrt(cross[0] ** 2 + cross[1] ** 2 + cross[2] ** 2)
            volume += (
                a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])
            ) / 6.0
        for i in range(len(face)):
            e = (face[i], face[(i + 1) % len(face)])
            key = (min(e), max(e))
            edges[key] = edges.get(key, 0) + 1
    closed = bool(edges) and all(n == 2 for n in edges.values())
    zs = [v[2] for v in vertices] or [0.0]
    return {
        "area": round(area, 4),
        "volume": round(abs(volume), 4) if closed else None,
        "closed": closed,
        "min_z": min(zs),
        "max_z": max(zs),
    }


def describe(objects: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Adds class and metrics to collected objects (used by takeoff and IFC)."""
    out = []
    for o in objects:
        m = mesh_metrics(o["vertices"], o["faces"])
        out.append({**o, "ifc_class": classify(o["name"], o.get("ifc_class")), **m})
    return out


def takeoff_tables(objects: Iterable[Dict[str, Any]], es: bool = True) -> List[Dict[str, Any]]:
    """Quantity tables for the Lumora panel: totals by IFC class and one row per element."""
    items = describe(objects)
    by_class: Dict[str, List[float]] = {}
    for o in items:
        row = by_class.setdefault(o["ifc_class"], [0, 0.0, 0.0])
        row[0] += 1
        row[1] += o["area"]
        row[2] += o["volume"] or 0.0
    summary = {
        "title": "Por clase IFC" if es else "By IFC class",
        "columns": ["Clase IFC", "Cantidad", "Área (m²)", "Volumen (m³)"]
        if es
        else ["IFC class", "Count", "Area (m²)", "Volume (m³)"],
        "rows": [[k, v[0], round(v[1], 3), round(v[2], 3)] for k, v in sorted(by_class.items())],
    }
    detail = {
        "title": "Elementos" if es else "Elements",
        "columns": ["Nombre", "Clase IFC", "Nivel", "Material", "Área (m²)", "Volumen (m³)"]
        if es
        else ["Name", "IFC class", "Storey", "Material", "Area (m²)", "Volume (m³)"],
        "rows": [
            [
                o["name"],
                o["ifc_class"],
                o.get("storey") or "",
                o.get("material") or "",
                round(o["area"], 3),
                "" if o["volume"] is None else round(o["volume"], 3),
            ]
            for o in items
        ],
    }
    return [summary, detail]


def _api():
    try:
        import ifcopenshell  # noqa: F401
        import ifcopenshell.api  # noqa: F401
        import ifcopenshell.api.aggregate  # noqa: F401
        import ifcopenshell.api.context  # noqa: F401
        import ifcopenshell.api.geometry  # noqa: F401
        import ifcopenshell.api.material  # noqa: F401
        import ifcopenshell.api.project  # noqa: F401
        import ifcopenshell.api.pset  # noqa: F401
        import ifcopenshell.api.root  # noqa: F401
        import ifcopenshell.api.spatial  # noqa: F401
        import ifcopenshell.api.unit  # noqa: F401
    except ImportError as exc:  # Bonsai ships IfcOpenShell; without it there is no IFC
        raise RuntimeError("IFC_UNAVAILABLE") from exc
    return ifcopenshell


def _simple(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) and not (isinstance(value, float) and math.isnan(value))


def build_ifc(scene: Dict[str, Any]):
    """Builds an ``ifcopenshell.file`` (IFC4) from collected scene data.

    ``scene`` = {"project", "site", "building", "author"?, "objects": [{"name",
    "vertices" (world, metres), "faces", "storey"?, "material"?, "ifc_class"?,
    "properties"?: {...}}]}.
    """
    from . import ifc_identity
    ifcopenshell = _api()
    project_id = ifc_identity.prepare(scene)
    api = ifcopenshell.api
    import numpy as np

    f = api.project.create_file(version="IFC4")
    project = api.root.create_entity(f, ifc_class="IfcProject", name=scene.get("project") or "Proyecto Lumora")
    project.GlobalId = project_id
    api.unit.assign_unit(f, units=[
        api.unit.add_si_unit(f, unit_type=unit)
        for unit in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")
    ])
    model = api.context.add_context(f, context_type="Model")
    body = api.context.add_context(
        f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model
    )
    site = api.root.create_entity(f, ifc_class="IfcSite", name=scene.get("site") or "Terreno")
    building = api.root.create_entity(f, ifc_class="IfcBuilding", name=scene.get("building") or "Edificio")
    site.GlobalId = ifc_identity.derived(project_id, "site")
    building.GlobalId = ifc_identity.derived(project_id, "building")
    api.aggregate.assign_object(f, relating_object=project, products=[site])
    api.aggregate.assign_object(f, relating_object=site, products=[building])

    items = describe(scene.get("objects") or [])
    if not items:
        raise RuntimeError("NO_ELEMENTS")

    # One storey per collection, ordered by the lowest point of its objects.
    levels: Dict[str, float] = {}
    for o in items:
        key = o.get("storey") or "Nivel 0"
        levels[key] = min(levels.get(key, o["min_z"]), o["min_z"])
    storeys = {}
    for name, elevation in sorted(levels.items(), key=lambda kv: kv[1]):
        storey = api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=name)
        storey.GlobalId = ifc_identity.derived(project_id, "level/" + name)
        storey.Elevation = round(elevation, 4)
        matrix = np.eye(4)
        matrix[2][3] = elevation
        api.geometry.edit_object_placement(f, product=storey, matrix=matrix)
        storeys[name] = storey
    api.aggregate.assign_object(f, relating_object=building, products=list(storeys.values()))

    _lights(f, scene.get("lights", []), model, storeys)
    return append_meshes(f, items, body, storeys)


def merge_bonsai(source, objects, changes=None):
    """Keep original GUIDs, relationships and property sets in a separate export copy."""
    ifcopenshell = _api()
    f = ifcopenshell.file.from_string(source.to_string())
    contexts = [c for c in f.by_type("IfcGeometricRepresentationContext")
                if c.ContextType == "Model"]
    body = next((c for c in contexts if c.ContextIdentifier == "Body"), None)
    storeys = {s.Name: s for s in f.by_type("IfcBuildingStorey")}
    if not contexts:
        raise RuntimeError("IFC_INVALID_GEOMETRY")
    import ifcopenshell.api.type
    import ifcopenshell.util.element as elements
    import ifcopenshell.util.unit
    import numpy as np

    api = ifcopenshell.api
    items = describe(objects)
    # Create missing storeys on the copy. Do not silently assign new levels to the first floor.
    elevations = {}
    for name, z in ([(o["storey"] or "Nivel 0", o["min_z"]) for o in items] +
                    [(v["level"], v["elevation"]) for v in (changes or {}).values() if v.get("level")]):
        elevations[name] = min(elevations.get(name, z), z)
    for name, z in elevations.items():
        if name in storeys:
            continue
        parents = f.by_type("IfcBuilding") or f.by_type("IfcSite") or f.by_type("IfcProject")
        if not parents:
            raise RuntimeError("IFC_INVALID_GEOMETRY")
        storey = api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=name)
        storey.Elevation = float(z) / ifcopenshell.util.unit.calculate_unit_scale(f)
        api.aggregate.assign_object(f, relating_object=parents[0], products=[storey])
        matrix = np.eye(4)
        matrix[2][3] = z
        api.geometry.edit_object_placement(f, product=storey, matrix=matrix)
        storeys[name] = storey

    styles = {}
    for guid, change in (changes or {}).items():
        product = f.by_guid(guid)
        if change.get("surface") and product.Representation:
            name, rgba = change["surface"]
            for rep in product.Representation.Representations:
                if rep.RepresentationIdentifier != "Body" or f.get_total_inverses(rep) > 1:
                    continue
                for part in rep.Items:
                    if not part.StyledByItem and not part.is_a("IfcMappedItem") and f.get_total_inverses(part) == 1:
                        _style(f, styles, part, name, rgba)
        kind = change.get("class")
        if kind and not product.is_a(kind):
            # Reclassifying a typed occurrence would also reclassify its siblings.
            if elements.get_type(product):
                api.type.unassign_type(f, related_objects=[product])
            product = api.root.reassign_class(f, product=product, ifc_class=kind)
        if change.get("level"):
            api.spatial.assign_container(f, relating_structure=storeys[change["level"]], products=[product])
        if change.get("technical"):
            from . import ifc_technical
            ifc_technical.write(f, product, change["technical"])
        if change.get("sync"):
            sync = api.pset.add_pset(f, product=product, name="Lumora_Sync")
            if len(elements.get_elements_by_pset(sync)) > 1:
                sync = api.pset.unshare_pset(f, products=[product], pset=sync)[0]
            api.pset.edit_pset(f, pset=sync, properties={k:f.createIfcText(v) for k,v in change["sync"].items()})
        if change.get("props"):
            name = "Lumora_Propiedades"
            existing = elements.get_pset(product, name, should_inherit=False)
            if existing:
                pset = f.by_id(existing["id"])
                if len(elements.get_elements_by_pset(pset)) > 1:
                    pset = api.pset.unshare_pset(f, products=[product], pset=pset)[0]
            else:
                pset = api.pset.add_pset(f, product=product, name=name)
            props = dict(change["props"])
            if "VialDatos" in props:
                props["VialDatos"] = f.createIfcText(props["VialDatos"])
            if existing and "LM.Struct.Status" in props:
                # Remove obsolete forces on this occurrence, including stale returns.
                for key in existing:
                    if key.startswith("LM.Struct.") and key not in props:
                        props[key] = None
            api.pset.edit_pset(f, pset=pset, properties=props)
    return append_meshes(f, items, body or contexts[0], storeys)


def mesh_body(f, o, body, local, styles, images):
    """Build a detached body so an IFC revision can replace just the old representation."""
    from . import ifc_texture
    api = _api().api
    groups = visual_groups(o)
    vertices, faces = [], []
    for _, _, _, group, _ in groups:
        # Compact the vertices of each material instead of duplicating a
        # complete high-poly mesh for every slot.
        mapping = {}
        faces.append([[mapping.setdefault(i, len(mapping)) for i in face] for face in group])
        vertices.append([local[i] for i in mapping])
    # IfcOpenShell converts the vertices of one call to a rectangular
    # numpy array. Material groups may have different vertex counts.
    reps = []
    for v, g, (_, _, image, _, coords) in zip(vertices, faces, groups):
        if not image:
            reps.append(api.geometry.add_mesh_representation(f, context=body, vertices=[v], faces=[g]))
            continue
        import ifcopenshell.util.unit
        unit = ifcopenshell.util.unit.calculate_unit_scale(f)
        points = f.createIfcCartesianPointList3D([[float(x / unit) for x in point] for point in v])
        part = f.createIfcTriangulatedFaceSet(points, None, bool(o["closed"] and len(groups) == 1),
                                              [[i + 1 for i in face] for face in g], None)
        reps.append(f.createIfcShapeRepresentation(body, "Body", "Tessellation", [part]))
        if image not in images:
            images[image] = f.createIfcImageTexture(image.repeat, image.repeat, "DIFFUSE", None, None, image.uri())
        uv, indices = ifc_texture.uv_index(coords)
        f.createIfcIndexedTriangleTextureMap([images[image]], part, f.createIfcTextureVertexList(uv), indices)
    rep = reps[0]
    if len(reps) > 1:
        rep.Items = [part for group in reps for part in group.Items]
        for group in reps[1:]:
            f.remove(group)
    for part, (name, color, image, _, _) in zip(rep.Items, groups):
        if color:
            _style(f, styles, part, name, color, images.get(image))
    return rep


def append_meshes(f, items, body, storeys, *, live=None):
    import numpy as np
    from . import cad_ports, ifc_texture, ifc_identity
    reserved = {root.GlobalId for root in f.by_type("IfcRoot")} if live is None else live["reserved"]
    products = []
    if f.schema != "IFC2X3":
        ifc_texture.prepare(items)
    images = {}
    api = _api().api
    materials: Dict[str, Any] = {} if live is None else live["materials"]
    styles = {} if live is None else live["styles"]
    for o in items:
        element = api.root.create_entity(f, ifc_class=o["ifc_class"], name=o["name"][:255])
        if live is not None:
            live["product"] = element
        if ifc_identity.valid(o.get("ifcGlobalId")):
            if o["ifcGlobalId"] in reserved:
                raise RuntimeError("IFC_INVALID_GEOMETRY")
            element.GlobalId = o["ifcGlobalId"]
            reserved.add(element.GlobalId)
        storey = storeys.get(o.get("storey") or "Nivel 0") or next(iter(storeys.values()))
        if live is None:
            api.spatial.assign_container(f, relating_structure=storey, products=[element])
        else:
            # A transaction records every previous RelatedElements list for undo.
            # Keep it bounded even for thousands of new meshes on a single floor.
            buckets = live.setdefault("buckets", {})
            rel = buckets.get(storey.id())
            if rel is None or len(rel.RelatedElements) >= 32:
                import ifcopenshell.guid
                buckets[storey.id()] = f.create_entity("IfcRelContainedInSpatialStructure",
                    GlobalId=ifcopenshell.guid.new(), RelatingStructure=storey, RelatedElements=[element])
            else:
                rel.RelatedElements = (*rel.RelatedElements, element)
        verts = o["vertices"]
        # Place the element at its lowest-left corner; the mesh keeps world shape.
        origin = (min(v[0] for v in verts), min(v[1] for v in verts), min(v[2] for v in verts))
        if live is not None:
            # A live Bonsai mesh must keep its Blender pivot on subsequent edits.
            origin = live["origin"]
        local = [[v[0] - origin[0], v[1] - origin[1], v[2] - origin[2]] for v in verts]
        matrix = np.eye(4)
        matrix[0][3], matrix[1][3], matrix[2][3] = origin
        api.geometry.edit_object_placement(f, product=element, matrix=matrix)
        if o.get("cad_ports"):
            products.append((o, element, element.ObjectPlacement, origin))
        rep = mesh_body(f, o, body, local, styles, images)
        api.geometry.assign_representation(f, product=element, representation=rep)

        if o.get("material"):
            mat = materials.get(o["material"])
            if mat is None:
                mat = materials[o["material"]] = api.material.add_material(f, name=o["material"][:255])
            api.material.assign_material(f, products=[element], material=mat)

        pset = api.pset.add_pset(f, product=element, name="Lumora_Origen")
        api.pset.edit_pset(
            f,
            pset=pset,
            properties={
                "Programa": "Blender",
                "NombreOriginal": o["name"][:255],
                "Coleccion": (o.get("storey") or "")[:255],
                "Cerrado": bool(o["closed"]),
            },
        )
        qto = api.pset.add_qto(f, product=element, name="Qto_LumoraCantidades")
        quantities = {"GrossSurfaceArea": float(o["area"])}
        if o["volume"] is not None:
            quantities["GrossVolume"] = float(o["volume"])
        api.pset.edit_qto(f, qto=qto, properties=quantities)
        if o.get("technical"):
            from . import ifc_technical
            ifc_technical.write(f, element, o["technical"])
        extra = {k[:255]: v for k, v in (o.get("properties") or {}).items() if _simple(v)}
        if o.get("sync"):
            sync = api.pset.add_pset(f, product=element, name="Lumora_Sync")
            api.pset.edit_pset(f, pset=sync, properties={k:f.createIfcText(v) for k,v in o["sync"].items()})
        if o.get("revit_data") or live is not None:
            from . import revit_ifc_data
            revit_ifc_data.fill(f, element, o)
        elif revit := ifc_identity.revit_fields(extra):
            source = api.pset.add_pset(f, product=element, name="Lumora_Revit")
            api.pset.edit_pset(f, pset=source, properties=revit)
        if extra:
            if "VialDatos" in extra:
                extra["VialDatos"] = f.createIfcText(extra["VialDatos"])
            custom = api.pset.add_pset(f, product=element, name="Lumora_Propiedades")
            api.pset.edit_pset(f, pset=custom, properties=extra)
    cad_ports.write_ifc(f, products)
    return f


def visual_groups(item):
    if "texture_groups" in item:
        return item["texture_groups"]
    return [(name, color, None, faces, []) for (name, color), faces in surface_groups(item).items()]


def surface_groups(item):
    """One representation item per material, still a single selectable BIM element."""
    groups = {}
    slots = item.get("surfaces", {})
    indices = item.get("face_materials")
    for i, face in enumerate(item["faces"]):
        if len(face) < 3:
            continue
        slot = indices[i] if indices is not None else 0
        name, color = slots.get(slot, (item.get("material"), None))
        groups.setdefault((name, tuple(color) if color else None), []).append(face)
    return groups


def _style(f, styles, part, name, rgba, image=None):
    key = (name, rgba, image)
    if key not in styles:
        r, g, b, alpha = rgba
        color = f.createIfcColourRgb(None, float(r), float(g), float(b))
        rendering = f.create_entity("IfcSurfaceStyleRendering", SurfaceColour=color,
                                    Transparency=1. - alpha, DiffuseColour=color, ReflectanceMethod="NOTDEFINED")
        layers = [rendering]
        if image:
            layers.append(f.createIfcSurfaceStyleWithTextures([image]))
        style = f.createIfcSurfaceStyle(name, "BOTH", layers)
        if f.schema == "IFC2X3":
            style = f.createIfcPresentationStyleAssignment([style])
        styles[key] = style
    f.createIfcStyledItem(part, [styles[key]], name)


def light_properties(light):
    # Fragments exposes property sets but not the IfcLightSource placement.
    return {"Tipo": light["type"], "Potencia": light["energy"], "Tamano": light["size"],
            "ColorRGB": ",".join(str(round(c * 255)) for c in light["color"]),
            "Posicion": ",".join(str(v) for v in light["position"]),
            "Direccion": ",".join(str(v) for v in light["direction"]),
            "Radio": light["radius"], "Angulo": light["spread"], "Suavizado": light["blend"]}


def _lights(f, lights, model, storeys):
    import numpy as np
    api = _api().api
    for light in lights:
        name = light["name"]
        fixture = api.root.create_entity(f, ifc_class="IfcLightFixture", name=name)
        level = min(storeys.values(), key=lambda s: abs(s.Elevation - light["position"][2]))
        api.spatial.assign_container(f, relating_structure=level, products=[fixture])
        matrix = np.eye(4)
        matrix[:3, 3] = light["position"]
        api.geometry.edit_object_placement(f, product=fixture, matrix=matrix)
        color = f.createIfcColourRgb(None, *light["color"])
        if light["type"] in ("SUN", "SPOT"):
            direction = f.createIfcDirection(light["direction"])
        args = [name, color, None, 1.]
        if light["type"] == "SUN":
            source = f.createIfcLightSourceDirectional(*args, direction)
        else:
            args.extend([f.createIfcCartesianPoint((0., 0., 0.)), light["radius"], 1., 0., 1.])
            if light["type"] == "SPOT":
                angle = light["spread"]
                source = f.createIfcLightSourceSpot(*args, direction, None, angle, angle * (1. - light["blend"]))
            else:
                source = f.createIfcLightSourcePositional(*args)
        rep = f.createIfcShapeRepresentation(model, "Lighting", "LightSource", [source])
        api.geometry.assign_representation(f, product=fixture, representation=rep)
        pset = api.pset.add_pset(f, product=fixture, name="Lumora_Iluminacion")
        api.pset.edit_pset(f, pset=pset, properties=light_properties(light))
