"""Bridge body solids and nominal bar axes in bridge coordinates, in metres."""

from math import ceil, cos, sin, pi


def between(a, b, n):
    for i in range(n + 1):
        yield a + (b - a) * i / n


def boxes(point, x, y, top, b, l, h):
    vertices = [
        point(x + i * b / 2, y + j * l / 2, z)
        for z in (top - h, top)
        for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    return vertices, [
        (3, 2, 1, 0),
        (4, 5, 6, 7),
        *((i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)),
    ]


def strip(point, x, start, end, top, b, h, steps):
    vertices = [
        point(x + i * b / 2, t, z)
        for t in between(start, end, steps)
        for i, z in ((-1, top - h), (1, top - h), (1, top), (-1, top))
    ]
    faces = [(0, 1, 2, 3), tuple(4 * steps + j for j in (3, 2, 1, 0))]
    for i in range(steps):
        for j in range(4):
            a = 4 * i + j
            b1 = 4 * i + (j + 1) % 4
            faces.append((a, a + 4, b1 + 4, b1))
    return vertices, faces


def mat(p, b, l, h, c, s, steps=1):
    # Local axes across, along and normal to each mat. Main bars outermost.
    db = s["bar"] / 1000
    e = c + db / 2
    for z, sign in ((e, 1), (h - e, -1)):
        for y in between(e, l - e, ceil(l * s["count"])):
            yield [p(c, y, z), p(b - c, y, z)]
        for x in between(e, b - e, ceil(b * s["count"])):
            yield [p(x, y, z + sign * db) for y in between(c, l - c, steps)]


def beam(p, b, l, h, c, s, steps=1):
    e = c + 0.01 + s["bar"] / 2000
    for x in between(e, b - e, s["count"] - 1):
        for z in (e, h - e):
            yield [p(x, y, z) for y in between(c, l - c, steps)]
    e = c + 0.005
    if s["links"] and l > 2 * e:
        for y in between(e, l - e, ceil(1000 * (l - 2 * e) / s["links"])):
            yield [p(x, y, z) for x, z in ((e, e), (b - e, e), (b - e, h - e), (e, h - e), (e, e))]


def column(p, d, h, c, s):
    radius = d / 2 - c - 0.01 - s["bar"] / 2000
    for k in range(s["count"]):
        angle = 2 * pi * k / s["count"]
        yield [p(radius * cos(angle), radius * sin(angle), z) for z in (c, h - c)]
    radius = d / 2 - c - 0.005
    if s["links"]:
        for z in between(c + 0.005, h - c - 0.005, ceil(1000 * (h - 2 * c - 0.01) / s["links"])):
            yield [p(radius * cos(k * pi / 16), radius * sin(k * pi / 16), z) for k in range(33)]


def axes(label, s, paths):
    if not s["count"]:
        return
    verts = []
    edges = []
    for path in paths:
        edges.extend((i, i + 1) for i in range(len(verts), len(verts) + len(path) - 1))
        verts.extend(path)
    yield (
        "Armado · " + label,
        (verts, []),
        edges,
        dict(
            bar=s["bar"],
            count=s["count"],
            links=s["links"],
            ratio=s["ratio"],
            moment=s["moment"],
            shear=s["shear"],
            axial=s["axial"],
            ok=s["ok"],
        ),
    )


def contact_guides(row, deck, depth, point, spec):
    from math import radians, tan

    c = spec["contact"]
    data = row["shell"]["contact"]

    def rectangle(name, x, y, z, L, W, k, info):
        vertices = [
            point(y + b * W / 2, x + a * L / 2 - k * (y + b * W / 2), z)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ]
        return name, (vertices, []), [(0, 1), (1, 2), (2, 3), (3, 0)], dict(**info, length=L, width=W)

    cuts = data.get("local", {}).get("final", {}).get("cuts")
    target = data.get("local", {}).get("target")
    transfer=row["shell"].get("review",{}).get("transfer")
    if cuts:
        n = len(data["y"]) - 2
        for i, (start, end, y, pos, neg, V, T, N, peak, delta, m, membrane, swing, *extra) in enumerate(
            cuts["rows"]
        ):
            span, g = divmod(i // 5, n)
            truck={}
            if transfer:
                q=transfer["cuts"][i]
                def error(key,start):
                    if not transfer[key]:
                        return 1.
                    return max(abs(v-w)/max(1e-12,v,w) for v,w in zip(q[start:],transfer[key][i][start:]))
                spatial=error("prior",3)
                sweep=error("vehicle",5)
                truck=dict(truckTorqueRangeKNm=q[5],truckTwistRangeKNmPerM=q[6],
                       truckDeckRangeKNmPerM=q[7],truckDeckDamage=q[8],
                       transferMeshChange=spatial,transferTruckChange=sweep,
                       transferStable=transfer["balanced"] and max(spatial,sweep)<=c["tol"])

            yield rectangle(
                f"MEF · Corte {span + 1}.{g + 1}.{i % 5 + 1}",
                (start + end) / 2,
                y,
                deck - row["structure"]["slabDepth"],
                end - start,
                cuts["width"],
                0,
                dict(
                    ok=data["converged"] and data["compression"],
                    gaugeLength=cuts["length"],
                    **truck,
                    **(
                        dict(
                            targetedPasses=sum(i in ids for ids in target["picks"]),
                            initiallyOverTolerance=i in target["hot"][0],
                            stillOverTolerance=i in target["hot"][-1],
                            **(
                                dict(
                                    submodelLevels=sum(
                                        i in ids for ids in target["picks"][target["patch"] - target["base"] :]
                                    ),
                                    submodelNodes=data["levels"][-1]["nodes"],
                                    coupledVerified=data["converged"] and len(data["nonlinear"]["coupled"]) == 2,
                                )
                                if "patch" in target else {}
                            ),
                        )
                        if target and target["span"] in (0, span + 1)
                        else {}
                    ),
                    start=start,
                    end=end,
                    positiveKNm=pos,
                    negativeKNm=neg,
                    shearKN=V,
                    torqueKNm=T,
                    axialKN=N,
                    stressMPa=peak,
                    rangeMPa=delta,
                    slabKNmPerM=m,
                    membraneKNPerM=membrane,
                    slabRangeKNmPerM=swing,
                    **(
                        dict(
                            gaussPoints=9,
                            torqueRangeKNm=extra[0],
                            twistKNmPerM=extra[1],
                            twistRangeKNmPerM=extra[2],
                        )
                        if extra
                        else {}
                    ),
                ),
            )
    steps = data.get("nonlinear", {}).get("steps", [])
    for iteration, (prev, step) in enumerate(zip(steps, steps[1:]), 1):
        if "stations" not in step:
            continue
        k = tan(radians(spec["skew"]))
        for i, stations in enumerate(step["stations"]):
            old = (
                prev["stations"][i]
                if "stations" in prev
                else [
                    stations[0] + (stations[-1] - stations[0]) * j / prev["samples"]
                    for j in range(prev["samples"])
                ]
                + [stations[-1]]
            )
            for x in stations:
                if x in old:
                    continue
                low, high = data["y"][0], data["y"][-1]
                if k:
                    a, b = sorted(((x - data["x"][0][0]) / k, (x - data["x"][-1][-1]) / k))
                    low, high = max(low, a), min(high, b)
                vertices = [point(y, x - k * y, deck + 0.015) for y in (low, high)]
                yield (
                    f"MEF · Eje móvil {i + 1} · {x:.4f} m",
                    (vertices, []),
                    [(0, 1)],
                    dict(station=x, sweep=iteration, span=i + 1, ok=data["nonlinear"]["sweepOK"]),
                )
    audit = row["shell"].get("review", {}).get("ends", {}).get("transverse", {})
    face_steps = audit.get("steps", [])
    for i, (line, x, y, low, high) in enumerate(data["pads"]):
        contact = {}
        if face_steps:
            u, v, pmin, pmax, lo, hi, delta = face_steps[-1]["pressure"][i]
            if abs(u-x) < 1e-7 and abs(v-y) < 1e-7:
                contact.update(
                    truckMeanMinKPa=pmin, truckMeanMaxKPa=pmax,
                    truckPointMinKPa=lo, truckPointMaxKPa=hi,
                    truckPointRangeKPa=delta, transverseStable=audit["stable"],
                )
        loss = data["nonlinear"]["loss"][i] if "nonlinear" in data else 0.0
        yield rectangle(
            f"MEF · Apoyo {line + 1} · placa {i + 1}",
            x,
            y,
            deck - depth,
            c["padL"],
            c["padW"],
            0,
            dict(
                ok=low >= -1e-5 and loss == 0,
                **contact,
                minimumKPa=low,
                peakKPa=high,
                bedK=c["bedK"],
                **(dict(openPercent=100 * loss) if "nonlinear" in data else {}),
            ),
        )
    for i, line in enumerate(data["x"]):
        for j, (x, y) in enumerate(data["tracks"]):
            t = (line[0] + line[-1]) / 2
            k = tan(radians(spec["skew"]))
            if abs(y * k) + (c["wheelL"] + abs(k) * c["wheelW"]) / 2 > (line[-1] - line[0]) / 2:
                continue
            yield rectangle(
                f"MEF · Huella de referencia {i + 1}.{j + 1}",
                t,
                y,
                deck + 0.01,
                c["wheelL"],
                c["wheelW"],
                k,
                dict(ok=True, share=x),
            )


def reinforcement(row, deck, depth, point, seat=None, steps=1, spec=None):
    contact = row.get("shell", {}).get("contact")
    if contact and spec:
        yield from contact_guides(row, deck, depth, point, spec)
    a = row["structure"]
    c = a["cover"] / 1000
    w = row["foundation"]["width"]
    l = row["span"] + 0.30
    h = a["slabDepth"]
    yield from axes(
        "Losa",
        a["slab"],
        mat(
            lambda x, y, z: point(x - w / 2, y - l / 2, deck - h + z),
            w,
            l,
            h,
            c,
            a["slab"],
            steps * len(a["beams"]) if seat else 1,
        ),
    )
    length0 = -l / 2
    for i, b in enumerate(a["beams"]):
        length = b["length"] + 0.15 * (i == 0) + 0.15 * (i == len(a["beams"]) - 1)
        if "spatial" in row:
            if seat:
                sh = row["shell"]
                n = a["girders"]
                at = length0 + (0.15 if i == 0 else 0)
                cuts = [-w / 2, *[w * ((g + 0.5) / n - 0.5) for g in range(n)], w / 2]
                stations = between(at, at + b["length"], steps)
                info = {}
                if contact:
                    stations = contact["x"][i]
                    cuts = contact["y"]
                    info = dict(
                        refinements=len(contact["levels"]) - 1,
                        converged=contact["converged"],
                        change=contact["levels"][-1]["error"],
                        compression=contact["compression"],
                        reason=contact["reason"],
                    )
                    if "nonlinear" in contact:
                        d = contact["nonlinear"]
                        step = d["steps"][-1]
                        info.update(
                            vehicleCases=step["cases"],
                            sweepChange=max(step["changes"]),
                            sweepOK=d["sweepOK"],
                            openPercent=100 * step["loss"],
                            contactResidualKN=step["residual"],
                            **(
                                dict(
                                    submodelLevels=len(contact["levels"]) - 1 - start,
                                    parentNodes=contact["levels"][start]["nodes"],
                                    finalNodes=contact["levels"][-1]["nodes"],
                                    coupledChecks=len(d["coupled"]),
                                    **(dict(coupledChange=max(d["coupled"])) if d["coupled"] else {}),
                                )
                                if (start := contact.get("local", {}).get("target", {}).get("patch")) is not None
                                else {}
                            ),
                        )
                vs = [point(x, t, deck - h / 2) for t in stations for x in cuts]
                es = [(j, j + 1) for j in range(len(vs)) if (j + 1) % len(cuts)]
                es.extend((j, j + len(cuts)) for j in range(len(vs) - len(cuts)))
                if contact and "local" in contact:
                    from .road_local import UNIT, coord, points

                    detail = contact["local"]
                    last = detail["final"]
                    width = UNIT * (len(stations) - 1)
                    nodes = {}
                    vs, es = [], []
                    order = 2 if "gauss" in last.get("cuts", {}) else 1
                    for x, y, d in detail["cells"]:
                        if x // width != i:
                            continue
                        loop = []
                        for u, v in points((x - i * width, y, d), order):
                            if (u, v) not in nodes:
                                nodes[u, v] = len(vs)
                                vs.append(
                                    point(coord(cuts, v, order), coord(stations, u, order), deck - h / 2)
                                )
                            loop.append(nodes[u, v])
                        if order == 2:
                            for line in range(3):
                                for edge in range(2):
                                    es.extend(
                                        (
                                            (loop[3 * line + edge], loop[3 * line + edge + 1]),
                                            (loop[3 * edge + line], loop[3 * edge + line + 3]),
                                        )
                                    )
                        else:
                            es.extend(zip(loop, loop[1:] + loop[:1]))
                    es = list(dict.fromkeys(tuple(sorted(pair)) for pair in es))
                    n = len(last["joints"]) // len(contact["x"])
                    joints = last["joints"][i * n : (i + 1) * n]
                    if order == 2:
                        _, _, mxy, torque, dmxy, dt = last["cuts"]["gauss"][i]
                        info.update(
                            shellOrder=2,
                            gaussPoints=9,
                            peakTwistKNmPerM=mxy,
                            peakTorqueKNm=torque,
                            twistRangeKNmPerM=dmxy,
                            torqueRangeKNm=dt,
                        )
                    info.update(
                        independentNodes=last["masters"],
                        jointResidualKNm=last["equilibrium"],
                        jointMPa=max(t[0] for t in joints),
                        jointRangeMPa=max(t[1] for t in joints),
                    )
                if "review" in sh:
                    review = sh["review"]
                    last_step = review["steps"][-1]
                    beam_life = last_step["details"][i + 1]
                    deck_life = last_step["details"][0]
                    info.update(
                        strengthRatio=review["strength"][i + 1]["ratio"],
                        momentRatio=review["strength"][i + 1]["flexure"],
                        shearRatio=review["strength"][i + 1]["shear"],
                        deckStrengthRatio=review["strength"][0]["ratio"],
                        bridgePeakRatio=review["peak"],
                        startSupportRatio=max(review["supports"][i].values()),
                        endSupportRatio=max(review["supports"][i + 1].values()),
                        truckCases=last_step["cases"],
                        truckStressMPa=beam_life["stress"],
                        truckDamage=beam_life["damage"],
                        truckYearsToDamageOneCapped120=beam_life["years"],
                        truckDeckStressMPa=deck_life["stress"],
                        truckDeckDamage=deck_life["damage"],
                        truckDeckYearsToDamageOneCapped120=deck_life["years"],
                        truckStable=review["stable"],
                        internalChecks=review["within"],
                    )
                    if "ends" in review:
                        audit = review["ends"]
                        section = audit["section"]
                        info.update(
                            beamEA_kN=section["ea"],
                            beamEI_kNm2=section["ei"],
                            beamGJ_kNm2=section["gj"],
                            centroidOffset_m=section["offset"],
                            endGrids=len(audit["steps"]),
                            endStable=audit["stable"],
                            endLimit=audit["limited"],
                        )
                        if audit["steps"]:
                            step = audit["steps"][-1]
                            peaks = step["peaks"]
                            group = 0 if len(peaks) == 3 else i * 3
                            info.update(
                                endChange=step["change"],
                                endNodes=step["nodes"],
                                peakDeckDamage=peaks[group][3],
                                leftEndDamage=peaks[group + 1][3],
                                rightEndDamage=peaks[group + 2][3],
                            )
                        if "transverse" in audit:
                            faces = audit["transverse"]
                            info.update(
                                transverseGrids=len(faces["steps"]),
                                transverseStable=faces["stable"],
                                transverseLimit=faces["limited"],
                            )
                            if faces["steps"]:
                                trial = faces["steps"][-1]
                                start = 0 if len(trial["peaks"]) == 3 else i * 3
                                n = a["girders"]
                                first = i * n if len(trial["peaks"]) == 3 else 2 * i * n
                                pads = trial["pressure"][first:first + 2 * n]
                                info.update(
                                    transverseChange=trial["change"],
                                    transverseNodes=trial["nodes"],
                                    transverseDamage=trial["peaks"][start][3],
                                    minServiceKPa=min(p[4] for p in pads),
                                    peakServiceKPa=max(p[5] for p in pads),
                                    maxRangeKPa=max(p[6] for p in pads),
                                )
                yield (
                    f"MEF · Lámina {i + 1}",
                    (vs, []),
                    es,
                    dict(
                        **info,
                        **sh["girders"][i],
                        **sh["fatigue"][i],
                        deckDamage=sh["deck"]["damage"],
                        balance=sh["balance"],
                        slab=h,
                        ok=sh["ok"],
                    ),
                )
            sp = row["spatial"]
            env = sp["transverse"][i]
            q = sp["spectrum"]
            m = env["panels"]
            n = a["girders"]
            at = length0 + 0.15 * (i == 0)
            vertices = [
                point(w * ((g + 0.5) / n - 0.5), at + b["length"] * j / m, deck - (depth + h) / 2)
                for j in range(m + 1)
                for g in range(n)
            ]
            edges = [(j, j + n) for j in range(n * m)] + [
                (j, j + 1) for j in range(len(vertices)) if (j + 1) % n
            ]
            yield (
                f"MEF · Vano {i + 1}",
                (vertices, []),
                edges,
                dict(
                    **env,
                    baseX=q["baseX"],
                    baseY=q["baseY"],
                    massX=q["massX"],
                    massY=q["massY"],
                    modes=len(q["modes"]),
                    web=a["web"],
                    head=a["head"],
                    increments=sp["selected"],
                    ok=a["ok"] and row["foundation"]["ok"] and row["ok"],
                ),
            )
        for k in range(a["girders"]):
            x0 = w * ((k + 0.5) / a["girders"] - 0.5)
            label = f"Viga {i + 1}.{k + 1}"
            yield (
                label,
                strip(point, x0, length0, length0 + length, deck - h, a["web"], depth - h, steps)
                if seat
                else boxes(point, x0, length0 + length / 2, deck - h, a["web"], length, depth - h),
                [],
                dict(length=length, deflection=b["deflection"]),
            )
            p = lambda x, y, z: point(x0 + x - a["web"] / 2, length0 + y, deck - depth + z)
            yield from axes(label, b["steel"], beam(p, a["web"], length, depth - h, c, b["steel"], steps))
        length0 += length
    for i, (v, s) in enumerate(zip(a["actions"], row["foundation"]["supports"])):
        d, t, height = s["stem"], s["at"], s["height"]
        if seat:
            point = seat(t)
        if s["side"]:
            label = "Estribo A" if s["side"] < 0 else "Estribo B"
            p = lambda x, y, z: point(y - w / 2, t + z - d / 2, s["top"] + x)
            yield from axes(label, v["steel"], mat(p, height, w, d, c, v["steel"]))
        elif height > a["head"] + 0.15:
            h = a["head"]
            label = f"Cabezal {i}"
            yield label, boxes(point, 0, t, deck - depth, w, d, h), [], dict(depth=h)
            p = lambda x, y, z: point(y - w / 2, t + x - d / 2, deck - depth - h + z)
            yield from axes(label, v["header"], beam(p, d, w, h, c, v["header"]))
            p = lambda x, y, z: point(x, t + y, s["top"] + z)
            if height - h > 2 * c + 0.01:
                yield from axes(f"Pila {i}", v["steel"], column(p, d, height - h, c, v["steel"]))
