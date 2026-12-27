"""DWG review against the proposed solids and steel. Never cut a structural host."""
from collections import namedtuple, defaultdict
import json
import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import cad_clearance as clearance, cad_plan, cad_route, cad_rebar, bim
from .link import LinkError
from . import cad_bypass, cad_route_water

Body = namedtuple("Body", "name uid kind")
HOSTS = {"IfcWall", "IfcBeam", "IfcColumn", "IfcFooting", "IfcSlab", "IfcPile"}
RUNS = {"IfcPipeSegment", "IfcDuctSegment"}
TAG = "_lumora_cad_reservation"


def _insert(world, body, shape):
    vertices, faces = shape
    world.boxes[body] = clearance._bounds(vertices)
    world.trees[body] = BVHTree.FromPolygons(vertices, faces), vertices[0]


def _proposed(world, obj, item, origin, scale):
    # Include projections beyond the concrete, e.g. starters and end anchors.
    part, basis = cad_rebar._future(obj, item, origin, scale)
    _, bundles = cad_rebar._layout(part, basis, json.loads(obj[cad_rebar.bars.KEY]))
    for (role, diameter), paths in bundles.items():
        for i, path in enumerate(paths):
            shape = clearance.sweep(path, diameter*.001, None)
            if shape:
                _insert(world, Body(f"{role} {i+1}",item["id"].upper(),"steel"),shape)
            else:
                raise ValueError("Revisar el trazado de barras")


def _axis(item, origin):
    return [tuple(p[i]-origin[i]+(item["offset"] if i==2 else 0) for i in range(3)) for p in item["points"]]


def _segment(path, box, margin):
    # Clip the proposed reservation to the traversed host, not the full pipe.
    for a,b in zip(path,path[1:]):
        t,u=0.,1.
        for x,y,lo,hi in zip(a,b,*box):
            if abs(y-x)<1e-8:
                if not lo-margin<=x<=hi+margin:
                    u=-1
                    break
                continue
            p,q=sorted(((lo-margin-x)/(y-x),(hi+margin-x)/(y-x)))
            t,u=max(t,p),min(u,q)
        if u>t:
            return [tuple(x+(y-x)*r for x,y in zip(a,b)) for r in (t,u)]


def _kind(body):
    if isinstance(body,Body):
        return body.kind
    if body.get("_lumora_rebar_group") or bim.metadata(body)[0]=="IfcReinforcingBar":
        return "steel"
    return bim.metadata(body)[0]


def inspect(message, items, links, previous, current, scale, intact, views):
    mode=message.get("mepReview","OFF")
    gap=message.get("mepClearanceMm",25)
    if mode not in ("OFF","CHECK","AUTO") or type(gap) not in (float,int) or not 0<=gap<=1000:
        raise LinkError("CAD_INVALID")
    hydraulic=cad_route_water.inputs(message.get("mepHydraulics",{}))
    paths,tests={},{}
    picks=message.get("mepChoices",{})
    minimum=message.get("mepMinSlope",1)
    bend=message.get("mepRadiusMm",0)
    if (type(minimum) not in (float,int) or not 0<=minimum<=20 or type(bend) not in (float,int)
            or not 0<=bend<=5000 or not isinstance(picks,dict) or
            any(type(v) is not int or not 0<=v<4 for v in picks.values())):
        raise LinkError("CAD_INVALID")
    runs={o["id"].upper():o for o in items if o["category"] in RUNS and o["kind"]=="path"}
    if not runs or mode=="OFF" and not any(b.get("bypass") for b in previous.values()):
        return message,{},set(),{},[]
    origin=message["origin"]
    world=clearance.Scene(bpy.context.scene,scale)
    owners={obj:uid for uid,objects in current.items() for obj in objects}
    bodies={}
    incomplete=set()
    for item in items:
        uid=item["id"].upper()
        kind=item["category"]
        if kind not in HOSTS | RUNS:
            continue
        objects=current.get(uid,())
        obj=objects[0] if len(objects)==1 else None
        # A different network may stay at its old position on partial approval.
        # Keep its real geometry (including any approved detour) as well.
        if obj and kind in HOSTS and intact(uid,obj):
            world.boxes.pop(obj,None)
        location,verts,faces=cad_plan._geometry(item,origin,1.)
        body=Body(uid,uid,kind)
        bodies[uid]=body
        _insert(world,body,([Vector(location)+Vector(v) for v in verts],faces))
        if obj and kind in HOSTS and cad_rebar.bars.KEY in obj:
            try:
                _proposed(world,obj,item,origin,scale)
            except (ValueError,TypeError,KeyError,RuntimeError,IndexError,ArithmeticError):
                incomplete.add(uid)
    world._index()
    contacts=defaultdict(list)
    for a,b,p,q in links:
        contacts[a.upper()].append(tuple(x-y for x,y in zip(p,origin)))
        contacts[b.upper()].append(tuple(x-y for x,y in zip(q,origin)))
    edits,diagnostics,dependencies,reservations={}, {}, set(), []
    for uid,item in sorted(runs.items()):
        start=_axis(item,origin)
        width=item["width"]
        height=None if item["category"]=="IfcPipeSegment" else item["height"]
        margin=gap*.001
        radius=math.hypot(width,height or 0)/2
        prior=previous.get(uid,{})
        bypass=prior.get("bypass")
        path=start
        relative_axis=[[round(y-x,8) for x,y in zip(start[0],p)] for p in start]
        if bypass and (prior.get("bypassAxis")==relative_axis or ("bypassAxis" not in prior and
                len(start)==2 and math.dist(bypass[-1],relative_axis[-1])<.00001)):
            path=[tuple(x+y for x,y in zip(start[0],d)) for d in bypass]
            path[0],path[-1]=start
        proposed=path
        prior_parts=prior.get("fittings") if path!=start else None
        paths[uid]=(path,prior_parts)
        ignored={bodies[uid],*current.get(uid,())}
        neighbors={s.upper() for s in item.get("neighbors",())}
        # The takeoff itself is allowed, never ignore another intersection
        # with the same neighbour outside its socket.
        def hits(points):
            shape=clearance.sweep(points,width,height,margin)
            if not shape:
                return None
            found=[]
            for body in world.hits(shape,ignored):
                ref=body.uid if isinstance(body,Body) else owners.get(body)
                if ref in neighbors and _kind(body) not in HOSTS:
                    if ref in runs:
                        other=runs[ref]
                        reach=radius+math.hypot(other["width"],other["height"])/2+2*margin+.002
                        if not _remote_hit(points,world,body,width,height,margin,contacts[uid],reach):
                            continue
                    else:
                        continue
                found.append(body)
            return found

        info={}
        collision=hits(path) if mode!="OFF" else []
        if collision is None or incomplete:
            info=dict(status="review", hits=[], steel=False,
                      reason="No se pudo evaluar la sección o el armado proyectado")
        if collision:
            names=set()
            for body in collision:
                kind=_kind(body)
                ref=body.uid if isinstance(body,Body) else owners.get(body,owners.get(body.parent))
                if ref:
                    dependencies.add((uid,ref))
                names.add((ref or body.name) if kind!="steel" else "Ø "+(ref or body.name))
                if kind in HOSTS:
                    axis=_segment(path,world.boxes[body],margin+.005)
                    if axis:
                        reservations.append((uid,ref or body.name,axis,width,height,margin))
            info=dict(status="review",hits=sorted(names)[:12],steel=any(_kind(o)=="steel" for o in collision),
                      widthMm=round(1000*width+2*gap,1),heightMm=round(1000*(height or width)+2*gap,1))
            can_route=(mode=="AUTO" and len(start)==2 and not item.get("routing") and not incomplete
                       and sum(abs(a-b)>.00001 for a,b in zip(*start))==1
                       and all(min(math.dist(p,a) for a in start)<.0001 for p in contacts[uid]))
            advanced=("mepMinSlope" in message or "mepRadiusMm" in message or
                      abs(start[-1][2]-start[0][2])>.0001 or len(start)>2 or
                      any(min(math.dist(p,a) for a in start)>.0001 for p in contacts[uid]))
            if advanced and mode=="AUTO" and not incomplete and message.get("connectMep",True):
                choices,reason=cad_bypass.options(item,start,contacts[uid],
                    [world.boxes[o] for o in collision],message,margin,hits)
                if choices:
                    choice=picks.get(uid,0)
                    if choice>=len(choices):
                        raise LinkError("CAD_STALE")
                    for _,option in choices:
                        option["coefficient"]=hydraulic["k"+str(option["angle"])]
                    path,summary=choices[choice]
                    paths[uid]=(path,summary)
                    tests[uid]=(proposed,prior_parts,choices)
                    info.update(status="reroute",choice=choice,alternatives=[s for _,s in choices],**summary)
                else:
                    info["reason"]=reason
            elif can_route and not advanced:
                pad=max(.12,3*radius)
                def check(candidate):
                    # Four elbows, straight approaches on both sides, fixed end connectors.
                    if len(candidate)!=2 and (len(candidate)!=6 or
                            min(math.dist(a,b) for a,b in zip(candidate,candidate[1:]))<pad):
                        return None
                    obstacles=hits(candidate)
                    return None if obstacles is None else [world.boxes[o] for o in obstacles]
                settings=dict(mode="90",slope=0,reverse=False,clearanceMm=gap)
                result,_,problem=cad_route.plan(start,{0,1},settings,radius,check)
                if result and len(result)==6 and not problem and hits(result)==[]:
                    path=result
                    info.update(status="reroute",bends=len(path)-2,
                                extraM=round(cad_route.length(path)-cad_route.length(start),3))
            views[uid]=(proposed,path if info["status"]=="reroute" else [],
                        [(world.boxes[o],_kind(o)=="steel") for o in collision],contacts[uid])
            if info["status"]=="reroute":
                reservations=[r for r in reservations if r[0]!=uid]
        if bypass and path==start:
            info.update(status="review",reason="El desvío aprobado requiere revisar sus extremos")
            info["keep"]=True
        if path!=start:
            relative=[[round(y-x,8) for x,y in zip(start[0],p)] for p in path]
            edits[uid]=relative
            views.setdefault("_axes",{})[uid]=relative_axis
            shape=clearance.sweep(path,width,height)
            if not shape:
                raise LinkError("CAD_INVALID")
            _insert(world,bodies[uid],shape)
            world.changed.add(bodies[uid])
        if info:
            diagnostics[uid]=info

    cad_route_water.compare(items,links,current,origin,paths,tests,hydraulic,diagnostics)
    if not edits:
        return message,diagnostics,dependencies,edits,reservations
    revised=[]
    for raw in message["items"]:
        uid=raw["id"].upper()
        if uid in edits:
            points=[[a+d for a,d in zip(raw["points"][0],p)] for p in edits[uid]]
            points[0],points[-1]=raw["points"][0],raw["points"][-1]
            raw=dict(raw,points=points,routing=None) if raw.get("routing") else dict(raw,points=points)
        revised.append(raw)
    return dict(message,items=revised),diagnostics,dependencies,edits,reservations


def _remote_hit(points,world,body,width,height,gap,contacts,reach):
    spans=(list(cad_bypass.stations(a,b,contacts)) for a,b in zip(points,points[1:]))
    for a,b in (pair for span in spans for pair in zip(span,span[1:])):
        length=math.dist(a,b)
        if length<1e-7:
            return True
        lo=reach/length if any(math.dist(a,p)<1e-4 for p in contacts) else 0
        hi=1-reach/length if any(math.dist(b,p)<1e-4 for p in contacts) else 1
        if hi<=lo:
            continue
        piece=[tuple(x+(y-x)*t for x,y in zip(a,b)) for t in (lo,hi)]
        sweep=clearance.sweep(piece,width,height,gap)
        if sweep and body in world.hits(sweep,set()):
            return True
    return False


def mark(scene,drawing,revision,scale,reservations):
    old=[o for o in scene.objects if o.get(TAG)==drawing and o.type=="MESH"
         and not o.library and len(o.users_scene)==1 and not o.data.polygons]
    created=[]
    try:
        for uid,host,axis,width,height,gap in reservations:
            shape=clearance.sweep(axis,width,height,gap)
            if not shape:
                continue
            verts,faces=shape
            name=f"Paso propuesto · {uid} · {host}"
            mesh=bpy.data.meshes.new(name)
            obj=bpy.data.objects.new(name,mesh)
            created.append(obj)
            edges=set()
            for face in faces:
                for a,b in zip(face,face[1:]+face[:1]):
                    edges.add(tuple(sorted((a,b))))
            mesh.from_pydata([v/scale for v in verts],list(edges),[])
            mesh.update()
            obj[TAG]=drawing
            obj["Revisión"]=revision
            obj["Anfitrión"]=host
            obj["Tramo"]=uid
            obj["Ancho_mm"]=round(1000*(width+2*gap),1)
            obj["Alto_mm"]=round(1000*((height or width)+2*gap),1)
            obj.display_type="WIRE"
            obj.show_in_front=True
            obj.hide_render=True
            obj.color=(1,.35,.05,1)
            scene.collection.objects.link(obj)
    except Exception:
        _remove(created)
        raise
    _remove(old)
    if bpy.ops.ed.undo_push.poll():
        bpy.ops.ed.undo_push(message="Lumora · Propuestas de paso")
    return dict(count=len(created))


def _remove(objects):
    for obj in objects:
        mesh=obj.data
        bpy.data.objects.remove(obj,do_unlink=True)
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
