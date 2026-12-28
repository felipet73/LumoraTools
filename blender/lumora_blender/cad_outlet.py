"""Steady free discharge of water. Keep paired with CadOutlet.cs."""
from math import dist, log10, pi

# Reference NPS schedule 40 (nominal DN, bore, outside mm).
SIZES = ((10,10.74,17.14), (15,15.80,21.34), (20,20.93,26.67), (25,26.64,33.40),
         (32,35.05,42.16), (40,40.89,48.26), (50,52.50,60.33), (65,62.71,73.03),
         (80,77.93,88.90), (100,102.26,114.30), (125,128.19,141.30), (150,154.05,168.28),
         (200,202.72,219.08), (250,254.51,273.05), (300,303.23,323.85))
LIMITS = dict(maxBar=(.00001,1000), maxSpeed=(.1,20), roughnessMm=(0,3),
              clearanceMm=(0,2000), elbowK=(0,20), flowLps=(0,10000), gapMm=(10,5000))


def valid(c):
    def number(x, lo, hi):
        return type(x) in (float, int) and lo <= x <= hi
    return (isinstance(c,dict) and isinstance(c.get("target"),list) and len(c["target"])==3
            and all(number(x,-100000,100000) for x in c["target"])
            and type(c.get("approved")) is bool
            and all(number(c.get(k),*v) for k,v in LIMITS.items()))


def routes(start, target):
    x,y,z = start
    a,b,h = target
    if dist((x,y),(a,b)) < .001:
        return
    paths = [[(x,y),(a,y),(a,b)], [(x,y),(x,b),(a,b)]]
    for shift in (.6,1.5,3):
        for u in (min(x,a)-shift,max(x,a)+shift):
            if y!=b:
                paths.append([(x,y),(u,y),(u,b),(a,b)])
        for v in (min(y,b)-shift,max(y,b)+shift):
            if x!=a:
                paths.append([(x,y),(x,v),(a,v),(a,b)])
    choices = []
    for rise in (.45,.95,1.95,3.45):
        for path in paths:
            top = [[u,v,max(z,h)+rise] for i,(u,v) in enumerate(path) if not i or (u,v)!=path[i-1]]
            pts = [start,*top,target]
            lengths = [dist(p,q) for p,q in zip(pts,pts[1:])]
            choices.append((sum(lengths),lengths,pts))
    yield from sorted(choices,key=lambda x: (round(x[0],6),len(x[2])))


def box(p,q,r):
    return ([min(a,b)-r for a,b in zip(p,q)], [max(a,b)+r for a,b in zip(p,q)])


def overlaps(a,b):
    return all(a[0][i]<=b[1][i] and b[0][i]<=a[1][i] for i in range(3))


def losses(c,dn,bore,port,flow,length,bends,neck_mm=None):
    def run(mm, metres):
        d = mm*.001
        v = .004*flow/(pi*d*d)
        re = v*d/1.004e-6
        turbulent = .25/log10(c["roughnessMm"]/(3.7*mm)+5.74/max(re,2300)**.9)**2
        f = 64/re if re<2300 else max(64/re,turbulent)
        return v, f*metres/d*v*v
    adapter = dn!=port
    speed, loss = run(bore,length-(.2 if adapter else 0))
    neck, extra = run(neck_mm or port,.2) if adapter else (speed,0)
    # Count the full centreline, elbow losses, expansion and exit head.
    # No siphon credit. Charge full losses even at the summit during filling.
    scale = 998.2/200000
    friction = scale*(loss+extra)
    minor = scale*((1+c["elbowK"]*bends)*speed**2+(neck-speed)**2)
    return speed,friction,minor


def pressure(c, size, port, flow, length, bends, crest):
    dn, bore, outer = size
    speed,friction,minor = losses(c,dn,bore,port,flow,length,bends)
    scale = 998.2/200000
    lift = 2*scale*9.80665*max(0,c["target"][2]-crest[0])
    return dict(dn=dn,boreMm=bore,outerMm=outer,flowLps=flow,speed=speed,length=length,
                elbows=bends,frictionBar=friction,minorBar=minor,staticBar=lift,
                backBar=lift+friction+minor,requiredBar=2*scale*9.80665*(crest[1]-crest[0])+friction+minor)


def solve(c, start, item, obstacles):
    if not valid(c):
        return dict(status="MISSING")
    flow = max(c["flowLps"],item["peakLps"])
    if flow<=0:
        return dict(status="NO_FLOW")
    port = item["dn"]
    target = c["target"]
    nearby = box(start,target,8)
    solids = [(label,bounds) for label,bounds in obstacles if overlaps(nearby,bounds)]
    if len(solids)>10000:
        return dict(status="DENSE")
    paths = list(routes(start,target))
    # Once a path intersects something, larger diameters cannot clear it.
    excluded = set()
    failed = None
    blocker = None
    for size in SIZES:
        dn,bore,outer = size
        if dn<port:
            continue
        radius = .001*(outer/2+c["clearanceMm"])
        bend = dn*.0015
        for i,(length,legs,pts) in enumerate(paths):
            if i in excluded:
                continue
            if (legs[0]<bend+(.25 if dn!=port else .05) or legs[-1]<bend+.05
                    or min(legs[1:-1])<2*bend+.05
                    or dist(start[:2],target[:2])<radius+max(radius,1.25*max(.032,.000925*port))):
                continue
            result = pressure(c,size,port,flow,length,len(pts)-2,(start[2],pts[1][2]))
            if result["speed"]>c["maxSpeed"] or result["requiredBar"]>c["maxBar"]:
                if not failed or result["requiredBar"]<failed["requiredBar"]:
                    failed = result
                continue
            zones = [box(p,q,radius) for p,q in zip(pts,pts[1:])]
            zones += [box(p,p,bend+radius) for p in pts[1:-1]]
            bottom = [*target[:2],target[2]-.001*c["gapMm"]]
            zones.append(box(target,bottom,radius))
            hit = next((label for label,bounds in solids if any(overlaps(bounds,z) for z in zones)),None)
            if hit is not None:
                excluded.add(i)
                blocker = blocker or hit
                continue
            return dict(**result,points=pts,status="SIZED" if c["approved"] else "UNCONFIRMED")
    if blocker is not None:
        return dict(status="BLOCKED",blocker=blocker)
    return dict(**failed,status="LIMIT") if failed else dict(status="GEOMETRY")
