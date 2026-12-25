"""Trial reinforced load path for uplifted bases. N, mm, MPa.

The U bars and the transverse reinforcement have separate jobs. This is a
D-region screening model, not resistance credit in the unreinforced checks.
The original local failures stay open for the engineer in charge.
"""

from math import ceil, floor, hypot, pi, sqrt

import numpy as np

from .metal_pedestal import DENSITY, cage_design, evaluate, layout
from .structural_loads import checked

DEFAULTS = dict(resizeAnchors=False, maxRodIn=2.5, maxBasePlate=320, maxKeySide=1000)
# Custom headed F1554 Gr.55, UNC. Verify availability and material certificates.
RODS = ((1.5, 6), (1.75, 5), (2.0, 4.5), (2.25, 4.5), (2.5, 4))
STEEL = (220, 400)  # required minimum Fy, Fu for special plate and key
RAW = ("Cono de tracción", "Llave · rotura de borde", "Hormigón · T + V")


def validate(o):
    if type(o.get("resizeAnchors", False)) is not bool:
        raise ValueError("Selecciona el redimensionamiento de anclajes")
    if not o.get("resizeAnchors"):
        return
    if o["anchorMode"] not in ("AUTO", "KEY"):
        raise ValueError("El detalle reforzado requiere permitir llave de cortante")
    for name, low, high in (("maxRodIn", 1.5, 2.5), ("maxBasePlate", 100, 400), ("maxKeySide", 400, 1200)):
        checked(o[name], name, low, high)


def lug(F, o, side):
    """Uniform direct bearing plus a torsional couple on four half-faces.

    Each half-face carries |Mz|/s at eccentricity s/4. Their vectors cancel
    and their moments sum to Mz. Use an absolute sum to bound local demand.
    """
    h = ceil(0.8 * side / 10) * 10
    arm = o["grout"] + h / 2
    ca = (o["pedestal"] - side) / 2
    depth, fc = o["depth"], o["fc"]
    torque = abs(F[:, 5])
    direct = abs(F[:, :2]).sum(1)
    demand = direct + 4 * torque / side
    sigma = 6 * direct * arm / side**3
    tau = 1.5 * direct / side**2 + 4.81 * torque / side**3
    projected = min(depth - h, 1.5 * ca) * min(o["pedestal"], 3 * ca)
    edge = 0.70 * 0.75 * 0.9 * 3.7 * sqrt(fc) * ca**1.5 * projected / (4.5 * ca**2)
    bearing = 0.65 * 0.85 * fc * side * h
    fy, fu = STEEL
    checks = {
        "Llave · flexión y corte": np.hypot(sigma, sqrt(3) * tau) / (0.9 * fy),
        "Llave · CJP E70": (sigma + tau / 0.6) / (0.75 * fu),
        "Llave · apoyo local": demand / bearing,
        "Llave · rotura de borde": demand / edge,
    }
    key = dict(
        side=side,
        height=h,
        arm=arm,
        pocket=side + 50,
        edge=ca,
        bearing=bearing,
        breakout=edge,
        direct=float(np.linalg.norm(F[:, :2], axis=1).max()),
        torque=float(torque.max()),
        kg=side**2 * (o["grout"] + h) * DENSITY,
    )
    return (key, checks), demand


def links(key, cover, fy, inside):
    """Dedicated closed links around the keyed pocket, with mechanical closure.
    Keep clear of the pocket at rounded corners and of the innermost U.
    """
    for db in (20, 25, 28, 32):
        bend = (3.5 if db <= 25 else 4.5) * db
        gap = max(25, db)
        half = ceil(key["pocket"] / 2 + bend * (1 - 1 / sqrt(2)) + (gap + db / 2) / sqrt(2))
        first = cover + db / 2
        height = key["height"] - 2 * first
        rows = 1 + floor(height / (db + gap))
        if rows < 2:
            continue
        area = pi * db**2 / 4
        for rings in (1, 2):
            spans = [2 * (half + i * (db + gap)) for i in range(rings)]
            if spans[-1] / 2 + db / 2 + gap > inside:
                continue
            length = sum(4 * s - (8 - 2 * pi) * bend for s in spans)
            yield dict(
                diameter=db,
                bend=bend,
                spans=spans,
                rows=rows,
                first=first,
                pitch=height / (rows - 1),
                capacity=0.75 * fy * 2 * area * rows * rings,
                kg=rows * length * area * DENSITY,
            )


def paired(cage, centers, x, head, hef, fc, db):
    """Two symmetric inverted U bars per head. Use clear projection boxes,
    including corner turns. No development benefit from transverse steel.
    """
    cover, fy = cage["cover"], cage["fy"]
    r = (3.5 if db <= 25 else 4.5) * db
    offset = ceil(head / 2 + db / 2 + max(25, db))
    dist = hypot(r, offset)
    crown = cover + db / 2
    crack = hef - dist / 1.5
    # Hooked development at the crown. Lower straight development starts
    # at full head depth, covering overlap with neighbouring breakout cones.
    hook = ceil(max(150, 8 * db, 0.24 * fy * db / sqrt(fc)))
    if dist > hef / 2 or crack - cover < hook or crown + r >= crack:
        return
    axes = (abs(centers[:, 0]) < x - 1e-6).astype(int)
    normal = np.eye(2)[axes]
    mid = np.repeat(centers, 2, axis=0) + np.repeat(normal, 2, axis=0) * np.tile(
        [[-offset], [offset]], (len(centers), 1)
    )
    half = np.repeat(1 - normal, 2, axis=0) * r
    outer = float(np.max(abs(mid) + half))
    clearance = (cage["span"] - cage["diameter"]) / 2 - outer
    if clearance < db / 2 + max(25, db):
        return
    gaps = np.maximum(0, abs(mid[:, None] - mid[None, :]) - half[:, None] - half[None, :])
    distances = np.linalg.norm(gaps, axis=2)
    np.fill_diagonal(distances, np.inf)
    spacing = min(2 * r, float(distances.min()))
    heads = np.linalg.norm(np.maximum(0, abs(mid[:, None] - centers[None, :]) - half[:, None]), axis=2)
    if spacing - db < max(25, db) or heads.min() < head / 2 + db / 2 + max(25, db):
        return
    cb = min(spacing / 2, clearance, cage["side"] / 2 - outer)
    ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(2.5, cb / db))))
    end = hef + ld
    area = pi * db**2 / 4
    pins = [
        dict(
            anchor=i // 2 + 1,
            axis=int(axes[i // 2]),
            center=m.tolist(),
            legs=[(m - a).tolist(), (m + a).tolist()],
        )
        for i, (m, a) in enumerate(zip(mid, half))
    ]
    return dict(
        pins=pins,
        diameter=db,
        radius=r,
        crown=crown,
        crack=crack,
        ld=ld,
        hook=hook,
        upper=crack - cover,
        end=end,
        embed=max(0, end - cage["depth"]),
        capacity=0.75 * fy * 2 * area,
        kg=len(mid) * (pi * r + 2 * (end - crown - r)) * area * DENSITY,
        inside=x - offset - db / 2,
    )


def interaction(tension, pull, demand, pair_capacity, lateral_capacity):
    # Deliberately linear even at small ratios. Only compare simultaneous
    # values, never the peak tension in one case with another case's shear.
    t = np.maximum(tension.max(1) / pair_capacity, pull)
    v = demand / lateral_capacity
    i = int((t + v).argmax())
    return i, float(t[i]), float(v[i])


def layouts(F, o, d, b, cage, key):
    """Discrete pitches, rod diameters and embedment depths in this pedestal."""
    B, H = cage["side"], cage["depth"]
    for n in range(2, 6):
        N = 4 * (n - 1)
        if N > o["maxAnchors"]:
            continue
        for inch, tpi in RODS:
            if inch > o["maxRodIn"]:
                continue
            dia = 25.4 * inch
            area = pi / 4 * (dia - 0.9743 * 25.4 / tpi) ** 2
            gross = pi * dia**2 / 4
            if -F[:, 2].min() > N * min(0.9 * 379 * area, 0.75 * 0.75 * 517 * gross):
                continue
            edge = ceil(2 * dia / 5) * 5
            rod = (inch, dia, area, gross, ceil(dia + 10))
            head = ceil(2.25 * dia)
            lo = 20 * ceil(max(max(d, b) / 2 + 2 * dia, 3 * dia * (n - 1), key["pocket"] / 2 + 200) / 20)
            hi = 20 * floor(min(B / 2 - 6 * dia, (cage["span"] - cage["diameter"]) / 2 - 200) / 20)
            for x in sorted({lo, hi, 20 * floor((lo + hi) / 40)}):
                if not lo <= x <= hi:
                    continue
                grid = (n, n, x, x, edge, layout(n, n, x, x))
                low = 20 * ceil(max(6 * dia, key["height"] + 75, 500) / 20)
                high = 20 * floor(min(H - max(75, o["cover"]) - dia, 2.5 * (B / 2 - x)) / 20)
                for hef in sorted({low, high, 20 * floor((high + low) / 40)}):
                    if low <= hef <= high:
                        yield grid, rod, head, hef


def detail_options(c, grid, head, hef, o, key, demand, F):
    # Necessary lower bound on Tmax for each load case, from equilibrium
    # about either plate edge. Include every possible stock thickness.
    _, _, x, _, edge, centers = grid
    lo, hi = key["arm"] + 100, key["arm"] + o["maxBasePlate"]
    slope = np.column_stack((-F[:, 1], F[:, 0]))
    a, b = F[:, 3:5] + lo * slope, F[:, 3:5] + hi * slope
    moment = np.where(a * b <= 0, 0, np.minimum(abs(a), abs(b))).max(1)
    bound = np.maximum(0, moment / (x + edge) - F[:, 2]) / len(centers)
    for db in (16, 20, 22, 25, 28, 32):
        hp = paired(c, centers, x, head, hef, o["fc"], db)
        if not hp or hp["embed"] + 180 > o["footMaxH"]:
            continue
        for tie in links(key, o["cover"], c["fy"], hp["inside"]):
            cap = min(tie["capacity"], key["bearing"])
            if (bound / (2 * hp["capacity"]) + demand / cap).max() <= 1:
                yield hp, tie, cap


def candidates(col, F, labels, o, cage, stock):
    dim = col["section"][:2]
    d, b = dim[::-1] if col["web"] else dim
    c, cc = cage
    limit = int(o["maxKeySide"] // 20) * 20
    for side in sorted({*range(400, limit + 1, 80), limit}):
        if side + 200 >= c["side"] or 0.8 * side + 200 > c["depth"]:
            continue
        transfer, demand = lug(F, o, side)
        key = transfer[0]
        if max(demand) > key["bearing"]:
            continue
        for grid, rod, head, hef in layouts(F, o, d, b, c, key):
            design = None
            n, _, _, _, _, centers = grid
            N = len(centers)
            inch, dia = rod[:2]
            for hp, tie, cap in detail_options(c, grid, head, hef, o, key, demand, F):
                if design is None:
                    special = dict(
                        stock=stock, steel=STEEL, demand=demand, bearing=pi / 4 * (head**2 - dia**2)
                    )
                    design = evaluate(
                        col, labels, F, o, d, b, c, cc, grid, rod, hef, transfer, special=special
                    )
                    T = special["tensions"]
                    static = max((v, k) for k, v in design["checks"].items() if k not in RAW)
                i, ut, uv = interaction(T, special["pull"], demand, 2 * hp["capacity"], cap)
                peak, critical = max(static, (ut + uv, "Transferencia · T + V"))
                mass = design["kg"] + tie["kg"] + hp["kg"] + N * special["bearing"] * dia * DENSITY
                rank = (max(1, peak), mass, c["side"] ** 2 * c["depth"], peak)
                summary = dict(
                    count=N,
                    nx=n,
                    ny=n,
                    inches=inch,
                    hef=hef,
                    key=side,
                    kg=mass,
                    peak=peak,
                    critical=critical,
                )
                trial = dict(
                    head=head,
                    links=tie,
                    peak=peak,
                    critical=critical,
                    case=labels[i],
                    t=ut,
                    v=uv,
                    ratio=ut + uv,
                    headForce=float(T[i].max()),
                    lateral=float(demand[i]),
                    lateralCapacity=cap,
                    kg=mass,
                    unreinforced=design["checks"][RAW[-1]],
                    pinPeak=float(T.max() / (2 * hp["capacity"])),
                )
                yield rank, summary, design, trial, hp, T


def search(col, F, labels, o, clear, baseline):
    """Reopen all layouts at every block size, independent of the original shortlist."""
    from .metal_foundation import trials

    stock = tuple(range(100, int(o["maxBasePlate"]) + 1, 10))
    count = passing = 0
    winners = {}
    for B in trials(o["pedestal"], o["pedestalLimit"]):
        if B > clear:
            continue
        for H in trials(o["depth"], o["depthLimit"]):
            if H > 3 * B:
                continue
            opts = dict(o, pedestal=B, depth=H)
            cage = cage_design(F, opts, plate=stock[-1])
            if not cage:
                continue
            for candidate in candidates(col, F, labels, opts, cage, stock):
                rank, summary = candidate[:2]
                count += 1
                passing += int(summary["peak"] <= 1)
                N = summary["count"]
                if N not in winners or rank < winners[N][0]:
                    winners[N] = candidate
    if not winners:
        return None
    results = sorted(winners.values(), key=lambda r: r[0])
    _, _, design, trial, hp, T = results[0]
    for u in hp["pins"]:
        forces = T[:, u["anchor"] - 1] / 2
        u.update(tension=float(forces.max()), case=labels[int(forces.argmax())])
    hp.update(peak=trial["pinPeak"], case=labels[int(T.max(1).argmax())])
    trial.update(
        tested=count,
        passing=passing,
        options=[r[1] for r in results],
        previous=baseline["checks"][RAW[-1]],
        previousPins=baseline["foundation"]["hairpins"].get("peak"),
        previousCount=baseline["count"],
        previousRod=baseline["inches"],
    )
    # Additional nominal dead load net of displaced pedestal concrete.
    # Include the grout bed and exclude the cage already in the RC weight.
    pocket = design["key"]["side"]
    embedded = pocket**2 * design["key"]["height"] + design["count"] * pi / 4 * (
        design["diameter"] ** 2 * design["hef"] + trial["head"] ** 2 * design["diameter"]
    )
    grout = (design["width"] * design["height"] - pocket**2) * o["grout"]
    trial["dead"] = (trial["kg"] - hp["kg"] - trial["links"]["kg"] - design["cage"]["kg"]) * 9.81 + (
        grout - embedded
    ) * 24e-6
    design.update(transfer=trial, search=baseline["search"], kg=trial["kg"])
    return design, hp
