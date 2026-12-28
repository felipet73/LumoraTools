"""Shared discharge model in gauge bar, litres and seconds. See CadOutletFilling.cs."""
from math import pi, isfinite
from .cad_hydraulics import RHO, G
from .cad_relief import back
from .cad_relief_wave import OutletReach


class FillingReach(OutletReach):
    """Vented wet front, blind gas pocket at inlet and discrete vapour cavities."""
    def __init__(self, line, port, wave, dt, atm, vapor, cells=None):
        super().__init__(line,port,wave,dt,cells)
        self.adaptive = cells is not None
        self.vector = None
        self.episodes = 0
        self.last_vapor = -float("inf")
        self.void_ms_l = 0.
        f = wave["filling"]
        self.dt, self.atm, self.floor = dt, atm, vapor
        self.alpha = 1/f["exponent"]
        self.capacity = 1000*pi*(line["boreMm"]*.0005)**2*line["length"]
        self.wet = self.capacity*(f["initialPct"]/100)
        self.full = 0. if self.wet>=self.capacity else None
        self.air = self.air_min = self.air0 = f["airL"]
        self.base = self.lift(self.wet/self.capacity)
        self.static = line["staticBar"]
        self.incident = self.base-self.static
        self.b = self.z
        self.water = self.gap = self.time = self.void_peak = self.fraction = 0.
        self.collapses = 0
        self.void = self.p.copy()
        self.up = self.q.copy()
        self.floors = [vapor+self.lift(i/self.n)-self.static for i in range(self.n+1)]
        self.cached = None
        self.invalid = self.full is not None and max(self.floors)>=0

    def lift(self, fraction):
        # Vertical riser, level crown, then vertical outlet. No siphon credit.
        h = RHO*G*1e-5*self.line["length"]
        return min(fraction*h,self.line["summitBar"],self.line["staticBar"]+(1-fraction)*h)

    def term(self, v):
        drag = (back(self.line,self.port,abs(v))-self.static)*self.c/self.n
        if not isfinite(drag) or drag>self.z*abs(v)+1e-10:
            self.invalid = True
            return self.z*v
        return self.z*v-(drag if v>=0 else -drag)

    def cavity(self,j,value):
        vol = max(0.,value) if value>1e-12 else 0.
        if self.void[j]>0 and vol==0:
            self.collapses += 1
        self.void[j] = vol
        self.fraction = max(self.fraction,vol*self.n/self.capacity)

    def incoming(self):
        self.cached = None
        self.time += self.dt
        p,q,c,n,b = self.p,self.q,self.c,self.n,self.z
        if self.full is None:
            # Rigid water column up to an atmospheric front. Backward inertia
            # and semi-implicit resistance over the current wetted length.
            frac = self.wet/self.capacity
            inertia = b*self.ms*.001*frac/self.dt
            v = abs(q[0])
            r = (back(self.line,self.port,v)-self.static)*frac/v if v else 0.
            self.b = max(1e-10,inertia+r)
            self.incident = self.lift(frac)-self.static-inertia*q[0]
            return
        self.b = b
        if self.vector:
            return self.vector(self)
        down = [self.term(v) for v in q]
        up = [down[i] if v==q[i] else self.term(v) for i,v in enumerate(self.up)]
        self.incident = (1-c)*(p[0]-down[0])+c*(p[1]-up[1])
        exit_plus = (1-c)*(p[n]+up[n])+c*(p[n-1]+down[n-1])
        old = p[0]
        for j in range(1,n):
            plus = (1-c)*(p[j]+up[j])+c*(old+down[j-1])
            minus = (1-c)*(p[j]-down[j])+c*(p[j+1]-up[j+1])
            old = p[j]
            trial = (plus+minus-b*self.void[j]/self.dt)*.5
            p[j] = max(self.floors[j],trial)
            self.up[j] = (plus-p[j])/b
            q[j] = (p[j]-minus)/b
            self.cavity(j,2*self.dt*(p[j]-trial)/b)
        q[n] = self.up[n] = exit_plus/b
        self.mouth(q[n])

    def mouth(self, flow):
        # Negative characteristic flux admits air. Positive flux must first
        # displace that air before it counts as water delivered to the receptor.
        net = flow*self.dt-self.gap
        self.gap = max(0.,-net)
        self.water += max(0.,net)
        self.outflow = max(self.outflow,net/self.dt)
        self.reverse = max(self.reverse,-flow)
        if self.gap>self.capacity:
            self.invalid = True

    def pressure(self, lps):
        if self.cached is not None and self.cached[0]==lps:
            return self.cached[1]
        raw = self.static+self.incident+self.b*lps
        k = self.b/self.dt
        # p = raw + k (Vgas_new + Vvap_new - Vgas_old - Vvap_old).
        # A trial does not consume any gas or advance the front.
        free = raw-k*(self.air+float(self.void[0]))
        p = max(self.floor,free)
        if self.air0:
            if free+k*self.gas(self.floor)>self.floor:
                lo,hi = self.floor,max(self.base,free+k*self.air0)
                for _ in range(50):
                    mid = (lo+hi)*.5
                    if mid>free+k*self.gas(mid):
                        hi = mid
                    else:
                        lo = mid
                p = (lo+hi)*.5
        self.cached = (lps,p)
        return p

    def gas(self,p):
        return self.air0*((self.atm+self.base)/(self.atm+p))**self.alpha

    def commit(self,lps):
        p = self.pressure(lps)
        v = self.gas(p)
        v0 = self.air+float(self.void[0])
        void = 0.
        if p==self.floor:
            void = v0-v+self.dt*((p-self.static-self.incident)/self.b-lps)
        self.cavity(0,void)
        self.air = v
        self.air_min = min(self.air_min,v)
        flow = lps+(v+float(self.void[0])-v0)/self.dt
        self.q[0] = self.up[0] = flow
        self.p[0] = p-self.static
        if self.full is None:
            self.wet += flow*self.dt
            if self.wet < -1e-8:
                self.invalid = True
            self.wet = max(0.,self.wet)
            if self.wet>=self.capacity:
                extra = self.wet-self.capacity
                self.wet = self.capacity
                self.full = self.time-extra/flow
                self.mouth(extra/self.dt)
                for j in range(1,self.n+1):
                    self.p[j] = self.p[0]*(1-j/self.n)
                    self.q[j] = self.up[j] = flow
        total = float(self.void.sum()) if self.vector and self.full is not None and hasattr(self.void,"sum") else sum(self.void)
        self.void_peak = max(self.void_peak,total)
        # Group voids carried by the same wave. A new episode requires a
        # vapor-free interval at least as long as one outlet transit.
        if total>0:
            if self.time-self.dt-self.last_vapor >= self.ms*.001-1e-12:
                self.episodes += 1
            self.last_vapor = self.time
            self.void_ms_l += total*self.dt*1000

    def report(self):
        return dict(capacityL=self.capacity,finalPct=100*max(0.,self.wet-self.gap)/self.capacity,
                    fullAt=self.full,airMinL=self.air_min,airEndL=self.air,peakVoidL=self.void_peak,
                    endVoidL=float(sum(self.void)),collapses=self.collapses,maxVoidFraction=self.fraction,
                    ingressL=self.gap,deliveredL=self.water)
