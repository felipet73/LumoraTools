"""Physical reinforcement proposal for an explicit layout. N, mm and MPa.
The force envelopes are kept separate from proof of development or nodal transfer.
"""

from collections import Counter
from math import ceil, floor, pi, sqrt
import numpy as np

from . import metal_node_cage as cages, metal_hoop_detail as hooks, metal_edge_route as edge
from . import metal_layout_breakout as breakout, metal_layout_seismic as seismic
from . import metal_collective_rc as rc, metal_layout_clash as clash

RODS = (16, 18, 20, 22, 25, 28, 32, 36)
DENSITY = 7.85e-6
LABELS = dict(
    LONG="Longitudinal",
    LINK="Cerco",
    TIE_X="Traba X",
    TIE_Y="Traba Y",
    PIN="Horquilla",
    COLLAR="Cerco de llave",
    MX="Malla X",
    MY="Malla Y",
    START="Arranque de pilote",
)
BASIS = "NEC-SE-HM / SE-AC 2015 · ACI 318-14 · AISC 360-10"
PENDING = [
    "Confirmar clase sísmica, combinaciones, suelo y capacidades de pilotes con el proyecto.",
    "Verificar ganchos de cierre, trabas interiores, empalmes y apoyo lateral de cada barra.",
    "Comprobar desarrollo a ambos lados de los nudos, anclajes cíclicos y soldaduras.",
    "Verificar punzonamiento, regiones discontinuas, bielas y tirantes inclinados con el detalle final.",
]


def area(db):
    return pi * db * db / 4


def development(db, fy, fc, cb, top=False):
    # Normal-weight concrete, uncoated bars. cb includes Ktr only in the explicit confinement trial.
    return ceil(max(300, (1.3 if top else 1) * fy * db / (1.1 * sqrt(fc) * min(2.5, cb / db))))


def check(table, name, values, labels, reference):
    a = np.atleast_1d(values)
    i = int(a.argmax())
    if not np.isfinite(a).all() or a.min() < 0:
        raise ValueError("Control de armado inválido")
    table[name] = dict(ratio=float(a[i]), case=labels[i] if len(a) > 1 else "Geometría", basis=reference)


def forces(F, offset, height):
    # Moment of the reaction at an eccentric section, both horizontal signs.
    return F[:, 3:] + np.cross([-offset[0], -offset[1], height], F[:, :3])


def grid_axis(width, n, db, bolts, diameter):
    # Move opposing bars together. Symmetry about each section axis
    # preserves the centroid, principal axes and the uniaxial stress law.
    base = np.linspace(-width / 2, width / 2, n + 1)
    offsets = np.arange(-60, 61, 3)
    x = base[: n // 2 + 1, None] + offsets
    # Search spacing only. Actual development is recalculated with the selected coordinates.
    gap = max(min(width / n, db**2 / 9), db + max(41, 1.5 * db))
    passages = diameter / 2 + 44
    target = (bolts[:, None] + np.array([-passages, passages])).ravel()
    target = np.unique(-abs(target))
    penalty = np.sum(abs(x[:, :, None] - target) < db / 2 + 19, axis=2)
    cost = abs(x - base[: len(x), None]) + 1e4 * penalty
    cost[0, offsets != 0] = np.inf
    if n % 2 == 0:
        cost[-1, offsets != 0] = np.inf
    else:
        cost[-1, (x[-1] > -gap / 2) | (x[-1] < -100)] = np.inf
    diff = width / n + offsets[:, None] - offsets
    allowed = (diff >= gap) & (diff <= 200)
    back = []
    for i in range(1, len(x)):
        a = np.where(allowed, cost[i - 1], np.inf)
        back.append(a.argmin(1))
        cost[i] += a.min(1)
    j = cost[-1].argmin()
    if not np.isfinite(cost[-1, j]):
        return base
    for i in reversed(range(len(x))):
        base[i] = x[i, j]
        base[n - i] = -base[i]
        if i:
            j = back[i - 1][j]
    return base


def perimeter(span, counts):
    a, b = span / 2
    x = np.linspace(-a, a, counts[0] + 1)
    y = np.linspace(-b, b, counts[1] + 1)[1:-1]
    return np.array([(u, v) for u in x for v in (-b, b)] + [(u, v) for v in y for u in (-a, a)])


def pedestal(s, F, labels, r, vertical, path=None):
    g = r["layout"]
    fy, fc, c = [r["assumptions"][k] for k in ("fyMPa", "fcMPa", "coverMM")]
    H = g["depth"]
    side = np.array(s["size"], float)
    gross = side.prod()
    seat = g["thickness"] + r["grout"]
    M = np.maximum(abs(forces(F, s["offset"], seat)), abs(forces(F, s["offset"], H + seat)))
    torque = M[:, 2]
    cache = {}
    best = None
    for lk in (12, 16, 20, 22, 25, 28, 32, 36) if path else (12, 16, 20, 22, 25):
        # Select the largest stock bend that leaves a straight between corners.
        # Retain the ordinary range for small sections.
        if "coordination" in g and min(side) - 2 * c >= 18 * max(RODS) and lk < max(RODS):
            continue
        core = side - 2 * c - lk
        ao = 0.85 * core.prod()
        R = (4.5 if lk > 25 else 3.5) * lk
        if min(core) <= 2 * R or H <= 2 * c + lk:
            continue
        # Two legs only. No credit for unmodelled internal crossties.
        confinement = fc / fy * max(0.09, 0.3 * (gross / (side - 2 * c).prod() - 1)) * max(side - 2 * c)
        for db in RODS:
            if "coordination" in g and min(core) >= 18 * max(RODS) and db != max(RODS):
                continue
            inset = R - (R - (lk + db) / 2 - 2) / sqrt(2)
            span = core - 2 * inset
            if span.min() < 2 * db:
                continue
            d = (side + span) / 2
            q = (abs(F[:, :2]) / d).sum(1) / 2 + torque / (2 * ao)
            pitch_limit = min(
                100,
                6 * db,
                min(side) / 4,
                min(d) / 2,
                2 * area(lk) / confinement,
                area(lk) * 0.75 * fy / max(1, q.max()),
            )
            reach = H - 2 * c - lk
            minimum = lk + (max(27, lk) + 2 if path else 27)
            intervals = max(1, min(floor(reach / minimum), ceil(reach / max(1, pitch_limit))))
            if path:
                # Reserve the ordinary shear + torsion demand before assigning
                # the same layers to the key-zone breakout force.
                for intervals in range(intervals, floor(reach / minimum) + 1):
                    active, lateral = breakout.rings(s, H, c, lk, intervals + 1, path["lateral"], fy)
                    if np.max(lateral + q * reach / intervals / (0.75 * area(lk) * fy)) <= 1:
                        break
            if "coordination" in g:
                intervals = max(1, min(intervals, floor((reach - lk / 2 - 2) / (2.35 * lk))))
                active, lateral = breakout.rings(s, H, c, lk, intervals + 1, path["lateral"], fy)
            pitch = reach / intervals
            if pitch < minimum:
                continue
            first = np.maximum(2, np.ceil(span / 200).astype(int))
            last = np.floor(span / (db + max(41, 1.5 * db))).astype(int)
            if np.any(last < first):
                continue
            amin = max(0.01 * gross, vertical)
            low = max(sum(first), ceil(amin / (2 * area(db))))
            high = min(sum(last), floor(0.06 * gross / (2 * area(db))))
            for n in range(low, high + 1):
                nx = int(
                    np.clip(
                        round(n * span[0] / sum(span)),
                        max(first[0], n - last[1]),
                        min(last[0], n - first[1]),
                    )
                )
                counts = [nx, int(n - nx)]
                spacing = min(span / counts)
                if path and db >= 28 and lk >= 25 and "coordination" not in g:
                    axes = []
                    for k in range(2):
                        key = (k, span[k], counts[k], db)
                        if key not in cache:
                            cache[key] = grid_axis(
                                span[k],
                                counts[k],
                                db,
                                np.array(s["anchors"])[:, k] - s["offset"][k],
                                g["diameter"],
                            )
                        axes.append(cache[key])
                    x, y = axes
                    xy = np.array(
                        [(u, v) for u in x for v in y[[0, -1]]]
                        + [(u, v) for v in y[1:-1] for u in x[[0, -1]]]
                    )
                    spacing = min(np.diff(x).min(), np.diff(y).min())
                else:
                    if "coordination" in g:
                        axes = []
                        for k in range(2):
                            axis = np.linspace(-span[k] / 2, span[k] / 2, counts[k] + 1)
                            if k == 1 and len(axis) > 6:
                                # Free a lane beside the second bar while retaining
                                # the 350 mm transverse screen over two spaces.
                                step = span[k] / counts[k]
                                shift = max(
                                    0, min(6.85, 350 - 2 * step, 198 - step, step - db - max(41, 1.5 * db))
                                )
                                axis[2] -= shift
                                axis[-3] += shift
                            axes.append(axis)
                        x, y = axes
                        xy = np.array(
                            [(u, v) for u in x for v in y[[0, -1]]]
                            + [(u, v) for v in y[1:-1] for u in x[[0, -1]]]
                        )
                        spacing = min(np.diff(x).min(), np.diff(y).min())
                    else:
                        xy = perimeter(span, counts)
                steel = len(xy) * area(db)
                J = (xy**2).sum(0) * area(db)
                stress = (M[:, 1::-1] * (span / (2 * J))).sum(1)
                tension = (np.maximum(0, -F[:, 2]) / steel + stress) / (0.9 * fy) + torque * core.sum() / (
                    ao * 0.75 * fy * steel
                )
                compression = np.maximum(0, F[:, 2]) / (
                    0.65 * 0.80 * 0.85 * fc * (gross - steel)
                ) + stress / (0.65 * fy)
                transverse = q * pitch / (0.75 * area(lk) * fy)
                diagonal = q * 2 * max(d) / (0.75 * 0.66 * sqrt(fc) * min(side) * min(d))
                ld = development(db, fy, fc, min(spacing / 2, min(side - span) / 2))
                embed = min(ld, g["cap"][4] - max(75, c) - db)
                values = {
                    "Acero mínimo y máximo": max(amin / steel, steel / (0.06 * gross)),
                    "Flexocompresión biaxial": compression,
                    "Tracción y torsión": tension,
                    "Cercos V + T": transverse,
                    "Biela de cortante": diagonal,
                    "Confinamiento de núcleo": confinement * pitch / (2 * area(lk)),
                    "Separación de cercos": pitch / min(100, 6 * db, min(side) / 4, min(d) / 2),
                    "Desarrollo en encepado": ld / max(1, embed),
                }
                if path:
                    values["Zona de rotura · cercos y V + T"] = lateral + transverse
                    values["Junta · fricción y reserva longitudinal"] = breakout.joint(
                        F, s, tension, steel, fy, fc
                    )
                peak = max(float(np.max(v)) for v in values.values())
                volume = steel * (H - c + embed) + (intervals + 1) * area(lk) * (
                    2 * core.sum() - (8 - 2 * pi) * R
                )
                # Prefer fewer congested vertical runs after the strength screen;
                # this fabrication penalty is excluded from the actual take-off.
                rank = (max(1, peak), volume + (7000000 if path else 160000) * len(xy))
                if best is None or rank < best[0]:
                    best = (
                        rank,
                        dict(
                            db=db,
                            count=len(xy),
                            spacing=float(spacing),
                            ld=ld,
                            embed=float(embed),
                            link=lk,
                            levels=intervals + 1,
                            pitch=float(pitch),
                            rho=float(steel / gross),
                            area=float(steel),
                            core=core.tolist(),
                        ),
                        xy,
                        values,
                    )
                # These terms cannot improve by adding more longitudinal bars.
                if max(tension.max(), compression.max()) <= 1 and (
                    not path or values["Junta · fricción y reserva longitudinal"].max() <= 1
                ):
                    break
    if not best:
        raise ValueError("No cabe una jaula perimetral con la cuantía y separación mínimas.")
    _, spec, xy, values = best
    tests = {}
    for name, val in values.items():
        check(tests, name, val, labels, "NEC-SE-HM · ACI 10, 18, 22, 25")
    if path:
        spec["activeLinks"] = breakout.rings(s, H, c, spec["link"], spec["levels"], path["lateral"], fy)[0]
        for name, val in path["checks"].items():
            check(tests, name, val, labels, "NEC-SE-HM / SE-AC · ACI 17 · AISC 360 J · hipótesis de cabeza")
    spec["checks"] = tests
    return spec, xy


def cap_actions(r, F, gamma, reactions, labels, discrete=None):
    """Centroid-based pedestal resultants for rigid-cap plane cuts in kN and m."""
    g = r["layout"]
    cx, cy, w, l, h = g["cap"]
    origin = np.array([cx, cy])
    offset = np.array([g["supports"][name]["offset"] for name in r["ref"]])
    sizes = np.array([g["supports"][name]["size"] for name in r["ref"]])
    centers = np.array([p["xy"] for p in r["ref"].values()]) + offset - origin
    arm = g["thickness"] + r["grout"] + g["depth"] + h
    ped = 24e-6 * sizes.prod(1) * g["depth"]
    first = np.stack((-F[:, :, 4], F[:, :, 3]), axis=2) - arm * F[:, :, :2] - offset * F[:, :, 2:3]
    a = dict(load=(F[:, :, 2] + gamma[:, None] * ped) / 1000, offset=first / 1.0e6, factor=gamma)
    state = dict(points=(np.asarray(g["piles"]) - origin) / 1000, N=reactions[:, :, 2] / 1000)
    rect = np.array([[0, 0, w / 1000, l / 1000]])
    result = []
    for k in (0, 1):
        half = rect[0, 2 + k] / 2
        x = centers[:, k] / 1000
        nodes = np.r_[x, state["points"][:, k]]
        cuts = np.unique(
            np.r_[
                np.linspace(-half, half, 65),
                nodes - 1.0e-7,
                nodes + 1.0e-7,
                x + sizes[:, k] / 2000,
                x - sizes[:, k] / 2000,
            ]
        )
        V, M = rc.sections(dict(ns=0, xy=centers / 1000), a, state, rect, h / 1000, k, cuts)
        if max(abs(V[:, [0, -1]]).max(), abs(M[:, [0, -1]]).max()) > 1e-4:
            raise ValueError("No se equilibran las secciones del encepado.")
        largest_gap = np.diff(cuts).max()
        if discrete is not None:
            xyz, ext = discrete
            # At a cut through a pedestal group retain BOTH envelopes.
            # Horizontal head forces contribute with their actual lever.
            locations = xyz[:, k] / 1000
            cuts = np.unique(np.r_[cuts, locations - 1e-7, locations + 1e-7])
            loads = dict(
                load=-ext[:, :, 2] / 1000, offset=ext[:, :, :2] * xyz[None, :, 2:3] / 1e6, factor=gamma
            )
            v, m = rc.sections(dict(ns=0, xy=xyz[:, :2] / 1000), loads, state, rect, h / 1000, k, cuts)
            if max(abs(v[:, [0, -1]]).max(), abs(m[:, [0, -1]]).max()) > 1e-4:
                raise ValueError("No se equilibran las cabezas embebidas en el encepado.")
            V, M = np.hstack((V, v)), np.hstack((M, m))
        # Include both sides of every resultant. Between discontinuities
        # the maximum interpolation error of the uniform weight is wL²/8.
        error = 24 * (h / 1000) * rect[0, 3 - k] * gamma * largest_gap**2 / 8
        result.append((abs(M).max(1) + error, abs(V).max(1), abs(F[:, :, k]).sum(1)))
    return result


def mesh(r, actions, labels, plan):
    g = r["layout"]
    *_, w, l, h = g["cap"]
    fy, fc, c = [r["assumptions"][k] for k in ("fyMPa", "fcMPa", "coverMM")]
    cover = max(75, c)
    tests = {}
    mats = []
    routes = []
    for k, (moment, shear, axial) in enumerate(actions):
        bw = (l, w)[k]
        label = "XY"[k]
        d = h - cover - 60
        required = max(
            0.0018 * 420 / fy * bw * h,
            float(((moment * 1e6 / (0.8 * d) + axial) / (0.9 * fy)).max()),
            r["graph"]["transferMM2"][k],
        )
        choices = []
        for db in RODS:
            span = bw - 2 * (cover + db / 2)
            n = max(2, ceil(required / area(db)), 1 + ceil(span / 180))
            n = min(n, 1 + floor(span / (db + max(27, db))))
            if n >= 2:
                steel = n * area(db)
                choices.append(((max(1, required / steel), steel + n * 22), db, int(n), steel))
        if not choices:
            raise ValueError("Falta ancho para las mallas del encepado.")
        # Compare alternate commercial diameters only where a clash persists.
        # Preserve all section, distribution and straight development limits.
        base = min(choices)[3]
        selected = None
        for cost, db, n, steel in sorted(choices):
            if n > 2000 or (
                selected is not None and (cost[0] > 1 or steel > (1.25 if "breakout" in g else 1.05) * base)
            ):
                continue
            depth = cover + db / 2 + (mats[0]["db"] + 2 if k else 0)
            routed, hits = route_faces(g, k, n, db, depth, cover, fy, fc, plan, r["ref"])
            block = steel * fy / (0.85 * fc * bw)
            peak = max(
                cost[0],
                block / (0.24 * d),
                float(np.max((moment * 1e6 / max(1, d - block / 2) + axial) / (0.9 * fy * steel))),
                max(2 * face["ld"] / ((w, l)[k] - 2 * cover) for face in routed),
            )
            if selected is None or (peak <= 1 and hits < selected[0]):
                selected = hits, db, n, steel, routed
                if not hits:
                    break
        if selected is None:
            raise ValueError("Más de 2000 barras por dirección y cara. Divide el estudio de armado.")
        _, db, n, steel, routed = selected
        routes.append(routed)
        block = steel * fy / (0.85 * fc * bw)
        check(
            tests,
            "Flexión y amarre " + label,
            moment * 1e6 / (0.9 * fy * steel * max(1, d - block / 2)) + axial / (0.9 * fy * steel),
            labels,
            "ACI 13, 22",
        )
        check(
            tests,
            "Cuantía y tirante " + label,
            max(required / steel, block / (0.24 * d)),
            labels,
            "ACI 13, 23",
        )
        check(
            tests, "Cortante " + label, shear * 1000 / (0.75 * 0.17 * sqrt(fc) * bw * d), labels, "ACI 22"
        )
        mats.append(dict(db=db, count=n, required=float(required), area=float(steel), axis=label))
    return mats, tests, routes


def loop(xy, span, z, radius):
    # Closed hoop centreline. Closure hardware and hook extensions are not credited.
    signs = np.array([[1, 1], [-1, 1], [-1, -1], [1, -1]])
    corners = np.asarray(xy) + signs * (np.asarray(span) / 2 - radius)
    t = np.linspace(0, pi / 2, 9) + np.arange(4)[:, None] * pi / 2
    points = (corners[:, None, :] + radius * np.stack((np.cos(t), np.sin(t)), axis=2)).reshape(-1, 2)
    return np.column_stack((np.vstack((points, points[0])), np.full(len(points) + 1, z)))


def u_bar(xy, direction, top, bottom, radius):
    a = np.linspace(0, pi, 17)
    points = xy + radius * np.cos(a[:, None]) * direction
    arc = np.column_stack((points, top - radius + radius * np.sin(a)))
    return np.vstack(([*points[0], bottom], arc, [*points[-1], bottom]))


def add(plan, kind, owner, db, line, radius=0):
    p = np.asarray(line, float)
    lengths = np.linalg.norm(np.diff(p, axis=0), axis=1)
    if lengths.min() < 1e-6 or not np.isfinite(p).all():
        raise ValueError("Tramo de armadura degenerado")
    length = float(lengths.sum())
    # All bends use 8 chords per quadrant. Recover the theoretical arc length.
    if radius:
        length += (1 if kind == "PIN" else 2) * radius * (pi - 32 * np.sin(pi / 32))
    row = dict(
        id=f"R{len(plan) + 1:05}",
        kind=kind,
        owner=owner,
        db=db,
        points=p.tolist(),
        lengthMM=length,
        kg=float(length * area(db) * DENSITY),
        radius=radius,
        pad=float(radius * (1 - np.cos(pi / 32))),
    )
    plan.append(row)
    return row


def verticals(bars, z=None):
    rows = []
    for b in bars:
        if b["kind"] not in ("LONG", "PIN", "START"):
            continue
        points = b["points"]
        if z is not None and (z < points[0][2] - 50 or z > points[1][2] + 50):
            continue
        rows.append([*points[0][:2], b["db"]])
        if b["kind"] == "PIN":
            rows.append([*points[-1][:2], b["db"]])
    return np.array(rows).reshape(-1, 3)


def conflict_count(locations, other, db):
    if not len(other):
        return np.zeros(len(locations), int)
    clearance = np.maximum(41, 1.5 * np.maximum(db, other[:, 2])) + (db + other[:, 2]) / 2
    delta = locations[:, :, None] - other[None, None, :, :2]
    dist2 = (delta**2).sum(-1)
    return np.sum(dist2 < clearance**2, axis=(1, 2)) + 50 * np.sum(
        dist2 < ((db + other[:, 2]) / 2 + 0.1) ** 2, axis=(1, 2)
    )


def paired_pins(name, r, plan, spec, start, anchors, center, origin, room):
    """Two opposed U bars per rod. Keep breakout independent of the tie screen."""
    g = r["layout"]
    H, d, embed = g["depth"], g["diameter"], breakout.depth(g)
    s = g["supports"][name]
    fy, fc, c = [r["assumptions"][k] for k in ("fyMPa", "fcMPa", "coverMM")]
    pending = []
    legs = verticals(plan[start:])
    # Keep the whole crown clear of the projected head, not just the legs.
    angles = np.arange(16) * pi / 16
    normal = np.column_stack((np.cos(angles), np.sin(angles)))
    tangent = normal[:, ::-1] * [-1, 1]
    for i, p in enumerate(anchors):
        force = r["supports"][name]["anchors"][i]["tensionKN"]
        demand = force["value"] * 1000
        db = next((b for b in RODS if 4 * area(b) * 0.75 * fy >= demand), RODS[-1])
        radius = (3.5 if db <= 25 else 4.5) * db
        sep = breakout.head(g) / 2 + db / 2 + max(28, db + 2)
        if "breakout" in g:
            radius = sep = max(radius, sep, 108)
        loc = p + normal[:, None] * np.array([-sep, sep])[None, :, None]
        ends = loc[:, :, None] + tangent[:, None, None] * np.array([-radius, radius])[:, None]
        points = ends.reshape(len(normal), 4, 2)
        penalty = conflict_count(points, legs, db)
        limit = np.array(s["size"]) / 2 - c - spec["link"] - db / 2 - 2
        penalty += 10000 * (abs(points - center) > limit).any((1, 2))
        for other in anchors:
            delta = other - loc
            v = np.maximum(0, abs((delta * tangent[:, None]).sum(2)) - radius)
            dist = np.hypot(v, (delta * normal[:, None]).sum(2))
            penalty += 100 * (dist < breakout.head(g) / 2 + db / 2 + 26).any(1)
        for x, y, w, l, k in s["keys"]:
            # Bounding box around the entire pair, including the local rings.
            gap = np.maximum(0, abs(loc - origin - [x, y]) - radius * abs(tangent[:, None]))
            penalty += 100 * (gap < np.array([w, l]) / 2 + (88 if "breakout" in g else 120) + db / 2).all(
                2
            ).any(1)
        if "breakout" in g:
            penalty += 5 * (np.arange(16) % 8 != 0)
        j = int(penalty.argmin())
        if penalty[j] >= 10000:
            raise ValueError(f"{name} · sin espacio para un par de horquillas con recubrimiento.")
        pending.append((i, db, radius, loc[j], tangent[j], force, np.hypot(radius, sep), len(legs)))
        legs = np.vstack((legs, np.column_stack((points[j], [db] * 4))))
    for i, db, radius, pair, direction, force, dist, idx in pending:
        # Bound cb by nearest longitudinal bar and concrete surface. Start
        # straight development below the head and continue into the cap.
        distances = np.linalg.norm(legs[idx : idx + 4, None, :2] - legs[None, :, :2], axis=2)
        distances[np.arange(4), idx + np.arange(4)] = np.inf
        cb = min(c + db / 2, float(distances.min()) / 2)
        ld = development(db, fy, fc, cb)
        lower = H - embed - d
        if "breakout" in g:
            lower = min(0, lower)
        bottom = max(-room, lower - ld)
        hook = ceil(max(150, 8 * db, 0.24 * fy * db / sqrt(fc)))
        upper = embed - dist / 1.5 - c
        ratio = max(
            force["value"] * 1000 / (0.75 * 4 * area(db) * fy),
            ld / max(1, lower - bottom),
            2 * dist / (g.get("breakout", {}).get("penetration") or embed),
            max(hook, radius + db / 2) / max(1, upper),
        )
        for point in pair:
            line = u_bar(point, direction, H - c - db / 2, bottom, radius)
            add(plan, "PIN", name, db, line, radius).update(anchor=i + 1, developmentMM=ld)
        spec["checks"][f"Perno {i + 1} · horquillas opuestas"] = dict(
            ratio=float(ratio),
            case=force["case"],
            basis="ACI 17, 23, 25 · área y desarrollo preliminar del par",
        )


def confinement(plan, start, center, name, spec, r, path, labels):
    """Detail a confined development zone entirely between the two mats.

    Conservative geometric trial. Ignore the first and last strips in the
    cap and assume two legs crossing a face. Closure and the actual splitting
    plane must be verified before taking any confinement credit.
    """
    g = r["layout"]
    db = spec["db"]
    fy, fc, c = [r["assumptions"][k] for k in ("fyMPa", "fcMPa", "coverMM")]
    pts = verticals(plan[start:])[:, :2]
    n = spec["count"]
    dist = np.linalg.norm(pts[:n, None] - pts[None], axis=2)
    dist[np.arange(n), np.arange(n)] = np.inf
    cb = min(dist.min() / 2, c + db / 2)
    plain = development(db, fy, fc, cb)
    margin = max(75, c) + 105
    room = g["cap"][4] - 2 * margin
    options = []
    if plain > spec["embed"] and room >= 300:
        for lk in (16, 20, 22, 25, 28, 32):
            if lk > spec["link"]:
                continue
            # Count bars on the longer face of the actual cage.
            face = max(len(np.unique(pts[:n, k])) for k in (0, 1))
            for intervals in range(ceil(room / 100), floor(room / (lk + max(lk, 27) + 2)) + 1):
                pitch = room / intervals
                ktr = 40 * 2 * area(lk) / (pitch * face)
                ld = development(db, fy, fc, cb + ktr)
                options.append(
                    (max(1, ld / room), area(lk) * (intervals + 1), lk, intervals, pitch, ktr, ld)
                )
                if ld <= room:
                    break
    available = g["cap"][4] - margin
    detail = dict(cbMM=float(cb), plainMM=plain, ktrMM=0, levels=0)
    ld = plain
    if "nodeCages" in g:
        face = max(len(np.unique(pts[:n, k])) for k in (0, 1))
        row = cages.design(r, name, spec, center, cb, face, path["loads"], labels)
        spec["nodeCage"] = row
        inner, outer = row["inner"], row["outer"]
        for kind, tie, span, low, high in (
            ("CORE", inner, spec["core"], row["start"], row["end"]),
            ("SPLIT", outer, outer["span"], row["splitStart"], row["splitEnd"]),
        ):
            if tie.get("shared"):
                continue
            for z in np.linspace(-low, -high, tie["levels"]):
                bar = add(
                    plan, "LINK", name, tie["link"], loop(center, span, z, tie["radius"]), tie["radius"]
                )
                bar.update(nodeBand=kind, bandDC=tie["ratio"])
                if kind == "CORE":
                    bar["capTie"] = True
        available = row["end"] - row["start"]
        end = row["end"] + (inner["link"] + 2 if "coordination" in g else 0)
        credited = min(row["ktr"], 40 * max(0, inner["provided"] - max(inner["ash"])) / face)
        ld = development(db, fy, fc, cb + credited)
        detail.update(
            ktrMM=credited, levels=inner["levels"], link=inner["link"], pitch=inner["pitch"], faceBars=face
        )
    elif options and min(options)[0] <= max(1, plain / max(1, available)):
        _, _, lk, intervals, pitch, ktr, ld = min(options)
        bend = (4.5 if lk > 25 else 3.5) * lk
        for z in np.linspace(-margin, -margin - room, intervals + 1):
            add(plan, "LINK", name, lk, loop(center, spec["core"], z, bend), bend)["capTie"] = True
        detail.update(ktrMM=float(ktr), levels=intervals + 1, link=lk, pitch=pitch, faceBars=face)
        available = room
        end = margin + room
    else:
        end = max(spec["embed"], min(ld, available))
        available = end
    for b in plan[start : start + n]:
        delta = end - spec["embed"]
        b["points"][0][2] = -end
        b["lengthMM"] += delta
        b["kg"] += delta * area(db) * DENSITY
    spec.update(embed=end, ld=ld, confinement=dict(detail, availableMM=available))
    check(
        spec["checks"],
        "Desarrollo en encepado",
        ld / max(1, available),
        [],
        "ACI 25 · plano de hendimiento y cierre por confirmar",
    )


def local_bars(name, spec, xy, r, plan, issues, path=None, labels=None):
    g = r["layout"]
    s = g["supports"][name]
    origin = np.array(r["ref"][name]["xy"])
    center = origin + s["offset"]
    H, c = g["depth"], r["assumptions"]["coverMM"]
    fy, fc = r["assumptions"]["fyMPa"], r["assumptions"]["fcMPa"]
    h = g["cap"][4]
    steel = r["supports"][name]
    db = spec["db"]
    lk = spec["link"]
    start = len(plan)
    for x, y in center + xy:
        add(plan, "LONG", name, db, [[x, y, -spec["embed"]], [x, y, H - c]])
    bend = (4.5 if lk > 25 else 3.5) * lk
    for z in np.linspace(c + lk / 2, H - c - lk / 2, spec["levels"]):
        add(plan, "LINK", name, lk, loop(center, spec["core"], z, bend), bend)
    # Local collars around each pocket. Count both legs only in their own plane.
    collars = []
    for i, (x, y, w, l, k) in enumerate(s["keys"]):
        item = steel["keys"][i]
        force = sum(v["value"] for v in item.values()) * 1000
        layers = max(1, ceil((k - 2 * c) / 125) + 1)
        db = next((d for d in (12, 16, 20) if 2 * layers * area(d) * 0.75 * fy >= force), 20)
        if g.get("pairedPins"):
            # Size the closed rings against the full key envelope. Allow
            # one millimetre for both chord envelopes and respect clear spacing.
            options = []
            for bar in (12, 16, 20, 22, 25, 28, 32, 36):
                need = max(layers, ceil(force / (0.75 * fy * 2 * area(bar))))
                count = min(need, max(1, 1 + floor((k - c - bar) / (bar + max(27, bar) + 2))))
                options.append(
                    (max(1, force / (0.75 * fy * 2 * count * area(bar))), count * area(bar), bar, count)
                )
            _, _, db, layers = min(options)
        elif g.get("denseRings"):
            # The alternative study can add physical rings at each key.
            # Keep a 1 mm allowance for the chord envelopes of both bends.
            needed = ceil(force / (0.75 * fy * 2 * area(db)))
            available = max(1, 1 + floor((k - c - db) / (db + 28)))
            layers = min(available, max(layers, needed))
        else:
            layers = min(layers, max(1, 1 + floor((k - c - db) / (db + 27))))
        if "edgeDesign" in g:
            layers += edge.LAYERS[g["edgeDesign"][name]]
            if (layers - 1) * (db + max(db, 27) + 2) > k - c - 1.5 * db - 1:
                raise ValueError("No caben los cercos adicionales en la profundidad de llave.")
        bend = (2.5 if db <= 16 else 3.5 if db <= 25 else 4.5) * db
        margin = max(25 + db / 2, bend - (bend - db / 2 - 25) / sqrt(2)) + 1
        span = np.array([w, l]) + 50 + 2 * margin
        high = H - c - db / 2
        low = max(c + db / 2, min(high, H - k + (db / 2 + 1 if "edgeDesign" in g else 0)))
        # Leave alternate elevations available for adjacent overlapping hoops.
        target_low = max(low, high - 2 * (layers - 1) * (db + 28))
        if k < c + db / 2:
            issues.append(f"{name} · llave {i + 1} por encima de la primera capa de refuerzo.")
        for target in np.linspace(high, target_low, layers):
            choices = np.unique(np.r_[np.linspace(high, low, max(2, ceil(high - low) + 1)), target])
            cost = abs(choices - target)
            for a, b, prior, Z, D in collars:
                if np.all(abs(np.subtract([x, y], [a, b])) < (span + prior) / 2 + max(db, D) + 27):
                    cost += 1e5 * (abs(choices - Z) < (db + D) / 2 + max(db, D, 27) + 1)
            for Z in [u[3] for u in collars if u[:2] == (x, y)]:
                cost += 1e6 * (abs(choices - Z) < db + 27 + 1)
            z = float(choices[cost.argmin()])
            collars.append((x, y, span, z, db))
            add(plan, "COLLAR", name, db, loop(origin + [x, y], span, z, bend), bend)["key"] = i + 1
        spec["checks"][f"Llave {i + 1} · cercos"] = dict(
            ratio=force / (0.75 * fy * 2 * layers * area(db)),
            case=item["xKN"]["case"] + " / " + item["yKN"]["case"],
            basis="ACI 23 · envolvente de amarre",
        )
    # Each anchor gets a U run beside the head. Keep the modelled steel
    # independent of the unreinforced concrete breakout checks.
    anchors = np.array(s["anchors"]) + origin
    d = g["diameter"]
    room = h - max(c, 75) - 40
    if g.get("pairedPins"):
        paired_pins(name, r, plan, spec, start, anchors, center, origin, room)
        anchors = []
    for i, p in enumerate(anchors):
        force = steel["anchors"][i]["tensionKN"]
        db = next((d for d in (12, 16, 20, 22, 25) if 2 * area(d) * 0.75 * fy >= force["value"] * 1000), 25)
        radius = 3.5 * db
        ld = development(db, fy, fc, min(radius, (max(40, 1.5 * db) + db) / 2))
        directions = np.arange(16) * pi / 8
        normals = np.column_stack((np.cos(directions), np.sin(directions)))
        tangents = normals[:, ::-1] * [-1, 1]
        loc = p + normals * (breakout.head(g) / 2 + db / 2 + 28)
        legs = loc[:, None] + tangents[:, None] * np.array([1, -1])[None, :, None] * radius
        penalty = conflict_count(legs, verticals(plan[start:]), db)
        penalty += 1000000 * np.sum(
            abs(legs - center) > np.array(s["size"]) / 2 - c - lk - db / 2 - 2, axis=(1, 2)
        )
        # Conservative projection of the complete crown, including the bends.
        crown = np.linspace(legs[:, 0], legs[:, 1], 17, axis=1)
        penalty += 100 * (
            (np.linalg.norm(crown[:, :, None] - anchors, axis=-1).min(1) < d * 0.8 + db / 2 + 25).sum(1)
        )
        for x, y, w, l, k in s["keys"]:
            delta = abs(crown - origin - [x, y])
            penalty += 100 * np.any(np.all(delta < np.array([w, l]) / 2 + 52 + db / 2, axis=2), axis=1)
        chosen = int(penalty.argmin())
        if penalty[chosen] >= 1000000:
            issues.append(f"{name} · no cabe la horquilla del perno {i + 1}.")
            continue
        line = u_bar(loc[chosen], tangents[chosen], H - c - db / 2, -min(ld, room), radius)
        add(plan, "PIN", name, db, line, radius)["anchor"] = i + 1
        spec["checks"][f"Perno {i + 1} · horquilla"] = dict(
            ratio=max(ld / room, force["value"] * 1000 / (0.75 * 2 * area(db) * fy)),
            case=force["case"],
            basis="ACI 17, 23, 25 · área y anclaje recto",
        )
    if "breakout" in g:
        confinement(plan, start, center, name, spec, r, path, labels)
    for b in plan[start:]:
        p = np.array(b["points"])
        # Only the portion inside the pedestal has the pedestal footprint.
        above = p[p[:, 2] + b["db"] / 2 >= 0]
        if (abs(above[:, :2] - center) + b["db"] / 2 > np.array(s["size"]) / 2 - c + 0.001).any():
            issues.append(f"{name} · recubrimiento insuficiente en {b['id']}.")
        if (p[:, 2] < 0).any() and (
            abs(p[:, :2] - g["cap"][:2]) + b["db"] / 2 > np.array(g["cap"][2:4]) / 2 - max(75, c) + 0.001
        ).any():
            issues.append(f"{name} · barra {b['id']} próxima al borde del encepado.")


def mesh_stations(n, db, width, cover, obstacles):
    """Minimise penetrations first and displacement second on a bounded
    discrete grid. Preserve the count, minimum spacing and maximum pitch."""
    span = width - 2 * cover - db
    base = np.linspace(-span / 2, span / 2, n)
    step = span / (n - 1)
    offsets = np.arange(-144, 145, 2)
    choices = base[:, None] + offsets
    masks = abs(choices) <= span / 2 + 0.001
    # No edge strip wider than half of the 200 mm maximum pitch beyond cover.
    masks[0] &= offsets <= 90
    masks[-1] &= offsets >= -90
    costs = np.broadcast_to(abs(offsets), choices.shape).astype(float).copy()
    bounds = np.array(list(obstacles)).reshape(-1, 2)
    margin = (bounds[:, 1] + db) / 2 + 1
    lower = np.sort(bounds[:, 0] - margin)
    upper = np.sort(bounds[:, 0] + margin)
    costs += (np.searchsorted(lower, choices) - np.searchsorted(upper, choices, side="right")) * 1e6
    costs[~masks] = np.inf
    gap = step + offsets[:, None] - offsets[None, :]
    allowed = (gap >= db + max(27, db) - 0.001) & (gap <= 200 + 0.001)
    prev = np.zeros_like(choices, int)
    for i in range(1, n):
        trial = np.where(allowed, costs[i - 1], np.inf)
        prev[i] = trial.argmin(1)
        costs[i] += trial.min(1)
    j = int(costs[-1].argmin())
    if not np.isfinite(costs[-1, j]):
        raise ValueError("No hay distribución de malla con separación admisible.")
    result = []
    for i in reversed(range(n)):
        result.append(choices[i, j])
        j = prev[i, j]
    return np.array(result[::-1]), int(np.count_nonzero(np.abs(result[::-1] - base) > 0.01))


def route_faces(g, k, n, db, depth, cover, fy, fc, plan, ref):
    cx, cy, w, l, h = g["cap"]
    faces = []
    hits = 0
    for z, face in ((-h + depth, "Inferior"), (-depth, "Superior")):
        obs = verticals(plan, z)
        if g.get("breakout", {}).get("mode") == "CAP":
            below = g["breakout"]["penetration"]
            if -z <= below + g["diameter"] + db / 2 + 25:
                diameter = breakout.head(g) if -z + db / 2 + 25 >= below else g["diameter"]
                reserve = [
                    [x, y, diameter + 50]
                    for name, s in g["supports"].items()
                    for x, y in np.add(ref[name]["xy"], s["anchors"])
                ]
                obs = np.vstack((obs, reserve))
        loc = obs[:, 1 - k] - (cx, cy)[1 - k]
        stations, moved = mesh_stations(n, db, (l, w)[k], cover, zip(loc, obs[:, 2]))
        margin = (db + obs[:, 2]) / 2 + 1
        hits += int(
            (
                np.searchsorted(stations, loc + margin, side="left")
                - np.searchsorted(stations, loc - margin, side="right")
            ).sum()
        )
        step = np.diff(stations)
        ld = development(db, fy, fc, min(float(step.min()) / 2, cover + db / 2), top=face == "Superior")
        faces.append(
            dict(
                z=z,
                face=face,
                minPitch=float(step.min()),
                maxPitch=float(step.max()),
                ld=ld,
                stations=stations,
                moved=moved,
            )
        )
    return faces, hits


def finish_pins(r, plan, supports):
    """After the starters have been placed, re-evaluate clear development
    including adjacent cages. Lengthen each physical pair before mat routing.
    """
    g = r["layout"]
    c, fy, fc = [r["assumptions"][k] for k in ("coverMM", "fyMPa", "fcMPa")]
    room = g["cap"][4] - max(c, 75) - 40
    start = min(0, g["depth"] - breakout.depth(g) - g["diameter"])
    legs = verticals(plan)
    if "nodeCages" in g:
        # A neighbouring pedestal or pile starter may lower cb. Keep the
        # original Ktr reservation and flag an insufficient built length.
        for name, spec in supports.items():
            xy = verticals([b for b in plan if b["kind"] == "LONG" and b["owner"] == name])[:, :2]
            delta = xy[:, None] - legs[None, :, :2]
            neighbour = sqrt(float(np.partition(np.sum(delta**2, axis=2), 1, axis=1)[:, 1].min())) / 2
            info = spec["confinement"]
            cb = max(1, min(neighbour, info["cbMM"]))
            info.update(cbMM=cb, plainMM=development(spec["db"], fy, fc, cb))
            spec["ld"] = development(spec["db"], fy, fc, cb + info["ktrMM"])
            spec["checks"]["Desarrollo en encepado"]["ratio"] = spec["ld"] / info["availableMM"]
    pairs = {}
    for b in plan:
        if b["kind"] == "PIN":
            pairs.setdefault((b["owner"], b["anchor"]), []).append(b)
    for (name, index), pair in pairs.items():
        db = pair[0]["db"]
        xy = verticals(pair)[:, :2]
        delta = xy[:, None] - legs[None, :, :2]
        # Ignore each leg itself, retaining coincident neighbours.
        nearest = np.partition(np.sum(delta**2, axis=2), 1, axis=1)[:, 1]
        cb = min(c + db / 2, sqrt(float(nearest.min())) / 2)
        ld = development(db, fy, fc, max(1, cb))
        for b in pair:
            bottom = max(-room, start - ld)
            extra = b["points"][0][2] - bottom
            b["points"][0][2] = b["points"][-1][2] = bottom
            b["lengthMM"] += 2 * extra
            b["kg"] += 2 * extra * area(db) * DENSITY
            b["developmentMM"] = ld
        check_row = supports[name]["checks"][f"Perno {index} · horquillas opuestas"]
        check_row["ratio"] = max(check_row["ratio"], ld / max(1, start - bottom))


def inner_starters(starter, other, diameter, demand, o, h, center, compact=False):
    """Additional inner ring for axial tie only, with no flexural credit.
    Preserve the outer cage's original cb by keeping at least one pitch
    between the two rings. Check development again without Ktr.
    """
    db, n, r = starter["db"], starter["count"], starter["radius"]
    outer = area(db) * n
    gap = demand * 1000 / (0.75 * o["cageFy"]) - outer
    if gap <= 0:
        return
    candidates = []
    for bar in (16, 20, 25, 28, 32):
        count = max(6, 2 * ceil(gap / (2 * area(bar))))
        if count > 48 or outer + area(bar) * count > 0.06 * area(diameter):
            continue
        clear = max(41, 1.5 * max(db, bar)) + (db + bar) / 2
        radius = r - max(clear, 2 * min(r * np.sin(pi / n), 2.5 * db))
        # Reserve an annulus for routing the outer mats.
        if compact and 1.4 * radius * np.sin(pi / count) >= bar + max(41, 1.5 * bar):
            radius *= 0.70
        elif 1.6 * radius * np.sin(pi / count) >= bar + max(41, 1.5 * bar):
            radius *= 0.8
        cb = radius * np.sin(pi / count)
        if 2 * cb < bar + max(41, 1.5 * bar):
            continue
        angles = 2 * pi * np.arange(count) / count
        xy = radius * np.stack((np.cos(angles), np.sin(angles)), axis=1) + center
        if len(other):
            dist = np.linalg.norm(xy[:, None, :] - other[None, :, :2], axis=2)
            # Do not disturb development of an adjacent bar or pin.
            if (dist < np.maximum(5 * other[:, 2], 5 * bar)).any():
                continue
            cb = min(cb, float(dist.min()) / 2)
        cb = min(cb, (r - radius) / 2)
        ld = development(bar, o["cageFy"], o["fc"], cb)
        if ld <= h - 180:
            candidates.append(
                (
                    area(bar) * count * (ld + 500),
                    dict(count=count, db=bar, radius=float(radius), ld=ld),
                    xy,
                )
            )
    if candidates:
        return min(candidates, key=lambda x: x[0])[1:]


def cap_bars(r, actions, reactions, labels, o, plan, tests, issues, supports):
    g = r["layout"]
    cx, cy, w, l, h = g["cap"]
    cover = max(75, o["cover"])
    # Critical section and head cage for the common pile diameter.
    N = reactions[:, :, 2] / 1000
    V = np.linalg.norm(reactions[:, :, :2], axis=2) / 1000
    heads = []
    rotated = 0
    for i, (x, y) in enumerate(g["piles"]):
        owner = f"Pilote {i + 1}"
        try:
            starter = rc.pile_section(
                o,
                N[:, i : i + 1],
                V[:, i : i + 1],
                h / 1000,
                lambda name, v: check(tests, owner + " · " + name, v, labels, "ACI 10, 22, 25 · cabeza"),
                coordinate=True,
            )
        except ValueError as exc:
            issues.append(owner + " · " + str(exc))
            continue
        n, db, rad = starter["count"], starter["db"], starter["radius"]
        phases = np.arange(24)[:, None] * 2 * pi / (24 * n) + np.arange(n) * 2 * pi / n
        # Only move inward when the assumed 0.6D couple, spacing,
        # projected development and cover in pile_section remain available.
        radii = [rad]
        for candidate in np.arange(rad - 5, 0.30 * r["pileD"] - 1.0e-6, -5):
            cb = candidate * np.sin(pi / n)
            if 2 * cb >= db + max(41, 1.5 * db) and development(db, o["cageFy"], o["fc"], cb) <= (
                h - 180 if "breakout" in g else starter["ld"]
            ):
                radii.append(candidate)
        seeds = (
            np.array(radii)[:, None, None, None] * np.stack((np.cos(phases), np.sin(phases)), axis=2)
        ).reshape(-1, n, 2)
        pos = seeds + [x, y]
        other = verticals(plan, -h + min(starter["ld"], h - 180))
        other = other[(abs(other[:, :2] - [x, y]) < rad + 140).all(1)]
        rank = conflict_count(pos, other, db)
        if "breakout" in g:
            # Recompute straight development at every cage radius. The
            # nearest adjacent dowel or U leg can govern cb.
            reach = np.repeat(radii, len(phases)) * np.sin(pi / n)
            if len(other):
                for i0 in range(0, len(pos), 48):
                    delta = pos[i0 : i0 + 48, :, None, :] - other[None, None, :, :2]
                    dist = np.sqrt(np.min((delta * delta).sum(3), axis=(1, 2)))
                    reach[i0 : i0 + 48] = np.minimum(reach[i0 : i0 + 48], dist / 2)
            lengths = np.array(
                [development(db, o["cageFy"], o["fc"], max(1, min(cb, 75 + db / 2))) for cb in reach]
            )
            rank = rank + 10000 * (lengths > h - 180)
        j = int(rank.argmin())
        if "breakout" in g:
            starter["ld"] = int(lengths[j])
            check(
                tests,
                owner + " · Desarrollo en encepado",
                np.full(len(N), lengths[j] / (h - 180)),
                labels,
                "ACI 25 · radio y separación de arranques",
            )
        rotated += int(j > 0)
        starter["angle"] = float(np.degrees(phases[j % len(phases), 0]))
        starter["radius"] = float(radii[j // len(phases)])
        if "seismic" in r:
            tr = np.maximum(-N[:, i], 0)
            steel = area(db) * n
            ring = inner_starters(
                starter, other, r["pileD"], float(tr.max()), o, h, [x, y], "coordination" in g
            )
            if ring:
                inner, locations = ring
                starter["inner"] = inner
                steel += area(inner["db"]) * inner["count"]
                for u, v in locations:
                    add(
                        plan,
                        "START",
                        owner,
                        inner["db"],
                        [[u, v, -h - min(500, r["pileD"])], [u, v, -h + inner["ld"]]],
                    )
            phi = 0.75 * o["cageFy"] * steel / 1000
            check(
                tests,
                owner + " · Tirante de arranque",
                tr / phi,
                labels,
                "ACI 23 · tracción del acero, sin acreditar anclaje",
            )
            r["seismic"]["starters"][owner] = dict(
                capacityKN=phi,
                tensionKN=float(tr.max()),
                ratio=float(tr.max() / phi),
                case=labels[int(tr.argmax())],
                **starter,
            )
        heads.append(dict(owner=owner, **starter))
        for u, v in pos[j]:
            add(
                plan,
                "START",
                owner,
                db,
                [[u, v, -h - min(500, r["pileD"])], [u, v, -h + min(starter["ld"], h - 180)]],
            )
    if "breakout" in g:
        finish_pins(r, plan, supports)
    mats, checks, routes = mesh(r, actions, labels, plan)
    if sum(m["count"] for m in mats) > 2000:
        raise ValueError("Más de 4000 barras de malla. Divide el estudio de armado.")
    tests.update(checks)
    adjustments = 0
    for k, row in enumerate(mats):
        db = row["db"]
        if routes[k][1]["z"] - routes[k][0]["z"] < db + max(27, db):
            issues.append("No hay altura útil para ambas caras de la malla.")
        a = (w, l)[k]
        row["faces"] = routes[k]
        for detail in row["faces"]:
            stations = detail.pop("stations")
            adjustments += detail.pop("moved")
            z, face, ld = detail["z"], detail["face"], detail["ld"]
            for p in stations:
                line = np.array([[cx, cy, z], [cx, cy, z]], float)
                line[:, 1 - k] += p
                line[:, k] += [-a / 2 + cover, a / 2 - cover]
                add(plan, "MX" if not k else "MY", "Encepado", db, line)["face"] = face
            check(
                tests,
                face + " " + row["axis"] + " · desarrollo disponible",
                2 * ld / (a - 2 * cover),
                labels,
                "ACI 25 · desde el centro de la malla",
            )
    return mats, dict(rotated=rotated, moved=adjustments, heads=heads)


def steel_mass(g, grout, reinforcement):
    """Gross blank weights in kg, same dimensions as the 3D preview.
    Excludes weld metal, nuts, washers, losses and unmodelled closures.
    """
    d, t = g["diameter"], g["thickness"]
    plates = keys = bolts = 0
    for s in g["supports"].values():
        w, b = s["plate"]
        plates += w * b * t
        keys += sum(a * b * (h + grout) for _, _, a, b, h in s["keys"])
        bolts += (
            len(s["anchors"])
            * area(d)
            * (breakout.depth(g) + t + grout + d + (breakout.head(g) / d) ** 2 * d)
        )
    return dict(
        plates=plates * DENSITY,
        keys=keys * DENSITY,
        anchors=bolts * DENSITY,
        total=reinforcement + (plates + keys + bolts) * DENSITY,
    )


def build(r, local, F, gamma, reactions, labels, o, paths, discrete):
    plan = []
    issues = []
    supports = {}
    if discrete is not None:
        overlap = breakout.overlapping(r["layout"], r["ref"])
        if overlap:
            issues.append(overlap)
    for name, (actions, names) in local.items():
        s = r["layout"]["supports"][name]
        try:
            path = paths[name]
            spec, xy = pedestal(
                s,
                path.get("pedestal", actions),
                names,
                r,
                r["supports"][name]["graph"]["transferMM2"][2],
                path,
            )
        except ValueError as exc:
            issues.append(f"{name} · {exc}")
            continue
        supports[name] = spec
        local_bars(name, spec, xy, r, plan, issues, path, names)
    actions = cap_actions(r, F, gamma, reactions, labels, discrete)
    tests = {}
    if discrete is not None:
        seismic.punching(r, labels, gamma, reactions, discrete, tests, issues, check)
    else:
        punching(r, F, reactions, labels, tests, issues)
    mats, route = cap_bars(r, actions, reactions, labels, o, plan, tests, issues, supports)
    if "nodeCages" in r["layout"]:
        route["nodePiles"] = cages.pile_links(r, plan, add, tests)
        for name, spec in supports.items():
            cages.finish(r, name, plan, spec, paths[name]["loads"], local[name][1])
            if spec["nodeCage"]["blocked"]:
                issues.append(name + " · horquillas sin cruce o desarrollo suficiente.")
    if "seismicClosures" in r["layout"]:
        route["hookRows"] = hooks.detail(r, plan, supports, route, add)
    if "coordination" in r["layout"]:
        # Recheck the real count through the full key height after the
        # closure rise, independently of the nominal centre-line spacing.
        for name, spec in supports.items():
            physical = [
                b for b in plan if b["owner"] == name and b["kind"] == "LINK" and not b.get("nodeBand")
            ]
            depth = min(k[4] for k in r["layout"]["supports"][name]["keys"])
            limit = r["layout"]["depth"] - depth
            count = sum(min(q[2] for q in b["points"]) - b["db"] / 2 >= limit - 1e-6 for b in physical)
            step = max(np.diff([np.mean(np.array(b["points"])[:, 2]) for b in physical]), default=0.0)
            v = spec["checks"]["Zona de rotura · cercos y V + T"]
            # Conservative common amplification for both terms.
            v["ratio"] *= max(1.0, spec["activeLinks"] / max(1, count), float(step) / spec["pitch"])
            if not count:
                issues.append(name + " · no hay cercos completos en la profundidad de las llaves.")
            spec.update(activeLinks=count, realPitchMM=float(step))
    conflicts = clash.audit(plan, *clash.obstacles(r))
    affected = {c[tag] for c in conflicts for tag in ("a", "b")}
    schedule = Counter()
    for bar in plan:
        bar["conflict"] = bar["id"] in affected
        schedule[bar["kind"], bar["db"]] += 1
    if "seismicClosures" in r["layout"]:
        hooks.verify(r, plan, route, issues, tests)
    if "edgeDesign" in r["layout"]:
        if conflicts:
            raise ValueError(f"{len(conflicts)} interferencias en el trazado de borde.")
        route["edge"] = {
            n: edge.check_support(r, n, spec, plan, paths[n], local[n][1]) for n, spec in supports.items()
        }
        if not route["edge"] or set(route["edge"]) != set(r["ref"]):
            raise ValueError("Falta el refuerzo de borde de algún apoyo.")
    controls = []

    def collect(name, checks):
        for key, ch in checks.items():
            if "basis" in ch:
                code = ch["basis"]
            elif key.startswith(("Placa", "Llave", "Contacto", "Pernos")) and not key.endswith("apoyo"):
                code = "NEC-SE-AC · AISC 360 J"
            elif name == "Pilotes":
                code = "NEC-SE-GC · capacidades del proyecto"
            else:
                code = "NEC-SE-HM · ACI 17, 22"
            controls.append(
                dict(owner=name, name=key, basis=code, case=ch["case"], ratio=float(ch["ratio"]))
            )

    for name, value in r["supports"].items():
        collect(name, value["checks"])
        if name in supports:
            collect(name, supports[name]["checks"])
    collect("Encepado", tests)
    collect("Pilotes", r["checks"])
    controls.sort(key=lambda row: -row["ratio"])
    failures = sum(row["ratio"] > 1 for row in controls)
    blockers = bool(failures or issues or conflicts)
    kg = sum(b["kg"] for b in plan)
    return dict(
        controls=controls,
        breakout=breakout.diagnostics(r, supports, controls),
        conflicts=conflicts,
        issues=issues,
        pending=PENDING
        + (cages.PENDING if "nodeCages" in r["layout"] else [])
        + (breakout.PENDING if "breakout" in r["layout"] else []),
        status="REVISAR" if blockers else "PENDIENTE",
        basis=BASIS,
        bars=plan,
        mass=steel_mass(r["layout"], r["grout"], kg),
        labels=LABELS,
        supports=supports,
        mats=mats,
        route=route,
        schedule=[dict(kind=k, db=db, count=n) for (k, db), n in sorted(schedule.items())],
        summary=dict(
            bars=len(plan),
            kg=kg,
            clashes=len(conflicts),
            affected=sum(b["conflict"] for b in plan),
            failed=failures,
            incomplete=len(issues),
            controls=len(controls),
            peak=controls[0]["ratio"],
        ),
    )


def punching(r, F, reactions, labels, tests, issues):
    """Interior closed perimeter at d/2. No favourable cancellation from nearby piles.
    Truncated and intersecting perimeters need an individual assessment.
    """
    g = r["layout"]
    cx, cy, w, l, h = g["cap"]
    d = h - max(75, r["assumptions"]["coverMM"]) - 60
    fc = r["assumptions"]["fcMPa"]
    D = r["pileD"]
    piles = np.array(g["piles"])
    zones = []
    for i, (name, info) in enumerate(r["ref"].items()):
        s = g["supports"][name]
        center = np.add(info["xy"], s["offset"])
        u, v = np.add(s["size"], d)
        half = np.array([u, v]) / 2
        if np.any(abs(center - [cx, cy]) + half > [w / 2, l / 2]):
            issues.append(f"{name} · perímetro de punzonamiento cortado por el borde.")
        for other, at, ext in zones:
            if np.all(abs(center - at) < half + ext):
                issues.append(f"{other} y {name} · comprobar perímetro conjunto de punzonamiento.")
        zones.append((name, center, half))
        delta = piles - center
        inside = (abs(delta) <= half + D / 2).all(1)
        arm = g["depth"] + g["thickness"] + r["grout"]
        moment = abs(forces(F[:, i], s["offset"], arm)[:, :2])
        moment += abs(reactions[:, inside, 2]) @ abs(delta[inside, ::-1]) + h * abs(
            reactions[:, inside, 1::-1]
        ).sum(1)
        vertical = abs(F[:, i, 2]) + abs(reactions[:, inside, 2]).sum(1)
        bo = 2 * (u + v)
        stress = (
            vertical / bo
            + moment[:, 0] * v / 2 / (v**3 / 6 + u * v**2 / 2)
            + moment[:, 1] * u / 2 / (u**3 / 6 + v * u**2 / 2)
        ) / d
        beta = max(s["size"]) / min(s["size"])
        vc = 0.75 * sqrt(fc) * min(0.33, 0.17 * (1 + 2 / beta), 0.083 * (2 + 40 * d / bo))
        check(
            tests,
            "Punzonamiento · " + name,
            stress / vc,
            labels,
            "ACI 22.6 · perímetro interior de referencia",
        )
    bo = 0.5 * pi * (D + d)
    check(
        tests,
        "Punzonamiento · cabezas",
        abs(reactions[:, :, 2]).max(1) / (0.75 * 0.33 * sqrt(fc) * bo * d),
        labels,
        "ACI 22.6 · medio perímetro de referencia",
    )
