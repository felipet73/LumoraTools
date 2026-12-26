"""Alternative free-body STM with intermediate collector zones in the cap.
mm, MPa, kN. Never superpose this field and the original direct solution.
"""

from math import ceil, pi, sqrt
import numpy as np

from . import metal_direct_stm as direct, metal_deviated_ties as detail, metal_layout_clash as clash

DIAMETERS = (16, 18, 20, 22, 25, 28, 32, 36)
PLANS = {"BOX": "Esquinas", "CROSS": "Ejes", "OCTAGON": "Octágono"}


def validate(g):
    modes = g["collectors"]
    if (
        "directFan" not in g
        or "tieRoute" in g
        or not isinstance(modes, dict)
        or set(modes) != set(g["supports"])
        or any(m not in tuple(PLANS) for m in modes.values())
    ):
        raise ValueError(
            "Elige una distribución de colectores por apoyo, sin superponer los tirantes desviados."
        )
    n = (
        len(g["piles"])
        + 1
        + sum(
            len(s["anchors"]) + len(s["keys"]) + 8 + (8 if modes[name] == "OCTAGON" else 4)
            for name, s in g["supports"].items()
        )
    )
    if n > 240:
        raise ValueError("Reduce el número de colectores para no superar 240 nudos.")


def network(r, base, blocks, bottom, gravity, depth, spread=0.36, offsets=None):
    """Replace head and key rays. Keep pressure and joint bracing.
    Preserve upper plate, pedestal and cap weight nodes, without extra supports.
    """
    g = r["layout"]
    nodes = [dict(n) for n in base]
    _, old = direct.topology(r, nodes, blocks, bottom, gravity, g["directFan"])
    links = {
        (int(i), int(j)) for i, j in old if not (j in bottom and nodes[i]["kind"] in ("Anclaje", "Llave"))
    }

    def join(i, j):
        links.add((min(i, j), max(i, j)))

    center = np.array(g["cap"][:2])
    half = np.array(g["cap"][2:4]) / 2
    cover = max(75, r["assumptions"]["coverMM"])
    h = g["cap"][4]
    if not g["breakout"]["penetration"] + cover < depth < h - cover:
        raise ValueError("No hay altura entre las cabezas de anclaje y los pilotes para el nivel colector.")
    groups = {}
    for a, k, c, b in blocks:
        name = nodes[a[0]]["owner"]
        s = g["supports"][name]
        plan = g["collectors"][name]
        points = np.array([[-1, -1], [0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0]], float)
        if plan != "OCTAGON":
            points = points[int(plan == "CROSS") :: 2]
        else:
            points[::2] *= np.sqrt(0.5)
        origin = np.add(r["ref"][name]["xy"], s["offset"])
        span = np.minimum(np.array(s["size"]) * spread, half - abs(center - origin) - cover - 45)
        if min(span) < 80:
            raise ValueError(name + " · colectores fuera del encepado.")
        ring = []
        for j, p in enumerate(origin + points * span):
            ring.append(len(nodes))
            xyz = np.array([*p, -depth], float)
            if offsets is not None:
                xyz += offsets[name, j + 1]
                if not g["breakout"]["penetration"] + cover < -xyz[2] < h - cover:
                    raise ValueError("Colector fuera de la franja de transferencia.")
            nodes.append(dict(kind="Colector", owner=name, index=j + 1, xyz=xyz.tolist()))
        groups[name] = ring
        for i, v in enumerate(ring):
            join(v, ring[i - 1])
    xyz = np.array([n["xyz"] for n in nodes], float)
    ids = list(range(len(base), len(nodes)))

    def near(i, choices, limit):
        return sorted(choices, key=lambda j: (np.linalg.norm(xyz[j] - xyz[i]), j))[:limit]

    for i in ids:
        dist = np.linalg.norm(xyz - xyz[i], axis=1)
        dist[i] = np.inf
        local_depth = -xyz[i, 2]
        radius = float(
            min(
                dist.min() / 2,
                local_depth - cover,
                h - local_depth - cover,
                min(half - abs(xyz[i, :2] - center)) - cover,
            )
        )
        if radius < 40:
            raise ValueError(nodes[i]["owner"] + " · zona colectora sin espacio.")
        nodes[i]["radiusMM"] = radius
        join(i, near(i, bottom, 1)[0])
    for a, k, c, b in blocks:
        name = nodes[a[0]]["owner"]
        ring = groups[name]
        host = g["supports"][name]
        origin = np.add(r["ref"][name]["xy"], host["offset"])
        for i in a + k + b:
            # For upper nodes the segment must cross the joint inside the host.
            for j in near(i, ring, 2):
                if xyz[i, 2] > 0:
                    cut = xyz[i, :2] + (xyz[j, :2] - xyz[i, :2]) * xyz[i, 2] / (xyz[i, 2] - xyz[j, 2])
                    if (abs(cut - origin) > np.array(host["size"]) / 2).any():
                        continue
                join(i, j)
    for j in bottom:
        for i in near(j, ids, {"FOCUS": 4, "SPREAD": 6, "WIDE": 8}[g["directFan"]]):
            join(i, j)
    return nodes, xyz, np.asarray(sorted(links)), groups


def solve(
    r,
    base,
    blocks,
    bottom,
    gravity,
    P,
    cases,
    pick,
    depth,
    spread=0.36,
    *,
    offsets=None,
    sections=None,
    primary=None,
    drop=None,
):
    nodes, xyz, pairs, groups = network(r, base, blocks, bottom, gravity, depth, spread, offsets)
    if drop:
        pairs = np.asarray([v for v in pairs if tuple(v) not in drop])
    ext = np.pad(P, ((0, 0), (0, len(nodes) - len(base)), (0, 0)))
    ea = None
    if sections is not None:
        ea = np.full(len(pairs), primary, dtype=float)
        for ix, (i, k) in enumerate(pairs):
            if i >= len(base):
                count, db = sections[int(i), int(k)]
                ea[ix] = 200000 * count * pi * db**2 / 4
    axial, axis, _ = direct.truss.resolve(xyz / 1000, pairs, ext / 1000, axial_rigidity=ea)
    direct.node_review(r, nodes, pairs, axis, axial, ext, cases)
    angles = direct.acute_angles(pairs, axial, axis, cases, nodes)
    fy, fc = (r["assumptions"][k] for k in ("fyMPa", "fcMPa"))
    links = []
    for j, (u, v) in enumerate(pairs):
        i, k = int(u), int(v)
        col = axial[:, j]
        t = max(0.0, float(col.max()))
        c = max(0.0, float(-col.min()))
        role = (
            "RING"
            if i >= len(base)
            else "PILE"
            if i in bottom and k >= len(base)
            else "WEIGHT"
            if i == gravity
            else "FEED"
            if k >= len(base)
            else "UPPER"
        )
        row = dict(
            i=i,
            j=k,
            role=role,
            kN=float(col[pick]),
            direct=False,
            lengthMM=float(np.linalg.norm(xyz[i] - xyz[k])),
            tensionKN=t,
            tensionCase=cases[int(col.argmax())] if t > direct.EPS else None,
            compressionKN=c,
            compressionCase=cases[int(col.argmin())] if c > direct.EPS else None,
            tieMM2=t * 1000 / (0.75 * fy),
            strutMM2=c * 1000 / (0.75 * 0.85 * 0.4 * fc),
        )
        if ea is not None:
            row.update(eaN=float(ea[j]), stiffnessKNmm=float(ea[j] / row["lengthMM"] / 1000))
            if role == "RING":
                row["stock"] = sections[i, k]
        if c > direct.EPS:
            areas = [direct.strut_end(nodes[n], abs(axis[j, 2])) for n in (i, k)]
            if all(x is not None and x > 0 for x in areas):
                row.update(endMM2=min(areas), strutDC=row["strutMM2"] / min(areas))
        links.append(row)
    rows = {}
    for host, group in groups.items():
        ring = [v for v in links if v["role"] == "RING" and v["i"] in group and v["tensionKN"] > direct.EPS]
        rows[host] = dict(
            mode=PLANS[r["layout"]["collectors"][host]],
            count=len(group),
            ties=len(ring),
            peak=max(nodes[i]["section"]["dc"] for i in group),
            tieKN=max((v["tensionKN"] for v in ring), default=0.0),
            piles=sorted({nodes[v["i"]]["index"] for v in links if v["role"] == "PILE" and v["j"] in group}),
        )
    secondary = [v for v in links if v["role"] == "RING" and v["tensionKN"] > direct.EPS]
    struts = [v for v in links if v["compressionKN"] > direct.EPS]
    ratios = [v["section"]["dc"] for v in nodes if "section" in v]
    summary = dict(
        rows=rows,
        count=len(nodes) - len(base),
        depthMM=depth,
        spread=spread,
        case=cases[pick],
        residualKN=max(n["balance"]["residualKN"] for n in nodes),
        peak=max(w["peak"] for w in rows.values()),
        ties=len(secondary),
        otherTies=sum(v["role"] != "RING" and v["tensionKN"] > direct.EPS for v in links),
        tieKN=max((v["tensionKN"] for v in secondary), default=0.0),
        legKN=max((v["tensionKN"] for v in links if v["role"] == "PILE"), default=0.0),
        strutFailures=sum(v.get("strutDC", 0) > 1 for v in struts),
        strutPending=sum("strutDC" not in v for v in struts),
        strutPeak=max((v.get("strutDC", 0) for v in struts), default=0.0),
        nodeFailures=sum(t is None or t > 1 for t in ratios),
        angleFailures=angles,
        approved=False,
    )
    return dict(nodes=nodes, links=links, loadsKN=(ext[pick] / 1000).tolist(), summary=summary)


def bundle(r, check, nodes, v, j):
    """Parallel rods across the whole segment, seated behind the two node
    centres. The swept head envelopes must fit inside both nodal zones.
    """
    a, b = nodes[v["i"]], nodes[v["j"]]
    x, y = np.array(a["xyz"]), np.array(b["xyz"])
    u = detail.unit(y - x)
    side = detail.unit(np.array([-u[1], u[0], 0.0]))
    basis = np.stack((side, np.cross(u, side)))
    R = min(a["radiusMM"], b["radiusMM"])
    fc = r["assumptions"]["fcMPa"]
    local = check.local(np.array([x, y]), R + 110)
    schedule = []
    for db in DIAMETERS:
        n = ceil(v["tieMM2"] / (pi * db**2 / 4))
        if 0 < n <= 12:
            schedule.append(n)
    choices = (
        [v["stock"]]
        if "stock" in v
        else [
            (n, min(db for db in DIAMETERS if n * pi * db**2 / 4 >= v["tieMM2"] - 1e-7))
            for n in range(min(schedule, default=13), min(12, max(schedule, default=0) + 2) + 1)
        ]
    )
    goal = r.get("layout", {}).get("tuning", {}).get(a["owner"])
    if goal == "LIGHT":
        choices.sort(key=lambda choice: choice[0] * choice[1] ** 2)
    elif goal == "RESERVE":
        choices.sort(key=lambda choice: choice[0] * pi * choice[1] ** 2 / 4 < 1.12 * v["tieMM2"])
    for n, db in choices:
        if n * pi * db**2 / 4 < v["tieMM2"] - 1e-7:
            return [], dict(reason="Sección insuficiente en la sensibilidad de rigidez.")
        demand = v.get("designKN", v["tensionKN"])
        force = demand / n
        plate = detail.bearing(db, force, fc)
        rad = plate["diameter"] / 2
        # Seat on the far side of the resultant. Keep the cylinder and its
        # clearance capsule in the inscribed zone, including the plate back.
        tail = db
        full = tail + plate["thickness"]
        if full + rad > R:
            continue
        zone = sqrt((R - rad) ** 2 - full**2)
        samples = 900 if "tuning" in r.get("layout", {}) else 384
        param = np.arange(samples + 1)
        theta = param * 2.399963229728653
        xy = zone * np.sqrt(param / samples)[:, None] * np.stack((np.cos(theta), np.sin(theta)), 1)
        delta = xy @ basis
        line = np.stack((x - u * tail + delta, y + u * tail + delta), 1)
        top = np.stack((x - u * full + delta, line[:, 0]), 1)
        end = np.stack((line[:, 1], y + u * full + delta), 1)
        keep = check.clear(line, db / 2, local)
        for p in (top, end):
            keep[keep] = check.clear(p[keep], rad, local, True)
        cand = np.flatnonzero(keep)
        if len(cand) < n:
            continue
        spacing = max(2 * rad + 25, db + max(40, 1.5 * db))
        # Try several starting positions. Prefer low offset of the bundle's
        # centroid to limit the additional moment to be transferred at the ends.
        best = None
        for idx in cand[:16]:
            group = [idx]
            while len(group) < n:
                ok = (np.linalg.norm(xy[cand, None] - xy[group], axis=2) >= spacing).all(1)
                if not ok.any():
                    break
                scores = np.linalg.norm(xy[cand[ok]] + xy[group].sum(0), axis=1)
                group.append(cand[ok][scores.argmin()])
            if len(group) == n:
                ecc = float(np.linalg.norm(xy[group].mean(0)))
                if best is None or ecc < best[0]:
                    best = (ecc, group)
        if not best:
            continue
        ecc, group = best
        parts = []
        for k, m in enumerate(group, 1):
            tag = f"S{j}.{k}"
            info = dict(owner=a["owner"], link=j, forceKN=force, case=v.get("designCase", v["tensionCase"]))
            parts.append(
                dict(
                    **info,
                    id=tag,
                    kind="SECONDARY",
                    db=db,
                    points=line[m].tolist(),
                    lengthMM=float(np.linalg.norm(line[m, 1] - line[m, 0])),
                )
            )
            for suffix, p in (("A", top), ("B", end)):
                parts.append(
                    dict(
                        **info,
                        id=tag + suffix,
                        kind="HEAD",
                        db=plate["diameter"],
                        points=p[m].tolist(),
                        **plate,
                    )
                )
        return parts, dict(
            count=n,
            db=db,
            eccMM=ecc,
            momentKNm=ecc * demand / 1000,
            steelDC=v["tieMM2"] / (n * pi * db**2 / 4),
            **plate,
        )
    return [], dict(reason="Sin paquete completo con las separaciones y asientos ensayados.")


def route(r, t, *, audit=True):
    check = detail.Clearance(r)
    q = t["summary"]
    nodes = t["nodes"]
    for item in q["rows"].values():
        item["fit"] = 0
    target = [
        (i, v)
        for i, v in enumerate(t["links"], 1)
        if v["role"] == "RING" and v.get("designKN", v["tensionKN"]) > direct.EPS
    ]

    def priority(item):
        v = item[1]
        x_first = "tuning" in r["layout"] and abs(nodes[v["i"]]["xyz"][0] - nodes[v["j"]]["xyz"][0]) > abs(
            nodes[v["i"]]["xyz"][1] - nodes[v["j"]]["xyz"][1]
        )
        return (not x_first, -v["tieMM2"])

    for j, v in sorted(target, key=priority):
        parts, report = bundle(r, check, nodes, v, j)
        v["seat"] = report
        if parts:
            check.extra.extend(parts)
            q["rows"][nodes[v["i"]]["owner"]]["fit"] += 1
    # The only permitted contacts are the seats on their own tie.
    trial = check.extra
    hits = audit_detail(r, trial) if audit else []
    fit = sum(v["fit"] for v in q["rows"].values())
    q.update(
        fit=fit,
        blocked=len(target) - fit,
        bars=len(trial) // 3,
        pairs=len(hits),
        momentKNm=max((v["seat"].get("momentKNm", 0.0) for _, v in target), default=0.0),
        bearingPeak=max((b["bearingDC"] for b in trial if b["kind"] == "HEAD"), default=None),
    )
    t.update(bars=trial, conflicts=hits)


def audit_detail(r, trial):
    names = {b["id"] for b in trial}
    seats = {frozenset((b["id"][:-1], b["id"])) for b in trial if b["kind"] == "HEAD"}
    return (
        [
            h
            for h in clash.audit(trial + r["steel"]["bars"], *clash.obstacles(r))
            if (h["a"] in names or h["b"] in names) and frozenset((h["a"], h["b"])) not in seats
        ]
        if trial
        else []
    )


def rank(q):
    return (
        q["pairs"],
        q["missing"],
        q["nodeFailures"],
        q["strutFailures"],
        q["strutPending"],
        q["blocked"] / max(1, q["ties"]),
        q["angleFailures"],
        q["peak"],
        q["legKN"],
    )


def design(r, base, blocks, bottom, gravity, P, cases, pick, reference):
    """Compare complete fields at two levels. No mixing envelopes from different
    trusses, reusing capacities or counting head bars as existing steel.
    """
    g = r["layout"]
    head = g["breakout"]["penetration"]
    options = []
    failures = []
    tuned = "tuning" in g
    if tuned:
        from . import metal_collector_fit as fit

    def describe(t):
        """Refresh active feeds from the actual forces of this topology."""
        q = t["summary"]
        modes = set(g["collectors"].values())
        q.update(
            mode=PLANS[next(iter(modes))] if len(modes) == 1 else "Mixto",
            nodes=len(t["nodes"]),
            members=len(t["links"]),
            cases=len(cases),
        )
        for a, k, _, _ in blocks:
            row = q["rows"][base[a[0]]["owner"]]
            feed = [
                v
                for v in t["links"]
                if v["role"] == "FEED"
                and v["i"] in a + k
                and max(v["tensionKN"], v["compressionKN"]) > direct.EPS
            ]
            old = [v for v in reference if v["direct"] and v["i"] in a + k]
            row.update(
                missing=len(set(a + k) - {v["i"] for v in feed}),
                feedKN=max((v["tensionKN"] for v in feed), default=0.0),
                directKN=max((v["tensionKN"] for v in old), default=0.0),
            )
        q["missing"] = sum(v["missing"] for v in q["rows"].values())

    for ratio, step in [(0.55, 0), (0.55, 5), (0.60, 10)] if tuned else [(0.55, 0), (0.63, 0)]:
        depth = round((head + ratio * (g["cap"][4] - head)) / 5) * 5
        try:
            args = (r, base, blocks, bottom, gravity, P, cases, pick)
            t = solve(*args, depth)
            if tuned:
                offsets = fit.position(r, t, step)
                t = fit.size(args, depth, offsets)
                t["summary"]["fitStudy"]["step"] = step
        except (ValueError, np.linalg.LinAlgError) as exc:
            failures.append(str(exc))
            continue
        describe(t)
        if not tuned:
            route(r, t)
        options.append(t)
    if not options:
        raise ValueError("Colectores sin solución estable. " + failures[0])
    if tuned:
        for best in sorted(options, key=lambda v: fit.rank(v["summary"])):
            try:
                fit.audit(r, best)
                break
            except ValueError as exc:
                failures.append(str(exc))
                best["summary"]["pairs"] = len(best.get("conflicts", [])) or 1
        else:
            raise ValueError("Sin propuesta de ajuste libre de interferencias.")
    else:
        best = min(options, key=lambda v: rank(v["summary"]))
    if tuned and "pathway" in g:
        from . import metal_collector_angles

        optimized = metal_collector_angles.refine(args, best)
        if optimized is not best:
            describe(optimized)
            q = optimized["summary"]
            if q["missing"] <= best["summary"]["missing"]:
                best = optimized
            else:
                best["summary"]["angular"].update(
                    after=best["summary"]["angleFailures"], removed=0, used=None
                )
                best["summary"]["angular"]["rejected"].append("Pérdida de una vía de alimentación")
        joint = metal_collector_angles.junction(args, best)
        if joint is not best:
            describe(joint)
            if all(
                v["missing"] <= best["summary"]["rows"][name]["missing"]
                for name, v in joint["summary"]["rows"].items()
            ):
                best = joint
            else:
                best["summary"]["junction"]["rejected"].append("Pérdida de una vía de transferencia")
    best["summary"]["levels"] = [
        {
            k: t["summary"][k]
            for k in ("depthMM", "fit", "pairs", "nodeFailures", "strutFailures", "peak", "angleFailures")
        }
        for t in options
    ]
    if tuned:
        for level, opt in zip(best["summary"]["levels"], options):
            detail = opt["summary"]["fitStudy"]
            level.update(
                {key: detail[key] for key in ("minDepthMM", "maxDepthMM", "moved", "step", "steelDC")}
            )
            level.update(checked=detail.get("checked", False), ties=opt["summary"]["ties"])
        modes = set(g["tuning"].values())
        best["summary"]["fitStudy"]["goal"] = fit.OPTIONS[next(iter(modes))] if len(modes) == 1 else "Mixto"
    best["summary"]["rejected"] = failures
    return best
