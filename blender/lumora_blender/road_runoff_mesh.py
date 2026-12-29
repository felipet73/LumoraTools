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


def network(rows, net):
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
            dict(height=h, bottom=2 * b),
        )
    for row in rows:
        label = " · PK " + format(row["pk"], "g")
        out = row["outfall"]
        tube = out["downpipe"]
        if tube:
            r = tube["diameter"] / 2
            path = [(x, y, z + r) for x, y, z in tube["path"]]
            yield "Bajante" + label, sleeve(*path, r, r * 1.1), [], dict(diameter=2 * r, flow=out["incoming"])
        a, b = row["path"]
        p = out["apron"]
        if p["pool"]:
            yield (
                "Disipador" + label,
                apron(a, b, 0, p["pool"], p["span"], p["span"], p["drop"], p["lining"]),
                [],
                dict(volume=p["slab"], froude=p["froude"]),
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
        yield from river(net["river"])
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


def river(r):
    """Selected water envelope and bridge reference plane for physical review."""
    a, b, deck = r["center"]
    x, y = r["axis"]
    event = r["cases"][r["selected"]]

    def point(s, t, z):
        return (a + x * s - y * t, b + y * s + x * t, z)

    if r["bridge"]:
        w = r["span"] / 2
        verts = [
            point(s, t, z)
            for z in (deck - r["beam"], deck)
            for s, t in ((-0.25, -w), (0.25, -w), (0.25, w), (-0.25, w))
        ]
        faces = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)]
        yield "Sección de puente 2D", (verts, faces), [], dict(span=r["span"], soffit=deck - r["beam"])
    if "search" in r:
        from math import cos, sin, pi

        row = r["search"]["rows"][r["search"]["winner"]]
        mid = 2 * r["across"] * r["along"]
        radius = row["diameter"] / 2
        for index, offset in enumerate(row["offsets"], 1):
            j = r["across"] + int(offset // r["step"])
            bottom = min(r["bed"][mid + j], r["bed"][mid + j - 2 * r["across"]]) - row["scour"]
            vertices = [
                point(radius * cos(k * pi / 8), offset + radius * sin(k * pi / 8), z)
                for z in (bottom, deck - r["beam"])
                for k in range(16)
            ]
            sides = [(k, (k + 1) % 16, (k + 1) % 16 + 16, k + 16) for k in range(16)]
            sides.extend([tuple(reversed(range(16))), tuple(range(16, 32))])
            yield (
                f"Pila {index} · hasta cota de socavación",
                (vertices, sides),
                [],
                dict(diameter=row["diameter"], offset=offset, scour=row["scour"], bottom=bottom),
            )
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
