"""Steady water networks. SI inside the solver. UI boundaries in mm, L/s and bar."""

from collections import defaultdict
from math import acos, copysign, dist, isfinite, log10, pi, sin, sqrt

from .cad_design import pump_curve, stack_capacity, stack_size
from .cad_mep import _closest

G = 9.80665
RHO = 998.2
NU = 1.004e-6
BAR = 1e5 / (RHO * G)


def friction(re, relative):
    """Darcy factor, laminar and Swamee–Jain, blended through transition."""
    if re <= 0:
        return 0.0
    if re <= 2300:
        return 64 / re
    turbulent = 0.25 / log10(relative / 3.7 + 5.74 / re**0.9) ** 2
    blend = min(1.0, (re - 2300) / 1700)
    return (1 - blend) * 64 / re + blend * turbulent


def loss(q, diameter, length, roughness, k):
    """Signed piezometric head drop in metres."""
    v = abs(q) * 4 / (pi * diameter**2)
    f = friction(v * diameter / NU, roughness / diameter)
    return copysign((f * length / diameter + k) * v * v / (2 * G), q)


def manning(diameter, slope, n, fill):
    """Normal flow and velocity of the circular wetted segment at y/D = fill."""
    angle = 2 * acos(1 - 2 * fill)
    area = diameter**2 * (angle - sin(angle)) / 8
    velocity = (area / (diameter * angle / 2)) ** (2 / 3) * sqrt(slope) / n
    return area * velocity, velocity


def _number(value, low, high):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError("input")
    return value


def _graph(members, links, gravity, state=None):
    """Split at actual paired taps. Crossings without port pairs stay separate."""
    contacts = defaultdict(list)
    for i, (a, b, p, q) in enumerate(links):
        contacts[a].append((i, p))
        contacts[b].append((i, q))
    parent, elevation, boundaries, edges = {}, {}, [], []

    def root(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def point(node, p):
        parent[node] = node
        elevation[node] = p[2]

    def join(node, key):
        if key in parent:
            parent[root(key)] = root(node)
        else:
            parent[key] = node

    bores = {}
    for uid, item in members.items():
        if item["category"] != "IfcPipeSegment":
            continue
        c = item["water"]
        d = _number(c.get("bore"), 0.1, item["widthMm"] + 0.001) / 1000
        path = item["points"]
        if len(path) < 2 or item["kind"] != "path":
            raise ValueError("geometry")
        taps = defaultdict(list)
        for key, p in contacts[uid]:
            i = min(
                range(len(path) - 1),
                key=lambda j: dist(p, _closest(p, path[j], path[j + 1])),
            )
            taps[i].append(p)
            bores[key] = d
        for site in item.get("surgeSites", ()):
            if any(dist(site, p) < 0.15 for _, p in contacts[uid]):
                raise ValueError("protectSpace")
            taps[0].append(site)
        nodes = []
        for i, (a, b) in enumerate(zip(path, path[1:])):
            for p in [a, *sorted(taps[i], key=lambda p: dist(a, p)), b]:
                if not nodes or dist(nodes[-1], p) > 1e-5:
                    nodes.append(p)
        if len(nodes) < 2:
            raise ValueError("geometry")
        local_k = defaultdict(float)
        for site, value in item.get("bendK", ()):
            index = min(range(1,len(nodes)),key=lambda i: dist(nodes[i],site))
            if dist(nodes[index],site) > 1e-5:
                raise ValueError("geometry")
            local_k[index] += _number(value,0,10000)
        for i, p in enumerate(nodes):
            point((uid, i), p)
            if i:
                edges.append(((uid, i - 1), (uid, i), uid, d, dist(nodes[i - 1], p), local_k[i]))
        if state is not None:
            for site in item.get("surgeSites", ()):
                fraction = dist(path[0], site) / dist(*path)
                state.setdefault("sites", {})[uid, round(fraction, 9)] = (uid, nodes.index(site))
        for key, p in contacts[uid]:
            join((uid, min(range(len(nodes)), key=lambda i: dist(nodes[i], p))), key)
        for end, i in (("start", 0), ("end", len(nodes) - 1)):
            if c.get(end):
                boundaries.append(((uid, i), *c[end]))
    for uid, item in members.items():
        if item["category"] == "IfcPipeSegment":
            continue
        ports = contacts[uid]
        if not ports or len(ports) < len(item["ports"]) or any(i not in bores for i, _ in ports):
            raise ValueError("ports")
        if item["category"] == "IfcPump":
            if gravity or len(ports) != 2 or len(item["ports"]) != 2:
                raise ValueError("pump")
            if not isinstance(item.get("pump"), dict):
                raise ValueError("pump")
            ports.sort(key=lambda pair: dist(pair[1], item["ports"][0]))
            if dist(ports[0][1], ports[1][1]) < 1e-5:
                raise ValueError("ports")
            if (item.get("pump") or {}).get("reverse"):
                ports.reverse()
        k = 0 if gravity else _number(item.get("k"), 0, 10000)
        if len(ports) == 1:
            if k:
                raise ValueError("ports")
            continue
        if len(ports) == 2:
            (a, _), (b, _) = ports
            edges.append((a, b, uid, min(bores[a], bores[b]), 0.0, k))
        else:
            point(uid, tuple(sum(p[i] for _, p in ports) / len(ports) for i in range(3)))
            for key, _ in ports:
                edges.append((key, uid, uid, bores[key], 0.0, k))
    if state is not None and not gravity:
        state["owners"] = {root(node): node[0] for node, _, _ in boundaries}
    return (
        [(root(a), root(b), *rest) for a, b, *rest in edges],
        elevation,
        [(root(node), kind, value) for node, kind, value in boundaries],
    )


def _balance(edges, boundaries, gravity, drop, z, blocked):
    """Accumulate demands on a spanning tree, then balance fundamental loops."""
    graph = defaultdict(list)
    for i, (a, b, *_) in enumerate(edges):
        if i in blocked:
            continue
        graph[a].append((b, i, 1))
        graph[b].append((a, i, -1))
    loads = defaultdict(float)
    sources, assigned = [], set()
    for node, kind, value in boundaries:
        if node in assigned:
            raise ValueError("boundary")
        assigned.add(node)
        if kind == ("OUTLET" if gravity else "SOURCE"):
            sources.append((node, _number(value, 0, 1000)))
        elif kind == "FLOW":
            loads[node] += _number(value, 0.000001, 1e6) * 0.001
        elif kind != "CLOSED":
            raise ValueError("boundary")
    if not sources or (gravity and len(sources) != 1):
        raise ValueError("source")
    if not blocked and any(len(adj) == 1 and node not in assigned for node, adj in graph.items()):
        raise ValueError("open")
    if not loads and len(sources) == 1:
        raise ValueError("flow")
    # A forest rooted at fixed piezometric heads. A chord joining two
    # different trees imposes the head difference between their reservoirs.
    fixed = {node: p * BAR + z[node] for node, p in sources}
    order, parents, tree = list(fixed), dict.fromkeys(fixed), set()
    if len(fixed) > 1 and not blocked:
        seen = {order[0]}
        pending = list(seen)
        for node in pending:
            for nxt, *_ in graph[node]:
                if nxt not in seen:
                    seen.add(nxt)
                    pending.append(nxt)
        if len(seen) != len(graph):
            raise ValueError("ports")
    for node in order:
        for nxt, i, sign in graph[node]:
            if nxt not in parents:
                parents[nxt] = (node, i, sign)
                tree.add(i)
                order.append(nxt)
    if len(order) != len(graph):
        raise ValueError("ports")
    flows = [0.0] * len(edges)
    for node in reversed(order[len(fixed) :]):
        prev, i, sign = parents[node]
        flows[i] = sign * loads[node] * (-1 if gravity else 1)
        loads[prev] += loads[node]

    cycles = []
    for i, (a, b, *_) in enumerate(edges):
        if i in tree or i in blocked:
            continue
        if gravity or len(cycles) >= 64:
            raise ValueError("loop")
        cycle = {i: 1}
        target = 0.0
        for node, orient in ((a, 1), (b, -1)):
            while parents[node]:
                node, j, sign = parents[node]
                cycle[j] = cycle.get(j, 0) + orient * sign
            target += orient * fixed[node]
        cycles.append(([(j, s) for j, s in cycle.items() if s], target))
    for _ in range(80):
        residual = 0.0
        for loop, target in cycles:

            def error(delta, loop=loop, target=target):
                return sum(s * drop(j, flows[j] + s * delta) for j, s in loop) - target

            imbalance = error(0.0)
            residual = max(residual, abs(imbalance))
            if abs(imbalance) < 1e-6:
                continue
            hi = max(1e-6, max(abs(flows[j]) for j, _ in loop))
            while (error(hi) < 0 or error(-hi) > 0) and hi < 1e5:
                hi *= 2
            lo = -hi
            for _ in range(40):
                mid = (lo + hi) / 2
                if error(mid) > 0:
                    hi = mid
                else:
                    lo = mid
            for j, s in loop:
                flows[j] += s * (lo + hi) / 2
        if residual < 1e-6:
            break
    else:
        raise ValueError("convergence")
    return flows, order, parents, fixed


def solve(members, links, *, state=None):
    pipes = [m for m in members.values() if m["category"] == "IfcPipeSegment"]
    if not pipes or any(not item.get("water") for item in pipes):
        raise ValueError("missing")
    modes = {p["water"]["mode"] for p in pipes}
    if len(modes) != 1 or not modes <= {"PRESSURE", "GRAVITY"}:
        raise ValueError("mixed")
    gravity = modes == {"GRAVITY"}
    edges, z, bounds = _graph(members, links, gravity, state)
    result = {uid: dict(flow=0.0, velocity=0.0, issues=set()) for uid in members}

    def passive(i, q):
        _, _, uid, d, length, k = edges[i]
        rough = _number(members[uid]["water"]["roughness"], 0, d * 100) / 1000 if length else 0.0
        return loss(q, d, length, rough, k)

    def drop(i, q):
        item = members[edges[i][2]]
        if item["category"] == "IfcPump":
            # Monotone continuation lets the loop solver bracket negative
            # trial flows. Validate the final operating point below.
            config = item["pump"]
            shut = pump_curve(config, 0)[0]
            return passive(i, q) - shut + (shut - config["head"]) * max(q * 1000 / config["rated"], 0) ** 2
        return passive(i, q)

    pumps = [i for i, e in enumerate(edges) if members[e[2]]["category"] == "IfcPump"]
    blocked = set()
    for _ in range(2 * len(pumps) + 2):
        flows, order, parents, fixed = _balance(edges, bounds, gravity, drop, z, blocked)
        head = dict(fixed)
        if gravity:
            break
        for node in order[len(fixed) :]:
            prev, i, sign = parents[node]
            head[node] = head[prev] - sign * drop(i, flows[i])
        # Close the ideal check valve on a back-fed pump. Recheck the
        # blocked pumps after redistribution, including pumps on chords.
        reverse = [i for i in pumps if flows[i] < -1e-11]
        if reverse:
            if len(fixed) == 1:
                raise ValueError("reversePump")
            blocked.add(reverse[0])
            continue
        reopen = next(
            (i for i in blocked if head[edges[i][0]] - drop(i, 0) > head[edges[i][1]] + 1e-6),
            None,
        )
        if reopen is None:
            break
        blocked.remove(reopen)
    else:
        raise ValueError("convergence")
    if not gravity:
        for i in pumps:
            uid = edges[i][2]
            flows[i] = max(0.0, flows[i])
            gain, power = pump_curve(members[uid].get("pump"), flows[i] * 1000)
            result[uid].update(gain=gain, power=power)
            if not flows[i]:
                result[uid]["issues"].add("noFlow")
        if state is not None:
            state.update(edges=edges, z=z, head=head, flows=flows, sources=fixed, bounds=bounds)
    for i, (a, b, uid, d, length, k) in enumerate(edges):
        c = members[uid].get("water")
        row = result[uid]
        q = abs(flows[i])
        row["flow"] = max(row["flow"], q * 1000)
        if not gravity:
            v = q * 4 / (pi * d * d)
            row["velocity"] = max(row["velocity"], v)
            # Tee arms carry different flows. Report the largest arm loss.
            h = abs(passive(i, q))
            if length:
                # The isolated-reach tool requires one uninterrupted edge.
                if "inletBar" in row:
                    row["branched"] = True
                inlet, outlet = (a, b) if flows[i] > 0 else (b, a)
                row.update(
                    inletBar=(head[inlet] - z[inlet]) / BAR,
                    rise=z[outlet] - z[inlet],
                    length=length,
                )
            row["loss"] = row.get("loss", 0.0) + h if length else max(h, row.get("loss", 0.0))
            row["bar"] = min(
                row.get("bar", float("inf")),
                (head[a] - z[a]) / BAR,
                (head[b] - z[b]) / BAR,
            )
            if row["bar"] < (c["minimumBar"] if length else 0.0):
                row["issues"].add("pressure")
            if length and v > c["maxSpeed"]:
                row["issues"].add("fast")
            if length and 2300 <= v * d / NU < 4000:
                row["issues"].add("transition")
            continue
        fall = (z[a] - z[b]) * (1 if flows[i] > 0 else -1)
        if not q:
            row["issues"].add("noFlow")
            continue
        if not length:
            if fall < -1e-5:
                row["issues"].add("uphill")
            continue
        horizontal = sqrt(max(0.0, length**2 - fall**2))
        if fall <= 0:
            row["issues"].add("uphill")
            continue
        if horizontal <= 1e-5:
            if any(dist(p[:2], members[uid]["points"][0][:2]) > 1e-5 for p in members[uid]["points"]):
                row["issues"].add("vertical")
                continue
            fraction = c.get("stackFraction", 0.25)
            try:
                od, bore = stack_size(row["flow"], fraction, c.get("minimumOD", 110))
                row.update(stackOD=od, stackBore=bore)
            except ValueError as exc:
                row["issues"].add(str(exc))
                row.pop("stackOD", None)
                row.pop("stackBore", None)
            row["capacity"] = stack_capacity(d * 1000, fraction)
            if row["capacity"] < row["flow"] or members[uid]["widthMm"] + 0.01 < c.get("minimumOD", 110):
                row["issues"].add("stackSmall")
            continue
        slope = fall / horizontal
        n = _number(c["manning"], 0.005, 0.1)
        limit = _number(c["fill"], 10, 90) / 100
        capacity, v = manning(d, slope, n, limit)
        row["capacity"] = min(row.get("capacity", float("inf")), capacity * 1000)
        row["grade"] = min(row.get("grade", float("inf")), slope * 100)
        if slope * 100 + 1e-4 < c["minimumGrade"]:
            row["issues"].add("grade")
        if capacity < q:
            row["issues"].add("capacity")
            continue
        lo, hi = 0.0, limit
        for _ in range(32):
            mid = (lo + hi) / 2
            value, v = manning(d, slope, n, mid)
            if value > q:
                hi = mid
            else:
                lo = mid
        # Normal depth implies friction slope equal to bed slope. Additional
        # local losses are an energy requirement, not a backwater solution.
        row["loss"] = row.get("loss", 0.) + fall + k*v*v/(2*G)
        row["velocity"] = max(row["velocity"], v)
        row["fill"] = max(row.get("fill", 0.0), hi * 100)
        if v < c["minSpeed"]:
            row["issues"].add("slow")
        if v > c["maxSpeed"]:
            row["issues"].add("fast")
    for row in result.values():
        if gravity and ("fill" not in row or row["issues"] & {"uphill","capacity","vertical","noFlow"}):
            row.pop("velocity",None)
            row.pop("loss",None)
        row["issues"] = sorted(row["issues"])
    return result
