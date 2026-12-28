"""Unsteady flow on the connected pressure graph. SI internally, gauge pressures in bar.

Each reach transports two characteristics; all end conditions at a given time
are solved together before any reach advances. Short devices are lumped.
"""

from collections import defaultdict
from math import ceil, floor, isfinite, pi, sqrt
from .cad_hydraulics import BAR, G, NU, friction, solve


def _flow(head, b, r):
    """Invert head = b Q + r Q |Q| without cancellation near Q = 0."""
    if not head:
        return 0.0
    return 2 * head / (b + sqrt(b * b + 4 * r * abs(head)))


class Reach:
    def __init__(self, edge, start, end, flow, roughness, wave, step, cells=None):
        self.a, self.b, self.uid, self.d, length, _ = edge
        self.area = pi * self.d**2 / 4
        self.impedance = wave / (G * self.area)
        self.relative = roughness / self.d
        self.extra = 0.0  # distributed loss coefficient (K D/L) in the shared graph
        self.n = cells or max(1, floor(length / (wave * step) + 1e-10))
        self.courant = min(1.0, wave * step * self.n / length)
        self.resistance = wave * step / (2 * G * self.d * self.area**2)
        self.h = [start + (end - start) * i / self.n for i in range(self.n + 1)]
        # Two liquid velocities meet at each interior vapour cavity. The
        # upstream flow enters it and the downstream flow leaves it.
        self.q = [flow] * (self.n + 1)
        self.up = self.q.copy()
        self.volume = [0.0] * (self.n + 1)
        self.collapses = 0
        self.cell_volume = self.area * length / self.n
        self.step = step
        self.taps = {}

    def incoming(self):
        # Foot interpolation stays on the liquid side of each discontinuity.
        b, c, n = self.impedance, self.courant, self.n

        def term(q):
            f = friction(abs(q) * self.d / (self.area * NU), self.relative)
            return b * q - (f + self.extra) * self.resistance * q * abs(q)

        down = [term(q) for q in self.q]
        up = [down[i] if q == self.q[i] else term(q) for i, q in enumerate(self.up)]
        h = self.h
        self.left = (1 - c) * (h[0] - down[0]) + c * (h[1] - up[1])
        self.right = (1 - c) * (h[n] + up[n]) + c * (h[n - 1] + down[n - 1])
        old = h.copy()
        self.collapses = 0
        for i in range(1, n):
            p = (1 - c) * (old[i] + up[i]) + c * (old[i - 1] + down[i - 1])
            m = (1 - c) * (old[i] - down[i]) + c * (old[i + 1] - up[i + 1])
            # Discrete vapour cavity model (DVCM), backward Euler:
            # Vnew = Vold + dt (Qout - Qin), Vnew >= 0, H >= Hv,
            # (H-Hv) Vnew = 0. Consume the remaining void on collapse.
            trial = (p + m - b * self.volume[i] / self.step) / 2
            if i in self.taps:
                z, tap = self.taps[i]
                pressure, void = tap.solve(trial-z, b/2, self.vapor[i]-z, lambda h: 0.)
                h[i] = z + pressure
                self.up[i] = (p-h[i])/b
                self.q[i] = (h[i]-m)/b
                if not void and self.volume[i] > 0:
                    self.collapses += 1
                self.volume[i] = void*self.step
                continue
            h[i] = max(trial, self.vapor[i])
            self.up[i] = (p - h[i]) / b
            self.q[i] = (h[i] - m) / b
            if trial >= self.vapor[i]:
                self.collapses += self.volume[i] > 0
            self.volume[i] = (h[i] - trial) * 2 * self.step / b

    def apply(self, heads):
        self.h[0], self.h[-1] = heads[self.a], heads[self.b]
        self.up[0] = self.q[0] = (self.h[0] - self.left) / self.impedance
        self.up[-1] = self.q[-1] = (self.right - self.h[-1]) / self.impedance


def _fraction(time, event):
    if not event or time < event[0]:
        return 1.0
    return max(0.0, 1 - (time - event[0]) / event[1]) if event[1] else 0.0


def _junction(arms, center, free, resistance, vapor, stored):
    """Common head at a tee. Positive arm flow enters the center.
    Zero-loss arms share one vapor pocket at the highest elevation.
    """
    floor_head = max([vapor[center], *(vapor[a] for a, k in arms if not k)])

    def rate(a, k, h):
        r = resistance[a]
        if not r and not k:
            raise ValueError("deviceNode")
        q = _flow(free[a] - h, r, k)
        if k and free[a] - r * q < vapor[a]:
            q = _flow(vapor[a] - h, 0, k)
        return q

    lo, hi = floor_head, max(floor_head, *(free[a] for a, _ in arms))
    for _ in range(52):
        mid = (lo + hi) / 2
        if hi - lo < 1e-11:
            break
        if sum(rate(a, k, mid) for a, k in arms) > stored:
            lo = mid
        else:
            hi = mid
    head = (lo + hi) / 2
    flows = [rate(a, k, head) for a, k in arms]
    return (
        head,
        flows,
        max(0.0, stored - sum(flows)) if head - floor_head < 1e-9 else 0.0,
    )


def _device_flow(a, b, r, gain, pump, free, resistance, vapor):
    """Solve the two-port law with either port at the vapour threshold."""
    for left, right in ((False, False), (True, False), (False, True), (True, True)):
        fa = vapor[a] if left else free[a]
        fb = vapor[b] if right else free[b]
        impedance = (0 if left else resistance[a]) + (0 if right else resistance[b])
        if not impedance and not r:
            continue
        q = _flow(fa + gain - fb, impedance, r)
        if pump:
            q = max(0.0, q)
        da = free[a] - resistance[a] * q - vapor[a]
        db = free[b] + resistance[b] * q - vapor[b]
        if (da <= 1e-10 if left else da >= -1e-10) and (db <= 1e-10 if right else db >= -1e-10):
            return q
    raise ValueError("deviceNode")


def simulate(
    members,
    links,
    events,
    wave,
    duration,
    samples=300,
    *,
    atmosphere=101.325,
    vapor_pressure=2.339,
    protections=(),
):
    """events maps member IDs to (start s, ramp s). A pipe event closes its demand."""
    if not (10 <= wave <= 3000 and 0.0001 <= duration <= 120 and 1 <= samples <= 10000):
        raise ValueError("input")
    if not events or any(
        k not in members or not (0 <= delay < duration and 0 <= ramp <= duration - delay + 1e-7)
        for k, (delay, ramp) in events.items()
    ):
        raise ValueError("event")
    if not (0 < vapor_pressure < atmosphere <= 200):
        raise ValueError("absolute")
    from . import cad_surge_devices

    if protections:
        members = cad_surge_devices.locate(members, protections)
    state = {}
    solve(members, links, state=state)
    if not state:
        raise ValueError("pressureOnly")
    edges, z, initial, flows = (state[k] for k in ("edges", "z", "head", "flows"))
    sources = state["sources"]
    # Inputs in kPa absolute. Heads include elevation. Other pressures
    # exposed to the UI are gauge bar relative to local atmosphere.
    vapor_bar = (vapor_pressure - atmosphere) / 100
    vapor = {node: z[node] + vapor_bar * BAR for node in initial}
    if any(h <= vapor[node] for node, h in initial.items()):
        raise ValueError("initialVapor")
    demand, closing, targets = {}, {}, set()
    for node, kind, value in state["bounds"]:
        if kind != "FLOW":
            continue
        if initial[node] <= z[node]:
            raise ValueError("outletPressure")
        # An orifice calibrated to the initial demand avoids unphysical
        # withdrawal through a depressurised outlet after closure.
        demand[node] = 0.001 * value / sqrt(initial[node] - z[node])
        uid = state["owners"][node]
        if uid in events:
            closing[node] = events[uid]
            targets.add(uid)
    lengths = [length for *_, length, k in edges if length]
    # Resolve at least two intervals on the shortest pipe, and use a common
    # clock. Refuse excessive work before allocating spatial arrays.
    minimum = max(2, ceil(2 * duration * wave / min(lengths)))
    if len(edges) > 5000 or minimum * len(edges) * 5 > 2400000:
        raise ValueError("resolution")
    steps = max(80, 6 * minimum)
    while True:
        step = duration / steps
        cells = sum(max(1, floor(length / (wave * step))) + 1 for length in lengths)
        if steps * (cells + len(edges) * 5) <= 2400000:
            break
        if steps == minimum:
            raise ValueError("resolution")
        steps = max(minimum, steps // 2)
    pipes, devices = [], defaultdict(list)
    conductance = defaultdict(float)
    owners = {}
    cell_size = defaultdict(float)
    for i, (a, b, uid, d, length, k) in enumerate(edges):
        if length:
            reach = Reach(
                edges[i],
                initial[a],
                initial[b],
                flows[i],
                members[uid]["water"]["roughness"] / 1000,
                wave,
                step,
            )
            reach.vapor = [vapor[a] + (vapor[b] - vapor[a]) * j / reach.n for j in range(reach.n + 1)]
            pipes.append(reach)
            for node in (a, b):
                conductance[node] += 1 / reach.impedance
                owners.setdefault(node, i)
                cell_size[node] += reach.cell_volume / 2
        else:
            devices[uid].append((a, b, k / (2 * G * (pi * d * d / 4) ** 2), i))
    for uid in devices:
        if uid in events and members[uid]["category"] in ("IfcPump", "IfcValve"):
            if len(devices[uid]) != 1:
                raise ValueError("ports")
            targets.add(uid)
    if targets != set(events):
        raise ValueError("event")
    # Each lumped element connects characteristic endpoints. A tee has one
    # virtual central node, and a two-port item has no internal pipe volume.
    taken = set()
    for uid, arms in devices.items():
        ends = list(arms[0][:2]) if len(arms) == 1 else [a for a, *_ in arms]
        for node in ends:
            if node not in conductance or node in taken or node in demand:
                raise ValueError("deviceNode")
            taken.add(node)
    resistance = {node: 1 / g for node, g in conductance.items()}
    for node in sources:
        resistance[node] = 0.0
    # Charge each shared pocket to exactly one edge for reporting.
    for arms in devices.values():
        for a, b, _, i in arms:
            owners[a] = i
            owners[b] = i
            if len(arms) > 1:
                cell_size[b] += cell_size[a]
    pockets = dict.fromkeys(initial, 0.0)
    by_edge = defaultdict(list)
    for node, i in owners.items():
        by_edge[i].append(node)
    guards = cad_surge_devices.attach(
        protections, state, resistance, taken, demand, atmosphere, vapor_pressure, step
    )
    heads = dict(initial)
    rates = list(flows)

    def advance(time):
        free = defaultdict(float)
        for pipe in pipes:
            pipe.incoming()
            free[pipe.a] += pipe.left / pipe.impedance
            free[pipe.b] += pipe.right / pipe.impedance
        # Effective characteristic head if the pocket closes within dt.
        for node in free:
            free[node] = resistance[node] * (free[node] - pockets[node] / step)
        free.update(sources)
        trial = dict(free)
        for node, coeff in demand.items():
            h = free[node] - z[node]
            if h > 0:
                b = resistance[node] * coeff * _fraction(time, closing.get(node))
                trial[node] = z[node] + (2 * h / (b + sqrt(b * b + 4 * h))) ** 2
        next_pockets = {}
        for uid, arms in devices.items():
            if len(arms) > 1:
                center = arms[0][1]
                heads[center], qs, void = _junction(
                    [(a, k) for a, b, k, i in arms],
                    center,
                    free,
                    resistance,
                    vapor,
                    pockets[center] / step,
                )
                next_pockets[center] = step * void
                for (a, _, k, i), q in zip(arms, qs):
                    rates[i] = q
                    trial[a] = free[a] - resistance[a] * q if k else heads[center]
                continue
            a, b, r, i = arms[0]
            ratio = _fraction(time, events.get(uid))
            pump = members[uid]["category"] == "IfcPump"
            gain = 0.0
            if pump:
                curve = members[uid]["pump"]
                gain = curve["shut"] * ratio**2
                r += (curve["shut"] - curve["head"]) / (0.001 * curve["rated"]) ** 2
            elif uid in events:
                if ratio <= 1e-9:
                    rates[i] = 0.0
                    continue
                d = edges[i][3]
                r += (ratio**-2 - 1) / (2 * G * (pi * d * d / 4) ** 2)
            if not r:
                # Lossless coupling. Keep any common void on the higher side.
                total = resistance[a] + resistance[b]
                if not total:
                    raise ValueError("deviceNode")
                q = (free[a] - free[b]) / total
                if free[a] - resistance[a] * q < max(vapor[a], vapor[b]):
                    if vapor[a] >= vapor[b] and resistance[b]:
                        q = (vapor[a] - free[b]) / resistance[b]
                    elif vapor[b] >= vapor[a] and resistance[a]:
                        q = (free[a] - vapor[b]) / resistance[a]
                    else:
                        raise ValueError("deviceNode")
            else:
                q = _device_flow(a, b, r, gain, pump, free, resistance, vapor)
            rates[i] = q
            trial[a], trial[b] = (
                free[a] - resistance[a] * q,
                free[b] + resistance[b] * q,
            )
        for node, device in guards.items():
            pa = (free[node] - z[node]) * 1e5 / BAR
            trial[node] = z[node] + BAR / 1e5 * device.step(pa, resistance[node] * 1e5 / BAR)
        for node, h in trial.items():
            heads[node] = max(vapor[node], h)
            next_pockets[node] = (heads[node] - h) * step / resistance[node] if resistance[node] else 0.0
        collapsed = {node for node, v in next_pockets.items() if pockets[node] > 0 and not v}
        pockets.update(next_pockets)
        for pipe in pipes:
            pipe.apply(heads)
        return collapsed

    trace = []
    envelope = {
        key: dict(
            low=float("inf"),
            high=-float("inf"),
            peakFlow=0.0,
            vaporPeakL=0.0,
            vaporEndL=0.0,
            collapses=0,
            voidFraction=0.0,
        )
        for key in members
    }
    stride = max(1, ceil(steps / min(samples, max(1, 50000 // len(edges)))))

    edge_collapses = defaultdict(int)

    def record(uid, index, pressures, q1, q2, pipe=None):
        row = envelope[uid]
        lo, hi = min(pressures), max(pressures)
        if not all(isfinite(x) and abs(x) < 1e8 for x in (lo, hi, q1, q2)):
            raise ValueError("unstable")
        if lo < row["low"]:
            row.update(low=lo, lowAt=time)
        if hi > row["high"]:
            row.update(high=hi, highAt=time)
        row["peakFlow"] = max(row["peakFlow"], abs(q1) * 1000, abs(q2) * 1000)
        volume = sum(pockets[node] for node in by_edge[index])
        count = sum(node in collapsed for node in by_edge[index])
        for node in by_edge[index]:
            row["voidFraction"] = max(row["voidFraction"], pockets[node] / cell_size[node])
        if pipe:
            volume += sum(pipe.volume)
            count += pipe.collapses
            row["voidFraction"] = max(row["voidFraction"], max(pipe.volume) / pipe.cell_volume)
        liters = volume * 1000
        totals[uid] += liters
        edge_collapses[index] += count
        row["collapses"] += count
        if count:
            row["lastCollapseAt"] = time
        if n % stride == 0 or n == steps:
            trace.append(
                (
                    time,
                    uid,
                    index,
                    pressures[0],
                    pressures[-1],
                    lo,
                    hi,
                    q1 * 1000,
                    q2 * 1000,
                    liters,
                    edge_collapses[index],
                )
            )

    for n in range(steps + 1):
        time = step * n
        collapsed = advance(time) if n else set()
        totals = defaultdict(float)
        for i, p in enumerate(pipes):
            slope = (z[p.b] - z[p.a]) / p.n
            ps = [(h - z[p.a] - j * slope) / BAR for j, h in enumerate(p.h)]
            record(p.uid, i, ps, p.q[0], p.q[-1], p)
        for uid, arms in devices.items():
            for a, b, k, i in arms:
                record(
                    uid,
                    i,
                    [(heads[a] - z[a]) / BAR, (heads[b] - z[b]) / BAR],
                    rates[i],
                    rates[i],
                )
        for uid, volume in totals.items():
            row = envelope[uid]
            row["vaporEndL"] = volume
            if volume > row["vaporPeakL"]:
                row.setdefault("vaporStart", time)
                row.update(vaporPeakL=volume, vaporPeakAt=time)
    for uid, row in envelope.items():
        if not isfinite(row["low"]):
            raise ValueError("ports")
    return dict(
        protections=[g.summary() for g in guards.values()],
        rows=envelope,
        trace=trace,
        step=step,
        steps=steps,
        stride=stride,
        sourceCount=len(sources),
        vaporBar=vapor_bar,
    )
