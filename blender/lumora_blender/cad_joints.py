"""Coordinate CAD members at existing column nodes in drawing metres."""

from collections import defaultdict
from math import dist, floor
from . import cad_mep

EPS = .002
ZERO = (0., 0., 0.)
PARTS = {"IfcColumn", "IfcBeam", "IfcSlab", "IfcFooting"}


def add(p, d):
    return [round(a+b, 9) for a, b in zip(p, d)]


def delta(a, b):
    return tuple(round(x-y, 9) for x, y in zip(a, b))


def snapshot(item):
    kind = item["category"]
    if kind not in PARTS and kind not in cad_mep.DOMAINS:
        return None
    # Only remember the axes/levels needed for future joint matching.
    return dict(kind=kind, points=[list(p) for p in item["points"]],
                offset=item["offset"], height=item["height"], scope=item.get("xrefScope", ""))


def node(s, index, top=False):
    return add(s["points"][index], (0., 0., s["offset"] + (s["height"] if top else 0.)))


def index(p):
    return tuple(floor(x/.01) for x in p)


def center(s):
    pts = s["points"]
    if len(pts)==5 and pts[0]==pts[-1]:
        pts = pts[:-1]
    if len(pts) not in (1,4):
        return None
    if len(pts)==4:
        u, v = delta(pts[1],pts[0]), delta(pts[3],pts[0])
        if (abs(sum(x*y for x,y in zip(u,v)))>1e-6 or dist(add(pts[1],v),pts[2])>EPS
                or abs(u[2])+abs(v[2])>EPS):
            return None
    return add([(a+b)/2 for a,b in zip(pts[0],pts[len(pts)//2])], (0.,0.,s["offset"]+s["height"]))


def _rectangle(spec, links):
    # Each side may travel independently, but remains parallel to its old axis.
    pts = spec["points"]
    if len(pts) not in (4,5) or center(spec) is None:
        return None
    moves = [{},{}]
    z = links[0][3][2]
    for _, i, _, d in links:
        if abs(d[2]-z)>EPS:
            return None
        for axis in range(2):
            by_side = moves[axis]
            side = pts[i][axis]
            if abs(by_side.get(side,d[axis])-d[axis])>EPS:
                return None
            by_side[side] = d[axis]
    for axis, shifts in enumerate(moves):
        sides = sorted({p[axis] for p in pts})
        if len(sides)!=2 or sides[0]+shifts.get(sides[0],0)+.01>=sides[1]+shifts.get(sides[1],0):
            return None
    return [(moves[0].get(p[0],0.),moves[1].get(p[1],0.),z) for p in pts]


def coordinate(message, previous, items):
    """A derived move is proposed once. Keep the original DWG and the applied
    positions distinct so replaying a source or editing a different field cannot undo it."""
    source = {r["id"].upper(): r for r in message["items"]}
    incoming = {i["id"].upper(): snapshot(i) for i in items}
    old = {uid:b["joint"] for uid,b in previous.items() if b.get("joint")}
    targets = {}
    for uid, s in incoming.items():
        if not s:
            continue
        prior = old.get(uid, {})
        pts = prior.get("points", s["points"])
        if prior.get("input") != s["points"] or prior.get("kind") != s["kind"]:
            pts = s["points"]
        targets[uid] = dict(s, points=pts)

    nodes = defaultdict(list)
    blocked, edges, moved = set(), set(), set()
    for uid, s in old.items():
        if s["kind"] != "IfcColumn" or len(s["points"])!=1:
            continue
        new = targets.get(uid)
        for top in (True,False):
            p = node(s,0,top)
            shift = (delta(node(new,0,top),p) if new and new["kind"]==s["kind"]
                     and new["scope"]==s["scope"] and len(new["points"])==1 else None)
            nodes[s["scope"],index(p)].append((p,uid,shift))

    def matches(p, scope):
        x,y,z=index(p)
        for a in (x-1,x,x+1):
            for b in (y-1,y,y+1):
                for c in (z-1,z,z+1):
                    for q,uid,shift in nodes.get((scope,(a,b,c)),()):
                        if dist(p,q)<=EPS:
                            yield uid,shift

    # Resolve every previously connected service component together, including
    # blocks with explicit world-space ports. Never infer a tie at a crossing.
    networks = {}
    if message.get("connectMep",True):
        for uid,s in old.items():
            if uid in networks or s["kind"] not in cad_mep.DOMAINS:
                continue
            component,stack=set(),[uid]
            while stack:
                key=stack.pop()
                if key in component:
                    continue
                component.add(key)
                networks[key]=component
                stack.extend(p for p in previous[key]["peers"] if p in old and old[p]["kind"] in cad_mep.DOMAINS)

    def follow(uid, desired):
        s, new = old[uid], targets.get(uid)
        if (not new or s["kind"]!=new["kind"] or s["scope"]!=new["scope"]
                or len(desired)!=len(new["points"])):
            blocked.add(uid)
            return
        updated=[]
        for i,(p,d) in enumerate(zip(new["points"],desired)):
            if d is None:
                updated.append(p)
                continue
            top=s["kind"] in PARTS
            expected=add(node(s,i,top),d)
            actual=node(new,i,top)
            if dist(actual,expected)<=EPS:
                updated.append(p)
            elif dist(p,s["points"][i])<=EPS and new["offset"]==s["offset"]:
                updated.append(add(p,delta(expected,actual)))
            else:
                blocked.add(uid)
                return
        if updated!=new["points"]:
            new["points"]=updated
            moved.add(uid)
        if s["kind"]=="IfcBeam" and any(dist(p,q)<.01 or abs(p[2]-q[2])>EPS
                                      for p,q in zip(updated,updated[1:])):
            blocked.add(uid)

    visited=set()
    for uid,s in old.items():
        kind=s["kind"]
        if kind=="IfcColumn" or uid in visited:
            continue
        component=networks.get(uid,{uid})
        visited.update(component)
        anchors=[]
        for key in sorted(component):
            spec=old[key]
            if key in networks:
                anchors.extend((key,i,node(spec,i)) for i in {0,len(spec["points"])-1})
            elif kind=="IfcBeam" or kind=="IfcSlab":
                anchors.extend((key,i,node(spec,i,True)) for i in range(len(spec["points"])))
            elif kind=="IfcFooting" and (p:=center(spec)) is not None:
                anchors.append((key,0,p))
        links=[(key,i,col,d) for key,i,p in anchors for col,d in matches(p,old[key]["scope"])]
        if not links:
            continue
        if len(links)>512:
            blocked.update(component)
            blocked.update(col for _,_,col,_ in links)
            continue
        # Unchanged supports need no joint transaction unless a dependent
        # explicitly leaves its former node or was moved by a previous revision.
        if all(d==ZERO for _,_,_,d in links) and all(
                targets.get(k)=={a:b for a,b in old[k].items() if a!="input"} for k in component):
            continue
        for key,_,col,_ in links:
            edges.add((key,col))
        if (any(d is None for _,_,_,d in links) or not component.issubset(targets)
                or any(old[k]["kind"]!=targets[k]["kind"] or old[k]["scope"]!=targets[k]["scope"] for k in component)):
            blocked.update(component)
            continue
        if kind=="IfcBeam":
            desired=[None]*len(s["points"])
            for _,i,_,d in links:
                if desired[i] is not None and dist(desired[i],d)>EPS:
                    blocked.add(uid)
                desired[i]=d
            follow(uid,desired)
        elif kind=="IfcFooting":
            d=links[0][3]
            new=center(targets[uid])
            if new is None or any(dist(d,a[3])>EPS for a in links):
                blocked.add(uid)
            elif dist(new,add(center(s),d))>EPS:
                if dist(new,center(s))>EPS:
                    blocked.add(uid)
                else:
                    follow(uid,[d]*len(s["points"]))
        else:
            d=links[0][3]
            if any(dist(d,a[3])>EPS for a in links):
                sides = _rectangle(s, links) if kind=="IfcSlab" else None
                if sides:
                    follow(uid,sides)
                    continue
                blocked.update(component)
                continue
            if d==ZERO and uid in networks:
                for key,i,_,_ in links:
                    if dist(node(old[key],i),node(targets[key],0 if i==0 else -1))>EPS:
                        blocked.add(key)
            else:
                for key in component:
                    follow(key,[d]*len(old[key]["points"]))

    patch={}
    for key,new in targets.items():
        raw=source[key]
        if incoming[key]["points"]!=new["points"]:
            new["input"]=incoming[key]["points"]
            row=dict(raw,points=new["points"])
            if raw.get("ports"):
                shift=delta(new["points"][0],new["input"][0])
                row["ports"]=[add(p,shift) for p in raw["ports"]]
            patch[key]=row
    adjusted=dict(message,items=[patch.get(k,r) for k,r in source.items()]) if patch else message
    return adjusted,targets,edges,blocked,moved
