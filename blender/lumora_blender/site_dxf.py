"""ASCII DXF 3DFACE groups and nested planar INSERTs in drawing coordinates."""
from collections import defaultdict
import json
import math
from .site_geometry import MAX_BYTES, MAX_FACES, UNITS, Part, require, triple

_UNIT = {1: "inch", 2: "foot", 4: "millimeter", 5: "centimeter", 6: "meter",
         7: "kilometer", 21: "USSurveyFoot"}


def _records(raw):
    require(0 < len(raw) <= MAX_BYTES and b"\x00" not in raw)
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        lines = raw.decode("cp1252").splitlines()
    require(len(lines) % 2 == 0)
    kind, data = None, {}
    for i in range(0, len(lines), 2):
        code, text = int(lines[i]), lines[i+1].strip()
        if code == 0:
            if kind:
                yield kind, data
            kind, data = text.upper(), {}
        elif code == 9:
            data["var"] = text
        elif code == 70 and data.pop("var", "") == "$INSUNITS":
            data["units"] = int(text)
        else:
            data[code] = text
    require(kind == "EOF")


def _point(d, n):
    return triple([float(d[n]), float(d[n+10]), float(d.get(n+20, 0.))])


def read(raw, fallback=""):
    blocks, entities = {}, []
    section = block = ""
    unit = None
    for kind, d in _records(raw):
        if kind == "SECTION":
            section = d[2]
            if section == "HEADER":
                code = d.get("units", 0)
                require(not code or code in _UNIT, "SITE_UNITS")
                unit = _UNIT.get(code)
        elif kind == "ENDSEC":
            section = ""
        elif section == "ENTITIES":
            if d.get(67) != "1":
                entities.append((kind, d))
        elif section == "BLOCKS":
            if kind == "BLOCK":
                block = d[2].casefold()
                require(block and block not in blocks)
                blocks[block] = (_point(d, 10), [], int(d.get(70, 0)))
            elif kind == "ENDBLK":
                block = ""
            elif block:
                blocks[block][1].append((kind, d))
    require((unit or fallback) in UNITS, "SITE_UNITS")
    factor = UNITS[unit or fallback]
    groups, indices, paths = {}, defaultdict(dict), set()
    visits = ignored = count = 0

    def visit(items, point, path, inherited, reverse):
        nonlocal visits, ignored, count
        require(len(path) <= 16, "SITE_LIMIT")
        for kind, row in items:
            visits += 1
            require(visits <= MAX_FACES * 2, "SITE_LIMIT")
            layer = row.get(8, "0")
            if layer == "0":
                layer = inherited
            if kind == "INSERT":
                block_name = row[2].casefold()
                require(block_name in blocks, "SITE_BLOCK")
                base, children, flags = blocks[block_name]
                handle = row.get(5, "").upper()
                nested = (*path, handle)
                require(handle and nested not in paths, "SITE_ID")
                paths.add(nested)
                require(not flags & 12 and int(row.get(70, 1)) == int(row.get(71, 1)) == 1
                        and tuple(float(row.get(c, v)) for c, v in ((210, 0), (220, 0), (230, 1))) == (0, 0, 1),
                        "SITE_BLOCK")
                offset = _point(row, 10)
                scales = triple([float(row.get(c, 1)) for c in (41, 42, 43)])
                require(all(scales))
                angle = math.radians(float(row.get(50, 0)))
                s, c = math.sin(angle), math.cos(angle)

                def transform(p):
                    x, y, z = ((p[j]-base[j])*scales[j] for j in range(3))
                    return point((offset[0]+x*c-y*s, offset[1]+x*s+y*c, offset[2]+z))

                visit(children, transform, nested, layer, reverse != (math.prod(scales) < 0))
            elif kind == "3DFACE":
                # Lumora's DXF writer groups each exported mesh on one layer.
                key = json.dumps([*path, layer.casefold()], ensure_ascii=False)
                require(layer and len(key) <= 512)
                if key not in groups:
                    name = " / ".join((*path, layer))
                    groups[key] = Part("DXF/"+key, name, [], [])
                part, cache = groups[key], indices[key]
                face = []
                for col in (10, 11, 12, 13):
                    if col == 13 and col not in row:
                        break
                    xyz = triple([v*factor for v in point(_point(row, col))])
                    if xyz not in cache:
                        cache[xyz] = len(part.points)
                        part.points.append(xyz)
                    face.append(cache[xyz])
                if len(face) == 4 and face[-1] == face[-2]:
                    face.pop()
                require(len(face) == len(set(face)))
                for i in range(1, len(face)-1):
                    tri = (face[0], face[i], face[i+1])
                    part.faces.append(tri[::-1] if reverse else tri)
                    count += 1
                    require(count <= MAX_FACES, "SITE_LIMIT")
            else:
                # Never mistake an unsupported solid for a complete layer.
                require(kind not in ("3DSOLID", "BODY", "REGION", "MESH", "SURFACE")
                        and not (kind == "POLYLINE" and int(row.get(70, 0)) & 80), "SITE_SOLID")
                ignored += 1

    visit(entities, lambda p: p, (), "0", False)
    require(groups, "SITE_SOLID")
    return list(groups.values()), dict(unit=unit or fallback, epsg=0, drawing="", ignored=ignored,
                                      manualUnit=not unit)
