"""Physical FEM wall detail. Millimetres in the wall plane (u,z), v across it."""

from math import ceil, dist, cos, sin, pi
from .steel_shapes import hoop
from .wall_steel import COVER


def mm(x):
    return round(1000 * x, 3)


def intervals(w, holes):
    """Full-height boundaries are shared between vertically aligned openings."""
    edges = sorted(set((a, b) for a, b, c, d in holes))
    piers = list(zip([0] + [b for a, b in edges], [a for a, b in edges] + [w]))
    if any(b <= a for a, b in piers):
        raise ValueError(
            "Jambas desalineadas o vanos superpuestos en planta. Revisar la continuidad vertical."
        )
    return piers


def vertical(piers, edge, diameter, web, spacing, inset):
    bars = []
    for left, right in piers:
        if right - left < 2 * edge:
            raise ValueError("Machón demasiado corto para dos bordes confinados")
        anchors = [left + inset, left + edge - inset, right - edge + inset, right - inset]
        for i, x in enumerate(anchors):
            ext = (i < 2 and left == 0) or (i >= 2 and right == piers[-1][1])
            bars.append(("Borde vertical" if ext else "Jamba vertical", diameter, x))
            if i:
                gap = x - anchors[i - 1]
                n = ceil(gap / spacing)
                if gap / n < diameter + max(40, 1.5 * diameter):
                    raise ValueError("Separación insuficiente entre barras de borde")
                bars.extend(("Alma vertical", web, x - k * gap / n) for k in range(1, n))
    return sorted(bars, key=lambda row: row[2])


def remaining(low, high, blocked):
    for a, b in sorted(blocked):
        if low < a:
            yield low, min(a, high)
        low = max(low, b)
    if low < high:
        yield low, high


def intersects(a, b, rect, margin):
    """Segment vs expanded opening, including the inside of an inclined bar."""
    first, last = 0.0, 1.0
    for i, lo, hi in ((0, rect[0], rect[1]), (2, rect[2], rect[3])):
        lo, hi = lo - margin + 1e-5, hi + margin - 1e-5
        diff = b[i] - a[i]
        if abs(diff) < 1e-9:
            if not lo < a[i] < hi:
                return False
        else:
            t0, t1 = (lo - a[i]) / diff, (hi - a[i]) / diff
            first = max(first, min(t0, t1))
            last = min(last, max(t0, t1))
            if first > last:
                return False
    return True


def ring_lines(size, depth, diam, cover, step, start, end):
    ring, lifts = hoop(size, depth, dict(cover=cover, tie=diam, tail=0))
    if end - start < diam:
        raise ValueError("Longitud insuficiente para estribos")
    count = ceil((end - start - diam) / step)
    if not count or count > 2000:
        raise ValueError("Revisar la cantidad de estribos")
    for i in range(count + 1):
        pos = start + i * (end - start - diam) / count
        yield [
            (size - x if i % 2 else x, depth - y if i % 2 else y, pos + lift)
            for (x, y), lift in zip(ring, lifts)
        ]


def layout(part, spec, options):
    axis = spec["axis"]
    w, h, t = spec["width"], spec["height"], spec["thickness"]
    if axis not in (0, 1) or any(
        abs(mm(part["hi"][i] - part["lo"][i]) - x) > 0.01 for i, x in ((axis, w), (1 - axis, t), (2, h))
    ):
        raise ValueError("Dimensiones incompatibles con el armado MEF")
    holes = spec["holes"]
    edge, main, tie, web, step, pitch, inset, embed = (
        spec[k] for k in ("edge", "main", "tie", "web", "spacing", "pitch", "inset", "embed")
    )
    if not (
        550 <= w <= 20000
        and 275 <= t <= 600
        and 1000 <= h <= 60000
        and 35 <= pitch <= 75
        and 90 <= step <= 250
        and 0 <= embed <= 3000
        and len(holes) <= 32
    ):
        raise ValueError("Dimensiones fuera de alcance para el detalle MEF")
    piers = intervals(w, holes)
    bars = vertical(piers, edge, main, web, step, inset)
    paths = []

    def add(role, d, line):
        if len(paths) >= 30000:
            raise ValueError("El muro excede el límite de 30 000 piezas")
        rad = d / 2
        for x, y, z in line:
            if min(x, w - x, y, t - y, h - z) < COVER + rad - 1e-5 or z < -embed - 1e-5:
                raise ValueError(role + " · revisar espacio y recubrimiento")
        for rect in holes:
            if any(intersects(a, b, rect, COVER + rad) for a, b in zip(line, line[1:])):
                raise ValueError(role + " · se invade un vano o su recubrimiento")
        paths.append((role, d, line))

    start = -embed if embed else COVER
    for role, d, x in bars:
        for y in (inset, t - inset):
            add(role, d, [(x, y, start + d / 2), (x, y, h - COVER - d / 2)])
    for a, b in piers:
        for offset in (a, b - edge):
            for ring in ring_lines(
                edge,
                t,
                tie,
                COVER + web + 2,
                pitch,
                -310 if embed >= 350 else COVER + tie / 2,
                h - COVER - tie / 2,
            ):
                add(
                    "Estribo de borde" if offset in (0, w - edge) else "Estribo de jamba",
                    tie,
                    [(offset + x, y, z) for x, y, z in ring],
                )

    # Interrupted curtains are cut at the reveals. Continuous boundary bars
    # carry the vertical force, short pieces over and under an opening are extra.
    r = COVER + web / 2
    for a, b in sorted({(a, b) for a, b, c, d in holes}):
        n = ceil((b - a + 2 * inset) / step)
        for j in range(1, n):
            x = a - inset + (b - a + 2 * inset) * j / n
            if not a < x < b:
                continue
            for low, high in remaining(r, h - r, [(c - r, d + r) for l, u, c, d in holes if l == a]):
                if high - low > 2 * web:
                    for y in (inset, t - inset):
                        add("Alma sobre vano", web, [(x, y, low), (x, y, high)])
    n = ceil((h - 2 * r) / step)
    for i in range(n + 1):
        z = r + (h - 2 * r) * i / n
        blocked = [(a - r, b + r) for a, b, c, d in holes if c - r < z < d + r]
        for left, right in remaining(r, w - r, blocked):
            if right - left > 2 * web:
                for y in (r, t - r):
                    add("Alma horizontal", web, [(left, y, z), (right, y, z)])

    # Merge collinear anchored bars in adjacent lintels to avoid duplicating
    # coincident steel inside the shared jamb.
    chords = {}
    for opening, beam in zip(holes, spec["beams"], strict=True):
        a, b, c, d = opening
        height = beam["depth"]
        diam = beam["main"]
        stirrup = beam["tie"]
        face = beam["inset"]
        for role, z in [("Acople inferior", d + face), ("Acople superior", d + height - face)] + (
            [("Antepecho", c - face)]
            if c > 0
            and not any(
                other[0] == a and other[1] == b and abs(other[3] + old["depth"] - c) < 0.01
                for other, old in zip(holes, spec["beams"])
            )
            else []
        ):
            for k in range(beam["count"]):
                y = face + (t - 2 * face) * k / (beam["count"] - 1)
                if beam["hook"]:
                    r = beam["hook"]
                    sign = 1 if role == "Acople inferior" else -1

                    def bend(x, side):
                        pts = [
                            (
                                x + side * r * (cos(i * pi / 12) - 1),
                                y,
                                z + sign * r * (1 - sin(i * pi / 12)),
                            )
                            for i in range(7)
                        ]
                        return [(x, y, z + sign * (r + 12 * diam)), *pts]

                    if role != "Antepecho" or c > face + r + 12 * diam + 60:
                        shift = 2 * diam if sign > 0 else 0
                        add(
                            role,
                            diam,
                            bend(a - beam["left"] + shift, -1) + bend(b + beam["right"] - shift, 1)[::-1],
                        )
                        continue
                chords.setdefault((role, diam, y, z), []).append((a - beam["left"], b + beam["right"]))
        for ring in ring_lines(height, t, stirrup, COVER + web + 2, beam["pitch"], a + 35, b - 35):
            add("Estribo de acople", stirrup, [(x, y, d + z) for z, y, x in ring])
        if beam["diagonal"]:
            dd = beam["diagonal"]
            # Two groups on opposite sides of the mid-plane, two rows
            # and two columns per group. Keep the actual angle for strength.
            rise = beam["rise"]
            for sign in (-1, 1):
                for layer in (1, 3):
                    y = t / 2 + sign * layer * beam["gap"] / 2
                    for offset in (-beam["gap"] / 2, beam["gap"] / 2):
                        z = d + height / 2 + offset
                        run = beam["run"]
                        dz = rise * (0.5 + run / (b - a))
                        add(
                            "Diagonal de acople",
                            dd,
                            [(a - run, y, z - sign * dz), (b + run, y, z + sign * dz)],
                        )
    for (role, d, y, z), ranges in chords.items():
        merged = []
        for low, high in sorted(ranges):
            if merged and low <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], high)
            else:
                merged.append([low, high])
        for a, b in merged:
            add(role, d, [(a, y, z), (b, y, z)])
    for label, diameter, line in paths:
        if any(dist(a, b) < 1e-6 for a, b in zip(line, line[1:])):
            raise ValueError("Tramo nulo · " + label)
    return dict(
        name=part["name"],
        kind="Muro MEF",
        wall=True,
        fem=True,
        options=options,
        origin=part["lo"],
        axis=2,
        u=axis,
        v=1 - axis,
        width=w,
        length=h,
        depth=t,
        spec=spec,
        cover=COVER,
        middle=pitch,
        paths=paths,
        bars=[(r, d, x, y) for r, d, x in bars for y in (inset, t - inset)],
        stations=[],
        lifts=[],
        ring=[],
        levels=[],
        horizontal=[],
    )
