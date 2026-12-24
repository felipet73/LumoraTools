"""Recognise physical CAD contacts in metres. Preserve every connection point, not just a layer name."""
from collections import defaultdict
import math

from .cad_spatial import Index, edges

DOMAINS = {"IfcPipeSegment": "PIPE", "IfcPipeFitting": "PIPE", "IfcPump": "PIPE", "IfcValve": "PIPE",
           "IfcDuctSegment": "DUCT", "IfcDuctFitting": "DUCT"}
FITTINGS = {"IfcPipeFitting", "IfcDuctFitting", "IfcPump", "IfcValve"}


def _axis(item, point):
    return point[0], point[1], point[2] + item["offset"]


def _closest(point, a, b):
    delta = tuple(y-x for x, y in zip(a, b))
    norm = sum(v*v for v in delta)
    if not norm:
        return a
    t = sum((p-x)*v for p, x, v in zip(point, a, delta)) / norm
    return tuple(x+v*min(1., max(0., t)) for x, v in zip(a, delta))


def _system(item):
    if item.get("system"):
        return item["system"].strip().casefold()
    for key, value in item.get("attributes", {}).items():
        if key.upper() in {"SYSTEM", "SISTEMA", "MEP_SYSTEM", "MEP_SISTEMA"} and value:
            return str(value).strip().casefold()[:100]
    return ""


def resolve(items, tolerance, issues):
    nodes = {o["id"]: o for o in items if o["category"] in DOMAINS}
    systems = {key: _system(o) for key, o in nodes.items()}
    parent = {key: key for key in nodes}
    segments, fittings = [], []
    ends, contacts = defaultdict(list), defaultdict(list)
    connected = defaultdict(set)
    links = []

    def root(k):
        while k != parent[k]:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def connect(a, b, p, q):
        if a == b or nodes[a]["domain"] != nodes[b]["domain"]:
            return False
        ra, rb = root(a), root(b)
        if systems[ra] and systems[rb] and systems[ra] != systems[rb]:
            return False
        if any(other == b and math.dist(x, p) <= tolerance for other, x in contacts[a]):
            return True
        parent[rb] = ra
        systems[ra] = systems[ra] or systems[rb]
        contacts[a].append((b, p))
        contacts[b].append((a, q))
        connected[a].add(b)
        connected[b].add(a)
        links.append((a, b, p, q))
        return True

    for key, item in nodes.items():
        category = item["category"]
        item["source_system"] = systems[key]
        item["domain"] = DOMAINS[category]
        path = [_axis(item, p) for p in item["points"]]
        if category in FITTINGS or item["kind"] == "block":
            # Explicit ports are evaluated block coordinates in world space.
            # Otherwise the insertion point is the junction symbol on the plan.
            ports = [_axis(item, p) for p in item.get("ports", [])] or [path[0]]
            for point in ports:
                fittings.append((point, point, 0., (key, point)))
            ends[key] = ports
        else:
            for a, b in edges(path, item["kind"]):
                if math.dist(a, b) > .00001:
                    segments.append((a, b, 0., (key, a, b)))
            if item["kind"] != "contour" and math.dist(path[0], path[-1]) > .00001:
                ends[key] = [path[0], path[-1]]

    lines, sockets = Index(segments, 3), Index(fittings, 3)
    crowded = set()

    def neighbors(key, point, include_sockets):
        # Duplicated symbols at a common origin would otherwise create a
        # complete graph with millions of spurious ports on a large plan.
        matches = {}
        for index in ((sockets, lines) if include_sockets else (lines,)):
            for other, a, *rest in index.near(point, tolerance):
                if other == key or other in matches or nodes[key]["domain"] != nodes[other]["domain"]:
                    continue
                q = _closest(point, a, rest[0]) if rest else a
                # A small manufactured bend can have two ports closer than
                # the CAD snapping tolerance. Match its exact cut faces only.
                precision = any(nodes[k].get("manufactured") and nodes[k]["category"] in FITTINGS
                                for k in (key,other))
                if math.dist(point, q) <= (.0001 if precision else tolerance):
                    matches[other] = q
                    if len(matches) > 32:
                        crowded.add(key)
                        return ()
        return matches.items()

    # Only a fitting or an actual terminus can create a branch. Two lines
    # crossing internally in plan (or in space) are never sufficient evidence.
    for _, _, _, (key, point) in fittings:
        for other, q in neighbors(key, point, True):
            connect(key, other, point, q)

    def via_fitting(key, point):
        return any(nodes[other]["category"] in FITTINGS and math.dist(point, p) <= tolerance
                   for other, p in contacts[key])

    for key, points in ends.items():
        if nodes[key]["category"] in FITTINGS:
            continue
        for p in points:
            if via_fitting(key, p):
                continue
            for other, q in neighbors(key, p, False):
                if not via_fitting(other, q):
                    connect(key, other, p, q)

    networks = {}
    loose = 0
    for key, item in nodes.items():
        uid = root(key)
        if connected[key]:
            networks.setdefault(uid, f"{item['domain']}-{len(networks)+1:03}")
        free = sum(not any(math.dist(p, q) <= tolerance for _, q in contacts[key]) for p in ends[key])
        loose += free
        if key in crowded:
            issues.append((key, "crowded"))
        elif not connected[key]:
            issues.append((key, "isolated"))
        elif free and item.get("ports"):
            issues.append((key, "ports"))
        item["network"] = networks.get(uid, "")
        item["system"] = systems[uid]
        item["neighbors"] = sorted(connected[key])
        item["free"] = free
    return links, len(networks), loose
