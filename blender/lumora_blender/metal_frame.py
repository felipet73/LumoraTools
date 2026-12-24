"""Planar steel frames with explicit supports and nodal connectivity. mm, N, MPa."""

from copy import deepcopy
from math import hypot
import numpy as np
from . import metal_member as member, metal_joint as joint
from .structural_loads import checked, combinations, seismic

BASIS = "NEC-SE-CG / DS / AC 2015 · AISC 360-10/16 LRFD · Prediseño"
DEFAULTS = dict(
    grade="A572-50",
    dead=8.0,
    live=5.0,
    roof=0.0,
    hail=0.0,
    rain=0.0,
    wind=8.0,
    quake=16.0,
    kx=1.0,
    ky=1.0,
    lb=0.0,
    seam=6.0,
    autoSeam=True,
    deflection=300,
    station=0.5,
    prying=1.3,
    diameter=24,
    rows=4,
    plate=25,
    weld=8,
)
LIMITS = [
    "NEC-SE-AC remite a AISC 360-10. Se comparan límites con 360-16 en G2. Se usa tabla 4 sin relajaciones.",
    "Análisis plano del eje fuerte con nudos rígidos y bases empotradas. La viga aislada tiene apoyos simples.",
    "Viento de proyecto. Sismo manual o estático equivalente del pórtico. Revisar torsión, derivas y combinaciones ortogonales.",
    "P-Delta de cuerda. Verificar estabilidad global, imperfecciones, segundo orden local y arriostramientos según AISC 360 C.",
    "NEC-SE-AC y AISC 341/358 requieren revisión del sistema sísmico, ductilidad, zonas protegidas y conexiones por capacidad.",
    "Revisar cargas concentradas, pandeo local, continuidad, zona de panel, interacción fuera del plano y anclajes.",
    "Placas de extremo en contacto, agujero estándar, pernos A325M con rosca incluida y filetes E70. Resistencia por contacto.",
    "Revisar líneas de fluencia, efecto palanca, rigidez, pretensión, deslizamiento, fatiga y EPS. Empalme sin precalificación.",
    "Prediseño para revisión profesional. Sin autorización para construcción ni fabricación.",
]


def validate(o):
    if o["grade"] not in member.GRADES:
        raise ValueError("Grado de acero no reconocido")
    for key in ("dead", "live", "roof", "hail", "rain", "wind", "quake"):
        checked(o[key], key, 0, 10000)
    for key, a, b in (
        ("kx", 0.5, 5),
        ("ky", 0.5, 5),
        ("lb", 0, 100),
        ("seam", 3, 24),
        ("deflection", 100, 1000),
        ("station", 0, 1),
        ("prying", 1, 4),
        ("weld", 3, 24),
        ("plate", 8, 64),
    ):
        checked(o[key], key, a, b)


def topology(bars):
    if not 1 <= len(bars) <= 80 or len({r["name"] for r in bars}) != len(bars):
        raise ValueError("Selecciona entre 1 y 80 perfiles diferentes")
    nodes = sorted({tuple(r[k]) for r in bars for k in ("a", "b")})
    edges = []
    for r in bars:
        a, b = (tuple(r[k]) for k in ("a", "b"))
        dx, dz = b[0] - a[0], b[1] - a[1]
        checked(hypot(dx, dz), "longitud (mm)", 250, 50000)
        if (dx and dz) or (r["kind"] == "BEAM") != bool(dx) or r["kind"] not in ("BEAM", "COLUMN"):
            raise ValueError("Solo vigas horizontales y columnas verticales")
        if a >= b or (a, b) in edges:
            raise ValueError("Ejes repetidos o invertidos")
        if any(a != n != b and a[0] <= n[0] <= b[0] and a[1] <= n[1] <= b[1] for n in nodes):
            raise ValueError("Divide los perfiles en los nudos intermedios")
        for u, v in edges:
            if (u[0] < a[0] < v[0] and a[1] < u[1] < b[1]) or (a[0] < u[0] < b[0] and u[1] < a[1] < v[1]):
                raise ValueError("Divide las piezas en la intersección")
        edges.append((a, b))
    connected = {nodes[0]}
    for _ in nodes:
        for a, b in edges:
            if a in connected or b in connected:
                connected.update((a, b))
    if len(connected) != len(nodes):
        raise ValueError("Hay perfiles desconectados. Haz coincidir los extremos de sus ejes.")
    z0 = min(z for _, z in nodes)
    simple = len(bars) == 1 and bars[0]["kind"] == "BEAM"
    supports = (
        [0, 1, 4]
        if simple
        else [3 * nodes.index(a) + k for a, b in edges if a[1] == z0 and a[1] < b[1] for k in range(3)]
    )
    if not supports or not simple and any(a[1] == b[1] == z0 for a, b in edges):
        raise ValueError("Revisa las bases de las columnas y las vigas al nivel de apoyo")
    return nodes, edges, supports, simple


def elastic(L, A, I):
    a = member.E * A / L
    b = member.E * I / L**3
    c = 6 * L * b
    d = 2 * L**2 * b
    return np.array(
        [
            [a, 0, 0, -a, 0, 0],
            [0, 12 * b, c, 0, -12 * b, c],
            [0, c, 2 * d, 0, -c, d],
            [-a, 0, 0, a, 0, 0],
            [0, -12 * b, -c, 0, 12 * b, -c],
            [0, c, d, 0, -c, 2 * d],
        ]
    )


def lateral_distribution(edges, elements, levels, base, o):
    """Tributary seismic weight of a planar frame, recalculated for each trial."""
    if not o.get("site"):
        return None
    if not levels or 0 in levels:
        raise ValueError("El sismo por niveles requiere columnas y vigas de piso")
    site = o["site"].copy()
    if site["systemx"] != "STEEL" or site["irregular"]:
        raise ValueError(
            "Solo se estima el sismo de pórticos regulares de acero sin arriostramiento. Ingresa E de proyecto."
        )
    # Only the X data of the site form are used for this in-plane direction.
    site.update(systemy="STEEL", ry=site["rx"], say=site["sax"])
    floors = {
        h: dict(height=h / 1000, dead=0.0, live=0.0, storage=o["storage"], kx=0.0, ky=0.0)
        for h in sorted(levels)
    }
    for (a, b), e in zip(edges, elements):
        lo = a[1] - base
        hi = b[1] - base
        length = e["L"] / 1000
        weight = e["p"]["kgm"] * length * 9.80665 / 1000
        if e["beam"]:
            floors[hi]["dead"] += o["dead"] * length + weight
            floors[hi]["live"] += o["live"] * length
        else:
            if hi not in floors or lo and lo not in floors or any(lo < z < hi for z in floors):
                raise ValueError("El peso sísmico requiere columnas separadas en cada nivel de vigas")
            if lo:
                floors[lo]["dead"] += weight / 2
            floors[hi]["dead"] += weight / 2
    answer = seismic(list(floors.values()), site)
    direction = answer["directions"]["x"]
    return dict(
        weight=answer["weight"],
        period=direction["period"],
        Sa=direction["usedSa"],
        base=direction["base"],
        rows=direction["rows"],
        R=site["rx"],
    )


def solve(bars, o):
    nodes, edges, supports, simple = topology(bars)
    if simple and (o["wind"] or o["quake"]):
        raise ValueError("Viga aislada · fija viento y sismo a cero o selecciona el pórtico")
    if not any(r["kind"] == "BEAM" for r in bars):
        raise ValueError("Incluye una viga para repartir las cargas de piso")
    cases = combinations(o["dead"], o["live"], o["roof"], o["hail"], o["rain"])
    dead = combinations(1, 0)

    size = len(nodes) * 3
    free = np.delete(np.arange(size), supports)
    K = np.zeros((size, size))
    elements = []
    for r, (a, b) in zip(bars, edges):
        L = hypot(b[0] - a[0], b[1] - a[1])
        p = member.capacities(r["section"], L, o)
        R = np.eye(6)
        if a[0] == b[0]:
            R[:2, :2] = R[3:5, 3:5] = [[0, 1], [-1, 0]]
        dofs = np.array([3 * nodes.index(point) + i for point in (a, b) for i in range(3)])
        k = elastic(L, p["A"], p["Ix"])
        K[np.ix_(dofs, dofs)] += R.T @ k @ R
        elements.append(dict(L=L, R=R, k=k, dofs=dofs, p=p, beam=a[1] == b[1], actions=[], service=0.0))
    # User-specified lateral resultant distributed to floors in proportion
    # to height, shared equally by beam joints at each elevation.
    levels = {}
    base = min(z for x, z in nodes)
    for a, b in edges:
        if a[1] == b[1]:
            levels.setdefault(a[1] - base, set()).update([nodes.index(a), nodes.index(b)])
    eq = lateral_distribution(edges, elements, levels, base, o)
    quake = eq["base"] if eq else o["quake"]
    loads = [
        (key, g, dead[i][1], w * o["wind"] + e * quake, bool(e)) for i, (key, g, w, e) in enumerate(cases)
    ]
    loads.append(("D+L", o["dead"] + o["live"], 1.0, 0.0, False))
    if eq:
        loads.append(("E", 0.0, 0.0, quake, True))
    responses = []
    for case, g, factor, lateral, is_quake in loads:
        F = np.zeros(size)
        if lateral:
            for i, (h, joints) in enumerate(sorted(levels.items())):
                fraction = eq["rows"][i]["force"] / quake if eq and is_quake else h / sum(levels)
                for node in joints:
                    F[3 * node] += lateral * 1000 * fraction / len(joints)
        for e in elements:
            L = e["L"]
            q = -factor * e["p"]["kgm"] * 9.80665 / 1000
            qx, qy = (0, q - g) if e["beam"] else (q, 0)
            load = L * np.array([qx / 2, qy / 2, qy * L / 12, qx / 2, qy / 2, -qy * L / 12])
            e.update(load=load, qx=qx, qy=qy)
            F[e["dofs"]] += e["R"].T @ load
        u = np.zeros(size)
        tangent = K
        for iteration in range(24):
            old = u.copy()
            sub = tangent[np.ix_(free, free)]
            try:
                np.linalg.cholesky(sub)
                u[free] = np.linalg.solve(sub, F[free])
            except np.linalg.LinAlgError as exc:
                raise ValueError("Inestabilidad del pórtico · " + case) from exc
            if not np.isfinite(u).all():
                raise ValueError("Desplazamientos no finitos")
            next_k = K.copy()
            for e in elements:
                ids = e["dofs"]
                local = e["R"] @ u[ids]
                s = e["k"] @ local - e["load"]
                e.update(s=s, u=local)
                n = (s[0] - s[3]) / 2
                vec = e["R"][1] - e["R"][4]
                next_k[np.ix_(ids, ids)] -= max(0, n) / e["L"] * np.outer(vec, vec)
            if iteration and np.max(abs(u - old)) < 1e-8 * (1 + np.max(abs(u))):
                break
            tangent = next_k
        else:
            raise ValueError("No converge P-Delta · " + case)
        reaction = tangent @ u - F
        responses.append(
            dict(
                case=case,
                lateral=lateral,
                gravity=float(-sum(F[1::3]) / 1000),
                reactions=[float(reaction[i]) for i in supports],
                motion=u.tolist(),
                iterations=iteration + 1,
            )
        )
        for e in elements:
            L = e["L"]
            s, qx, qy = e["s"], e["qx"], e["qy"]
            if case == "E":
                if not e["beam"]:
                    e["drift"] = float(0.75 * eq["R"] * abs(e["u"][4] - e["u"][1]) / L)
                continue
            if case == "D+L":
                u1, r1, u2, r2 = e["u"][[1, 2, 4, 5]]
                for t in np.linspace(0, 1, 65):
                    # Hermite interpolation plus exact fixed-end uniform load bubble.
                    rel = (3 * t * t - 2 * t**3 - t) * (u2 - u1) + L * t * (1 - t) * ((1 - t) * r1 - t * r2)
                    rel += qy * L**4 * t * t * (1 - t) ** 2 / (24 * member.E * e["p"]["Ix"])
                    e["service"] = max(e["service"], abs(float(rel)))
                continue
            stations = {0.0, 1.0, o["station"]}
            if qy and 0 < -s[1] / qy < L:
                stations.add(float(-s[1] / qy / L))
            for t in sorted(stations):
                x = L * t
                e["actions"].append(
                    (
                        case,
                        t,
                        float(s[0] + qx * x),
                        float(-s[2] + s[1] * x + qy * x * x / 2),
                        float(s[1] + qy * x),
                    )
                )
    return elements, dict(nodes=nodes, supports=supports, cases=responses, seismic=eq)


def assess(r, e, o):
    cap = member.capacities(r["section"], e["L"], o, max(abs(val[-1]) for val in e["actions"]))
    ratios = cap["constraints"].copy()
    controls = {k: "Geometría" for k in ratios}
    if o.get("site") or o["quake"]:
        case, t, n, _, _ = max(e["actions"], key=lambda a: a[2])
        limits = member.seismic_limits(r["section"], cap["A"], member.GRADES[o["grade"]][0], n)
        ratios.update(limits)
        controls.update({k: f"{case} · x/L {t:.3f}" for k in limits})
    if e["beam"]:
        ratios["Servicio · flecha"] = e["service"] * o["deflection"] / e["L"]
        controls["Servicio · flecha"] = "D+L"
    if "drift" in e:
        ratios["NEC-SE-DS · deriva"] = e["drift"] / 0.02
        controls["NEC-SE-DS · deriva"] = "0,75 R · E"
    for case, t, n, m, v in e["actions"]:
        for check, ratio in member.utilization(cap, n, m, v).items():
            if check not in ratios or ratio > ratios[check]:
                ratios[check] = ratio
                controls[check] = f"{case} · x/L {t:.3f}"
    demand = {k: v for k, v in ratios.items() if k not in cap["constraints"]}
    critical = max(ratios, key=ratios.get) if max(ratios.values()) > 1 else max(demand, key=demand.get)
    return dict(
        **r,
        cap=cap,
        L=e["L"],
        kg=cap["kgm"] * e["L"] / 1000,
        checks=ratios,
        cases=controls,
        peak=ratios[critical],
        critical=critical,
        deflection=e["service"],
        actions=e["actions"],
    )


def calculate(bars, o, host, auto=False):
    validate(o)
    current = deepcopy(bars)
    if host not in [r["name"] for r in current]:
        raise ValueError("Selecciona el perfil del empalme")
    selected = next(i for i, r in enumerate(current) if r["name"] == host)
    groups = sorted({r["kind"] for r in current})
    idx = {kind: 0 for kind in groups}
    if auto:
        # Start from a statically admissible trial. Then choose lightest
        # feasible sections for those forces, followed by full reanalysis.
        for r in current:
            r["section"] = member.SIZES[-1]
    for attempt in range(1, 2 * len(member.SIZES) + 3):
        try:
            result, system = solve(current, o)
        except ValueError as exc:
            if (
                not auto
                or attempt == 1
                or not str(exc).startswith(("Inestabilidad", "No converge"))
                or all(i == len(member.SIZES) - 1 for i in idx.values())
            ):
                raise
            for r in current:
                r["section"] = member.SIZES[min(idx[r["kind"]] + 1, len(member.SIZES) - 1)]
            idx = {k: min(i + 1, len(member.SIZES) - 1) for k, i in idx.items()}
            continue
        members = [assess(r, e, o) for r, e in zip(current, result)]
        target = members[selected]
        actions = [(key, n, m, v) for key, t, n, m, v in target["actions"] if t == o["station"]]
        section = target["section"]
        if auto and attempt == 1:
            for kind in groups:
                for i, trial in enumerate(member.SIZES):
                    if all(
                        assess(dict(r, section=trial), e, o)["peak"] <= 1
                        for r, e in zip(current, result)
                        if r["kind"] == kind
                    ):
                        idx[kind] = i
                        break
                else:
                    idx[kind] = len(member.SIZES) - 1
        else:
            if auto:
                try:
                    detail = joint.size(section, actions, o)
                except ValueError:
                    if idx[target["kind"]] == len(member.SIZES) - 1:
                        raise
                    detail = None
            else:
                layout = joint.pattern(section, o["diameter"], o["rows"], o["plate"], o["weld"])
                detail = joint.check(section, layout, actions, o)
            failing = {m["kind"] for m in members if m["peak"] > 1}
            if any(m["checks"].get("NEC-SE-DS · deriva", 0) > 1 for m in members):
                failing.update(groups)
            if not detail or detail["peak"] > 1:
                failing.add(target["kind"])
            can_grow = {k for k in failing if idx[k] + 1 < len(member.SIZES)}
            if not auto or not can_grow:
                return dict(
                    basis=BASIS,
                    limits=LIMITS,
                    options=dict(
                        o,
                        **{
                            k: detail["pattern"][s]
                            for k, s in (
                                ("diameter", "diameter"),
                                ("rows", "rows"),
                                ("plate", "thickness"),
                                ("weld", "weld"),
                            )
                        },
                    ),
                    members=members,
                    system=system,
                    host=host,
                    connection=detail,
                    iterations=attempt,
                    outside=sum(r["peak"] > 1 for r in members) + (detail["peak"] > 1),
                    kg=sum(r["kg"] for r in members),
                    peak=max([detail["peak"]] + [m["peak"] for m in members]),
                )
            for kind in can_grow:
                idx[kind] += 1
        for r in current:
            r["section"] = member.SIZES[idx[r["kind"]]]
    raise ValueError("No se encontró una serie estable")
