"""Geometric audit of a proposed alternative load path. N, mm, MPa.
The crack surfaces below are hypotheses for screening, not measured cracks.
Never add reinforced resistance to unreinforced concrete breakout strength.
"""

from math import ceil, cos, pi, sin, sqrt

import numpy as np

from .metal_anchor_stm import face_loads


def crossings(b, hp, T, reserve):
    """Intersect each actual leg with the union of the active 1:1.5 cones.
    One leg belongs to one head, even in a region of overlapping cones.
    """
    xy = np.asarray(b["centers"])
    owners = np.repeat([p["anchor"] - 1 for p in hp["pins"]], 2)
    legs = np.asarray([v for p in hp["pins"] for v in p["legs"]])
    if (
        len(xy) != T.shape[1]
        or np.any(owners < 0)
        or np.any(owners >= len(xy))
        or len(legs) != len(owners)
        or np.any(np.bincount(owners, minlength=len(xy)) != 4)
        or len(np.unique(legs, axis=0)) != len(legs)
    ):
        raise ValueError("Se necesitan cuatro ramas distintas por cabeza.")
    distance = np.linalg.norm(legs[:, None] - xy, axis=2)
    z = b["hef"] - distance / 1.5
    mask, inverse = np.unique(T > 0, axis=0, return_inverse=True)
    depth = np.array([z[:, active].max(1) if active.any() else np.zeros(len(legs)) for active in mask])
    depths = depth[inverse.reshape(-1)]
    active = T[:, owners] > 0
    own = distance[np.arange(len(legs)), owners]
    upper = depths - b["cage"]["cover"]
    lower = hp["end"] - depths
    valid = (
        (own <= b["hef"] / 2)
        & (depths > hp["crown"] + hp["radius"])
        & (upper >= hp["hook"] + reserve)
        & (lower >= hp["ld"])
    )
    counts = np.stack([valid[:, owners == i].sum(1) for i in range(len(xy))], axis=1)
    # For paired U bars do not redistribute to the surviving eccentric legs.
    missed = np.any((T > 0) & (counts < 4), axis=1)
    d = depths[active]
    return dict(
        legs=len(legs),
        missed=int(missed.sum()),
        critical=int(missed.argmax()),
        low=float(d.min()) if d.size else None,
        high=float(d.max()) if d.size else None,
        upper=float(upper[active].min()) if d.size else None,
        lower=float(lower[active].min()) if d.size else None,
        hook=hp["hook"] + reserve,
        ld=hp["ld"],
    )


def edge_path(face, half, radius):
    """Side boundary y = face + 1.5*(x-face), one half of a rounded hoop.
    Resolve the tangent at the crossing. Measure front return to mid-face
    and back leg to the start of the opposite bend, without counting it twice.
    """
    if half <= face or half <= radius or radius <= 0:
        raise ValueError("Cerco incompatible con la abertura de la llave.")
    c = half - radius
    x = face + (half - face) / 1.5
    if x <= c:
        return 1.0, c + pi * radius / 2 + c - x, c + x
    # x=c+R cos(t), y=c+R sin(t). The signed gap increases on [0,pi/2].
    lo, hi = 0.0, pi / 2
    for _ in range(45):
        t = (lo + hi) / 2
        if c + radius * sin(t) > face + 1.5 * (c + radius * cos(t) - face):
            hi = t
        else:
            lo = t
    return sin(lo), c + radius * lo, 2 * c + radius * (pi / 2 - hi)


def review(b, hp, F, T, labels, o):
    t = b["transfer"]
    k = b["key"]
    links = t["links"]
    fc = o["fc"]
    fy = min(b["cage"]["fy"], 420)
    leg = crossings(b, hp, T, o.get("hookReserve", 0))
    issues = []
    if leg["missed"]:
        issues.append("Horquillas sin desarrollo o sin cruce eficaz · " + labels[leg["critical"]])
    # Deep heads near a side face need a separate side-face blowout check.
    ca = b["cage"]["side"] / 2 - abs(np.asarray(b["centers"])).max(1)
    if np.any((T.max(0) > 0) & (b["hef"] > 2.5 * ca)):
        issues.append("Verificar desprendimiento lateral de cabezas próximas al borde.")
    db = links["diameter"]
    hook = ceil(max(150, 8 * db, 0.24 * fy * db / sqrt(fc)))
    pitch = min([links["pitch"]] + [abs(y - x) / 2 for x, y in zip(links["spans"], links["spans"][1:])])
    top = links.get("castingFactor", 1)
    ld = ceil(max(300, top * fy * db / (1.1 * sqrt(fc) * min(2.5, pitch / (2 * db)))))
    strength = min(0.75 * fy * pi * db**2 / 4, o.get("linkResistance", 0) * 1000)
    if not strength:
        issues.append("Falta resistencia de diseño del cierre.")
    rings = []
    for span in links["spans"]:
        proj, front, back = edge_path(k["pocket"] / 2, span / 2, links["bend"])
        # A closed return must be developed on each side. Credit a hook
        # only if the return still has its complete 90-degree bend.
        developed = front >= hook and proj == 1 and back >= ld
        rows = sum(0 < links["first"] + j * links["pitch"] < k["height"] for j in range(links["rows"]))
        rings.append(
            dict(span=span, projection=proj, front=front, back=back, rows=rows, developed=developed)
        )
    # Upper bound even with perfectly anchored returns, and a second result
    # with only geometrically qualified rings. Both are diagnostic only.
    paths = sum(r["projection"] * r["rows"] for r in rings)
    eligible = sum(r["projection"] * r["rows"] for r in rings if r["developed"])
    face_rows = eligible
    if eligible < paths:
        issues.append("Justificar el retorno y el anclaje del cerco de llave en ambos lados de la cuña.")
    demand = face_loads(F, k["side"])[2].sum((1, 2))
    if links.get("fan"):
        from .metal_key_fan import demand as tie_demand

        # All layers participate in the explicit resultant chord. Keep
        # the separate cutoff at the bottom of the key for the face-only check.
        demand = tie_demand(F, k, links, demand)
        paths = links["rows"] * len(rings)
        eligible = links["rows"] * sum(r["developed"] for r in rings)
    pull = 0.7 * 0.75 * 8 * fc * pi / 4 * (t["head"] ** 2 - b["diameter"] ** 2)
    axial = T.max(1) / min(pull, 2 * hp["capacity"])
    rows = []

    def add(name, values):
        j = int(np.argmax(values))
        if not np.isfinite(values).all() or np.min(values) < 0:
            raise ValueError("Control de rotura inválido")
        rows.append(dict(name=name, ratio=float(values[j]), case=labels[j]))
        if values[j] > 1:
            issues.append(name + " · " + labels[j])

    add("Cabezas y pares de U", axial)
    if leg["low"] is not None and not leg["missed"]:
        add("Desarrollo superior", [leg["hook"] / leg["upper"]])
        add("Desarrollo inferior", [leg["ld"] / leg["lower"]])
        for row in rows[-2:]:
            row["case"] = "Geometría de cruce"
    bearing = k["bearing"]
    reference = {}
    if links.get("fan"):
        absolute = face_loads(F, k["side"])[2].sum((1, 2))
        face_capacity = min(2 * face_rows * strength, bearing)
        reference["faceOnly"] = float(np.max(axial + absolute / face_capacity)) if face_capacity else None
        add("T + V de contacto en llave", axial + absolute / bearing)
        bearing = links["capacity"]
    if strength and paths:
        add("T + V · límite con retornos ideales", axial + demand / min(2 * paths * strength, bearing))
        if eligible:
            add("T + V · retornos disponibles", axial + demand / min(2 * eligible * strength, bearing))
        elif demand.max() > 0:
            issues.append("Sin cerco con anclaje verificable para el cortante de la llave.")
    return dict(
        rows=rows,
        issues=issues,
        leg=leg,
        rings=rings,
        **reference,
        hook=hook,
        ld=ld,
        cases=len(labels),
        peak=max(row["ratio"] for row in rows),
    )


def return_space(base):
    """Necessary span of one link, holding pitch, development and bend fixed.

    In edge_path's straight branch x=(2h+face)/3. Invert the three
    inequalities for a full return, front hook, and back development.
    The innermost hairpin limits the outer sleeve just as in links().
    """
    study = base["transfer"].get("breakout")
    inside = base.get("foundation", {}).get("hairpins", {}).get("inside")
    if not study or inside is None or all(r["developed"] for r in study["rings"]):
        return
    links = base["transfer"]["links"]
    radius = links["bend"]
    face = base["key"]["pocket"] / 2
    minimum = max(
        face + 3 * radius,
        (3 * (study["hook"] + (2 - pi / 2) * radius) + face) / 4,
        (3 * (study["ld"] + radius) - face) / 5,
    )
    if links.get("fan"):
        return None
    if links.get("external"):
        # The nearest obstruction is now the supplementary U cage.
        cage = base["transfer"].get("pedestalSTM", {})
        if "offset" not in cage:
            return
        inside = cage["offset"] - cage["db"] / 2
    limit = 2 * (inside - max(25, links["diameter"])) - links["sleeve"]["od"]
    return dict(required=ceil(2 * minimum), available=max(0, int(limit)))
