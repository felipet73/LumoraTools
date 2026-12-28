"""Recalculate a DWG alternative without modifying live objects. Metric inputs, USD costs."""
from collections import defaultdict
import json
import math

from . import cad_hydraulics as hydro, cad_mep

LIMITS = {
    "flow": (None, .000001, 1e6), "head": (None, .000001, 1e5),
    "bore": (None, .1, 100000), "roughness": (.0015, 0, 100),
    "manning": (.013, .005, .1), "fill": (75, 10, 90),
    "k45": (.35, 0, 10000), "k90": (.75, 0, 10000),
    "rate": (None, 0, 1e9), "price45": (None, 0, 1e9), "price90": (None, 0, 1e9),
}


def inputs(raw):
    if not isinstance(raw, dict) or raw.get("mode", "AUTO") not in ("AUTO", "PRESSURE", "HEAD", "GRAVITY"):
        raise ValueError("input")
    result = {"mode": raw.get("mode", "AUTO")}
    for key, (default, lo, hi) in LIMITS.items():
        value = raw.get(key, default)
        result[key] = None if value is None and default is None else hydro._number(value, lo, hi)
    return result


def bends(path, fittings):
    # One additional K at the middle of each manufactured arc. Keep it
    # attached to its hydraulic reach even if a tee changes the flow.
    if not fittings or not fittings.get("elbows"):
        return []
    k = hydro._number(fittings["coefficient"], 0, 10000)
    return [(path[(a+b)//2], k) for a, b in fittings["elbows"]]


def length(points):
    return sum(math.dist(a,b) for a,b in zip(points,points[1:]))


def _cost(points, fittings, params):
    total = length(points)
    net = total
    quantity = 0
    price = 0
    if fittings:
        if not fittings.get("elbows"):
            return dict(lengthM=total, cost=None, legacy=True)
        price = params["price"+str(fittings["angle"])]
        for a,b in fittings["elbows"]:
            net -= length(points[a:b+1])
            quantity += 1
    cost = None if params["rate"] is None or price is None else params["rate"]*net + price*quantity
    return dict(lengthM=total, pipeM=net, cost=cost)


def _local(points, width, fittings, params):
    mode = params["mode"]
    if mode=="AUTO":
        raise ValueError("missing")
    if not params["bore"] or params["bore"] > width+.001:
        raise ValueError("bore")
    flow = params["flow"]
    gravity = mode=="GRAVITY"
    if mode=="HEAD":
        if not params["head"]:
            raise ValueError("head")
        d = params["bore"]*.001
        k = sum(value for _,value in bends(points,fittings))
        long = length(points)
        def drop(q):
            return hydro.loss(q/1000, d, long, params["roughness"]*.001, k)
        lo,hi = 0.,1.
        while hi<1e6 and drop(hi)<params["head"]:
            hi *= 2
        if drop(hi)<params["head"]:
            raise ValueError("head")
        for _ in range(54):
            mid = (lo+hi)/2
            if drop(mid)<params["head"]:
                lo = mid
            else:
                hi = mid
        flow = (lo+hi)/2
    if not flow:
        raise ValueError("flow")
    water = dict(mode="GRAVITY" if gravity else "PRESSURE", bore=params["bore"],
                 roughness=params["roughness"], manning=params["manning"], fill=params["fill"],
                 minimumGrade=0, minSpeed=0, maxSpeed=3, minimumBar=0)
    if gravity:
        reverse = points[0][2] < points[-1][2]
        water.update(start=("FLOW", flow), end=("OUTLET", 0))
        if reverse:
            water["start"],water["end"] = water["end"],water["start"]
    else:
        # Fixed flow at the far end. Absolute pressure is unknown in this mode.
        water.update(start=("SOURCE",0), end=("FLOW",flow))
    run = dict(category="IfcPipeSegment", kind="path", points=points, water=water,
               widthMm=width, bendK=bends(points,fittings))
    row = hydro.solve({"A":run},[])["A"]
    if "pressure" in row["issues"]:
        row["issues"].remove("pressure")
    return row


def measure(uid, points, fittings, params, members, links):
    report = _cost(points, fittings, params)
    report["mode"] = params["mode"]
    report["issues"] = []
    if report.get("legacy"):
        report["issues"].append("legacy")
    try:
        if params["mode"]=="AUTO":
            original = members[uid]
            scenario = dict(members)
            scenario[uid] = dict(original,points=points,bendK=bends(points,fittings))
            rows = hydro.solve(scenario, links)
            row = rows[uid]
            report.update(network=True, mode=original["water"]["mode"],
                          networkWarnings=sum(bool(r["issues"]) for r in rows.values()))
            if "bar" in row:
                report["minBar"] = min(r["bar"] for r in rows.values() if "bar" in r)
        else:
            row = _local(points,members[uid]["widthMm"],fittings,params)
        report["issues"].extend(row["issues"])
        for name in ("flow","velocity","loss","capacity"):
            if name in row and math.isfinite(row[name]):
                report[name] = row[name]
    except (KeyError, TypeError, ArithmeticError, IndexError, ValueError) as exc:
        report["issues"].append(str(exc) if isinstance(exc,ValueError) else "input")
    return report


def _saved(obj, name):
    if obj is None or name not in obj:
        return None
    try:
        config=json.loads(obj[name])
        return config if isinstance(config,dict) else None
    except (TypeError,ValueError):
        return None


def compare(items,links,current,origin,paths,alternatives,settings,diagnostics):
    """One changed path at a time, with the other selected alternatives held fixed."""
    if not alternatives:
        return
    from .cad_water import CONFIG, PUMP
    groups,by_id,pairs=defaultdict(dict),{},defaultdict(list)
    def relative(p):
        return tuple(x-y for x,y in zip(p,origin))
    for item in items:
        if cad_mep.DOMAINS.get(item["category"])!="PIPE":
            continue
        uid=item["id"].upper()
        group=item.get("network") or ("isolated",uid)
        by_id[uid]=group
        objects=current.get(uid,())
        obj=objects[0] if len(objects)==1 else None
        member=dict(item,widthMm=item["width"]*1000,water=_saved(obj,CONFIG),
                    k=obj.get("CAD.MEP.K") if obj is not None else None,pump=_saved(obj,PUMP))
        if uid in paths:
            path,fittings=paths[uid]
            member.update(points=path,bendK=bends(path,fittings))
        else:
            member["ports"]=[relative((x,y,z+item["offset"])) for x,y,z in item.get("ports",())]
        groups[group][uid]=member
    for a,b,p,q in links:
        if a.upper() in by_id:
            pairs[by_id[a.upper()]].append((a.upper(),b.upper(),relative(p),relative(q)))
    for uid,(base,prior,options) in alternatives.items():
        if uid not in by_id:
            continue
        group=by_id[uid]
        args=(settings,groups[group],pairs[group])
        summary=diagnostics[uid]
        summary["baseline"]=measure(uid,base,prior,*args)
        for path,option in options:
            result=measure(uid,path,option,*args)
            cost,old=result["cost"],summary["baseline"]["cost"]
            if cost is not None and old is not None:
                result["delta"]=cost-old
            option["metrics"]=result
