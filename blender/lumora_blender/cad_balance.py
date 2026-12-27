"""Independent cross-check of one metric hydraulic graph from Revit. No bpy edits."""
import math
from . import cad_hydraulics as water, cad_balance_surge as transient


def _list(values, high):
    if not isinstance(values, list) or not 1 <= len(values) <= high:
        raise ValueError("input")
    return values


def _pipe(row, count):
    a, b = row["a"], row["b"]
    if any(type(i) is not int or not 0 <= i < count for i in (a, b)) or a == b:
        raise ValueError("ports")
    number = water._number
    d = number(row["bore"], .1, 100000) * .001
    rough = number(row["roughness"], 0, d * 100) * .001
    lengths = _list(row["lengths"], 9)
    rises = _list(row["rises"], 9)
    factors = _list(row["coefficients"], 9)
    if not len(lengths) == len(rises) == len(factors) or len(lengths) not in (1, 9):
        raise ValueError("geometry")
    for length, rise, factor in zip(lengths, rises, factors):
        number(length, .000001, 1e6)
        number(rise, -length, length)
        number(factor, 0, 30000)
    rate, price = row.get("rate"), row.get("elbow")
    cost = None
    elbows = len(lengths) // 2
    if rate is not None and (not elbows or price is not None):
        cost = number(rate, 0, 1e9) * sum(lengths[::2])
        if elbows:
            cost += elbows * number(price, 0, 1e9)
    return (a, b, d, rough, sum(lengths), sum(factors)), cost


def _drain(row, pipe, q):
    d = pipe[2]
    n = water._number(row["manning"], .005, .1)
    limit = water._number(row["fill"], 10, 90) / 100
    peak = loss = 0.
    capacity = math.inf
    for length, rise, k in zip(row["lengths"], row["rises"], row["coefficients"]):
        horizontal = math.sqrt(max(0., length**2 - rise**2))
        fall = -rise if q > 0 else rise
        if not q:
            return dict(issue="noFlow")
        if fall <= 0 or horizontal <= 1e-5:
            return dict(issue="grade")
        slope = fall / horizontal
        capacity = min(capacity, water.manning(d, slope, n, limit)[0])
        if capacity < abs(q):
            continue
        lo, hi = 0., limit
        for _ in range(40):
            mid = (lo + hi) / 2
            if water.manning(d, slope, n, mid)[0] < abs(q):
                lo = mid
            else:
                hi = mid
        v = water.manning(d, slope, n, hi)[1]
        peak = max(peak, v)
        loss += fall + k * v * v / (2 * water.G)
    if capacity < abs(q):
        return dict(capacity=capacity * 1000, issue="capacity")
    return dict(capacity=capacity * 1000, velocity=peak, loss=loss)


def calculate(data, history=None):
    nodes = _list(data["nodes"], 2001)
    pipes = _list(data["pipes"], 2000)
    if data["mode"] not in ("PRESSURE", "GRAVITY"):
        raise ValueError("mixed")
    gravity = data["mode"] == "GRAVITY"
    z = [water._number(n["z"], -1e6, 1e6) for n in nodes]
    bounds = [(i, node["kind"], node["value"]) for i, node in enumerate(nodes) if node["kind"] != "JOINT"]
    edges, costs = zip(*(_pipe(p, len(nodes)) for p in pipes))
    if len({v for e in edges for v in e[:2]}) != len(nodes):
        raise ValueError("ports")

    ends, motions = transient.controls(data)

    def drop(i, q):
        _, _, d, rough, length, k = edges[i]
        return water.loss(q, d, length, rough, k) + sum(dev.drop(q) for dev in ends[i] if dev)

    # Same mass and energy solver as the editable Blender pipe network.
    flows, order, parents, heads = water._balance(edges, bounds, gravity, drop, z, set())
    if not gravity:
        for node in order:
            if parents[node]:
                prev, i, sign = parents[node]
                heads[node] = heads[prev] - sign * drop(i, flows[i])
    bars = [None if gravity else (heads[i]-h)/water.BAR for i, h in enumerate(z)]
    rows = []
    residual = 0.
    for i, (pipe, q, cost) in enumerate(zip(edges, flows, costs)):
        row = dict(flow=q * 1000, cost=cost)
        if gravity:
            row.update(_drain(pipes[i], pipe, q))
        else:
            a, b, d, rough, _, _ = pipe
            residual = max(residual, abs(heads[a] - heads[b] - drop(i, q)))
            low = min(bars[a], bars[b])
            gain = valve = 0.
            for dev in ends[i]:
                if dev and dev.sign:
                    gain += abs(dev.drop(q, True))
                elif dev:
                    valve += abs(dev.drop(q))
            h = heads[a] - (ends[i][0].drop(q) if ends[i][0] else 0)
            low = min(low, (h-z[a])/water.BAR)
            elevation = z[a]
            for length, rise, k in zip(pipes[i]["lengths"], pipes[i]["rises"], pipes[i]["coefficients"]):
                h -= water.loss(q, d, length, rough, k)
                elevation += rise
                low = min(low, (h - elevation) / water.BAR)
            row.update(minBar=low, velocity=abs(q)*4/(math.pi*d*d),
                       loss=abs(water.loss(q,d,pipe[4],rough,pipe[5]))+valve, gain=gain, valveLoss=valve)
        rows.append(row)
    if residual > .00001:
        raise ValueError("convergence")
    surge = None
    if data.get("surge") is not None:
        surge = transient.simulate(data, edges, z, heads, flows, ends, motions, history)
    return dict(bars=bars, pipes=rows, cost=None if None in costs else sum(costs), surge=surge,
                minBar=None if gravity else min(row["minBar"] for row in rows), residual=residual)


# Reuse only the hydraulic solution, never scene obstacles or placement
# approvals. The complete wire input includes settings, line and catalog.
def _refined(data):
    import copy
    import hashlib
    import json
    key = hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode()).digest()
    if key not in _recent:
        result = calculate(data)
        if len(_recent)>=3:
            del _recent[next(iter(_recent))]
        _recent[key] = result
    return copy.deepcopy(_recent[key])


_recent = {}


def check(message, history=None):
    from .link import LinkError
    try:
        batch = message["batch"]
        advanced = (batch["network"].get("surge") or {}).get("separation", False)
        combined = (batch["network"].get("surge") or {}).get("combine", False)
        market = (batch["network"].get("surge") or {}).get("catalog") is not None
        config = batch["network"].get("surge") or {}
        coupled = config.get("lines") is not None or any(p.get("curve") is not None for p in config.get("catalog") or [])
        from .cad_relief_wave import dynamic
        versions = (("lumora-water/9",) if config.get("maxRefinements") is not None else ("lumora-water/8",) if config.get("convergencePct") is not None else ("lumora-water/7",) if dynamic(config) else ("lumora-water/6",) if coupled else ("lumora-water/5",) if market else ("lumora-water/4",) if combined else
                    ("lumora-water/3",) if advanced else ("lumora-water/1", "lumora-water/2"))
        if batch["format"] not in versions:
            raise ValueError("input")
        if batch["format"]=="lumora-water/9":
            if history is not None:
                return calculate(batch["network"], history)
            return _refined(batch["network"])
        return calculate(batch["network"])
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError) as exc:
        raise LinkError("WATER_INVALID") from exc
