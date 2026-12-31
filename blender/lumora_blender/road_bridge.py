"""Preliminary bridge search, two-way inlet storage and event sediment budget (SI)."""

import math

from .road_grade import check


def validate(r, fields):
    s = r["search"]
    check(r["bridge"] and isinstance(s, dict), "Activa el puente antes de optimizar.")
    fields(
        s,
        dict(
            sizes=(1, 5),
            increment=(0.1, 100),
            maxPiers=(0, 4),
            diameter=(0.2, 6),
            maxBay=(1, 500),
            deckRate=(0.01, 1e8),
            pierCost=(0.01, 1e9),
            pool=(1, 1e6),
            d50=(0.2, 100),
            load=(0, 100),
            porosity=(0.1, 0.7),
            reach=(1, 1000),
            erodible=(0, 100),
            degradation=(0, 50),
            scourLimit=(0.01, 100),
        ),
    )
    check(all(type(s[k]) is int for k in ("sizes", "maxPiers")), "Indica cantidades enteras.")


def layouts(r, dx, pks):
    s = r["search"]
    shell = r.get("shell", {})
    for variant in range(shell.get("pierSteps", 0) + 1):
        d = s["diameter"] + variant * shell.get("pierStep", 0)
        for i in range(s["sizes"]):
            span = r["span"] + i * s["increment"]
            if span >= 2 * r["across"] * dx or any(abs(pk - r["pk"]) <= span / 2 for pk in pks):
                continue
            for count in range(int(variant > 0), s["maxPiers"] + 1):
                bay = (span - d * count) / (count + 1)
                if dx <= bay <= s["maxBay"]:
                    offsets = [-span / 2 + bay * (j + 1) + (j + 0.5) * d for j in range(count)]
                    yield dict(
                        span=span,
                        bay=bay,
                        offsets=offsets,
                        diameter=d,
                        cost=s["deckRate"] * span + s["pierCost"] * count * (d / s["diameter"]) ** 2,
                    )


def aperture(layout, t, dx):
    left, right = t - dx / 2, t + dx / 2
    half, radius = layout["span"] / 2, layout["diameter"] / 2
    clear = min(right, half) - max(left, -half)
    for c in layout["offsets"]:
        clear -= max(0, min(right, c + radius) - max(left, c - radius))
    return max(0, min(1, clear / dx))


class Exchange:
    """All receiving pipes share the upstream thalweg. Advance simultaneously."""

    def __init__(self, cfg, bed, dx, pipes, inlets, streams):
        self.s = cfg["search"]
        self.cell = dx * dx
        self.at = min(
            (j for j in range(len(bed[0])) if abs((j - cfg["across"] + 0.5) * dx) <= cfg["width"] / 2),
            key=lambda j: bed[0, j],
        )
        self.z = float(bed[0, self.at])
        self.links = []
        for pipe, inlet in zip(pipes, inlets):
            if "supply" not in inlet:
                continue
            z0, z1 = (pt[2] for pt in pipe["path"])
            d = pipe["diameter"]
            area = math.pi * d**2 / 4 * pipe["count"] * (1 - inlet["blockage"] / 100)
            limit = self.s["pool"] * min(pipe["bury"], streams[inlet["pk"]]["head"])
            inlet.update(held=0.0, forward=0.0, reverse=0.0)
            self.links.append((inlet, z0, z1, area, d, limit))
        self.forward = self.reverse = self.spill = self.held = 0.0

    def advance(self, depth, i, dt):
        h = float(depth[0, self.at])
        pool = self.s["pool"]
        count = len(self.links)
        net = 0.0
        for inlet, z0, z1, area, d, limit in self.links:
            volume = inlet["held"] + inlet["supply"][i] * dt
            # A free outfall cannot draw against a fictitious negative tailwater.
            tail = max(z1, self.z + h)
            diff = z0 + volume / pool - tail
            sub = volume / pool if diff >= 0 else tail - z1
            q = min(inlet["capacity"], 0.62 * area * min(1, sub / d) * math.sqrt(19.62 * abs(diff)))
            available = volume if diff >= 0 else min(h, sub) * self.cell / count
            transfer = min(available, dt * q, abs(diff) / (1 / pool + count / self.cell))
            if diff < 0:
                self.reverse += transfer
                inlet["reverse"] += transfer
                transfer = -transfer
            else:
                self.forward += transfer
                inlet["forward"] += transfer
            net += transfer
            lost = max(0, volume - transfer - limit)
            inlet["held"] = min(limit, volume - transfer)
            inlet["spill"] += lost
            self.spill += lost
        depth[0, self.at] = max(0, h + net / self.cell)

    def flush(self, values, interval):
        held = sum(a[0]["held"] for a in self.links)
        values[2] += self.spill / interval
        values[3] = (self.forward - self.reverse) / interval
        check(
            abs((values[0] - sum(values[1:4])) * interval - held + self.held) < 1e-5,
            "Revisa el volumen de los remansos.",
        )
        extra = [held, self.forward, self.reverse]
        self.held = held
        self.forward = self.reverse = self.spill = 0.0
        return extra


class BedBudget:
    """Mobile noncohesive layer, fixed hydraulic grid. Local pier scour is separate."""

    def __init__(self, s, layout, dx, opening, rough):
        self.s = s
        diameter = layout["diameter"]
        self.d = diameter
        self.scale = (layout["span"] - diameter * len(layout["offsets"])) * s["reach"] * (1 - s["porosity"])
        self.faces = []
        for j, a in enumerate(opening):
            if a <= 1e-9:
                continue
            t = (j - len(opening) / 2 + 0.5) * dx
            near = any(abs(t - c) <= dx + diameter / 2 for c in layout["offsets"])
            self.faces.append((j, float(a), float(rough[j]), near))
        self.dx = dx
        self.grain = s["d50"] / 1000
        self.factor = 8 * math.sqrt(1.65 * 9.81 * self.grain**3)
        self.incoming = self.export = self.erosion = self.deposit = self.local = 0.0

    def advance(self, gate, wet, dt):
        capacity = supply = 0.0
        for j, a, n, near in self.faces:
            flow = abs(float(gate[j]))
            supply += flow * self.dx * self.s["load"] / 2650
            h = float(wet[j])
            if h < 0.05 or flow == 0:
                continue
            v = flow / (a * h)
            theta = n**2 * v**2 / (h ** (1 / 3) * 1.65 * self.grain)
            capacity += self.factor * max(0, theta - 0.047) ** 1.5 * a * self.dx
            if near:
                fr = v / math.sqrt(9.81 * h)
                local = 2.2 * h * (self.d / h) ** 0.65 * fr**0.43
                self.local = max(self.local, min(local, (2.4 if fr <= 0.8 else 3) * self.d))
        self.incoming += supply * dt
        self.export = min(self.export + capacity * dt, self.incoming + self.s["erodible"] * self.scale)
        change = (self.export - self.incoming) / self.scale
        self.erosion = max(self.erosion, change)
        self.deposit = max(self.deposit, -change)

    def result(self):
        return dict(
            incoming=self.incoming,
            exported=self.export,
            bedChange=(self.incoming - self.export) / self.scale,
            erosion=self.erosion,
            deposit=self.deposit,
            local=self.local,
            scour=self.s["degradation"] + self.local + self.erosion,
        )


def score(layout, r, outcomes, deck):
    design = [a for a, c in zip(outcomes, r["cases"]) if c["design"]]
    scour = max(a["sediment"]["scour"] for a in design)
    deficit = max(
        [0.0]
        + [
            a["stage"] + a["sediment"]["deposit"] + r["beam"] + r["free"] - deck
            for a in design
            if a["reached"]
        ]
    )
    over = max(a["overtopped"] for a in design)
    spill = max(a["spill"] for a in design)
    edge = any(a["edge"] for a in design)
    excess = max(0, scour - r["search"]["scourLimit"])
    ok = not edge and max(deficit, excess, over, spill) <= 1e-5
    return dict(**layout, scour=scour, deficit=deficit, over=over, spill=spill, edge=edge, ok=ok)


def rank(row, limit):
    # Keep numerical noise out of otherwise identical alternatives.
    return (
        not row["ok"],
        not row.get("foundation", {}).get("ok", True),
        not row.get("structure", {}).get("ok", True),
        row["edge"],
        round(row["over"], 5),
        round(row["deficit"], 5),
        round(max(0, row["scour"] - limit), 5),
        round(row["spill"], 5),
        row["cost"],
    )
