"""Refine identical hardware and site stations, never reselect a different design."""
from .cad_relief_wave import cell_count


def sample(trial,taps):
    primary = taps[0] if taps else None
    w = primary.reach if primary else None
    f = w.report() if primary and primary.filling else None
    return dict(stepMs=trial["step"]*1000,high=max(p["high"] for p in trial["rows"]),
                low=min(p["low"] for p in trial["rows"]),peakBar=primary.back_peak if w else 0.,
                peakLps=primary.peak if primary else 0.,dischargeL=primary.drain if primary else 0.,
                cycles=primary.stroke.cycles if primary and primary.stroke else 0,
                collapses=sum(p["collapses"] for p in trial["rows"])+(f["collapses"] if f else 0),
                voidL=max(max(p["vaporPeakL"] for p in trial["rows"]), f["peakVoidL"] if f else 0.),
                fullAt=f["fullAt"] if f else None)


def compare(a,b,taps,other):
    changes = []
    def track(key,x,y,base):
        changes.append((100*abs(x-y)/max(abs(x),abs(y),base),key))
    events = False
    for x,y in zip(a["rows"],b["rows"]):
        for field in ("high","low","rise","vaporPeakL","vaporEndL"):
            track(field,x[field],y[field],.001 if "vapor" in field else .01)
        events |= x["collapses"]!=y["collapses"]
    for x,y in zip(taps,other):
        track("peakLps",x.peak,y.peak,.001)
        track("dischargeL",x.drain,y.drain,.001)
        if x.stroke:
            events |= x.stroke.cycles!=y.stroke.cycles
            track("endStroke",x.stroke.position,y.stroke.position,.01)
        if not x.reach:
            continue
        track("peakBar",x.back_peak,y.back_peak,.01)
        track("minBackBar",x.back_low,y.back_low,.01)
        track("exitLps",x.reach.outflow,y.reach.outflow,.001)
        track("reverseLps",x.reach.reverse,y.reach.reverse,.001)
        if x.filling:
            f,g = x.reach.report(),y.reach.report()
            for field in ("finalPct","airMinL","airEndL","deliveredL","ingressL","peakVoidL","endVoidL"):
                track(field,f[field],g[field],.001)
            events |= f["collapses"]!=g["collapses"] or (f["fullAt"] is None)!=(g["fullAt"] is None)
            if f["fullAt"] is not None and g["fullAt"] is not None:
                track("fullAt",f["fullAt"],g["fullAt"],.001)
    return max(changes,key=lambda p:p[0]),events


def verify(config, run, specs, trial, taps, cells):
    samples = [sample(trial,taps)]
    tolerance = config["convergencePct"]
    worst,error,events,status = "",0.,False,"PASS"
    for scale in (2,4):
        steps = trial["steps"]*2
        count = 0
        if specs and specs[0].get("line") and config.get("propagation"):
            count = cell_count(specs[0]["line"],config["propagation"],config["duration"]/steps)
        if count>256 or steps*(sum(cells)*scale+len(cells)*4+count)>2000000:
            status = "LIMIT"
            break
        try:
            fine,_,other = run(specs,scale)
        except (ArithmeticError,ValueError):
            status = "UNSTABLE"
            break
        samples.append(sample(fine,other))
        (delta,metric),changed = compare(trial,fine,taps,other)
        events |= changed
        if delta>error:
            worst,error = metric,delta
        if (any(t.issue or t.empty or t.volume>1e-8 for t in other) or
                specs and (fine["exceeds"] or fine["cavitation"] or samples[-1]["low"]<config.get("minimum",0)) or
                any(item.get("product") is not None and t.peak>config["catalog"][item["product"]]["maxLps"]
                    for item,t in zip(specs,other))):
            status = "UNSAFE"
            break
        if error>tolerance or events:
            status = "REFINE"
        trial,taps = fine,other
    return dict(status=status,tolerancePct=tolerance,errorPct=error,worst=worst,
                eventsChanged=events,samples=samples)
