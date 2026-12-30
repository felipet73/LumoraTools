"""Read-only comparison in Blender coordinates. Selection never applies model changes."""

from collections import Counter, defaultdict
from itertools import product
import json
import math

import bpy
from mathutils.bvhtree import BVHTree

from . import coordination, coordination_check, member_sync, site_review
from .member_exchange import KEY, packet
from .site_geometry import require


def _sources(ctx):
    surfaces, axes, models, objects = {}, {}, {}, defaultdict(list)
    for obj in ctx.view_layer.objects:
        if KEY in obj and member_sync.STAMP in obj and obj.visible_get():
            meta = json.loads(obj[member_sync.STAMP])
            source = json.loads(obj[KEY])
            host = source["source"]
            if host not in ("ETABS", "Tekla"):
                continue
            key = member_sync.digest([host, source["model"], meta["scope"]])
            models.setdefault(key, dict(key=key, host=host, name=source["model"], count=0))
            models[key]["count"] += 1
            objects[key].append(obj)
        elif obj.get(site_review.PART, "").startswith(("TIN/", "AXIS/")) and obj.visible_get():
            key = member_sync.digest([obj[site_review.SOURCE], obj[site_review.PART], obj.name])
            collection = surfaces if obj[site_review.PART].startswith("TIN/") else axes
            collection[key] = dict(
                key=key,
                name=obj.name,
                source=obj["Lumora.Origen"],
                part=obj[site_review.PART],
                revision=obj.data["Lumora.Revision"],
                hash=obj.data["Lumora.Huella"],
            )
            objects[key].append(obj)
    return surfaces, axes, models, objects


def station_lookup(points, stations):
    """Plan projection onto the imported polyline. Positive to the right of increasing PK."""
    require(len(points) == len(stations) and len(points) > 1, "SITE_AUDIT_AXIS")
    edges = list(zip(points, points[1:]))
    require(all(math.dist(a, b) > 1e-7 for a, b in edges), "SITE_AUDIT_AXIS")
    # A vertical ribbon indexes line segments without connecting non-adjacent
    # stations. Recompute distances in double precision at crossings and corners.
    vertices = [(x, y, z) for x, y in points for z in (-1, 1)]
    faces = [(i, i + 1, i + 3, i + 2) for i in range(0, len(vertices) - 2, 2)]
    tree = BVHTree.FromPolygons(vertices, faces)

    def locate(point):
        query = (point[0], point[1], 0)
        nearest = tree.find_nearest(query)[3]
        if nearest is None:
            return None, None
        eps = max(0.0001, max(abs(x) for x in query) * 4e-7)
        candidates = []
        for _, _, i, _ in tree.find_nearest_range(query, nearest + eps):
            a, b = edges[i]
            x, y = point[0] - a[0], point[1] - a[1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            raw = (x * dx + y * dy) / (dx * dx + dy * dy)
            u = min(1, max(0, raw))
            pk = stations[i] + u * (stations[i + 1] - stations[i])
            d = math.hypot(x - u * dx, y - u * dy)
            beyond = (i == 0 and raw < 0 or i == len(edges) - 1 and raw > 1) and abs(raw - u) * math.hypot(
                dx, dy
            ) > eps
            candidates.append((d, pk, math.copysign(d, x * dy - y * dx), beyond))
        if not candidates:
            return None, None
        distance, pk, offset, beyond = min(candidates)
        if beyond or any(d - distance < 0.0001 and abs(k - pk) > 0.001 for d, k, _, _ in candidates):
            return None, None
        return pk, offset

    return locate


def _controls(axis, height, frame, options, alerts, locate):
    points = []
    for label, other in (("start", "end"), ("end", "start")):
        p, q = axis[label], axis[other]
        if math.dist(p[:2], q[:2]) < 1 and p[2] > q[2]:
            continue  # Check the foot of a column, not its top.
        xyz = [v / 1000 for v in p]
        ground, state = height(*xyz[:2])
        deviation = None if ground is None else (xyz[2] - ground) * 1000 - options["target"]
        if state:
            alerts.add("outside" if ground is None and state == "Sin cobertura" else "terrain")
        elif abs(deviation) > options["vertical"]:
            alerts.add("elevation")
        native = [v + o for v, o in zip(coordination.rotate(xyz, frame, True), frame["origin"])]
        station, offset = locate(xyz) if locate else (None, None)
        if locate and station is None:
            alerts.add("station")
        points.append(
            dict(
                end=label,
                station=station,
                offset=offset,
                xyz=native,
                ground=None if ground is None else ground + frame["origin"][2],
                deviation=deviation,
            )
        )
    return points


def _member(obj, scale, height, frame, options, locate):
    origin = packet(json.loads(obj[KEY]))
    (base,) = origin["members"]
    meta = json.loads(obj[member_sync.STAMP])
    alerts = set()
    info = dict(name=obj.name, id=base["id"], group=base.get("sourceGroup"), points=[])
    axis = None
    if not meta.get("frame"):
        alerts.add("unregistered")
    else:
        try:
            system = coordination.check_frame(meta["frame"])
            require(meta["offset"] == [v * 1000 for v in system["origin"]])
            local = member_sync.local_row(obj, base, meta, scale)
            packet(dict(origin, members=[local]))
            if not member_sync.same(local, base):
                alerts.add("local")
            axis = coordination.project_row(local, meta)
        except (ValueError, KeyError, IndexError, ArithmeticError, TypeError):
            alerts.add("unsupported")
    current = axis or base
    info.update(profile=current["profile"], material=current["material"], section=current["section"])
    if axis:
        info["points"] = _controls(axis, height, frame, options, alerts, locate)
    return info, axis, alerts


def _matches(left, right, radius):
    # Endpoints may be reversed. A midpoint index avoids a full product in sparse models.
    def cell(axis):
        return tuple(math.floor((x + y) / (2 * radius)) for x, y in zip(axis["start"], axis["end"]))

    index = defaultdict(list)
    for j, (_, axis, _) in enumerate(right):
        if axis:
            index[cell(axis)].append(j)
    counts = Counter()
    pairs = {}
    for i, (_, a, _) in enumerate(left):
        if not a:
            continue
        near = [range(x - 1, x + 2) for x in cell(a)]
        for key in product(*near):
            for j in index.get(key, ()):
                b = right[j][1]
                same = max(math.dist(a[k], b[k]) for k in ("start", "end"))
                reverse = max(math.dist(a["start"], b["end"]), math.dist(a["end"], b["start"]))
                if min(same, reverse) <= radius:
                    counts["e", i] += 1
                    counts["t", j] += 1
                    pairs[i] = j, min(same, reverse), reverse < same
    return counts, pairs


def compare(left, right, options):
    for members in (left, right):
        ids = Counter(m["id"].casefold() for m, _, _ in members)
        for m, _, alerts in members:
            if ids[m["id"].casefold()] > 1:
                alerts.add("duplicate")
    counts, pairs = _matches(left, right, options["radius"])
    used = set()
    rows = []

    def single(side, index, member):
        info, axis, alerts = member
        if axis:
            alerts.add("ambiguous" if counts[side, index] else "missing")
        rows.append(
            dict(
                e=info if side == "e" else None,
                t=info if side == "t" else None,
                alerts=sorted(alerts),
                distance=None,
            )
        )

    for i, (e, a, flags) in enumerate(left):
        if counts["e", i] != 1 or counts["t", pairs[i][0]] != 1:
            single("e", i, left[i])
            continue
        j, distance, reversed_axis = pairs[i]
        t, b, other = right[j]
        if "duplicate" in flags or "duplicate" in other:
            single("e", i, left[i])
            continue
        used.add(j)
        alerts = flags | other
        if distance > options["tolerance"]:
            alerts.add("offset")
        if reversed_axis:
            alerts.add("reversed")
        if not e["material"] or not t["material"] or e["material"] != t["material"]:
            alerts.add("material")
        if e["profile"] != t["profile"]:
            alerts.add("profile")
        if not a["section"] or not b["section"]:
            alerts.add("unknown")
        else:
            if math.dist(a["section"], b["section"]) > 0.001:
                alerts.add("section")
            if math.dist(a["normal"], b["normal"]) > 1e-5:
                alerts.add("orientation")
        rows.append(dict(e=e, t=t, distance=distance, alerts=sorted(alerts)))
    for j, member in enumerate(right):
        if j not in used:
            single("t", j, member)
    return rows


def _select(ctx, rows):
    names = {m["name"] for row in rows for m in (row["e"], row["t"]) if m}
    items = [obj for obj in ctx.selectable_objects if obj.name in names]
    require(len(items) == len(names) and items, "SITE_SELECTION")
    for obj in ctx.selected_objects:
        obj.select_set(False)
    for obj in items:
        obj.select_set(True)
    ctx.view_layer.objects.active = items[0]
    framed = False
    if ctx.screen and not bpy.app.background:
        for area in ctx.screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            if region:
                with ctx.temp_override(area=area, region=region):
                    if bpy.ops.view3d.view_selected.poll():
                        framed = "FINISHED" in bpy.ops.view3d.view_selected(use_all_regions=False)
                        break
    return dict(selected=len(items), framed=framed)


def review(ctx, msg):
    ctx.view_layer.update()
    surfaces, axes, models, objects = _sources(ctx)
    if msg["action"] == "auditSources":
        return dict(
            surfaces=list(surfaces.values()), axes=list(axes.values()), models=list(models.values())
        )
    ids = [msg.get(k) for k in ("surface", "etabs", "tekla")]
    require(
        ids[0] in surfaces
        and models.get(ids[1], {}).get("host") == "ETABS"
        and models.get(ids[2], {}).get("host") == "Tekla",
        "SITE_STALE",
    )
    require(all(len(objects[k]) <= 1000 for k in ids[1:]), "SITE_AUDIT_LIMIT")
    opts = {k: msg.get(k) for k in ("radius", "tolerance", "vertical", "target")}
    require(
        all(type(n) in (int, float) and math.isfinite(n) for n in opts.values())
        and 0 < opts["tolerance"] <= opts["radius"] <= 5000
        and 0 < opts["vertical"] <= 10000
        and abs(opts["target"]) <= 1000000,
        "SITE_AUDIT_OPTIONS",
    )
    tin = objects[ids[0]][0]
    try:
        height, frame = coordination_check.checked_terrain(ctx.scene, tin)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ValueError("SITE_AUDIT_TIN") from exc
    scale = ctx.scene.unit_settings.scale_length * 1000
    route = msg.get("alignment")
    locate = None
    if route:
        require(route in axes, "SITE_STALE")
        obj = objects[route][0]
        try:
            coordination_check.checked_frame(ctx.scene, obj)
            stations = json.loads(obj.data["Lumora.Civil"])["stations"]
            points = [
                tuple(v * scale / 1000 for v in (obj.matrix_world @ p.co)[:2]) for p in obj.data.vertices
            ]
            locate = station_lookup(points, stations)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError("SITE_AUDIT_AXIS") from exc
    left, right = (
        [_member(obj, scale, height, frame, opts, locate) for obj in objects[k]] for k in ids[1:]
    )
    rows = compare(left, right, opts)
    datum = ""
    if frame["document"].startswith(coordination.SITE_PREFIX):
        datum = json.loads(ctx.scene[frame["document"]])["datum"]
    result = dict(
        surface=surfaces[ids[0]],
        alignment=axes.get(route),
        datum=datum,
        epsg=frame["epsg"],
        etabs=models[ids[1]],
        tekla=models[ids[2]],
        options=opts,
        rows=rows,
    )
    token = member_sync.digest([result, [axis for _, axis, _ in left + right]])
    if msg["action"] == "auditSelect":
        require(msg.get("token") == token, "SITE_STALE")
        indices = msg.get("indices")
        require(
            isinstance(indices, list)
            and 0 < len(indices) <= len(rows)
            and all(type(i) is int and 0 <= i < len(rows) for i in indices),
            "SITE_SELECTION",
        )
        return _select(ctx, [rows[i] for i in indices])
    return dict(result, token=token)
