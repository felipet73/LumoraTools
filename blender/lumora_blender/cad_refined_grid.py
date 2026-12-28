"""Vectorized characteristic updates on refined grids (NumPy ships with Blender).

Keep tap solves scalar. Both velocity traces at a cavity must be transported
independently. The vector and scalar paths share the same hydraulic laws.
"""
from math import pi
import numpy as np
from .cad_hydraulics import NU, BAR, RHO


def prepare(pipe, levels, initial):
    for attr in ("h","up","q","vapor","volume"):
        setattr(pipe,attr,np.asarray(getattr(pipe,attr),dtype=float))
    pipe.levels = np.asarray(levels[:-2])
    pipe.initial = np.asarray(initial[:-2])
    pipe.incoming = lambda: incoming(pipe)


def incoming(pipe):
    h,q,up = pipe.h,pipe.q,pipe.up
    c,b = pipe.courant,pipe.impedance
    def term(flow):
        re = np.maximum(1e-20, np.abs(flow)*(pipe.d/(pipe.area*NU)))
        turbulent = .25/np.log10(pipe.relative/3.7+5.74/np.maximum(re,2300.)**.9)**2
        blend = np.clip((re-2300.)/1700.,0.,1.)
        f = (1-blend)*64/re+blend*turbulent
        return b*flow-(f+pipe.extra)*pipe.resistance*flow*np.abs(flow)
    down = term(q)
    before = term(up)
    plus = (1-c)*(h[1:]+before[1:])+c*(h[:-1]+down[:-1])
    minus = (1-c)*(h[:-1]-down[:-1])+c*(h[1:]-before[1:])
    pipe.left,pipe.right = float(minus[0]),float(plus[-1])
    volume = pipe.volume[1:-1]
    trial = (plus[:-1]+minus[1:]-b*volume/pipe.step)*.5
    head = np.maximum(trial,pipe.vapor[1:-1])
    new = (head-trial)*2*pipe.step/b
    for j,(z,tap) in pipe.taps.items():
        p,void = tap.solve(float(trial[j-1])-z,b/2,float(pipe.vapor[j])-z,lambda _:0.)
        head[j-1] = z+p
        new[j-1] = void*pipe.step
    pipe.collapses = int(np.count_nonzero((volume>0)&(new==0)))
    volume[:] = new
    h[1:-1] = head
    up[1:-1] = (plus[:-1]-head)/b
    q[1:-1] = (head-minus[1:])/b


def record(pipe,row,time,levels,initial,current):
    pressures = (pipe.h-pipe.levels)/BAR
    a,b = current[pipe.a],current[pipe.b]
    low = min(float(pressures.min()),(a-levels[-2])/BAR,(b-levels[-1])/BAR)
    high = max(float(pressures.max()),(a-levels[-2])/BAR,(b-levels[-1])/BAR)
    if not -1e8<=low<=high<=1e8:
        raise ValueError("unstable")
    if high>row["high"]+1e-10:
        row.update(high=float(high),highAt=time)
    if low<row["low"]-1e-10:
        row.update(low=float(low),lowAt=time)
    row["rise"] = max(row["rise"],float(max((pipe.h-pipe.initial).max(),a-initial[-2],b-initial[-1])/BAR))


def outlet(w):
    if not isinstance(w.p,np.ndarray):
        for name in ("p","q","up","void","floors"):
            setattr(w,name,np.asarray(getattr(w,name),dtype=float))
    p,q,up,b,c = w.p,w.q,w.up,w.z,w.c
    line = w.line
    def term(v):
        flow = np.abs(v)
        def resistance(mm,length):
            d = mm*.001
            speed = .004*flow/(pi*d*d)
            re = np.maximum(1e-20,speed*d/NU)
            turbulent = .25/np.log10(line["roughnessMm"]/(3.7*mm)+5.74/np.maximum(re,2300.)**.9)**2
            f = np.where(re<2300,64/re,np.maximum(64/re,turbulent))
            return speed,f*length/d*speed*speed
        adapter = line["dn"]!=w.port
        speed,loss = resistance(line["boreMm"],line["length"]-(.2 if adapter else 0))
        neck,extra = resistance(line.get("neckMm") or w.port,.2) if adapter else (speed,0)
        scale = RHO/200000
        drag = (scale*(loss+extra)+scale*((1+line["elbowK"]*line["elbows"])*speed**2+(neck-speed)**2))*c/w.n
        if not np.all(drag<=b*flow+1e-10):
            w.invalid = True
            drag = np.where(drag<=b*flow+1e-10,drag,0.)
        return b*v-np.copysign(drag,v)
    down,before = term(q),term(up)
    plus = (1-c)*(p[1:]+before[1:])+c*(p[:-1]+down[:-1])
    minus = (1-c)*(p[:-1]-down[:-1])+c*(p[1:]-before[1:])
    w.incident = float(minus[0])
    volume = w.void[1:-1]
    trial = (plus[:-1]+minus[1:]-b*volume/w.dt)*.5
    head = np.maximum(w.floors[1:-1],trial)
    new = 2*w.dt*(head-trial)/b
    new[new<=1e-12] = 0.
    w.collapses += int(np.count_nonzero((volume>0)&(new==0)))
    volume[:] = new
    w.fraction = max(w.fraction,float(new.max())*w.n/w.capacity)
    p[1:-1] = head
    up[1:-1] = (plus[:-1]-head)/b
    q[1:-1] = (head-minus[1:])/b
    q[-1] = up[-1] = plus[-1]/b
    w.mouth(float(q[-1]))
