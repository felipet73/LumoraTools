"""Fixed axle positions. Separate end sensitivity study on nested deck strips."""

from math import sqrt
from .road_grillage import torsion
from .road_endurance import endurance
from . import road_local as mesh


def section(fc, cracked, depth, slab, width):
    e = 4700000 * sqrt(fc) * cracked
    height = depth - slab
    return dict(
        ea=e * width * height,
        ei=e * width * height**3 / 12,
        gj=e / 2.4 * torsion(width, height),
        offset=depth / 2,
    )


def grid(loc, pad, count, middle):
    zones = [min(2 * pad, (b - a) / 4) for a, b in ((loc[0], loc[1]), (loc[-2], loc[-1]))]
    lines = []
    for i, (a, b) in enumerate(zip(loc, loc[1:])):
        left = a + zones[0] if i == 0 else a
        right = b - zones[1] if i == len(loc) - 2 else b
        line = [a + (left - a) * j / count for j in range(count)] if i == 0 else []
        line.extend(left + (right - left) * j / middle for j in range(middle))
        if i == len(loc) - 2:
            line.extend(right + (b - right) * j / count for j in range(count))
        lines.append([*line, b])
    return lines, zones


def face_grid(ys, web, divisions):
    # Two quadratic half-web panels. Refine the clear slab from both faces.
    from .road_grade import check

    check(
        2 <= divisions <= 8 and 0 < web < (ys[-1] - ys[0]) / (len(ys) - 2),
        "Revisa las caras de las vigas y sus separaciones.",
    )
    coords = [ys[0]]
    edge = (divisions + 1) // 2
    for i, y in enumerate(ys[1:-1]):
        a = coords[-1]
        m = divisions if i else edge
        coords.extend(a + (y - web / 2 - a) * j / m for j in range(1, m))
        coords.extend((y - web / 2, y, y + web / 2))
    a = coords[-1]
    coords.extend(a + (ys[-1] - a) * j / edge for j in range(1, edge))
    return [*coords, ys[-1]]


def wheel_grid(panels, centers, web, width, track, edge, contact, passes):
    """Nested bisections in the clear slab, ranked by tributary tyre overlap."""
    half = contact["wheelW"] / 2
    dual = (contact["wheelW"] + contact["dualGap"]) / 2
    offsets = [0, -dual, dual] if contact["dualGap"] else [0]
    side = width / 2 - edge - track / 2
    tyres = [lane + d * track / 2 + t for lane in (-side, 0, side) for d in (-1, 1) for t in offsets]
    knots = list(panels)
    for _ in range(passes):
        scores = []
        for j, (lo, hi) in enumerate(zip(knots, knots[1:])):
            mid = (lo + hi) / 2
            if mid >= -1e-9 or any(abs(mid - y) < web / 2 for y in centers):
                continue
            wet = sum(max(0, min(hi, t + half) - max(lo, t - half)) for t in tyres)
            # Mirror the split by index. Integer keys keep tied rankings portable.
            score = (hi - lo) + 4 * wet
            scores.append((-int(score * 1e9 + 0.5), j))
        add = []
        for _, j in sorted(scores)[: (len(centers) + 1) // 2]:
            add.extend(((knots[j] + knots[j + 1]) / 2, (knots[-j - 2] + knots[-j - 1]) / 2))
        knots = sorted(knots + add)
    return knots


def wheel_axis(line, left, right, count, length, passes):
    x = list(line)
    for k in range(passes):
        add = []
        for side in ([1] if left else []) + ([-1] if right else []):
            z = x[::side]

            # Resolve the moving footprint as it enters/leaves each terminal zone.
            def score(i):
                h = abs(z[i + 1] - z[i])
                return int(1e9 * h * length / (length + abs(z[i] - z[0])) + 0.5)

            i = max(range(2 * count + k), key=score)
            add.append((z[i] + z[i + 1]) / 2)
        x = sorted(x + add)
    return x


def wheel_sweep(s, a, p, w, depth, dead, lines, ys, cells):
    """Fatigue sweep. Factor once and reduce signed histories before taking ranges."""
    import numpy as np
    from . import road_contact as contact
    from .road_grade import check

    check(
        a["lane"] == 0 and a["deadFactor"] == a["liveFactor"] == 1 and s["_fatigue"],
        "El barrido de huellas requiere el camión de fatiga.",
    )
    loc = [line[0] for line in lines] + [lines[-1][-1]]
    xs = [x for line in lines for x in line[:-1]] + [loc[-1]]
    c = s["contact"]
    webs = list(range(1, len(ys) - 1))
    model = mesh.Mesh(cells, xs, ys, s, s["_faceGrid"])
    model.K.elements = []  # Correct the short-beam residual even on small domains.
    panels, _ = model.assemble(4700000 * sqrt(a["fc"]) * a["cracked"], a["slab"], a["web"], depth, loc)
    patches = []
    pads = contact.supports(c, xs, ys, loc, webs, model.K, patches, model)
    stocks = [np.zeros((len(patch), 2)) for patch in patches]
    points = np.zeros((len(panels), 9, 3, 2))
    means = np.full((len(pads), 2), [np.inf, -np.inf])
    stages = s.get("_stations") or [np.linspace(x, y, c["samples"] + 1) for x, y in zip(loc, loc[1:])]
    anchors = [x for line in stages for x in line[:-1]] + [loc[-1]]
    batch = max(8, min(64, 16000000 // (model.K.size * 18)))
    balance = residual = loss = equilibrium = 0.0
    cases = 0

    def include(result, values):
        # For either elastic or released contact, service cases are first.
        # Lane load is zero, so a released case is relative to dead load.
        v = values[..., 4 : 4 + n]
        base = values[..., 0] if opened else 0.0
        np.minimum(result[..., 0], v.min(axis=-1) - base, out=result[..., 0])
        np.maximum(result[..., 1], v.max(axis=-1) - base, out=result[..., 1])

    gravity = []
    for start in range(0, len(anchors), batch):
        state = dict(s, _batch=anchors[start : start + batch])
        F = contact.forces(state, a, p, w, dead, loc, xs, ys, webs, model)
        n = F.shape[1] - 4
        cases += n
        error = F[2::5].sum(axis=0)
        U = model.K.solve_loads(F)
        del F

        def disp(patch):
            return np.asarray([shape @ U[ids] for ids, shape, _ in patch])

        opened = any(contact.combinations(disp(patch), a).min() < -1e-13 for patch in patches)
        if opened:
            U = contact.combinations(U, a)
            error = contact.combinations(error, a)
            forces, lost, _, r = contact.unilateral(model.K, U, patches, len(ys))
            loss = max(loss, max(lost))
            residual = max(residual, r)
        for i, (_, x, y, weights) in enumerate(pads):
            v = forces[i] if opened else sum(f * U[j] for j, f in weights.items())
            error -= v
            service = v[4 : 4 + n] if opened else v[0] + v[4:]
            means[i, 0] = min(means[i, 0], v[0], service.min())
            means[i, 1] = max(means[i, 1], v[0], service.max())
            point = disp(patches[i]) * c["bedK"]
            if opened:
                np.maximum(point, 0, out=point)
            if start == 0:
                gravity.append(point[:, 0].copy())
            include(stocks[i], point)
        balance = max(balance, float(abs(error if opened else contact.combinations(error, a)).max()))
        for i, (ids, r) in enumerate(panels):
            pressure = r[:54].reshape(9, 6, -1)[:, :3] @ U[ids]
            include(points[i], pressure)
        for row in model.moments.values():
            equilibrium = max(equilibrium, float(abs(np.array(list(row.values())).T @ U[list(row)]).max()))
        for _, _, ids, r, xy, *_ in model.unions:
            l, r0, shear = r[:3] @ U[ids]
            equilibrium = max(equilibrium, float(abs(l - r0 - shear * np.linalg.norm(xy[1] - xy[0])).max()))
        del U
    span = points[..., 1] - points[..., 0]
    mid = np.array([sum(box[0]) / 2 for box in model.boxes])
    zones = [span, span[mid - loc[0] < s["_endZone"][0]], span[loc[-1] - mid < s["_endZone"][1]]]
    ranges = [[float(v[:, :, :2].max()), float(v[:, :, 2].max())] for v in zones]
    pressures = []
    for i, (line, x, y, _) in enumerate(pads):
        lo, hi = stocks[i].T
        pressures.append(
            [
                line,
                x,
                y,
                *(means[i] / (c["padW"] * c["padL"])).tolist(),
                float((gravity[i] + lo).min()),
                float((gravity[i] + hi).max()),
                float((hi - lo).max()),
            ]
        )
    return (
        dict(
            nodes=model.count,
            cases=cases,
            balance=balance,
            residual=residual,
            loss=[loss],
            _local=dict(equilibrium=equilibrium),
            _ranges=ranges,
        ),
        pressures,
        None,
    )


def step(spec, a, spatial, width, depth, model, report, count, divisions=None):
    from .road_contact import analyze

    contact = report["contact"]
    final = contact["nonlinear"]["steps"][-1]
    ys = contact["y"]
    loc = [line[0] for line in contact["x"]] + [contact["x"][-1][-1]]
    domains = [loc] if spec["continuous"] else [loc[i : i + 2] for i in range(len(loc) - 1)]
    peaks = []
    pressure = []
    nodes = cases = 0
    balance = residual = loss = equilibrium = 0
    rolling = divisions and spec["review"].get("wheel")
    for i, bounds in enumerate(domains):
        lines, zones = grid(bounds, spec["contact"]["padL"], count, (spec["panels"] + 1) // 2)
        state = dict(spec, _endZone=zones)
        if divisions:
            # Keep the final longitudinal grid, including all midside stations.
            lines = [
                [v for l, r in zip(line, line[1:]) for v in (l, (l + r) / 2)] + [line[-1]] for line in lines
            ]
            if rolling:
                c = spec["contact"]
                lines = [
                    wheel_axis(line, j == 0, j == len(lines) - 1, count, c["wheelL"], divisions - 4)
                    for j, line in enumerate(lines)
                ]
                state["_faceGrid"] = wheel_grid(
                    face_grid(ys, a["web"], 4),
                    ys[1:-1],
                    a["web"],
                    width,
                    spatial["track"],
                    spatial["edge"],
                    c,
                    divisions - 4,
                )
            else:
                state["_faceGrid"] = face_grid(ys, a["web"], divisions)
            cells = mesh.initial(lines, state["_faceGrid"])
        else:
            cells = mesh.initial(lines, ys)
            cells = mesh.split(cells, set(cells))
        if "stations" in final:
            state["_stations"] = final["stations"][i : i + len(lines)]
        load, pads, _ = (wheel_sweep if rolling else analyze)(
            state, a, spatial, width, depth, model["dead"], lines, ys, cells
        )
        if divisions:
            pressure.extend(row[1:] for row in pads)
        nodes += load["nodes"]
        cases += load["cases"]
        balance = max(balance, load["balance"])
        residual = max(residual, load["residual"])
        loss = max(loss, max(load["loss"]))
        equilibrium = max(equilibrium, load["_local"]["equilibrium"])
        for m, t in load["_ranges"]:
            life = endurance(spec, report["traffic"], m + t, 0, a["slab"], model["slab"]["area"])
            peaks.append([m, t, life["stress"], life["damage"]])
    return dict(
        divisions=divisions or count,
        **(dict(pressure=pressure) if divisions else {}),
        nodes=nodes,
        cases=cases,
        balance=balance,
        residual=residual,
        loss=loss,
        equilibrium=equilibrium,
        peaks=peaks,
    )


def study(spec, a, spatial, width, depth, model, report, *, transverse=False):
    count = spec["review"]["ends"]
    spans = len(report["contact"]["x"]) if spec["continuous"] else 1
    middle = (spec["panels"] + 1) // 2
    steps = []
    streak = 0

    def valid(t):
        return (
            t["balance"] <= 1e-5 and t["loss"] == 0 and t["residual"] <= 1e-7 and t["equilibrium"] <= 1e-5
        )

    def measures(row):
        yield from (v for zone in row["peaks"] for v in zone)
        yield from (v for pad in row.get("pressure", []) for v in pad[2:])

    last = spec["review"].get("faceEnd", 4)
    for n in range(last - 2, last + 1) if transverse else range(1, count + 1):
        nx = 4 * (middle * spans + 2 * (count if transverse else n)) + 1
        ny = (
            2 * len(face_grid(report["contact"]["y"], a["web"], n)) - 1
            if transverse
            else 4 * (len(report["contact"]["y"]) - 1) + 1
        )
        if transverse and spec["review"].get("wheel"):
            nx += 4 * (n - 4)
            ys = report["contact"]["y"]
            ny = (
                2
                * len(
                    wheel_grid(
                        face_grid(ys, a["web"], 4),
                        ys[1:-1],
                        a["web"],
                        width,
                        spatial["track"],
                        spatial["edge"],
                        spec["contact"],
                        n - 4,
                    )
                )
                - 1
            )
        if nx * ny > (12000 if transverse else 3200):
            break
        current = step(
            spec,
            a,
            spatial,
            width,
            depth,
            model,
            report,
            count if transverse else n,
            n if transverse else None,
        )
        current["change"] = 0
        if steps:
            previous = steps[-1]
            current["change"] = max(
                abs(x - y) / max(1e-12, x, y)
                for x, y in zip(measures(previous), measures(current), strict=True)
            )
            streak = (
                streak + 1
                if valid(current) and valid(previous) and current["change"] <= spec["contact"]["tol"]
                else 0
            )
        steps.append(current)
    limited = len(steps) < (3 if transverse else count)
    result = dict(
        steps=steps,
        limited=limited,
        stable=not limited and streak >= 2,
    )

    if not transverse:
        result["section"] = section(a["fc"], a["cracked"], depth, a["slab"], a["web"])
        if spec["review"].get("transverse"):
            result["transverse"] = (
                dict(steps=[], stable=False, limited=True)
                if limited
                else study(spec, a, spatial, width, depth, model, report, transverse=True)
            )
    return result
