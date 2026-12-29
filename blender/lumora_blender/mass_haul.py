"""Mass haul between section midpoints. Integer micro-m³ in bank, USD per loose m³·km."""

import heapq
import math

SCALE = 1_000_000
MAX_SPANS = 500


def number(value, limit=1e7):
    if type(value) not in (int, float) or not 0 <= value <= limit:
        raise ValueError("Valor de masas no válido")
    return value


def _transport(supply, routes):
    """Minimum cost flow by successive shortest paths with residual arcs and potentials."""
    n = len(supply)
    source, sink = n, n + 1
    graph = [[] for _ in range(n + 2)]

    def add(a, b, cap, price):
        edge = [b, cap, price, len(graph[b])]
        graph[a].append(edge)
        graph[b].append([a, 0, -price, len(graph[a]) - 1])
        return edge

    flows = [add(a, b, cap, round(cost * 10**10)) for a, b, cap, cost in routes]
    balances = [add(source, i, v, 0) if v > 0 else add(i, sink, -v, 0) for i, v in enumerate(supply)]
    potential = [0] * len(graph)
    while True:
        dist = [math.inf] * len(graph)
        prev = [None] * len(graph)
        dist[source] = 0
        queue = [(0, source)]
        while queue:
            d, u = heapq.heappop(queue)
            if dist[u] != d:
                continue
            for edge in graph[u]:
                v, cap, price, _ = edge
                if cap:
                    alt = d + price + potential[u] - potential[v]
                    if alt < dist[v]:
                        dist[v], prev[v] = alt, (u, edge)
                        heapq.heappush(queue, (alt, v))
        if prev[sink] is None:
            break
        for v, d in enumerate(dist):
            if d != math.inf:
                potential[v] += d
        path = []
        v = sink
        while v != source:
            u, edge = prev[v]
            path.append(edge)
            v = u
        delta = min(e[1] for e in path)
        for edge in path:
            edge[1] -= delta
            graph[edge[0]][edge[3]][1] += delta
    return [r[2] - e[1] for r, e in zip(routes, flows)], [e[1] for e in balances]


def solve(intervals, config):
    """One continuous region, one reusable soil. Never span gaps or infer missing ground."""
    if not isinstance(config, dict):
        raise ValueError("Configura las masas")
    region = config.get("region")
    rows = [r for r in intervals if r["region"] == region]
    n = len(rows)
    if not 1 <= n <= MAX_SPANS:
        raise ValueError(f"Selecciona una región de 1 a {MAX_SPANS} tramos")
    if any(
        "cut" not in r
        or "fill" not in r
        or r["start"] >= r["end"]
        or (i and (rows[i - 1]["end"] != r["start"] or rows[i - 1]["index"] + 1 != r["index"]))
        for i, r in enumerate(rows)
    ):
        raise ValueError("Región incompleta. Revisa el terreno, las secciones o los solapes.")
    swell = number(config["swell"], 1000)
    ratio = number(config["ratio"], 10)
    if ratio < 0.0001:
        raise ValueError("Revisa la relación compactado / banco")
    factor = 1 + swell / 100
    rate = number(config["rate"])
    cut_rate, fill_rate = number(config["cutRate"]), number(config["fillRate"])
    supply, parts, centers = [], [], []
    balance = 0
    for r in rows:
        cut, fill = number(r["cut"], 1e12), number(r["fill"], 1e12)
        net = round(cut * SCALE) - round(fill / ratio * SCALE)
        balance += net
        supply.append(net)
        centers.append((r["start"] + r["end"]) / 2)
        parts.append(
            dict(
                start=r["start"],
                end=r["end"],
                cut=cut,
                fill=fill,
                balance=balance / SCALE,
                bankFill=fill / ratio,
                cost=cut * cut_rate + fill * fill_rate,
            )
        )
    # External node balances disposal and borrowing. Nonnegative costs allow
    # replacement of very expensive hauls by an independent dump and supply.
    supply.append(-balance)
    routes, desc = [], []
    max_flow = sum(v for v in supply if v > 0)

    def arc(a, b, name, km, price, capacity, kind, fee=0):
        routes.append((a, b, capacity, km * factor * price + fee))
        desc.append(dict(source=a, target=b, name=name, km=km, rate=price, fee=fee, kind=kind))

    if type(config.get("axis", True)) is not bool:
        raise ValueError("Revisa el acceso por el eje")
    if config.get("axis", True):
        for i in range(1, n):
            km = (centers[i] - centers[i - 1]) / 1000
            for a, b in ((i - 1, i), (i, i - 1)):
                arc(a, b, "Eje", km, rate, max_flow, "axis")
    options = config.get("links", [])
    if not isinstance(options, list) or len(options) > 500:
        raise ValueError("Revisa los accesos")
    names = set()
    for option in options:
        if not isinstance(option, dict):
            raise ValueError("Acceso inválido")
        a, name, kind = option["at"], option["name"], option["kind"]
        if (
            type(a) is not int
            or not 0 <= a < n
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 60
            or not name.isprintable()
            or name.strip().casefold() in names
        ):
            raise ValueError("Revisa el tramo y usa nombres únicos")
        names.add(name.strip().casefold())
        km = number(option["km"], 100000)
        price = number(option["rate"])
        cap = round(number(option["capacity"], 1e10) * SCALE)
        if kind == "route":
            b = option["to"]
            if type(b) is not int or not 0 <= b < n or a == b or not km:
                raise ValueError("Revisa origen, destino y distancia de la ruta")
            arc(a, b, name.strip(), km, price, cap, kind)
        elif kind in ("borrow", "dump"):
            u, v = (n, a) if kind == "borrow" else (a, n)
            arc(u, v, name.strip(), km, price, cap, kind, number(option["fee"]))
        else:
            raise ValueError("Tipo de acceso desconocido")
    flows, remaining = _transport(supply, routes)
    moves = []
    for d, amount in zip(desc, flows):
        if not amount:
            continue
        owner = d["target"] if d["source"] == n else d["source"]
        bank = amount / SCALE
        haul = bank * factor * d["km"]
        cost = haul * d["rate"] + bank * d["fee"]
        parts[owner]["cost"] += cost
        moves.append(dict(d, owner=owner, bank=bank, haul=haul, cost=cost))
    for i, p in enumerate(parts):
        p["pending"] = remaining[i] / SCALE * (1 if supply[i] > 0 else -1)
    return dict(
        region=region,
        parts=parts,
        moves=moves,
        config=config,
        complete=not any(remaining),
        borrow=sum(d["bank"] for d in moves if d["kind"] == "borrow"),
        dump=sum(d["bank"] for d in moves if d["kind"] == "dump"),
        haul=sum(d["haul"] for d in moves),
        cost=sum(p["cost"] for p in parts),
    )


def packet(intervals, config, drawing, key, revision, signature, terrain):
    return dict(
        solve(intervals, config),
        schema="Lumora.Mass.1",
        drawing=drawing,
        corridor=key,
        revision=revision,
        hash=signature,
        terrain=terrain,
    )
