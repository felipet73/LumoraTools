"""Read only the bounded numeric payload produced by LUMORASOLIDOS, never an external path."""
import json
import re
from uuid import UUID

from .site_geometry import MAX_BYTES, MAX_FACES, Part, require, triple


def _guid(value):
    require(isinstance(value, str) and len(value) == 36 and UUID(value).int, "SITE_ID")
    return str(UUID(value))


def read(raw):
    require(0 < len(raw) <= MAX_BYTES, "SITE_LIMIT")
    data = json.loads(raw.decode("utf-8-sig"))
    require(isinstance(data, dict) and data.get("format") == "lumora-cad3d/1")
    drawing = _guid(data["drawing"])
    rows, missing = data["solids"], data["missing"]
    require(isinstance(rows, list) and 0 < len(rows) <= 2000, "SITE_LIMIT")
    require(isinstance(missing, list) and all(isinstance(s,str) and len(s)<=1024 for s in missing))
    parts, paths, refs = [], set(), {}
    total = 0
    for row in rows:
        path, layer, origins = row["path"], row["layer"], row["references"]
        require(isinstance(path, str) and re.fullmatch(r"[0-9A-F]{1,16}(/[0-9A-F]{1,16}){0,24}", path.upper())
                and path.upper() not in paths, "SITE_ID")
        path = path.upper()
        paths.add(path)
        require(isinstance(origins, list) and len(origins) <= path.count("/"))
        require(isinstance(layer, str) and 0 < len(layer) <= 255 and "\0" not in layer)
        key = "SOLID/" + path
        refs[key] = [_guid(g) for g in origins]
        vertices, indices = row["points"], row["faces"]
        require(isinstance(vertices, list) and isinstance(indices, list) and indices)
        total += len(indices)
        require(total <= MAX_FACES and len(vertices) <= 750000, "SITE_LIMIT")
        # Faceting may repeat coordinates at face boundaries.
        points, weld, faces = [], {}, []
        for tri in indices:
            require(isinstance(tri, list) and len(tri)==3)
            ids = []
            for i in tri:
                require(type(i) is int and 0 <= i < len(vertices))
                point = triple(vertices[i])
                if point not in weld:
                    weld[point] = len(points)
                    points.append(point)
                ids.append(weld[point])
            require(len(set(ids)) == 3)
            faces.append(tuple(ids))
        parts.append(Part(key, path+" · "+layer, points, faces))
    return parts, dict(unit="meter", epsg=0, drawing=drawing, ignored=len(missing),
                       missing=missing[:20], references=refs)
