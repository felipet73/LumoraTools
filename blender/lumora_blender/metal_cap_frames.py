"""Alternative closed steel frames around a common pile cap. mm, kN, kN m.

The load path is exclusive of shear keys. Rigid pinned links and unilateral
contact are a static trial, not proof of compatibility or seismic detailing.
"""

from math import pi, sqrt
import numpy as np

from . import metal_base as plate, metal_layout_clash as clash, metal_layout_breakout as breakout
from .metal_member import GRADES

SHARES = {"EVEN": 0.5, "X_BIAS": 0.65, "Y_BIAS": 0.35}
DEFAULTS = {"BALANCED": "EVEN", "LIGHT": "X_BIAS", "RESERVE": "Y_BIAS"}


def validate(g):
    plan = g["capFrame"]
    if (
        "embedded" not in g
        or not isinstance(plan, dict)
        or plan.keys() != g["supports"].keys()
        or any(not isinstance(v, str) or v not in SHARES for v in plan.values())
    ):
        raise ValueError("Elige el reparto de torsión del marco por apoyo.")


def couple(R, z, h, d, base):
    """Two contacts per post. Signed forces on concrete, positive along rail."""
    if not (base < -h < -2 * d < 0 < z):
        raise ValueError("No hay brazo para el par de contactos.")
    hi = (z + h - d) / (h - 2 * d)
    lo = 1 - hi
    for end in (-1, 1):
        upper = -end * np.maximum(0, -end * R) * hi
        lower = end * np.maximum(0, end * R) * lo
        top = (upper * (-d - base) + lower * (d - h - base)) / (z - base)
        yield end, upper, lower, top, upper + lower - top


def axial(force, length, w, t, fy, fu, gamma):
    """Rectangular links, k=1 between pins. Gravity bending about horizontal axis."""
    fe = pi**2 * 200000 * (min(w, t) / sqrt(12) / length) ** 2
    fcr = fy * 0.658 ** (fy / fe) if fy / fe <= 2.25 else 0.877 * fe
    sigma = force * 1000 / (w * t)
    bend = gamma * 7.85e-6 * 9.81 * length**2 * 6 / (8 * t)
    return (
        np.maximum(sigma, 0) / min(0.9 * fy, 0.75 * fu)
        + np.maximum(-sigma, 0) / (0.9 * fcr)
        + bend / (0.9 * fy),
        (abs(sigma) + bend) / (0.75 * min(fu, 490)),
    )


def geometry(r, loads, gamma, offset, d, depth, wall=0):
    """Collect collinear plate actions. End shoes bear directly on opposite cap faces."""
    g = r["layout"]
    cx, cy, l, b, h = g["cap"]
    t = g["thickness"]
    z = g["depth"] + r["grout"] + t / 2
    fc = r["assumptions"]["fcMPa"]
    fy, fu = GRADES[r["assumptions"]["grade"]]
    width = 130
    shoe = 660
    thick = 100
    height = 2 * (d - 55)
    if height < 160 or d + height / 2 >= h / 2 or t > 300:
        raise ValueError("Falta espacio para los contactos o los travesaños.")
    pieces = []
    contacts = []
    rails = []
    dead = {n: np.zeros(3) for n in loads}
    for axis in range(2):
        other = 1 - axis
        base = -h - (450 if wall else 200) - axis * (t + 65)
        lines = {}
        for name, (ctr, F) in loads.items():
            a = SHARES[g["capFrame"][name]]
            f = a if axis == 0 else 1 - a
            W = g["supports"][name]["plate"]
            if offset + width / 2 > W[other] / 2:
                raise ValueError("Las bandas salen del canto de placa.")
            for sign in (-1, 1):
                station = ctr[other] + sign * offset
                q = F[:, axis] / 2 + (2 * axis - 1) * sign * f * F[:, 5] * 1000 / (2 * offset)
                lines.setdefault(station, []).append((ctr[axis], name, q, W[axis] / 2))
        for station, group in sorted(lines.items()):
            group.sort(key=lambda x: x[0])
            tag = "XY"[axis] + str(len(rails) + 1)

            def vec(x, y, k):
                return [float(x), float(y), float(k)] if axis == 0 else [float(y), float(x), float(k)]

            def part(kind, x, k, L, W, H, owners, shift=0):
                if L <= 0:
                    raise ValueError("Tramo sin luz libre entre placas o montantes.")
                pos = vec(x, station + shift, k)
                kg = L * W * H * 7.85e-6
                pieces.append(
                    dict(
                        id=f"MF-{tag}-{len(pieces) + 1}",
                        rail=tag,
                        kind=kind,
                        xyz=pos,
                        size=vec(L, W, H),
                        kg=float(kg),
                    )
                )
                # Equivalent dead actions on the adjacent base plates. Preserve
                # both first moments, including cantilevers outside the cap.
                for i, n in enumerate(owners):
                    point = pos[:2]
                    if len(owners) == 2:
                        point[axis] += L * (i - 0.5)
                    dx, dy = np.subtract(point, loads[n][0][:2]) / 1000
                    dead[n] += kg * 9.81e-3 / len(owners) * np.array([-1, -dy, dx])

            R = sum(u[2] for u in group)
            states = list(couple(R, z, h, d, base))
            post = []
            bearing = []
            bar = []
            weld = []
            for end, U, L, T, B in states:
                name = group[0 if end < 0 else -1][1]
                edge = g["cap"][axis] + end * g["cap"][axis + 2] / 2
                for level, v in ((-d, U), (d - h, L)):
                    contacts.append((vec(edge, station, level), v[:, None] * np.eye(3)[axis]))
                    part("Apoyo", edge + end * thick / 2, level, thick, shoe, height, [name])
                    # Reduced effective concrete strut area, no confinement credit.
                    bearing.append(abs(v) * 1000 / (shoe * height * 0.75 * 0.85 * 0.6 * fc))
                if wall:
                    from .metal_pile_tension import box_post

                    dc, cjp = box_post(
                        part,
                        edge + end * (thick + depth / 2),
                        name,
                        depth,
                        shoe,
                        wall,
                        z,
                        base,
                        t,
                        h,
                        d,
                        T,
                        B,
                        fy,
                        fu,
                    )
                    post.append(dc)
                    weld.append(cjp)
                    continue
                part(
                    "Montante",
                    edge + end * (thick + depth / 2),
                    (z + base) / 2,
                    depth,
                    shoe,
                    z - base + t,
                    [name],
                )
                M = np.maximum(abs(T) * (z + d), abs(B) * (d - h - base))
                V = np.maximum(abs(T), abs(B))
                stress = 6000 * M / (shoe * depth**2)
                tau = 1500 * V / (shoe * depth)
                post.append(np.hypot(stress, sqrt(3) * tau) / (0.9 * fy))
                weld.append((stress + tau / 0.6) / (0.75 * min(fu, 490)))
            if max(abs(states[0][3] + states[1][3] - R).max(), abs(states[0][4] + states[1][4]).max()) > 1e-7:
                raise ValueError("Desequilibrio en los montantes.")
            left = g["cap"][axis] - g["cap"][axis + 2] / 2 - thick
            right = 2 * g["cap"][axis] - left
            first, last = group[0][1], group[-1][1]

            def link(start, end, k, force, owners):
                L = end - start
                link_width = 84 if wall and k < 0 else width
                part("Superior" if k > 0 else "Inferior", (start + end) / 2, k, L, link_width, t, owners)
                steel, joint = axial(force, L, link_width, t, fy, fu, gamma)
                bar.append(steel)
                weld.append(joint)

            link(left, right, base, states[0][4], [first, last])
            prev = first
            force = states[0][3]
            for center, n, q, half in group:
                link(left, center - half, z, force, [prev, n])
                left = center + half
                force = force - q
                prev = n
            link(left, right, z, force, [last])
            dc = [np.maximum.reduce(v) for v in (bearing, post, bar, weld)]
            rails.append(
                dict(
                    name=tag,
                    stationMM=float(station),
                    owners=[v[1] for v in group],
                    shearKN=float(abs(R).max()),
                    contactKN=float(max(abs(v[1]).max() for v in states)),
                    bearingDC=float(dc[0].max()),
                    postDC=float(dc[1].max()),
                    linkDC=float(dc[2].max()),
                    weldDC=float(dc[3].max()),
                    values=np.maximum.reduce(dc),
                )
            )
    return pieces, contacts, rails, dead


def audit(r, bars, pieces, direct=False):
    """Finite solids, vertical pile cylinders, swept reinforcement and bolt reservations."""
    g = r["layout"]
    x, y, L, B, h = g["cap"]
    solids = []

    def add(tag, c, size):
        solids.append((tag, np.subtract(c, np.divide(size, 2)), np.add(c, np.divide(size, 2))))

    add("Encepado", [x, y, -h / 2], [L, B, h])
    for n, s in g["supports"].items():
        ctr = r["ref"][n]["xy"]
        add(n, [*np.add(ctr, s["offset"]), g["depth"] / 2], [*s["size"], g["depth"]])
        add(n + " placa", [*ctr, g["depth"] + g["thickness"] / 2 + r["grout"]], [*s["plate"], g["thickness"]])
    paths = bars if direct else bars + clash.obstacles(r)[0]
    chords = [
        (a, b, q["db"] / 2 + q.get("pad", 0), q["id"])
        for q in paths
        for a, b in zip(q["points"], q["points"][1:])
    ]
    a, b, rad, tags = zip(*chords)
    a, b, rad = map(np.asarray, (a, b, rad))
    low = np.minimum(a, b) - rad[:, None] - 27
    high = np.maximum(a, b) + rad[:, None] + 27
    hits = set()
    gap = float("inf")
    for item in pieces:
        add(item["id"], item["xyz"], item["size"])
        tag, lo, hi = solids[-1]
        for other, c, d in solids[:-1]:
            if np.min(np.minimum(d, hi) - np.maximum(c, lo)) > 1e-6:
                hits.add((tag, other))
        if lo[2] < -h:
            for j, pt in enumerate(g["piles"]):
                clear = (
                    np.linalg.norm(pt - np.clip(pt, lo[:2], hi[:2])) - r["pileD"] / 2 - (20 if direct else 0)
                )
                gap = min(gap, clear)
                if clear < 27 - 1e-6:
                    hits.add((tag, f"Pilote {j + 1}"))
        mask = np.where(((high >= lo) & (low <= hi)).all(axis=1))[0]
        if len(mask):
            for i in mask[clash.box_distance(a[mask], b[mask], lo, hi) < rad[mask] + 27 - 1e-6]:
                hits.add((tag, tags[i]))
    return sorted(hits), float(gap)


def contact(r, name, F, xyz, A, C, a):
    from .metal_layout import separation

    g = r["layout"]
    s = g["supports"][name]
    fc = r["assumptions"]["fcMPa"]
    fy = GRADES[r["assumptions"]["grade"]][0]
    width = np.array(s["plate"])
    bolts = np.array(s["anchors"])
    d = g["diameter"]
    area = g["area"]
    k = 2e5 * area / breakout.depth(g) * min(width) / (4700 * sqrt(fc))
    q, T, xy, N = plate.contact(*width, bolts, -F[:, 2:5] * [1000, 1e6, 1e6], k, return_cells=True)
    weights = ((1 + 2 * xy[:, None, :] * plate.SIGNS / width) / 2).prod(2)
    a[:, A, :2] = 0
    a[:, A, 2] = T / 1000
    a[:, C, 2] = -N @ weights / 1000
    cap = g["cap"]
    cone, edge, pry = plate.concrete(
        fc, np.array(cap[2:4]), cap[4], xyz[A, :2] - cap[:2], d, g["breakout"]["penetration"], T
    )
    old = plate.concrete(fc, np.array(s["size"]), g["depth"], bolts - s["offset"], d, g["embed"], T)[0]
    depth, breadth = r["ref"][name]["section"]
    m = max((width[0] - 0.95 * depth) / 2, (width[1] - 0.8 * breadth) / 2, 0.25 * sqrt(depth * breadth))
    strip = min(2 * np.min(width / 2 - abs(bolts)), separation(bolts)) - np.ceil(d + 6)
    if strip <= 0:
        raise ValueError("Falta sección útil de placa.")
    gross = pi * d * d / 4
    checks = breakout.head_checks(g, T, np.zeros_like(T), fc, fy, edge, pry)
    strength = np.maximum.reduce(
        [
            *checks.values(),
            T.max(1) / min(0.75 * 0.75 * 517 * gross, 0.75 * 517 * area),
            q / (0.65 * 0.85 * fc),
            4 * (q * m * m / 2 + T.max(1) * m / strip) / (0.9 * fy * g["thickness"] ** 2),
        ]
    )
    return strength, cone, np.maximum(old, T.max(1) / (0.70 * 0.75 * 8 * fc * (1.6**2 - 1) * gross))


def trial(
    r, physical, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, config, trace, ties=None
):
    from . import metal_reinforced_path as path

    g = r["layout"]
    cap = g["cap"]
    gamma = -p[:, gravity, 2] / (24e-9 * np.prod(cap[2:]))
    center = g["depth"] + r["grout"] + g["thickness"] / 2
    actions = {}
    for name, (A, K, C, _) in zip(g["supports"], blocks, strict=True):
        ctr = np.array([*r["ref"][name]["xy"], center])
        ids = A + K + C
        actions[name] = (ctr, path.at(xyz[ids], p[:, ids], ctr))
    parts, contacts, rails, dead = geometry(r, actions, gamma, *config)
    hits, gap = audit(r, physical, parts, direct=ties is not None)
    if hits:
        raise ValueError(f"{len(hits)} interferencias nuevas. {hits[0][0]} / {hits[0][1]}")
    a = p.copy()
    if ties is not None:
        from . import metal_pile_tension as lift

        xyz = xyz.copy()
        lift.clearance(r, parts, ties)
    rows = []
    indices = {}
    bars = {b["id"]: b for b in physical}
    joints = {v["name"]: v for v in junction["rows"]}
    for name, (A, K, C, S) in zip(actions, blocks, strict=True):
        ctr, F = actions[name]
        F[:, 2:5] += gamma[:, None] * dead[name]
        a[:, K] = 0
        if ties is None:
            hardware, cone, pedestal = contact(r, name, F, xyz, A, C, a)
            _, pin = path.surface.anchors(r, physical, name, A, xyz, a, cases)
        else:
            a[:, A] = 0
            data = ties[name]
            hardware, pin = lift.transfer(r, data, ctr, F, a, C, cases, gamma)
            contacts.extend(zip(data["points"], data["forces"].transpose(1, 0, 2)))
            cone = pedestal = None
        j = joints[name]
        origin = np.array(j["origin"])
        joint = path.joint.screen(
            r, name, origin, [bars[k] for k in j["ids"]], path.at(xyz[C + S], a[:, C + S], origin), cases
        )
        active = np.maximum.reduce([hardware, pin, joint["byCase"]])
        indices[name] = (active, cone, pedestal)
        if ties is not None:
            rows.append(dict(**data["summary"], jointDC=joint["dc"], beforeKN=float(p[:, A, 2].max())))
            continue
        rows.append(
            dict(
                name=name,
                mode=g["capFrame"][name],
                rodKN=float(a[:, A, 2].max()),
                beforeKN=float(p[:, A, 2].max()),
                hardwareDC=float(hardware.max()),
                pinDC=float(pin.max()),
                jointDC=joint["dc"],
                capConeDC=float(cone.max()),
                pedestalDC=float(pedestal.max()),
                case=cases[int(cone.argmax())],
            )
        )
    xx = np.vstack((xyz, [c[0] for c in contacts]))
    aa = np.concatenate((a, np.stack([c[1] for c in contacts], axis=1)), axis=1)
    # Rigid cap, equal vertical pile stiffness. Only the NEW dead load is
    # distributed. Never absorb a force imbalance from the frame itself.
    solids = parts if ties is None else parts + [v for item in ties.values() for v in item["pieces"]]
    mass = sum(q["kg"] for q in solids)
    centerMass = np.average([v["xyz"] for v in solids], axis=0, weights=[v["kg"] for v in solids])
    if gamma.any():
        x, y = xyz[bottom, :2].T / 1000
        G = np.vstack((np.ones(len(bottom)), y, -x))
        inc = np.linalg.lstsq(G, [1, centerMass[1] / 1000, -centerMass[0] / 1000], rcond=None)[0]
        aa[:, bottom, 2] += gamma[:, None] * inc * mass * 9.81e-3
    balance = path.at(xx, aa, np.zeros(3))
    if not np.isfinite(balance).all() or abs(balance).max() > 1e-6:
        raise ValueError("No cierran las seis componentes de la transferencia al encepado.")
    field = path.cap_field(r, xx, aa, gravity, cases, physical)
    cuts = (
        np.maximum.reduce([v["byCase"] for v in field["faces"]], initial=0)
        if field["faces"]
        else np.zeros(len(cases))
    )
    shaft = np.zeros(len(cases))
    reactions = []
    for idx, v, seat in zip(bottom, piles, cage["rows"], strict=True):
        F = path.at(xyz[[idx]], aa[:, [idx]], np.array(v["origin"]))
        if ties is not None:
            for data in ties.values():
                if data["index"] == idx:
                    F += path.at(data["points"], data["forces"], np.array(v["origin"]))
        row = path.horizontal(
            r, v["origin"], [bars[k] for k in v["ids"]], v["name"], v["grossMM2"], F, cases, 1
        )
        ratio = np.maximum(row["byCase"], np.linalg.norm(aa[:, idx], axis=1) / seat["faceKN"])
        if ties is not None:
            ratio = np.maximum(ratio, np.linalg.norm(F[:, :3], axis=1) / seat["faceKN"])
        shaft = np.maximum(shaft, ratio)
        reactions.append(
            dict(
                name=v["name"], dc=float(ratio.max()), minKN=float(F[:, 2].min()), maxKN=float(F[:, 2].max())
            )
        )
    steel = np.maximum.reduce([v["values"] for v in rails])
    common = np.maximum.reduce([steel, cuts, shaft])
    envelope = np.maximum.reduce([common, *[v[0] for v in indices.values()]])
    if not np.isfinite(envelope).all():
        raise ValueError("Resultado de marco no finito.")
    for v in rails:
        values = v.pop("values")
        v.update(dc=float(values.max()), case=cases[int(values.argmax())])
    audit_rows = []
    for ref in trace:
        i = ref.get("state")
        if i is None:
            audit_rows.append({})
            continue
        active, cone, ped = indices[ref["owner"]]
        if ties is not None:
            audit_rows.append(
                dict(
                    liftDC=float(active[i]),
                    liftPathDC=float(max(common[i], active[i])),
                    liftPileDC=float(shaft[i]),
                    liftCutDC=float(cuts[i]),
                )
            )
            continue
        audit_rows.append(
            dict(
                frameDC=float(steel[i]),
                frameCutDC=float(cuts[i]),
                framePileDC=float(shaft[i]),
                framePathDC=float(max(common[i], active[i])),
                frameCapDC=float(cone[i]),
                framePedDC=float(ped[i]),
            )
        )
    summary = dict(
        available=True,
        approved=False,
        rows=rows,
        rails=rails,
        piles=reactions,
        kg=float(mass),
        pairs=0,
        gapMM=gap,
        offsetMM=config[0],
        seatMM=config[1],
        postMM=config[2],
        pieces=len(parts),
        outMM=config[2] + 100,
        belowMM=265 + 1.5 * g["thickness"],
        residual=float(abs(balance).max()),
        peak=float(envelope.max()),
        case=cases[int(envelope.argmax())],
        steelDC=float(steel.max()),
        cutDC=float(cuts.max()),
        pileDC=float(shaft.max()),
        pending=len(trace),
    )
    if ties is not None:
        return lift.finish(ties, parts, summary, config, audit_rows)
    return dict(summary=summary, pieces=parts, trace=audit_rows)


def design(r, physical, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, trace):
    validate(r["layout"])
    g = r["layout"]
    limit = min(min(s["plate"]) for s in g["supports"].values()) / 2 - 65
    options = []
    failures = []
    for depth, d in ((260, 0.19), (315, 0.24), (365, 0.24)):
        config = (limit - 5, round(d * g["cap"][4]), depth)
        try:
            if config[0] <= 65:
                raise ValueError("Placas demasiado estrechas.")
            v = trial(
                r, physical, xyz, blocks, bottom, gravity, p, cases, junction, piles, cage, config, trace
            )
            options.append(v)
        except (ValueError, np.linalg.LinAlgError) as exc:
            failures.append(str(exc))
    if not options:
        return dict(
            summary=dict(available=False, approved=False, reason=failures[0], pending=len(trace)), pieces=[]
        )

    def rank(v):
        s = v["summary"]
        return max(s["peak"] - 1, 0), s["kg"], s["peak"]

    best = min(options, key=rank)
    best["summary"]["attempts"] = [
        {k: v["summary"][k] for k in ("postMM", "seatMM", "kg", "peak")} for v in options
    ]
    best["summary"]["rejected"] = failures
    for src, info in zip(trace, best.pop("trace"), strict=True):
        src.update(info)
    return best
