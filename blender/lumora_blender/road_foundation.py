"""Service-load screening of the bridge substructure. SI, kN and USD."""

import math
from .road_grade import check

BOUNDS = dict(
    width=(2, 60),
    lineLoad=(1, 10000),
    horizontal=(0, 1),
    retained=(0.5, 30),
    gamma=(10, 30),
    phi=(0, 50),
    surcharge=(0, 500),
    water=(0, 30),
    stress=(0.1, 30),
    bury=(0.1, 10),
    abutScour=(0, 50),
    skin=(0, 1500),
    tip=(0, 50000),
    lateral=(1, 10000),
    efficiency=(0.1, 1),
    bearingDepth=(0, 200),
    minLength=(1, 150),
    maxLength=(1, 150),
    minD=(0.3, 1.5),
    maxD=(0.3, 1.5),
    density=(1500, 4000),
    absorption=(0, 50),
    filter=(0.1, 25),
    maxRock=(0.05, 5),
    velocityFactor=(1, 3),
    minApron=(0.5, 100),
    concreteRate=(1, 100000),
    pileRate=(1, 100000),
    rockRate=(1, 100000),
    filterRate=(0, 10000),
)
DIAMETERS = (0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5)


def validate(r, fields):
    f = r["foundation"]
    check("search" in r, "Activa la comparación de puentes.")
    fields(f, BOUNDS)
    check(
        f["minLength"] <= f["maxLength"]
        and f["skin"] + f["tip"] > 0
        and any(f["minD"] <= d <= f["maxD"] for d in DIAMETERS),
        "Revisa longitudes, resistencia y diámetros del catálogo de pilotes.",
    )


def up(value, module):
    return math.ceil(value / module - 1e-9) * module


def approach(depth, q, dx, m, n, span, maxima):
    """Froehlich, vertical wall normal to approach. Integrate the blocked flow strips."""
    i = max(1, m // 2)
    for k, side in enumerate((-1, 1)):
        length = area = discharge = 0.0
        for j in range(n):
            width = min(dx, (j + 1) * dx - span / 2)
            if width <= 0:
                continue
            col = n + j if side == 1 else n - j - 1
            h = float(depth[i, col])
            flux = float(q[i, col])
            if h >= 0.05 and flux > 0:
                length += width
                area += h * width
                discharge += flux * width
        if area:
            h = area / length
            fr = discharge / area / math.sqrt(9.81 * h)
            maxima[k] = max(maxima[k], h * (1 + 2.27 * (length / h) ** 0.43 * fr**0.61))


def protection(f, row, velocity, depth):
    # Isbash screening under high turbulence, uniform blanket recessed below grade.
    v = velocity * f["velocityFactor"]
    stone = max(0.15, up(v * v / (2 * 9.81 * 0.86**2 * (f["density"] / 1000 - 1)), 0.05))
    thickness = up(2 * stone, 0.05)
    reach = up(max(f["minApron"], 2 * depth, 2 * row["diameter"] if row["offsets"] else 0), 0.25)
    area = row["span"] * (f["width"] + 2 * reach)
    return dict(
        velocity=v,
        stone=stone,
        thickness=thickness,
        reach=reach,
        area=area,
        rock=area * thickness,
        materialOK=f["density"] >= 2600 and f["absorption"] <= 2 and f["filter"] >= 2,
        available=stone <= f["maxRock"] + 1e-8,
        filter=f["filter"],
    )


def support(f, row, side, at, bed, soffit, scour, reaction, armor, lateral=None, gravity=None):
    width = f["width"]
    top = min(
        bed - max(scour, armor["thickness"] + f["filter"] / 1000) - f["bury"],
        soffit - (max(f["retained"], f["water"]) if side else 0.25),
    )
    height = soffit - top
    horizontal = reaction * f["horizontal"] if lateral is None else lateral
    moment = horizontal * height
    if side:
        ka = math.tan(math.radians(45 - f["phi"] / 2)) ** 2
        earth = 0.5 * ka * f["gamma"] * height**2 * width
        extra = ka * f["surcharge"] * height * width
        pressure = 0.5 * 9.81 * f["water"] ** 2 * width
        horizontal += earth + extra + pressure
        moment += earth * height / 3 + extra * height / 2 + pressure * f["water"] / 3
        stem = max(0.35, up(math.sqrt(6 * moment / (width * f["stress"] * 1000)), 0.05))
        stem += f.get("wallAdd", 0.0)
        volume = height * width * stem
        moment += reaction * (stem / 2 + f.get("seatEccentricity", 0))
    else:
        moment += reaction * f.get("splitEccentricity", 0)
        stem = row["diameter"]
        volume = math.pi * stem**2 / 4 * height
    best = None
    for d in DIAMETERS:
        if not f["minD"] <= d <= f["maxD"]:
            continue
        spacing = 3 * d
        edge = d / 2 + max(0.3, d / 4)
        capWidth = max(spacing + 2 * edge, stem + 0.6)
        capDepth = up(max(0.8, 1.25 * d), 0.1) + f.get("capAdd", 0.0)
        for cols in range(2, 9):
            capLength = max(width, spacing * (cols - 1) + 2 * edge)
            cap = capLength * capWidth * capDepth
            count = 2 * cols
            axial = reaction + 24 * (cap + volume)
            stabilizing = (reaction if gravity is None else gravity) + 14 * (cap + volume)
            overturn = moment + horizontal * capDepth
            peak = (axial + 2 * overturn / spacing) / count
            toe = math.pi * d * d / 4 * f["tip"]
            shaft = math.pi * d * f["skin"]
            required = max(0, peak / f["efficiency"] - toe)
            requiredDepth = f["bearingDepth"] - (bed - top + capDepth)
            length = min(
                f["maxLength"],
                up(max(f["minLength"], requiredDepth, required / shaft if shaft else f["minLength"]), 0.5),
            )
            competent = length + 1e-8 >= requiredDepth
            capacity = f["efficiency"] * (length * shaft + (toe if competent else 0))
            ratio = max(
                peak / max(capacity, 1e-9),
                horizontal / (count * f["efficiency"] * f["lateral"]),
                2 * overturn / (spacing * stabilizing),
                requiredDepth / length,
            )
            concrete = cap + (volume if side else 0)
            cost = concrete * f["concreteRate"] + length * count * d * d * f["pileRate"]
            key = (ratio > 1 + 1e-8, round(max(1.0, ratio), 6), round(cost, 4))
            if best is None or key < best[0]:
                best = (
                    key,
                    dict(
                        side=side,
                        at=at + side * stem / 2,
                        bed=bed,
                        scour=scour,
                        top=top,
                        height=height,
                        stem=stem,
                        reaction=reaction,
                        horizontal=horizontal,
                        moment=overturn,
                        capWidth=capWidth,
                        capLength=capLength,
                        capDepth=capDepth,
                        diameter=d,
                        count=count,
                        length=length,
                        toe=top - capDepth - length,
                        peak=peak,
                        capacity=capacity,
                        ratio=ratio,
                        competent=competent,
                        lateralRatio=horizontal / (count * f["efficiency"] * f["lateral"]),
                        overturnRatio=2 * overturn / (spacing * stabilizing),
                        concrete=concrete,
                        cost=cost,
                    ),
                )
    return best[1]


def size(r, row, outcomes, bed, deck, dx):
    f = r["foundation"]
    design = [a for a, c in zip(outcomes, r["cases"]) if c["design"]]
    armor = protection(f, row, max(a["speed"] for a in design), max(a["maxDepth"] for a in design))
    locations = [-row["span"] / 2, *row["offsets"], row["span"] / 2]
    supports = []
    sections = []
    for i, at in enumerate(locations):
        side = -1 if i == 0 else 1 if i == len(locations) - 1 else 0
        # Use the lowest level under the envelope of possible cap footprints.
        radius = max(2 * f["maxD"] + 0.3, 2.25 * f["maxD"], row["diameter"] / 2 + 0.3 if not side else 0.3)
        j0 = max(0, r["across"] + math.floor((at - radius) / dx))
        j1 = min(2 * r["across"], r["across"] + math.ceil((at + radius) / dx))
        level = float(bed[r["along"] - 1 : r["along"] + 1, j0:j1].min())
        scour = row["scour"]
        if side:
            scour = max(
                f["abutScour"],
                max(
                    a["abutment"][int(side > 0)] + a["sediment"]["erosion"] + r["search"]["degradation"]
                    for a in design
                ),
            )
        length = (locations[min(i + 1, len(locations) - 1)] - locations[max(0, i - 1)]) / 2
        if "structure" in r:
            sections.append((side, at, level, deck - r["beam"], scour, armor))
            continue
        supports.append(
            support(f, row, side, at, level, deck - r["beam"], scour, length * f["lineLoad"], armor)
        )
    if sections:
        from .road_structure import design as design_bridge

        supports = design_bridge(r, row, locations, sections)
    clear = all(
        b["at"] - a["at"] >= (a["capWidth"] + b["capWidth"]) / 2 + 0.15 - 1e-8
        for a, b in zip(supports, supports[1:])
    )
    ok = (
        clear and armor["available"] and armor["materialOK"] and all(a["ratio"] <= 1 + 1e-8 for a in supports)
    )
    cost = sum(a["cost"] for a in supports) + armor["rock"] * f["rockRate"] + armor["area"] * f["filterRate"]
    row.update(
        foundation=dict(
            width=f["width"],
            supports=supports,
            armor=armor,
            clear=clear,
            ok=ok,
            cost=cost,
            metres=sum(a["count"] * a["length"] for a in supports),
            concrete=sum(a["concrete"] for a in supports),
        ),
        cost=row["cost"] + cost,
    )
