"""Elastic flooded outlet and rate-limited relief. Units here: gauge bar, L/s, seconds."""
from math import floor, isfinite, pi, sqrt
from .cad_hydraulics import _number, RHO
from .cad_relief import back, rate


def dynamic(config):
    return config.get("propagation") is not None or any(
        p.get("travel") is not None for p in config.get("catalog") or [])


def check_travel(product):
    t = product.get("travel")
    if t is None:
        return
    if (not isinstance(t,dict) or not product.get("curve") or product["kind"]!="RELIEF"
            or not isinstance(t.get("source"),str) or not t["source"].strip() or len(t["source"])>160):
        raise ValueError("travel")
    _number(t["openingMs"],.01,600000)
    _number(t["closingMs"],.01,600000)
    _number(t["reseatPct"],.01,99.99)


def steps_for(config):
    wave = config.get("propagation")
    required = 0.
    if wave is not None:
        if not isinstance(wave,dict) or config.get("lines") is None:
            raise ValueError("wave")
        _number(wave["speed"],10,3000)
        filling = wave.get("filling")
        if filling is not None:
            if not isinstance(filling,dict) or config.get("convergencePct") is None:
                raise ValueError("filling")
            _number(filling["initialPct"],0,100)
            _number(filling["airL"],0,10000)
            _number(filling["exponent"],1,1.4)
        required = config["duration"]*1000/_number(wave["stepMs"],.001,1000)
    for product in config.get("catalog") or []:
        t = product.get("travel")
        if t:
            required = max(required,4000*config["duration"]/min(t["openingMs"],t["closingMs"]))
    return required


class Stroke:
    """Normalized effective flow area. Play operator between loading and unloading curves."""
    def __init__(self, spec, dt):
        self.dt = dt
        self.data = spec["travel"]
        self.points = spec["curve"]["points"]
        self.setting = spec["setting"]
        self.reseat = self.setting*self.data["reseatPct"]*.01
        self.position = self.maximum = 0.
        self.cycles = self.ticks = 0
        self.opened = self.closed = None

    def flow(self, p, commit=False):
        cap = self.points[-1][1]
        opening = rate(self.points,p-self.setting)/cap
        closing = rate(self.points,p-self.reseat)/cap
        goal = max(opening,min(self.position,closing))
        cmd = min(self.position+1000*self.dt/self.data["openingMs"],
                  max(self.position-1000*self.dt/self.data["closingMs"],goal))
        if commit:
            self.ticks += 1
            if cmd>0 and self.position==0:
                self.cycles += 1
                if self.opened is None:
                    self.opened = self.ticks*self.dt
            if cmd==0 and self.position>0 and self.closed is None:
                self.closed = self.ticks*self.dt
            self.position = cmd
            self.maximum = max(cmd,self.maximum)
        # Maintain published opening curve. Residual flow below set pressure
        # decays with available head, including during a finite closing stroke.
        return cap*cmd*sqrt(min(1.,max(0.,p/self.setting)))


def cell_count(line, wave, dt):
    return floor(line["length"]/(wave["speed"]*dt)+1e-10)


class OutletReach:
    """Characteristics at the network time step. One constant bore equivalent.
    Losses, including distributed local resistance, use previous signed flows.
    Pressure is the head perturbation about the initially quiescent line.
    """
    def __init__(self, line, port, wave, dt, cells=None):
        self.line, self.port = line, port
        self.n = cells or cell_count(line,wave,dt)
        self.ms = 1000*line["length"]/wave["speed"]
        self.z = RHO*wave["speed"]*1e-8/(pi*(line["boreMm"]*.0005)**2)
        self.c = min(1.,self.n*wave["speed"]*dt/line["length"])
        self.p = [0.]*(1+self.n)
        self.q = self.p.copy()
        self.incident = self.low = self.outflow = self.reverse = 0.
        self.invalid = False

    def incoming(self):
        p,q,c,n = self.p,self.q,self.c,self.n
        t = []
        for v in q:
            loss = back(self.line,self.port,abs(v))-self.line["staticBar"]
            drag = loss*c/n
            if not isfinite(drag) or drag>self.z*abs(v)+1e-10:
                self.invalid = True
                drag = 0.
            t.append(self.z*v-(drag if v>=0 else -drag))
        self.incident = (1-c)*(p[0]-t[0])+c*(p[1]-t[1])
        # Atmospheric termination. A pressure wave reflects with opposite sign.
        exit_plus = (1-c)*(p[n]+t[n])+c*(p[n-1]+t[n-1])
        old = p[0]
        for j in range(1,n):
            plus = (1-c)*(p[j]+t[j])+c*(old+t[j-1])
            minus = (1-c)*(p[j]-t[j])+c*(p[j+1]-t[j+1])
            old = p[j]
            p[j] = (plus+minus)*.5
            q[j] = (plus-minus)/(2*self.z)
        q[n] = exit_plus/self.z
        self.outflow = max(self.outflow,q[n])
        self.reverse = max(self.reverse,-q[n])

    def pressure(self, lps):
        return self.line["staticBar"]+self.incident+self.z*lps

    def commit(self, lps):
        self.q[0] = lps
        self.p[0] = self.incident+self.z*lps
        self.low = min(self.low,min(self.p))


def summary(tap):
    w,t = tap.reach,tap.stroke
    if not w and not t:
        return None
    return dict(filling=w.report() if tap.filling else None, cells=w.n if w else 0,travelMs=w.ms if w else 0,
                outletPeakLps=w.outflow if w else None,reverseLps=w.reverse if w else None,
                minBackBar=tap.back_low,
                maxStroke=t.maximum if t else None,endStroke=t.position if t else None,
                cycles=t.cycles if t else None,firstOpen=t.opened if t else None,
                firstClose=t.closed if t else None)
