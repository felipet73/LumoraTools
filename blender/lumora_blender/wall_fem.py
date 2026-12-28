"""Independent linear membrane study on a copy of the full spatial frame.
The gross frame remains separate for bar checks. The exchange uses the selected mesh study.
"""

from copy import deepcopy
from math import atan2, isfinite, sin, sqrt

import numpy as np

from . import frame_solver, frame_stability, wall_footing
from .steel_checks import Review
from .structural_concrete import FY
from .wall_membrane import Panel

BASIS = "NEC-SE-DS/HM/GC 2015 · ACI 318S-14"
DEFAULTS = dict(step=0.35, modulus=1.0, coupling=1.0, soil=0.0, joint=0.0, bearing=0.0, refine=False)
LIMITS = [
    "Membrana Q4 lineal en tensión plana. Integración 2 × 2. Rigidez débil y torsión aproximadas con barra ponderada por volumen neto.",
    "La losa conserva reparto tributario y diafragma del pórtico. La conexión transmite resultantes distribuidas. Revisar solapes con vigas, colectores y anclajes.",
    "Base rígida o resortes lineales de asiento y giro en el plano. La presión presupone contacto completo. Ante despegue repetir con contacto unilateral.",
    "Máximos locales sensibles al mallado en las esquinas. Verificar fisuración, capacidad, confinamiento, refuerzo en vanos y respuesta fuera del plano.",
    "Los informes de barras usan la referencia bruta. Identificar por separado el armado MEF. El estudio MEF no certifica cumplimiento ni autoriza construcción.",
]


def peak(values, labels):
    idx = int(np.argmax(abs(values)))
    return abs(float(values[idx])), labels[idx]


def solve(model, holes, settings):
    study = deepcopy({k: model[k] for k in ("parts", "nodes", "bars", "slabs", "input", "basis")})
    if model.get("shells"):
        study["shells"] = deepcopy(model["shells"])
    study["warnings"] = []
    panels = {}
    count = 0
    for p in study["parts"]:
        if p["kind"] != "IfcWall" or p.get("shell"):
            continue
        n = p["name"]
        try:
            panels[n] = Panel(study, p, p.get("openings", []) + holes.get(n, []), settings)
            count += len(panels[n].nodes)
            if count > 20000:
                raise ValueError("Más de 20 000 nudos de muro en el edificio. Aumenta el paso.")
        except ValueError as err:
            raise ValueError(n + " · " + str(err)) from err
    if not panels or set(holes) - panels.keys():
        raise ValueError("Revisa los muros resistentes marcados en Pórtico")
    data = study["input"]
    frame_solver.solve(study, data["site"], data["beam"], data["column"], data["rigid"], panels=panels)
    return study, panels


def bands(panel, forces, labels, r):
    """End resultants of the solid ligaments above each opening by nodal equilibrium."""
    result = []
    for i, (a, b, low, high) in enumerate(panel.beams):
        ref = "NEC-HM 5.6 · ACI 18.10.7"
        span = b - a
        depth = high - low
        arms = []
        for x, side in ((a, [0, 3]), (b, [1, 2])):
            mask = (panel.bands == i) & (abs(panel.nodes[panel.cells[:, side[0]], 0] - x) < 1e-8)
            if not np.any(mask):
                raise ValueError("Jamba sin conexión al dintel")
            ids = panel.cells[mask][:, side]
            offsets = panel.nodes[ids, 1] - (high + low) / 2
            axial = forces[mask][:, np.array(side) * 2]
            shear = forces[mask][:, np.array(side) * 2 + 1]
            v, case = peak(shear.sum(axis=(0, 1)), labels)
            m, mc = peak((axial * offsets[:, :, None]).sum(axis=(0, 1)), labels)
            # On the left face positive horizontal force is compression.
            sign = 1 if x == a else -1
            actions = np.column_stack(
                (
                    sign * axial.sum(axis=(0, 1)),
                    sign * (axial * offsets[:, :, None]).sum(axis=(0, 1)),
                    sign * shear.sum(axis=(0, 1)),
                )
            )
            arms.append(dict(V=v, case=case, M=m, momentCase=mc, actions=actions.tolist()))
        vu = max(end["V"] for end in arms)
        root = sqrt(panel.part["fc"]) * panel.t * depth * 1000
        cap = 0.60 * (5 / 6) * root
        ratio = span / depth
        diagonal = ratio < 2 and vu > 0.33 * root
        angle = atan2(0.8 * depth, span)
        area = vu * 1000 / (2 * 0.60 * FY * sin(angle))
        title = f"Acople {i + 1}"
        r.bound(title + " · límite de corte", ref, vu, cap, "kN")
        r.pending(
            title + " · detalle",
            ref,
            f"L/h {ratio:.2f}. "
            + (
                f"Requiere diagonales, As estimada por grupo {area:.0f} mm². "
                if diagonal
                else "Comprobar detalle como viga especial. "
                if ratio >= 4
                else "Revisar solución convencional o diagonal. "
            )
            + "Verificar capacidad, confinamiento y desarrollo en jambas.",
        )
        result.append(
            dict(
                rect=[a, b, low, high],
                ends=arms,
                Vu=vu,
                limit=cap,
                diagonal=diagonal,
                areaPerGroup=area if diagonal else None,
            )
        )
    return result


def piers(panel, stress, labels, r):
    """Integrate simultaneous vertical normal and shear stresses on horizontal strips.
    Average the two Gauss ordinates in Z and integrate the linear moment by Gauss in X.
    """
    xy = panel.nodes[panel.cells]
    widths = xy[:, 1, 0] - xy[:, 0, 0]
    offsets = (xy[:, 0, 0] + xy[:, 1, 0]) / 2
    dz = (xy[:, 0, 1] + xy[:, 2, 1]) / 2
    samples = stress.reshape(len(xy), 2, 2, 3, -1).mean(axis=2)
    cuts = []
    shared = []
    for z in np.unique(dz):
        ids = np.flatnonzero(dz == z)
        gaps = np.flatnonzero(abs(xy[ids[1:], 0, 0] - xy[ids[:-1], 1, 0]) > 1e-7) + 1
        if len(gaps):
            shear = (samples[ids, :, 2] * widths[ids, None, None] * panel.t / 2).sum(axis=(0, 1))
            limit = 0.6 * 2 / 3 * sum(widths[ids]) * panel.t * sqrt(panel.part["fc"]) * 1000
            vu, case = peak(shear, labels)
            shared.append((vu / limit, case, vu, limit, z + panel.z0))
        for group in np.split(ids, gaps):
            left, right = xy[group[0], 0, 0], xy[group[-1], 1, 0]
            length = right - left
            da = widths[group, None, None] * panel.t / 2
            arm = (
                offsets[group, None]
                + widths[group, None] * np.array([-1, 1]) / (2 * sqrt(3))
                - (left + right) / 2
            )
            axial = -samples[group, :, 1] * da
            N = axial.sum(axis=(0, 1))
            M = (arm[:, :, None] * axial).sum(axis=(0, 1))
            V = (samples[group, :, 2] * da).sum(axis=(0, 1))
            root = length * panel.t * sqrt(panel.part["fc"]) * 1000
            limit = 0.6 * (2 / 3 if len(gaps) == 0 else 5 / 6) * root
            j = int(np.argmax(abs(V)))
            max_m, case_m = peak(M, labels)
            cuts.append(
                dict(
                    z=float(z + panel.z0),
                    left=float(left),
                    right=float(right),
                    case=labels[j],
                    shear=float(V[j]),
                    axial=float(N[j]),
                    moment=float(M[j]),
                    limit=float(limit),
                    usage=float(abs(V[j]) / limit),
                    maxMoment=max_m,
                    momentCase=case_m,
                    actions=np.column_stack((N, M, V)).tolist(),
                )
            )
    if shared:
        ratio, case, vu, limit, z = max(shared)
        r.check(
            "Cortante conjunto de machones",
            "NEC-HM 5.3.3",
            ratio <= 1,
            f"Cota {z:.2f} m · {case} · |V| {vu:.1f} / techo {limit:.1f} kN",
            ratio,
        )
    critical = max(cuts, key=lambda v: v["usage"])
    r.check(
        "Secciones y machones",
        "NEC-HM 5.3.3",
        critical["usage"] <= 1,
        f"Cota {critical['z']:.2f} m · {critical['case']} · |V| {abs(critical['shear']):.1f} / techo {critical['limit']:.1f} kN",
        critical["usage"],
    )
    r.pending(
        "Machones y bordes",
        "ACI 18.10.5–6",
        "Revisar interacción axial y flexión, acero distribuido y elementos de borde en cada jamba. El techo de cortante no representa la resistencia provista.",
    )
    return cuts


def connections(model, panel, forces, labels, r, settings):
    transfers = []
    parts = {p["name"]: p for p in model["parts"]}
    p = panel.part
    for j, names in enumerate(panel.slab_names, 1):
        u, case = peak(forces[j, 0], labels)
        z = panel.levels[j] + panel.z0
        title = f"Unión a {z:+.2f} m"
        area = 0
        for name in names:
            s = parts[name]
            k = panel.axis
            area += (min(p["hi"][k], s["hi"][k]) - max(p["lo"][k], s["lo"][k])) * s["size"][2]
        slip = 1000 * u / settings["joint"] if settings["joint"] else 0
        if area:
            fc = min(p["fc"], *(parts[n].get("fc", 28.0) for n in names))
            cap = 0.60 * 2 / 3 * sqrt(fc) * area * 1000
            r.bound(title + " · transferencia", "NEC-HM 5.4", u, cap, "kN")
            r.pending(
                title + " · colector",
                "ACI 18.12",
                f"{case} · {u:.1f} kN en el plano. Verificar sección efectiva del diafragma, transmisión por vigas, anclajes y amplificación.",
            )
        else:
            cap = None
            r.pending(
                title,
                "NEC-HM 5.4",
                "Sin contacto directo con losa. Revisar la transmisión por el nudo de pórtico.",
            )
        transfers.append(dict(z=z, slabs=names, force=u, case=case, limit=cap, slipMm=slip))
    return transfers


def support(model, panel, labels, cases, settings, r):
    p = panel.part
    R = np.array(model["nodes"][panel.ids[0]]["reactions"])
    a = panel.axis
    rows = {}
    for name, v in zip(labels, cases.T):
        f = R @ v
        rows[name] = (
            float(f[2]),
            float(f[a]),
            float(f[1 - a]),
            float(f[4 - a]),
            float(f[3 + a]),
            float(v[0]),
        )
    vu, case = peak((R @ cases)[a], labels)
    data = dict(shear=vu, case=case, forces=rows)
    if not panel.pad:
        r.pending(
            "Empotramiento",
            "NEC-SE-GC",
            "Sin zapata asociada. Verificar hipótesis de apoyo, capacidad y deformabilidad.",
        )
        return data
    w = panel.pad
    pressure = wall_footing.actions(p, w, dict(base=rows))
    data.update(footing=w["name"], pressure=pressure)
    r.bound("Contacto de zapata", "NEC-SE-GC", pressure["minimum"], 0, "kPa", True)
    if pressure["minimum"] < 0:
        r.pending(
            "Pérdida de contacto",
            "NEC-SE-GC",
            "Presiones y rigidez lineal fuera de alcance. Recalcular con contacto unilateral.",
        )
    elif settings["bearing"]:
        r.bound("Presión D y D+L", "NEC-SE-GC 7.2", pressure["service"], settings["bearing"], "kPa")
    else:
        r.pending(
            "Presión admisible", "NEC-SE-GC 7.2", "Falta la presión admisible bruta del estudio geotécnico."
        )
    r.pending(
        "Zapata y muro",
        "ACI 13 · 18.13",
        "Revisar reacciones con sobrecapacidad, anclaje, vuelco, asentamientos y punzonamiento excéntrico.",
    )
    return data


def results(model, panel, labels, cases, settings, r):
    motion, forces = panel.recover(model)
    local = motion[panel.dofs] @ cases
    stress = np.einsum("ngij,njk->ngik", panel.stress, local)
    factored = sum(name[0].isdigit() for name in labels)
    nominal = stress[:, :, :, :factored]
    loads = panel.k @ local - panel.loads[:, :, None] * cases[0]
    couplings = bands(panel, loads[:, :, :factored], labels, r)
    cuts = piers(panel, nominal, labels, r)
    links = connections(model, panel, (forces @ cases)[:, :, :factored], labels, r, settings)
    base = support(model, panel, labels, cases, settings, r)
    shear = abs(nominal[:, :, 2, :]).max(axis=1) / 1000
    worst = np.unravel_index(shear.argmax(), shear.shape)
    normals = nominal[:, :, 1, :] / 1000
    compression = np.maximum(0, -normals.min(axis=(1, 2)))
    points = panel.nodes
    p = panel.part
    r.pending(
        "Tensiones de Gauss",
        "ACI 6 y 18.10",
        "Revisar concentraciones de tensiones y convergencia en las esquinas. No dimensionar por el máximo puntual.",
    )
    return dict(
        host=panel.name,
        axis=panel.axis,
        origin=p["lo"],
        thickness=panel.t,
        holes=panel.holes,
        volume=panel.volume,
        points=points.tolist(),
        cells=panel.cells.tolist(),
        cuts=cuts,
        couplings=couplings,
        transfers=links,
        base=base,
        shear=shear.max(axis=1).tolist(),
        compression=compression.tolist(),
        peakShear=float(shear.max()),
        peakCase=labels[worst[1]],
        peakCell=int(worst[0]),
        # Physical basic-case displacements for the viewport, in metres.
        displacements={
            key: motion[:, j].reshape(-1, 2).tolist()
            for j, key in enumerate(frame_solver.CASES)
            if key in ("EX", "EY", "D", "WX", "WY")
        },
    )


def run(model, holes, settings):
    trial, panels = solve(model, holes, settings)
    stability = frame_stability.stories(trial)
    factors = np.ones(9)
    for row in stability:
        if row["factor"] is None:
            raise ValueError("Inestabilidad P-Delta en el pórtico con membranas")
        j = frame_solver.CASES.index(row["action"])
        factors[j] = max(factors[j], row["factor"])
    case_map = trial["result"]["cases"]
    labels = sorted(k for k in case_map if k[0].isdigit()) + ["D", "Servicio D+L"]
    cases = np.asarray([case_map[k] for k in labels]).T * factors[:, None]
    records = []
    rows = []
    for panel in panels.values():
        r = Review(panel.name)
        records.append(results(trial, panel, labels, cases, settings, r))
        rows.extend(r.rows)
    return dict(
        panels=records,
        analysis={k: trial[k] for k in ("nodes", "bars", "result", "warnings", "shells") if k in trial},
        stability=stability,
        rows=rows,
        warnings=trial["warnings"],
        rigid=trial["result"]["rigid"],
        basisCases=list(frame_solver.CASES),
        combinations=cases.T.tolist(),
        balance=trial["result"]["balance"],
        totals=trial["result"]["totals"],
        factors=factors.tolist(),
        cases=labels,
        strengthCases=[label for label in labels if label[0].isdigit()],
        actionColumns=["N_kN_compression", "M_kNm", "V_kN"],
        drift=max((v["drift"] or 0 for v in stability), default=0),
    )


def study(model, holes=None, **options):
    if not model.get("result", {}).get("seismic"):
        raise ValueError("Calcula el edificio con sismo antes del análisis de muros")
    if set(options) - DEFAULTS.keys():
        raise ValueError("Parámetro MEF desconocido")
    settings = {**DEFAULTS, **options}
    if (
        type(settings["step"]) not in (int, float)
        or not 0.05 <= settings["step"] <= 2
        or type(settings["refine"]) != bool
    ):
        raise ValueError("Usa un paso de 0.05 a 2 m")
    if not all(
        type(x) in (int, float) and isfinite(x) and 0 <= x <= 1e10
        for k, x in settings.items()
        if k != "refine"
    ) or not all(0.05 <= settings[key] <= 1 for key in ("modulus", "coupling")):
        raise ValueError("Revisa los parámetros de rigidez")
    holes = deepcopy(holes or {})
    if not isinstance(holes, dict) or any(
        not isinstance(rects, list)
        or any(
            not isinstance(rect, (list, tuple))
            or len(rect) != 4
            or not all(type(x) in (int, float) and isfinite(x) for x in rect)
            for rect in rects
        )
        for rects in holes.values()
    ):
        raise ValueError("Formato de vanos inválido")
    coarse = run(model, holes, settings)
    change = None
    final = coarse
    if settings["refine"]:
        final = run(model, holes, dict(settings, step=settings["step"] / 2))
        changes = []

        def compare(x, y):
            changes.append(abs(x - y) / max(1e-10, abs(y)))

        compare(coarse["drift"], final["drift"])
        for one, two in zip(coarse["panels"], final["panels"]):
            compare(one["base"]["shear"], two["base"]["shear"])
            for a, b in zip(one["couplings"], two["couplings"]):
                compare(a["Vu"], b["Vu"])
        change = max(changes)
    final["referenceStability"] = frame_stability.stories(model)
    final["referenceWeight"] = model["result"]["totals"][0]
    name = final["panels"][0]["host"]
    r = Review(name)
    r.bound("Deriva media máxima de piso", "NEC-SE-DS 6.3.9", final["drift"] * 100, 2, "%")
    if change is None or change > 0.05:
        r.pending(
            "Sensibilidad de malla",
            "Control numérico",
            "Repetir con paso menor. Revisar variaciones de deriva y cortantes mayores al 5 %.",
        )
    final["rows"].extend(r.rows)
    panels = [
        dict(
            host=v["host"],
            elements=len(v["cells"]),
            peakShear=v["peakShear"],
            transfer=max(t["force"] for t in v["transfers"]),
            minimum=v["base"].get("pressure", {}).get("minimum"),
        )
        for v in final["panels"]
    ]
    final.update(
        schema="lumora-wall-fem/1",
        settings=settings,
        additional=holes,
        limits=LIMITS,
        basis=BASIS,
        summary=dict(
            elements=sum(p["elements"] for p in panels),
            openings=sum(len(p["holes"]) for p in final["panels"]),
            couplings=sum(len(p["couplings"]) for p in final["panels"]),
            panels=panels,
            outside=sum(row["state"] == "FUERA" for row in final["rows"]),
            pending=sum(row["state"] == "REVISAR" for row in final["rows"]),
            drift=final["drift"],
            referenceDrift=max((row["drift"] or 0 for row in final["referenceStability"]), default=0),
            difference=change,
        ),
    )
    return final
