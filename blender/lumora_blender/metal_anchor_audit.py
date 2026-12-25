"""Local checks for the reinforced trial. N, mm, MPa. Never a release gate.

Reference screens: NEC-SE-AC 7.5 component envelope, AISC 360-10 J2/J4,
ACI 318-14 chapters 17, 22, 23, 25. See docs/acero-espacial.md for
assumptions and omissions. Do not combine a synthetic bound across supports.
"""

from math import pi, sqrt
import numpy as np
from . import metal_jacket
from .metal_base import union_area
from .metal_pedestal import shift
from .metal_anchor_stm import face_loads
from .structural_loads import checked

DEFAULTS = dict(
    jacket=False,
    jacketSide=55.0,
    jacketHeight=900.0,
    hookReserve=0.0,
    cyclicRange=0.0,
    stretchLength=0.0,
    roughJoint=False,
    linkResistance=0.0,
)


def validate(o):
    for key, high in (
        ("hookReserve", 100),
        ("cyclicRange", 10000),
        ("stretchLength", 3000),
        ("linkResistance", 2000),
    ):
        checked(o.get(key, 0), key, 0, high)
    if type(o.get("jacket", False)) is not bool:
        raise ValueError("Selecciona el refuerzo del pie")
    if type(o.get("roughJoint", False)) is not bool:
        raise ValueError("Indica la preparación de la junta")


def cone(b, T, fc):
    """Loaded group union less the uncredited pocket, eccentric in both axes.
    Supplement the original group / isolated check, never reduce its ratio.
    """
    xy = np.array(b["centers"])
    side = b["cage"]["side"] / 2
    pocket = b["key"]["pocket"] / 2
    h = b["hef"]
    radius = 1.5 * h
    total = T.sum(1)
    masks = (T > 0) @ (1 << np.arange(len(xy)))
    area = np.zeros(len(T))
    ratio = np.zeros(len(T))
    for mask in np.unique(masks):
        if not mask:
            continue
        ids = masks == mask
        pts = xy[(mask & (1 << np.arange(len(xy)))) != 0]
        lo = np.maximum(-side, pts - radius)
        hi = np.minimum(side, pts + radius)
        left, right = np.maximum(-pocket, lo), np.minimum(pocket, hi)
        overlap = (right > left).all(1)
        net = union_area(lo, hi) - union_area(left[overlap], right[overlap])
        if net <= 0:
            raise ValueError("Proyección de cono sin superficie neta")
        area[ids] = net
        e = np.abs(T[ids] @ xy / total[ids, None] - pts.mean(0))
        edge = side - abs(pts).max()
        psi = np.prod(1 / (1 + e / radius), axis=1) * min(1, 0.7 + 0.3 * edge / radius)
        ratio[ids] = total[ids] / (0.70 * 0.75 * 10 * sqrt(fc) * h**1.5 * net / (9 * h * h) * psi)
    return ratio, area


def weld(F, col, b, side=0):
    """Bounding elastic stress on complete-penetration joints; no weld overmatch.
    Direct shear through web / flanges. Polar shear is a weld-group
    approximation, not the warping stress of an open I member.
    """
    d, w, tw, tf = col["section"][:4]
    web = (tw + 2 * side) * (d - 2 * tf)
    flanges = 2 * w * tf
    ix = (w * d**3 - (w - tw - 2 * side) * (d - 2 * tf) ** 3) / 12
    iy = (2 * tf * w**3 + (d - 2 * tf) * (tw**3 + w**3 - (w - 2 * side) ** 3)) / 12
    x, y = (1, 0) if col["web"] else (0, 1)
    p = np.abs(F)
    normal = p[:, 2] / (flanges + web) + p[:, 3 + x] * w / (2 * iy) + p[:, 3 + y] * d / (2 * ix)
    shear = np.hypot(p[:, x] / web, p[:, y] / flanges) + p[:, 5] * np.hypot(w, d) / (2 * (ix + iy))

    # Lower nominal values of special plate and parent metal. E70.
    def envelope(n, v):
        return np.maximum(
            np.hypot(n, sqrt(3) * v) / (0.9 * 220), n / (0.75 * 400) + v / (0.75 * 0.60 * min(400, 490))
        )

    k = b["key"]
    s = k["side"]
    inner = s - 2 * k["box"]["wall"] if "box" in k else 0
    inertia = (s**4 - inner**4) / 12
    bend = p[:, :2].sum(1) * k["arm"] * s / (2 * inertia)
    # Section of the exterior only, no diaphragms. Thin-wall closed cell
    # for the box, square Saint-Venant bound for a solid key.
    if inner:
        wall = (s - inner) / 2
        tau = p[:, :2].sum(1) / (2 * wall * inner) + p[:, 5] / (2 * (s - wall) ** 2 * wall)
    else:
        tau = 1.5 * p[:, :2].sum(1) / s**2 + 4.81 * p[:, 5] / s**3
    return envelope(normal, shear), envelope(bend, tau)


def interface(F, b, fc, rough):
    """ACI 22.9 screening of a clean joint, no credit for compression or U bars.
    Reserve steel for concurrent uplift and moment at the most stressed corner.
    Bound shear plus an in-plane couple, with a symmetric perimeter cage.
    """
    c = b["cage"]
    L = shift(F, c["depth"] + b["grout"] + b["thickness"])
    r = c["span"] / 2
    y = np.linspace(-r, r, c["stations"])
    inertia = (2 * np.sum(y * y) + 2 * (len(y) - 2) * r * r) * pi * c["diameter"] ** 2 / 4
    normal = np.maximum(0, -L[:, 0]) / c["area"] + abs(L[:, 1:]).sum(1) * r / inertia
    mu = 1.0 if rough else 0.6
    v = np.linalg.norm(F[:, :2], axis=1) + abs(F[:, 5]) / r
    limit = min(0.2 * fc, 3.3 + 0.08 * fc, 11) if rough else min(0.2 * fc, 5.5)
    capacity = 0.75 * c["area"] * min(c["fy"], 420)
    steel = normal * c["area"] / capacity + v / (capacity * mu)
    return steel, v / (0.75 * limit * c["side"] ** 2), v


def review(col, b, hp, F, T, labels, o):
    validate(o)
    k = b["key"]
    fc = o["fc"]
    n = len(F)
    if (
        not n
        or F.shape != (n, 6)
        or T.shape != (n, b["count"])
        or len(labels) != n
        or not np.isfinite(F).all()
        or not np.isfinite(T).all()
        or np.any(T < 0)
    ):
        raise ValueError("Acciones de anclaje inválidas")
    rows = []

    def add(group, name, ratio, case=None):
        values = np.asarray(ratio, dtype=float)
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Control de apoyo inválido")
        i = int(values.argmax())
        rows.append(dict(group=group, name=name, ratio=float(values.max()), case=case or labels[i]))
        return i

    raw, areas = cone(b, T, fc)
    j = add("Hormigón", "Cono neto con cajeado", raw)
    _, _, faces = face_loads(F, k["side"])
    # Same conservative edge proxy as the scalar screen, resolved into
    # four faces. No resistance shared between opposite edges.
    edge = faces.sum(2) / k["breakout"]
    side = int(edge.max(0).argmax())
    add("Hormigón", "Borde más solicitado " + ("+X", "+Y", "-X", "-Y")[side], edge[:, side])
    pull = T.max(1) / (0.7 * 0.75 * 8 * fc * pi / 4 * (b["transfer"]["head"] ** 2 - b["diameter"] ** 2))
    add("Hormigón", "Extracción de cabeza", pull)
    add("Hormigón", "T + V sin refuerzo · neto", np.maximum(raw, pull) + edge.sum(1))
    # Range between static extrema is a demand envelope, not a cycle count.
    bar = int(np.ptp(T, axis=0).argmax())
    forces = T[:, bar]
    delta = float(np.ptp(forces))
    pair = labels[int(forces.argmin())] + " / " + labels[int(forces.argmax())]
    gap = hp["upper"] - hp["hook"]
    reserve = o.get("hookReserve", 0)
    add("Anclaje", "Desarrollo superior de U", (hp["hook"] + reserve) / hp["upper"], "Geometría")
    add("Anclaje", "Fluencia de la rosca", T.max(1) / (0.9 * 379 * b["area"]))
    missing = []
    if o.get("cyclicRange"):
        add("Anclaje", "Rango cíclico por perno", delta / (1000 * o["cyclicRange"]), pair)
    else:
        missing.append("Falta rango cíclico de diseño documentado por perno.")
    if o.get("stretchLength"):
        if o["stretchLength"] > b["hef"] + b["grout"] + b["thickness"]:
            missing.append("Longitud libre incompatible con la geometría del perno.")
        else:
            add(
                "Anclaje",
                "Longitud libre · vía dúctil 8d",
                8 * b["diameter"] / o["stretchLength"],
                "Geometría",
            )
    else:
        missing.append("Falta longitud libre para evaluar la vía dúctil de 8d.")
    # Two working legs per closed hoop. This is the design strength
    # required at each closure if it carries the full steel-leg force.
    tie = b["transfer"]["links"]
    legs = 2 * tie["rows"] * len(tie["spans"])
    from .metal_key_fan import demand as tie_demand

    demand = tie_demand(F, k, tie, faces.sum((1, 2)))
    leg = float(demand.max() / legs)
    tension = np.maximum(pull, T.max(1) / (2 * hp["capacity"]))
    minimum = None
    if (tension < 1).all():
        need = demand / (1 - tension)
        if need.max() <= tie["capacity"] and (faces.sum((1, 2)) / (1 - tension)).max() <= k["bearing"]:
            minimum = float(need.max() / legs / 1000)
    if minimum is None:
        missing.append("El cierre por sí solo no resuelve T + V. Cambiar la geometría de transferencia.")
    if o.get("linkResistance"):
        limit = min(tie["capacity"], legs * o["linkResistance"] * 1000)
        if tie.get("fan"):
            add("Anclaje", "T + V de contacto en llave", tension + faces.sum((1, 2)) / k["bearing"])
        else:
            limit = min(limit, k["bearing"])
        add("Anclaje", "T + V con cierres ensayados", tension + demand / limit)
    else:
        missing.append("Falta resistencia de diseño del cierre de cada rama del cerco.")
    column, key = weld(F, col, b)
    jacket = col.get("jacket")
    detail = None
    if jacket:
        root, _ = weld(F, col, b, jacket["side"])
        seam, capacity = metal_jacket.seams(F, col, jacket)

        def peak(values):
            return dict(ratio=float(values.max()), case=labels[int(values.argmax())])

        detail = dict(**jacket, bare=peak(column), root=peak(root), seam=peak(seam), capacity=capacity)
        add("Soldadura", "CJP pie reforzado a placa", root)
        add("Soldadura", "CJP longitudinal de chapa", seam)

    else:
        add("Soldadura", "CJP columna a placa", column)
    add("Soldadura", "CJP llave a placa", key)
    # Compare a fully developed pair of side plates. Never replace the
    # failing bare section or silently add stiffness/mass to this model.
    option = None
    if not jacket and column.max() > 1:
        d, w, tw, tf = col["section"][:4]
        for side in (10, 12, 16, 20, 25, 32, 40, 45, 50, 60, 70, 80):
            if 2 * side + tw >= w:
                break
            trial, _ = weld(F, col, b, side)
            if trial.max() <= 1:
                option = dict(
                    side=side,
                    ratio=float(trial.max()),
                    case=labels[int(trial.argmax())],
                    kgPerM=2 * side * (d - 2 * tf) * 0.00785,
                )
                break
    steel, concrete, v = interface(F, b, fc, o.get("roughJoint", False))
    add("Junta", "Acero · tracción y fricción", steel)
    add("Junta", "Límite del hormigón", concrete)
    return dict(
        jacket=detail,
        minimumKN=minimum,
        freeLength=8 * b["diameter"],
        legKN=leg / 1000,
        option=option,
        rows=rows,
        missing=missing,
        netArea=float(areas[j]),
        margin=gap,
        reserve=reserve,
        rod=bar + 1,
        rodBounds=[[float(c.min() / 1000), float(c.max() / 1000)] for c in T.T],
        rangeKN=delta / 1000,
        rangeMPa=delta / b["area"],
        rangeCase=pair,
        lowKN=float(forces.min() / 1000),
        highKN=float(forces.max() / 1000),
        jointKN=float(v.max() / 1000),
        mu=1.0 if o.get("roughJoint") else 0.6,
        cases=n,
        synthetic=sum(q.startswith("NEC 7.5") for q in labels),
        required=max(hp["embed"], b["cage"]["ld"]) + 180,
        evidence=[
            "Justificar cono y borde con refuerzo desarrollado a ambos lados de la fisura.",
            "Verificar ductilidad, inversiones, adherencia, cierres y tolerancias con ensayos.",
            "Confirmar acceso, metal base, diafragmas, procedimiento CJP e inspección.",
            "Verificar la región D hasta el armado de cimentación y el suelo.",
        ],
    )


def finish(b, shared):
    """Only use a selected, valid foundation. h of a shared system is in m."""
    a = b["transfer"]["audit"]
    pad = b["foundation"]["pad"]
    depth = None
    target = "Zapata"
    if shared is not None:
        target = "Conjunta"
        if shared["selected"] is not None and not shared["error"]:
            choice = shared["alternatives"][shared["selected"]]
            if not choice["error"] and any(b["name"] in group["names"] for group in choice["groups"]):
                depth = 1000 * choice["h"]
    elif not pad.get("error"):
        depth = pad.get("thickness")
    a.update(target=target, available=depth)
    if depth and np.isfinite(depth) and depth > 0:
        a["rows"].append(
            dict(group="Junta", name="Desarrollo en cimentación", case=target, ratio=a["required"] / depth)
        )
    else:
        a["missing"].append("Sin espesor de cimentación admisible para verificar desarrollo.")
