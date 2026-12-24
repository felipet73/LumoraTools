"""Surge protection at point branches, in SI. UI pressure limits are gauge bar.

The liquid characteristic at a tap is H = F - R Q. Positive Q leaves the
main. Each device solves its own boundary condition at the new time level.
"""

from math import dist, isfinite, pi, sqrt

from .cad_hydraulics import BAR, RHO

KINDS = ("TANK", "RELIEF", "AIR")
DN = (15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300)
LITERS = (8, 12, 18, 24, 35, 50, 80, 100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 8000, 10000)
RT = 287.05 * 293.15
K = 1.4
CRITICAL = (2 / (K + 1)) ** (K / (K - 1))


def _area(diameter):
    return pi * (diameter * 0.001) ** 2 / 4


def air_flux(upstream, downstream):
    """Isentropic air mass flux [kg/s/m²] including sonic choking. Pa absolute."""
    if downstream >= upstream:
        return 0.0
    ratio = max(CRITICAL, downstream / upstream)
    return upstream * sqrt(2 * K / ((K - 1) * RT) * (ratio ** (2 / K) - ratio ** ((K + 1) / K)))


def _zero(lo, hi, residual):
    """Increasing residual with hard stops (empty vessel, closed valve)."""
    if residual(lo) >= 0:
        return lo
    if residual(hi) <= 0:
        return hi
    for _ in range(35):
        mid = (lo + hi) / 2
        if residual(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def locate(members, specs):
    """Create explicit internal graph nodes, never mutate the CAD geometry."""
    result = dict(members)
    if len(specs) > 48:
        raise ValueError("protectInput")
    for spec in specs:
        uid, fraction = spec["host"], spec["station"]
        part = result.get(uid)
        if (
            not part
            or part["category"] != "IfcPipeSegment"
            or len(part["points"]) != 2
            or not 0.02 <= fraction <= 0.98
        ):
            raise ValueError("protectHost")
        a, b = part["points"]
        point = tuple(x + (y - x) * fraction for x, y in zip(a, b))
        taps = part.get("surgeSites", [])
        if min(dist(point, v) for v in (a, b, *taps)) < 0.15:
            raise ValueError("protectSpace")
        result[uid] = dict(part, surgeSites=[*taps, point])
    return result


class Device:
    def __init__(self, spec, start, atmosphere, vapor, dt):
        self.spec = spec
        self.kind = spec["kind"]
        self.dt = dt
        self.atm = atmosphere * 1000
        self.pv = vapor * 1000
        self.gas = self.mass = self.air_volume = self.water = 0.0
        self.coef = self.exhaust = 0.0
        self.min_gas = self.max_gas = self.vessel = 0.0
        self.stats = dict(
            initialBar=start / 1e5,
            low=start / 1e5,
            high=start / 1e5,
            peakLps=0.0,
            dischargeL=0.0,
            peakAirL=0.0,
            airInKg=0.0,
            airOutKg=0.0,
        )
        self.in_need = self.out_need = self.in_l = self.out_l = 0.0
        if self.kind == "PROBE":
            return
        if self.kind not in KINDS or spec["dn"] not in DN or not 0.1 <= spec["cd"] <= 1:
            raise ValueError("protectInput")
        self.coef = spec["cd"] * _area(spec["dn"])
        if self.kind == "TANK":
            self.vessel = spec["liters"] * 0.001
            self.exponent = spec["exponent"]
            p0 = self.atm + spec["precharge"] * 1e5
            if (
                spec["liters"] not in LITERS
                or not 1 <= self.exponent <= 1.4
                or not self.atm <= p0 < start + self.atm
            ):
                raise ValueError("precharge")
            # Polytropic gas cushion throughout, including the initial fill.
            self.constant = p0 * self.vessel**self.exponent
            self.gas = (self.constant / (start + self.atm)) ** (1 / self.exponent)
            self.min_gas = self.max_gas = self.gas
            self.stats["initialWaterL"] = (self.vessel - self.gas) * 1000
        elif self.kind == "RELIEF":
            self.setting = spec["setting"] * 1e5
            self.full = spec["full"] * 1e5
            if not max(0, start) < self.setting < self.full <= 1e8:
                raise ValueError("setting")
        else:
            if spec["outDn"] not in DN or spec["outDn"] > spec["dn"]:
                raise ValueError("protectInput")
            self.exhaust = spec["cd"] * _area(spec["outDn"])

    def step(self, free, resistance):
        """Gauge Pa, Pa per (m³/s). Return trial Pa for the DVCM update."""
        dt = self.dt
        q = 0.0
        if self.kind == "TANK":
            # q>0 compresses the cushion. Limit discharge to available water.
            def residual(flow):
                volume = self.gas - flow * dt
                loss = RHO / 2 * flow * abs(flow) / self.coef**2
                return (
                    self.constant / volume**self.exponent
                    - self.atm
                    + loss
                    - max(self.pv - self.atm, free - resistance * flow)
                )

            q = _zero((self.gas - self.vessel) / dt, (self.gas - self.vessel * 1e-7) / dt, residual)
            self.gas -= dt * q
            self.min_gas = min(self.min_gas, self.gas)
            self.max_gas = max(self.max_gas, self.gas)
        elif self.kind == "RELIEF" and free > self.setting:

            def residual(flow):
                pressure = free - resistance * flow
                opening = max(0.0, min(1.0, (pressure - self.setting) / (self.full - self.setting)))
                return flow - self.coef * opening * sqrt(2 * max(0, pressure) / RHO)

            q = _zero(0.0, (free - self.setting) / resistance, residual)
            self.stats["dischargeL"] += q * dt * 1000
        elif self.kind == "AIR" and (free < 0 or self.mass > 0):
            # Retain admitted air, including expansion/compression, until
            # expelled. A check float stops water escaping on rejoining.
            def new_mass(p):
                flux = (
                    self.coef * air_flux(self.atm, p)
                    if p < self.atm
                    else -self.exhaust * air_flux(p, self.atm)
                )
                return max(0.0, self.mass + dt * flux)

            def residual(p):
                return p - self.atm - free - resistance * (new_mass(p) * RT / p - self.air_volume) / dt

            upper = max(self.atm, self.atm + free + resistance * self.mass * RT / (self.atm * dt))
            p = _zero(self.pv, upper, residual)
            mass = new_mass(p)
            self.stats["airInKg"] += max(0, mass - self.mass)
            self.stats["airOutKg"] += max(0, self.mass - mass)
            self.mass = mass
            volume = mass * RT / p
            q = (self.air_volume - volume) / dt
            self.air_volume = volume
            self.stats["peakAirL"] = max(self.stats["peakAirL"], volume * 1000)
        trial = free - resistance * q
        bar = max(self.pv - self.atm, trial) / 1e5
        if not isfinite(trial) or not isfinite(q):
            raise ValueError("unstable")
        self.stats["low"] = min(self.stats["low"], bar)
        self.stats["high"] = max(self.stats["high"], bar)
        self.stats["peakLps"] = max(self.stats["peakLps"], abs(q) * 1000)
        if self.kind == "PROBE":
            # Characteristic flow to reach either target on this time step.
            a = max(0, (free - self.spec["upper"] * 1e5) / resistance)
            b = max(0, (self.spec["lower"] * 1e5 - free) / resistance)
            self.in_need = max(self.in_need, a)
            self.out_need = max(self.out_need, b)
            self.in_l += a * dt * 1000
            self.out_l += b * dt * 1000
        return trial

    def summary(self):
        info = dict(self.stats)
        if self.kind == "PROBE":
            info.update(inNeed=self.in_need, outNeed=self.out_need, inL=self.in_l, outL=self.out_l)
        elif self.kind == "TANK":
            info.update(
                waterMinL=(self.vessel - self.max_gas) * 1000, waterMaxL=(self.vessel - self.min_gas) * 1000
            )
        elif self.kind == "AIR":
            info.update(remainingAirL=self.air_volume * 1000)
        return info


def attach(specs, state, resistance, taken, demand, atmosphere, vapor_pressure, step):
    nodes = {}
    for spec in specs:
        node = state["sites"][spec["host"], round(spec["station"], 9)]
        if node in nodes or node in taken or node in demand or not resistance.get(node):
            raise ValueError("protectSpace")
        start = (state["head"][node] - state["z"][node]) * 1e5 / BAR
        nodes[node] = Device(spec, start, atmosphere, vapor_pressure, step)
    return nodes


def _series(required, series):
    return next((s for s in series if s >= required), series[-1])


def _pipe_size(area):
    return _series(sqrt(4 * area / pi) * 1000, DN)


def _next(value, series):
    return _series(value + 1, series)


def _envelope(result):
    data = list(result["rows"].values())
    return dict(
        low=min(r["low"] for r in data),
        high=max(r["high"] for r in data),
        cavitating=sum(r["vaporPeakL"] > 1e-9 for r in data),
        collapses=sum(r["collapses"] for r in data),
        largeVoid=any(r["voidFraction"] > 0.1 for r in data),
    )


def initial_size(kind, measure, lower, upper, atmosphere, margin, cd, precharge, setting, exponent):
    static = measure["initialBar"]
    common = dict(kind=kind, cd=cd)
    qout = measure["outNeed"] * margin
    qin = measure["inNeed"] * margin
    if kind == "TANK":
        if static <= 0:
            raise ValueError("precharge")
        charge = precharge or static * 0.7
        if not 0 < charge < static < upper:
            raise ValueError("precharge")
        atm = atmosphere / 100

        def gas_fraction(p):
            return ((atm + charge) / (atm + max(p, charge))) ** (1 / exponent)

        gas = gas_fraction(static)
        accept = gas - gas_fraction(upper)
        deliver = gas_fraction(lower) - gas
        if deliver <= 0 or accept <= 0:
            raise ValueError("protectInput")
        needed = max(measure["inL"] / accept, measure["outL"] / deliver) * margin
        area = max(qin, qout) / 3.0  # first estimate at 3 m/s, checked with nonlinear orifice loss
        return dict(
            common,
            dn=_pipe_size(area),
            liters=_series(needed, LITERS),
            requiredL=needed,
            precharge=charge,
            exponent=exponent,
            overSeries=needed > LITERS[-1] or area > _area(DN[-1]),
        )
    if kind == "RELIEF":
        opening = setting or max(upper * 0.85, static + 0.5 * (upper - static))
        if not max(0, static) < opening < upper:
            raise ValueError("setting")
        area = qin / (cd * sqrt(2 * upper * 1e5 / RHO))
        return dict(
            common,
            dn=_pipe_size(area),
            setting=opening,
            full=upper,
            requiredArea=area * 1e6,
            overSeries=area > _area(DN[-1]),
        )
    if kind == "AIR":
        if lower >= 0:
            raise ValueError("airLimit")
        pa = atmosphere * 1000
        downstream = pa + lower * 1e5
        area = qout * downstream / (RT * cd * air_flux(pa, downstream))
        dn = _pipe_size(area)
        # Restricted exhaust to cushion rejoining. Review the residual air.
        return dict(
            common,
            dn=dn,
            outDn=_series(dn * 0.5, DN),
            requiredArea=area * 1e6,
            overSeries=area > _area(DN[-1]),
        )
    raise ValueError("protectInput")


def trials(
    members,
    links,
    scenario,
    host,
    stations,
    lower,
    upper,
    *,
    margin=1.25,
    cd=0.65,
    precharge=0.0,
    setting=0.0,
    exponent=1.2,
    existing=(),
):
    """Screen nominal sizes, then verify the combined layout by replaying the transient.

    All candidates, including the original, use identical stations and discretisation.
    Never assume that a larger valve produces a better overall result.
    """
    from .cad_network_surge import simulate

    atm = scenario["atmosphere"]
    if (
        not stations
        or set(stations) - set(KINDS)
        or not (
            (scenario["vapor_pressure"] - atm) / 100 < lower < upper <= 1000
            and upper > 0
            and 1 <= margin <= 3
            and 0.1 <= cd <= 1
            and 1 <= exponent <= 1.4
            and 0 <= precharge <= 1000
            and 0 <= setting <= 1000
        )
    ):
        raise ValueError("protectInput")

    def run(items):
        return simulate(members, links, **scenario, protections=[*existing, *items])

    # Each station can be on a separate pipe of the same network.
    taps = {k: (v if isinstance(v, tuple) else (host, v)) for k, v in stations.items()}
    probes = [dict(host=h, station=f, kind="PROBE", lower=lower, upper=upper) for h, f in taps.values()]
    original = run(probes)
    sizes = []
    for (kind, (h, f)), observed in zip(taps.items(), original["protections"][len(existing) :]):
        chosen = initial_size(kind, observed, lower, upper, atm, margin, cd, precharge, setting, exponent)
        sizes.append(dict(chosen, host=h, station=f))
    before = _envelope(original)
    best = None
    for iteration in range(5):
        yield iteration + 1
        result = run(sizes)
        after = _envelope(result)
        performance = result["protections"][len(existing) :]
        low = max(0, lower - after["low"])
        high = max(0, after["high"] - upper)
        flags = []
        if low > 1e-6:
            flags.append("minimum")
        if high > 1e-6:
            flags.append("maximum")
        if after["cavitating"]:
            flags.append("vapor")
        if after["largeVoid"]:
            flags.append("resolution")
        for s, row in zip(sizes, performance):
            if s["overSeries"]:
                flags.append("series")
            if row.get("waterMinL", 1) < 1e-6:
                flags.append("empty")
            if row.get("remainingAirL", 0) > 1e-4:
                flags.append("air")
        rank = (bool(flags), low + high, after["cavitating"], after["collapses"])
        if best is None or rank < best[0]:
            best = (
                rank,
                dict(
                    before=before,
                    after=after,
                    flags=flags,
                    limits=[lower, upper],
                    devices=[dict(s, performance=row) for s, row in zip(sizes, performance)],
                    iteration=iteration + 1,
                ),
                result,
            )
        if not flags:
            break
        larger = []
        for s in sizes:
            update = dict(s)
            kind = s["kind"]
            if kind == "TANK":
                update.update(liters=_next(s["liters"], LITERS), dn=_next(s["dn"], DN))
            if kind == "RELIEF" and high > 0:
                update["dn"] = _next(s["dn"], DN)
            if kind == "AIR":
                if low > 0:
                    update["dn"] = _next(s["dn"], DN)
                if "air" in flags:
                    update["outDn"] = min(update["dn"], _next(s["outDn"], DN))
            larger.append(update)
        if larger == sizes:
            break
        sizes = larger
    if best[1]["after"]["low"] < before["low"] - 1e-4 or best[1]["after"]["high"] > before["high"] + 1e-4:
        best[1]["flags"].append("worse")
    if any(d["performance"]["peakLps"] < 1e-7 for d in best[1]["devices"]):
        best[1]["flags"].append("inactive")
    return best[1], original, best[2]


def design(*args, **kwargs):
    steps = trials(*args, **kwargs)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value
