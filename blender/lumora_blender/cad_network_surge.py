"""Unsteady flow on the connected pressure graph. SI internally, gauge pressures in bar.

Each reach transports two characteristics; all end conditions at a given time
are solved together before any reach advances. Short devices are lumped.
"""

from collections import defaultdict
from math import ceil, floor, isfinite, pi, sqrt
from .cad_hydraulics import BAR, G, NU, friction, solve


def _flow(head, b, r):
    """Invert head = b Q + r Q |Q| without cancellation near Q = 0."""
    return 2 * head / (b + sqrt(b * b + 4 * r * abs(head)))


class Reach:
    def __init__(self, edge, start, end, flow, roughness, wave, step):
        self.a, self.b, self.uid, self.d, length, _ = edge
        self.area = pi * self.d**2 / 4
        self.impedance = wave / (G * self.area)
        self.relative = roughness / self.d
        self.n = max(1, floor(length / (wave * step) + 1e-10))
        self.courant = min(1.0, wave * step * self.n / length)
        self.resistance = wave * step / (2 * G * self.d * self.area**2)
        self.h = [start + (end - start) * i / self.n for i in range(self.n + 1)]
        self.q = [flow] * (self.n + 1)

    def incoming(self):
        # Interpolate at the foot of each characteristic. The friction distance
        # is a*dt (not dx), so steady flow remains stationary when CFL < 1.
        b, c, n = self.impedance, self.courant, self.n
        plus, minus = [], []
        for h, q in zip(self.h, self.q):
            f = friction(abs(q) * self.d / (self.area * NU), self.relative)
            term = b * q - f * self.resistance * q * abs(q)
            plus.append(h + term)
            minus.append(h - term)
        for i in range(1, n):
            p = plus[i] + c * (plus[i - 1] - plus[i])
            m = minus[i] + c * (minus[i + 1] - minus[i])
            self.h[i] = (p + m) / 2
            self.q[i] = (p - m) / (2 * b)
        self.left = minus[0] + c * (minus[1] - minus[0])
        self.right = plus[n] + c * (plus[n - 1] - plus[n])

    def apply(self, heads):
        self.h[0], self.h[-1] = heads[self.a], heads[self.b]
        self.q[0] = (self.h[0] - self.left) / self.impedance
        self.q[-1] = (self.right - self.h[-1]) / self.impedance


def _fraction(time, event):
    if not event or time < event[0]:
        return 1.0
    return max(0.0, 1 - (time - event[0]) / event[1]) if event[1] else 0.0


def _junction(arms, free, resistance, heads):
    """One common head at a multi-port fitting. K is per arm."""
    lo = min(free[node] for node, _ in arms)
    hi = max(free[node] for node, _ in arms)
    for _ in range(44):
        mid = (lo + hi) / 2
        if hi - lo < 1e-10:
            break
        if sum(_flow(free[node] - mid, resistance[node], k) for node, k in arms) > 0:
            lo = mid
        else:
            hi = mid
    center = (lo + hi) / 2
    flows = []
    for node, k in arms:
        q = _flow(free[node] - center, resistance[node], k)
        heads[node] = free[node] - resistance[node] * q
        flows.append(q)
    return center, flows


def simulate(members, links, events, wave, duration, samples=300):
    """events maps member IDs to (start s, ramp s). A pipe event closes its demand."""
    if not (10 <= wave <= 3000 and 0.0001 <= duration <= 120 and 1 <= samples <= 10000):
        raise ValueError("input")
    if not events or any(
        k not in members or not (0 <= delay < duration and 0 <= ramp <= duration - delay + 1e-7)
        for k, (delay, ramp) in events.items()
    ):
        raise ValueError("event")
    state = {}
    solve(members, links, state=state)
    if not state:
        raise ValueError("pressureOnly")
    edges, z, initial, flows = (state[k] for k in ("edges", "z", "head", "flows"))
    source = state["source"]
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
            pipes.append(reach)
            for node in (a, b):
                conductance[node] += 1 / reach.impedance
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
    resistance[source] = 0.0
    heads = dict(initial)
    rates = list(flows)
    trace = []
    envelope = {key: dict(low=float("inf"), high=-float("inf"), peakFlow=0.0) for key in members}
    stride = max(1, ceil(steps / min(samples, max(1, 50000 // len(edges)))))

    def record(uid, index, pressures, q1, q2):
        row = envelope[uid]
        lo, hi = min(pressures), max(pressures)
        if not all(isfinite(x) and abs(x) < 1e8 for x in (lo, hi, q1, q2)):
            raise ValueError("unstable")
        if lo < row["low"]:
            row.update(low=lo, lowAt=time)
        if hi > row["high"]:
            row.update(high=hi, highAt=time)
        row["peakFlow"] = max(row["peakFlow"], abs(q1) * 1000, abs(q2) * 1000)
        if n % stride == 0 or n == steps:
            trace.append((time, uid, index, pressures[0], pressures[-1], lo, hi, q1 * 1000, q2 * 1000))

    for n in range(steps + 1):
        time = step * n
        if n:
            free = defaultdict(float)
            for pipe in pipes:
                pipe.incoming()
                free[pipe.a] += pipe.left / pipe.impedance
                free[pipe.b] += pipe.right / pipe.impedance
            for node in free:
                free[node] *= resistance[node]
            free[source] = initial[source]
            heads.update(free)
            for node, coeff in demand.items():
                h = free[node] - z[node]
                if h > 0:
                    b = resistance[node] * coeff * _fraction(time, closing.get(node))
                    heads[node] = z[node] + (2 * h / (b + sqrt(b * b + 4 * h))) ** 2
            for uid, arms in devices.items():
                if len(arms) > 1:
                    center, qs = _junction([(a, k) for a, b, k, i in arms], free, resistance, heads)
                    heads[arms[0][1]] = center
                    for arm, q in zip(arms, qs):
                        rates[arm[3]] = q
                    continue
                a, b, r, i = arms[0]
                delta = free[a] - free[b]
                impedance = resistance[a] + resistance[b]
                ratio = _fraction(time, events.get(uid))
                if members[uid]["category"] == "IfcPump":
                    pump = members[uid]["pump"]
                    # Affinity law H(s,Q)=s²H0-rQ². Ideal non-return valve.
                    delta += pump["shut"] * ratio**2
                    r += (pump["shut"] - pump["head"]) / (0.001 * pump["rated"]) ** 2
                    q = _flow(max(0.0, delta), impedance, r)
                elif uid in events:
                    d = edges[i][3]
                    # Linear opening area. K_open remains in the steady model.
                    if ratio <= 1e-9:
                        q = 0.0
                    else:
                        r += (ratio**-2 - 1) / (2 * G * (pi * d * d / 4) ** 2)
                        q = _flow(delta, impedance, r)
                else:
                    q = _flow(delta, impedance, r)
                rates[i] = q
                heads[a], heads[b] = free[a] - resistance[a] * q, free[b] + resistance[b] * q
            for pipe in pipes:
                pipe.apply(heads)
        for i, p in enumerate(pipes):
            slope = (z[p.b] - z[p.a]) / p.n
            ps = [(h - z[p.a] - j * slope) / BAR for j, h in enumerate(p.h)]
            record(p.uid, i, ps, p.q[0], p.q[-1])
        for uid, arms in devices.items():
            for a, b, k, i in arms:
                record(uid, i, [(heads[a] - z[a]) / BAR, (heads[b] - z[b]) / BAR], rates[i], rates[i])
    for uid, row in envelope.items():
        if not isfinite(row["low"]):
            raise ValueError("ports")
    return dict(rows=envelope, trace=trace, step=step, steps=steps, stride=stride)
