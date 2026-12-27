"""Water valve characteristics and hydraulic boundary for lumora-water/6."""
from bisect import bisect_left
from .cad_hydraulics import _number
from .cad_outlet import losses


def key(items):
    return "+".join(f'{v["pipe"]}:{v["kind"]}:{v["dn"]}:{v["liters"]}:{v.get("product") if v.get("product") is not None else -1}'
                    for v in items)


def check_curve(p):
    c = p.get("curve")
    if c is None:
        return
    if not isinstance(c,dict) or p["kind"]!="RELIEF" or not isinstance(c.get("sheet"),str) or not 0<len(c["sheet"].strip())<=240:
        raise ValueError("curve")
    _number(c["backFactor"],0,1)
    pts = c["points"]
    if not isinstance(pts,list) or not 2<=len(pts)<=128 or pts[0]!=[0,0]:
        raise ValueError("curve")
    x = y = -1
    for row in pts:
        if not isinstance(row,list) or len(row)!=2:
            raise ValueError("curve")
        u,v = _number(row[0],0,1000),_number(row[1],0,p["maxLps"])
        if u<=x or v<=y:
            raise ValueError("curve")
        x,y = u,v


def rate(points, over):
    # Bounds for intermediate bisection only. Out-of-domain converged
    # states exclude the entire candidate from selection.
    if over<=0:
        return 0.
    if over>=points[-1][0]:
        return points[-1][1]
    j = bisect_left(points,[over])
    x,y = points[j-1]
    u,v = points[j]
    return y+(v-y)*(over-x)/(u-x)


def from_plan(plan,c):
    return {k:plan[k] for k in ("dn","boreMm","length","elbows","staticBar")} | dict(
        summitBar=max(0.,plan["requiredBar"]-plan["frictionBar"]-plan["minorBar"]),
        designLps=plan["flowLps"],maxBar=c["maxBar"],roughnessMm=c["roughnessMm"],elbowK=c["elbowK"])


def check_lines(config):
    lines = config.get("lines")
    if lines is None:
        return
    if not isinstance(lines,dict) or not config.get("protect") or len(lines)>4096:
        raise ValueError("lines")
    for k,line in lines.items():
        if not isinstance(k,str) or len(k)>120 or not isinstance(line,dict):
            raise ValueError("lines")
        if type(line["dn"])!=int or type(line["elbows"])!=int:
            raise ValueError("lines")
        for field,low,high in (("dn",10,300),("elbows",2,4),("staticBar",0,1000),
                               ("elbowK",0,20),("roughnessMm",0,3),("designLps",1e-10,10000),
                               ("maxBar",.00001,1000),("boreMm",1,500),("length",.25,1e6)):
            _number(line[field],low,high)
        _number(line.get("summitBar",0),0,1000)
        if line.get("neckMm") is not None:
            _number(line["neckMm"],1,500)


def back(line, port, lps):
    if lps<=0:
        return line["staticBar"]
    _, friction, minor = losses(line,line["dn"],line["boreMm"],port,lps,
                                line["length"],line["elbows"],line.get("neckMm"))
    return line["staticBar"]+friction+minor
