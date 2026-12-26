"""Preliminary direct-head reinforcement, mm/N/MPa. No concrete strength credit.

Inside hoops confine the joint and develop the pedestal bars. A second,
independent set intercepts transverse splitting of the spreading head loads.
The vertical breakout tie is carried only by the actual paired hairpins.
"""

from math import ceil, floor, pi, sqrt
import numpy as np
from . import metal_layout_breakout as breakout

MODES = {"LIGHT": "Menor masa", "DENSE": "Menor separación", "RESERVE": "Mayor reserva"}
BASIS = "NEC-SE-HM/AC · ACI 318-14 §§17, 18, 23, 25 · prediseño"
PENDING = [
    "Verificar el cierre real de los cercos, ganchos sísmicos, trabas y soporte lateral de cada longitudinal.",
    "Justificar difusión, fisuración y anclaje a ambos lados de la superficie de falla, incluida la junta.",
    "Verificar por separado las cabezas de pilote, arriostramiento de arranques y calificación cíclica.",
]


def validate(g):
    if "nodeCages" not in g:
        return
    modes = g["nodeCages"]
    if (
        not isinstance(modes, dict)
        or modes.keys() != g["supports"].keys()
        or any(not isinstance(v, str) or v not in MODES for v in modes.values())
        or g.get("breakout", {}).get("mode") != "CAP"
        or not g.get("pairedPins")
    ):
        raise ValueError(
            "El confinamiento requiere una estrategia por apoyo, cabezas en el encepado y horquillas opuestas."
        )


def area(db):
    return pi * db**2 / 4


def choose(candidates, mode, title):
    if not candidates:
        raise ValueError("Sin espacio para " + title + ". Revisa márgenes, recubrimientos y dimensiones.")

    def rank(c):
        peak, pitch, mass = c["ratio"], c["pitch"], c["mass"]
        return (
            max(1, peak),
            *{"LIGHT": (mass, peak), "DENSE": (pitch, mass), "RESERVE": (peak, mass)}[mode],
        )

    return min(candidates, key=rank)


def options(core, diameters, start, end, limit):
    reach = end - start
    for db in diameters:
        bend = (4.5 if db > 25 else 3.5) * db
        if min(core) <= 2 * bend or reach <= 0:
            continue
        gap = db + max(27, db) + 2
        for n in range(max(1, ceil(reach / limit)), floor(reach / gap) + 1):
            yield dict(
                link=db,
                levels=n + 1,
                pitch=reach / n,
                radius=bend,
                mass=float((2 * sum(core) - (8 - 2 * pi) * bend) * (n + 1) * area(db) * 7.85e-6),
            )


def design(r, name, spec, center, cb, n_face, loads, labels):
    g = r["layout"]
    mode = g["nodeCages"][name]
    c, fy, fc = [r["assumptions"][k] for k in ("coverMM", "fyMPa", "fcMPa")]
    cover = max(75, c)
    h = g["cap"][4]
    start = cover + 120
    end = h - start
    room = end - start
    core = np.array(spec["core"])
    side = np.array(g["supports"][name]["size"])
    db = spec["db"]
    if room < 300:
        raise ValueError("Espesor insuficiente para dos mallas y desarrollo en el nudo.")
    # Solve the straight development equation for the minimum Ktr, reserving
    # that steel before the transverse core check. No credit above 2.5 db.
    required_cb = fy * db**2 / (1.1 * sqrt(fc) * room)
    ktr = max(0, required_cb - cb)
    reserve = ktr * n_face / 40
    inner = []
    for t in options(
        core,
        [v for v in (16, 18, 20, 22, 25, 28, 32, 36) if v <= spec["link"]],
        start,
        end,
        min(100, 6 * db, min(side) / 4),
    ):
        outside = core + t["link"]
        # Column-type rectangular core screen. The cap is a D-region.
        ash = fc / fy * max(0.09, 0.3 * (np.prod(side) / np.prod(outside) - 1)) * outside
        supplied = 2 * area(t["link"]) / t["pitch"]
        ratios = (ash + reserve) / supplied
        t.update(
            ratio=float(max(max(ratios), required_cb / (2.5 * db))),
            axes=ratios.tolist(),
            ash=ash.tolist(),
            reserve=reserve,
            provided=supplied,
        )
        inner.append(t)
    if "coordination" in g:
        inner = [
            t
            for t in inner
            if t["link"] == spec["link"] and t["pitch"] >= 2.31 * t["link"] and t["pitch"] < 90
        ] or inner
    selected = choose(inner, mode, "cercos interiores")
    # 2:1 bottle strut idealisation. Each half of the total axial force
    # generates a transverse tie force of T/4 in each direction.
    tension = np.maximum(0, loads[:, :, 2]).sum(1)
    k = int(tension.argmax())
    split = float(tension[k] / 4)
    p = g["breakout"]["penetration"]
    lo = max(start, p / 2)
    hi = min(end, 1.5 * p)
    if not lo < p < hi:
        raise ValueError("No caben capas a ambos lados del plano de cabezas.")
    free = np.array(g["cap"][2:4]) / 2 - abs(center - g["cap"][:2]) - cover
    outer = []
    for bar in (12, 16, 18, 20, 22, 25, 28, 32):
        pad = (bar + selected["link"]) / 2 + max(27, selected["link"], bar) + 2
        span = core + 2 * pad
        if (span / 2 + bar / 2 > free).any():
            continue
        for t in options(span, [bar], lo, hi, 100):
            # Rounded corners must also clear the inner hoop.
            if t["radius"] > selected["radius"] + pad:
                continue
            capacity = 0.75 * fy * 2 * area(bar) * t["levels"]
            t.update(ratio=split / capacity, capacityKN=capacity / 1000, span=span.tolist())
            outer.append(t)
    if "coordination" in g:
        outer = [t for t in outer if t["pitch"] > max(t["link"], 27) + t["link"] * 1.65] or outer
    band = choose(outer, mode, "cercos de hendimiento")
    if "coordination" in g:
        # Share physical layers. Allocate the confinement and anchorage
        # reserve first. Only the remaining cross-section resists splitting.
        pitch = selected["pitch"]
        stations = np.linspace(start, end, selected["levels"])
        used = np.flatnonzero((stations >= lo) & (stations <= hi))
        reserve_per_layer = 2 * area(selected["link"]) - (max(selected["ash"]) + reserve) * pitch
        capacity = 0.75 * fy * len(used) * max(0, reserve_per_layer)
        if not len(used) or stations[used[0]] >= p or stations[used[-1]] <= p:
            raise ValueError("Se requieren capas compartidas a ambos lados del plano de cabezas.")
        band = dict(
            selected,
            shared=True,
            levels=len(used),
            indices=used.tolist(),
            capacityKN=capacity / 1000,
            span=core.tolist(),
            mass=0.0,
            ratio=split / max(1.0, capacity),
        )
    return dict(
        mode=mode,
        inner=selected,
        outer=band,
        start=start,
        end=end,
        ktr=ktr,
        splitStart=lo,
        splitEnd=hi,
        splitKN=split / 1000,
        case=labels[k],
        groupKN=float(tension[k] / 1000),
    )


def audit_pins(r, name, plan, loads, labels):
    """Test the 1.5:1 projected failure surface at actual vertical leg positions.
    Use each leg once, against its own rod. Unqualified routes stay open.
    """
    g = r["layout"]
    p = g["breakout"]["penetration"]
    fy = r["assumptions"]["fyMPa"]
    anchors = np.array(g["supports"][name]["anchors"]) + r["ref"][name]["xy"]
    pairs = [[] for _ in anchors]
    for bar in plan:
        if bar["kind"] == "PIN" and bar["owner"] == name:
            pairs[bar["anchor"] - 1].append(bar)
    result = []
    for i, pair in enumerate(pairs):
        if len(pair) != 2:
            raise ValueError(f"{name} · perno {i + 1} sin dos horquillas.")
        legs = []
        for bar in pair:
            db = bar["db"]
            for end, bend in ((0, 1), (-1, -2)):
                x, y, z = bar["points"][end]
                distance = float(np.linalg.norm(anchors[i] - [x, y]))
                cut = -p + distance / 1.5
                # The union of overlapping cones can intersect this leg
                # deeper than its own cone. Check the worst length each way.
                group_cut = -p + float(np.linalg.norm(anchors - [x, y], axis=1).min()) / 1.5
                # Require full straight development above and below the cut.
                # The upper continuation into the pedestal needs joint review.
                upper = bar["points"][bend][2] - cut
                lower = group_cut - z
                ld = bar["developmentMM"]
                legs.append(
                    dict(
                        distanceMM=distance,
                        cutMM=-cut,
                        groupCutMM=-group_cut,
                        aboveMM=upper,
                        belowMM=lower,
                        requiredMM=ld,
                        ratio=max(2 * distance / p, ld / max(1, upper), ld / max(1, lower)),
                        crosses=bool(z < group_cut <= cut + 1e-9 and cut < 0 and upper > 0),
                        area=area(db),
                    )
                )
        peak = max(v["ratio"] for v in legs)
        valid = sum(v["crosses"] and v["ratio"] <= 1 + 1e-9 for v in legs)
        demand = np.maximum(loads[:, i, 2], 0)
        k = int(demand.argmax())
        capacity = 0.75 * fy * sum(v["area"] for v in legs)
        item = dict(
            anchor=i + 1,
            case=labels[k],
            demandKN=float(demand[k] / 1000),
            capacityKN=capacity / 1000,
            legs=valid,
            geometryDC=peak,
            steelDC=float(demand[k] / capacity),
            minimumAboveMM=min(v["aboveMM"] for v in legs),
            minimumBelowMM=min(v["belowMM"] for v in legs),
            ldMM=max(v["requiredMM"] for v in legs),
            cutMM=min(v["cutMM"] for v in legs),
            groupCutMM=max(v["groupCutMM"] for v in legs),
        )
        result.append(item)
        for bar in pair:
            bar["cut"] = item
    return result


def finish(r, name, plan, spec, loads, labels):
    row = spec["nodeCage"]
    pins = audit_pins(r, name, plan, loads, labels)
    row["pins"] = pins
    row["legs"] = sum(v["legs"] for v in pins)
    row["expected"] = 4 * len(pins)
    row["blocked"] = row["legs"] != row["expected"]
    worst = max(pins, key=lambda q: max(q["steelDC"], q["geometryDC"]))
    row["critical"] = worst["anchor"]
    row["pinDC"] = max(worst["steelDC"], worst["geometryDC"])
    row["peak"] = max(row["pinDC"], row["inner"]["ratio"], row["outer"]["ratio"])
    tests = spec["checks"]
    for k, ratio, case in [
        ("Nudo · reserva de núcleo X/Y", row["inner"]["ratio"], "Geometría"),
        ("Nudo · hendimiento X/Y", row["outer"]["ratio"], row["case"]),
        ("Rotura · acero y desarrollo de horquillas", row["pinDC"], worst["case"]),
    ]:
        tests[k] = dict(ratio=ratio, case=case, basis=BASIS)


def pile_links(r, plan, add, tests):
    """Circular ties around starters on the cap side only, no shaft credit."""
    g = r["layout"]
    h = g["cap"][4]
    cover = max(75, r["assumptions"]["coverMM"])
    fc, fy = r["assumptions"]["fcMPa"], r["assumptions"]["fyMPa"]
    diameter = r["pileD"]
    angles = np.arange(33) * pi / 16
    detail = []
    for i, xy in enumerate(g["piles"]):
        owner = f"Pilote {i + 1}"
        data = r["seismic"]["starters"].get(owner)
        if not data:
            raise ValueError(owner + " · sin armado de arranque.")
        demand = max(
            (r["piles"][i][key] for key in ("compressionKN", "tensionKN")), key=lambda f: f["value"]
        )
        force = demand["value"] * 1000 / 4
        start = cover + 120
        end = min(h - start, data["ld"] - 20)
        height = end - start
        candidates = []
        if height <= 0:
            raise ValueError(owner + " · sin longitud libre entre malla y arranque.")
        for db in (12, 16, 18, 20, 22, 25, 28):
            radius = (data["radius"] + (data["db"] + db) / 2 + 2) / (2 * np.cos(pi / 32) - 1)
            outside = 2 * radius + db
            if (
                outside > diameter
                or (
                    abs(np.subtract(xy, g["cap"][:2])) + outside / 2 + cover > np.array(g["cap"][2:4]) / 2
                ).any()
            ):
                continue
            rho = fc / fy * max(0.12, 0.45 * ((diameter / outside) ** 2 - 1))
            limit = min(100, 6 * data["db"], diameter / 4)
            for n in range(ceil(height / limit), floor(height / (db + max(db, 27) + 6)) + 1):
                pitch = height / n
                reserve = rho * outside * pitch / 4
                ratio = (reserve + force / (0.75 * fy * 2 * (n + 1))) / area(db)
                candidates.append(
                    dict(
                        link=db,
                        levels=n + 1,
                        pitch=float(pitch),
                        radius=float(radius),
                        ratio=float(ratio),
                        mass=float(2 * pi * radius * area(db) * (n + 1) * 7.85e-6),
                        case=demand["case"],
                        owner=owner,
                        splitKN=force / 1000,
                        coreMM2=float(reserve),
                    )
                )
        # Choose the strategy of the closest pedestal, but size against
        # the full reaction of this pile, including all concurrent supports.
        nearest = min(
            sorted(g["supports"]),
            key=lambda key: np.linalg.norm(np.add(r["ref"][key]["xy"], g["supports"][key]["offset"]) - xy),
        )
        mode = g["nodeCages"][nearest]
        if "coordination" in g:
            candidates = [t for t in candidates if t["link"] == 25] or candidates
        band = choose(candidates, mode, owner + " · cercos de cabeza")
        band.update(mode=mode, nearest=nearest)
        for z in np.linspace(start, end, band["levels"]):
            points = np.column_stack(
                (
                    np.array(xy) + band["radius"] * np.column_stack((np.cos(angles), np.sin(angles))),
                    np.full(len(angles), z - h),
                )
            )
            bar = add(plan, "LINK", owner, band["link"], points, band["radius"])
            bar.update(nodeBand="PILE", bandDC=band["ratio"])
        tests[owner + " · confinamiento de arranques"] = dict(
            ratio=band["ratio"], case=band["case"], basis=BASIS
        )
        detail.append(band)
    return detail


def stats(result):
    if "nodeCages" not in result["layout"]:
        return None
    steel = result["steel"]
    rows = {name: s["nodeCage"] for name, s in steel["supports"].items()}
    if not rows or len(rows) != len(result["ref"]):
        return None

    def label(tie):
        return (
            "Compartidos · " if tie.get("shared") else ""
        ) + f"{tie['levels']} Ø{tie['link']} a {tie['pitch']:.1f} mm"

    piles = steel["route"]["nodePiles"]
    # Never report a finite design D/C for zero residual capacity. The
    # numerical penalty is retained for ranking and failed-control counts.
    exhausted = [n for n, q in rows.items() if q["outer"]["capacityKN"] <= 0 and q["splitKN"] > 0]
    refs = sum(c["name"] in breakout.REFERENCE and c["ratio"] > 1 for c in steel["controls"])
    return dict(
        supports={
            name: dict(core=label(q["inner"]), split=label(q["outer"]), peak=q["peak"], mode=q["mode"])
            for name, q in rows.items()
        },
        exhausted=exhausted,
        coreDC=max(q["inner"]["ratio"] for q in rows.values()),
        splitDC=max(q["outer"]["ratio"] for q in rows.values()),
        pinDC=max(q["pinDC"] for q in rows.values()),
        pileDC=max(p["ratio"] for p in piles),
        legs=sum(q["legs"] for q in rows.values()),
        expected=sum(q["expected"] for q in rows.values()),
        reference=refs,
        blocked=any(q["blocked"] or q["peak"] > 1 for q in rows.values())
        or any(p["ratio"] > 1 for p in piles),
    )
