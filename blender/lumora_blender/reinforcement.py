"""Parametric reinforcement for prismatic hosts. Layout in mm, output paths in metres.

Code checks are separate from the physical quantities.
"""

import re
from math import ceil, dist, isfinite, pi

from .frame_geometry import world
from . import wall_steel
from .steel_detail import cross_levels, longitudinal, prepare, lift_up
from .steel_shapes import centrelength, hoop, mesh_layout

DEFAULTS = dict(
    cover=40,
    bottom=3,
    bottom_d=16,
    top=2,
    top_d=14,
    faces=3,
    side=1,
    vertical_d=16,
    tie=10,
    offset=50,
    start_n=5,
    start_pitch=100,
    end_n=5,
    end_pitch=100,
    pitch=200,
    hooked=0,
    tail=0,
    anchor_start=0,
    anchor_end=0,
    aggregate=19,
    physical=0,
    starters=0,
    inward=0,
    embed=350,
    cross=0,
    as_flange_top=0,
    as_flange_bottom=0,
    lap=0,
    lap_at=0,
    lap_next=0,
    lap_percent=50,
    slab_cover=25,
    foot_cover=75,
    slab_upper=1,
    foot_upper=0,
    tighten=1,
    mesh_x=12,
    mesh_y=12,
    pitch_x=200,
    pitch_y=200,
    as_bot_x=0,
    as_bot_y=0,
    as_top_x=0,
    as_top_y=0,
)
ROLE = {"IfcBeam": "Viga", "IfcColumn": "Columna", "IfcSlab": "Losa", "IfcFooting": "Zapata"}
FLAGS = {"inward", "physical", "starters", "cross", "slab_upper", "foot_upper", "tighten", "hooked"}


def role(part):
    kind = part["kind"]
    if kind not in ROLE:
        raise ValueError("Selecciona una columna, viga, nervio, losa o zapata clasificado en Datos BIM")
    if kind == "IfcBeam" and re.search(
        r"\b(nervio|vigueta|joist|rib)\b", part["name"].lower().replace("_", " ")
    ):
        return "Nervio"
    return ROLE[kind]


def stations(length, spec):
    """Exact end groups. The middle pitch is a maximum, not a rounded target."""
    dia = spec["tie"]
    offset = spec["offset"]
    if offset < spec["cover"] + dia / 2:
        raise ValueError("El primer estribo invade el recubrimiento")
    left = [offset + i * spec["start_pitch"] for i in range(spec["start_n"])]
    right = [length - offset - i * spec["end_pitch"] for i in reversed(range(spec["end_n"]))]
    gap = right[0] - left[-1]
    if gap <= dia:
        raise ValueError("Se cruzan los tramos de estribos. Reduce la cantidad o la separación")
    count = ceil(gap / spec["pitch"] - 1e-9)
    if not 1 <= count <= 2000 or count + len(left) + len(right) - 1 > 2000:
        raise ValueError("Límite de 2000 estribos por pieza")
    points = left + [left[-1] + i * gap / count for i in range(1, count)] + right
    if any(b - a <= dia for a, b in zip(points, points[1:])):
        raise ValueError("Los estribos se tocan. Revisa las separaciones")
    return points, gap / count


def bar_rows(col, width, depth, opt, lifts):
    """Check the actual bar rows independently of stirrup spacing."""
    cover, tie = opt["cover"], opt["tie"]
    bars = []

    def inset(d):
        # Keep corner bars inside the inside bend, not at the sharp vertex.
        return cover + max(tie + d / 2, 3 * tie if lifts else 0)

    def row(n, d, upper, label):
        r = inset(d)
        if width - 2 * r <= (n - 1) * d or depth <= 2 * r:
            raise ValueError("Las barras no caben en el ancho de la sección")
        for i in range(n):
            bars.append((label, d, r + (width - 2 * r) * i / (n - 1), depth - r if upper else r))

    if col:
        d = opt["vertical_d"]
        for upper in (False, True):
            row(opt["faces"], d, upper, "Vertical")
        r = inset(d)
        for j in range(1, opt["side"] + 1):
            for x in (r, width - r):
                bars.append(("Vertical", d, x, r + (depth - 2 * r) * j / (opt["side"] + 1)))
    else:
        row(opt["bottom"], opt["bottom_d"], False, "Inferior")
        row(opt["top"], opt["top_d"], True, "Superior")
    clearance = min(dist(a[2:], b[2:]) - (a[1] + b[1]) / 2 for i, a in enumerate(bars) for b in bars[:i])
    if clearance <= 0:
        raise ValueError("Se superponen barras. Ajusta diámetros, recubrimiento o cantidad")
    return bars, clearance


def layout(part, options):
    if part["kind"] == "IfcWall":
        if options.get("fem") == 1:
            from .fem_design import layout as net_layout

            return net_layout(part, options)
        if part.get("openings"):
            raise ValueError(
                "Retira el armado macizo de "
                + part["name"]
                + " y revisa jambas y dinteles en Elementos finitos"
            )
        return wall_steel.layout(part, options)
    kind = role(part)
    opt = {**DEFAULTS, **options}
    stack = opt.pop("stack", None)
    joint = opt.pop("joint", None)
    if joint is not None and (kind not in ("Viga","Columna") or (kind=="Columna" and not stack)):
        raise ValueError("Detalle de nudo sin anfitrión compatible")
    if stack is not None and kind != "Columna":
        raise ValueError("La continuidad requiere una columna")
    if set(opt) != set(DEFAULTS):
        raise ValueError("Parámetros de armado desconocidos")
    for k in DEFAULTS:
        v = opt[k]
        low = (
            0
            if k in FLAGS
            or k in ("side", "lap", "lap_at", "lap_next", "anchor_start", "anchor_end", "tail")
            or k.startswith("as_")
            else 1
        )
        high = (
            1
            if k in FLAGS
            else 100
            if k == "lap_percent"
            else 100000
            if k in ("lap_at", "lap_next")
            else 5000
        )
        if type(v) is not int or not low <= v <= high:
            raise ValueError("Parámetro de armado inválido · " + k)
    if (
        min(opt[k] for k in ("faces", "bottom", "top")) < 2
        or max(opt[k] for k in ("faces", "bottom", "top", "side")) > 50
    ):
        raise ValueError("Revisa el número de barras por cara")
    sizes = [round((b - a) * 1000, 3) for a, b in zip(part["lo"], part["hi"])]
    if len(sizes) != 3 or not all(isfinite(v) and v > 0 for v in sizes):
        raise ValueError("Dimensiones inválidas")
    if kind in ("Losa", "Zapata"):
        return mesh_layout(part, kind, sizes, opt)
    col = kind == "Columna"
    axis = 2 if col else int(sizes[1] > sizes[0])
    if not col and abs(sizes[0] - sizes[1]) < 1:
        raise ValueError("Eje longitudinal ambiguo")
    u, v = (0, 1) if col else (1 - axis, 2)
    width, depth, length = sizes[u], sizes[v], sizes[axis]
    cover = opt["cover"]
    tie = opt["tie"]
    edge = cover + tie / 2
    ring = [[edge, edge], [width - edge, edge], [width - edge, depth - edge], [edge, depth - edge]]
    zs, mid = stations(length, opt)
    lifts = []
    if opt["hooked"]:
        ring, lifts = hoop(width, depth, opt)
        if any(b - a <= 2 * tie for a, b in zip(zs, zs[1:])):
            raise ValueError("Los ganchos de estribos contiguos se superponen")
    bars, clearance = bar_rows(col, width, depth, opt, lifts)
    cage = dict(
        cover=cover,
        lifts=lifts,
        name=part["name"],
        kind=kind,
        axis=axis,
        u=u,
        v=v,
        origin=part["lo"],
        length=length,
        width=width,
        depth=depth,
        ring=ring,
        bars=bars,
        stations=zs,
        middle=mid,
        clearance=clearance,
        options=opt,
    )

    prepare(cage)
    if joint is not None:
        cage["options"]["joint"] = joint
        if kind == "Viga":
            from .steel_joints import install_beam
            install_beam(cage, joint)
    if stack is not None:
        from .steel_continuity import install

        install(cage, stack)
    return cage


def paths(cage, basis):
    """The same centrelines drive the viewport, the drawings and IFC."""

    def point(x, y, z):
        xyz = list(cage["origin"])
        for k, t in (("axis", z), ("u", x), ("v", y)):
            xyz[cage[k]] += t / 1000
        return world({"basis": basis}, xyz)

    if cage.get("wall"):
        for group, d, line in wall_steel.lines(cage):
            yield group, d, [point(*v) for v in line]
        return
    opt = cage["options"]
    for group, d, line in longitudinal(cage):
        yield group, d, [point(*v) for v in line]
    if cage.get("crosses"):
        reverse = {}
        for group, z in cross_levels(cage):
            flip = reverse.get(group, False)
            reverse[group] = not flip
            for name, line in cage["crosses"]:
                if name == group:
                    yield (
                        name,
                        opt["tie"],
                        [
                            point(cage["width"] - x, cage["depth"] - y, z) if flip else point(x, y, z)
                            for x, y in line
                        ],
                    )
    # Alternating closures rotate about the centre of the shifted cage.
    joint = opt.get("joint", {})
    flip_y = cage["depth"] + joint.get("up", 0) - joint.get("down", 0)
    for i, z in enumerate(cage["stations"]):
        if cage["lifts"]:
            # Alternate closures and keep the final hook inside end cover.
            sign = 1 if lift_up(cage, z) else -1
            yield (
                "Estribo",
                opt["tie"],
                [
                    point(
                        cage["width"] - x if i % 2 else x,
                        flip_y - y if i % 2 else y,
                        z + sign * lift,
                    )
                    for (x, y), lift in zip(cage["ring"], cage["lifts"])
                ],
            )
        else:
            yield "Estribo", opt["tie"], [point(x, y, z) for x, y in cage["ring"]]


def schedule(cage):
    """Quantities measured on the exact polylines sent to Blender and IFC."""
    counts = {}

    def add(group, d, line, n=1):
        mm = centrelength(line)
        key = (group, d, round(mm, 6))
        if key not in counts:
            counts[key] = [0, mm]
        counts[key][0] += n

    for group, d, line in wall_steel.lines(cage) if cage.get("wall") else longitudinal(cage):
        add(group, d, line)
    if cage["stations"]:
        ring = cage["ring"]
        line = [(*pt, z) for pt, z in zip(ring, cage["lifts"])] if cage["lifts"] else [*ring, ring[0]]
        add("Estribo", cage["options"]["tie"], line, len(cage["stations"]))
        for name, line in cage.get("crosses", []):
            add(name, cage["options"]["tie"], line, len(cage["stations"]))
    for (group, d, _), (n, mm) in counts.items():
        total = mm * n / 1000
        yield group, d, n, mm / 1000, total, 7850 * pi * (d / 2000) ** 2 * total
