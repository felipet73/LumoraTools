"""Live, reversible rectangular cuts on straight Revit walls, in metres."""
from collections import defaultdict
import json

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector

from . import revit_preview as preview, revit_relations as rel
from .connector_sync import SourceIndex, SyncError
from .link import LinkError

DOC = "_lumora_revit_document"
ID = "_lumora_revit_id"
REV = "_lumora_revit_revision"
EPS = .0002
_pending = {}
_warnings = {}


def check(condition, message="Muro con perfil o cortes no rectangulares"):
    if not condition:
        raise ValueError(message)


def merged(values):
    result = []
    for v in sorted(values):
        if not result or v - result[-1] > EPS:
            result.append(v)
    return result


def gaps(triangles, z, low, high):
    # Slice the actual wall faces. Casing, handles and swings on the family
    # mesh would produce a much wider opening than the cut in the wall.
    intervals = []
    for tri in triangles:
        hits = [x + (b-x)*(z-y)/(c-y) for (x, y), (b, c) in zip(tri, tri[1:] + tri[:1])
                if (y <= z < c) or (c <= z < y)]
        if len(hits) == 2:
            intervals.append((min(hits), max(hits)))
    cursor, holes = low, []
    for x, y in sorted(intervals):
        if x - cursor > EPS:
            holes.append((cursor, x))
        cursor = max(cursor, y)
    check(cursor >= high-EPS and all(x > low+EPS and y < high-EPS for x, y in holes))
    return holes


def measure(obj, scale):
    data = rel.read(obj)
    r = rel.export(obj, obj.matrix_world, scale)
    check(r["kind"] == "wall" and r.get("end") and r.get("orientation") == "straight"
          and r.get("delta") and Vector(r["delta"]).length < EPS and not obj.library
          and not obj.data.library and not obj.hide_select and obj.mode == 'OBJECT',
          "Necesitas ambos muros rectos sin editar")
    mesh = preview.original(obj.data)
    start = Vector(r["start"])
    axis = (Vector(r["end"]) - start).normalized()
    check(abs(axis.z) < EPS)
    normal = Vector((-axis.y, axis.x, 0))
    offset = scale * Vector(data["origin"]) - start
    xyz = [offset + scale*v.co for v in mesh.vertices]
    coords = [(p.dot(axis), p.dot(normal), p.z) for p in xyz]
    xs, ys, zs = map(merged, zip(*coords))
    check(len(ys) == 2 and 2 <= len(zs) <= 256 and len(xs) >= 2 and len(coords) <= 25000)
    mesh.calc_loop_triangles()
    faces = [[], []]
    for face in mesh.loop_triangles:
        tri = [coords[i] for i in face.vertices]
        for k, side in enumerate(ys):
            if all(abs(y-side) <= EPS for _, y, _ in tri):
                faces[k].append([(x,z) for x, _, z in tri])
    holes = []
    for bottom, top in zip(zs, zs[1:]):
        span = None
        for side in faces:
            for ratio in (.25, .75):
                current = gaps(side, bottom + ratio*(top-bottom), xs[0], xs[-1])
                if span is None:
                    span = current
                check(len(span) == len(current) and all(abs(a-c) <= EPS and abs(b-d) <= EPS
                      for (a,b),(c,d) in zip(span, current)))
        for a,b in span:
            previous = next((h for h in holes if h[3] == bottom and abs(h[0]-a) < EPS and abs(h[1]-b) < EPS), None)
            if previous:
                previous[3] = top
            else:
                holes.append([a,b,bottom,top])
    check(len(holes) <= 128)
    return dict(obj=obj, axis=axis, normal=normal, start=start, offset=offset, scale=scale,
                bounds=(xs[0],xs[-1],zs[0],zs[-1]), sides=ys, holes=holes, links=r["links"],
                remove=set(), add=[], owners=[])


def geometry(wall):
    """Shared grid vertices keep jambs, lintels and sills watertight."""
    x0,x1,z0,z1 = wall["bounds"]
    holes = [h for i,h in enumerate(wall["holes"]) if i not in wall["remove"]] + wall["add"]
    for i,(a,b,c,d) in enumerate(holes):
        check(x0+EPS < a < b < x1-EPS and z0-EPS <= c < d < z1-EPS,
              "El vano excede los límites del muro")
        check(all(b+EPS < x or y+EPS < a or d+EPS < s or t+EPS < c for x,y,s,t in holes[:i]),
              "Hay vanos solapados")
    xs = merged([x0,x1] + [x for h in holes for x in h[:2]])
    zs = merged([z0,z1] + [z for h in holes for z in h[2:]])
    check(len(xs)*len(zs) <= 20000, "Demasiadas subdivisiones en este muro")
    filled = set()
    for i,(a,b) in enumerate(zip(xs, xs[1:])):
        for j,(c,d) in enumerate(zip(zs, zs[1:])):
            if not any(x < (a+b)/2 < y and s < (c+d)/2 < t for x,y,s,t in holes):
                filled.add((i,j))
    points, faces, ids = [], [], {}

    def vertex(i,j,k):
        key = i,j,k
        if key not in ids:
            ids[key] = len(points)
            p = wall["axis"]*xs[i] + wall["normal"]*wall["sides"][k] + Vector((0,0,zs[j]))
            points.append((p-wall["offset"])/wall["scale"])
        return ids[key]

    for i,j in sorted(filled):
        rings = [[vertex(i+u,j+v,k) for u,v in ((0,0),(1,0),(1,1),(0,1))] for k in (0,1)]
        front, back = rings
        faces.extend([front, back[::-1]])
        for n,(di,dj) in enumerate(((0,-1),(1,0),(0,1),(-1,0))):
            if (i+di,j+dj) not in filled:
                m = (n+1)%4
                faces.append((front[n],back[n],back[m],front[m]))
    return points, faces


def update(scene, objects):
    scale = scene.unit_settings.scale_length
    by_doc = defaultdict(list)
    for obj in objects:
        if is_opening(obj):
            by_doc[obj[DOC]].append(obj)
    for doc, dirty in by_doc.items():
        for obj in dirty:
            _warnings.pop(obj.as_pointer(), None)
        try:
            refresh(scene, scale, doc, dirty)
        except (LinkError, SyncError, ValueError, RuntimeError) as exc:
            for obj in dirty:
                _warnings[obj.as_pointer()] = str(exc)


def refresh(scene, scale, doc, dirty):
    walls, affected, moves, changes = {}, set(), [], []
    keys = {obj[ID] for obj in dirty}
    previous = {}
    for obj in scene.objects:
        if obj.get(DOC) != doc:
            continue
        if obj.type == "MESH" and obj.data.get(preview.CUTS):
            previous[obj[ID]] = obj
            if keys.intersection(json.loads(obj.data[preview.CUTS])["owners"]):
                affected.add(obj[ID])
        if not is_opening(obj):
            continue
        data = rel.read(obj)
        if not data.get("rehost") and (obj.location-Vector(data["origin"])).length * scale <= rel.TOL:
            continue
        source = data["base"]["hostId"]
        target = data.get("rehost", {}).get("id", source)
        moves.append((obj,source,target))
        if obj[ID] in keys:
            affected.update((source, target))
    # Include other pending changes on these same walls, even when an
    # opening has crossed to another wall since the previous update.
    if not affected:
        return
    index = SourceIndex(scene.objects, doc, ID, DOC)
    while True:
        before = len(affected)
        for _,a,b in moves:
            if a in affected or b in affected:
                affected.update((a,b))
        if len(affected) == before:
            break

    def wall(key):
        if key not in walls:
            obj = index.resolve(key)
            check(obj and obj.get(DOC) == doc and obj.get(rel.KEY), "Falta un muro vinculado")
            walls[key] = measure(obj, scale)
        return walls[key]

    for obj,a,b in moves:
        if a not in affected:
            continue
        r = rel.export(obj, obj.matrix_world, scale)
        check(index.resolve(obj[ID]) == obj and r["delta"] is not None, "Abertura duplicada o editada")
        source, target = wall(a), wall(b)
        check(obj[ID] in source["links"] and source["obj"].get(REV) == r.get("hostRevision"),
              "Revisiones incompatibles del muro y la abertura")
        if a != b:
            check(target["obj"].get(REV) == r["rehost"]["revision"], "Revisión del destino incompatible")
        initial = Vector(r["start"])
        old = initial - source["start"]
        new = initial + Vector(r["delta"]) - target["start"]
        u, v = old.dot(source["axis"]), new.dot(target["axis"])
        if a == b:
            check(abs((new-old).dot(source["normal"])) < EPS, "Mueve la abertura sobre el eje del muro")
        choices = [(i,h) for i,h in enumerate(source["holes"]) if h[0]-EPS <= u <= h[1]+EPS]
        check(choices, "No se identificó un vano rectangular")
        rank = lambda pair: abs(pair[1][2]-old.z)
        choices.sort(key=rank)
        check(len(choices)==1 or rank(choices[0])+EPS < rank(choices[1]), "Vano ambiguo")
        i,(x,y,z,t) = choices[0]
        check(i not in source["remove"], "Vano compartido por varias familias")
        source["remove"].add(i)
        left, right = x-u, y-u
        if a != b:
            turn = r["rehost"]["turn"]
            if (Matrix.Rotation(turn,3,'Z') @ source["axis"]).dot(target["axis"]) < 0:
                left, right = -right, -left
        target["add"].append([v+left,v+right,z+new.z-old.z,t+new.z-old.z])
        for w in ((source,target) if a != b else (source,)):
            w["owners"].append(obj[ID])
    for key in affected:
        if key in walls:
            w = walls[key]
            payload = dict(owners=w["owners"], remove=sorted(w["remove"]), add=w["add"])
            changes.append((w["obj"], geometry(w), preview.CUTS, payload))
        elif key in previous:
            changes.append((previous[key], None, preview.CUTS, None))
    preview.replace(changes)


def is_opening(obj):
    return (obj and obj.get(DOC) and obj.get(ID) and obj.get(rel.KEY)
            and obj.get("ifc_class") in ("IfcDoor", "IfcWindow"))


def warning(obj):
    return _warnings.get(obj.as_pointer())


@persistent
def changed(scene, graph):
    if graph.mode != "VIEWPORT":
        return
    for event in graph.updates:
        if event.is_updated_transform and isinstance(event.id, bpy.types.Object) and is_opening(event.id):
            _pending[scene.as_pointer(),event.id.name] = True
    if _pending and not bpy.app.timers.is_registered(tick):
        bpy.app.timers.register(tick, first_interval=.04)


def tick():
    from . import revit_review
    scene = bpy.context.scene
    if not scene or not _pending:
        return None
    if bpy.context.mode != 'OBJECT' or bpy.app.is_job_running("RENDER") or revit_review.active():
        return .15
    dirty = [scene.objects.get(name) for ptr,name in _pending if ptr == scene.as_pointer()]
    _pending.clear()
    update(scene, dirty)
    revit_review.redraw()
    return None


@persistent
def reset(*_):
    _pending.clear()
    _warnings.clear()


@persistent
def refresh_all(*_):
    scene = bpy.context.scene
    if scene and bpy.context.mode == 'OBJECT':
        update(scene, scene.objects)


def install(enable):
    h = bpy.app.handlers
    for handlers, func in ((h.depsgraph_update_post, changed), (h.load_pre, reset),
                           (h.undo_post, refresh_all), (h.redo_post, refresh_all), (h.save_pre, refresh_all)):
        if enable and func not in handlers:
            handlers.append(func)
        elif not enable and func in handlers:
            handlers.remove(func)
    if not enable:
        if bpy.app.timers.is_registered(tick):
            bpy.app.timers.unregister(tick)
        reset()
