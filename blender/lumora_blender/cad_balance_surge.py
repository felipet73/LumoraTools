"""Elastic transient cross-check on a metric lumora-water/2 graph."""
import math

from . import cad_hydraulics as water
from .cad_network_surge import Reach, _flow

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
        elif cfg["kind"] == "VALVE":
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


def _arm(pipe, side, device, time):
    # Q is positive out of the junction. Hpipe = characteristic + B*Q.
    c = pipe.left if side == 1 else pipe.right
    b = pipe.impedance
    if not device:
        return c, b, 0., 0, c
    factor = ratio(device.motion, time)
    sign = device.sign*side
    if sign:
        return c, b, device.r, sign, c-sign*device.shut*factor**2
    return c, b, device.r/factor**2 if factor > 1e-9 else None, 0, c


def _rate(h, arm):
    _, b, r, sign, zero = arm
    if r is None or sign and (h-zero)*sign <= 0:
        return 0.
    return _flow(h-zero, b, r) if r else (h-zero)/b


def simulate(data, edges, z, heads, flows, ends, motions):
    config = data["surge"]
    wave = num(config["wave"], 10, 3000)
    duration = config["duration"]
    limit = num(config["limit"], .001, 1000)
    air = num(config["atmosphere"], 1, 200)
    vapor = num(config["vapor"], .001, air)
    if air <= vapor:
        raise ValueError("absolute")
    threshold = (vapor-air)/100
    steps = max(80, math.ceil(12*duration*wave/min(e[4] for e in edges)))
    dt = duration/steps
    cells = [max(1, math.floor(e[4]/(wave*dt)+1e-10)) for e in edges]
    if steps*(sum(cells)+len(edges)*4) > 2000000:
        raise ValueError("resolution")
    adj = [[] for _ in z]
    reaches, elevations, initial, peaks = [], [], [], []
    for i, (a, b, d, rough, length, k) in enumerate(edges):
        left, right = ends[i]
        q = flows[i]
        ha = heads[a] - (left.drop(q) if left else 0)
        hb = heads[b] + (right.drop(q) if right else 0)
        p = Reach((a, b, i, d, length, k), ha, hb, q, rough, wave, dt)
        # Single-phase envelope. Report crossing the vapor threshold rather
        # than using a clipped pressure as a prediction after separation.
        p.vapor = [-math.inf]*(p.n+1)
        p.extra = k*d/length
        reaches.append(p)
        elevations.append(profile(data["pipes"][i], z[a], z[b], p.n))
        initial.append([*p.h, heads[a], heads[b]])
        peaks.append(dict(high=-math.inf, low=math.inf, rise=0., highAt=0., lowAt=0.))
        adj[a].append((p, 1, left))
        adj[b].append((p, -1, right))
    nodes = data["nodes"]
    demands = []
    for i, node in enumerate(nodes):
        if node["kind"] == "FLOW":
            if heads[i] <= z[i]:
                raise ValueError("outletPressure")
            demands.append(node["value"]*.001/math.sqrt(heads[i]-z[i]))
        else:
            demands.append(0.)
    current = [heads[i] for i in range(len(z))]
    for tick in range(steps+1):
        time = tick*dt
        if tick:
            for pipe in reaches:
                pipe.incoming()
            for i, connections in enumerate(adj):
                arms = [_arm(*c, time) for c in connections]
                load = demands[i]*ratio(motions[i], time)
                if nodes[i]["kind"] == "SOURCE":
                    h = heads[i]
                elif not load and all(not a[2] and a[2] is not None for a in arms):
                    h = sum(a[0]/a[1] for a in arms)/sum(1/a[1] for a in arms)
                else:
                    free = [a[4] for a in arms if a[2] is not None]
                    if load:
                        free.append(z[i])
                    lo = min(free, default=current[i])
                    hi = max(free, default=current[i])
                    for _ in range(48):
                        if hi-lo < 1e-10:
                            break
                        h = (lo+hi)/2
                        imbalance = sum(_rate(h,a) for a in arms)+load*math.sqrt(max(0,h-z[i]))
                        if imbalance > 0:
                            hi = h
                        else:
                            lo = h
                    h = (lo+hi)/2
                current[i] = h
                for arm, (p, side, _) in zip(arms, connections):
                    q = _rate(h, arm)
                    j = 0 if side == 1 else -1
                    p.h[j] = arm[0]+arm[1]*q
                    p.q[j] = p.up[j] = side*q
        for i, p in enumerate(reaches):
            row = peaks[i]
            for j, (h, elevation) in enumerate(zip((*p.h,current[p.a],current[p.b]),
                                                     (*elevations[i],z[p.a],z[p.b]))):
                pressure = (h-elevation)/BAR
                if not math.isfinite(pressure) or abs(pressure)>1e8:
                    raise ValueError("unstable")
                if pressure > row["high"]+1e-10:
                    row.update(high=pressure, highAt=time)
                if pressure < row["low"]-1e-10:
                    row.update(low=pressure, lowAt=time)
                row["rise"] = max(row["rise"], (h-initial[i][j])/BAR)
    return dict(rows=peaks, step=dt, steps=steps, vaporBar=threshold,
                exceeds=any(r["high"]>limit for r in peaks),
                cavitation=any(r["low"]<=threshold for r in peaks))
