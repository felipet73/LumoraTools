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
    ("IfcBeam", ("viga", "beam", "cadena")),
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
IFC_CLASSES = {c for c, _ in CLASS_RULES} | {"IfcBuildingElementProxy"}


def classify(name: str, explicit: Optional[str] = None) -> str:
    """IFC class for an object: an explicit ``ifc_class`` wins, then words in the name."""
    if explicit:
        wanted = explicit.strip()
        if not wanted.lower().startswith("ifc"):
            wanted = "Ifc" + wanted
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
    ifcopenshell = _api()
    api = ifcopenshell.api
    import numpy as np

    f = api.project.create_file(version="IFC4")
    project = api.root.create_entity(f, ifc_class="IfcProject", name=scene.get("project") or "Proyecto Lumora")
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
        storey.Elevation = round(elevation, 4)
        matrix = np.eye(4)
        matrix[2][3] = elevation
        api.geometry.edit_object_placement(f, product=storey, matrix=matrix)
        storeys[name] = storey
    api.aggregate.assign_object(f, relating_object=building, products=list(storeys.values()))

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

    for guid, change in (changes or {}).items():
        product = f.by_guid(guid)
        kind = change.get("class")
        if kind and not product.is_a(kind):
            # Reclassifying a typed occurrence would also reclassify its siblings.
            if elements.get_type(product):
                api.type.unassign_type(f, related_objects=[product])
            product = api.root.reassign_class(f, product=product, ifc_class=kind)
        if change.get("level"):
            api.spatial.assign_container(f, relating_structure=storeys[change["level"]], products=[product])
        if change.get("props"):
            name = "Lumora_Propiedades"
            existing = elements.get_pset(product, name, should_inherit=False)
            if existing:
                pset = f.by_id(existing["id"])
                if len(elements.get_elements_by_pset(pset)) > 1:
                    pset = api.pset.unshare_pset(f, products=[product], pset=pset)[0]
            else:
                pset = api.pset.add_pset(f, product=product, name=name)
            api.pset.edit_pset(f, pset=pset, properties=dict(change["props"]))
    return append_meshes(f, items, body or contexts[0], storeys)


def append_meshes(f, items, body, storeys):
    import numpy as np
    api = _api().api
    materials: Dict[str, Any] = {}
    for o in items:
        element = api.root.create_entity(f, ifc_class=o["ifc_class"], name=o["name"][:255])
        storey = storeys.get(o.get("storey") or "Nivel 0") or next(iter(storeys.values()))
        api.spatial.assign_container(f, relating_structure=storey, products=[element])
        verts = o["vertices"]
        # Place the element at its lowest-left corner; the mesh keeps world shape.
        origin = (min(v[0] for v in verts), min(v[1] for v in verts), min(v[2] for v in verts))
        local = [[v[0] - origin[0], v[1] - origin[1], v[2] - origin[2]] for v in verts]
        matrix = np.eye(4)
        matrix[0][3], matrix[1][3], matrix[2][3] = origin
        api.geometry.edit_object_placement(f, product=element, matrix=matrix)
        faces = [list(face) for face in o["faces"] if len(face) >= 3]
        rep = api.geometry.add_mesh_representation(f, context=body, vertices=[local], faces=[faces])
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
        extra = {k[:255]: v for k, v in (o.get("properties") or {}).items() if _simple(v)}
        if extra:
            custom = api.pset.add_pset(f, product=element, name="Lumora_Propiedades")
            api.pset.edit_pset(f, pset=custom, properties=extra)
    return f
