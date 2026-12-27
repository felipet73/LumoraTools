"""Alternative steel tie-down to cast-in pile jackets. mm, kN, kN m.
Independent static screen. No concrete cone or geotechnical resistance is
assigned to a free tendon. The original anchorage remains a separate trial.
"""

from math import pi, sqrt
import numpy as np
from . import metal_base as plate, metal_cap_frames as frame
from .metal_member import GRADES
from . import metal_jacket_fit as fit, metal_jacket_ribs as ribs

MODES = {"COMPACT": 6, "EVEN": 7, "RESERVE": 9}
DEFAULTS = {"LIGHT": "COMPACT", "BALANCED": "EVEN", "RESERVE": "RESERVE"}
REPLACED = {"PIN", "COLLAR", "HEAD", "SECONDARY"}
DENSITY = 7.85e-6


def validate(g):
    if "ribPlan" in g:
        plan = g["ribPlan"]
        if (
            "contactMesh" not in g
            or not isinstance(plan, dict)
            or plan.keys() != g["supports"].keys()
            or any(not isinstance(v, str) or v not in ribs.GOALS for v in plan.values())
        ):
            raise ValueError("Revisa el objetivo de los nervios por apoyo.")
    if "jacketFit" in g:
        goals = g["jacketFit"]
        if (
            not isinstance(goals, dict)
            or goals.keys() != g["supports"].keys()
            or any(not isinstance(v, str) or v not in fit.GOALS for v in goals.values())
        ):
            raise ValueError("Estrategia de holgura incorrecta.")
    plan = g["pileTie"]
    if (
        "capFrame" not in g
        or not isinstance(plan, dict)
        or plan.keys() != g["supports"].keys()
        or any(not isinstance(m, str) or m not in MODES for m in plan.values())
    ):
        raise ValueError("Elige el detalle de camisa por apoyo.")


def box_post(part, x, name, depth, width, t, z, base, link, h, d, T, B, fy, fu):
    """Welded rectangular box with full diaphragms at each load station."""
    height = z - base + link
    for sign in (-1, 1):
        part("Ala", x + sign * (depth - t) / 2, (z + base) / 2, t, width, height, [name])
        part("Alma", x, (z + base) / 2, depth - 2 * t, t, height, [name], sign * (width - t) / 2)
    diaph = max(2 * t, 70)
    for k in (z, -d, d - h, base):
        part("Diafragma", x, k, depth - 2 * t, width - 2 * t, diaph, [name])
    S = (width * depth**3 - (width - 2 * t) * (depth - 2 * t) ** 3) / (6 * depth)
    M = np.maximum(abs(T) * (z + d), abs(B) * (d - h - base))
    V = np.maximum(abs(T), abs(B))
    stress = 1000 * M / S
    tau = 1000 * V / (2 * t * (depth - 2 * t))
    # Compactness screen and diaphragm/web force transfer at each pad.
    slender = max((width - 2 * t) / 1.12, (depth - 2 * t) / 2.42) / (t * sqrt(200000 / fy))
    local = abs(T + B) * 1000 / ((width - 2 * t) * diaph)
    ratio = np.maximum(slender, np.maximum(np.hypot(stress, sqrt(3) * tau), local) / (0.9 * fy))
    return ratio, np.maximum(stress + tau / 0.6, local / 0.6) / (0.75 * min(490, fu))


def channels(bars, center, points, h):
    """Available radius through the full height. Projecting an entire
    oblique chord onto XY is conservative at either end of the sleeve."""
    free = np.full(len(points), np.inf)
    low, high = points.min(0), points.max(0)
    # Sorted projected segments sharply reduce the cost of a whole-plate search.
    order = np.argsort(points[:, 0])
    x = points[order, 0]
    for bar in bars:
        pts = np.array(bar["points"], float)
        wall = bar["db"] / 2 + bar.get("pad", 0)
        padding = wall + max(60, 1.5 * bar["db"]) + 85
        if (
            pts[:, 2].max() < -h - wall - 50
            or np.any(pts[:, :2].min(0) - center > high + padding)
            or np.any(pts[:, :2].max(0) - center < low - padding)
        ):
            continue
        for a, b in zip(pts[:-1, :2] - center, pts[1:, :2] - center):
            subset = order[
                np.searchsorted(x, min(a[0], b[0]) - padding) : np.searchsorted(
                    x, max(a[0], b[0]) + padding, side="right"
                )
            ]
            subset = subset[
                (free[subset] >= 17)
                & (points[subset, 1] >= min(a[1], b[1]) - padding)
                & (points[subset, 1] <= max(a[1], b[1]) + padding)
            ]
            if not len(subset):
                continue
            v = b - a
            dx = points[subset] - a
            t = np.clip((dx @ v) / max(1e-9, v @ v), 0, 1)
            gap = np.linalg.norm(dx - t[:, None] * v, axis=1) - wall
            if v @ v < 1e-9:
                gap -= max(60, 1.5 * bar["db"])
            free[subset] = np.minimum(free[subset], gap)
    return free


def route(bars, center, host, h, R, section):
    # Search around the former anchor axes and between the outer rows.
    half = np.array(host["plate"]) / 2
    src = np.array(host["anchors"])
    corners = np.max(abs(src), axis=0)
    add = plate.SIGNS * corners * [1, 0.60]
    delta = np.mgrid[-68:69:2, -68:69:2].reshape(2, -1).T
    stations = np.vstack((src, add))
    pts = (stations[:, None] + delta).reshape(-1, 2)
    feasible = (np.linalg.norm(pts, axis=1) >= R + 51) & ((abs(pts) + 36 <= half).all(1))
    if not feasible.any():
        raise ValueError("Placa insuficiente para la camisa.")
    clear = np.zeros(len(pts))
    clear[feasible] = channels(bars, center, pts[feasible], h)
    gap = np.minimum(half - abs(pts), np.inf).min(1)
    radius = np.linalg.norm(pts, axis=1)
    column = np.maximum(abs(pts) - np.array(section) / 2, 0)
    # Reserve a 3 mm radial duct and at least 2 mm from crossed bars.
    # Nut radius = db. Keep the full nut off the jacket weld and plate edge.
    usable = np.minimum.reduce(
        [2 * (clear - 5), gap - 12, radius - R - 27, np.linalg.norm(column, axis=1) - 15]
    )
    codes = np.array([0, 24, 26, 28, 30, 32, 34, 36, 40, 45, 50, 52, 54, 56, 60])
    size = codes[np.maximum(0, np.searchsorted(codes, usable, side="right") - 1)]
    keep = []
    for block in np.split(np.arange(len(pts)), len(stations)):
        for i in block[np.lexsort((np.linalg.norm(delta, axis=1), -usable[block], -size[block]))]:
            if not size[i]:
                break
            if any(np.linalg.norm(pts[i] - pts[j]) < max(126, size[i] + size[j] + 30) for j in keep):
                continue
            keep.append(i)
            break
    w = pts[keep]
    if len(w) < 4 or np.linalg.matrix_rank(w - w.mean(0)) < 2:
        raise ValueError("No se encuentran cuatro pasos independientes alrededor del pilote.")
    return w, size[keep].astype(float), float(np.min(clear[keep] - size[keep] / 2 - 3))


def prepare(r, bars, xyz, bottom, cage, actions=None):
    g = r["layout"]
    h = g["cap"][4]
    R = r["pileD"] / 2
    ties = {}
    for name, s in g["supports"].items():
        center = np.asarray(r["ref"][name]["xy"], float)
        matches = [k for k, idx in enumerate(bottom) if np.linalg.norm(center - xyz[idx, :2]) < 1e-5]
        if len(matches) != 1:
            raise ValueError(name + " · se requiere un pilote coaxial único para una camisa directa.")
        j = matches[0]
        seat = cage["rows"][j]
        count = MODES[g["pileTie"][name]]
        # No reduction in the cage. The radial ribs fit outside its envelope.
        reach = 200 + 160 * (count - 1) + 50
        if seat["modelMM"] < reach or R <= 120:
            raise ValueError(name + " · zona de camisa insuficiente.")
        for b in bars:
            pts = np.asarray(b["points"])
            if np.max(pts[:, 2]) < -h - reach - 50 or np.min(pts[:, 2]) > -h + 50:
                continue
            rad = np.linalg.norm(pts[:, :2] - center, axis=1)
            if np.min(rad) < R + 20 and np.max(rad) + b["db"] / 2 + b.get("pad", 0) > R - 45 - 27 + 1e-6:
                raise ValueError(name + " · interferencia de nervios con la jaula del fuste.")
        routing = {}
        args = (bars, center, s, h, R, r["ref"][name]["section"])
        if actions is None:
            w, d, free = route(*args)
        else:
            strategy = g["jacketFit"][name]
            required = r.get("_jacketStudy", {}).get("gapMM", 5)
            forces = actions[name]

            def evaluate(w, d):
                sample = dict(name=name, seat=seat, flange=165, count=count, w=w, db=d)
                return transfer(r, sample, None, forces, None, None, None, None)

            (w, d, gaps), attempts = fit.choose(fit.field(*args), strategy, required, evaluate)
            free = float(gaps.min())
            routing = dict(
                strategy=strategy,
                requiredMM=required,
                shortfallMM=max(0.0, required - free),
                attempts=attempts,
                spacingMM=float(min(np.linalg.norm(w[i] - w[j]) for i in range(len(w)) for j in range(i))),
                nutGapMM=float(
                    min(np.linalg.norm(w[i] - w[j]) - d[i] - d[j] for i in range(len(w)) for j in range(i))
                ),
            )
            routing["gapsMM"] = gaps.tolist()
        cap = g["cap"]
        t = g["thickness"]
        top = g["depth"] + r["grout"] + t
        flange = 165
        outer = float(np.max(np.linalg.norm(w, axis=1) + d) + 35)
        if routing:
            routing["cageGapMM"] = fit.sleeve_space(bars, center, h, reach, R, outer)
        if np.any(abs(center - cap[:2]) + outer > np.array(cap[2:4]) / 2):
            raise ValueError(name + " · corona fuera de la planta del encepado.")
        for other in bottom:
            if other == bottom[j]:
                continue
            distance = np.linalg.norm(xyz[other, :2] - center)
            if distance < outer + R + 27 or any(
                u["index"] == other and distance < outer + u["outer"] + 27 for u in ties.values()
            ):
                raise ValueError("Coronas contiguas sin holgura.")
        pieces = []

        def add(kind, xy, z0, z1, ri, ro, holes=()):
            area = pi * (ro**2 - ri**2 - sum(v[2] ** 2 for v in holes))
            if area <= 0 or z1 <= z0:
                raise ValueError("Sección anular inválida.")
            pieces.append(
                dict(
                    id=f"TD-{j + 1}-{len(pieces) + 1}",
                    kind=kind,
                    xyz=[*map(float, xy), (z0 + z1) / 2],
                    height=z1 - z0,
                    inner=ri,
                    outer=ro,
                    holes=holes,
                    kg=float(area * (z1 - z0) * DENSITY),
                )
            )

        holes = [[*map(float, pt), float(db / 2 + 3)] for pt, db in zip(w, d)]
        add("Camisa", center, -h - reach, -h, R, R + 20)
        add("Corona", center, -h - 30 - flange, -h - 30, R + 20, outer, holes)
        for level in range(count):
            z = -h - 200 - 160 * level
            add("Nervio", center, z - 12, z + 12, R - 45, R)
        for pt, db in zip(w, d):
            end = -h - 30 - flange
            add("Tirante", center + pt, end - 1.25 * db, top + 1.25 * db, 0, db / 2)
            add("Tuerca", center + pt, end - db, end, db / 2, db)
            add("Tuerca", center + pt, top, top + db, db / 2, db)
        ties[name] = dict(
            index=bottom[j],
            name=name,
            center=center,
            outer=outer,
            seat=seat,
            db=d,
            w=w,
            count=count,
            free=free,
            routing=routing,
            pieces=pieces,
            holes=holes,
            flange=flange,
        )
    return ties


def clearance(r, parts, ties):
    """Check the full reserved volumes, including spaces inside the box."""
    h = r["layout"]["cap"][4]
    for site in ties.values():
        for q in parts:
            lo = np.subtract(q["xyz"], np.divide(q["size"], 2))
            hi = np.add(lo, q["size"])
            if hi[2] < -h - 300:
                continue
            xy = site["center"]
            if lo[2] < -h and np.linalg.norm(xy - np.clip(xy, lo[:2], hi[:2])) < site["outer"] + 27:
                raise ValueError("Corona y montante sin holgura.")
            if (
                np.min(
                    np.linalg.norm(xy + site["w"] - np.clip(xy + site["w"], lo[:2], hi[:2]), axis=1)
                    - site["db"]
                )
                < 10
            ):
                raise ValueError("Tirante demasiado próximo a una barra del marco.")


def transfer(r, data, ctr, F, a, C, cases, gamma):
    g = r["layout"]
    name = data["name"]
    host = g["supports"][name]
    fc = min(data["seat"]["fcMPa"], r["assumptions"]["fcMPa"])
    fy, fu = GRADES[r["assumptions"]["grade"]]
    width = np.array(host["plate"])
    w = data["w"]
    d = data["db"]
    area = pi * d**2 / 4
    h = g["cap"][4]
    z = g["depth"]
    top = z + r["grout"] + g["thickness"]
    length = top + h + 30 + data["flange"]
    k = 200000 * area / length * min(width) / (4700 * sqrt(fc))
    # Duct openings are excluded from concrete bearing, including any
    # cell that intersects the reservation. No headed-anchor resistance.
    q, T, xy, N = plate.contact(
        *width,
        w,
        -F[:, 2:5] * [1e3, 1e6, 1e6],
        k,
        openings=[(*pt, db + 6, db + 6) for pt, db in zip(w, d)],
        return_cells=True,
    )
    if data.get("sizing"):
        return T
    # Threaded rods. Explicit provisional Fu=517 MPa and net area 0.75 Ag.
    rod = (T / (0.75 * 0.75 * 517 * area)).max(1)
    nut = (T / (0.9 * fy * pi * (d**2 - (d / 2 + 3) ** 2))).max(1)
    radius = r["pileD"] / 2
    arm = np.linalg.norm(w, axis=1) - radius - 20
    distance = np.linalg.norm(w[:, None] - w[None], axis=2)
    np.fill_diagonal(distance, np.inf)
    pitch = np.minimum(distance.min(1), 2 * (width / 2 - abs(w)).min(1))
    net = pitch - d - 6
    if net.min() <= 0:
        raise ValueError("Ligamento de placa insuficiente.")
    flange = 6 * (T * arm / net).max(1) / (0.9 * fy * data["flange"] ** 2)
    depth, breadth = r["ref"][name]["section"]
    m = max((width[0] - 0.95 * depth) / 2, (width[1] - 0.8 * breadth) / 2, 0.25 * sqrt(depth * breadth))
    bending = 4 * (q * m * m / 2 + (T / net).max(1) * m) / (0.9 * fy * g["thickness"] ** 2)
    # Elastic ring transfer N/A ± M/S at the outer radius. Both faces of
    # internal ribs must bear under reversal. 25% imbalance between ribs.
    axial = T.sum(1)
    moment = np.linalg.norm(T @ w, axis=1)

    def stress(outer, inner):
        return axial / (pi * (outer**2 - inner**2)) + 4 * moment * outer / (pi * (outer**4 - inner**4))

    jacket = stress(radius + 20, radius)
    pressure = 1.25 * stress(radius, radius - 45) / data["count"]
    bearing = pressure / (0.75 * 0.85 * 0.6 * fc)
    rib = 3 * pressure * 45**2 / (0.9 * fy * 24**2)
    cjp = np.maximum(jacket, pressure * 45 / 24) / (0.75 * 0.6 * min(fu, 490))
    if study := data.get("routing", {}).get("ribStudy"):
        plan = study["schedule"]
        t = np.asarray(plan["thicknessMM"])
        k = ribs.contact.sensitivity(data["seat"]["fcMPa"])["stiffnessMPaMM"]
        local = ribs.pressure(radius, t, np.diff(plan["depthMM"]), k, axial, moment)
        # Retain the existing 25% imbalance floor even when the local peak falls.
        a0, b0, c0 = ribs.checks(np.maximum(local, pressure[:, None]), t, fy, fu, fc)
        bearing = a0.max(1)
        rib = b0.max(1)
        cjp = np.maximum(cjp, c0.max(1))
    connection = np.maximum.reduce([rod, nut, bending, q / (0.65 * 0.85 * fc)])
    sleeve = np.maximum.reduce([flange, jacket / (0.9 * fy), bearing, rib, cjp])
    combined = np.maximum(connection, sleeve)
    if cases is None:
        return float(combined.max())
    weights = ((1 + 2 * xy[:, None, :] * plate.SIGNS / width) / 2).prod(2)
    a[:, C, 2] = -N @ weights / 1000
    # Preserve the application point of every tie and dead load. Transfer
    # into the shaft, not the pedestal, then recover cap-to-pile residuals.
    pts = np.vstack((w + ctr[:2], [v["xyz"][:2] for v in data["pieces"]]))
    forces = np.zeros((len(cases), len(pts), 3))
    forces[:, : len(w), 2] = T / 1000
    forces[:, len(w) :, 2] = -gamma[:, None] * np.array([v["kg"] for v in data["pieces"]]) * 0.00981
    data.update(points=np.column_stack((pts, np.full(len(pts), -h))), forces=forces)
    data["summary"] = dict(
        **data.get("routing", {}),
        name=name,
        pile=data["seat"]["name"],
        mode=g["pileTie"][name],
        count=len(d),
        ribs=data["count"],
        minGapMM=data["free"],
        rodKN=float(T.max() / 1000),
        upliftKN=float(axial.max() / 1000),
        rodDC=float(rod.max()),
        plateDC=float(bending.max()),
        crownDC=float(flange.max()),
        ribDC=float(rib.max()),
        jacketDC=float((jacket / (0.9 * fy)).max()),
        bearingDC=float(bearing.max()),
        weldDC=float(cjp.max()),
        dc=float(combined.max()),
        case=cases[int(combined.argmax())],
    )
    data["counts"] = dict(
        deadFactors=gamma.tolist(),
        xy=w.tolist(),
        db=d.tolist(),
        peakKN=(T.max(0) / 1000).tolist(),
        tensionsKN=(T / 1000).tolist(),
        contactKN=(N @ weights / 1000).tolist(),
        loads=F[:, 2:5].tolist(),
    )
    return connection, sleeve


def finish(ties, parts, summary, config, audit_rows):
    details = []
    for name, item in ties.items():
        details.append(dict(name=name, holes=item["holes"], pieces=item["pieces"], **item["counts"]))
    posts = [p for p in parts if p["kind"] in ("Ala", "Alma", "Diafragma")]
    summary.update(
        wallMM=config[3],
        belowMM=515 + 1.5 * next(v["size"][2] for v in parts if v["kind"] == "Inferior"),
        postKg=sum(p["kg"] for p in posts),
        frameKg=sum(p["kg"] for p in parts),
        pieces=len(parts) + sum(len(x["pieces"]) for x in details),
        ties=sum(len(v["holes"]) for v in details),
        over=sum(item.get("liftPathDC", np.inf) > 1 for item in audit_rows),
    )
    return dict(summary=summary, parts=parts, details=details, trace=audit_rows)


def design(r, physical, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, trace, baseline):
    validate(r["layout"])
    g = r["layout"]
    bars = [v for v in physical if v["kind"] not in REPLACED]
    options = []
    errors = []
    try:
        actions = None
        if "jacketFit" in g:
            from .metal_reinforced_path import at

            actions = {}
            for name, (A, K, C, _) in zip(g["supports"], blocks, strict=True):
                ctr = np.array([*r["ref"][name]["xy"], g["depth"] + r["grout"] + g["thickness"] / 2])
                ids = A + K + C
                actions[name] = at(xyz[ids], p[:, ids], ctr)
            # Include the preliminary frame load, then recompute each actual profile below.
            gamma = -p[:, gravity, 2] / (24e-9 * np.prod(g["cap"][2:]))
            limit = min(min(s["plate"]) for s in g["supports"].values()) / 2 - 70
            loads = {
                n: (np.array([*r["ref"][n]["xy"], g["depth"] + r["grout"] + g["thickness"] / 2]), f)
                for n, f in actions.items()
            }
            _, _, _, dead = frame.geometry(r, loads, gamma, limit, round(g["cap"][4] * 0.24), 720, 26)
            for n in actions:
                actions[n][:, 2:5] += gamma[:, None] * dead[n]
        ties = prepare(r, bars, xyz, bottom, cage, actions)
        if "ribPlan" in g:
            fy, fu = GRADES[r["assumptions"]["grade"]]
            for name, item in ties.items():
                T = transfer(r, dict(item, sizing=True), None, actions[name], None, None, None, None)
                ribs.optimise(
                    item,
                    g["ribPlan"][name],
                    r["pileD"] / 2,
                    item["seat"]["fcMPa"],
                    fy,
                    fu,
                    T,
                    gamma,
                    g["cap"][4],
                    cases,
                    g["contactMesh"][name],
                )
                item["routing"]["ribStudy"].update(fy=fy, fu=fu)
    except ValueError as exc:
        return dict(summary=dict(available=False, approved=False, reason=str(exc)))
    limit = min(min(s["plate"]) for s in g["supports"].values()) / 2 - 70
    for depth, wall in ((500, 30), (560, 40), (600, 36), (620, 32), (660, 30), (680, 28), (720, 26)):
        try:
            config = (limit, round(g["cap"][4] * 0.24), depth, wall)
            candidate = frame.trial(
                r, bars, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, config, trace, ties
            )
            options.append(candidate)
        except (ValueError, np.linalg.LinAlgError) as exc:
            errors.append(str(exc))
    if not options:
        return dict(summary=dict(available=False, approved=False, reason=errors[0]))

    def rank(candidate):
        s = candidate["summary"]
        return s["over"], max(0, s["peak"] - 1), s["kg"], s["peak"]

    best = min(options, key=rank)
    info = best["summary"]
    info["attempts"] = [
        {k: v["summary"][k] for k in ("postMM", "wallMM", "postKg", "kg", "peak", "steelDC")} for v in options
    ]
    info["rejected"] = errors
    best["replaced"] = sorted(b["id"] for b in physical if b["kind"] in REPLACED)
    info["solidKg"] = sum(q["kg"] for q in baseline["pieces"] if q["kind"] == "Montante")
    # Only the new mechanism is screened. The 12 historical checks
    # retain their status and the original loads and labels.
    info["beforeKg"] = baseline["summary"].get("kg")
    for ref, values in zip(trace, best.pop("trace"), strict=True):
        ref.update(values)
    if "jacketFit" in g:
        from .metal_jacket_cycles import review

        review(best, cases, r, cage)
    return best
