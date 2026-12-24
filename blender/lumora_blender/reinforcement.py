"""Parametric reinforcement for prismatic hosts. Layout in mm, output paths in metres.

This is a geometric takeoff. No code checks, hook/anchorage design or cutting allowance.
"""

import re
from math import ceil, dist, isfinite, pi

from .frame_geometry import world

DEFAULTS = dict(
    cover=40,
    bottom=3,
    bottom_d=16,
    top=2,
    top_d=14,
    faces=3,
    side=1,
    vertical_d=16,
    tie=8,
    offset=50,
    start_n=5,
    start_pitch=100,
    end_n=5,
    end_pitch=100,
    pitch=200,
)
ROLE = {"IfcBeam": "Viga", "IfcColumn": "Columna"}


def role(part):
    kind = part["kind"]
    if kind not in ROLE:
        raise ValueError("Selecciona una columna, viga o nervio clasificado en Datos BIM")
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


def layout(part, options):
    kind = role(part)
    opt = {**DEFAULTS, **options}
    for k in DEFAULTS:
        v = opt[k]
        if type(v) is not int or v < (0 if k == "side" else 1) or v > 5000:
            raise ValueError("Parámetro de armado inválido · " + k)
    if (
        min(opt[k] for k in ("faces", "bottom", "top")) < 2
        or max(opt[k] for k in ("faces", "bottom", "top", "side")) > 50
    ):
        raise ValueError("Revisa el número de barras por cara")
    sizes = [round((b - a) * 1000, 3) for a, b in zip(part["lo"], part["hi"])]
    if len(sizes) != 3 or not all(isfinite(v) and v > 0 for v in sizes):
        raise ValueError("Dimensiones inválidas")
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
    bars = []

    def row(n, d, upper, label):
        r = cover + tie + d / 2
        if width - 2 * r <= (n - 1) * d or depth <= 2 * r:
            raise ValueError("Las barras no caben en el ancho de la sección")
        for i in range(n):
            bars.append((label, d, r + (width - 2 * r) * i / (n - 1), depth - r if upper else r))

    if col:
        d = opt["vertical_d"]
        for upper in (False, True):
            row(opt["faces"], d, upper, "Vertical")
        r = cover + tie + d / 2
        for j in range(1, opt["side"] + 1):
            for x in (r, width - r):
                bars.append(("Vertical", d, x, r + (depth - 2 * r) * j / (opt["side"] + 1)))
    else:
        row(opt["bottom"], opt["bottom_d"], False, "Inferior")
        row(opt["top"], opt["top_d"], True, "Superior")
    clearance = min(dist(a[2:], b[2:]) - (a[1] + b[1]) / 2 for i, a in enumerate(bars) for b in bars[:i])
    if clearance <= 0:
        raise ValueError("Se superponen barras. Ajusta diámetros, recubrimiento o cantidad")
    return dict(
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


def paths(cage, basis):
    """The same centrelines drive the viewport, the drawings and IFC."""

    def point(x, y, z):
        xyz = list(cage["origin"])
        for k, t in (("axis", z), ("u", x), ("v", y)):
            xyz[cage[k]] += t / 1000
        return world({"basis": basis}, xyz)

    opt = cage["options"]
    for group, d, x, y in cage["bars"]:
        yield group, d, [point(x, y, z) for z in (opt["cover"], cage["length"] - opt["cover"])]
    for z in cage["stations"]:
        yield "Estribo", opt["tie"], [point(x, y, z) for x, y in cage["ring"]]


def schedule(cage):
    """Nominal lengths along ideal centrelines, excluding bends, laps, hooks and waste."""
    counts = {}
    for group, d, *_ in cage["bars"]:
        counts[group, d] = counts.get((group, d), 0) + 1
    opt = cage["options"]
    counts["Estribo", opt["tie"]] = len(cage["stations"])
    for (group, d), n in counts.items():
        mm = cage["length"] - 2 * opt["cover"]
        if group == "Estribo":
            mm = 2 * (cage["width"] + cage["depth"] - 4 * opt["cover"] - 2 * d)
        total = mm * n / 1000
        yield group, d, n, mm / 1000, total, 7850 * pi * (d / 2000) ** 2 * total
