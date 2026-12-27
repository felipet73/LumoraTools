"""Shared preliminary sizing. One shunt per hydraulic station, connected at a junction or profile station."""
from math import pi, sqrt
from .cad_hydraulics import BAR, RHO
from . import cad_relief, cad_relief_wave
from .cad_surge_devices import DN, RT, air_flux


class Tap:
    def __init__(self, spec, start, atm, dt, vapor=2.339):
        self.spec, self.dt = spec, dt
        self.area = spec.get("cd",.65)*pi*(spec["dn"]*.001)**2/4
        self.ambient = atm*1000
        self.gas = self.mass = self.volume = self.peak = self.drain = 0.
        self.empty = False
        self.curve = spec.get("curve")
        self.line = spec.get("line")
        self.factor = self.curve["backFactor"] if self.curve else 1.
        self.back_peak = self.back_at = 0.
        self.back_low = self.line["staticBar"] if self.line else 0.
        wave = spec.get("propagation")
        self.reach = None
        self.filling = self.line is not None and wave and wave.get("filling")
        if self.filling:
            from .cad_outlet_filling import FillingReach
            self.reach = FillingReach(self.line,spec["dn"],wave,dt,atm/100,(vapor-atm)/100,spec.get("grid_cells"))
            self.back_low = self.reach.base
        elif self.line and wave:
            self.reach = cad_relief_wave.OutletReach(self.line,spec["dn"],wave,dt)
        self.stroke = cad_relief_wave.Stroke(spec,dt) if spec.get("travel") else None
        self.ticks = 0
        self.history = None
        self.issue = None
        self.capacity = spec["liters"]*.001
        self.setting = spec["setting"]*1e5
        if self.capacity:
            self.gas = self.capacity*((self.setting+self.ambient)/(start*1e5+self.ambient))**(1/1.2)

    def flow(self, head, commit=False):
        # Positive out of water network. Bisection trials never advance state.
        p = 1e5*head/BAR
        kind = self.spec["kind"]
        if kind == "RELIEF":
            if self.curve:
                over = (p-self.setting)*1e-5
                q = .001*(self.stroke.flow(p*1e-5,commit) if self.stroke else
                          cad_relief.rate(self.curve["points"],over))
                if commit and over>self.curve["points"][-1][0]+1e-8:
                    self.issue = "CURVE"
            else:
                opening = max(0., min(1., (p-self.setting)/(.1*self.setting)))
                q = self.area*opening*sqrt(2*max(0., p)/RHO)
            if commit:
                self.drain += q*self.dt*1000
        elif kind == "AIR":
            absolute = max(1., self.ambient+p)
            flux = (air_flux(self.ambient, absolute) if p < 0 else
                    -.25*air_flux(absolute, self.ambient))
            mass = max(0., self.mass+self.dt*self.area*flux)
            volume = mass*RT/absolute
            q = (self.volume-volume)/self.dt
            if commit:
                self.mass, self.volume = mass, volume
        else:
            # Gas law plus bidirectional connection loss. Bound the search by
            # the current gas pressure and the water available in the tank.
            def pressure(gas):
                return (self.setting+self.ambient)*(self.capacity/gas)**1.2-self.ambient
            delta = p-pressure(self.gas)
            bound = self.area*sqrt(2*abs(delta)/RHO)
            lo = max(-bound, (self.gas-self.capacity)/self.dt) if delta < 0 else 0.
            hi = min(bound, .9999999*self.gas/self.dt) if delta > 0 else 0.
            for _ in range(28):
                q = (lo+hi)/2
                if pressure(self.gas-q*self.dt)+.5*RHO*q*abs(q)/self.area**2 > p:
                    hi = q
                else:
                    lo = q
            q = (lo+hi)/2
            if commit:
                self.gas -= q*self.dt
                self.empty |= self.gas >= self.capacity*.99999
        if commit:
            self.peak = max(self.peak, abs(q)*1000)
        return q

    def solve(self, free, resistance, floor, net):
        # net is the other signed flow leaving the point. Only the converged
        # state is committed. All lengths are heads above the tap elevation.
        # Parameterize the coupled boundary by effective valve head.
        # Evaluate network characteristics at upstream head, at every trial.
        offset = self.line["staticBar"]*BAR*self.factor if self.line else 0.
        if self.reach:
            self.reach.incoming()
            offset = self.reach.pressure(0.)*BAR*self.factor
        hi = max(free-offset, 1.)
        def state(x,commit=False):
            q = self.flow(x,commit)
            if not self.line:
                return x,q
            back = (self.reach.pressure(q*1000) if self.reach else
                    cad_relief.back(self.line,self.spec["dn"],q*1000))
            h = x+self.factor*back*BAR
            if commit:
                self.ticks += 1
                if self.history is not None:
                    # The valve flow is driven by effective pressure. The inlet
                    # sensor sees upstream gauge pressure, including outlet load.
                    self.history.append([floor/BAR if cavity else h/BAR, q*1000, back])
                if self.reach:
                    self.reach.commit(q*1000)
                    self.back_low = min(self.back_low,back)
                    if self.reach.invalid:
                        self.issue = "GRID"
                    elif not self.filling and self.reach.low+self.line["staticBar"]-self.line.get("summitBar",0)<=floor/BAR:
                        self.issue = "WAVE"
                    elif back>self.line["maxBar"]+1e-8:
                        self.issue = self.issue or "LINE"
                if (q>0 or self.reach) and back>self.back_peak:
                    self.back_peak,self.back_at = back,self.ticks*self.dt
                if q>0 and (h<=back*BAR or back>self.line["maxBar"]+1e-8 or
                            q*1000>self.line["designLps"]+1e-6):
                    self.issue = self.issue or "LINE"
            return h,q
        def residual(x):
            h,q = state(x)
            return (h-free)/resistance+net(h)+q
        while residual(hi) < 0:
            hi *= 2
            if hi > 1e9:
                raise ValueError("unstable")
        lo = floor-offset
        for _ in range(46):
            h = (lo+hi)/2
            if residual(h) > 0:
                hi = h
            else:
                lo = h
        cavity = lo==floor-offset
        h,q = state(lo if cavity else (lo+hi)/2,True)
        return (floor, max(0., (floor-free)/resistance+net(floor)+q)) if cavity else (h,0.)


def check_catalog(config):
    from .cad_hydraulics import _number
    cad_relief.check_lines(config)
    catalog = config.get("catalog")
    only_pairs = config.get("pairsOnly", False)
    if type(only_pairs) is not bool or only_pairs and not (catalog and config.get("combine")):
        raise ValueError("catalog")
    if catalog is None:
        return
    if not config.get("protect") or not isinstance(catalog,list) or not 1 <= len(catalog) <= 64:
        raise ValueError("catalog")
    seen = set()
    for part in catalog:
        for key in ("maker","sku","source"):
            v = part[key]
            if not isinstance(v,str) or not v.strip() or len(v) > (160 if key=="source" else 48):
                raise ValueError("catalog")
        identity = (part["maker"].strip().lower(),part["sku"].strip().lower())
        if identity in seen:
            raise ValueError("catalog")
        seen.add(identity)
        for key,lo,hi in (("dn",10,300),("liters",0,10000),("priceCents",1,999999999),
                          ("installCents",0,999999999)):
            if type(part[key]) is not int or not lo <= part[key] <= hi:
                raise ValueError("catalog")
        if part["kind"] not in ("TANK","AIR","RELIEF") or (part["kind"]=="TANK") != (part["liters"]>0):
            raise ValueError("catalog")
        pn = _number(part["pn"],.1,1000)
        low = _number(part["minBar"],0,pn)
        _number(part["maxBar"],low,pn)
        _number(part["cd"],.01,1)
        _number(part["maxLps"],.001,1e6)
        cad_relief.check_curve(part)
        cad_relief_wave.check_travel(part)


def candidates(sites, config):
    # Sites reference the unprotected high / low stations. Never infer a
    # commercial rating from DN. Filter products by supplied PN and port.
    limit = config["limit"]
    for site in sites:
        pipe, station, start, bore, high, low = site
        if start <= 0 or start >= limit:
            continue
        for kind in ("RELIEF", "AIR", "TANK"):
            if kind == "RELIEF" and (not high or (not config.get("catalog") and start >= limit/1.1)):
                continue
            if kind == "AIR" and (not low or config.get("minimum", 0) >= 0):
                continue
            if config.get("catalog"):
                for index, part in enumerate(config["catalog"]):
                    if part["kind"]!=kind or part["dn"]>bore or part["pn"]<limit:
                        continue
                    setting = 0.
                    if kind!="AIR":
                        wanted = .8*start if kind=="TANK" else (start+limit/1.1)/2
                        setting = max(part["minBar"], min(wanted, part["maxBar"]))
                        if kind=="TANK" and not 0 < setting < start:
                            continue
                        ceiling = limit if part.get("curve") else limit/1.1
                        if kind=="RELIEF" and not (start < setting <= ceiling and setting<limit):
                            continue
                    yield dict(kind=kind, pipe=pipe, station=station, dn=part["dn"],
                               liters=part["liters"], setting=setting, product=index, cd=part["cd"],curve=part.get("curve"),
                               travel=part.get("travel"))
                continue
            sizes = ((15, 8), (25, 24), (50, 80), (80, 300), (125, 1000), (200, 5000), (300, 10000))
            last = None
            for dn, liters in sizes:
                port = min(dn, max((x for x in DN if x <= bore), default=0))
                if not port or (port == last and kind != "TANK"):
                    continue
                last = port
                yield dict(kind=kind, pipe=pipe, station=station, dn=port,
                           liters=liters if kind == "TANK" else 0,
                           setting=.8*start if kind == "TANK" else
                           (start+limit/1.1)/2 if kind == "RELIEF" else 0.)
