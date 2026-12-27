"""Shared preliminary sizing. One shunt per trial, connected at a junction or profile station."""
from math import pi, sqrt
from .cad_hydraulics import BAR, RHO
from .cad_surge_devices import DN, RT, air_flux


class Tap:
    def __init__(self, spec, start, atm, dt):
        self.spec, self.dt = spec, dt
        self.area = .65*pi*(spec["dn"]*.001)**2/4
        self.ambient = atm*1000
        self.gas = self.mass = self.volume = self.peak = self.drain = 0.
        self.empty = False
        self.capacity = spec["liters"]*.001
        self.setting = spec["setting"]*1e5
        if self.capacity:
            self.gas = self.capacity*((self.setting+self.ambient)/(start*1e5+self.ambient))**(1/1.2)

    def flow(self, head, commit=False):
        # Positive out of water network. Bisection trials never advance state.
        p = 1e5*head/BAR
        kind = self.spec["kind"]
        if kind == "RELIEF":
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
        hi = max(free, 1.)
        def residual(h):
            return (h-free)/resistance+net(h)+self.flow(h)
        while residual(hi) < 0:
            hi *= 2
            if hi > 1e9:
                raise ValueError("unstable")
        lo = floor
        for _ in range(46):
            h = (lo+hi)/2
            if residual(h) > 0:
                hi = h
            else:
                lo = h
        h = (lo+hi)/2 if lo > floor else floor
        q = self.flow(h, True)
        return h, max(0., (h-free)/resistance+net(h)+q) if h == floor else 0.


def candidates(sites, config):
    # Sites reference the unprotected high / low stations. Never infer a
    # commercial rating from DN. The actual ports and PN need catalog checks.
    limit = config["limit"]
    for site in sites:
        pipe, station, start, bore, high, low = site
        if start <= 0 or start >= limit:
            continue
        for kind in ("RELIEF", "AIR", "TANK"):
            if kind == "RELIEF" and (not high or start >= limit/1.1):
                continue
            if kind == "AIR" and (not low or config.get("minimum", 0) >= 0):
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
