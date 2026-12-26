"""Coordinated pedestal screening. N, mm, kg. No credit for bare-concrete failures."""

from copy import deepcopy
from math import ceil, floor, pi, sqrt
import numpy as np

from . import metal_anchor_transfer as transfer, metal_breakout, metal_pedestal_stm as stm


def arrangements(key, cage, hp, o):
    """Try hoops around the U pairs. Bound the full bend and sleeve envelope.

    Maintain bar and hardware type. Fewer rows can improve development but
    every retained leg still has to resist its share of the concurrent load.
    """
    outside = (cage["span"] - cage["diameter"]) / 2
    pins = np.array([leg for pin in hp["pins"] for leg in pin["legs"]])
    inner = float(np.max(abs(pins))) + hp["diameter"] / 2
    for seed in transfer.links(key, cage["cover"], cage["fy"], outside, o):
        db, bend = seed["diameter"], seed["bend"]
        sleeve = seed["sleeve"]
        od, length = sleeve["od"], sleeve["length"]
        gap = max(25, db, hp["diameter"])
        first = max(seed["spans"][0] / 2, ceil(inner + bend * (1 - 1 / sqrt(2)) + gap + od / 2))
        n = len(seed["spans"])
        height = key["height"] - 2 * seed["first"]
        area = pi * db**2 / 4
        minimum = max(25, db) + (db + od) / 2
        for rows in range(seed["rows"], max(1, seed["rows"] - 4), -1):
            pitch = height / (rows - 1)
            spacing = max(ceil(minimum), floor(min(5 * db, pitch)))
            spans = [2 * (first + i * spacing) for i in range(n)]
            # Reserve space for the supplementary U, its outside hoop and cover gap.
            if spans[-1] / 2 + od / 2 + 40 + 16 + 14 + 25 > outside:
                continue
            cb = min(2.5, min(pitch, spacing if n > 1 else pitch) / (2 * db))
            development = ceil(max(300, 1.3 * cage["fy"] * db / (1.1 * sqrt(o["fc"]) * cb)))
            projection, front, back = metal_breakout.edge_path(key["pocket"] / 2, first, bend)
            if projection < 1 or back < development:
                continue
            extra = rows * n * pi / 4 * (od**2 - db**2) * length * transfer.DENSITY
            perimeter = sum(4 * s - (8 - 2 * pi) * bend for s in spans)
            yield dict(
                seed,
                external=True,
                castingFactor=1.3,
                spans=spans,
                rows=rows,
                pitch=pitch,
                capacity=0.75 * cage["fy"] * 2 * area * rows * n,
                kg=rows * perimeter * area * transfer.DENSITY + extra,
                sleeve=dict(
                    sleeve,
                    kg=extra,
                    count=rows * n,
                    clearance=min(pitch, spacing if n > 1 else pitch) - (db + od) / 2,
                ),
            )


def search(col, F, labels, o, clear, baseline):
    """Enumerate the exterior cage, then solve the complete D-region on a bounded shortlist."""
    from .metal_foundation import trials

    stock = tuple(range(100, int(o["maxBasePlate"]) + 1, 10))
    limit = min(o["pedestalLimit"], clear)
    sides = set(trials(o["pedestal"], limit))
    sides.update(range(50 * ceil(max(o["pedestal"], limit - 500) / 50), int(limit) + 1, 50))
    depths = set(trials(o["depth"], o["depthLimit"]))
    depths.add(max(o["depth"], o["depthLimit"] - 100))
    tested = passing = 0
    shortlist = {}
    for B in sorted(sides):
        for H in sorted(depths):
            vendor = o["vendor"]
            if (
                B < o["pedestal"]
                or H > 3 * B
                or H < vendor["embedMM"] + max(75, o["cover"]) + vendor["diameterMM"]
            ):
                continue
            opts = dict(o, pedestal=B, depth=H)
            cage = transfer.cage_design(F, opts, plate=stock[-1])
            if not cage:
                continue
            for cellular in [True, False] if o["optimizeSTM"] else [False]:
                for item in transfer.candidates(col, F, labels, opts, cage, stock, cellular):
                    tested += 1
                    _, summary, design, row, hp, tension = item
                    if summary["peak"] > 1:
                        continue
                    draft = dict(design, transfer=row, foundation=dict(hairpins=hp))
                    path = metal_breakout.review(draft, hp, F, tension, labels, opts)
                    if path["issues"]:
                        continue
                    audit = transfer.audit.review(col, draft, hp, F, tension, labels, opts)
                    if any(x["ratio"] > 1 for x in audit["rows"] if x["group"] != "Hormigón"):
                        continue
                    passing += 1
                    peak = max(row["peak"], path["peak"])
                    score = (peak, row["kg"]) if o["jointCage"] == "RESERVE" else (row["kg"], peak)
                    # Keep both extremes. The stiffest local option may leave too
                    # little room for the supplementary U-bars into the pile cap.
                    for objective, order in (("mass", (row["kg"], peak)), ("peak", (peak, row["kg"]))):
                        slot = B, H, objective
                        if slot not in shortlist or order < shortlist[slot][0]:
                            shortlist[slot] = order, score, tested, deepcopy(item), opts
    options = []
    actions = list(zip(labels, F))
    unique = {q[2]: q for q in shortlist.values()}
    for _, _, _, item, opts in sorted(unique.values(), key=lambda x: x[1])[:16]:
        b, hp = transfer.assemble([item], tested, passing, baseline, False, col, F, labels, opts)
        t = b["transfer"]
        draft = dict(b, foundation=dict(hairpins=hp))
        s = stm.design(draft, actions, opts, o["regionGoal"], o["footMaxH"])
        if s["issues"] and not s.get("fan"):
            continue
        path = metal_breakout.review(draft, hp, F, t["_tensions"], labels, opts)
        peak = max(t["peak"], path["peak"], s["peak"])
        mass = b["kg"] + s["kg"]
        # Keep a shallower, lighter pedestal from winning by increasing
        # the controlling unreinforced concrete excess.
        raw = max(r["ratio"] for r in t["audit"]["rows"] if r["group"] == "Hormigón")
        cost = (peak, mass) if o["jointCage"] == "RESERVE" else (mass, peak)
        rank = (max(1, peak), max(1, raw), *cost)
        row = dict(
            side=opts["pedestal"],
            depth=opts["depth"],
            key=b["key"]["side"],
            box="box" in b["key"],
            plate=b["thickness"],
            bar=hp["diameter"],
            peak=peak,
            kg=mass,
            concrete=raw,
        )
        options.append((rank, row, b, hp))
    if not options:
        return None
    options.sort(key=lambda x: x[0])
    _, _, b, hp = options[0]
    b["transfer"]["coordination"] = dict(
        goal=o["jointCage"], tested=tested, passing=passing, alternatives=[x[1] for x in options]
    )
    return b, hp


def takeoff(model, fc):
    """Comparable centreline estimate including starts, meshes, piles and actual routed ties.

    Missing details are unknown, never zero. The cap ranking proxy contains
    idealised axial members and must not be summed with the routed bars.
    """
    shared = model.get("shared")
    if not shared or shared.get("selected") is None:
        return
    cap = shared["alternatives"][shared["selected"]]
    plan = cap.get("pileSTM", {}).get("rebar")
    if cap["key"] != "PILE" or not plan or plan["unplaced"] or plan["unsupported"]:
        return
    connections = 0
    volume = 0
    for b in model["bases"]:
        if "transfer" not in b:
            return
        c = b["cage"]
        db = c["diameter"]
        cb = min((c["side"] - c["span"]) / 2, c["span"] / (2 * (c["stations"] - 1)))
        # cage_design excludes the original embedment, the D-region study
        # charges the increment only. Count the original length exactly once.
        ld = ceil(max(300, c["fy"] * db / (1.1 * sqrt(fc) * min(cb / db, 2.5))))
        connections += b["kg"] + ld * c["area"] * transfer.DENSITY
        volume += c["side"] ** 2 * c["depth"] / 1e9
    piles = meshes = 0
    length = shared["length"]
    for g in cap["groups"]:
        shaft = g["shaft"]
        cage = pi / 4 * shaft["db"] ** 2 * shaft["count"] * (length - 0.075 + shaft["ld"] / 1000)
        rings = 1 + ceil((length - 0.16) * 1000 / shaft["step"])
        cage += rings * pi * (shared["pileD"] / 1000 - 0.162) * pi * 12**2 / 4
        piles += g["count"] * cage * 0.00785
        meshes += sum(2 * (g["size"][i] - 0.15) * m["area"] * 0.00785 for i, m in enumerate(g["mesh"]))
    return dict(
        connections=connections,
        piles=piles,
        meshes=meshes,
        ties=plan["kg"],
        kg=connections + piles + meshes + plan["kg"],
        volume=volume + cap["volume"],
    )
