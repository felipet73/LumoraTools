"""Trial reinforced load path for uplifted bases. N, mm, MPa.

The U bars and the transverse reinforcement have separate jobs. This is a
D-region screening model, not resistance credit in the unreinforced checks.
The original local failures stay open for the engineer in charge.
"""

from functools import lru_cache
from math import ceil, floor, hypot, pi, sqrt

import numpy as np

from . import metal_anchor_stm as stm, metal_anchor_audit as audit
from .metal_pedestal import DENSITY, cage_design, evaluate, layout
from .structural_loads import checked

DEFAULTS = dict(
    **audit.DEFAULTS,
    resizeAnchors=False,
    optimizeSTM=False,
    optimizeClosures=False,
    positionCoupler=False,
    cycleProject="",
    customSleeve="",
    customBar="25",
    customOuter=46.0,
    customLength=228.0,
    closureBudget=2.0,
    sleeveOD=1.4,
    sleeveLength=6.0,
    maxRodIn=2.5,
    maxBasePlate=320,
    maxKeySide=1000,
)
# Custom headed F1554 Gr.55, UNC. Verify availability and material certificates.
RODS = ((1.5, 6), (1.75, 5), (2.0, 4.5), (2.25, 4.5), (2.5, 4))
STEEL = (220, 400)  # required minimum Fy, Fu for special plate and key
RAW = ("Cono de tracción", "Llave · rotura de borde", "Hormigón · T + V")


def validate(o):
    audit.validate(o)
    if type(o.get("optimizeClosures", False)) is not bool:
        raise ValueError("Indica si se optimizan cierres")
    if type(o.get("positionCoupler", False)) is not bool:
        raise ValueError("Revisa el tipo de manguito")
    if o.get("optimizeClosures"):
        checked(o["closureBudget"], "Sobremasa permitida", 0, 25)
        checked(o["sleeveOD"], "Diámetro de manguito", 1.1, 3)
        checked(o["sleeveLength"], "Longitud de manguito", 3, 20)
    if type(o.get("resizeAnchors", False)) is not bool:
        raise ValueError("Selecciona el redimensionamiento de anclajes")
    if type(o.get("optimizeSTM", False)) is not bool:
        raise ValueError("Selecciona la optimización de bielas y tirantes 3D")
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


def links(key, cover, fy, inside, o=None):
    """Dedicated closed links around the keyed pocket, with mechanical closure.
    Keep clear of the pocket at rounded corners and of the innermost U.
    """
    for db in (20, 25, 28, 32):
        bend = (3.5 if db <= 25 else 4.5) * db
        gap = max(25, db)
        half = ceil(key["pocket"] / 2 + bend * (1 - 1 / sqrt(2)) + (gap + db / 2) / sqrt(2))
        hardware = o and o.get("optimizeClosures")
        od = ceil(db * o["sleeveOD"]) if hardware else db
        length = ceil(db * o["sleeveLength"]) if hardware else 0
        commercial = hardware and o.get("positionCoupler")
        if commercial:
            if db != 25:
                continue
            # nVent EL25P8. Envelope rounded up from 1.81 and 8.97 in.
            od, length = 46, 228
        elif hardware and o.get("customSleeve", "").strip():
            if str(db) != o["customBar"]:
                continue
            od, length = o["customOuter"], o["customLength"]
            checked(od, "Ø exterior", db + 1, 3 * db)
            checked(length, "Longitud de manguito", db * 2, db * 30)
        # Adjacent levels and rings put closures on different faces.
        # Keep a full clear gap from the next bar and from sleeves two pitches away.
        spacing = max(gap + (db + od) / 2, (gap + od) / 2)
        if hardware and (half < key["pocket"] / 2 + gap + od / 2 or half - bend < length / 2 + gap + od):
            continue
        first = cover + od / 2
        height = key["height"] - 2 * first
        rows = 1 + floor(height / spacing)
        if rows < 2:
            continue
        area = pi * db**2 / 4
        for rings in (1, 2, 3) if hardware else (1, 2):
            spans = [2 * (half + i * ceil(spacing)) for i in range(rings)]
            if spans[-1] / 2 + od / 2 + gap > inside:
                continue
            extra = rows * rings * pi / 4 * (od**2 - db**2) * length * DENSITY
            perimeter = sum(4 * s - (8 - 2 * pi) * bend for s in spans)
            yield dict(
                diameter=db,
                bend=bend,
                spans=spans,
                rows=rows,
                first=first,
                pitch=height / (rows - 1),
                capacity=0.75 * fy * 2 * area * rows * rings,
                kg=rows * perimeter * area * DENSITY + extra,
                **(
                    dict(
                        sleeve=dict(
                            model="EL25P8" if commercial else o.get("customSleeve", "").strip(),
                            od=od,
                            length=length,
                            kg=extra,
                            count=rows * rings,
                            clearance=min(height / (rows - 1), ceil(spacing) if rings > 1 else 1e9)
                            - (db + od) / 2,
                        )
                    )
                    if hardware
                    else {}
                ),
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
            if o.get("vendor") and abs(dia - o["vendor"]["diameterMM"]) > 1e-5:
                continue
            area = pi / 4 * (dia - 0.9743 * 25.4 / tpi) ** 2
            gross = pi * dia**2 / 4
            if -F[:, 2].min() > N * min(0.9 * 379 * area, 0.75 * 0.75 * 517 * gross):
                continue
            edge = ceil(2 * dia / 5) * 5
            rod = (inch, dia, area, gross, ceil(dia + 10))
            head = ceil(2.25 * dia)
            lo = 20 * ceil(max(max(d, b) / 2 + 2 * dia, 3 * dia * (n - 1), key["pocket"] / 2 + 200) / 20)
            hi = 20 * floor(min(B / 2 - 6 * dia, (cage["span"] - cage["diameter"]) / 2 - 200) / 20)
            half_spans = {lo, hi, 20 * floor((lo + hi) / 40)}
            if "box" in key or o.get("optimizeClosures"):
                half_spans.update([hi - 20, hi - 40])
            if o.get("jointCage") == "FAN":
                lo = 5 * ceil(max(max(d, b) / 2 + 2 * dia, 3 * dia * (n - 1), key["pocket"] / 2 + 200) / 5)
                half_spans.update((lo, lo + 5, lo + 10, lo + 20))
            for x in sorted(half_spans):
                if not lo <= x <= hi:
                    continue
                grid = (n, n, x, x, edge, layout(n, n, x, x))
                low = 20 * ceil(max(6 * dia, key["height"] + 75, 500) / 20)
                high = 20 * floor(min(H - max(75, o["cover"]) - dia, 2.5 * (B / 2 - x)) / 20)
                mid = 20 * floor((high + low) / 40)
                extra = 10 * ceil(o.get("hookReserve", 0) / 10)
                depths = {o["vendor"]["embedMM"]} if o.get("vendor") else {low, high, mid, mid + extra}
                for hef in sorted(depths):
                    if low <= hef <= high:
                        yield grid, rod, head, hef


def detail_options(c, grid, head, hef, o, key, demand, F, pins):
    # Necessary lower bound on Tmax for each load case, from equilibrium
    # about either plate edge. Include every possible stock thickness.
    _, _, x, _, edge, centers = grid
    lo, hi = key["arm"] + 100, key["arm"] + o["maxBasePlate"]
    slope = np.column_stack((-F[:, 1], F[:, 0]))
    a, b = F[:, 3:5] + lo * slope, F[:, 3:5] + hi * slope
    moment = np.where(a * b <= 0, 0, np.minimum(abs(a), abs(b))).max(1)
    bound = np.maximum(0, moment / (x + edge) - F[:, 2]) / len(centers)
    for db in (16, 20, 22, 25, 28, 32):
        # Necessary capacity even if the entire face could be used.
        if (bound / (0.75 * c["fy"] * pi * db**2) + demand / key["bearing"]).max() > 1:
            continue
        hp = pins(grid[0], x, head, hef, db)
        if (
            not hp
            or hp["upper"] - hp["hook"] < o.get("hookReserve", 0)
            or hp["embed"] + 180 > o["footMaxH"]
        ):
            continue
        if o.get("jointCage"):
            if o["jointCage"] == "FAN":
                from .metal_key_fan import arrangements
            else:
                from .metal_joint_cage import arrangements

            choices = arrangements(key, c, hp, o)
        else:
            choices = links(key, o["cover"], c["fy"], hp["inside"], o)
        for tie in choices:
            cap = min(tie["capacity"], key["bearing"])
            if (bound / (2 * hp["capacity"]) + demand / cap).max() <= 1:
                yield hp, tie, cap


def details(c, grid, head, hef, o, key, demand, F, pins):
    if "box" not in key or o.get("jointCage"):
        # A cellular lug can be checked independently of enlarged anchor heads.
        # Retain the ordinary head and its pullout, without fan/collar credit.
        for hp, tie, cap in detail_options(c, grid, head, hef, o, key, demand, F, pins):
            yield hp, tie, cap, head, None
        return
    # Skip disks which cannot carry even the mean tension of the group
    # at the most favourable allowed inclination to the vertical ties.
    min_force = max(0, -F[:, 2].min()) / len(grid[-1])
    # The shallowest permissible 3D fan has a vertical direction cosine
    # no greater than cos(25°). Discard undersized head patches early.
    for disk in range(240, 301, 10):
        if 0.75 * 0.85 * 0.6 * o["fc"] * pi / 4 * disk**2 * (np.cos(np.deg2rad(25)) ** 2) < min_force:
            continue
        if disk < head:
            continue
        for hp, tie, cap in detail_options(c, grid, disk, hef, o, key, demand, F, pins):
            for db in (14, 16, 20):
                ring = stm.collars(c, hp, grid[-1], tie, hef, db)
                if ring:
                    yield hp, tie, cap, disk, ring


def closure_checks(T, pull, demand, hp, tie, key, dia, b, o):
    """Actual concurrent forces. Never infer a test resistance from a required value."""
    legs = 2 * tie["rows"] * len(tie["spans"])
    checks = {"Rosca · fluencia": float(T.max()) / (0.9 * 379 * b["area"])}
    if o.get("vendor"):
        product = o["vendor"]
        checks["Perno · resistencia documentada"] = float(T.max()) / (1000 * product["capacityKN"])
        checks["Perno · cobertura de la demanda"] = float(T.max()) / (1000 * product["limitKN"])
    if o.get("linkResistance"):
        cap = min(tie["capacity"], legs * o["linkResistance"] * 1000)
        if not tie.get("fan"):
            cap = min(cap, key["bearing"])
        _, ut, uv = interaction(T, pull, demand, 2 * hp["capacity"], cap)
        checks["Cierre · T + V"] = ut + uv
        if o.get("vendor"):
            limit = min(cap, legs * o["vendor"]["closureKN"] * 1000)
            _, ut, uv = interaction(T, pull, demand, 2 * hp["capacity"], limit)
            checks["Cierre · cobertura de la demanda"] = ut + uv
    if o.get("cyclicRange"):
        checks["Rango por perno"] = float(np.ptp(T, axis=0).max()) / (1000 * o["cyclicRange"])
    if o.get("stretchLength"):
        checks["Longitud libre"] = max(
            8 * dia / o["stretchLength"], o["stretchLength"] / (b["hef"] + b["grout"] + b["thickness"])
        )
    return checks


def candidates(col, F, labels, o, cage, stock, cellular=False, reference=None):
    dim = col["section"][:2]
    d, b = dim[::-1] if col["web"] else dim
    c, cc = cage

    # Independent of lug side and rod grade. Bound cache to a single pedestal.
    @lru_cache(maxsize=384)
    def pins(n, x, head, hef, db):
        return paired(c, layout(n, n, x, x), x, head, hef, o["fc"], db)

    limit = int(o["maxKeySide"] // 20) * 20
    for side in sorted({*range(400, limit + 1, 80), limit}):
        if side + 200 >= c["side"] or 0.8 * side + 200 > c["depth"]:
            continue
        transfer, demand = lug(F, o, side)
        key = transfer[0]
        if max(demand) > key["bearing"]:
            continue
        if cellular:
            section = stm.box_section(F, key, col, o["fc"], STEEL, stock[-1])
            if not section:
                continue
            box, stress = section
            key.update(box=box, kg=box["kg"])
            transfer = (
                key,
                {
                    "Llave · rotura de borde": transfer[1][RAW[1]],
                    "Llave · apoyo local": transfer[1]["Llave · apoyo local"],
                    **stress,
                },
            )
        for grid, rod, head, hef in layouts(F, o, d, b, c, key):
            design = None
            state = {}
            last = None
            n, _, _, _, _, centers = grid
            N = len(centers)
            inch, dia = rod[:2]
            for hp, tie, cap, disk, ring in details(c, grid, head, hef, o, key, demand, F, pins):
                if disk != last:
                    last = disk
                    special = dict(
                        state=state,
                        stock=stock,
                        steel=STEEL,
                        demand=demand,
                        bearing=pi / 4 * (disk**2 - dia**2),
                    )
                    design = evaluate(
                        col, labels, F, o, d, b, c, cc, grid, rod, hef, transfer, special=special
                    )
                    T = special["tensions"]
                    # All remaining disks use this same contact solution.
                    # The breakout-only lower bound excludes disk pullout.
                    if reference and (
                        design["thickness"] >= reference["thickness"]
                        or plate_volume(design) >= plate_volume(reference)
                        or special["breakout"] > reference["transfer"]["unreinforced"]
                    ):
                        break
                    static = max((v, k) for k, v in design["checks"].items() if k not in RAW)
                from .metal_key_fan import demand as tie_demand

                envelope = tie_demand(F, key, tie, demand)
                if tie.get("fan"):
                    # Independent contact and chord, never apply internal splitting
                    # force as extra external pressure on the steel face.
                    cap = tie["capacity"]
                    _, ka, kv = interaction(T, special["pull"], demand, 2 * hp["capacity"], key["bearing"])
                    if ka + kv > 1:
                        continue
                i, ut, uv = interaction(T, special["pull"], envelope, 2 * hp["capacity"], cap)
                peak, critical = max(static, (ut + uv, "Transferencia · T + V"))
                if o.get("optimizeClosures"):
                    constraints = closure_checks(T, special["pull"], envelope, hp, tie, key, dia, design, o)
                    peak, critical = max((peak, critical), max((v, k) for k, v in constraints.items()))
                mass = design["kg"] + tie["kg"] + hp["kg"] + N * special["bearing"] * dia * DENSITY
                detail = None
                if ring:
                    fields, angle = stm.checks(T, hp, centers, ring, o["fc"], disk, dia)
                    values = {k: float(v.max()) for k, v in fields.items()}
                    peak, critical = max((peak, critical), max((v, k) for k, v in values.items()))
                    mass += ring["kg"]
                    detail = dict(
                        box=box,
                        collar=ring,
                        angle=angle,
                        checks=values,
                        governs={k: labels[int(v.argmax())] for k, v in fields.items()},
                    )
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
                    head=disk,
                    links=tie,
                    peak=peak,
                    critical=critical,
                    case=labels[i],
                    t=ut,
                    v=uv,
                    ratio=ut + uv,
                    headForce=float(T[i].max()),
                    lateral=float(envelope[i]),
                    lateralCapacity=cap,
                    kg=mass,
                    unreinforced=design["checks"][RAW[-1]],
                    pinPeak=float(T.max() / (2 * hp["capacity"])),
                )
                if o.get("optimizeClosures"):
                    trial["closureChecks"] = constraints
                    if peak <= 1:
                        tension = np.maximum(special["pull"], T.max(1) / (2 * hp["capacity"]))
                        summary.update(
                            closureKN=float(
                                np.divide(
                                    envelope, 1 - tension, out=np.zeros_like(tension), where=tension < 1
                                ).max()
                            )
                            / (2000 * tie["sleeve"]["count"]),
                            rangeKN=float(np.ptp(T, axis=0).max()) / 1000,
                            ratio=ut + uv,
                            diameter=tie["diameter"],
                            rings=len(tie["spans"]),
                            rows=tie["rows"],
                        )
                if detail:
                    trial["stm"] = detail
                yield rank, summary, design, trial, hp, T


def plate_volume(b):
    return b["width"] * b["height"] * b["thickness"]


def _search(col, F, labels, o, clear, baseline, cellular, reference=None):
    """Reopen all layouts at every block size, independent of the original shortlist."""
    from .metal_foundation import trials

    stock = tuple(range(100, int(o["maxBasePlate"]) + 1, 10))
    count = passing = 0
    winners = {}
    frontier = []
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
            for candidate in candidates(col, F, labels, opts, cage, stock, cellular, reference):
                rank, summary = candidate[:2]
                count += 1
                if reference and (
                    summary["kg"] >= reference["kg"]
                    or candidate[3]["ratio"] > reference["transfer"]["ratio"]
                    or candidate[3]["unreinforced"] > reference["transfer"]["unreinforced"]
                ):
                    continue
                passing += int(summary["peak"] <= 1)
                if o.get("vendor") and o["vendor"]["strategy"] == "MARGIN":
                    rank = (summary["peak"], *rank[1:])
                if "closureKN" in summary and not o.get("vendor"):
                    values = tuple(summary[k] for k in ("kg", "closureKN", "rangeKN", "ratio"))
                    if not any(all(x <= y for x, y in zip(point, values)) for point, _ in frontier):
                        frontier = [
                            (point, row)
                            for point, row in frontier
                            if not all(x <= y for x, y in zip(values, point))
                        ]
                        frontier.append((values, candidate))
                N = summary["count"]
                if N not in winners or rank < winners[N][0]:
                    winners[N] = candidate
    if not winners:
        return None
    results = sorted(winners.values(), key=lambda r: r[0])
    if frontier:
        cheap = results[0][1]
        limit = cheap["kg"] * (1 + o["closureBudget"] / 100)
        # Never sacrifice cyclic demand or the reinforced T+V ratio of the lightest passing layout.
        pool = [
            r
            for (kg, closure, cyclic, ratio), r in frontier
            if kg <= limit and cyclic <= cheap["rangeKN"] and ratio <= cheap["ratio"]
        ]
        best = min(pool, key=lambda r: (r[1]["closureKN"], r[1]["rangeKN"], r[1]["kg"]))
        best[3]["optimization"] = dict(
            budget=o["closureBudget"], lightest=cheap, chosen=best[1], eligible=len(pool)
        )
        results = [best] + [r for r in results if r[1]["count"] != best[1]["count"]]
    return assemble(results, count, passing, baseline, cellular, col, F, labels, o)


def assemble(results, count, passing, baseline, cellular, col, F, labels, o):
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
    collar_kg = 0
    if cellular:
        st = trial["stm"]
        collar_kg = st["collar"]["kg"]
        index = int(T.max(0).argmax())
        diagrams = []
        for j, center in enumerate(design["centers"]):
            row = int(T[:, j].argmax())
            diagrams.append(
                stm.fan(hp, np.array(center), j, st["collar"], design["hef"], T[row, j], labels[row])
            )
        st["fan"] = diagrams[index]
        st["residual"] = max(x["residual"] for x in diagrams)
        st["governs"]["Bielas · ángulo"] = "Geometría"
        design["checks"].update(st["checks"])
        design["governs"].update(st["governs"])
    # Additional nominal dead load net of displaced pedestal concrete.
    # Include the grout bed and exclude the cage already in the RC weight.
    pocket = design["key"]["side"]
    embedded = pocket**2 * design["key"]["height"] + design["count"] * pi / 4 * (
        design["diameter"] ** 2 * design["hef"] + trial["head"] ** 2 * design["diameter"]
    )
    grout = (design["width"] * design["height"] - pocket**2) * o["grout"]
    trial["dead"] = (
        trial["kg"] - collar_kg - hp["kg"] - trial["links"]["kg"] - design["cage"]["kg"]
    ) * 9.81 + (grout - embedded) * 24e-6
    design.update(transfer=trial, search=baseline["search"], kg=trial["kg"])
    trial["audit"] = audit.review(col, design, hp, F, T, labels, o)
    if o.get("verifyPath"):
        trial["_tensions"] = T
    return design, hp


def search(col, F, labels, o, clear, baseline):
    if o.get("jointCage"):
        from .metal_joint_cage import search as coordinate

        return coordinate(col, F, labels, o, clear, baseline)
    solid = _search(col, F, labels, o, clear, baseline, False)
    if not o.get("optimizeSTM"):
        return solid
    ref = solid[0] if solid and solid[0]["transfer"]["peak"] <= 1 else None
    alternative = _search(col, F, labels, o, clear, baseline, True, ref)
    if (
        alternative
        and ref
        and o.get("vendor")
        and o["vendor"]["strategy"] == "MARGIN"
        and alternative[0]["transfer"]["peak"] > ref["transfer"]["peak"]
    ):
        return solid
    if alternative and alternative[0]["transfer"]["peak"] <= 1:
        b = alternative[0]
        st = b["transfer"]["stm"]
        st.update(thickness=b["thickness"], width=b["width"], kg=b["kg"], plateKg=plate_volume(b) * DENSITY)
        if ref:
            st.update(
                reference=dict(
                    kg=ref["kg"],
                    thickness=ref["thickness"],
                    ratio=ref["transfer"]["ratio"],
                    width=ref["width"],
                    plateKg=plate_volume(ref) * DENSITY,
                    unreinforced=ref["transfer"]["unreinforced"],
                )
            )
        return alternative
    if solid:
        reason = "Sin geometría viable con ahorro de acero y espesor sin empeorar T + V"
        if alternative:
            a = alternative[0]["transfer"]
            reason = f"{a['critical']} {a['peak']:.1%}"
        solid[0]["transfer"]["stmNote"] = "Se conserva la llave maciza · " + reason
    return solid
