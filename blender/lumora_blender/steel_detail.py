"""Cut pieces of a prismatic cage, in section coordinates (u,v,z), mm."""

from math import cos, dist, radians, sin

from .steel_shapes import hooked_end, local_path


def starter(x, y, d, c):
    # Projection from the column base to the outside of the 90° bend.
    embed = c["options"]["embed"]
    r = (3.5 if d <= 25 else 4.5) * d
    z = -embed + d / 2 + r
    if z >= 0:
        raise ValueError("El doblez de arranque no cabe bajo la columna")
    if c["options"]["inward"]:
        dx, dy = c["width"] / 2 - x, c["depth"] / 2 - y
        length = dist((dx, dy), (0, 0))
        if length <= r + 12 * d:
            raise ValueError("El arranque interior sobrepasa el centro. Revisa sección y diámetro")
        dx, dy = dx / length, dy / length
    elif min(x, c["width"] - x) <= min(y, c["depth"] - y) + 1e-6:
        dx, dy = (-1 if x < c["width"] / 2 else 1), 0
    else:
        dx, dy = 0, (-1 if y < c["depth"] / 2 else 1)

    def at(offset, height):
        return x + offset * dx, y + offset * dy, height

    bend = [at(r * (1 - cos(radians(a))), z - r * sin(radians(a))) for a in range(0, 91, 15)]
    return [at(r + 12 * d, z - r), *reversed(bend)]


def longitudinal(c):
    """Preserve end hooks. Each selected line is replaced by exactly two lengths."""
    if "pieces" in c:
        yield from c["pieces"]
        return
    o = c["options"]
    col = c["kind"] == "Columna"
    start = col and o["starters"]
    for i, bar in enumerate(c["bars"]):
        label, d, x, y = bar
        if c.get("grids") or not (start or o["physical"]):
            yield label, d, local_path(c, bar)
            continue
        first = starter(x, y, d, c) if start else hooked_end(c, bar, False)[::-1]
        last = hooked_end(c, bar, True)
        if not o["physical"]:
            yield "Arranque continuo", d, first + last
            continue
        # Alternate around the perimeter (odd beam rows alternate on opposite faces).
        if col:
            n = o["faces"]
            if i < n:
                index = i
            elif i < 2 * n:
                index = 2 * n + o["side"] - 1 - (i - n)
            else:
                j, right = divmod(i - 2 * n, 2)
                index = n + j if right else len(c["bars"]) - 1 - j
        else:
            index = i
        group = index % 2
        a = o["lap_next"] if group else o["lap_at"]
        if group and not a:
            yield "Arranque continuo" if start else label, d, first + last
            continue
        b = a + o["lap"]
        # Lap in contact. Return the continuation to the design axis at <=1:6.
        w, h = c["width"], c["depth"]
        side = col and i >= 2 * o["faces"]
        dx = (d if x < w / 2 else -d) if side else 0
        dy = 0 if side else (d if y < h / 2 else -d)
        if a <= max(first[-1][2], c["cover"]) or b + 8 * d >= min(last[0][2], c["length"] - c["cover"]):
            raise ValueError("El empalme o su transición de 8 Ø invade un extremo")
        # Smooth offset with zero tangent at both ends, maximum slope 1:6.
        transition = []
        for j in range(9):
            t = j / 8
            f = 1 - 8 * t * t / 3 if t < 0.25 else 8 * (1 - t) ** 2 / 3 if t > 0.75 else (7 - 8 * t) / 6
            transition.append((x + dx * f, y + dy * f, b + 8 * d * t))
        mark = " B" if group else " A"
        yield ("Arranque" if start else label) + mark, d, first + [(x, y, b)]
        yield "Empalme " + label.lower() + mark, d, [(x + dx, y + dy, a), *transition, *last]


def cross_section(c):
    """Hooks at both ends take intermediate perimeter bars. Tie axes in the section."""
    o = c["options"]
    if c["kind"] != "Columna" or not o["cross"]:
        return []
    if not c["lifts"]:
        raise ValueError("Activa ganchos sísmicos para los amarres")
    d = o["tie"]
    radius = 2.5 * d
    if radius * cos(radians(7.5)) < (o["vertical_d"] + d) / 2:
        raise ValueError("El amarre no puede envolver la barra vertical con este diámetro")
    tail = o["tail"] or max(75, 6 * d)
    inset = c["bars"][0][2]
    lines = []
    for axis, span, breadth, count in [
        (0, c["width"], c["depth"], o["side"]),
        (1, c["depth"], c["width"], o["faces"] - 2),
    ]:
        for j in range(1, count + 1):
            pitch = (breadth - 2 * inset) / (count + 1)
            centre = inset + j * pitch
            if pitch <= 2 * radius + d or span - 2 * inset <= 2 * tail + d:
                raise ValueError("Falta espacio para los ganchos de los amarres")
            hook = [
                (inset - radius * sin(radians(a)), centre - radius * cos(radians(a)))
                for a in range(0, 141, 14)
            ]
            hook.append((hook[-1][0] + tail * cos(radians(40)), hook[-1][1] + tail * sin(radians(40))))
            line = hook[::-1] + [(span - x, y) for x, y in hook]
            if max(y for _, y in line) > breadth - c["cover"] - d / 2:
                raise ValueError("La cola del amarre invade el recubrimiento")
            lines.append(("Amarre " + "XY"[axis], line if not axis else [(y, x) for x, y in line]))
    if not lines:
        raise ValueError("No hay barras intermedias que amarrar")
    return lines


def lift_up(c, z):
    stack = c["options"].get("stack")
    return bool(stack and stack["names"][-1] != c["name"]) or z <= c["length"] / 2


def cross_levels(c):
    # One set per hoop. Reserve actual axial hook lift on both sides.
    d = c["options"]["tie"]
    axes = sorted({label for label, _ in c["crosses"]})
    if not axes:
        return
    prior = None
    for z in c["stations"]:
        # Keep both end sets inside the cover. Reverse at mid-height, where
        # the opposing sets must both fit. Never drop a set to make them fit.
        plus = lift_up(c, z)
        lo = z + 2 * d if plus else z - (1 + len(axes)) * d
        hi = lo + (len(axes) - 1) * d
        if prior is not None and lo - prior < d - 1e-6:
            raise ValueError("Amarres enfrentados en el centro. Aumenta el paso o reduce el diámetro")
        prior = hi
        for i, label in enumerate(axes):
            yield label, lo + i * d


def count(c):
    if c.get("fem"):
        return len(c["paths"])
    if c.get("wall"):
        return len(c["bars"]) + 2 * len(c["levels"]) + len(c["horizontal"])
    return (
        (len(c["pieces"]) if "pieces" in c else len(c["bars"]) + c.get("splices", 0))
        + len(c.get("devices", ()))
        + len(c["stations"])
        + len(c.get("crosses", [])) * len(c["stations"])
    )


def prepare(c):
    o = c["options"]
    if o["physical"] and (not o["lap"] or (o["lap_next"] and o["lap_next"] <= o["lap_at"] + o["lap"])):
        raise ValueError(
            "Define la longitud del empalme y dos grupos sin superposición o deja el segundo en cero"
        )
    if c["kind"] == "Columna" and o["starters"] and o["inward"]:
        # Parallel inward offsets along radial directions only get closer
        # towards the tips. The tips and all legs lie in the same two planes.
        p = [starter(x, y, d, c)[0] for _, d, x, y in c["bars"]]
        if min(dist(a, b) for i, a in enumerate(p) for b in p[:i]) <= o["vertical_d"]:
            raise ValueError("Las patillas de los arranques interiores se tocan")
    c["crosses"] = cross_section(c)
    if c["crosses"]:
        levels = [z for _, z in cross_levels(c)]
        d = o["tie"]
        for a, b in zip(c["stations"], c["stations"][1:]):
            if b - a < (2 + len({n for n, _ in c["crosses"]})) * d - 1e-6:
                raise ValueError("Falta espacio entre estribos para los amarres")
        if levels[0] < c["cover"] + d / 2 or levels[-1] > c["length"] - c["cover"] - d / 2:
            raise ValueError("Amarre fuera del recubrimiento")
    c["splices"] = sum(1 for _ in longitudinal(c)) - len(c["bars"])
    if count(c) > 30000:
        raise ValueError("Límite de 30 000 barras por anfitrión")
    if c["splices"]:
        # Clearance to other lines, including the offset continuations.
        lines = [(path[0][:2], d) for name, d, path in longitudinal(c) if name.startswith("Empalme")]
        for i, (p, dia) in enumerate(lines):
            for q, d in lines[:i]:
                gap = dist(p, q) - (dia + d) / 2
                if gap <= 0:
                    raise ValueError("Sin separación entre continuaciones de empalme")
                c["clearance"] = min(c["clearance"], gap)
            matches = 0
            for _, d, x, y in c["bars"]:
                gap = dist(p, (x, y)) - (dia + d) / 2
                if abs(gap) < 1e-6:
                    matches += 1
                elif gap > 0:
                    c["clearance"] = min(c["clearance"], gap)
                else:
                    raise ValueError("Empalme superpuesto con otra barra")
            if matches != 1:
                raise ValueError("El empalme toca más de una barra")
