"""Rigid support groups for an orthogonal steel frame. Internal units m, kN.
Only simultaneous reactions reach the group. Componentwise NEC 7.5 bounds
remain in the separate local design of anchors, shear keys and pedestals.
"""

from itertools import product
from math import ceil, floor
import numpy as np

from .structural_loads import checked
from . import metal_collective_rc as rc

DEFAULTS = dict(
    sharedMode="OFF",
    sharedAxis="AUTO",
    sharedEdge=2700.0,
    sharedBeam=1000.0,
    pileD=750.0,
    pileLength=0.0,
    pileArm=0.0,
    pileTie=False,
    pileEfficiency=0.0,
    pileC=0.0,
    pileT=0.0,
    pileV=0.0,
    pileCs=0.0,
    pileTs=0.0,
    pileVs=0.0,
    blockC=0.0,
    blockT=0.0,
    blockV=0.0,
)
NAMES = {
    "COMBINED": "Zapatas combinadas",
    "BEAM": "Vigas de cimentación",
    "MAT": "Losa de cimentación",
    "PILE": "Encepado común sobre pilotes",
}


def validate(o):
    if o["sharedMode"] not in (*NAMES, "AUTO") or o["sharedAxis"] not in ("AUTO", "X", "Y"):
        raise ValueError("Selecciona la cimentación y la dirección de los pares")
    for name, lo, hi in (
        ("sharedEdge", 500, 6000),
        ("sharedBeam", 400, 2000),
        ("pileD", 350, 2000),
        ("pileLength", 0, 100),
        ("pileArm", 0, 30),
        ("pileEfficiency", 0, 1),
    ):
        checked(o[name], name, lo, hi)
    for k in ("pileC", "pileT", "pileV", "pileCs", "pileTs", "pileVs", "blockC", "blockT", "blockV"):
        checked(o[k], k, 0, 1.0e6)
    if not isinstance(o["pileTie"], bool):
        raise ValueError("Confirma si el pilote está diseñado para tracción")


def groups(xy, axis):
    """Pair consecutive collinear supports without inferring diagonal ties."""
    if axis is None:
        return [list(range(len(xy)))]
    lines = {}
    for i, p in enumerate(xy):
        lines.setdefault(p[1 - axis], []).append(i)
    out = []
    for row in lines.values():
        row.sort(key=lambda i: xy[i, axis])
        if len(row) % 2:
            return []
        out.extend(row[i : i + 2] for i in range(0, len(row), 2))
    return out


def plan(xy, axis, edge, beam):
    """Centered rectangles [x, y, width, length]. The strap is suspended."""
    span = np.ptp(xy, axis=0)
    if not beam:
        rect = np.array([[0.0, 0.0, *(span + 2 * edge)]])
        return rect, rect
    gap = span[axis] - 2 * edge
    if gap < 0.2 or beam > 2 * edge:
        return None
    pads = np.column_stack([xy, np.full_like(xy, 2 * edge)])
    bridge = [beam, beam]
    bridge[axis] = gap
    return pads, np.vstack([pads, [0.0, 0.0, *bridge]])


def actions(xy, F, factor, ped, arm, concrete):
    """Shift all six components to the common underside. Mx = sum(y*N)."""
    shear = F[:, :, :2]
    N = F[:, :, 2] + factor[:, None] * ped
    offset = np.stack((-F[:, :, 4], F[:, :, 3]), axis=2) - arm * shear
    first = N @ xy + offset.sum(1)
    total = N.sum(1) + factor * concrete
    torque = (F[:, :, 5] + xy[:, 0] * shear[:, :, 1] - xy[:, 1] * shear[:, :, 0]).sum(1)
    return dict(
        load=N,
        offset=offset,
        V=shear.sum(1),
        shear=shear,
        total=total,
        first=first,
        torque=torque,
        factor=factor,
    )


def soil_reactions(rect, a):
    area = rect[:, 2:].prod(1)
    inertias = (area[:, None] * (rect[:, :2] ** 2 + rect[:, 2:] ** 2 / 12)).sum(0)
    q = a["total"] / area.sum()
    slope = a["first"] / inertias
    spread = abs(slope) @ (abs(rect[:, :2]) + rect[:, 2:] / 2).T
    return q, slope, q - spread.max(1), q + spread.max(1)


def rigid_shear(points, forces, torque, weights=None):
    """Planar rigid diaphragm. X/Y stiffnesses may differ per contact.
    Moments refer to the supplied origin, not the centre of stiffness.
    """
    xy = np.asarray(points, float)
    k = np.ones_like(xy) if weights is None else np.asarray(weights, float)
    if k.shape != xy.shape or not np.isfinite(k).all() or np.any(k <= 0):
        raise ValueError("Rigidez lateral no válida")
    tangent = np.column_stack((-xy[:, 1], xy[:, 0]))
    lever = tangent - np.average(tangent, axis=0, weights=k)
    J = (k * lever**2).sum()
    if J <= 1.0e-12:
        raise ValueError("El grupo no resiste torsión")
    direct = forces[:, None, :] * k / k.sum(0)
    twist = torque - (direct * tangent).sum((1, 2))
    return direct + twist[:, None, None] * k * lever / J


def pile_vectors(points, a):
    """Equal stiffnesses, rigid cap. First moments and torque about any datum."""
    points = np.asarray(points, float)
    center = points.mean(0)
    xy = points - center
    J = xy.T @ xy
    if len(points) < 3 or not np.isfinite(J).all() or np.linalg.cond(J) > 1.0e9:
        raise ValueError("Pilotes alineados o grupo inestable")
    first = a["first"] - a["total"][:, None] * center
    axial = a["total"][:, None] / len(points) + np.linalg.solve(J, first.T).T @ xy.T
    tangent = np.column_stack((-points[:, 1], points[:, 0]))
    shear = rigid_shear(points, a["V"], a["torque"])
    residual = max(
        float(abs(v).max())
        for v in (
            axial.sum(1) - a["total"],
            axial @ points - a["first"],
            shear.sum(1) - a["V"],
            (shear * tangent).sum((1, 2)) - a["torque"],
        )
    )
    if residual > 1.0e-5:
        raise ValueError("No se equilibran las reacciones de los pilotes")
    if not np.isfinite(residual) or not np.isfinite(axial).all() or not np.isfinite(shear).all():
        raise ValueError("Acciones no finitas en el encepado")
    return axial, shear, residual


def pile_reactions(points, a):
    axial, shear, residual = pile_vectors(points, a)
    return axial, np.linalg.norm(shear, axis=2), residual


def pile_checks(N, V, o, service):
    k = "s" if service else ""
    C, T, H = [o["pile" + key + k] for key in "CTV"]
    eff = o["pileEfficiency"]
    # Effective head ratings for individual piles + separate group checks.
    pos, neg = np.maximum(0, N), np.maximum(0, -N)
    u = pos / C + V / H
    if o["pileTie"]:
        u += neg / T
    ratios = {"Pilote · interacción": u.max(1) / eff}
    if not service:
        ratios["Bloque · compresión"] = pos.sum(1) / o["blockC"]
        ratios["Bloque · lateral"] = V.sum(1) / o["blockV"]
        if o["pileTie"]:
            ratios["Bloque · tracción"] = neg.sum(1) / o["blockT"]
        ratios["Bloque · interacción"] = sum(row for k, row in ratios.items() if k.startswith("Bloque"))
    return ratios


def trial(g, edge, h, beam, layout, o, pitch=None):
    xy = g["xy"]
    geo = plan(xy, g["axis"], edge, beam)
    if geo is None:
        return None
    pads, rect = geo
    volume = float(rect[:, 2:].prod(1).sum() * h)
    arm = h + g["top"]
    a = actions(xy, g["F"], g["gamma"], g["ped"], arm, 24 * volume)
    ns = g["ns"]
    checks = {}

    def check(label, values, start=0):
        i = int(values.argmax())
        checks[label] = dict(value=float(values[i]), case=g["labels"][start + i])

    diag = dict(
        names=g["names"],
        center=g["center"],
        size=(np.ptp(xy, axis=0) + 2 * edge).tolist(),
        rectangles=rect.tolist(),
        volume=volume,
    )
    state = None
    if layout:
        nx, ny = layout
        D = o["pileD"] / 1000
        space = np.asarray(diag["size"]) - D - 0.5
        if pitch is not None:
            width = np.asarray(pitch) * [nx - 1, ny - 1]
            if not np.isfinite(width).all() or np.any(width > space + 1.0e-9):
                return None
            space = width
        if min(space / [nx - 1, ny - 1]) < 3 * D - 1.0e-9:
            return None
        points = np.array(
            list(
                product(
                    np.linspace(-space[0] / 2, space[0] / 2, nx),
                    np.linspace(-space[1] / 2, space[1] / 2, ny),
                )
            )
        )
        N, V, err = pile_reactions(points, a)
        diag.update(
            count=len(points),
            pitch=(space / [nx - 1, ny - 1]).tolist(),
            residual=err,
            minN=float(N.min()),
            maxN=float(N.max()),
            maxV=float(V.max()),
            case=g["labels"][N.min(1).argmin()],
        )
        if N.min() < -1.0e-6 and not o["pileTie"]:
            return rejected(diag, "Tracción sin autorización geotécnica", float(-N.min()))
        for flag, sl in ((True, slice(None, ns)), (False, slice(ns, None))):
            for name, row in pile_checks(N[sl], V[sl], o, flag).items():
                check(name + (" · servicio" if flag else " · resistencia"), row, 0 if flag else ns)
        worst = int(N.min(1).argmin())
        diag["piles"] = [
            dict(
                x=float(x),
                y=float(y),
                axial=float(N[worst, i]),
                lateral=float(V[worst, i]),
                minN=float(N[:, i].min()),
                maxN=float(N[:, i].max()),
                maxV=float(V[:, i].max()),
                case=g["labels"][int(N[:, i].argmin())],
            )
            for i, (x, y) in enumerate(points)
        ]
        diag["volume"] += len(points) * np.pi * D**2 / 4 * o["pileLength"]
        state = dict(points=points, N=N, V=V)
    else:
        q, slope, low, high = soil_reactions(pads, a)
        diag.update(
            qMin=float(low[:ns].min()),
            qMax=float(high[:ns].max()),
            qUltimateMin=float(low[ns:].min()),
            case=g["labels"][low.argmin()],
        )
        if low.min() <= 0:
            return rejected(
                diag,
                "Levantamiento neto" if a["total"].min() <= 0 else "Pérdida de contacto",
                float(-low.min()),
            )
        check("Admisible", high[:ns] / o["allowable"])
        if o["soilUlt"]:
            check("FSIM", high[:ns] * g["fs"] / o["soilUlt"])
        # A lower bound on integral(r dA) over the individual pads.
        lever = sum(w * length * max(w, length) / 4 for x, y, w, length in pads)
        friction = (np.linalg.norm(a["V"], axis=1) / a["total"] + abs(a["torque"]) / (low * lever)) / o[
            "soilMu"
        ]
        check("Deslizamiento y giro · servicio", friction[:ns] * o["slideFS"])
        check("Fricción · resistencia", friction[ns:], ns)
        state = dict(rect=pads, q=q, slope=slope)
    diag.update(checks=checks, error="")
    return diag, (a, state, rect)


def rejected(diag, error, gap):
    diag.update(error=error, gap=gap)
    return diag, None


def grids(size, o):
    D = o["pileD"] / 1000
    upper = [min(10, 1 + floor((a - D - 0.5 + 1.0e-9) / (3 * D))) for a in size]
    return list(product(range(2, upper[0] + 1), range(2, upper[1] + 1)))


def samples(low, high, n):
    if low > high + 1.0e-8:
        return []
    return sorted(
        {
            low,
            high,
            *(min(high, max(low, round(float(s) * 20) / 20)) for s in np.linspace(low, high, n)[1:-1]),
        }
    )


def search(data, kind, axis, o):
    key = kind + ("XY"[axis] if axis is not None else "")
    title = NAMES[kind] + (" · " + "XY"[axis] if axis is not None else "")

    def fail(error):
        return dict(key=key, title=title, error=error, tested=0)

    pairs = groups(data["positions"], axis)
    if not pairs:
        return fail("Se necesitan pares completos y alineados")
    if kind == "PILE":
        if not all(
            o[k]
            for k in (
                "pileLength",
                "pileArm",
                "pileEfficiency",
                "pileC",
                "pileV",
                "pileCs",
                "pileVs",
                "blockC",
                "blockV",
            )
        ):
            return fail(
                "Faltan resistencias de pilotes, longitud, brazo lateral, eficiencia o límites del bloque"
            )
        if o["pileTie"] and not (o["pileT"] and o["pileTs"] and o["blockT"]):
            return fail("Faltan capacidades a tracción del pilote o del bloque")
        if o["pileD"] < 400:
            return fail("La jaula de estudio requiere diámetro de al menos 400 mm")
        if o["pileLength"] <= 4 * o["pileD"] / 1000:
            return fail("Revisar esbeltez del fuste · se estudian pilotes de longitud mayor que 4D")
        if o["pileArm"] > o["pileLength"]:
            return fail("Brazo lateral mayor que la longitud del pilote")
    elif not o["allowable"] or not o["soilMu"]:
        return fail("Falta presión admisible o fricción")
    parts = []
    for ids in pairs:
        loc = data["positions"][ids]
        center = (loc.max(0) + loc.min(0)) / 2
        parts.append(
            dict(
                data,
                xy=loc - center,
                center=center.tolist(),
                axis=axis,
                names=[data["names"][i] for i in ids],
                F=data["F"][:, ids, :],
                ped=data["ped"][ids],
                sides=data["sides"][ids],
            )
        )
    start = max(o["footSide"] / 2000, max(data["sides"]) / 2 + 0.25)
    end = o["sharedEdge"] / 1000
    # Enforce non-intersection BEFORE sampling, preserving the boundary trial.
    for i, u in enumerate(parts):
        su = np.ptp(u["xy"], axis=0)
        if kind == "BEAM":
            end = min(end, (su[axis] - 0.2) / 2)
        for v in parts[:i]:
            gap = abs(np.subtract(u["center"], v["center"])) - (su + np.ptp(v["xy"], axis=0)) / 2
            end = min(end, (max(gap) - 0.1) / 2)
    edges = samples(start, end, 4)
    if not edges:
        return fail("Sin espacio para dados, vuelos y junta de 100 mm")
    widths = samples(0.4, o["sharedBeam"] / 1000, 4) if kind == "BEAM" else [0.0]
    depths = samples(
        max(o["footThickness"] / 1000, ceil((data["ld"] + 0.18) * 10) / 10), o["footMaxH"] / 1000, 5
    )
    if not depths:
        return fail("Falta espesor para desarrollar el armado del pedestal")
    best = None
    tested = 0
    for edge in edges:
        layouts = grids(np.ptp(parts[0]["xy"], axis=0) + 2 * edge, o) if kind == "PILE" else [None]
        for h, beam, layout in product(depths, widths, layouts):
            rows = [trial(p, edge, h, beam, layout, o) for p in parts]
            if any(r is None for r in rows):
                continue
            tested += 1
            groups_info = [r[0] for r in rows]
            item = dict(
                key=key,
                title=title,
                groups=groups_info,
                edge=edge,
                h=h,
                beam=beam,
                layout=layout,
                volume=float(sum(d["volume"] for d in groups_info)),
            )
            if any(state is None for d, state in rows):
                bad = max(groups_info, key=lambda d: d.get("gap", -1))
                item.update(error=bad["error"], case=bad["case"])
                rank = (2, bad["gap"], item["volume"])
            else:
                lower = max(v["value"] for d in groups_info for v in d["checks"].values())
                if best and best[0][0] < 2 and (int(lower > 1), max(1, lower), item["volume"]) >= best[0]:
                    continue
                for g, (d, (a, state, rect)) in zip(parts, rows):
                    rc.design(g, a, state, rect, h, beam, d, o)
                control, v = max(
                    ((k, r) for d in groups_info for k, r in d["checks"].items()),
                    key=lambda t: t[1]["value"],
                )
                peak = v["value"]
                item.update(peak=peak, critical=control, case=v["case"], error=control if peak > 1 else "")
                rank = (int(peak > 1), max(1, peak), item["volume"])
            if not best or rank < best[0]:
                best = (rank, item)
    if not best:
        return fail("No cabe una retícula de pilotes con separación mínima 3D")
    return dict(best[1], tested=tested)


def analyze(m, bases, o):
    validate(o)

    def fail(message):
        return dict(error=message, alternatives=[], selected=None, local=[])

    if m["failed"]:
        return fail("Mecanismos de capacidad incompletos")
    if len(bases) < 2 or any("foundation" not in b for b in bases):
        return fail("Se necesitan al menos dos pedestales con geometría viable")
    coords = np.array([m["nodes"][b["node"]] for b in bases], dtype=float) / 1000
    top = np.array([b["thickness"] + b["grout"] + b["cage"]["depth"] for b in bases]) / 1000
    if np.ptp(coords[:, 2]) > 1.0e-6 or np.ptp(top) > 1.0e-6:
        return fail("Igualar las cotas de arranque y las caras inferiores de los pedestales")
    sides = np.array([b["cage"]["side"] for b in bases]) / 1000
    service = m["service"]
    design = [c for c in m["cases"] if c["design"]]
    if not service or not design:
        return fail("Faltan casos simultáneos de servicio o resistencia")
    rows = service + design
    ns = len(service)
    F = np.array([c["reactions"] for c in rows], dtype=float) / 1000
    F[:, :, 3:] /= 1000
    order = [m["fixed"].index(b["node"]) for b in bases]
    if sorted(order) != list(range(len(m["fixed"]))):
        return fail("Identificación de apoyos incompleta")
    F = F[:, order, :]
    if not np.isfinite(F).all():
        raise ValueError("Acciones no finitas")
    ld = max(max(b["cage"]["ld"], b["foundation"]["hairpins"].get("embed", 0)) for b in bases) / 1000
    ld = max(
        ld,
        max(
            (b.get("transfer", {}).get("pedestalSTM", {}).get("required", 180) - 180) / 1000 for b in bases
        ),
    )
    data = dict(
        positions=coords[:, :2],
        F=F,
        names=[b["name"] for b in bases],
        labels=[c["case"] for c in rows],
        ns=ns,
        fs=np.array([c["fs"] for c in service]),
        gamma=np.array([c.get("deadFactor", 1.0) for c in rows]),
        ld=ld,
        top=float(top[0]),
        sides=sides,
        ped=(
            24 * sides**2 * np.array([b["cage"]["depth"] for b in bases])
            + np.array([b.get("transfer", {}).get("dead", 0) for b in bases])
        )
        / 1000,
    )
    alternatives = []
    for kind in NAMES:
        if o["sharedMode"] not in ("AUTO", kind):
            continue
        axes = (
            ([0, 1] if o["sharedAxis"] == "AUTO" else ["XY".index(o["sharedAxis"])])
            if kind in ("COMBINED", "BEAM")
            else [None]
        )
        for axis in axes:
            alternatives.append(search(data, kind, axis, o))
    # Preserve every failed local control even if group equilibrium is satisfied.
    local = []
    for b in bases:
        hp = b["foundation"]["hairpins"]
        if "transfer" in b or b["peak"] > 1 or "error" in hp or hp["peak"] > 1:
            local.append(b["name"])
    valid = [(r["volume"], i) for i, r in enumerate(alternatives) if not r["error"]]
    chosen = min(valid)[1] if valid else None
    if (
        chosen is not None
        and alternatives[chosen]["key"] == "PILE"
        and any(b.get("transfer", {}).get("pedestalSTM") for b in bases)
    ):
        from . import metal_pile_stm

        choice = alternatives[chosen]
        try:
            if not all(b.get("transfer", {}).get("pedestalSTM") for b in bases):
                raise ValueError("Incluye todos los apoyos del encepado en el estudio de pedestales.")
            goals = {o.get("cycleRecords", {}).get(b["name"], {}).get("cap") for b in bases}
            if goals == {None}:
                choice["pileSTM"] = metal_pile_stm.audit(data, bases, choice, choice["groups"][0], o)
            elif len(goals) != 1:
                raise ValueError("Usa el mismo objetivo para todos los apoyos del encepado.")
            else:
                from .metal_cap_design import optimize

                routes = {o["cycleRecords"][b["name"]].get("route") for b in bases}
                if len(routes) != 1:
                    raise ValueError("Usa el mismo trazado para todos los apoyos.")
                alternatives[chosen] = optimize(data, bases, choice, o, goals.pop(), routes.pop())
        except (ValueError, np.linalg.LinAlgError) as e:
            choice["pileSTM"] = dict(issues=[str(e)], rows=[])
    effective = o
    if chosen is not None:
        effective = alternatives[chosen]["groups"][0].get("pileSpec", o)
    return dict(
        alternatives=alternatives,
        selected=chosen,
        local=local,
        top=data["top"],
        service=ns,
        ultimate=len(design),
        uplift=float(max(0, -F[ns:, :, 2].min())),
        pileD=effective["pileD"],
        length=effective["pileLength"],
        error="" if valid else "Ninguna alternativa resuelve todos los controles de grupo",
    )
