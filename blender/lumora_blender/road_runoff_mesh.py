"""Mesh envelopes of drainage alternatives in local metric coordinates."""

from math import dist


def normal(a, b):
    length = dist(a[:2], b[:2])
    return (b[0] - a[0]) / length, (b[1] - a[1]) / length


def apron(a, b, offset, length, start, end, drop, depth):
    x, y = normal(a, b)
    vertices = []
    for dz in (0, -depth):
        for f, t in (
            (offset, -start / 2),
            (offset, start / 2),
            (offset + length, end / 2),
            (offset + length, -end / 2),
        ):
            vertices.append((b[0] + x * f - y * t, b[1] + y * f + x * t, b[2] - drop + dz))
    faces = [(0, 1, 2, 3), (7, 6, 5, 4)] + [(j, (j + 1) % 4, 4 + (j + 1) % 4, 4 + j) for j in range(4)]
    return vertices, faces


def network(rows, net, *, shell=None):
    from .road_bodies import sleeve

    for side in (0, -1):
        # Shared station rings avoid cracks on curves.
        points = {}
        for segment in net["channels"]:
            if segment["side"] != side:
                continue
            for k, p in zip(("start", "end"), segment["path"]):
                points[segment[k]] = p
        path = [points[p] for p in sorted(points)]
        verts, faces = [], []
        h, b = net["height"], net["bottom"] / 2
        for j, p in enumerate(path):
            x, y = normal(path[max(0, j - 1)], path[min(j + 1, len(path) - 1)])
            for t, dz in ((-b - h * net["bank"], h), (-b, 0), (b, 0), (b + h * net["bank"], h)):
                if not b and t == 0 and dz == 0 and verts and verts[-1] == tuple(p):
                    continue
                verts.append((p[0] - y * t, p[1] + x * t, p[2] + dz))
            size = 4 if b else 3
            if j:
                for v in range(j * size, j * size + size - 1):
                    faces.append((v - size, v - size + 1, v + 1, v))
        yield (
            "Cuneta " + ("izquierda" if not side else "derecha"),
            (verts, faces),
            [],
            dict(height=h, bottom=2 * b, estacionesCuneta=sorted(points)),
        )
    for row in rows:
        label = " · PK " + format(row["pk"], "g")
        out = row["outfall"]
        tube = out["downpipe"]
        if tube:
            r = tube["diameter"] / 2
            path = [(x, y, z + r) for x, y, z in tube["path"]]
            yield "Bajante" + label, sleeve(*path, r, r * 1.1), [], dict(pk=row["pk"], length=dist(*path), diameter=2 * r, flow=out["incoming"])
        a, b = row["path"]
        p = out["apron"]
        if p["pool"]:
            yield (
                "Disipador" + label,
                apron(a, b, 0, p["pool"], p["span"], p["span"], p["drop"], p["lining"]),
                [],
                dict(pk=row["pk"], volume=p["slab"], froude=p["froude"]),
            )
        yield (
            "Enrocado" + label,
            apron(
                a,
                b,
                p["pool"],
                p["length"],
                p["width"],
                p["width"] + 2 * p["length"] / 3,
                p["drop"],
                p["thickness"],
            ),
            [],
            dict(volume=p["rock"], d50=p["d50"]),
        )
    if "river" in net:
        yield from river(net["river"], shell=shell)
    f = net["flood"]
    x, y = f["origin"]
    for low, high in ((0.01, 0.1), (0.1, 0.3), (0.3, float("inf"))):
        verts, faces = [], []
        for i, j, z, d in f["wet"]:
            if not low <= d < high:
                continue
            start = len(verts)
            for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                verts.append((x + (i + u) * f["step"], y + (j + v) * f["step"], z + d))
            faces.append(tuple(range(start, start + 4)))
        if faces:
            yield (
                f"Inundación · desde {low * 100:g} cm",
                (verts, faces),
                [],
                dict(area=len(faces) * f["step"] ** 2, threshold=low),
            )


def river(r, *, shell=None):
    """Selected water envelope and bridge reference plane for physical review."""
    a, b, deck = r["center"]
    x, y = r["axis"]
    event = r["cases"][r["selected"]]

    def point(s, t, z):
        return (a + x * s - y * t, b + y * s + x * t, z)

    ground = point
    spec = shell or r.get("shell")

    def seat(at):
        if not spec:
            return ground
        from .road_shell import plan
        from math import sin, cos, radians

        t0, s0 = plan(spec, at, 0)
        theta = (at / spec["radius"] if spec["radius"] else 0) - radians(spec["skew"])
        return lambda s, t, z: ground(
            s0 + s * cos(theta) + (t - at) * sin(theta), t0 - s * sin(theta) + (t - at) * cos(theta), z
        )

    if spec:
        from .road_shell import plan

        def point(s, t, z):
            along, across = plan(spec, t, s)
            return ground(across, along, z)

    structure = None
    sub = None
    if "search" in r:
        sub = r["search"]["rows"][r["search"]["winner"]].get("foundation")
        structure = r["search"]["rows"][r["search"]["winner"]].get("structure")
    if r["bridge"]:
        half = sub["width"] / 2 if sub else 0.25
        w = r["span"] / 2 + (0.15 if structure else 0)
        verts = [
            point(s, t, z)
            for z in (deck - (structure["slabDepth"] if structure else r["beam"]), deck)
            for s, t in ((-half, -w), (half, -w), (half, w), (-half, w))
        ]
        faces = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)]
        if spec:
            from .road_bridge_steel import strip

            verts, faces = strip(
                point,
                0,
                -w,
                w,
                deck,
                2 * half,
                structure["slabDepth"],
                spec["panels"] * len(structure["beams"]),
            )
        yield "Sección de puente 2D", (verts, faces), [], dict(span=r["span"], soffit=deck - r["beam"])
    if "search" in r:
        from math import cos, sin, pi

        row = r["search"]["rows"][r["search"]["winner"]]
        mid = 2 * r["across"] * r["along"]
        radius = row["diameter"] / 2
        for index, offset in enumerate(row["offsets"], 1):
            j = r["across"] + int(offset // r["step"])
            bottom = min(r["bed"][mid + j], r["bed"][mid + j - 2 * r["across"]]) - row["scour"]
            if sub:
                bottom = sub["supports"][index]["top"]
            head = (
                structure["head"] if structure and deck - r["beam"] - bottom > structure["head"] + 0.15 else 0
            )
            vertices = [
                seat(offset)(radius * cos(k * pi / 8), offset + radius * sin(k * pi / 8), z)
                for z in (bottom, deck - r["beam"] - head)
                for k in range(16)
            ]
            sides = [(k, (k + 1) % 16, (k + 1) % 16 + 16, k + 16) for k in range(16)]
            sides.extend([tuple(reversed(range(16))), tuple(range(16, 32))])
            yield (
                f"Pila {index} · hasta encepado" if sub else f"Pila {index} · hasta cota de socavación",
                (vertices, sides),
                [],
                dict(diameter=row["diameter"], offset=offset, scour=row["scour"], bottom=bottom),
            )
    if sub:
        yield from foundation_mesh(r, sub, ground, seat)
        if structure:
            from .road_bridge_steel import reinforcement

            yield from reinforcement(
                row, deck, r["beam"], point, seat if spec else None, spec["panels"] if spec else 1, spec
            )
    point = ground
    for lo, hi in ((0.01, 0.1), (0.1, 0.3), (0.3, float("inf"))):
        verts, faces = [], []
        for i, j, z, d in event["wet"]:
            if lo <= d < hi:
                first = len(verts)
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    verts.append(
                        point((i + u - r["along"]) * r["step"], (j + v - r["across"]) * r["step"], z + d)
                    )
                faces.append(tuple(range(first, first + 4)))
        if faces:
            yield (
                f"Inundación de cauce 2D · desde {lo * 100:g} cm",
                (verts, faces),
                [],
                dict(
                    threshold=lo,
                    period=event["period"],
                    scenario=r["selected"] + 1,
                    area=len(faces) * r["step"] ** 2,
                ),
            )


def foundation_mesh(r, sub, ground, seat=None):
    from math import cos, sin, pi

    def prism(loop, z0, z1):
        n = len(loop)
        verts = [point(s, t, z) for z in (z0, z1) for s, t in loop]
        faces = [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
        return verts, [tuple(reversed(range(n))), tuple(range(n, 2 * n)), *faces]

    def box(t, a, b, z0, z1):
        return prism([(s * a / 2, t + u * b / 2) for s, u in ((-1, -1), (1, -1), (1, 1), (-1, 1))], z0, z1)

    for i, s in enumerate(sub["supports"]):
        t, top = s["at"], s["top"]
        point = seat(t) if seat else ground
        base = top - s["capDepth"]
        label = ("Estribo A" if s["side"] < 0 else "Estribo B") if s["side"] else f"Pila {i}"
        if s["side"]:
            yield (
                label,
                box(t, sub["width"], s["stem"], top, top + s["height"]),
                [],
                dict(height=s["height"], thickness=s["stem"], scour=s["scour"]),
            )
        yield (
            "Encepado · " + label,
            box(t, s["capLength"], s["capWidth"], base, top),
            [],
            dict(count=s["count"], ratio=s["ratio"], top=top),
        )
        d = s["diameter"]
        cols = s["count"] // 2
        for k in range(s["count"]):
            x = (k // 2 - (cols - 1) / 2) * 3 * d
            y = t + (k % 2 - 0.5) * 3 * d
            circle = [(x + d / 2 * cos(j * pi / 8), y + d / 2 * sin(j * pi / 8)) for j in range(16)]
            yield (
                f"Pilote {k + 1} · {label}",
                prism(circle, s["toe"], base),
                [],
                dict(length=s["length"], diameter=d, toe=s["toe"], capacity=s["capacity"], peak=s["peak"]),
            )
    point = ground
    armor = sub["armor"]
    n = r["across"]
    mid = 2 * n * r["along"]
    for is_filter in (False, True):
        verts, faces = [], []
        for j in range(2 * n):
            left = max(-r["span"] / 2, (j - n) * r["step"])
            right = min(r["span"] / 2, (j + 1 - n) * r["step"])
            if right - left < 1e-7:
                continue
            z = min(r["bed"][mid + j], r["bed"][mid - 2 * n + j])
            if is_filter:
                z -= armor["thickness"]
            thickness = armor["filter"] / 1000 if is_filter else armor["thickness"]
            v, f = box((left + right) / 2, sub["width"] + 2 * armor["reach"], right - left, z - thickness, z)
            faces.extend(tuple(k + len(verts) for k in face) for face in f)
            verts.extend(v)
        yield (
            ("Filtro · puente" if is_filter else "Enrocado · puente"),
            (verts, faces),
            [],
            dict(area=armor["area"], thickness=thickness, d50=armor["stone"]),
        )
