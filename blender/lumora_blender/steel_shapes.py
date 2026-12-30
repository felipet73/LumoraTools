"""Bar centrelines in host coordinates (mm). Nominal bends sampled every 15 degrees."""

from math import ceil, cos, dist, pi, radians, sin


def mesh_layout(part, role, size, opt):
    """X is outermost at both faces. The two perpendicular courses touch."""
    w, h, t = size
    foot = role == "Zapata"
    cover = opt["foot_cover" if foot else "slab_cover"]
    upper = opt["foot_upper" if foot else "slab_upper"]
    if not upper and (opt["as_top_x"] or opt["as_top_y"]):
        raise ValueError("Activa la malla superior o retira la demanda de esa cara")
    clear = t - 2 * cover - sum(opt["mesh_" + i] for i in "xy") * (1 + upper)
    if clear < 0:
        raise ValueError("No caben las mallas con este espesor y recubrimiento")
    bars, grids = [], {}
    for top in range(1 + upper):
        inset = cover
        for i, key in enumerate("xy"):
            name = key.upper() + (" superior" if top else " inferior")
            d = opt["mesh_" + key]
            requested = opt[("as_top_" if top else "as_bot_") + key]
            area = pi * d**2 / 4
            limit = opt["pitch_" + key]
            span = size[1 - i] - 2 * cover - d
            length = size[i] - 2 * cover
            if min(span, length) <= 0:
                raise ValueError("El recubrimiento agota el ancho de la malla")
            if opt["tighten"]:
                # Conservative envelope for regular two-way mats. Check both
                # area per metre and total over the gross strip including edges.
                target = max(1.8 * t, requested)
                limit = min(limit, 2 * t, 450, 1000 * area / target)
                required = ceil(target * size[1 - i] / (area * 1000))
            else:
                required = 2
            n = max(ceil(span / limit - 1e-9) + 1, required)
            if n > 2000 or span / (n - 1) <= d:
                raise ValueError("Malla congestionada. Aumenta el diámetro o revisa la demanda")
            pitch = span / (n - 1)
            z = t - inset - d / 2 if top else inset + d / 2
            grids[name] = dict(
                axis=i,
                count=n,
                d=d,
                pitch=pitch,
                z=z,
                length=length,
                demand=requested,
                provided=min(1000 * area / pitch, n * area * 1000 / size[1 - i]),
            )
            for j in range(n):
                bars.append((name, d, cover + d / 2 + j * pitch, z))
            inset += d
    gaps = [g["pitch"] - g["d"] for g in grids.values()]
    if upper:
        gaps.append(clear)
    return dict(
        name=part["name"],
        kind=role,
        axis=2,
        u=0,
        v=1,
        origin=part["lo"],
        length=t,
        width=w,
        depth=h,
        cover=cover,
        grids=grids,
        ring=[],
        bars=bars,
        stations=[],
        middle=0,
        clearance=min(gaps),
        options=opt,
    )


def hoop(w, h, opt):
    """Open 140° returns on the same corner, separated axially by one diameter."""
    d = opt["tie"]
    radius = 2.5 * d
    a = opt["cover"] + d / 2 + radius
    tail = opt["tail"] or max(75, 6 * d)
    if min(w, h) <= 2 * a + 2 * d or a + (tail + radius) / 2**0.5 + d > min(w, h) - a:
        raise ValueError("Falta espacio para los ganchos de 140°")
    line, lifts = [], []
    for x, y, start, end, lift in [
        (a, a, 130, 270, 0),
        (w - a, a, -90, 0, 0),
        (w - a, h - a, 0, 90, 0),
        (a, h - a, 90, 180, d),
        (a, a, 180, 320, d),
    ]:
        for i in range(ceil((end - start) / 15) + 1):
            angle = start + (end - start) * i / ceil((end - start) / 15)
            line.append([x + radius * cos(radians(angle)), y + radius * sin(radians(angle))])
            lifts.append(lift)
    for i in (0, -1):
        angle = radians(40 if i == 0 else 50)
        pt = [line[i][0] + tail * cos(angle), line[i][1] + tail * sin(angle)]
        if i == 0:
            line.insert(0, pt)
        else:
            line.append(pt)
    if any(
        v < opt["cover"] + d / 2 - 1e-6 or v > limit - opt["cover"] - d / 2 + 1e-6
        for p in (line[0], line[-1])
        for v, limit in zip(p, (w, h))
    ):
        raise ValueError("La cola del gancho invade el recubrimiento")
    return line, [0, *lifts, d]


def hooked_end(cage, bar, end):
    """Projection measured to outside of bend relative to the physical beam end."""
    name, d, x, y = bar
    opt = cage["options"]
    if "joint" in opt and cage["axis"] != 2:
        from .steel_joints import beam_end
        return beam_end(cage, bar, end)
    reach = opt["anchor_end" if end else "anchor_start"] if cage["axis"] != 2 else 0
    z = cage["length"] if end else 0
    sign = 1 if end else -1
    if not reach:
        return [(x, y, z - sign * opt["cover"])]
    direction = 1 if name == "Inferior" else -1
    # Stagger the two vertical tails in depth so opposite returns cannot coincide.
    if direction == 1:
        reach -= 2 * max(opt["bottom_d"], opt["top_d"])
    r = (3.5 if d <= 25 else 4.5) * d
    if reach < r + d / 2:
        raise ValueError("Proyección insuficiente para el doblez de 90° y el desfase inferior")
    z += sign * (reach - d / 2 - r)
    path = [
        (x, y + direction * r * (1 - cos(radians(i))), z + sign * r * sin(radians(i)))
        for i in range(0, 91, 15)
    ]
    tail = path[-1][1] + direction * 12 * d
    if not opt["cover"] + d / 2 <= tail <= cage["depth"] - opt["cover"] - d / 2:
        raise ValueError("La patilla de 12 diámetros no cabe en la altura de la viga")
    return [*path, (x, tail, path[-1][2])]


def local_path(cage, bar):
    """Return (u, v, axial) coordinates, including for planar hosts (X, Y, Z)."""
    name, d, x, y = bar
    if cage.get("grids"):
        g = cage["grids"][name]
        return [(x, t, y) if g["axis"] else (t, x, y) for t in (cage["cover"], cage["cover"] + g["length"])]
    return list(reversed(hooked_end(cage, bar, False))) + hooked_end(cage, bar, True)


def centrelength(points):
    return sum(dist(a, b) for a, b in zip(points, points[1:]))
