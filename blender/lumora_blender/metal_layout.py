"""Explicit steel support geometry. Input mm, N, MPa. Results in kN and m.
The model is a separate load-path study. It does not inherit the resistance
or detailing approvals of the automatic, symmetric pedestal search.
"""

from math import pi, sqrt
import numpy as np
from . import metal_node_cage, metal_hoop_detail, metal_edge_route
from . import metal_base as plate, metal_collective as group, metal_pile_stm as truss
from . import metal_space as space, metal_peac, metal_member
from . import metal_layout_breakout as breakout, metal_layout_seismic as seismic
from .structural_loads import checked
from . import metal_layout_proof as proof, metal_cap_faces as faces


def reference(bars):
    nodes, fixed = space.topology(bars)
    xy = np.array([nodes[i][:2] for i in fixed], float)
    origin = (xy.max(0) + xy.min(0)) / 2
    columns = {tuple(b["a"]): b for b in bars if b["kind"] == "COLUMN"}
    points = {}
    for i, p in zip(fixed, xy - origin):
        b = columns.get(nodes[i])
        if not b:
            raise ValueError("Falta una columna al pie del pórtico")
        d, w = b["section"][:2]
        points[b["name"]] = dict(xy=p.tolist(), section=[w, d] if b["web"] else [d, w])
    return points


def template(bars, o):
    """Starting coordinates only. The user must confirm the actual layout."""
    points = reference(bars)
    span = np.ptp([s["xy"] for s in points.values()], axis=0)
    d = o["pileD"]
    supports = {}
    for name, row in points.items():
        a, b = [max(600, v + 340) for v in row["section"]]
        x, y = a / 2 - 75, b / 2 - 75
        supports[name] = dict(
            size=[max(o["pedestal"], a + 200), max(o["pedestal"], b + 200)],
            offset=[0, 0],
            plate=[a, b],
            anchors=[[u * x, v * y] for u, v in plate.SIGNS.tolist()],
            keys=[[0, 0, 140, 140, 160]],
        )
    edge = max(3 * d / 2, o["pedestal"] / 2 + 150)
    half = span / 2 + edge
    pitch = np.maximum(span / 2, 1.5 * d)
    half = np.maximum(half, pitch + d / 2 + 200)
    return dict(
        supports=supports,
        depth=o["depth"],
        thickness=40,
        diameter=25.4,
        area=390,
        embed=min(400, o["depth"] - 120),
        cap=[0, 0, *(half * 2).tolist(), o["footMaxH"]],
        piles=(plate.SIGNS * pitch).tolist(),
    )


def vector(value, n, label):
    if not isinstance(value, list) or len(value) != n:
        raise ValueError(label + " · faltan dimensiones o coordenadas")
    return np.array([checked(v, label, -1000000, 1000000) for v in value], float)


def points(rows, label, minimum, maximum, n=2):
    if not isinstance(rows, list) or not minimum <= len(rows) <= maximum:
        raise ValueError(f"{label} · indicar de {minimum} a {maximum}")
    return np.array([vector(row, n, label) for row in rows])


def separation(xy):
    dist = np.linalg.norm(xy[:, None] - xy[None, :], axis=2)
    np.fill_diagonal(dist, np.inf)
    return dist.min()


def validate(layout, ref, o):
    if not isinstance(layout, dict) or set(layout) - {
        "pileDiameter",
        "denseRings",
        "pairedPins",
        "nodeCages",
        "seismicClosures",
        "coordination",
        "edgeDesign",
        "directFan",
        "tieRoute",
        "collectors",
        "tuning",
        "pathway",
        "shaft",
        "angleGoal",
        "joint",
        "surface",
        "embedded",
        "capFrame",
        "pileTie",
        "jacketFit",
        "contactMesh",
        "ribPlan",
        "breakout",
    } != {
        "supports",
        "depth",
        "thickness",
        "diameter",
        "area",
        "embed",
        "cap",
        "piles",
    }:
        raise ValueError("Formato de geometría incompleto")
    if type(layout.get("pairedPins", False)) is not bool:
        raise ValueError("Modo de horquillas inválido")
    if type(layout.get("denseRings", False)) is not bool:
        raise ValueError("Modo de cercos inválido")
    supports = layout["supports"]
    if not isinstance(supports, dict) or set(supports) != set(ref):
        raise ValueError("La lista de apoyos debe coincidir con las columnas del modelo")
    checked(o["fc"], "Hormigón", 17, 55)
    checked(o["cageFy"], "Acero", 280, 420)
    checked(o["grout"], "Mortero", 0, 75)
    checked(o["cover"], "Recubrimiento", 40, 100)
    checked(layout["thickness"], "Placa", 12, 350)
    H = checked(layout["depth"], "Altura del pedestal", 250, o["depthLimit"])
    d = checked(layout["diameter"], "Diámetro del anclaje", 12, 80)
    checked(layout["area"], "Área resistente de la rosca", 1, pi * d * d / 4)
    checked(layout["embed"], "Anclaje efectivo", 6 * d, H - d - 75)
    cap = vector(layout["cap"], 5, "Encepado")
    checked(layout["cap"][4], "Espesor del encepado", 300, o["footMaxH"])
    breakout.validate(layout, o)
    metal_node_cage.validate(layout)
    metal_hoop_detail.validate(layout)
    metal_edge_route.validate(layout)
    if np.any(cap[2:4] <= 0):
        raise ValueError("Dimensiones de encepado no positivas")
    D = checked(layout.get("pileDiameter", o["pileD"]), "Diámetro de pilote", 350, 2000)
    piles = points(layout["piles"], "Pilotes", 3, 80)
    if len(piles) + 4 * len(ref) + 1 > 240:
        raise ValueError("Más de 240 nudos en el encepado")
    if separation(piles) < D or np.any(abs(piles - cap[:2]) + D / 2 + 75 > cap[2:4] / 2):
        raise ValueError("Pilotes superpuestos o fuera del encepado con su recubrimiento")
    if np.linalg.cond(np.cov(piles.T)) > 1.0e9:
        raise ValueError("Pilotes alineados o grupo inestable")
    placed = []
    for name in ref:
        s = supports[name]
        if not isinstance(s, dict) or set(s) != {"size", "offset", "plate", "anchors", "keys"}:
            raise ValueError(name + " · formato de pedestal inválido")
        size = vector(s["size"], 2, name)
        offset = vector(s["offset"], 2, name)
        width = vector(s["plate"], 2, name)
        xy = np.add(ref[name]["xy"], offset)
        if np.any(size < 350) or np.any(size > o["pedestalLimit"]):
            raise ValueError(name + " · dimensiones del pedestal fuera del límite del proyecto")
        if np.any(abs(xy - cap[:2]) + size / 2 > cap[2:4] / 2):
            raise ValueError(name + " · pedestal fuera del encepado")
        if any(np.all(abs(xy - pos) < (size + other) / 2) for pos, other in placed):
            raise ValueError(name + " · pedestales superpuestos")
        placed.append((xy, size))
        if np.any(abs(offset) + width / 2 > size / 2) or np.any(
            width < np.asarray(ref[name]["section"]) + 40
        ):
            raise ValueError(name + " · revisar apoyo de placa y sección de columna")
        bolts = points(s["anchors"], name + " · anclajes", 3, 32)
        if (
            separation(bolts) < 3 * d
            or np.linalg.cond(np.cov(bolts.T)) > 1.0e9
            or np.any(abs(bolts) + 2 * d > width / 2)
            or np.any(abs(bolts - offset) + max(o["cover"] + d, 2 * d) > size / 2)
            or np.any(np.all(abs(bolts) < np.array(ref[name]["section"]) / 2 + d, axis=1))
        ):
            raise ValueError(name + " · anclajes alineados, muy próximos o sin espacio libre")
        if "breakout" in layout:
            radius = breakout.head(layout) / 2
            if separation(bolts) < 2 * radius + 25 or np.any(
                abs(bolts - offset) + radius + o["cover"] > size / 2
            ):
                raise ValueError(name + " · separación o recubrimiento de cabezas insuficiente")
            if layout["breakout"]["mode"] == "CAP" and np.any(
                abs(bolts + xy - offset - cap[:2]) + radius + max(75, o["cover"]) > cap[2:4] / 2
            ):
                raise ValueError(name + " · cabeza fuera del encepado")
        prior = []
        for key in points(s["keys"], name + " · llaves", 1, 8, 5):
            center = key[:2]
            pocket = key[2:4] / 2 + 25
            if (
                np.any(key[2:] < 40)
                or key[4] + 75 > H
                or np.any(abs(center) + pocket > width / 2)
                or np.any(abs(center - offset) + pocket + o["cover"] > size / 2)
                or np.any(
                    np.all(
                        abs(bolts - center)
                        < pocket + max(d, breakout.head(layout) / 2 + 25 if "breakout" in layout else d),
                        axis=1,
                    )
                )
                or any(np.all(abs(center - p) < pocket + other) for p, other in prior)
            ):
                raise ValueError(name + " · revisar cajeados, bordes y separación de llaves y anclajes")
            prior.append((center, pocket))
    if (
        "pathway" in layout
        or "shaft" in layout
        or "angleGoal" in layout
        or "joint" in layout
        or "ribPlan" in layout
        or "contactMesh" in layout
        or "jacketFit" in layout
        or "pileTie" in layout
        or "capFrame" in layout
        or "embedded" in layout
        or "surface" in layout
    ):
        from . import metal_reinforced_path

        metal_reinforced_path.validate(layout)
    if "tuning" in layout:
        from . import metal_collector_fit

        metal_collector_fit.validate(layout)
    if "collectors" in layout:
        from . import metal_collectors

        metal_collectors.validate(layout)
    if "tieRoute" in layout:
        from . import metal_deviated_ties

        if "directFan" not in layout or layout["tieRoute"] not in tuple(metal_deviated_ties.ROUTES):
            raise ValueError("Elige un trazado de tirantes con transferencia directa.")
    if "directFan" in layout:
        from . import metal_direct_stm

        metal_direct_stm.validate(layout)
    if (
        layout.get("breakout", {}).get("mode") == "CAP"
        and len(piles) + 4 * len(ref) + 1 + sum(len(s["anchors"]) for s in supports.values()) > 240
    ):
        raise ValueError("Más de 240 nudos incluidas las cabezas embebidas")


def key_actions(F, keys, bolts):
    """Rigid keys, directional spring weights proportional to projected area.
    A single key has no torsional stiffness. The rods take its residual couple.
    """
    if len(keys) == 1:
        shear = F[:, None, :2]
        torque = F[:, 5] - keys[0, 0] * F[:, 1] + keys[0, 1] * F[:, 0]
        rods = group.rigid_shear(bolts, np.zeros_like(F[:, :2]), torque)
    else:
        weights = keys[:, [3, 2]] * keys[:, 4:5]
        shear = group.rigid_shear(keys[:, :2], F[:, :2], F[:, 5], weights)
        rods = np.zeros((len(F), len(bolts), 2))
    return shear, rods


def envelope(values, labels, key="ratio"):
    i = int(np.argmax(values))
    if not np.isfinite(values).all():
        raise ValueError("Demanda no finita")
    return {key: float(values[i]), "case": labels[i]}


def field(nodes, external, upper, labels, fy, fc, pick=None, review_nodes=False):
    """Equal EA truss. No credit for reinforcement or nodal confinement.
    Link each node to its eight nearest neighbours per set.
    """
    xyz = nodes / 1000
    links = []
    for i, p in enumerate(xyz):
        for start, end in ((0, upper), (upper, len(xyz))):
            candidates = np.arange(start, end)
            candidates = candidates[candidates != i]
            near = np.argsort(np.linalg.norm(xyz[candidates] - p, axis=1), kind="stable")[:8]
            links.extend((min(i, int(j)), max(i, int(j))) for j in candidates[near])
    pairs = np.array(sorted(set(links)), int)
    try:
        forces, axis, error = truss.resolve(xyz, pairs, external / 1000)
    except np.linalg.LinAlgError as exc:
        raise ValueError("No se pudo resolver el campo de fuerzas.") from exc
    peak = np.abs(forces).max(1)
    critical = int(np.argmax(peak)) if pick is None else pick
    angle = np.degrees(np.arcsin(np.clip(abs(axis[:, 2]), 0, 1)))
    active = abs(forces[critical]) > 1e-7
    tension = np.maximum(forces, 0)
    compression = np.maximum(-forces, 0)
    # Maximum concurrent projection of tensile links across any plane
    # normal to each axis. Sweep link endpoints, never sum unrelated maxima.
    transfer = []
    for k in range(3):
        stations, idx = np.unique(nodes[:, k], return_inverse=True)
        u, v = idx[pairs].T
        flow = np.zeros((len(stations), len(labels)))
        projected = (tension * abs(axis[:, k])).T
        np.add.at(flow, np.minimum(u, v), projected)
        np.add.at(flow, np.maximum(u, v), -projected)
        transfer.append(float(np.cumsum(flow, axis=0).max() * 1000 / (0.75 * fy)))
    return dict(
        **(
            dict(
                nodeForces=proof.node_forces(pairs, compression, external, labels),
                nodeBalance=faces.balance(pairs, forces, axis, external, labels),
                nodeSections=faces.directions(pairs, compression, axis, external, labels),
            )
            if review_nodes
            else {}
        ),
        transferMM2=transfer,
        case=labels[critical],
        residualKN=float(error.max()),
        nodes=xyz.tolist(),
        loads=(external[critical] / 1000).tolist(),
        bars=[
            dict(i=int(i), j=int(j), kN=float(v))
            for (i, j), v in zip(pairs[active], forces[critical, active])
        ],
        shallow=int(np.sum((angle > 1e-6) & (angle < 25) & (np.abs(forces).max(0) > 1e-7))),
        tieArea=float(tension.max() * 1000 / (0.75 * fy)),
        strutArea=float(compression.max() * 1000 / (0.75 * 0.85 * 0.4 * fc)),
        compressionKN=float(compression.max()),
        tensionKN=float(tension.max()),
    )


def support(F, labels, s, layout, o, section, path=None, origin=None):
    """Column datum at the top of the plate. Transfer the actual moment
    of every horizontal load before solving compression-only contact.
    """
    d, area, embed = layout["diameter"], layout["area"], layout["embed"]
    H = layout["depth"]
    seat = layout["thickness"] + o["grout"]
    fc = o["fc"]
    fy, fu = metal_member.GRADES[o["grade"]]
    width = np.array(s["plate"])
    offset = np.array(s["offset"])
    size = np.array(s["size"])
    bolts = np.array(s["anchors"], float)
    keys = np.array(s["keys"], float)
    V, S = key_actions(F, keys, bolts)
    moment = F[:, 2:5].copy()
    lever = keys[:, 4] / 2 + seat
    moment[:, 1] -= V[:, :, 1] @ lever
    moment[:, 2] += V[:, :, 0] @ lever
    k = metal_member.E * area / breakout.depth(layout) * min(width) / (4700 * sqrt(fc))
    holes = [(x, y, w + 50, b + 50) for x, y, w, b, h in keys]
    try:
        q, T, xy, N = plate.contact(*width, bolts, moment, k, openings=holes, return_cells=True)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Contacto inestable. Revisa placa, anclajes y cajeados.") from exc
    cone, edge, pry = plate.concrete(
        fc,
        size,
        H,
        bolts - offset,
        d,
        embed,
        T,
        openings=[(x - offset[0], y - offset[1], w, b) for x, y, w, b in holes],
    )
    shear = np.linalg.norm(S, axis=2)
    gross = pi * d * d / 4
    ft = min(0.75 * 0.75 * 517 * gross, 0.75 * 517 * area)
    fv = min(0.75 * 0.45 * 517 * gross, 0.65 * 0.6 * 517 * area)
    pull = T.max(1) / (0.70 * 0.75 * 8 * fc * (1.6**2 - 1) * gross)
    depth, breadth = section
    m = max((width[0] - 0.95 * depth) / 2, (width[1] - 0.8 * breadth) / 2, 0.25 * sqrt(depth * breadth))
    edge_plate = np.min(width / 2 - abs(bolts))
    strip = min(2 * edge_plate, separation(bolts)) - np.ceil(d + 6)
    thickness = layout["thickness"]
    checks = {
        "Placa · flexión": 4 * (q * m * m / 2 + T.max(1) * m / strip) / (0.9 * fy * thickness**2),
        "Placa · borde": shear.max(1)
        / (0.75 * fu * thickness * min(1.2 * (edge_plate - np.ceil(d + 6) / 2), 2.4 * d)),
        "Contacto de placa": q / (0.65 * 0.85 * fc),
        "Pernos · tracción y corte": (T / ft + shear / fv).max(1),
        "Hormigón · cono y extracción": np.maximum(cone, pull),
    }
    edge_ratio = shear.sum(1) / min(edge, pry)
    items = []
    for i, (x, y, w, b, h) in enumerate(keys):
        v = abs(V[:, i])
        bearing = (v[:, 0] / b + v[:, 1] / w) / h
        stress = 6 * (o["grout"] + h / 2) * (v[:, 0] / (b * w * w) + v[:, 1] / (w * b * b))
        tau = 1.5 * np.linalg.norm(v, axis=1) / (w * b)
        prefix = f"Llave {i + 1} · "
        checks[prefix + "apoyo"] = bearing / (0.65 * 0.85 * fc)
        checks[prefix + "acero"] = np.hypot(stress, sqrt(3) * tau) / (0.9 * fy)
        checks[prefix + "CJP"] = stress / (0.75 * min(490, fu)) + tau / (0.75 * 0.6 * min(490, fu))
        gap = size / 2 - abs(keys[i, :2] - offset) - keys[i, 2:4] / 2 - 25
        projected = np.minimum(H - h, 1.5 * gap) * np.minimum(size[::-1], 3 * gap)
        resistance = 0.70 * 0.75 * 0.9 * 3.7 * sqrt(fc) * gap**1.5 * projected / (4.5 * gap**2)
        edge_ratio += (v / resistance).sum(1)
        items.append(
            dict(
                xKN=envelope(v[:, 0] / 1000, labels, "value"),
                yKN=envelope(v[:, 1] / 1000, labels, "value"),
            )
        )
    axial = np.maximum(cone, pull)
    interaction = axial + edge_ratio
    checks["Hormigón · interacción y borde"] = interaction
    # For this *unreinforced* edge model each projection factor <= 1,
    # gap <= B_limit/2, and sum_i ||V_i||_1 >= ||V||_1. This bound holds
    # for any number of keys and anchor positions under the same reactions.
    direct = abs(F[:, :2]).sum(1)
    upper = 0.70 * 0.75 * 0.9 * 3.7 * sqrt(fc) * (o["pedestalLimit"] / 2) ** 1.5
    j = int(interaction.argmax())
    transfer = dict(
        keyResultantsKN=[
            envelope(np.linalg.norm(v, axis=1) / 1000, labels, "value") for v in V.transpose(1, 0, 2)
        ],
        case=labels[j],
        tensionRatio=float(axial[j]),
        edgeRatio=float(edge_ratio[j]),
        edgeFloor=envelope(direct / upper, labels),
        shearL1KN=float(direct.max() / 1000),
        rodKN=float(T.max() / 1000),
        pedestalLimitMM=o["pedestalLimit"],
    )
    # Positive bilinear weights preserve the first moments of all active
    # contact cells on four equivalent plate nodes, not physical bearing pads.
    corners = plate.SIGNS * width / 2
    weights = ((1 + 2 * xy[:, None, :] * plate.SIGNS / width) / 2).prod(2)
    compression = N @ weights
    embedded = layout.get("breakout", {}).get("mode") == "CAP"
    if "breakout" in layout:
        # Historical pedestal check uses its original hef and head for
        # comparison only. Evaluate the proposed hardware separately.
        if path is None:
            path = {}
        path["lateral"] = breakout.layer_demand(V, S)
        if "edgeDesign" in layout:
            path["edgeForces"] = V
            if "directFan" in layout:
                path["contact"] = compression
        if embedded:
            if origin is None:
                raise ValueError("Falta la ubicación del apoyo respecto al encepado.")
            # Separate cracked-concrete reference at the actual joint face.
            # The overlying pedestal is not credited for the cap cone.
            cap = np.array(layout["cap"])
            cap_cone, edge, pry = plate.concrete(
                fc, cap[2:4], cap[4], bolts + origin - cap[:2], d, layout["breakout"]["penetration"], T
            )
            checks[breakout.CAP_CONE] = cap_cone + shear.sum(1) / min(edge, pry)
            transfer["capReference"] = envelope(checks[breakout.CAP_CONE], labels)
        path["checks"] = breakout.head_checks(layout, T, shear, fc, fy, edge, pry)
        if embedded:
            F, path["xyz"], path["loads"] = breakout.split(F, bolts, np.dstack((-S, T)), layout, seat)
        path["pedestal"] = F
    bottom = offset + plate.SIGNS * (size / 2 - o["cover"])
    lower = wrench(F, bottom, seat + H)
    if embedded:
        path["joint"] = lower
    # Linear elastic gross-section stress about the eccentric centre.
    first = lower[:, :, 2] @ (bottom - offset)
    bending = (abs(first) * 6 / size).sum(1)
    checks["Pedestal · compresión bruta"] = np.maximum(F[:, 2] + bending, 0) / (
        size.prod() * 0.65 * 0.85 * fc
    )
    crack = envelope(np.maximum(bending - F[:, 2], 0) / size.prod(), labels, "value")
    loads = np.zeros((len(F), len(bolts) + len(keys) + 8, 3))
    loads[:, :4, 2] = -compression
    loads[:, 4 : 4 + len(bolts), 2] = T
    loads[:, 4 : 4 + len(bolts), :2] = -S
    loads[:, 4 + len(bolts) : -4, :2] = -V
    loads[:, -4:] = lower

    def level(plan, z):
        return np.column_stack((plan, np.broadcast_to(z, len(plan))))

    nodes = np.vstack(
        (
            level(corners, H),
            level(bolts, H - embed),
            level(keys[:, :2], H - keys[:, 4] / 2),
            level(bottom, 0),
        )
    )
    if embedded:
        keep = np.r_[0:4, 4 + len(bolts) : len(nodes)]
        nodes, loads = nodes[keep], loads[:, keep]
    graph = field(nodes, loads, len(nodes) - 4, labels, o["cageFy"], fc)
    return (
        dict(
            checks={name: envelope(value, labels) for name, value in checks.items()},
            keys=items,
            transfer=transfer,
            anchors=[
                dict(
                    tensionKN=envelope(t / 1000, labels, "value"),
                    shearKN=envelope(v / 1000, labels, "value"),
                )
                for t, v in zip(T.T, shear.T)
            ],
            cases=len(labels),
            tensionMPa=crack,
            graph=graph,
        ),
        bottom,
        lower,
    )


def wrench(F, points, arm):
    # Signed forces at a rectangular or arbitrary group, referred to (0,0).
    state = dict(
        total=F[:, 2],
        first=np.column_stack((-F[:, 4], F[:, 3])) - arm * F[:, :2],
        V=F[:, :2],
        torque=F[:, 5],
    )
    # The group equilibrium tolerance is in kN and kN·m. Evaluate it
    # in the solver's native units even for large eccentric reactions.
    state = {k: v / (1e6 if k in ("first", "torque") else 1000) for k, v in state.items()}
    axial, shear, _ = group.pile_vectors(points / 1000, state)
    return np.concatenate((shear, axial[:, :, None]), axis=2) * 1000


def has_ratings(o):
    return any(
        o.get(key)
        for key in (
            "pileTie",
            "pileEfficiency",
            "pileC",
            "pileT",
            "pileV",
            "pileCs",
            "pileTs",
            "pileVs",
            "blockC",
            "blockT",
            "blockV",
        )
    )


def calculate(bars, o, layout, *, reinforce=False):
    """Common cap, independent pedestal details. No independent peak summation."""
    ref = reference(bars)
    opt = dict(o, foundation=True, sharedMode="PILE")
    group.validate(opt)
    for key in ("rx", "ry"):
        checked(o[key], key, 1, 8)
    validate(layout, ref, opt)
    if "pileDiameter" in layout:
        if layout["pileDiameter"] != o["pileD"] and has_ratings(o):
            raise ValueError(
                "El diámetro alternativo requiere su propio estudio geotécnico. Actualiza datos y diámetro en el proyecto."
            )
        opt["pileD"] = layout["pileDiameter"]
        o = opt
    model, entries = space.frame_actions(bars, opt)
    if model["failed"]:
        raise ValueError("El análisis espacial no convergió")
    cases = [c for c in model["cases"] if c["design"]]
    nd = len(cases)
    rows = cases + model["service"]
    labels = [c["case"] for c in rows]
    gamma = np.array([c.get("deadFactor", 1.0) for c in rows])
    F = np.array([c["reactions"] for c in rows], float)
    H = layout["depth"]
    seat = layout["thickness"] + o["grout"]
    cx, cy, w, l, h = layout["cap"]
    capN = 24e-6 * w * l * h
    capF = F.sum(1)
    capF[:, 2] += gamma * capN
    supports = {}
    paths = {}
    local_actions = {}
    top = []
    forces = []
    for idx, (name, info) in enumerate(ref.items()):
        extra = []
        if model["braces"]:
            e = next(e for e in entries if e["col"] and e["i"] == model["fixed"][idx])
            col = space.check_member(e, opt)
            extra, _ = metal_peac.support(col, e, model["braces"], model["nodes"], opt)
        local = np.vstack([F[:nd, idx], np.array([v for _, v in extra]).reshape(-1, 6)])
        s = layout["supports"][name]
        r, points, lower = support(
            local,
            labels[:nd] + [label for label, _ in extra],
            s,
            layout,
            o,
            info["section"],
            paths.setdefault(name, {}),
            info["xy"],
        )
        local_actions[name] = (local, labels[:nd] + [label for label, _ in extra])
        supports[name] = r
        xy = np.subtract(info["xy"], [cx, cy])
        centroid = xy + s["offset"]
        pedN = 24e-6 * H * s["size"][0] * s["size"][1]
        capF[:, 3:] += np.cross([*xy, 0], F[:, idx, :3])
        capF[:, 2] += gamma * pedN
        capF[:, 3] += gamma * pedN * centroid[1]
        capF[:, 4] -= gamma * pedN * centroid[0]
        lower[:nd, :, 2] += gamma[:nd, None] * pedN / 4
        if "xyz" in paths[name]:
            top.extend((paths[name]["xyz"] + [*xy, h]).tolist())
            forces.append(paths[name]["loads"][:nd])
        top.extend([[x, y, h] for x, y in points + xy])
        forces.append(-lower[:nd])
    external = np.concatenate(forces, axis=1)
    discrete = (np.array(top), external.copy()) if layout.get("breakout", {}).get("mode") == "CAP" else None
    center = [0, 0, h]
    if center not in top:
        top.append(center)
        external = np.pad(external, ((0, 0), (0, 1), (0, 0)))
    external[:, top.index(center), 2] -= gamma[:nd] * capN
    xy = np.subtract(layout["piles"], [cx, cy])
    reactions = wrench(capF, xy, seat + H + h)
    nodes = np.vstack([top, np.column_stack([xy, np.zeros(len(xy))])])
    loads = np.concatenate([external, reactions[:nd]], axis=1)
    pick = seismic.critical(labels[:nd], reactions) if discrete is not None else None
    graph = field(
        nodes,
        loads,
        len(top),
        labels[:nd],
        o["cageFy"],
        o["fc"],
        pick,
        review_nodes=discrete is not None and reinforce,
    )
    N = reactions[:, :, 2] / 1000
    V = np.linalg.norm(reactions[:, :, :2], axis=2) / 1000
    warnings = []
    if discrete is not None:
        warnings.append(
            "Las envolventes locales NEC 7.5 se proyectan por separado. No sumarlas a las combinaciones simultáneas."
        )
    checks = {}
    complete = True
    uplift = bool(N.min() < -1.0e-6)
    if uplift and not o["pileTie"]:
        warnings.append("Hay levantamiento sin autorización geotécnica para tracción.")
    if separation(xy) < 3 * o["pileD"]:
        warnings.append("Separación inferior a 3 diámetros. Revisar interacción del grupo.")
    for service, sl, title in ((True, slice(nd, None), "Servicio"), (False, slice(0, nd), "Resistencia")):
        fields = ["pileEfficiency"] + [
            "pile" + k + ("s" if service else "") for k in ("CVT" if o["pileTie"] else "CV")
        ]
        if not service:
            fields.extend(["blockC", "blockV"] + (["blockT"] if o["pileTie"] else []))
        if not len(N[sl]) or not all(o[k] > 0 for k in fields) or (uplift and not o["pileTie"]):
            complete = False
            warnings.append(
                title + " · sin verificación de pilotes. Revisar capacidades, eficiencia y tracción."
            )
            continue
        for key, row in group.pile_checks(N[sl], V[sl], o, service).items():
            checks[title + " · " + key] = envelope(row, labels[sl])
    piles = [
        dict(
            compressionKN=envelope(np.maximum(n, 0), labels, "value"),
            tensionKN=envelope(np.maximum(-n, 0), labels, "value"),
            shearKN=envelope(v, labels, "value"),
        )
        for n, v in zip(N.T, V.T)
    ]
    graphs = [graph] + [s["graph"] for s in supports.values()]
    designs = list(layout["supports"].values())
    metrics = dict(
        supports=len(ref),
        eccentric=sum(any(s["offset"]) for s in designs),
        rectangular=sum(s["size"][0] != s["size"][1] for s in designs),
        anchors=sum(len(s["anchors"]) for s in designs),
        keys=sum(len(s["keys"]) for s in designs),
        piles=len(xy),
        peak=max(c["ratio"] for s in supports.values() for c in s["checks"].values()),
        pilePeak=max((c["ratio"] for c in checks.values()), default=None) if complete else None,
        uplift=uplift,
        shallow=sum(g["shallow"] for g in graphs),
        residualKN=max(g["residualKN"] for g in graphs),
    )
    limited = sum(v["transfer"]["edgeFloor"]["ratio"] > 1 for v in supports.values())
    if limited:
        warnings.append(
            f"{limited} apoyos exceden la cota de borde incluso con la máxima distancia teórica. "
            "Se necesita otra vía de transferencia verificada."
        )
    if not o.get("liveMax"):
        warnings.append("Falta la sobrecarga máxima de servicio del proyecto.")
    if metrics["shallow"]:
        warnings.append("Diagonales menores de 25°. Revisar trazado y nudos.")
    if metrics["peak"] > 1 or any(c["ratio"] > 1 for c in checks.values()):
        warnings.append("Se excede al menos un límite preliminar.")
    assumptions = dict(
        fcMPa=o["fc"],
        fyMPa=o["cageFy"],
        grade=o["grade"],
        coverMM=o["cover"],
        pile={k: o[k] for k in group.DEFAULTS if k.startswith(("pile", "block"))},
    )
    result = dict(
        assumptions=assumptions,
        layout=layout,
        ref=ref,
        supports=supports,
        checks=checks,
        piles=piles,
        graph=graph,
        metrics=metrics,
        warnings=warnings,
        cases=nd,
        service=len(rows) - nd,
        pileD=o["pileD"],
        pileLength=1000 * o["pileLength"],  # convert project metres to geometry mm once
        grout=o["grout"],
    )

    if discrete is not None:
        result["seismic"] = seismic.audit(
            result, paths, local_actions, discrete, reactions, labels, gamma, o, wrench
        )
    if reinforce:
        from . import metal_layout_steel

        result["steel"] = metal_layout_steel.build(
            result, local_actions, F[:nd], gamma[:nd], reactions[:nd], labels[:nd], opt, paths, discrete
        )
    if discrete is not None and reinforce:
        review = proof.run(result, opt, paths, local_actions, reactions, labels)
        result["seismic"]["proof"] = review
        if review["stale"]:
            warnings.append(
                "Geometría o proyecto diferente. El expediente de tracción, nudos y ciclos queda sin efecto."
            )
        if (review["geotech"]["peak"] or 0) > 1 or review["nodes"]["failed"]:
            warnings.append("Revisar excesos del expediente geotécnico y nodal.")
    if reinforce and "directFan" in layout:
        from . import metal_direct_stm

        if "jacketFit" in layout and "jacketStudy" in opt:
            result["_jacketStudy"] = opt["jacketStudy"]
        result["direct"] = metal_direct_stm.design(
            result, paths, local_actions, reactions[:nd], labels[:nd], gamma[:nd], wrench
        )
        result.pop("_jacketStudy", None)
        if "collectors" in layout:
            warnings.append(
                "Colectores de prueba. Verificar ángulos, zonas nodales, excentricidades y desarrollo cíclico. Sin crédito resistente."
            )
        if (
            "pathway" in layout
            or "shaft" in layout
            or "angleGoal" in layout
            or "joint" in layout
            or "surface" in layout
        ):
            warnings.append(
                "Trayectoria por bloques rígidos. Solo inspección. Verificar desarrollo, confinamiento, ductilidad, geotecnia y ciclos antes de dar crédito al refuerzo."
            )
        if "tieRoute" in layout:
            from . import metal_deviated_ties

            direct = result["direct"]
            direct["bent"] = metal_deviated_ties.design(result, direct, layout["tieRoute"])
            direct["summary"]["bent"] = direct["bent"]["summary"]
            warnings.append(
                "Tirantes desviados virtuales. Verificar reacciones, uniones y anclaje cíclico en el fuste."
            )
    return result
