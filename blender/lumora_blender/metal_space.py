"""Orthogonal I-section frames, global XYZ, N/mm, right-handed local axes."""

from itertools import product
from math import hypot

import numpy as np

from . import (
    frame_solver as solver,
    metal_member as member,
    metal_warp,
    metal_web,
    metal_brace,
    metal_moment,
    metal_peac,
    metal_gusset,
    metal_foundation,
    metal_collective,
    metal_pedestal_stm,
    metal_breakout,
    metal_anchor_audit,
    metal_cyclic,
    metal_jacket,
)
from .metal_frame import DEFAULTS, validate
from .structural_loads import checked, seismic

BASIS = "NEC-SE-CG/DS/AC 2015 · AISC 360-10 / 358-10 · Prediseño 3D"
OPTIONS = dict(
    DEFAULTS,
    **metal_foundation.DEFAULTS,
    **metal_collective.DEFAULTS,
    rx=3.0,
    ry=3.0,
    windY=6.0,
    quakeY=12.0,
    fc=28.0,
    pedestal=1200.0,
    depth=600.0,
    anchorMode="FOUR",
    maxAnchors=12,
    cover=50.0,
    grout=25.0,
    cageFy=420.0,
    storage=False,
    simpleWeb=False,
    beamWarp="FREE",
    columnWarp="FREE",
    twistLimit=1.0,
    arm=0.0,
    braceAxes="NONE",
    gussetMax=100,
    gussetK=2.0,
    braceK=1.0,
    braceMax=457.0,
    braceDrift=2.0,
    momentWeb=False,
    jointK=40.0,
)


def topology(bars):
    if not 1 <= len(bars) <= 48 or len({r["name"] for r in bars}) != len(bars):
        raise ValueError("Selecciona entre 1 y 48 perfiles I diferentes")
    nodes = sorted({tuple(r[k]) for r in bars for k in ("a", "b")})
    edges = []
    for r in bars:
        a, b = tuple(r["a"]), tuple(r["b"])
        axes = [i for i in range(3) if a[i] != b[i]]
        if len(axes) != 1 or a >= b or (a, b) in edges:
            raise ValueError(r["name"] + " · Eje duplicado, oblicuo o nulo")
        i = axes[0]
        checked(b[i] - a[i], "longitud en mm", 250, 50000)
        if (
            r["kind"] != ("COLUMN" if i == 2 else "BEAM")
            or r["web"] not in (0, 1)
            or (i != 2 and r["web"] != i)
        ):
            raise ValueError(r["name"] + " · Revisa clase y orientación del alma")
        for u, v in edges:
            if all(max(a[j], u[j]) <= min(b[j], v[j]) for j in range(3)) and not {a, b}.intersection(
                (u, v)
            ):
                raise ValueError("Divide los perfiles en cada cruce")
        if any(n not in (a, b) and all(a[j] <= n[j] <= b[j] for j in range(3)) for n in nodes):
            raise ValueError("Divide los perfiles en cada nudo")
        edges.append((a, b))
    base = min(n[2] for n in nodes)
    fixed = [i for i, n in enumerate(nodes) if n[2] == base]
    if not any(r["kind"] == "COLUMN" for r in bars) or any(a[2] == b[2] == base for a, b in edges):
        raise ValueError("Usa columnas empotradas en una base común sin vigas al pie")
    touched = {nodes[0]}
    for _ in nodes:
        for a, b in edges:
            if a in touched or b in touched:
                touched.update((a, b))
    if len(touched) != len(nodes):
        raise ValueError("Hay elementos desconectados")
    return nodes, fixed


def assemble(bars, nodes, o):
    size = 6 * len(nodes)
    K = np.zeros((size, size))
    F = np.zeros((size, len(solver.CASES)))
    weights = np.zeros((len(nodes), 2))
    entries = []
    supports = metal_web.supports(bars)
    checked(o["twistLimit"], "giro en grados", 0.01, 15)
    checked(o["jointK"], "rigidez de giro", 1, 500)
    checked(o["arm"], "brazo en mm", -1000, 1000)
    base_z = min(n[2] for n in nodes)
    for r in bars:
        i, j = (nodes.index(tuple(r[k])) for k in ("a", "b"))
        col = r["kind"] == "COLUMN"
        axis = 2 if col else r["web"]
        L = nodes[j][axis] - nodes[i][axis]
        local = solver.AXES[axis]
        if col and r["web"] == 1:
            local = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]])
        T = np.kron(np.eye(4), local)
        p = member.properties(r["section"])
        moment = metal_moment.ends(r, supports, o)
        releases = (False, False) if any(moment) else metal_web.hinges(r, supports, o)
        mode = r.get("warp") or o["columnWarp" if col else "beamWarp"]
        if mode not in metal_warp.MODES:
            raise ValueError("Condición de alabeo desconocida")
        if any(releases):
            # An articulated web end cannot impose warping fixity.
            mode = metal_web.free_warp(mode, releases)
        warp = metal_warp.stiffness(p, L, mode)
        k = solver.local_stiffness(L, member.E, member.E * p["A"], warp["k"] * L, p["Ix"], p["Iy"])
        ids = np.r_[i * 6 : i * 6 + 6, j * 6 : j * 6 + 6]
        q = np.zeros(F.shape[1])
        if not col:
            q[:5] = [o[key] for key in ("dead", "live", "roof", "hail", "rain")]
        distributed = -q * (0 if any(releases) else o["arm"])
        q[0] += p["kgm"] * 9.80665 / 1000
        weights[[i, j]] += q[:2] * L / 2000
        f = np.zeros((12, len(q)))
        if col:
            f[[0, 6]] = -L * q / 2
        else:
            f[[2, 8]] = -L * q / 2
            f[4] = L * L * q / 12
            f[10] = -f[4]
        jacket = None
        if (
            col
            and nodes[i][2] == base_z
            and o.get("jacket")
            and o.get("foundation")
            and o.get("resizeAnchors")
        ):
            jacket = metal_jacket.geometry(r["section"], L, o)
            k, f[:, 0] = metal_jacket.condense(p, L, warp["k"] * L, jacket)
            fraction = jacket["height"] / (2 * L)
            weights[[i, j], 0] += jacket["kg"] * 0.00980665 * np.array([1 - fraction, fraction])
            q[0] += jacket["kg"] * 9.80665 / L
        if np.any(distributed):
            f[3] = metal_warp.load_arm(warp, L) * distributed
            f[9] = L * distributed - f[3]
        if any(moment):
            k, f, recover = metal_moment.springs(k, f, moment, o["jointK"])
        else:
            k, f, recover = metal_web.condense(k, f, releases)
        K[np.ix_(ids, ids)] += T.T @ k @ T
        F[ids] += T.T @ f
        chord = T[1:3] - T[7:9]
        entries.append(
            dict(
                i=i,
                j=j,
                bar=r,
                moment=moment,
                releases=releases,
                recover=recover,
                warp=warp,
                ultimate=0.0,
                col=col,
                jacket=jacket,
                L=L,
                T=T,
                k=k,
                ids=ids,
                f=f,
                q=q,
                geo=chord.T @ chord / L,
            )
        )
    return K, F, entries, weights


def lateral(nodes, weights, F, o):
    base = min(n[2] for n in nodes)
    levels = sorted({n[2] for n in nodes if n[2] > base})
    ids = [[i for i, n in enumerate(nodes) if n[2] == z] for z in levels]
    floors = []
    for z, indices in zip(levels, ids):
        dead, live = weights[indices].sum(axis=0)
        floors.append(
            dict(
                height=(z - base) / 1000,
                dead=float(dead),
                live=float(live),
                storage=o["storage"],
                kx=0.0,
                ky=0.0,
            )
        )
    site = o.get("site")
    if site:
        if site["irregular"]:
            raise ValueError("Se requiere estructura regular o fuerzas EX/EY manuales")
        for letter in "XY":
            expected = "BRACED" if letter in o["braceAxes"] else "STEEL"
            if site["system" + letter.lower()] != expected:
                title = "arriostrado" if expected == "BRACED" else "sin arriostrar"
                raise ValueError(f"Elige acero {title} en {letter} o ingresa EX/EY")
    eq = seismic(floors, site) if site else None
    eccentric = np.zeros((len(F), 2))
    for level, indices in enumerate(ids):
        masses = weights[indices] @ np.array([1, 0.25 if o["storage"] else 0])
        share = masses / masses.sum()
        h = (levels[level] - base) / sum(z - base for z in levels)
        for axis, letter in enumerate("xy"):
            rows = 6 * np.array(indices) + axis
            force = (
                eq["directions"][letter]["rows"][level]["force"] if eq else h * o[("quake", "quakeY")[axis]]
            )
            F[rows, 5 + axis] = 1000 * force * share
            F[rows, 7 + axis] = 1000 * h * o[("wind", "windY")[axis]] * share
            # Self-equilibrated horizontal forces for 5% transverse eccentricity.
            transverse = np.array([nodes[i][1 - axis] for i in indices])
            offset = transverse - transverse @ share
            if np.ptp(transverse) > 0:
                eccentric[rows, axis] = (
                    0.05 * np.ptp(transverse) * force * 1000 * share * offset / (share @ offset**2)
                )
    return eq, eccentric


def cases(F, eccentric, reverse=False):
    active = [name for name, row in zip(solver.CASES, F.T) if np.any(row)]
    base = solver.combinations(active)
    for label, row in base.items():
        if label in ("D", "0.9D", "WX", "WY"):
            continue
        direction = row[5:7]
        if not np.any(direction):
            yield label, row, F @ row
            continue
        other = 1 - int(np.argmax(abs(direction)))
        extra = [0.0]
        if label not in ("EX", "EY") and np.any(F[:, 5 + other]):
            extra.extend([0.3, -0.3])
        for second in extra:
            w = row.copy()
            w[5 + other] = second
            suffix = "" if not second else (" +0.3" if second > 0 else " −0.3") + "XY"[other]
            signs = [(-1, 1) if w[5 + k] and np.any(eccentric[:, k]) else (0,) for k in range(2)]
            for pair in product(*signs):
                tag = "".join(f" e{'xy'[k]}{'+' if a > 0 else '-'}" for k, a in enumerate(pair) if a)
                load = F @ w + eccentric @ (w[5:7] * pair)
                yield label + suffix + tag, w, load
                # Compression-only geometric stiffness is not sign-symmetric.
                if reverse and label in ("EX", "EY"):
                    yield label + "−" + tag, -w, -load


def solve(bars, o):
    validate(o)
    for key in ("windY", "quakeY"):
        checked(o[key], key, 0, 10000)
    nodes, fixed = topology(bars)
    bays = metal_brace.layout(bars, nodes, o)
    return metal_brace.size(bays, nodes, o, lambda diagonals: solve_once(bars, o, nodes, fixed, diagonals))


def solve_once(bars, o, nodes, fixed, diagonals, capacity=None):
    K, F, entries, masses = assemble(bars, nodes, o)
    struts = metal_brace.assemble(diagonals, nodes, K, F, masses)
    eq, eccentric = lateral(nodes, masses, F, o) if capacity is None else (None, None)
    if eq:
        floors = {n[2] for n in nodes}
        for e in entries:
            if e["col"] and any(nodes[e["i"]][2] < z < nodes[e["j"]][2] for z in floors):
                raise ValueError("Para sismo automático divide las columnas en cada nivel")
    pinned = np.array([6 * i + k for i in fixed for k in range(6)])
    free = np.delete(np.arange(len(K)), pinned)
    subset = np.ix_(free, free)
    results = []
    for e in entries:
        e.update(actions=[], service=0.0, drift=0.0, driftCase="", compression=0.0)
    failed = []
    patterns = (
        cases(F, eccentric, bool(diagonals)) if capacity is None else metal_peac.patterns(capacity, F)
    )
    for label, coef, load in patterns:
        try:
            u, reactions, iteration = equilibrium(
                K, free, subset, entries, struts, fixed, label, coef, load
            )
        except ValueError as exc:
            if capacity is None:
                raise
            failed.append(str(exc))
            continue
        drift = label.startswith(("EX", "EY"))
        strength = not drift and label != "Servicio D+L"
        results.append(
            dict(
                case=label,
                design=strength,
                deadFactor=float(coef[0]),
                load=load.reshape(-1, 6)[:, :3].sum(0).tolist(),
                reactions=reactions.tolist(),
                motion=u.reshape(-1, 6).tolist(),
                iterations=iteration + 1,
            )
        )
        for e in entries:
            L, s, v = e["L"], e["s"], e["u"]
            if e["recover"] is not None:
                dofs, rot, loads = e["recover"]
                v[dofs] = loads @ coef - rot @ v
            q = e["q"] @ coef
            if drift:
                if e["col"]:
                    axis = label[1].lower()
                    R = o["site"]["r" + axis] if eq else o["r" + axis]
                    # Upper bound for a 50% RBS flange reduction, NEC-SE-AC §4.
                    ratio = 0.75 * R * 1.08 * hypot(v[7] - v[1], v[8] - v[2]) / L
                    if ratio > e["drift"]:
                        e.update(drift=ratio, driftCase=label)
                continue
            rotation = metal_warp.twist(
                e["warp"], L, member.properties(e["bar"]["section"]), float(s[3]), float(-s[9])
            )
            if not strength:
                e["twist"] = rotation
                if not e["col"]:
                    t = np.linspace(0, 1, 65)
                    rel = (3 * t * t - 2 * t**3 - t) * (v[8] - v[2]) + L * t * (1 - t) * (
                        t * v[10] - (1 - t) * v[4]
                    )
                    rel -= (
                        q
                        * L**4
                        * t**2
                        * (1 - t) ** 2
                        / (24 * member.E * member.properties(e["bar"]["section"])["Ix"])
                    )
                    e["service"] = float(max(abs(rel)))
                continue
            e["ultimate"] = max(e["ultimate"], rotation)
            stations = {0.0, 1.0}
            if e["jacket"]:
                stations.add(e["jacket"]["height"] / L)
            if not e["col"] and q and 0 < s[2] / q < L:
                stations.add(float(s[2] / q / L))
            for t in sorted(stations):
                x = L * t
                n = s[0] - q * x if e["col"] else s[0]
                if e["jacket"]:
                    # q contains the mean weight for end equilibrium. The plates
                    # actually end at H, so integrate their load only over [0,H].
                    jacket = e["jacket"]
                    n -= coef[0] * jacket["kg"] * 9.80665 * (min(1, x / jacket["height"]) - t)
                qz = 0 if e["col"] else q
                e["compression"] = max(e["compression"], float(n))
                e["actions"].append(
                    (
                        label,
                        t,
                        float(n),
                        float(s[4] + s[2] * x - qz * x * x / 2),
                        float(-s[5] + s[1] * x),
                        float(s[2] - qz * x),
                        float(s[1]),
                        float((1 - t) * s[3] - t * s[9]),
                    )
                )
    service = []
    if o.get("foundation") and capacity is None:
        for name, coef, load, fs in metal_foundation.service_patterns(F, eccentric, o["liveMax"]):
            _, reactions, _ = equilibrium(K, free, subset, entries, struts, fixed, name, coef, load)
            service.append(dict(case=name, reactions=reactions.tolist(), fs=fs))
    return dict(nodes=nodes, fixed=fixed, cases=results, eq=eq, failed=failed, service=service), entries


def equilibrium(K, free, subset, entries, struts, fixed, label, coef, load):
    u = np.zeros(len(K))
    tangent = K
    for iteration in range(24):
        old = u.copy()
        A = tangent[subset]
        try:
            np.linalg.cholesky(A)
            u[free] = np.linalg.solve(A, load[free])
        except np.linalg.LinAlgError as exc:
            raise ValueError("Inestabilidad 3D en " + label) from exc
        if not np.isfinite(u).all():
            raise ValueError("Desplazamientos no finitos")
        update = K.copy()
        for e in entries:
            ids = e["ids"]
            e["u"] = e["T"] @ u[ids]
            s = e["k"] @ e["u"] - e["f"] @ coef
            e["s"] = s
            update[np.ix_(ids, ids)] -= max(0, (s[0] - s[6]) / 2) * e["geo"]
        for ids, force, geo in struts:
            update[np.ix_(ids, ids)] -= max(0, -float(force @ u[ids])) * geo
        if iteration and np.max(abs(u - old)) < 1e-8 * (1 + np.max(abs(u))):
            break
        tangent = update
    else:
        raise ValueError("No converge P-Delta 3D en " + label)
    reactions = (tangent @ u - load).reshape(-1, 6)[fixed]
    if np.linalg.norm(reactions[:, :3].sum(0) + load.reshape(-1, 6)[:, :3].sum(0)) > 1e-5 * (
        1 + np.linalg.norm(load)
    ):
        raise ValueError("Reacciones sin equilibrio en " + label)
    return u, reactions, iteration


def check_member(e, o):
    r, L = e["bar"], e["L"]
    d, b, w, t = r["section"]
    fy = member.GRADES[o["grade"]][0]
    cap = member.capacities(r["section"], L, o, max(abs(a[5]) for a in e["actions"]))
    weak = 0.9 * fy * min((2 * t * b**2 + (d - 2 * t) * w**2) / 4, 1.6 * 2 * cap["Iy"] / b)
    weak_v = 0.9 * 0.6 * fy * 2 * b * t
    checks = {**cap["constraints"], **member.seismic_limits(r["section"], cap["A"], fy, e["compression"])}
    if e["col"]:
        checks["Deriva XY"] = e["drift"] / 0.02
    else:
        checks["Flecha"] = e["service"] * o["deflection"] / L
    cases = {"Deriva XY": e["driftCase"]} if e["col"] else {"Flecha": "Servicio D+L"}
    h1 = -1.0
    for label, x, n, m, y, v, h, tor in e["actions"]:
        axial = abs(n) / (cap["phiPc"] if n >= 0 else cap["phiPt"])
        flex = abs(m) / cap["phiM"] + abs(y) / weak
        usage = member.utilization(cap, n, m, v)
        del usage["H1 · interacción"]
        usage.update(
            {
                "H1 · biaxial": axial + 8 * flex / 9 if axial >= 0.2 else axial / 2 + flex,
                "F6 · eje débil": abs(y) / weak,
                "Corte transversal": abs(h) / weak_v,
            }
        )
        if usage["H1 · biaxial"] > h1:
            h1 = usage["H1 · biaxial"]
            concurrent = [n, m, y, v, h, tor]
            governing = dict(
                name=r["name"],
                a=r["a"],
                b=r["b"],
                caseName=label,
                station=x,
                values=[n / 1000, h / 1000, v / 1000, tor / 1e6, m / 1e6, y / 1e6],
            )
        for key, value in usage.items():
            if key not in checks or value > checks[key]:
                checks[key] = value
                cases[key] = f"{label} · {x:.2f} L"
    warping = metal_warp.verify(e, cap, o)
    checks.update(warping["checks"])
    cases.update(warping["cases"])
    critical = max(checks, key=checks.get) if max(checks.values()) > 1 else max(cases, key=checks.get)
    return dict(
        **r,
        i=e["i"],
        j=e["j"],
        length=L,
        compression=e["compression"],
        cap=cap,
        warping=warping,
        torsion=max(abs(a[-1]) for a in e["actions"]),
        weak=weak,
        jacket=e.get("jacket"),
        kg=cap["kgm"] * L / 1000 + (e.get("jacket") or {}).get("kg", 0),
        checks=checks,
        critical=critical,
        case=cases.get(critical, "Geometría"),
        interaction=h1,
        h1case=cases["H1 · biaxial"],
        actions=concurrent,
        governing=governing,
        peak=checks[critical],
        drift=e["drift"],
        service=e["service"],
    )


def frame_actions(bars, o):
    """Shared force cases for the automatic design and explicit geometry studies."""
    model, entries = solve(bars, o)
    if model["braces"]:
        mechanisms, actions = solve_once(bars, o, model["nodes"], model["fixed"], [], model)
        model["cases"].extend(mechanisms["cases"])
        model["failed"] = mechanisms["failed"]
        for e, a in zip(entries, actions):
            e["actions"].extend(a["actions"])
            e["compression"] = max(e["compression"], a["compression"])
    return model, entries


def calculate(bars, o):
    from . import metal_base, metal_rbs

    for key in ("rx", "ry"):
        checked(o[key], key, 1, 8)
    if o.get("foundation"):
        metal_foundation.validate(o)
        if o.get("sharedMode", "OFF") != "OFF":
            metal_collective.validate(o)
    model, entries = frame_actions(bars, o)
    members = [check_member(e, o) for e in entries]
    joints, panels = metal_rbs.design(members, entries, o)
    metal_web.design(members, entries, joints, panels, o)
    for g in joints:
        if "error" in g or "c" not in g:
            continue
        # Additional reduced-width envelope. Keep gross stiffness for global equilibrium.
        idx = next(i for i, m in enumerate(members) if m["name"] == g["name"])
        m = members[idx]
        d, b, w, t = m["section"]
        reduced = (d, b - 2 * g["c"], w, t)
        cap = member.capacities(reduced, m["length"], o)
        limit = metal_warp.verify(entries[idx], cap, o, g)
        m["reducedWarp"] = limit
        m["checks"].update({"CVSR · " + k: v for k, v in limit["checks"].items()})
        if limit["peak"] > m["peak"]:
            m.update(peak=limit["peak"], critical="CVSR · " + limit["critical"], case=limit["case"])
    # Flag directions where releasing secondary beams removed every moment beam at a level.
    # Cantilevers can still carry shear numerically, which alone cannot justify the chosen R.
    reviews = metal_brace.reviews(model, o)

    reviews.extend(metal_moment.design(members, entries, joints, panels, o))
    for axis, letter in enumerate("XY"):
        if not (model["eq"] or o[("quake", "quakeY")[axis]] or o[("wind", "windY")[axis]]):
            continue
        line = [e for e in entries if not e["col"] and e["bar"]["web"] == axis]
        released = {e["bar"]["a"][2] for e in line if any(e["releases"])}
        rigid = {e["bar"]["a"][2] for e in line if not any(e["releases"])}
        braced = {d["level"] for d in model["braces"] if d["axis"] == letter and d["peak"] <= 1}
        for level in sorted(released - rigid - braced):
            reviews.append(
                f"Eje {letter} · Z {level / 1000:g} m sin vigas rígidas tras articular. Justificar sistema lateral y R."
            )
    capacity = None
    if model["braces"]:
        capacity = dict(
            bays=metal_gusset.design(model, members, o),
            cases=sum(c["case"].startswith("CP") for c in model["cases"]),
            failed=model["failed"],
            columns=[],
            supports=[],
        )
        for bay in capacity["bays"]:
            if bay["failed"]:
                reviews.append(
                    f"{bay['name']} · {bay['failed']} detalles fuera de rango en cartelas, tapas o cruce"
                )
        if model["failed"]:
            reviews.append(
                f"PEAC incompleto · {len(model['failed'])} casos sin resolver. " + model["failed"][0]
            )
        for m, e in zip(members, entries):
            if e["col"]:
                result = metal_peac.column(m, e, o)
                if result:
                    capacity["columns"].append(result)
                    key = "PEAC · " + result["critical"]
                    m["checks"][key] = result["peak"]
                    if result["peak"] > m["peak"]:
                        m.update(critical=key, peak=result["peak"], case=result["governingCase"])
    bases = []
    for idx, node in enumerate(model["fixed"]):
        col = next(m for m in members if m["i"] == node and m["kind"] == "COLUMN")
        actions = [(case["case"], case["reactions"][idx]) for case in model["cases"] if case["design"]]
        if capacity:
            e = next(e for e in entries if e["col"] and e["i"] == node)
            envelope, info = metal_peac.support(col, e, model["braces"], model["nodes"], o)
            capacity["supports"].append(info)
            actions.extend(envelope)
        if any(
            other != node
            and all(abs(model["nodes"][node][k] - model["nodes"][other][k]) < o["pedestal"] for k in (0, 1))
            for other in model["fixed"]
        ):
            bases.append(
                dict(
                    name=col["name"],
                    node=node,
                    error="Pedestales solapados · revisar cimentación conjunta",
                )
            )
            continue
        if o.get("foundation"):
            pos = model["nodes"][node]
            clear = min(
                (
                    max(abs(pos[k] - model["nodes"][i][k]) for k in (0, 1)) - 100
                    for i in model["fixed"]
                    if i != node
                ),
                default=o["footLimit"],
            )
            service = [(s["case"], s["reactions"][idx], s["fs"]) for s in model["service"]]
            factors = [c["deadFactor"] for c in model["cases"] if c["design"]]
            options = o
            record = o.get("cycleRecords", {}).get(col["name"])
            if record and record.get("redesign"):
                from .metal_redesign import design_options

                options = design_options(o, record)
                options["verifyPath"] = bool(record.get("pedestal"))
            bases.append(
                metal_foundation.resize(
                    col, actions, options, service, factors, clear, bool(model["failed"])
                )
            )
            if record and record.get("pedestal") and "transfer" in bases[-1]:
                base = bases[-1]
                metal_pedestal_stm.reinforce(base, actions, options, record["pedestal"])
                transfer = base["transfer"]
                T = transfer.pop("_tensions", None)
                if T is not None:
                    labels, loads = zip(*actions)
                    transfer["breakout"] = metal_breakout.review(
                        base, base["foundation"]["hairpins"], np.asarray(loads), T, labels, options
                    )
        else:
            bases.append(metal_base.design(col, actions, o))
    if o.get("foundation"):
        reviews.append(
            "Zapata aislada · validar suelo, asentamientos, combinación de servicio, sismo, regiones nodales y anclaje de tirantes y horquillas."
        )
        if not o["soilUlt"] or not o["liveMax"]:
            reviews.append(
                "FSIM incompleto · indicar capacidad última y relación de sobrecarga máxima/normal del proyecto."
            )
    if any(m["jacket"] for m in members):
        reviews.append(
            "Pie reforzado · validar el desarrollo del cierre, cartelas, alabeo y transición. La masa de perfiles incluye chapas."
        )
    if any("transfer" in b for b in bases):
        notice = (
            f"Simulación hasta 3000 mm. Límite original {o['studyLimit']:g} mm. " if "studyLimit" in o else ""
        )
        if "keyStudy" in o:
            notice = f"Abanico en simulación con f'c {o['fc']:g} MPa. "
        reviews.append(
            notice
            + "Detalle especial · validar refuerzo de anclaje, transmisión de V y Mz a la llave, nudos y desarrollo antes de liberar los apoyos."
        )
    if any("cage" in b for b in bases):
        reviews.append(
            "Pedestales · verificar desarrollo en zapata, confinamiento, región D, compatibilidad y transferencia de corte."
        )
    shared = None
    if o.get("foundation") and o.get("sharedMode", "OFF") != "OFF":
        shared = metal_collective.analyze(model, bases, o)
        reviews.append(
            "Cimentación conjunta · revisar asentamientos, flexibilidad, zonas nodales, acciones laterales y compatibilidad sísmica."
        )
        if shared["error"]:
            reviews.append(shared["error"])
        if shared["local"]:
            reviews.append(
                "Persisten controles locales de transferencia pendientes en " + ", ".join(shared["local"])
            )
    for b in bases:
        if "transfer" in b:
            metal_anchor_audit.finish(b, shared)
            metal_pedestal_stm.finish(b, shared)
            truss = b["transfer"].get("pedestalSTM")
            if truss and truss["issues"]:
                reviews.append(b["name"] + " · Región D · " + " · ".join(truss["issues"]))
            record = o.get("cycleRecords", {}).get(b["name"])
            if record and record.get("redesign"):
                b["transfer"]["redesign"] = record["redesign"]
            b["transfer"]["audit"]["cycles"] = metal_cyclic.review(
                b, o.get("cycleRecords", {}), o.get("cycleProject", "").strip()
            )
    pending = sum("error" in j for j in joints) + sum(bool(p["issues"]) for p in panels)
    pending += sum(m["peak"] > 1 for m in members)
    if shared and shared["selected"] is not None:
        pending += len(shared["local"])
    else:
        pending += sum(b.get("peak", 2) > 1 or bool(b.get("foundation", {}).get("error")) for b in bases)
    return dict(
        shared=shared,
        basis=BASIS,
        capacity=capacity,
        model=model,
        members=members,
        options=o,
        joints=joints,
        panels=panels,
        bases=bases,
        pending=pending + len(reviews),
        reviews=reviews,
        kg=sum(m["kg"] for m in members) + sum(d["kg"] for d in model["braces"]),
    )
