"""Preliminary reinforced-concrete bridge: simple spans, moving loads and longitudinal SSI."""

from math import pi, sqrt, ceil, floor
from .road_grade import check

BOUNDS = dict(
    stripWidth=(0.5, 4),
    slab=(0.14, 0.8),
    girders=(2, 16),
    web=(0.2, 2),
    head=(0.35, 3),
    finish=(0, 30),
    fc=(18, 60),
    fy=(280, 550),
    cover=(25, 100),
    lanes=(1, 6),
    front=(1, 500),
    rear=(1, 750),
    firstGap=(1, 15),
    rearGap=(1, 15),
    tandem=(1, 500),
    tandemGap=(0.5, 5),
    lane=(0, 100),
    impact=(0, 2),
    share=(0.05, 1),
    deadFactor=(1, 3),
    liveFactor=(1, 3),
    sa=(0.01, 3),
    corner=(0.05, 5),
    cracked=(0.1, 1),
    kh=(100, 100000000),
    kv=(100, 1000000000),
    bearing=(100, 1000000000),
    drift=(1, 500),
    differential=(1, 300),
)


def validate(r, fields):
    a = r["structure"]
    check("foundation" in r, "Activa estribos y cimentaciones.")
    fields(a, BOUNDS)
    w = r["foundation"]["width"]
    check(
        all(type(a[k]) is int for k in ("girders", "lanes"))
        and w >= 3 * a["lanes"]
        and a["web"] < w / a["girders"]
        and a["slab"] >= 2 * a["cover"] / 1000 + 0.065
        and r["beam"] - a["slab"] >= max(0.25, 2 * a["cover"] / 1000 + 0.12)
        and r["search"]["diameter"] < w
        and a["stripWidth"] <= w / 2,
        "Revisa vigas, carriles, ancho eficaz, losa y canto total.",
    )
    check(
        r["span"] + (r["search"]["sizes"] - 1) * r["search"]["increment"] <= 150
        and r["search"]["diameter"] >= 0.4
        and a["web"] >= 2 * a["cover"] / 1000 + 0.1,
        "Revisa luces, ancho de viga y diámetro de pila para armar el puente.",
    )


def vehicles(a):
    return [
        [(0, a["front"]), (a["firstGap"], a["rear"]), (a["firstGap"] + a["rearGap"], a["rear"])],
        [(0, a["tandem"]), (a["tandemGap"], a["tandem"])],
    ]


def train_moment(length, train):
    """Piecewise parabolic influence ordinate under each axle including partial trains."""
    best = 0.0
    for anchor, _ in train:
        shifts = [(x - anchor, p) for x, p in train]
        breaks = sorted({0, length, *[b for d, _ in shifts for b in (-d, length - d) if 0 < b < length]})
        for l, r in zip(breaks, breaks[1:]):
            live = [(d, p) for d, p in shifts if 0 <= (l + r) / 2 + d <= length]
            x = min(r, max(l, (length - sum(d * p for d, p in live) / sum(p for _, p in live)) / 2))
            m = sum(p * min(x, x + d) * (length - max(x, x + d)) / length for d, p in live)
            best = max(best, m)
    return best


def train_reaction(left, right, train):
    # At each kink a wheel enters, crosses the support or leaves the adjacent span.
    result = 0.0
    for direction in (1, -1):
        for x, _ in train:
            for corner in (-left, 0, right):
                value = 0.0
                for y, p in train:
                    t = corner + direction * (y - x)
                    if abs(t) < 1e-9:
                        value += p
                    elif -left < t < 0:
                        value += p * (1 + t / left)
                    elif 0 < t < right:
                        value += p * (1 - t / right)
                result = max(value, result)
    return result


def loads(a, w, h, locations):
    spans = [b - x for x, b in zip(locations, locations[1:])]
    dead = (24 * a["slab"] + a["finish"]) * w + 24 * a["web"] * (h - a["slab"]) * a["girders"]
    vehicles_list = vehicles(a)
    stations = []
    for i in range(len(locations)):
        l = spans[i - 1] if i else 0
        r = spans[i] if i < len(spans) else 0
        truck, tandem = [train_reaction(l, r, v) for v in vehicles_list]
        live = (max(truck, tandem) * (1 + a["impact"]) + a["lane"] * (l + r) / 2) * a["lanes"]
        stations.append(dict(dead=dead * (l + r) / 2, live=live, tandem=tandem > truck))
    return dead, spans, stations


def cage(a, width, height, mu, vu, axial=0.0, kind="beam"):
    """Rectangular compression block, circular pier screened with a reduced tensile half-ring."""
    b, h = width * 1000, height * 1000
    fc, fy, c = a["fc"], a["fy"], a["cover"]
    pier = kind == "pier"
    sheet = kind in ("slab", "wall")
    best = None
    for db in (12, 16, 20, 25, 32):
        if sheet and db > 20:
            continue
        edge = c + (0 if sheet else 10) + db / 2
        d = h - edge
        if pier:
            d = 0.75 * h - edge / 2
        if d <= 0:
            continue
        length = pi * (b - 2 * edge) if pier else b - 2 * edge
        space = max(25.0, db)
        limit = min(120, floor(length / (space + db)) + (0 if pier else 1))
        minimum = max(8 if pier else 2, ceil(length / (200 if sheet or pier else 300)) + (0 if pier else 1))
        for n in range(minimum, limit + 1):
            if pier and n % 2:
                continue
            area = n * pi * db**2 / 4
            tension = area * 0.5 if pier else area
            gross = pi * b * b / 4 if pier else b * h
            amin = (
                0.01 * gross if pier else 0.0018 * b * h if sheet else max(0.25 * sqrt(fc), 1.4) * b * d / fy
            )
            block = tension * fy / (0.85 * fc * b)
            if block >= 0.45 * d:
                continue
            mr = 0.9 * tension * fy * (d - block / 2) / 1e6
            pn = 0.52 * (0.85 * fc * (gross - area) + fy * area) / 1000
            vc = 0.17 * sqrt(fc) * b * d / 1000
            spacing = 0
            if not sheet:
                for trial in (200, 175, 150, 125, 100, 75, 50):
                    if trial > d / 2:
                        continue
                    spacing = trial
                    if 0.75 * (vc + 2 * pi * 25 * fy * d / trial / 1000) >= vu:
                        break
            vs = 2 * pi * 25 * fy * d / spacing / 1000 if spacing else 0
            vr = 0.75 * (vc + min(vs, 0.66 * sqrt(fc) * b * d / 1000))
            flex = mu / mr + axial / pn
            ratio = max(flex, vu / vr, amin / area)
            ok = ratio <= 1 + 1e-8 and (sheet or spacing > 0)
            key = (not ok, round(max(1.0, ratio), 7), round(area, 4))
            if best is None or key < best[0]:
                best = (
                    key,
                    dict(
                        moment=mu,
                        shear=vu,
                        axial=axial,
                        mr=mr,
                        vr=vr,
                        pn=pn,
                        ratio=ratio,
                        area=area,
                        minimum=amin,
                        count=n,
                        bar=db,
                        links=spacing,
                        ok=ok,
                    ),
                )
    if best:
        return best[1]
    return dict(
        moment=mu,
        shear=vu,
        axial=axial,
        mr=0.0,
        vr=0.0,
        pn=0.0,
        ratio=1e6,
        area=0.0,
        minimum=0.0,
        count=0,
        bar=0,
        links=0,
        ok=False,
    )


def superstructure(a, w, h, dead, spans):
    n = a["girders"]
    pitch = w / n
    gd, gl = a["deadFactor"], a["liveFactor"]
    share = max(a["share"], 1 / n) * a["lanes"]
    beams = []
    for l in spans:
        truck, tandem = [train_moment(l, v) for v in vehicles(a)]
        shear = max(train_reaction(0, l, v) for v in vehicles(a))
        wD = gd * dead / n + gl * share * a["lane"]
        mu = wD * l * l / 8 + gl * share * (1 + a["impact"]) * max(truck, tandem)
        vu = wD * l / 2 + gl * share * (1 + a["impact"]) * shear
        steel = cage(a, a["web"], h - a["slab"], mu, vu)
        stiffness = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"] * a["web"] * (h - a["slab"]) ** 3 / 12
        # Upper bound from coincident axle loads at midspan.
        point = max(sum(p for _, p in v) for v in vehicles(a)) * share * (1 + a["impact"])
        deflection = 1000 * (5 * (dead / n + share * a["lane"]) * l**4 / 384 + point * l**3 / 48) / stiffness
        beams.append(dict(length=l, truck=truck, tandem=tandem, steel=steel, deflection=deflection))
    wheel = gl * max(a["front"], a["rear"], a["tandem"]) * (1 + a["impact"]) / (2 * a["stripWidth"])
    pressure = gd * (24 * a["slab"] + a["finish"]) + gl * a["lane"] / 3
    # Unit strip: exterior cantilever and simply supported interior bay.
    slab = cage(
        a,
        1,
        a["slab"],
        pressure * pitch**2 / 8 + wheel * pitch / 2,
        pressure * pitch / 2 + wheel,
        kind="slab",
    )
    return beams, slab


def seismic(a, f, supports, actions):
    E = 4700 * sqrt(a["fc"]) * 1000 * a["cracked"]
    nodes = []
    for s, load in zip(supports, actions):
        wall = bool(s["side"])
        h = s["height"]
        b = s["stem"]
        inertia = f["width"] * b**3 / 12 if wall else pi * b**4 / 64
        volume = h * (f["width"] * b if wall else pi * b * b / 4)
        group = s["count"] * f["efficiency"]
        kx = a["kh"] * group
        kz = a["kv"] * group
        rot = kz * (1.5 * s["diameter"]) ** 2
        stiffness = 1 / (
            1 / a["bearing"] + h**3 / (3 * E * inertia) + 1 / kx + (h + s["capDepth"]) ** 2 / rot
        )
        cap = s["capLength"] * s["capWidth"] * s["capDepth"]
        weight = load["dead"] + load["headWeight"] + 12 * volume
        nodes.append(
            dict(
                stiffness=stiffness,
                weight=weight,
                settlement=1000 * (s["reaction"] + 24 * (cap + volume)) / kz,
            )
        )
    weight = sum(v["weight"] for v in nodes)
    K = sum(v["stiffness"] for v in nodes)
    period = 2 * pi * sqrt(weight / (9.81 * K))
    force = weight * a["sa"] * min(1, a["corner"] / period)
    for node in nodes:
        node["force"] = force * node["stiffness"] / K
    delta = max(v["settlement"] for v in nodes) - min(v["settlement"] for v in nodes)
    return dict(
        nodes=nodes, weight=weight, period=period, base=force, drift=1000 * force / K, differential=delta
    )


def design_once(r, row, locations, sections):
    from .road_foundation import support

    a, f = r["structure"], r["foundation"]
    w = f["width"]
    dead, spans, loads_at = loads(a, w, r["beam"], locations)
    beams, slab = superstructure(a, w, r["beam"], dead, spans)
    p = r.get("spatial")
    shell = r.get("shell")
    if shell and "contact" in shell:
        # End bearings lie half a patch inside the modeled span. For split spans,
        # conservatively allow the full line reaction on the more adverse side.
        offset = shell["contact"]["padL"] / 2
        f = dict(f, seatEccentricity=offset, splitEccentricity=0 if shell["continuous"] else offset)
    if shell:
        from .road_shell import solve, fatigue

        fe = solve(shell, a, p, w, r["beam"], dead, locations)
        row["shell"] = fe
        for action, reaction in zip(loads_at, fe["bearings"]):
            action["dead"] = reaction["dead"]
            action["live"] = max(action["live"], reaction["live"])
        slab = cage(
            a,
            1,
            a["slab"],
            max(slab["moment"], fe["plate"] + fe["membrane"] * a["slab"] / 2),
            slab["shear"],
            kind="slab",
        )
    if p:
        from .road_grillage import envelope
        from .road_modal import modal

        transverse = []
        web = a["web"]
        dh = r["beam"] - a["slab"]
        c = (a["cover"] + 5) / 1000
        ao = 0.85 * (web - 2 * c) * (dh - 2 * c)
        perimeter = 2 * (web + dh - 4 * c)
        for index, beam in enumerate(beams):
            env = envelope(a, p, w, r["beam"], dead, beam["length"])
            transverse.append(env)
            old = beam["steel"]
            # Closed thin-wall shear flow. Reserve one link leg and longitudinal steel
            # on both faces for torsion before screening bending and shear.
            if shell:
                g = fe["girders"][index]
                env["moment"] = max(env["moment"], max(g["positive"], g["negative"]) + g["axial"] * dh / 2)
                for k in ("torque", "shear"):
                    env[k] = max(env[k], g[k])
            torsion = env["torque"] * dh / ao
            moment = max(old["moment"], env["moment"]) + torsion * perimeter * 0.9 / (4 * 0.75)
            shear = max(old["shear"], env["shear"], 0.75 * 0.17 * sqrt(a["fc"]) * web * dh * 1000) + torsion
            beam.update(
                steel=cage(a, web, dh, moment, shear), deflection=max(beam["deflection"], env["deflection"])
            )
    if shell:
        fatigue(shell, a, r["beam"], fe, beams, slab)
    forces = [0.0] * len(sections)
    for load, section in zip(loads_at, sections):
        d = row["diameter"]
        load["headWeight"] = 0.0 if section[0] else 24 * a["head"] * (w * d - pi * d * d / 4)
    for iteration in range(1, 9):
        supports = []
        for section, load, force in zip(sections, loads_at, forces):
            side, at, bed, soffit, scour, armor = section
            gravity = load["dead"] + load["headWeight"]
            service = gravity + load["live"]
            load["used"] = max(service * f["horizontal"], force)
            s = support(f, row, side, at, bed, soffit, scour, service, armor, load["used"], gravity)
            supports.append(s)
        quake = seismic(a, f, supports, loads_at)
        demand = [v["force"] for v in quake["nodes"]]
        if p:
            spectrum = modal(a, p, f, r["beam"], locations, supports, quake)
            demand = [max(x, node["force"]) for x, node in zip(demand, spectrum["nodes"])]
        settled = all(x <= load["used"] + 1e-6 for x, load in zip(demand, loads_at))
        if settled:
            break
        forces = [max(x, y) for x, y in zip(forces, demand)]
    ok = settled and quake["drift"] <= a["drift"] and quake["differential"] <= a["differential"]
    ok = (
        ok
        and slab["ok"]
        and all(b["steel"]["ok"] and b["deflection"] <= b["length"] * 1000 / 500 for b in beams)
    )
    for s, load in zip(supports, loads_at):
        wall = bool(s["side"])
        mu = s["moment"] - s["horizontal"] * s["capDepth"]
        gd, gl = a["deadFactor"], a["liveFactor"]
        axial = gd * (load["dead"] + load["headWeight"]) + gl * load["live"]
        q = w if wall else 1.0
        load["steel"] = cage(
            a,
            1 if wall else s["stem"],
            s["stem"],
            gl * mu / q,
            gl * s["horizontal"] / q,
            (axial + gd * 24 * s["height"] * (w * s["stem"] if wall else pi * s["stem"] ** 2 / 4)) / q,
            "wall" if wall else "pier",
        )
        load["header"] = None
        if not wall:
            head = cage(a, s["stem"], a["head"], axial * w / 8, axial / 2)
            load["header"] = head
            ok = ok and head["ok"] and s["height"] > a["head"] + 0.15
        ok = ok and load["steel"]["ok"]
    if p:
        meshOK = all(x["change"] <= p["tolerance"] for x in transverse)
        massOK = min(spectrum["massX"], spectrum["massY"]) >= p["target"] - 1e-8
        driftOK = all(x["drift"] <= a["drift"] for x in spectrum["nodes"])
        row["spatial"] = dict(
            transverse=transverse, spectrum=spectrum, meshOK=meshOK, massOK=massOK, driftOK=driftOK
        )
        ok = ok and meshOK and massOK and driftOK
    if shell:
        # Punching screen at d/2 from the column or stem, no credit for enclosed piles.
        punching = []
        for v, action in zip(supports, loads_at):
            d = v["capDepth"] - 0.1
            b = min(v["capWidth"], v["stem"] + d)
            length = min(v["capLength"], (w if v["side"] else v["stem"]) + d)
            perimeter = 2 * (length + b) if not v["side"] else 2 * length
            demand = action["steel"]["axial"] * (w if v["side"] else 1)
            punching.append(demand / (0.75 * 0.17 * sqrt(a["fc"]) * perimeter * d * 1000))
        fe.update(punching=punching, wallAdd=f.get("wallAdd", 0.0), capAdd=f.get("capAdd", 0.0))
        fe["ok"] = fe["ok"] and max(punching) <= 1
        ok = ok and fe["ok"]
    row["structure"] = dict(
        slab=slab,
        beams=beams,
        actions=loads_at,
        quake=quake,
        dead=dead,
        iterations=iteration,
        settled=settled,
        ok=ok,
        cover=a["cover"],
        web=a["web"],
        slabDepth=a["slab"],
        head=a["head"],
        girders=a["girders"],
    )
    return supports


def design(r, row, locations, sections):
    if "spatial" not in r:
        return design_once(r, row, locations, sections)
    a = dict(r["structure"])
    initial = a.copy()
    p = r["spatial"]
    f = dict(r["foundation"])
    shell = r.get("shell")
    w = f["width"]
    best = None
    history = []
    for step in range(p["steps"] + 1):
        trial = dict(row)
        supports = design_once(dict(r, structure=a, foundation=f), trial, locations, sections)
        st = trial["structure"]
        sp = trial["spatial"]
        beam = max(max(x["steel"]["ratio"], x["deflection"] / (x["length"] * 2)) for x in st["beams"])
        head = max((x["header"]["ratio"] for x in st["actions"] if x["header"]), default=0.0)
        pile = max(x["ratio"] for x in supports)
        extra = f["concreteRate"] * (
            (
                (a["web"] - initial["web"]) * a["girders"] * (r["beam"] - a["slab"])
                + (a["slab"] - initial["slab"]) * (w - initial["web"] * a["girders"])
            )
            * row["span"]
            + (a["head"] - initial["head"])
            * (w * row["diameter"] - pi * row["diameter"] ** 2 / 4)
            * len(row["offsets"])
        )
        clear = all(
            b["at"] - s["at"] >= (s["capWidth"] + b["capWidth"]) / 2 + 0.15 - 1e-8
            for s, b in zip(supports, supports[1:])
        )
        subOK = clear and pile <= 1 + 1e-8
        ok = st["ok"] and subOK
        ratio = max(beam, head, pile, st["slab"]["ratio"], *(x["steel"]["ratio"] for x in st["actions"]))
        history.append(dict(web=a["web"], head=a["head"], beam=beam, cap=head, pile=pile, extra=extra, ok=ok))
        if shell:
            report = trial["shell"]
            wall = max(x["steel"]["ratio"] for x in (st["actions"][0], st["actions"][-1]))
            punch = max(report["punching"])
            fatigue = max(x["damage"] for x in report["fatigue"])
            ratio = max(ratio, report["damage"], punch)
            history[-1].update(
                slab=a["slab"],
                wall=wall,
                punch=punch,
                damage=report["damage"],
                wallAdd=report["wallAdd"],
                capAdd=report["capAdd"],
            )
        score = (not ok, not subOK, not sp["meshOK"], round(ratio, 6), extra)
        if best is None or score < best[0]:
            best = (score, trial, supports, step)
        if ok or not sp["massOK"]:
            break
        changed = False
        if shell:
            if (st["slab"]["ratio"] > 1 or report["deck"]["damage"] > 1) and a["slab"] + shell[
                "slabStep"
            ] <= min(0.8, r["beam"] - max(0.25, a["cover"] * 0.002 + 0.12)):
                a["slab"] += shell["slabStep"]
                changed = True
            if wall > 1:
                f["wallAdd"] = report["wallAdd"] + shell["seatStep"]
                changed = True
            if punch > 1:
                f["capAdd"] = report["capAdd"] + shell["seatStep"]
                changed = True
        if (beam > 1 or (shell and fatigue > 1)) and a["web"] + p["increment"] <= min(
            2, w / a["girders"] - 0.05
        ):
            a["web"] += p["increment"]
            changed = True
        if (
            head > 1
            and a["head"] + p["increment"] <= 3
            and all(s["side"] or s["height"] > a["head"] + p["increment"] + 0.15 for s in supports)
        ):
            a["head"] += p["increment"]
            changed = True
        if not changed:
            break
    _, trial, supports, selected = best
    if shell:
        row["shell"] = trial["shell"]
        if "review" in shell:
            from .road_endurance import verify

            row["shell"]["review"] = verify(
                shell, initial, p, w, r["beam"], trial["structure"], row["shell"], supports
            )
    extra = history[selected]["extra"]
    row.update(
        structure=trial["structure"],
        spatial=dict(**trial["spatial"], selected=selected, history=history, extra=extra),
        cost=row["cost"] + extra,
    )
    return supports
