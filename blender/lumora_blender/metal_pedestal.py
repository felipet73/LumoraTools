"""Finite search for column bases, in N and mm. Preliminary checks only.
NEC-SE-AC 7.5 loads, AISC 360-10 J, partial ACI 318 Appendix D screens.
The single solid shear key and pedestal strut/tie estimates are separate
engineering filters. Never waive concrete breakout for an ordinary cage.
"""

from math import ceil, floor, pi, sqrt
import numpy as np

from .metal_base import contact, concrete, RODS, PLATES
from .metal_member import E, GRADES
from .structural_loads import checked

# nx,ny stations along edges. Keep all internal grid points empty.
GRIDS = ((2, 2), (3, 2), (2, 3), (3, 3), (4, 4), (5, 5))
DENSITY = 7.85e-6


def layout(nx, ny, x, y):
    return np.array(
        [
            (u, v)
            for i, u in enumerate(np.linspace(-x, x, nx))
            for j, v in enumerate(np.linspace(-y, y, ny))
            if i in (0, nx - 1) or j in (0, ny - 1)
        ]
    )


def shear_forces(F, centers, keyed):
    """Rigid group, no friction. A key receives 100% direct V, never Mz."""
    tangent = np.column_stack((-centers[:, 1], centers[:, 0]))
    shear = F[:, None, 5:6] * tangent / np.sum(centers**2)
    return shear if keyed else shear + F[:, None, :2] / len(centers)


def shift(F, arm):
    # Given a support reaction at the node, find equivalent M at z = -arm.
    loads = F[:, 2:5].astype(float, copy=True)
    loads[:, 1] -= F[:, 1] * arm
    loads[:, 2] += F[:, 0] * arm
    return loads


def key_options(F, o, limit):
    """One square solid lug, CJP, no friction/confinement. Each full face
    carries its normal component. Check the common root in biaxial bending.
    Conservative single-edge proxy, not a 17.11 qualification.
    """
    block, depth, fc, grout = o["pedestal"], o["depth"], o["fc"], o["grout"]
    fy, fu = GRADES[o["grade"]]
    direct = np.linalg.norm(F[:, :2], axis=1)
    combined = abs(F[:, :2]).sum(1)
    for side in range(60, min(440, int(limit)) + 1, 20):
        h = ceil(0.8 * side / 10) * 10
        if h + max(75, o["cover"]) > depth:
            continue
        arm = grout + h / 2
        ca = (block - side) / 2
        # Lower-bound projected breakout screen using only a central strip,
        # clipped at the pedestal bottom. No benefit for compression.
        av = min(depth - h, 1.5 * ca) * min(block, 3 * ca)
        edge = 0.70 * 0.75 * 0.9 * 3.7 * sqrt(fc) * ca**1.5 * av / (4.5 * ca**2)
        bearing = 0.65 * 0.85 * fc * side * h
        sigma = combined * arm * 6 / side**3
        tau = 1.5 * direct / side**2
        checks = {
            "Llave · flexión y corte": np.hypot(sigma, sqrt(3) * tau) / (0.9 * fy),
            "Llave · CJP E70": sigma / (0.75 * min(fu, 490)) + tau / (0.75 * 0.6 * min(fu, 490)),
            "Llave · apoyo local": combined / bearing,
            "Llave · rotura de borde": combined / edge,
        }
        yield (
            dict(
                side=side,
                height=h,
                arm=arm,
                pocket=side + 50,
                edge=ca,
                bearing=bearing,
                breakout=edge,
                direct=float(max(direct)),
                kg=side**2 * (grout + h) * DENSITY,
            ),
            checks,
        )


def select_key(F, o, limit):
    best = None
    for k, checks in key_options(F, o, limit):
        # Size the stock section for local actions even when the edge fails.
        local = max(float(max(v)) for name, v in checks.items() if "borde" not in name)
        peak = max(local, float(max(checks["Llave · rotura de borde"])))
        rank = (max(1, local), peak)
        if not best or rank < best[0]:
            best = rank, k, checks
        if peak <= 1:
            break
    return best[1:] if best else None


def cage_design(F, o, plate=100):
    """Perimeter bars, uniform closed ties. Elastic distribution of uplift and
    biaxial bending to steel alone. Closed truss for V+T, no concrete Vc.
    Use the maximum trial plate thickness for the shear lever arm.
    """
    B, H, fc, fy, c = o["pedestal"], o["depth"], o["fc"], o["cageFy"], o["cover"]
    L = shift(F, H + o["grout"] + plate)
    # Check both ends. Use both moments concurrently, including sign reversals.
    moment = np.maximum(abs(L[:, 1:]), abs(F[:, 3:5])).sum(1)
    compression = np.maximum(0, F[:, 2])
    V = abs(F[:, :2]).sum(1)
    torsion = abs(F[:, 5])
    options = []
    for link in (10, 12, 14, 16, 18, 20):
        core = B - 2 * c - link
        if core <= 0 or H <= 2 * c + link:
            continue
        ao = 0.85 * core**2
        At = pi * link**2 / 4
        for db in (16, 18, 20, 22, 25, 28, 32, 36):
            # Keep the corner bars inside the 3.5db centreline bend radius.
            inset = 3.5 * link - (3.5 * link - (link + db) / 2) / sqrt(2)
            span = core - 2 * inset
            if span < 3 * db:
                continue
            d = (B + span) / 2
            # Sum of truss demands on the most loaded leg (theta=45 deg).
            demand = V / (2 * d) + torsion / (2 * ao)
            vs = 0.75 * 0.66 * sqrt(fc) * B * d
            # Minimum transverse steel for shear, independent of strength demand.
            minimum = max(0.062 * sqrt(fc), 0.35) * B / (2 * fy)
            max_pitch = min(150, 6 * db, core / 2, d / 2, At / max(minimum, max(demand) / (0.75 * fy)))
            pitch = max(ceil((link + 25) / 5) * 5, 5 * floor(max_pitch / 5))
            intervals = max(1, ceil((H - 2 * c - link) / pitch))
            spacing = (H - 2 * c - link) / intervals
            if spacing < link + 25:
                continue
            first = max(2, ceil(span / 200) + 1)
            last = min(21, 1 + floor(span / (db + max(40, 1.5 * db))))
            for n in range(first, last + 1):
                count = 4 * (n - 1)
                area = count * pi * db**2 / 4
                rho = area / B**2
                if rho < 0.01:
                    continue
                if rho > 0.06:
                    break
                # Jx=Jy for a perimeter ring. Divide the applied axial tension
                # uniformly, then add absolute corner stress and torsional steel.
                J = (
                    (
                        n * 2 * (span / 2) ** 2
                        + 2 * sum(v * v for v in np.linspace(-span / 2, span / 2, n)[1:-1])
                    )
                    * pi
                    * db**2
                    / 4
                )
                normal = np.maximum(0, -F[:, 2]) / area + moment * span / (2 * J)
                longitudinal = normal / (0.9 * fy) + torsion * 4 * core / (2 * ao * 0.75 * fy * area)
                checks = {
                    "Pedestal · barras y torsión": longitudinal,
                    "Pedestal · compresión y flexión": compression
                    / (0.65 * 0.80 * 0.85 * fc * (B**2 - area))
                    + moment * span / (2 * J * 0.65 * fy),
                    "Pedestal · estribos V + T": demand * spacing / (0.75 * At * fy),
                    "Pedestal · biela": (2 * d * demand) / vs,
                    "Pedestal · separación": np.full(len(F), spacing / max_pitch),
                }
                peak = max(float(max(u)) for u in checks.values())
                # Nominal quantities inside the pedestal, excluding laps and footing.
                kg = ((H - c) * area + (intervals + 1) * (4 * core + 20 * link) * At) * DENSITY
                # Straight, uncoated vertical bars in normal-weight concrete.
                cb = min((B - span) / 2, span / (2 * (n - 1)))
                ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(cb / db, 2.5))))
                cage = dict(
                    ld=ld,
                    count=count,
                    stations=n,
                    diameter=db,
                    span=span,
                    link=link,
                    core=core,
                    cover=c,
                    pitch=spacing,
                    ties=intervals + 1,
                    area=area,
                    rho=rho,
                    kg=kg,
                    peak=peak,
                    fy=fy,
                    depth=H,
                    side=B,
                )
                options.append(((max(1, peak), kg), cage, checks))
                if peak <= 1:
                    break
    if not options:
        return None
    return min(options, key=lambda a: a[0])[1:]


def evaluate(col, labels, F, o, d, b, cage, cage_checks, grid, rod, hef, transfer, *, special=None):
    nx, ny, x, y, edge, centers = grid
    inch, dia, area, gross, hole = rod
    key, key_checks = transfer
    B, H, fc = o["pedestal"], o["depth"], o["fc"]
    fy, fu = GRADES[o["grade"]]
    stock = PLATES
    if special:
        # Custom heavy plate. The fitted lug transfers Vx, Vy and Mz.
        fy, fu = special["steel"]
        stock = special["stock"]
    W, L = 2 * (x + edge), 2 * (y + edge)
    ca = B / 2 - max(x, y)
    n = len(centers)
    shear = shear_forces(F, centers, key is not None)
    v = np.linalg.norm(shear, axis=2)
    if special:
        v.fill(0)
    group = v.sum(1)
    vmax = v.max(1)
    ft = min(0.75 * 0.75 * 517 * gross, 0.75 * 517 * area)
    fv = min(0.75 * 0.45 * 517 * gross, 0.65 * 0.6 * 517 * area)
    # Full shear eccentricity including grout. Re-solve contact at the
    # selected plate thickness, increasing only within the stocked series.
    stiff = E * area / hef * min(W, L) / (4700 * sqrt(fc))
    strip = min(2 * edge, 2 * x / (nx - 1), 2 * y / (ny - 1)) - hole
    m = max((W - 0.95 * d) / 2, (L - 0.80 * b) / 2, 0.25 * sqrt(d * b))
    # A larger integral head changes pullout and mass, not the axial springs.
    # Cache only within one trial layout, embedment and rod section.
    state = special.get("state", {}) if special else {}
    t = stock[0]
    while not state:
        arm = t + (key["arm"] if key else o["grout"])
        q, T = contact(W, L, centers, shift(F, arm), stiff, key["pocket"] if key else 0)
        tmax = T.max(1)
        # Include local key moment in a strip of effective width side.
        lug = abs(F[:, :2]).sum(1) * key["arm"] / key["side"] if key else 0
        if special:
            lug = special["demand"] * key["arm"] / key["side"]
        moment = q * m * m / 2 + tmax * m / strip + lug
        if key and "box" in key:
            from .metal_anchor_stm import plate_moment

            moment = plate_moment(key["box"], key["side"], W, x, strip, q, tmax, lug)
        req = np.sqrt(4 * moment / (0.9 * fy))
        size = next((k for k in stock if k >= max(req)), stock[-1])
        if size <= t:
            break
        t = size
    if state:
        t, arm, req, q, T, tension, edge_shear, pry = state["result"]
        tmax = T.max(1)
    else:
        tension, edge_shear, pry = concrete(fc, B, H, centers, dia, hef, T)
        state["result"] = t, arm, req, q, T, tension, edge_shear, pry
    bearing = special["bearing"] if special else (1.6**2 - 1) * gross
    pull = tmax / (0.70 * 0.75 * 8 * fc * bearing)
    # All concrete paths are treated as interacting. No anchor or key
    # breakout relief for the provided nominal pedestal cage.
    interaction = np.maximum(tension, pull) + group / min(edge_shear, pry)
    if key:
        interaction += key_checks["Llave · rotura de borde"]
    # No lateral bracing credited to grout. Elastic screen at equivalent thread root.
    root = 2 * sqrt(area / pi)
    stress = T / area + v * o["grout"] / (pi * root**3 / 32)
    checks = {
        "Barra · tracción y flexión": (stress / (0.9 * 379)).max(1),
        "J8 · apoyo": q / (0.65 * 0.85 * fc),
        "Placa · flexión": (req / t) ** 2,
        "J3 · borde de placa": vmax / (0.75 * fu * t * min(1.2 * (edge - hole / 2), 2.4 * dia)),
        "Acero · T + V": (T / ft + v / fv).max(1),
        "Cono de tracción": tension,
        "Extracción": pull,
        "Rotura de borde": group / edge_shear,
        "Desprendimiento": group / pry,
        "Hormigón · T + V": interaction,
        **key_checks,
        **cage_checks,
    }
    if special:
        # Retain all unreinforced breakout checks. Expose the concurrent
        # arrays only to the sizing routine, never in the stored scene.
        special.update(
            tensions=T, pull=pull, breakout=float((tension + key_checks["Llave · rotura de borde"]).max())
        )
    indices = {k: int(np.argmax(v)) for k, v in checks.items()}
    peaks = {k: float(v[indices[k]]) for k, v in checks.items()}
    critical = max(peaks, key=peaks.get)
    i = indices[critical]
    kg = (
        (W * L * t + n * gross * (hef + t + o["grout"] + 2.5 * dia)) * DENSITY
        + (key["kg"] if key else 0)
        + cage["kg"]
    )
    return dict(
        name=col["name"],
        node=col["i"],
        width=W,
        height=L,
        thickness=t,
        diameter=dia,
        inches=inch,
        hef=hef,
        edge=ca,
        hole=hole,
        x=x,
        y=y,
        area=area,
        peak=peaks[critical],
        critical=critical,
        case=labels[i],
        actions=F[i].tolist(),
        pressure=float(max(q)),
        tension=float(T.max()),
        shear=float(v.max()),
        ft=ft,
        fv=fv,
        checks=peaks,
        governs={k: labels[j] for k, j in indices.items()},
        nx=nx,
        ny=ny,
        count=n,
        centers=centers.tolist(),
        kg=kg,
        key=key,
        cage=cage,
        grout=o["grout"],
        arm=arm,
        contactActions=shift(F[i : i + 1], arm)[0].tolist(),
    )


def optimize(col, labels, F, o, d, b, retained=None):
    B, H = o["pedestal"], o["depth"]
    cover = checked(o["cover"], "recubrimiento", 40, 100)
    checked(o["grout"], "grout", 0, 75)
    checked(o["cageFy"], "fy de armadura", 280, 420)
    limit = checked(o["maxAnchors"], "número máximo de anclajes", 4, 16)
    if int(limit) != limit:
        raise ValueError("Número de anclajes no entero")

    def fail(message):
        return dict(name=col["name"], node=col["i"], error=message)

    if H > 3 * B:
        return fail("Altura mayor que tres lados · analizar como columna")
    reinforcement = cage_design(F, o)
    if reinforcement is None:
        return fail("No cabe una jaula con recubrimiento, cuantía y separación admisibles")
    cage, cage_checks = reinforcement
    best = {}
    options = passing = 0
    cache = {}
    for inch, tpi in RODS:
        dia = 25.4 * inch
        area = pi / 4 * (dia - 0.9743 * 25.4 / tpi) ** 2
        gross = pi * dia**2 / 4
        hole = ceil(dia + 6)
        rod = inch, dia, area, gross, hole
        edge = ceil(max(55, 2 * dia) / 5) * 5
        gap = ceil(max(55, 1.65 * dia) / 5) * 5
        for nx, ny in GRIDS:
            count = 2 * (nx + ny - 2)
            previous = [
                r["hef"] for r in retained or [] if (r["inches"], r["nx"], r["ny"]) == (inch, nx, ny)
            ]
            if retained and not previous:
                continue
            if count > limit:
                continue
            x, y = [5 * ceil(max(a / 2 + gap, 3 * dia * (k - 1)) / 5) for a, k in ((d, nx), (b, ny))]
            ca = B / 2 - max(x, y)
            # Keep the complete anchor heads clear of the perimeter cage.
            if ca < max(100, 6 * dia, edge + 30, (B - cage["span"] + cage["diameter"]) / 2 + 25 + dia):
                continue
            centers = layout(nx, ny, x, y)
            grid = nx, ny, x, y, edge, centers
            # Reserve the pocket, erection space and a bearing strip on all sides.
            width = min(2 * min(x, y) - 2 * (dia + 25) - 50, 2 * (min(x, y) + edge) * 0.65 - 50)
            # Short / intermediate / deep stock lengths in 20 mm increments.
            lo = 20 * ceil(max(160, 6 * dia) / 20)
            hi = 20 * floor(min(H - dia - max(75, cover), 2.5 * ca, 600) / 20)
            if lo > hi:
                continue
            for hef in sorted({*previous, hi} if retained else {lo, 20 * floor((hi + lo) / 40), hi}):
                if not lo <= hef <= hi:
                    continue
                paths = [] if o["anchorMode"] == "KEY" else [(None, {})]
                if o["anchorMode"] != "RODS":
                    # A shallower embedment must limit the key selection itself.
                    height = 10 * floor((hef - max(50, dia)) / 10)
                    size = 20 * floor(min(width, height / 0.8) / 20)
                    if size not in cache:
                        cache[size] = select_key(F, o, size)
                    if cache[size]:
                        paths.append(cache[size])
                for transfer in paths:
                    r = evaluate(col, labels, F, o, d, b, cage, cage_checks, grid, rod, hef, transfer)
                    options += 1
                    passing += int(r["peak"] <= 1)
                    k = (count, bool(r["key"]))
                    # A passing alternative always wins. Among adequate candidates
                    # minimize estimated steel mass, then utilization. Otherwise
                    # minimize exceedance, including ties caused by a common cage.
                    rank = (
                        max(1, r["peak"]),
                        max(
                            [1] + [u for name, u in r["checks"].items() if not name.startswith("Pedestal")]
                        ),
                        r["kg"],
                        r["peak"],
                    )
                    if k not in best or rank < best[k][0]:
                        best[k] = (rank, r)
    if not best:
        return fail("Sin geometría viable · revisar dimensiones, cajeado, recubrimiento y profundidad")
    order = sorted(best.values(), key=lambda v: v[0])
    result = order[0][1]
    result["search"] = dict(
        mode=o["anchorMode"],
        tested=options,
        passing=passing,
        alternatives=[
            dict(
                count=r["count"],
                nx=r["nx"],
                ny=r["ny"],
                inches=r["inches"],
                hef=r["hef"],
                key=r["key"]["side"] if r["key"] else 0,
                kg=r["kg"],
                peak=r["peak"],
                critical=r["critical"],
            )
            for _, r in order
        ],
    )
    return result
