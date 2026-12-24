"""Retarget existing run contacts before discovering the *new* MEP graph (metres)."""
from collections import defaultdict
import math

from . import cad_mep, cad_ports

FOLLOW = "_lumora_cad_follow"
EPS = .00001


def remember(data, item, ports, origin=(0., 0., 0.)):
    """Keep socket identity even when a rotated valve swaps its two ends."""
    sockets = item.get("ports") or item["points"][:1]
    ties = {}
    for uid, position in ports:
        i = min(range(len(sockets)), key=lambda j: math.dist(
            position, cad_mep._axis(item, sockets[j])))
        ties[uid] = [i, [v-o for v, o in zip(position, origin)]]
    data["ties"] = ties


def _locate(points, p, tolerance):
    # A fitting on a polyline vertex controls both rings sharing that joint.
    index = min(range(len(points)), key=lambda i: math.dist(points[i], p))
    if math.dist(points[index], p) <= tolerance:
        return index, 0.
    best = None
    for i, (a, b) in enumerate(zip(points, points[1:])):
        q = cad_mep._closest(p, a, b)
        distance = math.dist(p, q)
        length = math.dist(a, b)
        if length > EPS and distance <= tolerance and (not best or distance < best[0]):
            best = distance, i, math.dist(a, q)/length
    return best[1:] if best else None


def route(points, contacts, tolerance):
    """Yield a new axis and the original cross-section index of each span.

    Contacts are pairs of the previous point on the run and its new target.
    A stationary takeoff remains fixed when another fitting changes the slope.
    """
    joints, interior = {}, defaultdict(list)
    closed = math.dist(points[0], points[-1]) < EPS
    for p, target in contacts:
        location = _locate(points, p, tolerance)
        if location is None:
            if target is not None:
                return None
            continue
        i, t = location
        if t == 0.:
            if closed and i == len(points)-1:
                i = 0
            dest = points[i] if target is None else target
            if i in joints and math.dist(joints[i], dest) > EPS:
                return None  # Two incompatible requests at one end.
            joints[i] = dest
        else:
            interior[i].append((t, p if target is None else target))
    if closed and 0 in joints:
        joints[len(points)-1] = joints[0]
    result, sections = [joints.get(0, points[0])], []
    for i in range(len(points)-1):
        end = joints.get(i+1, points[i+1])
        stops = [q for _, q in sorted(interior[i], key=lambda v: v[0])] + [end]
        for j, q in enumerate(stops):
            start = result[-1]
            if math.dist(start, q) < EPS:
                return None
            if j+1 < len(stops) and math.dist(q, cad_mep._closest(q, start, stops[j+1])) < EPS:
                continue  # Sliding along a straight axis needs no extra rings.
            result.append(q)
            sections.append(i)
    return result, sections


def follow(items, refs, scale, tolerance, routing=None):
    """Use only last frame's paired port ids, never the nearest unrelated run."""
    from . import cad_live_geometry as geometry

    targets = {}
    for fitting in items:
        if fitting["category"] not in cad_mep.FITTINGS:
            continue
        obj, data = refs[fitting["id"]]
        if not obj.get(FOLLOW, True):
            continue
        sockets = fitting["ports"] or fitting["points"][:1]
        for key, (i, before) in data.get("ties", {}).items():
            if 0 <= i < len(sockets) and math.dist(before, sockets[i]) > EPS:
                targets[key] = (fitting, before, sockets[i])
    if not targets and not routing:
        return []

    issues = []
    for run in items:
        if run["category"] not in {"IfcPipeSegment", "IfcDuctSegment"} or run["kind"] == "block":
            continue
        obj, data = refs[run["id"]]
        contacts, drivers = [], set()
        for key, point in cad_ports.world_ports(obj, obj.matrix_world, scale):
            dest = None
            if key in targets:
                fitting, before, target = targets[key]
                same_system = not (fitting["system"] and run["system"] and
                                   fitting["system"].casefold() != run["system"].casefold())
                # If the user moved the run itself, respect its new location.
                if (cad_mep.DOMAINS[fitting["category"]] == cad_mep.DOMAINS[run["category"]]
                        and same_system and math.dist(point, before) <= tolerance + EPS
                        and math.dist(point, target) > EPS):
                    dest = target
                    drivers.add(fitting["id"])
            contacts.append((point, dest))
        if routing and ("routing" in data or "knots" in data):
            issue = routing.adjust(run, contacts, bool(drivers), tolerance)
            if issue and issue != "clash":
                issues.append((run["id"], issue))
            continue
        if not drivers:
            continue
        proposal = route(run["points"], contacts, tolerance)
        reason = "stretchConflict"
        if proposal:
            points, sections = proposal
            if geometry.reshape(obj, data, run["points"], points, sections, scale):
                # Read the actual new ring centres, including Blender float precision.
                run["points"] = geometry.run(obj, data, scale)["points"]
                continue
            reason = "stretchProtected"
        issues.extend((uid, reason) for uid in [run["id"], *sorted(drivers)])
    return list(dict.fromkeys(issues))
