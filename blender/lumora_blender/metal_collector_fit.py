"""Trial collector geometry, stiffness sensitivity and cage clearance.

All dimensions are in mm. Existing reinforcement and reference checks are read-only.
The equivalent area of the untreated members is a sensitivity parameter, not
a measured cracked stiffness. Even a fully routed field remains unapproved.
"""

from math import pi
import numpy as np
from . import metal_collectors as co

OPTIONS = {"LIGHT": "Ligero", "BALANCED": "Equilibrado", "RESERVE": "Mayor sección"}
# Two parallel bars. Higher demand may promote individual edges to larger stock.
START = {"LIGHT": 16, "BALANCED": 18, "RESERVE": 20}
ES = 200000.0
FACTORS = (0.5, 0.25, 1.0)


def validate(g):
    goals = g["tuning"]
    if (
        "collectors" not in g
        or not isinstance(goals, dict)
        or goals.keys() != g["supports"].keys()
        or any(v not in tuple(OPTIONS) for v in goals.values())
    ):
        raise ValueError("Elige un objetivo de ajuste por apoyo para la red de colectores.")


def position(r, field, step):
    """Each node searches a separate grid. Use the free zone, proximity to
    the nearest pile and distance to the incoming nodes as local objectives.
    Reanalyse the whole candidate before comparing it with its parent.
    """
    g = r["layout"]
    pts = np.array([n["xyz"] for n in field["nodes"]], float)
    piles = np.array([n["xyz"] for n in field["nodes"] if n["kind"] == "Pilote"])
    cap = g["cap"]
    offsets = {}
    cover = max(75, r["assumptions"]["coverMM"])
    for i, node in enumerate(field["nodes"]):
        if node["kind"] != "Colector":
            continue
        name = node["owner"]
        host = g["supports"][name]
        center = np.add(r["ref"][name]["xy"], host["offset"])
        start = pts[i].copy()
        # Try staggered seats for orthogonal headed bars.
        axis = 0 if g["seismicClosures"][name] == "XY" else 1
        db = r["steel"]["supports"][name]["db"]
        outward = np.sign(start[:2] - center)
        # Stagger end seats by about three longitudinal diameters.
        shift = min(5 * int(3 * db / 5), 0.12 * host["size"][axis])
        start[axis] -= outward[axis] * shift
        start[1 - axis] += outward[1 - axis] * 5 * round(db / 20)
        if step == 0:
            offsets[name, node["index"]] = (start - pts[i]).tolist()
            continue
        grid = np.indices((3, 3, 3)).reshape(3, -1).T - 1
        p = start + grid * np.minimum(
            [step, step, 2 * step], [*np.multiply(host["size"], 0.025), cap[4] * 0.04]
        )
        clearance = np.minimum.reduce(
            [
                -p[:, 2] - cover,
                cap[4] + p[:, 2] - cover,
                (np.array(cap[2:4]) / 2 - abs(p[:, :2] - cap[:2])).min(1) - cover,
                np.linalg.norm(p[:, None] - np.delete(pts, i, 0), axis=2).min(1) / 2,
            ]
        )
        spans = np.linalg.norm(p[:, None] - piles, axis=2).min(1)
        feeds = [v["i"] for v in field["links"] if v["j"] == i and v["role"] == "FEED"]
        paths = np.linalg.norm(p[:, None] - pts[feeds], axis=2).mean(1) if feeds else 0
        # Raise nodes with a highly stressed pile leg. Prefer more depth for
        # those governed by the compression envelope.
        peak = field["summary"]["legKN"]
        leg = max(
            (v["tensionKN"] for v in field["links"] if v["role"] == "PILE" and v["j"] == i), default=0.0
        )
        local = node["section"]["dc"] / max(field["summary"]["peak"], 1e-8)
        balance = leg / max(peak, 1.0e-8) - local
        score = clearance - 0.10 * spans - 0.08 * paths + 4 * balance * (p[:, 2] - start[2])
        score[-p[:, 2] <= g["breakout"]["penetration"] + cover] = -np.inf
        offsets[name, node["index"]] = (p[score.argmax()] - pts[i]).tolist()
    return offsets


def case_row(t, factor):
    q = t["summary"]
    return dict(
        factor=factor,
        **{
            key: q[key]
            for key in (
                "legKN",
                "tieKN",
                "peak",
                "nodeFailures",
                "strutFailures",
                "angleFailures",
                "strutPending",
                "strutPeak",
                "residualKN",
            )
        },
    )


def size(args, depth, offsets, drop=None):
    r = args[0]
    g = r["layout"]
    same = co.solve(*args, depth, drop=drop, offsets=offsets)
    ring = [(ix, v) for ix, v in enumerate(same["links"]) if v["role"] == "RING"]
    # Normalize the common primary EA by the smallest tributary longitudinal
    # area per collector. Explicitly retain the former uniform-EA field too.
    base = min(
        r["steel"]["supports"][name]["area"] / row["count"] for name, row in same["summary"]["rows"].items()
    )
    # Size and seat the uniform reference first. Do not reduce its demand
    # by softening a member that has not actually been detailed.
    co.route(r, same, audit=False)
    sections = {}
    for _, v in ring:
        seat = v.get("seat", {})
        name = same["nodes"][v["i"]]["owner"]
        db = seat.get("db", START[g["tuning"][name]])
        count = seat.get("count", min(12, max(2, int(np.ceil(v["tieMM2"] / (pi * db**2 / 4))))))
        sections[v["i"], v["j"]] = (count, db)
    fy = r["assumptions"]["fyMPa"]
    for iteration in range(4):
        fields = [
            co.solve(*args, depth, drop=drop, offsets=offsets, sections=sections, primary=ES * base * f)
            for f in FACTORS
        ]
        t = fields[0]
        updated = {}
        ratios = []
        equivalent = []
        for ix, ref in ring:
            v = t["links"][ix]
            n, db = v["stock"]
            area = n * pi * db**2 / 4
            k = max(range(len(fields)), key=lambda j: fields[j]["links"][ix]["tensionKN"])
            governing = fields[k]["links"][ix]
            uniform = ref["tensionKN"] >= governing["tensionKN"]
            if uniform:
                governing = ref
            need = governing["tensionKN"] * 1000 / (0.75 * fy)
            v.update(
                designKN=governing["tensionKN"],
                designCase=governing["tensionCase"],
                factor=None if uniform else FACTORS[k],
                uniformKN=ref["tensionKN"],
                tieMM2=need,
                sectionMM2=area,
            )
            ratios.append(need / area)
            equivalent.append(ref["tieMM2"] / area)
            if need > area and db < max(co.DIAMETERS):
                updated[v["i"], v["j"]] = (n, next(d for d in co.DIAMETERS if d > db))
        if not updated or iteration == 3:
            break
        sections.update(updated)
    q = t["summary"]
    cols = [v for v in t["nodes"] if v["kind"] == "Colector"]
    for v in cols:
        v["offsetMM"] = offsets[v["owner"], v["index"]]
    cases = [case_row(field, f) for field, f in zip(fields, FACTORS)]
    q["ties"] = sum(t["links"][i]["designKN"] > co.direct.EPS for i, _ in ring)
    for name, row in q["rows"].items():
        active = [
            t["links"][i]
            for i, v in ring
            if t["nodes"][v["i"]]["owner"] == name and t["links"][i]["designKN"] > co.direct.EPS
        ]
        row.update(ties=len(active), tieKN=max((v["designKN"] for v in active), default=0.0))
    q["fitStudy"] = dict(
        primaryMM2=base,
        states=cases,
        uniform=case_row(same, None),
        cycles=iteration + 1,
        uniformOver=sum(v > 1 for v in equivalent),
        uniformDC=max(equivalent),
        steelDC=max(ratios),
        over=sum(v > 1 for v in ratios),
        minDepthMM=min(-v["xyz"][2] for v in cols),
        maxDepthMM=max(-v["xyz"][2] for v in cols),
        moved=sum(any(v["offsetMM"]) for v in cols),
        maxLegKN=max([same["summary"]["legKN"]] + [v["legKN"] for v in cases]),
        maxPeak=max([same["summary"]["peak"]] + [v["peak"] for v in cases]),
        maxResidualKN=max([same["summary"]["residualKN"]] + [v["residualKN"] for v in cases]),
        approved=False,
    )
    if any(v["role"] == "RING" and v["factor"] is not None for v in t["links"]):
        co.route(r, t, audit=False)
    else:
        for ix, ref in ring:
            if "seat" in ref:
                t["links"][ix]["seat"] = ref["seat"]
        for key in ("fit", "blocked", "bars", "pairs", "momentKNm", "bearingPeak"):
            q[key] = same["summary"][key]
        for name, row in q["rows"].items():
            row["fit"] = same["summary"]["rows"][name]["fit"]
        t.update(bars=same["bars"], conflicts=[])
    q["fitStudy"]["kg"] = sum(
        b["lengthMM"] * pi * b["db"] ** 2 / 4 * 7.85e-6 for b in t["bars"] if b["kind"] == "SECONDARY"
    )
    return t


def rank(q):
    a = q["fitStudy"]
    states = a["states"] + [a["uniform"]]
    return (
        q["pairs"],
        q.get("missing", 0),
        max(v["nodeFailures"] + v["strutFailures"] for v in states),
        a["over"],
        q["blocked"] / max(1, q["ties"]),
        max(v["angleFailures"] for v in states),
        a["maxLegKN"],
        q["momentKNm"],
        a["steelDC"],
    )


def rephase(r, t):
    """Move only full, horizontal crosstie layers within their core. Preserve
    station order and every restraint previously available within 100 mm.
    Check the entire proposed assembly before retaining any change.
    """
    from collections import defaultdict

    bars = r["steel"]["bars"]
    parents = {b["id"]: b for b in bars if b["kind"] == "LINK"}
    layers = defaultdict(lambda: defaultdict(list))
    for b in bars:
        if b.get("band") == "CORE" and b["kind"] in ("TIE_X", "TIE_Y"):
            layers[b["owner"], b["kind"]][b["points"][0][2]].append(b)
    trial = t["bars"]
    updated = {}
    points = [np.array(b["points"]) for b in bars]
    lo = np.stack([p.min(0) for p in points])
    hi = np.stack([p.max(0) for p in points])
    reach = np.array([b["db"] / 2 + b.get("pad", 0) + 75 for b in bars])[:, None]
    changes = []
    if not trial:
        return changes
    plain = co.detail.Clearance(r)
    x, y, radius, gap = co.detail.Clearance.lines(trial)

    def margin(row, z):
        # Minimum remaining space to a new bar or head, to 0.5 mm.
        a, b, s, _ = row
        dz = np.array([0, 0, z])
        pad = s[:, None] + radius + gap + 41
        mask = (
            (np.minimum(a, b)[:, None] + dz <= np.maximum(x, y) + pad[:, :, None])
            & (np.maximum(a, b)[:, None] + dz >= np.minimum(x, y) - pad[:, :, None])
        ).all(2)
        i, j = np.where(mask)
        if not len(i):
            return 40.0
        u, v = a[i] + dz, b[i] + dz
        l, h = -1.0, 40.0
        for _ in range(7):
            m = (l + h) / 2
            if co.detail.too_close(u, v, x[j], y[j], s[i] + radius[j] + gap[j] + m).any():
                h = m
            else:
                l = m
        return l

    for (name, kind), group in layers.items():
        if not any(b["owner"] == name for b in trial):
            continue
        old = np.array(sorted(group))
        # Keep the ends and the layer ordering. Reject any loss of an
        # existing 100 mm coverage window, even across several levels.
        candidates = []
        for idx, z in enumerate(old[1:-1], 1):
            parts = group[z]
            if any(b["parent"] not in parents or any(p[2] != z for p in b["points"]) for b in parts):
                continue
            if z < min(x[:, 2].min(), y[:, 2].min()) - 150 or z > max(x[:, 2].max(), y[:, 2].max()) + 150:
                continue
            row = co.detail.Clearance.lines(parts)
            current = margin(row, 0.0)
            if current >= 20:
                continue
            for delta in (-6, 6, -4, 4, -2, 2):
                if not old[idx - 1] < z + delta < old[idx + 1]:
                    continue
                if ((abs(old - z) <= 100) & (abs(old - z - delta) > 100)).any():
                    continue
                if any(
                    abs(z + delta - np.mean(np.asarray(parents[b["parent"]]["points"])[:, 2])) > 65
                    for b in parts
                ):
                    continue
                after = margin(row, delta)
                if after > current + 1:
                    candidates.append((current - after, idx, delta, current, after))
        for _, idx, delta, current, after in sorted(candidates):
            z = old[idx]
            parts = group[z]
            ids = {b["id"] for b in parts}
            shift = {b["id"]: dict(b, points=(np.array(b["points"]) + [0, 0, delta]).tolist()) for b in parts}
            p = np.vstack([v["points"] for v in shift.values()])
            idxs = np.flatnonzero(((lo <= p.max(0) + reach) & (hi >= p.min(0) - reach)).all(1))
            local = [updated.get(b["id"], b) for b in (bars[j] for j in idxs) if b["id"] not in ids]
            if co.clash.audit(list(shift.values()) + local, [], []):
                continue
            # Preserve parallel-bar clearance too, including neighbouring
            # bundles. Re-check in the original direction of placement.
            solids = co.detail.Clearance.lines(list(shift.values()))
            if any(
                not plain.clear(np.array([v["points"]]), v["db"] / 2, solids, v["kind"] == "HEAD")[0]
                for v in trial
            ):
                continue
            updated.update(shift)
            changes.append(
                dict(
                    owner=name,
                    axis=kind,
                    ids=sorted(ids),
                    fromMM=float(z),
                    deltaMM=delta,
                    beforeMM=current,
                    afterMM=after,
                )
            )
            break
    return changes


def shifted(bars, changes):
    dz = {key: v["deltaMM"] for v in changes for key in v["ids"]}
    return [
        dict(b, points=(np.array(b["points"]) + [0, 0, dz[b["id"]]]).tolist(), adjustMM=dz[b["id"]])
        if b["id"] in dz
        else b
        for b in bars
    ]


def audit(r, t):
    changes = rephase(r, t)
    trial = t["bars"]
    seats = {frozenset((b["id"][:-1], b["id"])) for b in trial if b["kind"] == "HEAD"}

    def conflicts(moves):
        bars = shifted(r["steel"]["bars"], moves)
        return [
            p
            for p in co.clash.audit(trial + bars, *co.clash.obstacles(r))
            if frozenset((p["a"], p["b"])) not in seats
        ]

    hits = conflicts(changes)
    if hits and changes:
        changes = []
        hits = conflicts([])
    if hits:
        t["conflicts"] = hits
        raise ValueError("La red ajustada introduce interferencias en el conjunto.")
    t["changes"] = changes
    a = t["summary"]["fitStudy"]
    a.update(
        layers=len(changes),
        shifted=sum(len(v["ids"]) for v in changes),
        checked=True,
        maxShiftMM=max((abs(v["deltaMM"]) for v in changes), default=0),
    )
