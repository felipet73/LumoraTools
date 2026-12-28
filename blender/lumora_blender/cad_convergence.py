"""Refine identical hardware and site stations, never reselect a different design."""
from math import isfinite
from .cad_relief_wave import cell_count


def sample(trial,taps):
    primary = taps[0] if taps else None
    w = primary.reach if primary else None
    f = w.report() if primary and primary.filling else None
    result = dict(stepMs=trial["step"]*1000,high=max(p["high"] for p in trial["rows"]),
                low=min(p["low"] for p in trial["rows"]),peakBar=primary.back_peak if w else 0.,
                peakLps=primary.peak if primary else 0.,dischargeL=primary.drain if primary else 0.,
                cycles=primary.stroke.cycles if primary and primary.stroke else 0,
                collapses=sum(p["collapses"] for p in trial["rows"])+(f["collapses"] if f else 0),
                voidL=max(max(p["vaporPeakL"] for p in trial["rows"]), f["peakVoidL"] if f else 0.),
                fullAt=f["fullAt"] if f else None)


    if f and w.adaptive:
        result.update(outletCells=w.n,episodes=w.episodes,voidMsL=w.void_ms_l)
    return result


def compare(a,b,taps,other,adaptive=False):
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
            if adaptive:
                events |= x.reach.episodes!=y.reach.episodes
                track("voidMsL",x.reach.void_ms_l,y.reach.void_ms_l,.001)
            else:
                events |= f["collapses"]!=g["collapses"]
            events |= (f["fullAt"] is None)!=(g["fullAt"] is None)
            if f["fullAt"] is not None and g["fullAt"] is not None:
                track("fullAt",f["fullAt"],g["fullAt"],.001)
    return max(changes,key=lambda p:p[0]),events


# Expose the actual spatial and temporal refinement. The last three grids
# span at least 2:1. Early comparisons remain in the report, not the verdict.
SCALES = (1,2,4,8,12,16,24,32,48,64)


def verify(config, run, specs, trial, taps, cells):
    adaptive = bool(config.get("maxRefinements") and taps and taps[0].filling)
    tolerance = config["convergencePct"]
    samples = [sample(trial,taps)]
    worst,error,events,status = "",0.,False,"REFINE"
    scales = SCALES[1:1+config["maxRefinements"]] if adaptive else (2,4)
    original_trial,original_taps = trial,taps
    window = []
    work = 0
    base_steps = trial["steps"]
    base_out = taps[0].reach.n if adaptive else 0
    if adaptive:
        samples[0].update(scale=1,deltaPct=0.,changed=False)
    for scale in scales:
        steps = base_steps*scale
        count = base_out*scale
        if not adaptive and specs and specs[0].get("line") and config.get("propagation"):
            count = cell_count(specs[0]["line"],config["propagation"],config["duration"]/steps)
        cost = steps*(sum(cells)*scale+len(cells)*4+count)
        work += cost
        if (adaptive and (count>2048 or steps>50000 or cost>100000000 or work>180000000)
                or not adaptive and (count>256 or cost>2000000)):
            status = "LIMIT"
            break
        try:
            fine,_,other = run(specs,scale)
            (delta,metric),changed = compare(trial,fine,taps,other,adaptive)
            if not isfinite(delta):
                raise ValueError("unstable")
        except (ArithmeticError,ValueError):
            status = "UNSTABLE"
            break
        samples.append(sample(fine,other))
        if adaptive:
            samples[-1].update(scale=scale,deltaPct=delta,changed=changed)
        window = (window+[(delta,metric,changed)])[-2:]
        error,worst,_ = max(window,key=lambda row:row[0])
        events = any(row[2] for row in window)
        if (any(t.issue or t.empty or t.volume>1e-8 for t in other) or
                specs and (fine["exceeds"] or fine["cavitation"] or samples[-1]["low"]<config.get("minimum",0)) or
                any(item.get("product") is not None and t.peak>config["catalog"][item["product"]]["maxLps"]
                    for item,t in zip(specs,other))):
            status = "UNSAFE"
            break
        if len(window)==2 and error<=tolerance and not events:
            status = "PASS"
            if adaptive:
                # Only promote a safe, converged result. Keep the unprotected
                # reference, catalog selection, stations and route unchanged.
                original_trial.update(fine)
                original_taps[:] = other
            break
        trial = fine
        # Retain the caller's original taps until the final decision.
        taps = other
    return dict(status=status,tolerancePct=tolerance,errorPct=error,worst=worst if error else "",
                eventsChanged=events,samples=samples)
