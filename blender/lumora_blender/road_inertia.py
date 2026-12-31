"""Local-inertial shallow water on a staggered, rotated grid. SI units."""

import math
from .road_grade import check

G = 9.81


def solve(bed, rough, dx, deck, cfg, source, interval, layout=None, exchange=None):
    import numpy as np

    m, n = cfg["along"], cfg["across"]
    if "foundation" in cfg:
        from .road_foundation import approach

        abutment = [0.0, 0.0]
    q = np.zeros((2 * m + 1, 2 * n))
    p = np.zeros((2 * m, 2 * n + 1))
    depth = np.zeros_like(bed)
    peak = depth.copy()
    u, v = q[1:-1], p[:, 1:-1]
    crest = np.maximum(bed[:-1], bed[1:])
    sides = np.maximum(bed[:, :-1], bed[:, 1:])
    ru = G * ((rough[:-1] + rough[1:]) * 0.5) ** 2
    rv = G * ((rough[:, :-1] + rough[:, 1:]) * 0.5) ** 2
    t = (np.arange(2 * n) - n + 0.5) * dx
    width = np.clip((cfg["width"] / 2 - abs(t)) / dx + 0.5, 0, 1)
    opening = np.clip((cfg["span"] / 2 - abs(t)) / dx + 0.5, 0, 1) * (1 - cfg["piers"] / cfg["span"])
    if layout:
        from .road_bridge import BedBudget, aperture

        opening = np.array([aperture(layout, float(x), dx) for x in t])
        budget = BedBudget(cfg["search"], layout, dx, opening, rough[m - 1])
    soffit = deck - cfg["beam"]
    bridge = cfg["bridge"]
    if bridge:
        check(
            np.any((opening > 0) & (crest[m - 1] < soffit)),
            "La rasante cierra el vano. Revisa el lecho y el tablero.",
        )
    # Initial dry bed. The specified receiving depth only resists outflow.
    stage = None
    momentum = np.zeros(2 * n)
    speed = overtopped = entered = exited = 0.0
    count = 0
    samples = []

    def flux(f, h, l, r, a, dt):
        # Bates et al. local inertia, semi-implicit Manning on each face.
        h = np.maximum(0.0, np.maximum(l, r) - h)
        f[:] = np.where(
            h > 1e-5,
            (f + G * dt / dx * h * (l - r)) / (1 + a * dt * abs(f) / np.maximum(h, 1e-5) ** (7 / 3)),
            0.0,
        )

    for index, values in enumerate(source):
        remaining = interval
        vin = values[4] if exchange else sum(values[3:5])
        out = over = 0.0
        q[0] = vin * width / (dx * width.sum())
        while remaining > 1e-9:
            count += 1
            check(count <= 60000, "Demasiados pasos 2D. Revisa la resolución, duración y caudales.")
            # Include a dry-front estimate of the upstream critical depth.
            head = max(0.01, float(depth.max()), (float(q[0].max()) ** 2 / G) ** (1 / 3))
            dt = min(remaining, 0.42 * dx / math.sqrt(G * head))
            check(math.isfinite(dt) and dt > 0, "Revisa la estabilidad del cálculo 2D.")
            remaining -= dt
            z = bed + depth
            flux(u, crest, z[:-1], z[1:], ru, dt)
            flux(v, sides, z[:, :-1], z[:, 1:], rv, dt)
            q[-1] = 1.65 * np.maximum(depth[-1] - cfg["tail"], 0) ** 1.5
            if bridge:
                # Thin control section. Reduce free discharge by effective width,
                # switch to submerged orifice flow above soffit and bypass over road.
                a, b = z[m - 1], z[m]
                high = np.maximum(a, b)
                delta = np.maximum(0, high - np.maximum(crest[m - 1], np.minimum(a, b)))
                tunnel = np.maximum(0, soffit - crest[m - 1])
                orifice = np.sign(a - b) * 0.62 * tunnel * np.sqrt(2 * G * delta)
                crestHead = np.minimum(delta, np.maximum(0, high - deck))
                bypass = np.sign(a - b) * 1.65 * crestHead**1.5
                # q already measures flow per unit of total width. Scale only
                # acceleration on partly open faces, not prior momentum twice.
                slot = np.maximum(0, high - crest[m - 1])
                area = slot * opening
                trial = momentum + G * dt / dx * area * (a - b)
                free = trial / (1 + ru[m - 1] * dt * abs(trial) / np.maximum(area, 1e-5) ** (7 / 3))
                gate = np.where(high > soffit, opening * orifice, np.where(area > 1e-5, free, 0))
                q[m] = gate + bypass
            # Cap the sum of four outgoing face volumes by the donor's inventory.
            draw = (
                np.maximum(0, q[1:])
                - np.minimum(0, q[:-1])
                + np.maximum(0, p[:, 1:])
                - np.minimum(0, p[:, :-1])
            )
            limit = np.minimum(1, depth * dx / (dt * np.maximum(draw, 1e-25)))
            sx = np.where(u >= 0, limit[:-1], limit[1:])
            u *= sx
            v *= np.where(v >= 0, limit[:, :-1], limit[:, 1:])
            q[-1] *= limit[-1]
            if bridge:
                momentum = gate * sx[m - 1]
                if layout:
                    budget.advance(momentum, np.minimum(slot, tunnel), dt)
                over += float(np.sum(abs(bypass) * sx[m - 1])) * dx * dt
            if "foundation" in cfg:
                approach(depth, q, dx, m, n, layout["span"], abutment)
            out += float(np.sum(q[-1])) * dx * dt
            depth += dt / dx * (q[:-1] - q[1:] + p[:, :-1] - p[:, 1:])
            np.maximum(depth, 0, out=depth)
            if exchange:
                exchange.advance(depth, index, dt)
            np.maximum(depth, peak, out=peak)
            wet = (depth[m - 1] >= 0.001) & ((opening > 0) if bridge else (width > 0))
            if np.any(wet):
                eta = float(np.max((bed[m - 1] + depth[m - 1])[wet]))
                stage = max(stage, eta) if stage is not None else eta
            # Depth-averaged diagnostic, omit near-dry fronts.
            velocity = np.hypot((q[:-1] + q[1:]) * 0.5, (p[:, :-1] + p[:, 1:]) * 0.5)
            speed = max(speed, float(np.max(np.where(depth >= 0.05, velocity / np.maximum(depth, 0.05), 0))))
        extra = exchange.flush(values, interval) if exchange else []
        if exchange:
            entered += extra[1]
            exited += extra[2]
        entered += vin * interval
        exited += out
        overtopped += over
        storage = float(depth.sum()) * dx**2
        check(abs(entered - exited - storage) < 1e-6 * max(1, entered), "El balance de volumen 2D no cierra.")
        samples.append(values + [out, storage, over] + extra)
    cells = [[int(i), int(j), float(bed[i, j]), float(peak[i, j])] for i, j in zip(*np.where(peak >= 0.01))]
    edge = bool((peak[:, [0, -1]] >= 0.01).any())
    return dict(
        series=samples,
        steps=count,
        wet=cells,
        area=len(cells) * dx**2,
        maxDepth=float(peak.max()),
        speed=speed,
        stage=stage if stage is not None else float(bed[m - 1].min()),
        reached=stage is not None,
        overtopped=overtopped,
        inflow=entered,
        outflow=exited,
        storage=storage,
        edge=edge,
        **(dict(abutment=abutment) if "foundation" in cfg else {}),
        **(dict(sediment=budget.result()) if layout else {}),
    )
