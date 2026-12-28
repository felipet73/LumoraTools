"""Water hammer on a common metric graph, elastic v2 or discrete vapor cavities v3."""
import math

from . import cad_hydraulics as water
from .cad_network_surge import Reach, _flow
from . import cad_relief, cad_relief_wave
from .cad_balance_protection import Tap, candidates, check_catalog

BAR = water.BAR
num = water._number


def event(item, duration):
    item = item.get("motion")
    if item is None:
        return None
    if not isinstance(item, dict):
        raise ValueError("event")
    if not duration:
        raise ValueError("event")
    delay = num(item["delay"], 0, duration)
    ramp = num(item.get("ramp", 0), 0, duration)
    if delay >= duration or delay + ramp > duration + 1e-9:
        raise ValueError("event")
    return delay, ramp, num(item.get("target", 0), 0, 100) / 100


def ratio(motion, time):
    if motion is None or time < motion[0]:
        return 1.
    start, ramp, target = motion
    return target if not ramp else 1 + (target - 1) * min(1., (time - start) / ramp)


class Control:
    """An end device, oriented from pipe A to B unless the pump is reversed."""
    def __init__(self, cfg, duration):
        self.motion = event(cfg, duration)
        self.sign = 0
        self.shut = 0.
        self.rotor = None
        if cfg["kind"] == "PUMP":
            if type(cfg.get("reverse", False)) is not bool:
                raise ValueError("pump")
            self.sign = -1 if cfg.get("reverse") else 1
            self.shut = num(cfg["shut"], .000001, 10000)
            head = num(cfg["head"], .000001, self.shut)
            rated = num(cfg["rated"], .001, 1e6)
            if head >= self.shut:
                raise ValueError("pump")
            self.r = (self.shut-head)/(.001*rated)**2
            if cfg.get("rotor") is not None:
                rotor = cfg["rotor"]
                if not self.motion or self.motion[1:] != (0., 0.):
                    raise ValueError("rotor")
                rpm = num(rotor["rpm"], 1, 1e5)
                inertia = num(rotor["inertia"], 1e-6, 1e7)
                efficiency = num(rotor["efficiency"], .01, 100)/100
                self.rotor = rpm, .5*inertia*(rpm*math.pi/30)**2*efficiency
        elif cfg["kind"] == "VALVE" and cfg.get("rotor") is None:
            # Kv is m³/h of water at 1 bar, with a linear trim.
            kv = num(cfg["kv"], .001, 1e7)
            opening = num(cfg["opening"], .01, 100)
            self.r = BAR * (3600 / (kv * opening / 100))**2
        else:
            raise ValueError("device")

    def drop(self, q, check=False):
        if not self.sign:
            return self.r*q*abs(q)
        gain = self.shut-self.r*max(0, self.sign*q)**2
        if check and (self.sign*q < -1e-10 or gain <= 0):
            raise ValueError("pumpRange")
        return -self.sign*gain


def controls(data):
    config = data.get("surge")
    duration = num(config["duration"], .0001, 120) if config is not None else None
    ends = []
    motions = []
    for p in data["pipes"]:
        ends.append(tuple(Control(p[k], duration) if p.get(k) is not None else None
                          for k in ("deviceA", "deviceB")))
    for node in data["nodes"]:
        motion = event(node, duration)
        if motion and node["kind"] != "FLOW":
            raise ValueError("event")
        motions.append(motion)
    devices = [d for pair in ends for d in pair if d]
    if config is not None:
        check_catalog(config)
        refinements = config.get("maxRefinements")
        if refinements is not None and (type(refinements) is not int or not 2<=refinements<=9 or
                not (config.get("propagation") or {}).get("filling") or config.get("convergencePct") is None):
            raise ValueError("refinement")
        if config.get("convergencePct") is not None:
            num(config["convergencePct"],.1,25)
        for key in ("separation", "protect", "combine"):
            if type(config.get(key, False)) is not bool:
                raise ValueError("wave")
        if config.get("combine") and not config.get("protect"):
            raise ValueError("wave")
        if not config.get("separation") and (config.get("protect") or any(d.rotor for d in devices)):
            raise ValueError("wave")
    if (devices or duration) and data["mode"] != "PRESSURE":
        raise ValueError("pressureOnly")
    if duration and not (any(motions) or any(d.motion for d in devices)):
        raise ValueError("event")
    return ends, motions


def profile(pipe, z0, z1, count):
    lengths, rises = pipe["lengths"], pipe["rises"]
    total = sum(lengths)
    correction = z1-z0-sum(rises)
    result = []
    j, start, level = 0, 0., z0
    for i in range(count+1):
        s = i*total/count
        while j+1 < len(lengths) and s > start+lengths[j]:
            start += lengths[j]
            level += rises[j]
            j += 1
        result.append(level+rises[j]*(s-start)/lengths[j]+correction*i/count)
    return result


class Arm:
    """Separate vapor storage on the pipe side of a device and in the junction."""
    def __init__(self, pipe, side, device, floor):
        self.pipe, self.side, self.device = pipe, side, device
        self.b, self.floor = pipe.impedance, floor
        self.j = 0 if side == 1 else -1
        self.sign = side*device.sign if device else 0
        self.speed2 = 1.
        self.r = self.volume = 0.

    def prepare(self, time):
        p, d = self.pipe, self.device
        self.c = self.zero = p.left if self.side == 1 else p.right
        if d is None:
            return
        self.c -= self.b*self.volume/p.step
        self.zero = self.c
        factor = ratio(d.motion, time)
        if self.sign:
            if d.rotor:
                # Freeze Q during the step and integrate the shaft energy
                # equation exactly for H=H0*(rpm/rpm0)^2 - R*Q^2.
                elapsed = min(p.step, max(0., time-d.motion[0]))
                q = max(0., d.sign*p.q[self.j])
                equilibrium = d.r*q*q/d.shut
                if equilibrium < self.speed2:
                    decay = water.RHO*water.G*q*d.shut*elapsed/d.rotor[1]
                    self.speed2 = equilibrium+(self.speed2-equilibrium)*math.exp(-decay)
            else:
                self.speed2 = factor*factor
            self.zero -= self.sign*d.shut*self.speed2
            self.r = d.r
        else:
            self.r = d.r/factor**2 if factor > 1e-9 else None

    def rate(self, h):
        if self.r is None:
            return 0.
        drive = h-self.zero
        q = 0. if self.sign and self.sign*drive <= 0 else _flow(drive, self.b, self.r)
        if self.device and self.c+self.b*q < self.floor:
            drive += self.c-self.floor
            q = 0. if self.sign and self.sign*drive <= 0 else _flow(drive, 0., self.r)
        return q

    def apply(self, h):
        p, j = self.pipe, self.j
        q = self.rate(h)
        trial = self.c+self.b*q
        if self.device:
            old = self.volume
            self.volume = max(0., self.floor-trial)*p.step/self.b
            if old and not self.volume:
                p.collapses += 1
            p.h[j] = max(trial, self.floor)
            q = (p.h[j]-(p.left if self.side == 1 else p.right))/self.b
        else:
            p.h[j] = h
        p.q[j] = p.up[j] = self.side*q

    def rpm(self):
        if self.device and self.device.rotor:
            return self.device.rotor[0]*math.sqrt(self.speed2)
        return None


def _junction(arms, load, z, floor, prev, stored, tap):
    def net(h):
        return sum(a.rate(h) for a in arms)+load*math.sqrt(max(0., h-z))+stored
    if tap:
        pressure, void = tap.solve(0., math.inf, floor-z, lambda x: net(z+x))
        return z+pressure, void
    if floor > -math.inf and net(floor) > 0:
        return floor, net(floor)
    if not load and all(not a.device for a in arms):
        head = (sum(a.c/a.b for a in arms)-stored)/sum(1/a.b for a in arms)
        return max(floor, head), 0.
    free = [a.zero for a in arms if a.r is not None]
    if load:
        free.append(z)
    lo = floor if stored else max(floor, min(free, default=prev))
    hi = max(lo, max(free, default=prev))
    for _ in range(50):
        if hi-lo < 1e-10:
            break
        mid = (lo+hi)/2
        if net(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo+hi)/2, 0.


def simulate(data, edges, z, heads, flows, ends, motions, history=None):
    config = data["surge"]
    wave = num(config["wave"], 10, 3000)
    duration = config["duration"]
    limit = num(config["limit"], .001, 1000)
    air = num(config["atmosphere"], 1, 200)
    vapor = num(config["vapor"], .001, air)
    if air <= vapor:
        raise ValueError("absolute")
    threshold = (vapor-air)/100
    separate = config.get("separation", False)
    minimum = num(config.get("minimum", 0), threshold, limit)
    if minimum >= limit or minimum <= threshold:
        raise ValueError("wave")
    steps = max(80, math.ceil(12*duration*wave/min(e[4] for e in edges)),
                math.ceil(cad_relief_wave.steps_for(config)))
    dt = duration/steps
    cells = [max(1, math.floor(e[4]/(wave*dt)+1e-10)) for e in edges]
    work = steps*(sum(cells)+len(edges)*4)
    if work > 2000000:
        raise ValueError("resolution")
    nodes = data["nodes"]
    demands = []
    for i, node in enumerate(nodes):
        if node["kind"] == "FLOW":
            if heads[i] <= z[i]:
                raise ValueError("outletPressure")
            demands.append(node["value"]*.001/math.sqrt(heads[i]-z[i]))
        else:
            demands.append(0.)
    floors = [v+threshold*BAR if separate else -math.inf for v in z]

    base_steps = steps
    def run(specs=(), scale=1):
        steps = base_steps*scale
        dt = duration/steps
        fast = None
        if config.get("maxRefinements") and scale>1 and specs and specs[0].get("line"):
            try:
                from . import cad_refined_grid as fast
            except ImportError:
                pass
        adj = [[] for _ in z]
        reaches, elevations, initial, peaks, ports = [], [], [], [], []
        taps = [None]*len(specs)
        node_taps = {}
        for i, (a, b, d, rough, length, k) in enumerate(edges):
            left, right = ends[i]
            q = flows[i]
            ha = heads[a] - (left.drop(q) if left else 0)
            hb = heads[b] + (right.drop(q) if right else 0)
            p = Reach((a, b, i, d, length, k), ha, hb, q, rough, wave, dt, cells[i]*scale)
            levels = profile(data["pipes"][i], z[a], z[b], p.n)
            p.vapor = [v+threshold*BAR if separate else -math.inf for v in levels]
            p.extra = k*d/length
            reaches.append(p)
            elevations.append([*levels, z[a], z[b]])
            initial.append([*p.h, heads[a], heads[b]])
            if separate and any(h <= v+threshold*BAR for h,v in zip(initial[i], elevations[i])):
                raise ValueError("initialVapor")
            peaks.append(dict(high=-math.inf, low=math.inf, rise=0., highAt=0., lowAt=0.,
                              vaporPeakL=0., vaporEndL=0., collapses=0, voidFraction=0.))
            first, last = Arm(p, 1, left, floors[a]), Arm(p, -1, right, floors[b])
            adj[a].append(first)
            adj[b].append(last)
            ports.append((first,last))
            for index,spec in enumerate(specs):
                if spec["pipe"] != i:
                    continue
                j = round(spec["station"]*p.n)
                if config.get("maxRefinements") and spec.get("line"):
                    spec = dict(spec,grid_cells=scale*cad_relief_wave.cell_count(spec["line"],spec["propagation"],duration/base_steps))
                taps[index] = tap = Tap(spec, (p.h[j]-levels[j])/BAR, air, dt, vapor)
                if history is not None and index == 0 and scale > 1 and tap.filling:
                    tap.history = [[(p.h[j]-levels[j])/BAR, 0., tap.back_low]]
                if 0 < j < p.n:
                    p.taps[j] = levels[j], tap
                else:
                    node_taps[a if j == 0 else b] = tap
            if fast and p.n>=64:
                fast.prepare(p,elevations[i],initial[i])
        if fast and taps[0].reach.n>=64:
            taps[0].reach.vector = fast.outlet
        current = [heads[i] for i in range(len(z))]
        pockets = [0.]*len(z)
        high, low = -math.inf, math.inf
        sites = [None,None]
        for tick in range(steps+1):
            time = tick*dt
            if tick:
                for pipe in reaches:
                    pipe.incoming()
                for i, connections in enumerate(adj):
                    for arm in connections:
                        arm.prepare(time)
                    load = demands[i]*ratio(motions[i], time)
                    if nodes[i]["kind"] != "SOURCE":
                        current[i], void = _junction(connections, load, z[i], floors[i], current[i],
                                                     pockets[i]/dt, node_taps.get(i))
                        if pockets[i] and not void:
                            connections[0].pipe.collapses += 1
                        pockets[i] = void*dt
                    for arm in connections:
                        arm.apply(current[i])
            for i, p in enumerate(reaches):
                row = peaks[i]
                if separate:
                    volume = max(float(p.volume.max()) if hasattr(p,"levels") else max(p.volume), *(a.volume for a in ports[i]), pockets[p.a], pockets[p.b])
                    row["vaporEndL"] = volume*1000
                    row["vaporPeakL"] = max(row["vaporPeakL"], volume*1000)
                    row["voidFraction"] = max(row["voidFraction"], volume/p.cell_volume)
                    row["collapses"] += p.collapses
                if hasattr(p,"levels"):
                    fast.record(p,row,time,elevations[i],initial[i],current)
                    continue
                for j, (h, elevation) in enumerate(zip((*p.h,current[p.a],current[p.b]), elevations[i])):
                    pressure = (h-elevation)/BAR
                    if not math.isfinite(pressure) or abs(pressure)>1e8:
                        raise ValueError("unstable")
                    if pressure > row["high"]+1e-10:
                        row.update(high=pressure, highAt=time)
                    if pressure < row["low"]-1e-10:
                        row.update(low=pressure, lowAt=time)
                    row["rise"] = max(row["rise"], (h-initial[i][j])/BAR)
                    if not specs and j <= p.n and (pressure > high+1e-9 or pressure < low-1e-9):
                        cell = j
                        if not j and (ends[i][0] or nodes[p.a]["kind"]=="SOURCE"):
                            cell = 1
                        if j==p.n and (ends[i][1] or nodes[p.b]["kind"]=="SOURCE"):
                            cell = p.n-1
                        site = (i,cell/p.n,(initial[i][cell]-elevations[i][cell])/BAR,data["pipes"][i]["bore"])
                        if pressure > high+1e-9:
                            high,sites[0] = pressure,site
                        if pressure < low-1e-9:
                            low,sites[1] = pressure,site
        for row,(a,b) in zip(peaks,ports):
            row.update(rpmA=a.rpm(), rpmB=b.rpm())
        result = dict(rows=peaks, step=dt, steps=steps, vaporBar=threshold,
                      exceeds=any(r["high"]>limit for r in peaks),
                      cavitation=any(r["low"]<=threshold+(1e-9 if separate else 0) for r in peaks))
        if not specs and config.get("combine"):
            # Two ports on the same hydraulic junction are a single boundary.
            # Move the secondary trial to a distinct interior mesh station.
            first, second = sites
            def node(site):
                i, u = site[:2]
                return edges[i][int(u)] if u in (0, 1) else None
            if ((node(first) is not None and node(first)==node(second)) or
                (first[0]==second[0] and abs(first[1]-second[1])*edges[first[0]][4]<.6)):
                i,u,_,bore = second
                n = reaches[i].n
                j = round(u*n)
                offset = max(1,math.ceil(.6*n/edges[i][4]))
                cell = j+offset if u < .5 else j-offset
                if 0 < cell < n and (i!=first[0] or abs(first[1]-cell/n)*edges[i][4]>=.59999):
                    second = (i,cell/n,(initial[i][cell]-elevations[i][cell])/BAR,bore)
                else:
                    second = None
            sites.append(second)
        return result, sites, taps

    result, sites, _ = run()
    if separate:
        events = [*motions, *(d.motion for pair in ends for d in pair if d)]
        last = max(m[0]+m[1] for m in events if m)
        result["shortWindow"] = duration-last < 2*max(e[4] for e in edges)/wave
    selected = (),result,[]
    def finish():
        if config.get("convergencePct") is not None:
            from .cad_convergence import verify
            audit = verify(config,run,*selected,cells)
            result["convergence"] = audit
            feedback = (result.get("protection") or {}).get("feedback")
            if feedback:
                feedback["convergence"] = audit
                if config.get("maxRefinements") and audit["status"]=="PASS":
                    design = result["protection"]
                    _,refined,devices = selected
                    if history is not None and devices[0].history is not None:
                        history.extend(devices[0].history)
                    design.update(high=max(p["high"] for p in refined["rows"]),low=min(p["low"] for p in refined["rows"]),
                                  peakLps=devices[0].peak,dischargeL=devices[0].drain)
                    for item,tap in zip(design.get("devices") or [],devices):
                        item.update(peakLps=tap.peak,dischargeL=tap.drain)
                    if design.get("offers"):
                        design["offers"][0].update(high=design["high"],low=design["low"])
                    feedback.update(peakBar=devices[0].back_peak,peakAt=devices[0].back_at,
                                    response=cad_relief_wave.summary(devices[0]))
        return result
    if not config.get("protect"):
        return finish()
    def excess(r):
        return max(0., max(p["high"] for p in r["rows"])-limit, minimum-min(p["low"] for p in r["rows"]))
    over = result["exceeds"]
    under = any(p["low"] < minimum for p in result["rows"])
    design = dict(status="PENDING" if over or under else "CLEAR", trials=0)
    result["protection"] = design
    if not over and not under:
        return finish()
    locations = []
    if over:
        locations.append((*sites[0], True, under and sites[0]==sites[1]))
    if under and (not over or sites[0]!=sites[1]):
        locations.append((*sites[1], False, True))
    best = excess(result)
    spent = work
    catalog = config.get("catalog")
    def price(specs):
        return sum(catalog[v["product"]]["priceCents"] + catalog[v["product"]]["installCents"] for v in specs)

    def plans():
        if config.get("combine") and sites[2]:
            hot = list(candidates([(*sites[0],over,False)],config))
            cold = list(candidates([(*sites[2],False,under)],config))
            # Interleave catalog sizes. Bound pair search even on tiny graphs.
            pairs = [(a,b) for a in hot for b in cold]
            if catalog:
                yield from pairs
            else:
                pairs.sort(key=lambda pair: (sum(v["dn"] for v in pair),sum(v["liters"] for v in pair)))
                yield from pairs[:36]
        if not config.get("pairsOnly"):
            for item in candidates(locations, config):
                yield (item,)
    # Ordered by installed cents. Once a family passes, all remaining
    # products of that family are at least as costly.
    priced = sorted(plans(),key=price) if catalog else plans()
    solved = set()
    offers = []
    for specs in priced:
        family = "+".join(v["kind"] for v in specs)
        if family in solved:
            continue
        coupled = config.get("lines") is not None and specs[0]["kind"]=="RELIEF"
        link = config["lines"].get(cad_relief.key(specs)) if coupled else None
        cost = work+steps*sum(250 if item["kind"] == "TANK" else 20 for item in specs)
        spent += cost+(cost+steps*(316 if config.get("propagation") else 60) if coupled else 0)
        if spent > 8000000:
            if offers:
                design["partial"] = True
            else:
                design["status"] = "BUDGET"
            break
        design["trials"] += 1
        if coupled and (link is None or link["dn"]<specs[0]["dn"]):
            design.setdefault("warning","ROUTE")
            continue
        propagation = config.get("propagation")
        if link and propagation:
            count = cad_relief_wave.cell_count(link,propagation,dt)
            if not 2<=count<=256:
                design["warning"] = "GRID"
                continue
        loaded = specs
        trial, _, taps = run(specs)
        feedback = None
        if link:
            free_high = max(p["high"] for p in trial["rows"])
            free_peak = taps[0].peak
            loaded = [dict(specs[0],line=link,propagation=propagation),*specs[1:]]
            trial,_,taps = run(loaded)
            feedback = dict(peakBar=taps[0].back_peak,peakAt=taps[0].back_at,
                            freeHigh=free_high,freePeakLps=free_peak,designLps=link["designLps"],
                            dn=link["dn"],length=link["length"],curve=bool(taps[0].curve))
            if taps[0].reach or taps[0].stroke:
                feedback["response"] = cad_relief_wave.summary(taps[0])
        if taps[0].issue:
            design["warning"] = taps[0].issue
            continue
        if any(tap.empty or tap.volume > 1e-8 for tap in taps) or trial["cavitation"]:
            continue
        if catalog and any(t.peak>catalog[v["product"]]["maxLps"] for t,v in zip(taps,specs)):
            continue
        score = excess(trial)
        if catalog and not score:
            solved.add(family)
            offers.append(dict(family=family, costCents=price(specs), products=[v["product"] for v in specs],
                               high=max(p["high"] for p in trial["rows"]),low=min(p["low"] for p in trial["rows"])))
        if score < best:
            best = score
            selected = loaded,trial,taps
            devices = [dict(**item,peakLps=tap.peak,dischargeL=tap.drain) for item,tap in zip(specs,taps)]
            for item in devices:
                item.pop("cd",None)
                item.pop("curve",None)
                item.pop("travel",None)
            design["feedback"] = feedback
            design.update(**devices[0], high=max(p["high"] for p in trial["rows"]),
                          low=min(p["low"] for p in trial["rows"]))
            if config.get("combine") or catalog:
                design["devices"] = devices
            if not score:
                design["status"] = "SIZED"
                if not catalog:
                    break
                design.update(costCents=price(specs),offers=offers)
    if design["status"]=="SIZED":
        design.pop("warning",None)
    return finish()
