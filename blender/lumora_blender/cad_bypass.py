"""Metric centreline alternatives bounded by real takeoffs and fixed end tangents."""
from itertools import product
import math

from mathutils import Vector

from . import cad_fabrication, cad_route


def stations(a, b, contacts):
    """Split only at actual sockets, never at a crossing in projection."""
    d=tuple(y-x for x,y in zip(a,b))
    n=sum(v*v for v in d)
    yield a
    if n:
        inside={}
        for p in contacts:
            t=sum((x-y)*v for x,y,v in zip(p,a,d))/n
            q=tuple(x+t*v for x,v in zip(a,d))
            if .0001<min(math.dist(a,q),math.dist(q,b)) and 0<t<1 and math.dist(p,q)<.0001:
                inside[round(t,8)]=q
        for key in sorted(inside):
            yield inside[key]
    yield b


def _corners(box):
    return product(*zip(*box))


def _bend(path, radius):
    # Work in a local frame. Drawing coordinates may be very large.
    base=path[0]
    pts=[Vector(tuple(y-x for x,y in zip(base,p))) for p in path]
    out=[pts[0]]
    for a,b,c in zip(pts,pts[1:],pts[2:]):
        curve,_,_=cad_fabrication.arc(a,b,c,radius)
        if (curve[0]-out[-1]).dot((b-a).normalized())<.01:
            raise ValueError("setback")
        out.extend(curve)
    if (pts[-1]-out[-1]).dot((pts[-1]-pts[-2]).normalized())<.01:
        raise ValueError("setback")
    return [base]+[tuple(x+v for x,v in zip(base,p)) for p in out[1:]]+[path[-1]]


def _offsets(a,b,boxes,space,radius,angle):
    dx,dy,dz=(y-x for x,y in zip(a,b))
    length=math.hypot(dx,dy)
    if length<.01:
        if length>1e-7 or abs(dz)<.01:
            return
        length=abs(dz)
        u=(0,0,math.copysign(1,dz))
        sides=[(1,0,0),(0,1,0)]
        dz=0.
    else:
        u=(dx/length,dy/length,0)
        sides=[(-u[1],u[0],0)]
        if abs(dz)<1e-7:
            sides.append((0,0,1))
    def project(axis):
        return [sum((v-x)*q for x,v,q in zip(a,p,axis)) for box in boxes for p in _corners(box)]
    along=project(u)
    pad=space+radius+.02
    stub=max(.1,radius+.05,space*1.5)
    for axis in sides:
        lateral=project(axis)
        for sign in (-1,1):
            distance=max(max(sign*v for v in lateral)+pad,2*radius+.05)
            inset=distance if angle==45 else 0.
            x=min(along)-pad-inset
            y=max(along)+pad+inset
            if x<stub or length-y<stub:
                continue
            def point(t,side,z):
                return tuple(s+t*d+side*sign*distance*h+(z if i==2 else 0)
                             for i,(s,d,h) in enumerate(zip(a,u,axis)))
            # Preserve the grade at both ports. Divide only the fall available
            # between the tangent points over the longer central route.
            z1,z2=dz*x/length,dz*y/length
            ramp=math.hypot(inset,distance)
            fall=(z2-z1)*ramp/(y-x-2*inset+2*ramp)
            yield [a,point(x,0,z1),point(x+inset,1,z1+fall),point(y-inset,1,z2-fall),point(y,0,z2),b]


def options(item, start, contacts, boxes, settings, gap, hits):
    pipe=item["category"]=="IfcPipeSegment"
    size=item["width"] if pipe else max(item["height"],item["width"])
    envelope=math.hypot(item["width"],0 if pipe else item["height"])/2
    custom=settings.get("mepRadiusMm",0)
    lr=next(((dn,r) for dn,(od,r) in cad_fabrication.LR.items()
             if pipe and abs(size*1000-od)<=.5),None)
    if custom:
        radius,series=custom/1000,"R"
    elif lr:
        radius,series=lr[1]/1000,f"LR DN {lr[0]}"
    else:
        radius,series=1.5*size,"1.5D"
    if radius<=size/2:
        return [],"Radio insuficiente para la sección"
    routing=item.get("routing") or {}
    minimum=max(settings.get("mepMinSlope",1),routing.get("slope",0))
    available=[]
    reason="Sin espacio entre tomas, codos y obstáculos"
    for k,(p,q) in enumerate(zip(start,start[1:])):
        anchors=list(stations(p,q,contacts))
        for a,b in zip(anchors,anchors[1:]):
            if not any(hits([a,b]) or []):
                continue
            drop=a[2]-b[2]
            graded=pipe and abs(drop)>1e-6 and math.dist(a[:2],b[:2])>.01
            if routing.get("slope") and (not graded or (drop<0)!=routing.get("reverse",False)):
                reason="Verifica la cota y el sentido de caída de las tomas"
                continue
            angle=45 if graded or routing.get("mode")=="45" else 90
            for path in _offsets(a,b,boxes,envelope+gap,radius,angle):
                try:
                    centre=_bend(path,radius)
                except ValueError:
                    continue
                grade=0.
                if graded:
                    direction=math.copysign(1,drop)
                    grade=min(direction*(x[2]-y[2])*100/max(math.dist(x[:2],y[:2]),1e-10)
                              for x,y in zip(centre,centre[1:]))
                    if grade<minimum-1e-5 or grade<=0:
                        reason="Caída insuficiente entre conexiones para la pendiente mínima"
                        continue
                # Keep the original unsplit straight at the tee, so it remains
                # one tap rather than two touching segment endpoints.
                result=start[:k+1]+centre[1:-1]+start[k+1:]
                if len(result)>2048 or hits(result)!=[]:
                    continue
                samples=(len(centre)-2)//4
                elbows=[[k+1+j*samples,k+(j+1)*samples] for j in range(4)]
                available.append((result,dict(elbows=elbows,extraM=round(cad_route.length(result)-cad_route.length(start),3),
                    bends=4,angle=angle,radiusMm=round(radius*1000,2),series=series,
                    grade=round(grade,3),taps=len(anchors)-2)))
    return sorted(available,key=lambda pair:pair[1]["extraM"])[:4],reason
