"""Paved roads. MTOP NEVI-12 (2013), 2A.204. Project data are separate from table values."""

import math
from bisect import bisect_right
from . import road_geometry as road
from .road_grade import check, centre, shifted

# Tables 2A.204-10, 11 and 12. D (m), crest and sag K (m/%), grades by terrain.
TABLE = {
    20: (20, 0.6, 3, (8, 9, 10, 12)),
    30: (35, 1.9, 6, (8, 9, 10, 12)),
    40: (50, 3.8, 9, (8, 9, 10, 10)),
    50: (65, 6.4, 13, (8, 8, 8, 8)),
    60: (85, 11, 18, (8, 8, 8, 8)),
    70: (105, 17, 23, (7, 7, 7, 7)),
    80: (130, 26, 30, (7, 7, 7, 7)),
    90: (160, 39, 38, (6, 6, 6, 6)),
}


def validate(g):
    v = g["nevi"]
    check(
        isinstance(v, dict)
        and type(v["speed"]) is int
        and v["speed"] in TABLE
        and type(v["terrain"]) is int
        and 0 <= v["terrain"] < 4,
        "Revisa la velocidad y la orografía NEVI-12.",
    )

    if "roll" in v:
        from . import road_roll

        road_roll.validate(v)

    if "sight" in v:
        from . import road_sight

        road_sight.validate(v["sight"])

    def within(value, low, high):
        return type(value) in (int, float) and low <= value <= high

    for key, low, high in [
        ("friction", 0.1, 1),
        ("rain", 0.01, 2000),
        ("basin", 0.0001, 1000),
        ("runoff", 0.001, 1),
        ("ditchGrade", 0.001, 50),
        ("roughness", 0.005, 0.25),
        ("bottom", 0, 20),
        ("water", 0.01, 10),
        ("bank", 0, 10),
        ("capture", 0, 100),
    ]:
        check(within(v[key], low, high), "Revisa el criterio vial · " + key)
    check(
        isinstance(v["outlets"], list)
        and len(v["outlets"]) <= 200
        and all(within(pk, -1e9, 1e9) for pk in v["outlets"]),
        "Revisa las progresivas de descarga.",
    )
    for s in g["soils"]:
        check(
            all(within(s[k], 0.01, 500) for k in ("cutHV", "fillHV", "reach", "layer", "depth", "fillLimit"))
            and within(s["deepDig"], 0.01, 1e6)
            and within(s["deepReuse"], 0, 100)
            and isinstance(s["deepName"], str)
            and 0 < len(s["deepName"].strip()) <= 60
            and s["deepName"].isprintable(),
            "Revisa el segundo estrato, profundidades y taludes de cada tramo.",
        )


def hydraulic(v):
    # Rational method for a small contributing basin, trapezoidal channel, SI Manning.
    d, z, b = v["water"], v["bank"], v["bottom"]
    area = d * (b + z * d)
    check(area > 0, "La cuneta no tiene sección hidráulica.")
    radius = area / (b + 2 * d * math.hypot(z, 1))
    rain = v["rain"]
    w = v.get("roll", {}).get("alignment", {}).get("project", {}).get("works", {})
    if "river" in w.get("network", {}):
        from .road_river import design_rain

        rain = design_rain(w, w["network"]["river"]["roadMinutes"], rain)
    return v["runoff"] * rain * v["basin"] / 360, area * radius ** (2 / 3) * math.sqrt(
        v["ditchGrade"] / 100
    ) / v["roughness"]


def vertical(pks, z, g, bends=()):
    v = g["nevi"]
    speed = v["speed"]
    stopping, crest, sag, grades = TABLE[speed]
    maximum = grades[v["terrain"]]
    slopes = [100 * (y - x) / (b - a) for x, y, a, b in zip(z, z[1:], pks, pks[1:])]
    peak = max(map(abs, slopes))
    # Worst descending direction over the region, equations 2A.204-01..03.
    friction = v["friction"] - peak / 100
    required = max(stopping, 0.278 * speed * 2.5 + speed**2 / (254 * friction)) if friction > 0 else None
    flow, capacity = hydraulic(v)
    result = dict(
        speed=speed,
        maxGrade=maximum,
        tableDistance=stopping,
        required=required,
        flow=flow,
        capacity=capacity,
        curves=[],
        issues=[],
        warnings=[],
        samples=[],
        reach=0,
        depth=0,
        fillHeight=0,
    )
    issues = result["issues"]
    if peak > maximum + 1e-7:
        issues.append("GRADE")
    if flow > capacity and "network" not in v.get("roll", {}).get("alignment", {}).get("project", {}).get(
        "works", {}
    ):
        issues.append("FLOW")
    if required is None or required > 1e5:
        issues.append("STOP")
        return result
    if required > pks[-1] - pks[0]:
        result["warnings"].append("EXTENT")
    # Additional long-curve sight envelopes. Conservative even when D > L.
    sight = v.get("sight", {})
    eye = 200 * (math.sqrt(sight.get("eye", 1.08)) + math.sqrt(sight.get("target", 0.60))) ** 2
    beam = math.tan(math.radians(1))
    previous = pks[0]
    for i, (a, b) in enumerate(zip(slopes, slopes[1:]), 1):
        change = b - a
        if abs(change) <= 1e-7:
            continue
        convex = change < 0
        kmin = crest if convex else sag
        k = max(kmin, required**2 / (eye if convex else 200 * (0.6 + required * beam)))
        length = abs(change) * k
        # NEVI-12 2A.204.3.4. Extend a coincident parabola towards
        # both spiral/circle tangent points without changing the PVI.
        for arc in bends:
            if pks[i] + length / 2 > arc["pc"] and pks[i] - length / 2 < arc["pt"]:
                lower = max(length / 2, pks[i] - arc["pc"], arc["pt"] - pks[i])
                upper = min(pks[i] - arc["ts"], arc["st"] - pks[i])
                if lower <= upper:
                    length = 2 * lower
                    k = length / abs(change)
        start, end = pks[i] - length / 2, pks[i] + length / 2
        visible = (
            math.sqrt(eye * k) if convex else 100 * k * beam + math.sqrt((100 * k * beam) ** 2 + 120 * k)
        )
        if start < previous - 1e-7 or end > pks[-1] + 1e-7:
            issues.append("OVERLAP")
        if i in g["locked"]:
            issues.append("LOCK")
        previous = end
        low = None
        if a < 0 < b:
            low = start - length * a / change
            if not any(abs(pk - low) <= v["capture"] and pks[0] <= pk <= pks[-1] for pk in v["outlets"]):
                issues.append("OUTLET")
        result["curves"].append(
            dict(
                index=i,
                start=start,
                end=end,
                length=length,
                k=k,
                kMin=kmin,
                convex=convex,
                visible=visible,
                low=low,
                g1=a,
                g2=b,
            )
        )
    return result


def at(curve, pvi, pk):
    """Parabolic elevation from the PVC. pvi is tangent intersection elevation."""
    u = pk - curve["start"]
    return (
        pvi
        + curve["g1"] * (u - curve["length"] / 2) / 100
        + (curve["g2"] - curve["g1"]) * u * u / (200 * curve["length"])
    )


def sections(src, z, r, v=None, horizontal=None):
    pks = [s["pk"] for s in src]
    stations = set(pks)
    if v and "roll" in v:
        from . import road_roll

        if horizontal is None or "truck" not in v["roll"]:
            stations.update(road_roll.plan(src, v, r))
        else:
            if "report" not in horizontal:
                report = dict(issues=[], warnings=[])
                horizontal.update(
                    knots=road_roll.plan(src, v, report, horizontal.get("layout")), report=report
                )
            report = horizontal["report"]
            stations.update(horizontal["knots"])
            for k in ("issues", "warnings"):
                r[k].extend(report[k])
            r["roll"] = dict(report["roll"], stations=[], widths=[], drain=[])
    for x in (
        v.get("roll", {}).get("alignment", {}).get("project", {}).get("works", {}).get("crossings", [])
        if v
        else []
    ):
        if pks[0] <= x["pk"] <= pks[-1]:
            stations.add(x["pk"])
    for c in r["curves"]:
        # Chord error <= 5 mm on each parabola, always include the PVI and extremum.
        n = max(8, math.ceil(math.sqrt(abs(c["g2"] - c["g1"]) * c["length"] / 4)))
        stations.update(c["start"] + c["length"] * j / n for j in range(n + 1))
        if c["g1"] * c["g2"] < 0:
            stations.add(c["start"] - c["length"] * c["g1"] / (c["g2"] - c["g1"]))
    knots = sorted(stations)
    check(len(knots) <= 2000, "Reduce la longitud de la región o el número de curvas.")
    moved = []
    for pk in knots:
        if min(abs(pk - x) for x in pks) < 1e-6 and pk not in pks:
            continue
        if moved and pk - moved[-1]["pk"] < 1e-7:
            continue
        i = max(0, min(len(src) - 2, bisect_right(pks, pk) - 1))
        a, b = src[i], src[i + 1]
        f = (pk - a["pk"]) / (b["pk"] - a["pk"])
        height = z[i] + (z[i + 1] - z[i]) * f
        for c in r["curves"]:
            if c["start"] <= pk <= c["end"]:
                height = at(c, z[c["index"]], pk)
                break
        if pk in pks:
            section = src[pks.index(pk)]
        else:
            section = dict(pk=pk, region=a["region"])
            for key in ("top", "datum"):
                check(
                    len(a[key]) == len(b[key]), "Subdivide la región donde cambie la topología transversal."
                )
                section[key] = [road.lerp(x, y, f) for x, y in zip(a[key], b[key])]
        moved.append(shifted(section, height - centre(section)))
        if r.get("roll", {}).get("applied"):
            road_roll.bend(moved[-1], a, b, f, r["roll"])
    return moved


def daylight(path, side, tin, soil):
    """First continuous intersection of a grading ray from Datum with the TIN."""
    edge = path[side]
    far = path[-1 if side == 0 else 0]
    x, y, z = edge[1:]
    dx, dy = x - far[1], y - far[2]
    length = math.hypot(dx, dy)
    check(length > 0)
    dx, dy = dx / length, dy / length
    reach = soil["reach"]
    trace = road._trace([[0, x, y, z], [reach, x + dx * reach, y + dy * reach, z]], tin)
    last = 0
    slope = None
    for (a, h), (b, j) in trace:
        if b <= last + 1e-7:
            continue
        if abs(a - last) > 2e-6:
            break
        if slope is None:
            slope = 1 / soil["cutHV"] if h >= z else -1 / soil["fillHV"]
        d0, d1 = h - z - a * slope, j - z - b * slope
        if abs(d0) < 1e-7 or d0 * d1 <= 0:
            t = a if abs(d0) < 1e-7 else a + (b - a) * d0 / (d0 - d1)
            return (x + dx * t, y + dy * t, z + slope * t), t
        last = b
    return None, 0


def integrate(triangle, tin, layer):
    area = cut = fill = deep = depth = height = 0
    points = []
    for ground in tin.query(road.bounds(triangle)):
        for tri, a in road._fan(road._clip(triangle, ground)):
            gap = [road._height(ground, p) - p[2] for p in tri]
            cut += road._positive(a, gap)
            fill += road._positive(a, [-d for d in gap])
            deep += road._positive(a, [d - layer for d in gap])
            depth = max(depth, *gap)
            height = max(height, *(-d for d in gap))
            area += a
            points.append((road.bounds(tri), tri))
    if not math.isclose(area, road.orient(*triangle) / 2, rel_tol=1e-6, abs_tol=1e-8) or road.overlaps(
        points
    ):
        return None
    return cut, fill, deep, depth, height


def analyse(src, tin, offsets, g, rows, z0, build=False, obstacles=None, horizontal=None):
    pks = [s["pk"] for s in src]
    z = [centre(s) + d for s, d in zip(src, offsets)]
    site = (horizontal or {}).get("site")
    bends = horizontal["layout"][1] if site else ()
    r = vertical(pks, z, g, bends)
    issues = r["issues"]
    if "OVERLAP" in issues or "STOP" in issues:
        return rows, r, []
    moved = sections(src, z, r, g["nevi"], horizontal)
    if "roll" in r:
        from . import road_roll

        road_roll.drainage(moved, r, g["nevi"], z0)
    points, cells = road.loft(moved)
    patches = []
    impact = None
    if site:
        from .road_project import Impact

        impact = Impact(g["nevi"], r, site, len(rows), z0)
        if impact.works and "hydro" in impact.works.spec and "watershed" not in site:
            from .road_hydrology import Watershed

            w = impact.works.spec
            if "network" in w or any(x["auto"] for x in w["crossings"]):
                site["watershed"] = Watershed(tin, w["hydro"]["grid"])
    facets = []
    outputs = [
        dict(
            row, cut=0.0, fill=0.0, deep=0.0, sideCut=0.0, sideFill=0.0, depth=0.0, fillHeight=0.0, reach=0.0
        )
        for row in rows
    ]
    cuts = set()
    v = g["nevi"]
    cross = {}
    crown = True
    for s in moved:
        c = centre(s)
        cross[s["pk"]] = 100
        r["samples"].append([s["pk"], c + z0])
        for k in [0, -1]:
            d, _, _, h = s["top"][k]
            if abs(d) < 1e-6 or not 1.5 - 1e-6 <= 100 * (c - h) / abs(d) <= 3 + 1e-6:
                crown = False
            fall = 100 * (c - h) / abs(d) if abs(d) > 1e-6 else 0
            cross[s["pk"]] = min(cross[s["pk"]], abs(fall) if "roll" in r else fall)
    for cell in cells:
        a, b = moved[cell.index : cell.index + 2]
        i = bisect_right(pks, a["pk"]) - 1
        soil = g["soils"][i]
        out = outputs[i]
        if not cell.triangles:
            issues.append("SECTION")
            return rows, r, []
        faces = [tuple(points[k + 1] for k in tri) for tri in cell.triangles]
        platform = len(faces)
        if "sight" in v:
            facets.extend((tuple(points[k] for k in tri), "TOP") for tri in cell.triangles)
        for side in (0, -1):
            u, dist = daylight(a["datum"], side, tin, soil)
            w, other = daylight(b["datum"], side, tin, soil)
            if u is None or w is None:
                issues.append("DAYLIGHT")
                return rows, r, []
            if impact:
                impact.side(i, side, a, b, u, w, soil)
            out["reach"] = max(out["reach"], dist, other)
            edge = a["datum"][side][1:]
            end = b["datum"][side][1:]
            for tri in ((edge, end, w), (edge, w, u)):
                if abs(road.orient(*tri)) < 1e-9:
                    continue
                faces.append(tri if road.orient(*tri) > 0 else tri[::-1])
        prior = out["cut"]
        for j, tri in enumerate(faces):
            values = integrate(tri, tin, soil["layer"])
            if values is None:
                issues.append("TIN")
                return rows, r, []
            patches.append((road.bounds(tri), tri))
            if impact:
                thickness = max(centre(s) - min(p[3] for p in s["datum"]) for s in (a, b))
                impact.surface(tri, i, a["pk"], j < platform, tin, thickness if j < platform else 0)
            cut, fill, deep, depth, height = values
            out["cut"] += cut
            out["fill"] += fill
            out["deep"] += deep
            out["depth"] = max(depth, out["depth"])
            out["fillHeight"] = max(height, out["fillHeight"])
            if j >= platform:
                if "sight" in v:
                    facets.append((tri, "SIDE"))
                out["sideCut"] += cut
                out["sideFill"] += fill
                if build:
                    a.setdefault("sides", []).append(tri)
        if (
            out["cut"] - prior > 1e-6
            and min(cross[a["pk"]], cross[b["pk"]]) < 2 - 1e-6
            and abs(centre(a) - centre(b)) * 100 / (b["pk"] - a["pk"]) < 0.5
        ):
            cuts.add(i)
    if impact:
        impact.finish(patches)
    if road.overlaps(patches):
        issues.append("SECTION")
    if not crown and "roll" not in r:
        r["warnings"].append("CROWN")
    if cuts:
        issues.append("DRAIN")
    for soil, out in zip(g["soils"], outputs):
        if out["depth"] > soil["depth"] + 1e-6:
            issues.append("DEPTH")
        if out["fillHeight"] > soil["fillLimit"] + 1e-6:
            issues.append("FILL")
        for key in ("depth", "reach", "fillHeight"):
            r[key] = max(r[key], out[key])
    if "sight" in v and "SECTION" not in issues:
        from . import road_sight

        sight = road_sight.analyse(moved, facets, tin, v["sight"], r["required"], obstacles)
        r["sight"] = sight
        if sight["blocked"]:
            issues.append("SIGHT_BLOCKED")
        if sight["missing"]:
            issues.append("SIGHT_GAP")
        if sight["partial"] == len(sight["rays"]):
            issues.append("SIGHT_SHORT")
        elif sight["partial"]:
            r["warnings"].append("SIGHT_END")
        if not sight["objects"]:
            r["warnings"].append("SIGHT_SCENE")
    r["issues"] = sorted(set(issues))
    return outputs, r, moved
