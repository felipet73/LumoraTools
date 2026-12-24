"""Preliminary water engineering calculations. Metres, seconds, bar (gauge), L/s."""

from math import ceil, isfinite

# Indicative metric PVC OD and wall in mm. Check the actual pipe and local code.
SERIES = [
    (50, 3),
    (63, 3),
    (75, 3),
    (90, 3),
    (110, 3.2),
    (125, 3.2),
    (160, 4),
    (200, 4.9),
    (250, 6.2),
    (315, 7.7),
]


def stack_capacity(bore_mm, fraction):
    """Wyly–Eaton annular flow, US gallons/minute and inside inches to L/s."""
    return 27.8 * fraction ** (5 / 3) * (bore_mm / 25.4) ** (8 / 3) * 3.785411784 / 60


def stack_size(flow, fraction, minimum_od):
    if not 0.1 <= fraction <= 1 / 3 or not 0 < minimum_od <= 315:
        raise ValueError("input")
    for od, wall in SERIES:
        bore = od - 2 * wall
        if od >= minimum_od and stack_capacity(bore, fraction) >= flow:
            return od, bore
    raise ValueError("stackLimit")


def pump_curve(config, flow):
    """Two-point parabola at fixed speed. Reject reverse flow and extrapolation past runout."""
    if not isinstance(config, dict):
        raise ValueError("pump")
    q, h, shut, eff = (config.get(k) for k in ("rated", "head", "shut", "efficiency"))
    if not all(type(n) in (float, int) and isfinite(n) for n in (q, h, shut, eff)) or not (
        0.001 <= q <= 1e6 and 0 < h < shut <= 10000 and 0 < eff <= 100
    ):
        raise ValueError("pump")
    if flow < 0:
        raise ValueError("reversePump")
    gain = shut - (shut - h) * (flow / q) ** 2
    if gain <= 0:
        raise ValueError("pumpRange")
    return gain, 998.2 * 9.80665 * flow * gain / (1e4 * eff)


def surge(length, rise, diameter, velocity, inlet_bar, roughness, wave, ramp, duration, trip_head=0):
    """Single uniform reach, method of characteristics at Courant 1.

    Quasi-steady Darcy friction. Fixed supply and prescribed terminal velocity for
    closure, or ramp down supply head with fixed tailwater for a pump trip.
    No vapour cavities, air, check valves, inertia or branching in this model.
    """
    from .cad_hydraulics import BAR, G, NU, friction

    if not all(
        isfinite(v)
        for v in (length, rise, diameter, velocity, inlet_bar, roughness, wave, ramp, duration, trip_head)
    ) or not (
        length > 0
        and abs(rise) <= length + 1e-6
        and diameter > 0
        and velocity > 0
        and 0 <= roughness <= diameter / 10
        and 10 <= wave <= 3000
        and 0 <= ramp <= duration
        and duration > 0
        and trip_head >= 0
    ):
        raise ValueError("Revisa los datos del transitorio")
    # Bound work on Blender's main thread. Never shorten the requested interval.
    n = min(40, int((600000 * length / (duration * wave)) ** 0.5))
    if n < 6:
        raise ValueError("Reduce la duración para resolver este tramo corto")
    dx = length / n
    dt = dx / wave
    b = wave / G

    def drag(v):
        return friction(abs(v) * diameter / NU, roughness / diameter) * dx * v * abs(v) / (2 * G * diameter)

    initial = inlet_bar * BAR
    h = [initial - i * drag(velocity) for i in range(n + 1)]
    tail = h[-1]
    u = [velocity] * (n + 1)
    trace = []
    for step in range(ceil(duration / dt) + 1):
        t = step * dt
        if step:
            r = [drag(v) for v in u]
            plus = [head + b * v - f for head, v, f in zip(h, u, r)]
            minus = [head - b * v + f for head, v, f in zip(h, u, r)]
            change = min(1, t / ramp) if ramp else 1
            h[0] = initial - change * trip_head
            u[0] = (h[0] - minus[1]) / b
            for i in range(1, n):
                h[i] = (plus[i - 1] + minus[i + 1]) / 2
                u[i] = (plus[i - 1] - minus[i + 1]) / (2 * b)
            if trip_head:
                h[-1] = tail
                u[-1] = (plus[-2] - tail) / b
            else:
                u[-1] = velocity * (1 - change)
                h[-1] = plus[-2] - b * u[-1]
        p = [(value - rise * i / n) / BAR for i, value in enumerate(h)]
        if not all(map(isfinite, p)):
            raise ValueError("Transitorio inestable")
        trace.append((t, p[0], p[-1], min(p), max(p), u[0], u[-1]))
    return trace
