"""Non-installable 3D trials on the direct truss. mm, MPa, kN.
The truss gives the target axial forces, NOT the reactions of a bent bar.
Displaced ends and changes of direction require additional load paths.
"""

from math import ceil, pi, sqrt
import numpy as np

from . import metal_layout_clash as clash
from .metal_cap_ties import too_close

ROUTES = {"RADIAL": "Radial", "CW": "Horario", "CCW": "Antihorario"}


def cage(r, index, starters):
    """Wind only over the common, modelled starter length below the interface.
    Never infer shaft length or uplift resistance from a graphical stub.
    """
    center = r["layout"]["piles"][index]
    head = -r["layout"]["cap"][4]
    name = f"Pilote {index + 1}"
    spec = r["seismic"]["starters"].get(name)
    if not spec or not starters:
        return None
    length = min(head - b["points"][0][2] for b in starters)
    if r["pileLength"] > 0:
        length = min(length, r["pileLength"] - 75)
    db, pitch = spec["link"], spec["step"]
    turns = min(16, int((length - 2 * db) // pitch))
    if turns < 1 or pitch < db + 27:
        return None
    radius = max(np.linalg.norm(np.subtract(b["points"][0][:2], center)) + b["db"] / 2 for b in starters)
    # Allow room for both the polygon error and the wire itself.
    radius = (radius + db / 2) / (2 * np.cos(pi / 128) - 1)
    if radius + db / 2 + max(75, r["assumptions"]["coverMM"]) > r["pileD"] / 2:
        # Alternative winding with at least the initial transverse area per mm.
        # Remains a trial; spiral detailing and anchorage must be qualified.
        pitch = int(pitch * (10 / db) ** 2)
        if pitch < 37:
            return None
        db = 10
        turns = min(16, int((length - 2 * db) // pitch))
        radius = max(np.linalg.norm(np.subtract(b["points"][0][:2], center)) + b["db"] / 2 for b in starters)
        radius = (radius + db / 2) / (2 * np.cos(pi / 128) - 1)
    if turns < 1 or radius + db / 2 + max(75, r["assumptions"]["coverMM"]) > r["pileD"] / 2 + 1e-6:
        return None
    t = np.linspace(0, turns, turns * 128 + 1)
    x, y = center
    pts = np.column_stack(
        (x + radius * np.cos(2 * pi * t), y + radius * np.sin(2 * pi * t), head - db - t * pitch)
    )
    return dict(
        id=f"JP{index + 1}",
        kind="HELIX",
        owner=name,
        db=db,
        points=pts.tolist(),
        openEnds=True,
        pad=float(radius * (1 - np.cos(pi / 128))),
        turns=turns,
        pitch=pitch,
        radius=float(radius),
        starters=[b["id"] for b in starters],
        lengthMM=float(turns * np.hypot(2 * pi * radius, pitch)),
    )


def bearing(db, force, fc):
    """Trial annular plate. No enhancement for confinement. A cantilever strip
    screens bending for a nominal 345 MPa plate. No product qualification.
    """
    area = pi * db**2 / 4
    net = max(4 * area, force * 1000 / (0.65 * 0.85 * fc))
    diameter = 5 * ceil(sqrt(4 * (net + area) / pi) / 5)
    pressure = force * 1000 / (pi * diameter**2 / 4 - area)
    arm = (diameter - db) / 2
    t = 5 * ceil(max(12, arm * sqrt(3 * pressure / (0.9 * 345)), force * 1000 / (pi * db * 0.6 * 345)) / 5)
    return dict(
        diameter=diameter,
        thickness=t,
        bearingDC=pressure / (0.65 * 0.85 * fc),
        bendingDC=3 * pressure * arm**2 / (0.9 * 345 * t * t),
        shearDC=force * 1000 / (pi * db * t * 0.6 * 345),
    )


class Clearance:
    """Batch capsule queries against the fixed assembly and checked trials.
    AABB is only a prefilter. All hits are finite-chord or pocket tests.
    """

    def __init__(self, r):
        anchors, self.pockets = clash.obstacles(r)
        self.fixed = self.lines(r["steel"]["bars"] + anchors)
        self.extra = []

    @staticmethod
    def lines(rows):
        heads = []
        tails = []
        sizes = []
        gaps = []
        for b in rows:
            p = np.array(b["points"], float)
            heads.append(p[:-1])
            tails.append(p[1:])
            sizes.extend([b["db"] / 2 + b.get("pad", 0)] * (len(p) - 1))
            gaps.extend([25 if b["kind"] in ("BOLT", "HEAD", "SURFACE_HEAD") else 0] * (len(p) - 1))
        return np.vstack(heads), np.vstack(tails), np.array(sizes), np.array(gaps)

    def local(self, pts, reach):
        x, y, size, gap = self.fixed
        lo, hi = pts.min(0) - reach, pts.max(0) + reach
        mask = ((np.minimum(x, y) - size[:, None] <= hi) & (np.maximum(x, y) + size[:, None] >= lo)).all(1)
        rows = [x[mask], y[mask], size[mask], gap[mask]]
        if self.extra:
            rows = [np.concatenate(pair) for pair in zip(rows, self.lines(self.extra))]
        return rows

    def clear(self, pts, radius, solids, head=False):
        a, b = pts[:, :-1], pts[:, 1:]
        low = np.minimum(a, b)
        high = np.maximum(a, b)
        keep = np.ones(len(pts), bool)
        for _, lo, hi in self.pockets:
            ids, j = np.where(((low <= hi + radius + 25) & (high >= lo - radius - 25)).all(2))
            if len(ids):
                hits = clash.box_distance(a[ids, j], b[ids, j], lo, hi) < radius + 25
                keep[ids[hits]] = False
        x, y, sizes, gaps = solids
        # Bound memory for dense cages. Test one chord per remaining path.
        xl = np.minimum(x, y)
        xh = np.maximum(x, y)
        for k in range(a.shape[1]):
            inds = np.flatnonzero(keep)
            if not len(inds):
                break
            pad = radius + sizes + max(60, 3 * radius if not head else 0)
            mask = np.ones((len(inds), len(x)), bool)
            for axis in (2, 0, 1):
                mask &= (high[inds, k, axis, None] >= xl[:, axis] - pad) & (
                    low[inds, k, axis, None] <= xh[:, axis] + pad
                )
            i, j = np.where(mask)
            if not len(j):
                continue
            ids = inds[i]
            u, v = a[ids, k], b[ids, k]
            gap = np.maximum(gaps[j], 25 if head else 0)
            if not head:
                p, q = u - v, x[j] - y[j]
                parallel = (p * q).sum(1) ** 2 >= 0.98 * (p * p).sum(1) * (q * q).sum(1)
                gap = np.where(parallel, np.maximum(40, 3 * np.maximum(radius, sizes[j])), gap)
            bad = too_close(u, v, x[j], y[j], radius + sizes[j] + gap)
            keep[ids[bad]] = False
        return keep


def unit(v):
    return v / np.maximum(1e-10, np.linalg.norm(v, axis=-1, keepdims=True))


def candidates(check, solids, r, start, pile, db, plate, mode):
    """Search both nodal regions, not the centrelines of bolts and shafts.
    Tangent circular bend with centreline radius >= 6 db.
    """
    a = np.array(start["xyz"])
    h = r["layout"]["cap"][4]
    b = np.array([*r["layout"]["piles"][pile], -h])
    R = plate["diameter"] / 2
    t = plate["thickness"]
    room = r["seismic"]["starters"][f"Pilote {pile + 1}"]["radius"] - R - 22
    if room <= 0:
        return
    j = np.arange(1, 513)
    phase = {"RADIAL": 0, "CW": -1, "CCW": 1}[mode]
    theta = np.arctan2((a - b)[1], (a - b)[0]) + phase * 0.45

    def offsets(angle, rad, z):
        return np.column_stack((rad * np.cos(angle), rad * np.sin(angle), z))

    key = start["kind"] == "Llave"
    x = a + offsets(
        theta + j * 2.39996, (275 if key else 130) + j * 57 % 265, (j * 97 % 400) - (400 if key else 90)
    )
    y = b + offsets(
        theta + phase * 0.67 + ((j * 1.997) % 3.8 - 1.9),
        room * (0.025 + 0.975 * (j * 0.753 % 1)),
        np.minimum(0.76 * h, 155 + R + j * 113 % (820 if key else 550)),
    )
    # Reject blocked seats before computing arcs. Segment checks include the
    # outer face of each head, not just its centre.
    x = x[check.clear(np.stack((x, x + [0, 0, 0.001]), axis=1), R, solids, True)]
    y = y[check.clear(np.stack((y, y + [0, 0, 0.001]), axis=1), R, solids, True)]
    if not len(x) or not len(y):
        return
    take = np.linspace(0, len(x) * len(y) - 1, min(320, len(x) * len(y)), dtype=int)
    x, y = x[take // len(y)], y[take % len(y)]
    down = (x[:, 2] > y[:, 2] + 4 * db) & (((y - x) * (b - a)).sum(1) > 0)
    x, y = x[down], y[down]
    if not len(x):
        return
    u = unit(y - x)
    side = unit(np.cross(u, [0, 0, 1]))
    turn = phase if phase else np.where(np.arange(len(u)) % 2, 1, -1)[:, None]
    w = (x + y) / 2 + side * turn * np.clip(np.linalg.norm(y - x, axis=1, keepdims=True) * 0.13, 32, 180)
    f, g = unit(w - x), unit(y - w)
    angle = np.arccos(np.clip((f * g).sum(1), -1, 1))
    rad = 6 * db
    tangent = rad * np.tan(angle / 2)
    ok = (angle > 0.01) & (
        tangent + 2 * db < np.minimum(np.linalg.norm(w - x, axis=1), np.linalg.norm(y - w, axis=1))
    )
    x, y, f, g, w, tangent, angle = (v[ok] for v in (x, y, f, g, w, tangent, angle))
    if not len(x):
        return
    n = unit(g - f * (g * f).sum(1, keepdims=True))
    first = w - tangent[:, None] * f
    phi = angle[:, None, None] * np.linspace(0, 1, 7)[None, :, None]
    arc = first[:, None] + rad * (np.sin(phi) * f[:, None] + (1 - np.cos(phi)) * n[:, None])
    path = np.concatenate([x[:, None], arc, y[:, None]], 1)
    tops = np.stack([x - t * f, x], 1)
    feet = np.stack([y, y + t * g], 1)
    pad = rad * (1 - np.cos(angle / 12))
    ok = check.clear(tops, R, solids, True) & check.clear(feet, R, solids, True)
    # The lower mechanical seat must actually lie inside the outer starters.
    spec = r["seismic"]["starters"][f"Pilote {pile + 1}"]
    ok &= np.linalg.norm(feet[:, :, :2] - b[:2], axis=2).max(1) + R + spec["db"] / 2 <= spec["radius"]
    ok &= (feet[:, :, 2].max(1) + R <= -h + spec["ld"]) & (feet[:, :, 2].min(1) - R >= -h)
    idx = np.flatnonzero(ok)
    if not len(idx):
        return
    idx = idx[check.clear(path[idx], db / 2 + pad.max(), solids)]
    from .metal_direct_stm import inside

    for k in idx:
        parts = [(path[k], db + 2 * pad[k]), (tops[k], 2 * R), (feet[k], 2 * R)]
        if not all(
            inside(r, start["owner"], pile, p, q, d) for pts, d in parts for p, q in zip(pts, pts[1:])
        ):
            continue
        yield path[k], tops[k], feet[k], float(pad[k]), float(angle[k])


def deviation(path, origin, target, force):
    """Forces exerted by the deviated tie on the concrete. Their difference
    from the ideal ray, including eccentric couples, must be resisted locally.
    """
    f, g = unit(path[1] - path[0]), unit(path[-1] - path[-2])
    direction = unit(target - origin)
    return dict(
        deviationKN=float(force * np.linalg.norm(g - f)),
        bendVectorKN=(force * (g - f)).tolist(),
        upperKN=float(force * np.linalg.norm(f - direction)),
        lowerKN=float(force * np.linalg.norm(g - direction)),
        upperKNm=float(force * np.linalg.norm(np.cross(path[0] - origin, f)) / 1000),
        lowerKNm=float(force * np.linalg.norm(np.cross(path[-1] - target, g)) / 1000),
    )


def bundle(check, r, link, start, end, number, mode):
    fc, fy = (r["assumptions"][k] for k in ("fcMPa", "fyMPa"))
    pile = end["index"] - 1
    origin, target = np.array(start["xyz"]), np.array(end["xyz"])
    best = 0
    sample = []
    solids = check.local(np.array([origin, target]), max(1250, r["pileD"] / 2 + 850))
    options = {}
    for db in (32, 28, 25, 22, 20, 18, 16, 36):
        n = ceil(link["tieMM2"] / (pi * db**2 / 4))
        if n <= 12:
            options[n] = min(db, options.get(n, db))
    for n, db in options.items():
        force = link["tensionKN"] / n
        plate = bearing(db, force, fc)
        pieces = []
        for path, top, base, pad, angle in candidates(check, solids, r, start, pile, db, plate, mode):
            if pieces:
                other = check.lines(pieces)
                if not all(
                    check.clear(p[None], rad, other, hd)[0]
                    for p, rad, hd in (
                        (top, plate["diameter"] / 2, True),
                        (base, plate["diameter"] / 2, True),
                        (path, db / 2 + pad, False),
                    )
                ):
                    continue
            name = f"D{number}.{len(pieces) // 3 + 1}"
            common = dict(
                required=n,
                owner=start["owner"],
                link=number,
                pile=pile + 1,
                forceKN=force,
                case=link["tensionCase"],
            )
            pieces.append(
                dict(
                    **common,
                    id=name,
                    db=db,
                    kind="BENT",
                    points=path.tolist(),
                    pad=pad,
                    openEnds=True,
                    radius=6 * db,
                    angle=float(np.degrees(angle)),
                    lengthMM=float(
                        np.linalg.norm(path[1] - path[0])
                        + np.linalg.norm(path[-1] - path[-2])
                        + 6 * db * angle
                    ),
                    **deviation(path, origin, target, force),
                )
            )
            for face, p in (("A", top), ("B", base)):
                pieces.append(
                    dict(
                        **common,
                        id=name + face,
                        kind="HEAD",
                        db=plate["diameter"],
                        points=p.tolist(),
                        **plate,
                    )
                )
            if len(pieces) / n > len(sample) / max(1, sample[0]["required"] if sample else 1):
                sample = list(pieces)
                best = len(pieces) // 3
            if len(pieces) == n * 3:
                return pieces, dict(count=n, db=db, steelDC=link["tieMM2"] / (n * pi * db**2 / 4), **plate)
    return sample, dict(reason="Sin paquete completo con holgura y recubrimiento", partial=best)


def design(r, d, mode):
    check = Clearance(r)
    nodes = d["nodes"]
    cages = []
    rows = {}
    for i in range(len(r["layout"]["piles"])):
        name = f"Pilote {i + 1}"
        bars = [b for b in r["steel"]["bars"] if b["owner"] == name and b["kind"] == "START"]
        coil = cage(r, i, bars)
        if coil:
            cages.append(coil)
        rows[name] = dict(starters=len(bars), turns=coil["turns"] if coil else 0, requested=0, routed=0)
    # No trial seat below the pile interface. Only the confining spiral
    # follows the actual starters into the shaft.
    routes = []
    partial = []
    targets = [(i, v) for i, v in enumerate(d["links"], 1) if "trial" in v]
    for i, v in sorted(targets, key=lambda p: -p[1]["tieMM2"]):
        start, end = nodes[v["i"]], nodes[v["j"]]
        row = rows[f"Pilote {end['index']}"]
        row["requested"] += 1
        pieces, info = (
            bundle(check, r, v, start, end, i, mode)
            if row["turns"]
            else ([], dict(reason="Jaula sin espacio o sin arranques suficientes"))
        )
        if pieces and "partial" in info:
            partial.append((pieces, i))
            pieces = []
        if pieces:
            row["routed"] += 1
            check.extra.extend(pieces)
        routes.append(
            dict(
                link=i,
                source=start["owner"],
                kind=start["kind"],
                index=start["index"],
                pile=end["index"],
                tensionKN=v["tensionKN"],
                case=v["tensionCase"],
                fit=bool(pieces),
                **info,
            )
        )
    # Only after complete bundles have priority, show the fraction that
    # physically fits. Never redistribute the missing force to these bars.
    placed = {v["link"]: v for v in routes}
    for group, i in partial:
        v = placed[i]
        v.update(shown=0, required=group[0]["required"])
        for j in range(0, len(group), 3):
            bars = group[j : j + 3]
            if check.extra:
                other = check.lines(check.extra)
                if not all(
                    check.clear(
                        np.array([b["points"]]), b["db"] / 2 + b.get("pad", 0), other, b["kind"] == "HEAD"
                    )[0]
                    for b in bars
                ):
                    continue
            v["shown"] += 1
            for b in bars:
                b["incomplete"] = True
            check.extra.extend(bars)
        v["missingKN"] = v["tensionKN"] * (1 - v["shown"] / v["required"])
    for t in routes:
        if not t["fit"]:
            t.setdefault("missingKN", t["tensionKN"])
    refine(r, check.extra, cages)
    bars = check.extra + cages
    # Independent final whole-model audit. A plate intentionally seats on
    # its OWN bar. All other contacts, even within a group, are checked.
    names = {b["id"] for b in bars}
    own = {(b["id"][:-1], b["id"]) for b in bars if b["kind"] == "HEAD"}
    hits = [
        h
        for h in clash.audit(bars + r["steel"]["bars"], *clash.obstacles(r))
        if h["a"] in names and (h["a"], h["b"]) not in own
    ]
    bent = [b for b in bars if b["kind"] == "BENT"]
    routed = sum(t["fit"] for t in routes)
    summary = dict(
        mode=ROUTES[mode],
        requested=len(routes),
        routed=routed,
        missing=len(routes) - routed,
        enlarged=sum(b["radius"] > b["initialRadius"] for b in bent),
        bendPending=sum(b["bend"]["ratio"] > 1 for b in bent),
        bendPeak=max((b["bend"]["ratio"] for b in bent), default=None),
        partial=sum(bool(b.get("incomplete")) for b in bent),
        bars=len(bent),
        heads=2 * len(bent),
        cages=len(cages),
        piles=rows,
        pairs=len(hits),
        openForceKN=max((t.get("missingKN", 0) for t in routes), default=0),
        shaftKnown=r["pileLength"] > 0,
        peakKN=max((b["deviationKN"] for b in bent), default=None),
        bearingPeak=max((v["bearingDC"] for v in bars if v["kind"] == "HEAD"), default=None),
        returnKN=max((max(b["upperKN"], b["lowerKN"]) for b in bent), default=None),
        momentKNm=max((max(b["upperKNm"], b["lowerKNm"]) for b in bent), default=None),
        approved=False,
    )
    return dict(summary=summary, routes=routes, bars=bars, conflicts=hits)


def rank(summary):
    return (
        summary["pairs"],
        len(summary["piles"]) - summary["cages"],
        summary["missing"] / max(1, summary["requested"]),
        summary["peakKN"] or 0,
    )


def bend_screen(bar, fc):
    """Uniform radial pressure on a strip one bar diameter wide.
    Use the same conservative stress screen as the parent strut. This is
    not a codified bend capacity, or a substitute for splitting checks.
    """
    radius, db, force = bar["radius"], bar["db"], bar["forceKN"]
    pressure = force * 1000 / (radius * db)
    limit = 0.75 * 0.85 * 0.4 * fc
    required = max(radius, 5 * ceil(force * 1000 / (db * limit * 5)))
    # A larger fillet on these tangents consumes straight seating length.
    p = np.asarray(bar["points"])
    straight = min(np.linalg.norm(p[1] - p[0]), np.linalg.norm(p[-1] - p[-2]))
    lost = (required - radius) * np.tan(np.radians(bar["angle"]) / 2)
    return dict(
        pressureMPa=pressure,
        referenceMPa=limit,
        ratio=pressure / limit,
        radiusMM=required,
        straightMarginMM=float(straight - lost - 2 * db),
    )


def refillet(bar, radius):
    """Keep the two mechanical seats, end directions and bend plane fixed."""
    p = np.asarray(bar["points"])
    f, g = unit(p[1] - p[0]), unit(p[-1] - p[-2])
    theta = np.radians(bar["angle"])
    corner = p[1] + bar["radius"] * np.tan(theta / 2) * f
    normal = unit(g - f * np.dot(g, f))
    tangent = radius * np.tan(theta / 2)
    first = corner - tangent * f
    # Bound sagitta to 0.25 mm, irrespective of the new radius.
    chords = max(6, ceil(theta / (2 * np.arccos(1 - 0.25 / radius))))
    phi = np.linspace(0, theta, chords + 1)[:, None]
    arc = first + radius * (np.sin(phi) * f + (1 - np.cos(phi)) * normal)
    path = np.vstack([p[0], arc, p[-1]])
    length = np.linalg.norm(p[-1] - arc[-1]) + np.linalg.norm(first - p[0]) + radius * theta
    return dict(
        points=path.tolist(),
        radius=radius,
        lengthMM=float(length),
        pad=float(radius * (1 - np.cos(theta / (2 * chords)))),
    )


def refine(r, pieces, cages):
    """Retry larger radii, one at a time. Do not move adjacent trials,
    credit missing steel or alter the equilibrated parent truss.
    """
    from .metal_direct_stm import inside

    check = Clearance(r)
    fc = r["assumptions"]["fcMPa"]
    for b in pieces:
        if b["kind"] != "BENT":
            continue
        old = bend_screen(b, fc)
        b["initialRadius"] = b["radius"]
        b["initialPressureMPa"] = old["pressureMPa"]
        if old["ratio"] <= 1:
            b["resize"] = "Sin cambio"
        elif old["straightMarginMM"] < 0:
            b["resize"] = "Tangente insuficiente"
        else:
            trial = refillet(b, old["radiusMM"])
            p = np.array(trial["points"])
            rad = b["db"] / 2 + trial["pad"]
            # The seat-to-bar contact is intentional. Keep the complete
            # short straight lengths, and all other heads, in the audit.
            skip = {b["id"] + suffix for suffix in ("", "A", "B")}
            check.extra = [v for v in pieces if v["id"] not in skip] + cages
            if not all(inside(r, b["owner"], b["pile"] - 1, u, v, 2 * rad) for u, v in zip(p, p[1:])):
                b["resize"] = "Recubrimiento"
            elif not check.clear(p[None], rad, check.local(p, 200))[0]:
                b["resize"] = "Interferencia al ampliar"
            else:
                b.update(trial)
                b["resize"] = "Radio ampliado"
        b["bend"] = bend_screen(b, fc)
