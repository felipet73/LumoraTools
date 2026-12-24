"""Two symmetric curtains and two confined ends. Local u along the wall, mm."""

from math import ceil, floor, isfinite, dist

from .steel_shapes import hoop

COVER = 40
DIAMETERS = (12, 14, 16, 18, 20, 22, 25, 28, 32)


def layout(p, opt):
    if set(opt) != {"edge", "main", "tie", "web", "pitch", "spacing", "embed", "soil"} or not all(
        type(v) in (int, float) and isfinite(v) for v in opt.values()
    ):
        raise ValueError("Receta de muro inválida")
    b, d, t, web, s, step, embed = (
        opt[k] for k in ("edge", "main", "tie", "web", "pitch", "spacing", "embed")
    )
    size = [round((y - x) * 1000, 3) for x, y in zip(p["lo"], p["hi"])]
    u = int(size[1] > size[0])
    w, h, l = size[u], size[1 - u], size[2]
    if not (
        d in DIAMETERS
        and web in DIAMETERS[:4]
        and t in (10, 12, 14, 16)
        and 250 <= b <= 500
        and 250 <= h <= 600
        and 2 * b + 200 <= w <= 20000
        and 1000 <= l <= 60000
        and 50 <= s <= 100
        and 2 * s <= step <= 250
        and step % s == 0
        and 0 <= embed <= 3000
        and 0 <= opt["soil"] <= 10000
    ):
        raise ValueError("Dimensiones fuera del alcance del armado de muro")
    edge = hoop(b, h, dict(cover=COVER, tie=t, tail=0))
    transverse = hoop(w, h, dict(cover=COVER, tie=web, tail=0))
    # Inset the corner bar centres inside both bend radii.
    a = COVER + max(3 * max(t, web), max(t, web) + d / 2)
    x0, x1 = b - a, w - b + a
    n = ceil((x1 - x0) / step)
    bars = [("Borde vertical", d, x, y) for x in (a, x0, x1, w - a) for y in (a, h - a)]
    bars.extend(("Alma vertical", web, x0 + i * (x1 - x0) / n, y) for i in range(1, n) for y in (a, h - a))
    gap = min(dist(p[2:], q[2:]) - (p[1] + q[1]) / 2 for i, p in enumerate(bars) for q in bars[:i])
    # Alternate planes of the two nested ties. Both have a one-diameter axial rise.
    first = COVER + max(t, web) / 2
    stop = l - first - max(t, web)
    zs = [first + i * s for i in range(-ceil(350 / s) if embed else 0, floor((stop - first) / s) + 1)]
    shift = (s + t - web) / 2
    hz = [first + shift + i * step for i in range(floor((stop - first - shift) / step) + 1)]
    if gap < max(40, 1.5 * d) or (embed and zs[0] - t / 2 < -embed) or s < 2 * (t + web):
        raise ValueError("Acero congestionado o anclaje insuficiente en el borde")
    return dict(
        name=p["name"],
        kind="Muro",
        wall=True,
        axis=2,
        u=u,
        v=1 - u,
        origin=p["lo"],
        length=l,
        width=w,
        depth=h,
        cover=COVER,
        options=dict(opt),
        bars=bars,
        clearance=gap,
        edgeRing=edge,
        webRing=transverse,
        levels=zs,
        horizontal=hz,
        verticalStep=(x1 - x0) / n,
        stations=[],
        middle=s,
        ring=[],
        lifts=[],
    )


def lines(c):
    if c.get("fem"):
        yield from c["paths"]
        return
    o = c["options"]
    w, h = c["width"], c["depth"]
    for role, d, x, y in c["bars"]:
        yield role, d, [(x, y, -o["embed"]), (x, y, c["length"] - COVER)]
    for label, key, levels, width, diam, offsets in (
        ("Estribo de borde", "edgeRing", c["levels"], o["edge"], o["tie"], (0, w - o["edge"])),
        ("Alma horizontal", "webRing", c["horizontal"], w, o["web"], (0,)),
    ):
        ring, lifts = c[key]
        for offset in offsets:
            for i, z in enumerate(levels):
                yield (
                    label,
                    diam,
                    [
                        (offset + (width - x if i % 2 else x), h - y if i % 2 else y, z + dz)
                        for (x, y), dz in zip(ring, lifts)
                    ],
                )
