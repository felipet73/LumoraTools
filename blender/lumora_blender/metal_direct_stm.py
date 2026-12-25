"""Direct transfer trial. World mm, N at input, kN in the free truss.

Plate pressure, shear-key resultants and embedded heads replace the equivalent
joint loads. Do not superpose this field and the conventional joint field.
"""

from math import ceil, pi
import numpy as np
from . import metal_pile_stm as truss, metal_layout_seismic as seismic, metal_base as plate
from . import metal_cap_faces as faces, metal_layout_clash as clash

FANS = {"FOCUS": "Concentrado", "SPREAD": "Distribuido", "WIDE": "Ampliado"}
EPS = 1e-7


def validate(g):
    if "edgeDesign" not in g or g["directFan"] not in tuple(FANS):
        raise ValueError("La transferencia directa requiere una estrategia de borde y abanico válidos.")
    size = len(g["piles"]) + 1 + sum(len(v["anchors"]) + len(v["keys"]) + 8 for v in g["supports"].values())
    if size > 240:
        raise ValueError("La transferencia directa admite hasta 240 nudos.")


def assemble(r, paths, local, reactions, labels, gamma, wrench):
    g = r["layout"]
    h = g["cap"][4]
    H = g["depth"]
    nd = len(labels)
    cases = list(labels)
    nodes, blocks, parts = [], [], []
    piles = np.subtract(g["piles"], g["cap"][:2])
    cursor = nd
    error = 0.0

    def add(kind, name, xy, z, faces=None):
        a = len(nodes)
        for j, (p, height) in enumerate(zip(xy, np.broadcast_to(z, len(xy)))):
            nodes.append(
                dict(
                    kind=kind,
                    owner=name,
                    index=j + 1,
                    xyz=[*map(float, p), float(height)],
                    face=faces[j] if faces else None,
                )
            )
        return list(range(a, len(nodes)))

    for name, ref in r["ref"].items():
        host = g["supports"][name]
        path = paths[name]
        key = np.asarray(host["keys"])
        base = np.add(ref["xy"], host["offset"])
        doc = r["seismic"]["proof"]["supports"][name]["nodes"]
        a = add("Anclaje", name, ref["xy"] + np.asarray(host["anchors"]), -g["breakout"]["penetration"], doc)
        k = add("Llave", name, ref["xy"] + key[:, :2], H - key[:, 4] / 2)
        c = add("Placa", name, ref["xy"] + plate.SIGNS * np.array(host["plate"]) / 2, H)
        b = add(
            "Junta",
            name,
            base + plate.SIGNS * (np.asarray(host["size"]) / 2 - r["assumptions"]["coverMM"]),
            0,
            doc[len(a) :],
        )
        blocks.append((a, k, c, b))
        expected, names = local[name]
        count = len(names)
        force = np.zeros((count, len(a + k + c + b), 3))
        force[:, : len(a)] = path["loads"]
        force[:, len(a) : -8, :2] = -path["edgeForces"]
        force[:, -8:-4, 2] = -path["contact"]
        xyz = np.array([nodes[j]["xyz"] for j in a + k + c + b])
        # Verify the full wrench of this support before including self-weight.
        datum = [*ref["xy"], H + g["thickness"] + r["grout"]]
        delta = seismic.resultant(xyz - datum, force) - expected
        error = max(error, float(np.max(abs(delta[:, :3])) / 1000), float(np.max(abs(delta[:, 3:])) / 1e6))
        if not np.isfinite(delta).all() or error > 1e-5:
            raise ValueError(
                name + " · las cargas de placa, llaves y cabezas no restituyen las seis acciones."
            )
        force[:nd, -4:, 2] = -gamma[:, None] * 24e-6 * H * np.prod(host["size"]) / 4
        # Independent component actions have their own pile reactions.
        stop = cursor + count - nd
        inc = None
        if count > nd:
            inc = wrench(seismic.resultant(xyz - [*g["cap"][:2], -h], force[nd:]), piles, 0)
            cases.extend(name + " · " + label for label in names[nd:])
        parts.append((a[0], b[-1] + 1, force, cursor, stop, inc))
        cursor = stop

    gravity = add("Peso", "Encepado", [g["cap"][:2]], 0)[0]
    bottom = add("Pilote", "Pilotes", g["piles"], -h, [v["node"] for v in r["seismic"]["proof"]["piles"]])
    P = np.zeros((cursor, len(nodes), 3))
    P[:nd, gravity, 2] = -gamma * 24e-6 * np.prod(g["cap"][2:])
    P[:nd, bottom] = reactions
    for start, end, f, u, v, inc in parts:
        P[:nd, start:end] = f[:nd]
        if inc is not None:
            P[u:v, start:end] = f[nd:]
            P[u:v, bottom] = inc
    return nodes, blocks, bottom, gravity, P, cases, error


def topology(r, nodes, blocks, bottom, gravity, mode):
    """Inter-pedestal links run entirely in the cap. A direct upper ray
    must cross z=0 inside its own pedestal, including on eccentric supports."""
    xyz = np.asarray([n["xyz"] for n in nodes])
    links = set()
    joint = [gravity]
    near, fan = {"FOCUS": (3, 1), "SPREAD": (5, 2), "WIDE": (8, 4)}[mode]

    def join(i, j):
        links.add((min(i, j), max(i, j)))

    def closest(i, ids):
        return sorted((j for j in ids if i != j), key=lambda j: np.linalg.norm(xyz[i] - xyz[j]))

    for a, k, c, b in blocks:
        joint.extend(b)
        name = nodes[a[0]]["owner"]
        host = r["layout"]["supports"][name]
        center = np.add(r["ref"][name]["xy"], host["offset"])
        half = np.array(host["size"]) / 2
        for i in a + k + c:
            for j in b:
                join(i, j)
            for layer in (a, k, c):
                for j in closest(i, layer)[:near]:
                    join(i, j)
            count = 0
            for j in closest(i, bottom):
                ray = xyz[j] - xyz[i]
                if xyz[i, 2] > 0:
                    cut = xyz[i, :2] - ray[:2] * xyz[i, 2] / ray[2]
                    if np.any(abs(cut - center) > half):
                        continue
                if abs(ray[2]) < np.tan(np.radians(25)) * np.linalg.norm(ray[:2]):
                    continue
                join(i, j)
                count += 1
                if count == fan:
                    break
    for layer in (joint, bottom):
        for i in layer:
            for j in closest(i, layer)[: max(6, near)]:
                join(i, j)
    for i in joint:
        for j in closest(i, bottom)[: max(3, fan)]:
            join(i, j)
    return xyz, np.array(sorted(links))


def acute_angles(pairs, axial, axis, labels, nodes):
    """Acute strut/tie angle at a common node, in the SAME case."""
    failures = 0
    for i, node in enumerate(nodes):
        links = np.flatnonzero((pairs == i).any(1))
        dirs = axis[links]
        docs = np.abs(dirs @ dirs.T)
        # Multiply binary incidence to avoid a (cases, links, links) cube.
        N = axial[:, links]
        active = (N < -EPS).astype(float).T @ (N > EPS)
        if not active.any():
            continue
        a, b = np.unravel_index(np.where(active, docs, -1).argmax(), docs.shape)
        angle = float(np.degrees(np.arccos(np.clip(docs[a, b], 0, 1))))
        j = int(np.argmax((N[:, a] < -EPS) & (N[:, b] > EPS)))
        node["angle"] = dict(deg=angle, strut=int(links[a]), tie=int(links[b]), case=labels[j])
        failures += int(angle < 25 - 1e-7)
    return failures


def node_review(r, nodes, pairs, axis, forces, P, labels):
    members, _, _ = faces.directions(pairs, np.maximum(-forces, 0), axis, P, labels)
    balance = faces.balance(pairs, forces, axis, P, labels)
    fc = r["assumptions"]["fcMPa"]
    for i, node in enumerate(nodes):
        node["balance"] = balance[i]
        if node["kind"] == "Colector":
            # Conservative compression envelope of all concurrent incident
            # struts, over the inscribed central disk of a spherical zone.
            indices = np.flatnonzero((pairs == i).any(1))
            demands = np.maximum(-forces[:, indices], 0).sum(1)
            idx = int(demands.argmax())
            area = pi * node["radiusMM"] ** 2
            demand = float(demands[idx])
            node["section"] = dict(
                areaMM2=area,
                dc=demand * 1000 / (0.75 * 0.85 * 0.6 * fc * area),
                case=labels[idx],
                demandKN=demand,
            )
            continue
        face = node.pop("face")
        if node["kind"] == "Peso":
            continue
        if face:
            # Reuse only geometric bounds. The new field needs its own evidence.
            geom = face["computed"]
            node["normalSection"] = [
                geom["radiusMM"],
                geom["heightMM"] / 2,
                geom["boreMM"],
                face.get("areaMM2"),
            ]
            trial = {"areaMM2": face.get("areaMM2")}
            faces.effective(
                trial, members[i], P[:, i], labels, fc, geom["radiusMM"], geom["heightMM"] / 2, geom["boreMM"]
            )
            row = trial["stress"]
            node["section"] = dict(
                areaMM2=row["areaMM2"], dc=row["ratio"], case=row["case"], demandKN=row["demandKN"]
            )
        else:
            host = r["layout"]["supports"][node["owner"]]
            if node["kind"] == "Llave":
                _, _, w, d, h = host["keys"][node["index"] - 1]
                area = min(w, d) * h
            else:
                area = (
                    np.prod(host["plate"]) - sum((w + 50) * (d + 50) for _, _, w, d, _ in host["keys"])
                ) / 4
            peaks = [(v[0], v[2]) for v in members[i]]
            load = np.linalg.norm(P[:, i], axis=1) / 1000
            peaks.append((float(load.max()), labels[int(load.argmax())]))
            f, case = max(peaks)
            node["section"] = dict(
                areaMM2=float(area),
                dc=float(f * 1000 / (0.75 * 0.85 * 0.6 * fc * area)) if area > 0 else None,
                case=case,
                demandKN=f,
            )


def inside(r, host, pile, a, b, db):
    """Check both ends of each segment in each convex solid, cut at interfaces.
    Unknown shaft length cannot supply development below the pile head."""
    g = r["layout"]
    h = g["cap"][4]
    cover = max(75, r["assumptions"]["coverMM"]) + db / 2
    for z in (0, -h):
        if (a[2] - z) * (b[2] - z) < 0:
            p = a + (b - a) * ((z - a[2]) / (b[2] - a[2]))
            p[2] = z
            return inside(r, host, pile, a, p, db) and inside(r, host, pile, p, b, db)
    mid = (a[2] + b[2]) / 2
    pts = np.vstack([a, b])
    if mid > 0:
        s = g["supports"][host]
        center = np.add(r["ref"][host]["xy"], s["offset"])
        return bool(
            pts[:, 2].max() <= g["depth"] - cover
            and (abs(pts[:, :2] - center) + cover <= np.array(s["size"]) / 2).all()
        )
    if mid < -h:
        return bool(
            pts[:, 2].min() >= -h - r["pileLength"] + cover
            and np.linalg.norm(pts[:, :2] - g["piles"][pile], axis=1).max() + cover <= r["pileD"] / 2
        )
    return bool((abs(pts[:, :2] - g["cap"][:2]) + cover <= np.array(g["cap"][2:4]) / 2).all())


def detail(r, nodes, xyz, links):
    """Trial straight bars for direct tensile rays only. No steel credit for
    abstract ties. Test the whole bundle, including anchorage extensions."""
    from .metal_layout_steel import development
    from .metal_layout_breakout import head

    fy, fc = r["assumptions"]["fyMPa"], r["assumptions"]["fcMPa"]
    plan = []
    lookup = {}
    for ix, v in enumerate(links):
        if not v["direct"] or v["tensionKN"] <= EPS:
            continue
        i, j = v["i"], v["j"]
        host = nodes[i]["owner"]
        pile = nodes[j]["index"] - 1
        u = xyz[j] - xyz[i]
        u = u / np.linalg.norm(u)
        side = np.cross(u, [1, 0, 0] if abs(u[0]) < 0.8 else [0, 1, 0])
        side /= np.linalg.norm(side)
        up = np.cross(u, side)
        # Select minimum gross area from a bounded bar schedule with two
        # or more bars. A larger bundle remains a redesign request.
        sizes = []
        for db in (16, 20, 25, 28, 32, 36):
            area = pi * db**2 / 4
            count = max(2, ceil(v["tieMM2"] / area))
            if count <= 12:
                sizes.append((area * count, count, db))
        if not sizes:
            v["trial"] = {"blocked": True, "reason": "Fuera de catálogo"}
            continue
        area, n, db = min(sizes)
        gap = max(40, 1.5 * max(27, db))
        radius = max((db + gap) / (2 * np.sin(pi / n)), head(r["layout"]) / 2 + 25 + db / 2)
        # Lower-bound space trial. No Ktr, full top-bar factor at both ends.
        ld = development(db, fy, fc, min(75, (gap + db) / 2), True)
        fit = True
        for k in range(n):
            t = 2 * pi * k / n
            offset = radius * (np.cos(t) * side + np.sin(t) * up)
            a, b = xyz[i] + offset - ld * u, xyz[j] + offset + ld * u
            fit &= inside(r, host, pile, a, b, db)
            tag = f"TD{ix + 1}.{k + 1}"
            plan.append(dict(id=tag, kind="DIRECT", owner=host, db=db, points=[a.tolist(), b.tolist()]))
            lookup[tag] = ix
        v["trial"] = dict(count=n, db=db, developmentMM=ld, areaMM2=area, fit=fit, hits=0, blocked=not fit)
    # Existing bars have already been checked. Reuse the exact finite-chord
    # audit, including mutual clashes between trial bundles and all hardware.
    hit = []
    if plan:
        for row in clash.audit(plan + r["steel"]["bars"], *clash.obstacles(r)):
            ids = {lookup[key] for key in (row["a"], row["b"]) if key in lookup}
            if ids:
                hit.append(row)
                for ix in ids:
                    trial = links[ix]["trial"]
                    trial["hits"] += 1
                    trial["blocked"] = True
    return dict(bars=plan, conflicts=hit)


def strut_end(node, cosine):
    if "normalSection" in node:
        radius, height, bore, doc = node["normalSection"]
        area = float(faces.section(radius, height, bore, cosine))
        return min(area, doc) if doc is not None else area
    return node.get("section", {}).get("areaMM2")


def design(r, paths, local, reactions, labels, gamma, wrench):
    nodes, blocks, bottom, gravity, P, cases, error = assemble(
        r, paths, local, reactions, labels, gamma, wrench
    )
    mode = r["layout"]["directFan"]
    xyz, pairs = topology(r, nodes, blocks, bottom, gravity, mode)
    base = nodes
    nodes, pairs, axial, angles = reduce_field(nodes, xyz, pairs, P, cases, bottom, r)
    pick = seismic.critical(labels, reactions)
    if pick is None:
        pick = int(abs(axial[: len(labels)]).max(1).argmax())
    fy, fc = r["assumptions"]["fyMPa"], r["assumptions"]["fcMPa"]
    links = []
    for j, (a, b) in enumerate(pairs):
        col = axial[:, j]
        t = float(max(0, col.max()))
        c = float(max(0, -col.min()))
        direct = nodes[a]["kind"] in ("Anclaje", "Llave") and int(b) in bottom
        links.append(
            dict(
                i=int(a),
                j=int(b),
                kN=float(col[pick]),
                direct=direct,
                tensionKN=t,
                tensionCase=cases[int(col.argmax())] if t > EPS else None,
                compressionKN=c,
                compressionCase=cases[int(col.argmin())] if c > EPS else None,
                tieMM2=t * 1000 / (0.75 * fy),
                strutMM2=c * 1000 / (0.75 * 0.85 * 0.4 * fc),
                lengthMM=float(np.linalg.norm(xyz[a] - xyz[b])),
            )
        )
        if c > EPS:
            cosine = abs(xyz[a, 2] - xyz[b, 2]) / links[-1]["lengthMM"]
            areas = [strut_end(nodes[ix], cosine) for ix in (a, b)]
            if all(v is not None and v > 0 for v in areas):
                links[-1].update(endMM2=min(areas), strutDC=links[-1]["strutMM2"] / min(areas))
    trial = detail(r, nodes, xyz, links)
    rows = {}
    for a, k, _, _ in blocks:
        name = nodes[a[0]]["owner"]
        active = [
            v
            for v in links
            if v["direct"] and v["i"] in a + k and max(v["tensionKN"], v["compressionKN"]) > EPS
        ]
        covered = {v["i"] for v in active}
        rows[name] = dict(
            anchors=len(covered.intersection(a)),
            keys=len(covered.intersection(k)),
            missing=len(a + k) - len(covered),
            rays=len(active),
            piles=sorted({nodes[v["j"]]["index"] for v in active}),
            tieMM2=max((v["tieMM2"] for v in active), default=0),
            strutMM2=max((v["strutMM2"] for v in active), default=0),
            blocked=sum(v.get("trial", {}).get("blocked", False) for v in active),
        )
    sections = [n["section"]["dc"] for n in nodes if "section" in n]
    trials = [v["trial"] for v in links if "trial" in v]
    struts = [v for v in links if v["compressionKN"] > EPS]
    summary = dict(
        strutFailures=sum(v.get("strutDC", 0) > 1 for v in struts),
        strutPending=sum("strutDC" not in v for v in struts),
        strutPeak=max((v["strutDC"] for v in struts if "strutDC" in v), default=None),
        mode=FANS[mode],
        cases=len(labels),
        increments=len(cases) - len(labels),
        rows=rows,
        nodes=len(nodes),
        members=len(links),
        case=cases[pick],
        residualKN=max(t["balance"]["residualKN"] for t in nodes),
        angleFailures=angles,
        nodeFailures=sum(v is None or v > 1 for v in sections),
        nodePeak=max((v for v in sections if v is not None), default=None),
        tieCount=len(trials),
        blocked=sum(t["blocked"] for t in trials),
        short=sum(not t.get("fit", False) for t in trials),
        pairs=len(trial["conflicts"]),
        missing=sum(v["missing"] for v in rows.values()),
        approved=False,
    )
    result = dict(summary=summary, nodes=nodes, links=links, trial=trial, loadsKN=(P[pick] / 1000).tolist())
    if "collectors" in r["layout"]:
        from . import metal_collectors

        result["collectors"] = metal_collectors.design(
            r, base, blocks, bottom, gravity, P, cases, pick, links
        )
        summary["collectors"] = result["collectors"]["summary"]
        if "pathway" in r["layout"]:
            from . import metal_reinforced_path

            result["pathway"] = metal_reinforced_path.design(
                r, base, blocks, bottom, gravity, P, cases, result["collectors"]
            )
            summary["collectors"]["pathway"] = result["pathway"]["summary"]
    return result


def size_keys(g, reference):
    """Try a larger bearing face on the 5 mm grid without moving its outer
    edge towards the free face. Recompute torsion and contact afterwards."""
    stress = 0.75 * 0.85 * 0.60 * reference["assumptions"]["fcMPa"]
    for name, host in g["supports"].items():
        if g["coordination"][name] == "FIXED":
            continue
        for key, row in zip(host["keys"], reference["supports"][name]["transfer"]["keyResultantsKN"]):
            width = 5 * ceil(row["value"] * 1000 / (5 * stress * key[4]))
            for axis in (0, 1):
                grow = width - key[axis + 2]
                if grow > 0:
                    if abs(key[axis]) > grow / 2 + 1:
                        key[axis] -= float(np.sign(key[axis])) * (grow / 2 + 1)
                    key[axis + 2] = width


def rank(v):
    return (v["missing"], v["nodeFailures"], v["strutFailures"], v["angleFailures"], v["blocked"], v["pairs"])


def reduce_field(nodes, xyz, pairs, P, labels, bottom, r):
    """Prune redundant members by force and angle. Never remove a direct
    source ray, accept a mechanism or mix demands between candidate fields."""
    loads = P / 1000
    axial, axis, errors = truss.resolve(xyz / 1000, pairs, loads)
    peak = abs(axial).max(0)
    length = np.linalg.norm(xyz[pairs[:, 1]] - xyz[pairs[:, 0]], axis=1)
    protect = np.array([nodes[i]["kind"] in ("Anclaje", "Llave") and j in bottom for i, j in pairs])

    def assess(ids, forces, axes, residual):
        chosen = pairs[ids]
        trial = [dict(n) for n in nodes]
        bad = acute_angles(chosen, forces, axes, labels, trial)
        node_review(r, trial, chosen, axes, forces, P, labels)
        ratios = [n["section"]["dc"] for n in trial if "section" in n]
        failed = sum(v is None or v > 1 for v in ratios)
        score = (failed, bad, float(abs(forces).max()))
        return score, (trial, chosen, forces, bad)

    score, best = assess(np.arange(len(pairs)), axial, axis, errors)
    for min_links, penalty in ((0, 0), (2, 0.1), (3, 0), (3, 0.1)):
        ordered = np.lexsort((np.round(length * penalty - peak, 6), ~protect))
        used = [[] for n in nodes]
        ids = []
        for m in ordered:
            i, j = pairs[m]
            if not protect[m] and min(len(used[i]), len(used[j])) >= min_links:
                if (abs(axis[used[i] + used[j]] @ axis[m]) > np.cos(np.radians(25))).any():
                    continue
            ids.append(m)
            used[i].append(m)
            used[j].append(m)
        try:
            solution = truss.resolve(xyz / 1000, pairs[ids], loads)
        except (ValueError, np.linalg.LinAlgError):
            continue
        value, candidate = assess(ids, *solution)
        if value < score:
            score, best = value, candidate
    return best
