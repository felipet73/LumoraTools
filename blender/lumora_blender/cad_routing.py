"""Apply automatic routing only to approved, linked CAD runs."""
from collections import defaultdict
import json
import math

from mathutils import Vector

from . import bim, cad_clearance, cad_mep, cad_live_geometry as geometry, cad_ports, cad_route, cad_stretch

RUNS = {"IfcPipeSegment", "IfcDuctSegment"}
ACTIVE = "_lumora_cad_routing"


def options(item):
    raw = item.get("routing")
    if raw is None:
        return None
    if (item["category"] not in RUNS or item["kind"] != "path" or not isinstance(raw, dict)
            or raw.get("mode") not in ("CHECK","45","90")):
        raise ValueError("routing")
    slope = raw.get("slope", 0)
    gap = raw.get("clearanceMm", 0)
    reverse = raw.get("reverse", False)
    if (type(slope) not in (int,float) or not 0 <= slope <= 20
            or type(gap) not in (int,float) or not 0 <= gap <= 1000
            or type(reverse) is not bool
            or (slope and (item["category"] != "IfcPipeSegment" or raw["mode"] == "CHECK"))):
        raise ValueError("routing")
    return dict(mode=raw["mode"], slope=slope, clearanceMm=gap, reverse=reverse)


def _anchors(points, knots, contacts, tolerance, clips):
    # Use the source waypoints plus real branch taps. Generated corners are
    # deliberately discarded so repeated fitting moves never accumulate elbows.
    anchors = {float(i): points[i] for i in knots}
    for key, ratio in clips.items():
        i = int(key)
        anchors[i] = tuple(p+(p-q)*ratio for p,q in zip(points[i],points[i-1]))
    fixed = set()
    for p, dest in contacts:
        location = cad_stretch._locate(points, p, tolerance)
        if location is None:
            if dest is not None:
                return None, None
            continue
        index = sum(location)
        q = dest if dest is not None else p
        if index in fixed and math.dist(anchors[index], q) > cad_route.EPS:
            return None, None
        anchors[index] = q
        fixed.add(index)
    keys = sorted(anchors)
    return [anchors[i] for i in keys], {j for j,i in enumerate(keys) if i in fixed}


def restore_topology(obj, data):
    # Blender's incremental redo can pair the mesh *after* the deferred update
    # with the object's metadata *before* it. Only trust a matching generated mesh.
    raw = obj.data.get("_lumora_cad_sweep")
    if raw and ("routing" in data or "knots" in data):
        generated = json.loads(raw)
        if (generated["signature"] != data.get("signature")
                and geometry.signature(obj.data) == generated["signature"]):
            data.update(generated)


def _apply(obj, data, scale, shape, knots, clips):
    verts, faces = shape
    mesh = obj.data
    inv = obj.matrix_world.inverted_safe()
    local = [inv @ (v / scale) for v in verts]
    mesh.clear_geometry()
    mesh.from_pydata(local, [], faces)
    mesh.update()
    generated = dict(count=len(verts), signature=geometry.signature(mesh), knots=knots, clips=clips)
    mesh["_lumora_cad_sweep"] = json.dumps(generated)
    mesh.update_tag()
    data.update(generated)


def _bends(path):
    axes = [(Vector(b)-Vector(a)).normalized() for a,b in zip(path,path[1:])]
    return [angle for p,q in zip(axes,axes[1:]) if (angle := round(math.degrees(p.angle(q,0))))]


class Routing:
    def __init__(self, scene, refs, scale):
        self.refs, self.scale = refs, scale
        self.world = cad_clearance.Scene(scene, scale)
        pairs = defaultdict(list)
        for obj, _ in refs.values():
            for key, point in cad_ports.world_ports(obj, obj.matrix_world, scale):
                pairs[key].append((obj,point))
        links = []
        for pair in pairs.values():
            if len(pair) == 2:
                (a, p), (b, q) = pair
                links.append((a, b, p, q))
        self._joints(links)

    def _joints(self, links):
        # Runs sharing an elbow symbol have two separate port pairs.
        self.joints = defaultdict(lambda: defaultdict(list))
        for a,b,p,q in links:
            self.joints[a][b].append(p)
            self.joints[b][a].append(q)
        for fitting, ports in list(self.joints.items()):
            if bim.metadata(fitting)[0] in cad_mep.FITTINGS:
                for a in ports:
                    for b in ports:
                        if a != b and bim.metadata(a)[0] in RUNS and bim.metadata(b)[0] in RUNS:
                            self.joints[a][b].extend(self.joints[a][fitting])

    def _hits(self, obj, shape, path, width, height, gap):
        for other in self.world.hits(shape, {obj}):
            taps = self.joints[obj].get(other)
            if not taps:
                yield other
            elif bim.metadata(other)[0] in RUNS:
                # Allow touching at a socket, but not a second crossing further along.
                probes = cad_clearance.outside_joints(path,width,height,gap,taps,other,self.scale)
                if any(test and other in self.world.hits(test,{obj}) for test in probes):
                    yield other

    def adjust(self, item, contacts, moving, tolerance):
        obj, data = self.refs[item["id"]]
        opt = data.get("routing")
        points = item["points"]
        if not opt or opt["mode"] == "CHECK":
            if not moving:
                return None
            # A previously routed run still uses shared rings in free mode.
            opt = None
        if obj.modifiers or geometry.protected(obj, data):
            return "stretchProtected"
        width, height = cad_clearance.profile(obj, self.scale)
        issue, clips = None, {}
        if opt:
            anchors, fixed = _anchors(points, data.get("knots",range(len(points))), contacts, tolerance, data.get("clips",{}))
            if not anchors:
                return "stretchConflict"
            if "levelFrom" in data:
                index = data.pop("levelFrom")
                z = anchors[min(fixed,default=index)][2]
                anchors = [p if i in fixed else (p[0],p[1],z) for i,p in enumerate(anchors)]
            gap = opt["clearanceMm"]*.001
            for partner, taps in self.joints[obj].items():
                for i,p in enumerate(taps):
                    for old,new in contacts:
                        if new and math.dist(p,old) < cad_route.EPS:
                            taps[i] = new

            def check(path):
                shape = cad_clearance.sweep(path, width, height, gap)
                if not shape:
                    return None
                return [self.world.boxes[o] for o in self._hits(obj, shape, path, width, height, gap)]

            path, knots, issue = cad_route.plan(anchors, fixed, opt, max(width,height or 0)/2, check)
            if path:
                beveled, indices, ratios = cad_route.bevel(path,knots,fixed,opt,max(width,height or 0)/2)
                if ratios and check(beveled) == []:
                    path, knots, clips = beveled, indices, ratios
            if not path and not moving:
                return issue
        if not opt or not path:
            proposal = cad_stretch.route(points, contacts, tolerance)
            if not proposal:
                return "stretchConflict"
            path, sections = proposal
            existing = set(data.get("knots",range(len(points))))
            knots = [0]+[i+1 for i,k in enumerate(sections)
                         if k+1 in existing and (i+1 == len(sections) or sections[i+1] != k)]
        if ((len(points) == 2 or data.get("knots")) and len(path) == len(points)
                and all(math.dist(p,q) < cad_route.EPS for p,q in zip(points,path))):
            return issue
        shape = cad_clearance.sweep(path, width, height)
        if not shape:
            return "routeConflict"
        _apply(obj, data, self.scale, shape, knots, clips)
        self.world.replace(obj, shape[0])
        item["points"] = geometry.run(obj, data, self.scale)["points"]
        return issue

    def audit(self, items, issues, links):
        self._joints((self.refs[a][0],self.refs[b][0],p,q) for a,b,p,q in links)
        # Recheck against final geometry, including other runs changed in this pass.
        for item in items:
            uid = item["id"]
            obj, data = self.refs[uid]
            opt = data.get("routing")
            if data.get("checkBody"):
                # Check the actual curved fitting body, excluding its mating faces.
                other = obj.evaluated_get(self.world.graph) if obj.modifiers else obj
                shape = ([(other.matrix_world @ v.co)*self.scale for v in other.data.vertices],
                         [p.vertices[:] for p in other.data.polygons])
                hits = self.world.hits(shape, {obj, *self.joints[obj]}) if shape[1] else []
                item["clashes"] = [o.name for o in hits]
                if hits:
                    issues.append((uid,"clash"))
                continue
            if not opt:
                continue
            points = item["points"]
            width, height = cad_clearance.profile(obj, self.scale)
            gap = opt["clearanceMm"]*.001
            shape = cad_clearance.sweep(points, width, height, gap)
            if not shape:
                issues.append((uid, "routeConflict"))
            if not gap or not shape or obj.modifiers or geometry.signature(obj.data) != data.get("signature"):
                other = obj.evaluated_get(self.world.graph) if obj.modifiers else obj
                shape = ([(other.matrix_world @ v.co)*self.scale for v in other.data.vertices],
                         [p.vertices[:] for p in other.data.polygons])
            hits = list(self._hits(obj, shape, points, width, height, gap))
            if hits:
                issues.append((uid,"clash"))
            item.update(clashes=[o.name for o in hits], bends=_bends(points),
                        length=round(cad_route.length(points),5))
