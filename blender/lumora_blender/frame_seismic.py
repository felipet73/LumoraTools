"""Pairwise lateral response on the common frame, mass model and signed load basis."""

from itertools import combinations
from math import fsum, hypot

import numpy as np

from . import frame_modes


def static_vector(model, vectors):
    """[Vx,Vy,d1x,d1y,...] in kN and ppm. Never infer absent restraints from symmetry."""
    supports = [vectors.get(("reaction", n["id"], None)) for n in model["nodes"] if n["support"]]
    values = [None, None]
    if supports and all(r is not None for r in supports):
        values = [-fsum(r[i] for r in supports) for i in (0, 1)]
    for index in range(1, len(model["result"]["floors"]) + 1):
        drift = vectors.get(("drift", index, None))
        values.extend([d * 1e6 for d in drift] if drift is not None else [None, None])
    return values


def combine(vectors, terms):
    result = []
    for columns in zip(*(vectors[c] for c in terms)):
        engine = []
        for row in zip(*columns):
            engine.append(None if None in row else fsum(k * v for k, v in zip(terms.values(), row)))
        result.append(engine)
    return result


def metric(label, unit, a, b, limits, valid=True):
    row = dict(label=label, unit=unit, a=a, b=b, delta=None, limit=None, state="Pendiente")
    if a is None or b is None or not valid:
        return row
    # Participation is already a percentage. Its margin is in percentage points.
    if unit == "%":
        margin = limits["pp"]
    else:
        absolute = limits["ratio"] * 1e6 if unit == "ppm" else limits[unit]
        margin = absolute + limits["percent"] / 100 * max(abs(a), abs(b))
    return dict(row, delta=b - a, limit=margin, state="Revisar" if abs(b - a) > margin else "Dentro")


def group(case, rows, notes):
    return dict(
        case=case,
        rows=rows,
        notes=list(dict.fromkeys(notes)),
        outside=sum(r["state"] == "Revisar" for r in rows),
        missing=sum(r["state"] == "Pendiente" for r in rows),
    )


def static_group(case, labels, a, b, limits, common):
    rows = [
        metric(label, "kN" if i < 2 else "ppm", x, y, limits)
        for i, (label, x, y) in enumerate(zip(labels, a, b))
    ]
    shear, drift = rows[:2], rows[2:]
    notes = []
    complete = all(r["state"] != "Pendiente" for r in shear)
    changed = any(r["state"] == "Revisar" for r in shear)
    if not complete:
        notes.append(
            "Faltan reacciones de apoyo. Comprueba la selección de la base y la exportación de cada caso activo."
        )
    elif changed:
        na, nb = hypot(*a[:2]), hypot(*b[:2])
        near = max(r["limit"] for r in shear)
        if min(na, nb) > near and hypot(a[0] + b[0], a[1] + b[1]) <= near:
            notes.append(
                "Cortantes opuestos de magnitud similar. Revisa el signo de las reacciones y el sentido de la carga."
            )
        elif min(na, nb) > near and hypot(abs(a[0]) - abs(b[1]), abs(a[1]) - abs(b[0])) <= near:
            notes.append(
                "Las componentes del cortante parecen intercambiadas. Revisa los ejes X e Y y la rotación del modelo."
            )
        elif min(na, nb) > 0 and 990 <= max(na, nb) / min(na, nb) <= 1010:
            notes.append(
                "El cortante cambia por un factor cercano a 1000. Comprueba la conversión entre N y kN."
            )
        else:
            notes.append(
                "Cambia el cortante basal. Contrasta las cargas laterales aplicadas, los factores y los apoyos que reciben la carga."
            )
    if not common:
        notes.append(
            "Los apoyos no tienen una cota común. Define la base de referencia para comparar derivas."
        )
    elif any(r["state"] == "Pendiente" for r in drift):
        notes.append(
            "Faltan desplazamientos o alturas válidas para la deriva. Revisa ambos niveles del entrepiso y los casos activos."
        )
    critical = max(
        (r for r in drift if r["state"] == "Revisar"), key=lambda r: abs(r["delta"]), default=None
    )
    if critical:
        prefix = critical["label"] + ". "
        if complete and not changed:
            notes.append(
                prefix
                + "El cortante coincide pero cambia la deriva. Revisa diafragmas, rigidez fisurada, liberaciones y continuidad de ese piso."
            )
        elif complete:
            notes.append(
                prefix
                + "También cambia el cortante. Verifica primero el reparto de cargas por nivel antes de atribuirlo a la rigidez."
            )
        else:
            notes.append(
                prefix
                + "Revisa los desplazamientos de los nudos y completa las reacciones antes de evaluar la rigidez."
            )
    return group(case, rows, notes)


def participation(spec, modes):
    """Effective modal mass divided by participating-DOF mass per excitation axis."""
    masses = np.asarray(spec["masses"], dtype=float)
    axes = np.asarray(spec["dofs"])[:, 1]
    shapes = np.asarray(modes["shapes"], dtype=float)
    norm = (shapes**2) @ masses
    result = []
    for axis in (0, 1):
        direction = masses * (axes == axis)
        fraction = (shapes @ direction) ** 2 / (norm * direction.sum())
        result.append((100 * fraction).tolist())
    return list(zip(*result))


def modal_group(model, engines, i, j, limits, base_matches):
    modal = model["result"].get("modal")
    a, b = engines[i], engines[j]
    rows, notes = [], []
    label = "Modal XY"
    if not modal or not modal.get("shapes"):
        return group(
            label,
            [metric("Modal XY", "s", None, None, limits)],
            [
                "Sin base modal común. Comprueba las masas, la estabilidad y la convergencia de los modos XY."
            ],
        )
    spec = modal["spec"]
    ma, mb = (participation(spec, m) if m.get("shapes") else [] for m in (a, b))
    if not ma or not mb:
        notes.append(
            "Falta la flexibilidad de un motor. Revisa la revisión del paquete y el máximo de 192 cargas unitarias externas."
        )
    if ma and mb:
        matches = (
            base_matches[j - 1]
            if i == 0
            else frame_modes.assign(a, b, np.sqrt(spec["masses"]), limits["mac"])
        )
    else:
        matches = [
            dict(index=k + 1 if mb else None, state="Pendiente", mac=None)
            for k in range(max(len(ma), len(mb), 1))
        ]

    def mass_rows(name, indices_a, indices_b, valid):
        for axis in range(2):
            totals = [
                fsum(values[k][axis] for k in ids) if ids else None
                for values, ids in ((ma, indices_a), (mb, indices_b))
            ]
            rows.append(metric(name + " · masa " + "XY"[axis], "%", *totals, limits, valid))

    used = set()
    for k, item in enumerate(matches):
        if k in used:
            continue
        ia = [k] if k < len(ma) else []
        ib = [item["index"] - 1] if item["index"] else []
        valid = item["state"] == "Dentro"
        quality = item["mac"]
        if item["state"] == "Grupo por revisar":
            cluster = [n for n, t in enumerate(a["periods"]) if frame_modes._close(t, a["periods"][k])]
            if (
                len(cluster) > 1
                and all(matches[n].get("subspace", -1) >= limits["mac"] for n in cluster)
                and not used.intersection(cluster)
            ):
                ia, ib = cluster, sorted(matches[n]["index"] - 1 for n in cluster)
                used.update(ia)
                quality = min(matches[n]["subspace"] for n in cluster)
                valid = True
                notes.append(
                    "Modos próximos con subespacio compatible. Se comparan los períodos ordenados y la masa conjunta del grupo."
                )
            else:
                notes.append(
                    "Hay períodos próximos sin un subespacio común fiable. Revisa el grupo completo y el número de modos extraídos."
                )
        elif item["state"] == "Revisar":
            notes.append(
                "El MAC es inferior al mínimo. Revisa la orientación de los ejes, los diafragmas y las conexiones antes de comparar modos."
            )
        elif item["state"] == "Pendiente" and ma and mb:
            notes.append(
                "Los motores entregan distinto número de modos. Revisa restricciones y grados de libertad activos."
            )

        def mode_name(ids):
            return "+".join(str(n + 1) for n in ids) or "—"

        name = "Modo " + mode_name(ia) + " ↔ " + mode_name(ib)
        for n in range(max(1, len(ia))):
            ta = a["periods"][ia[n]] if ia else None
            tb = b["periods"][ib[n]] if ib else None
            row = metric(name + " · T" + (str(n + 1) if len(ia) > 1 else ""), "s", ta, tb, limits, valid)
            if quality is not None:
                row["mac"] = quality
            rows.append(row)
        mass_rows(name, ia, ib, valid)
    if ma or mb:
        mass_rows("Acumulada", range(len(ma)), range(len(mb)), all(r["state"] != "Pendiente" for r in rows))
    changed = [r for r in rows if r["state"] == "Revisar"]
    period = next((r for r in changed if r["unit"] == "s"), None)
    if period:
        if period.get("mac", 0) >= 0.98:
            ratio = (period["a"] / period["b"]) ** 2
            notes.append(
                f"{period['label']} con formas similares y masa común. Relación de rigidez modal B/A ≈ {ratio:.4g}. Contrasta E, inercias, fisuración y apoyos."
            )
        else:
            notes.append(
                "Cambian los períodos. Revisa primero el emparejamiento de las formas y las condiciones de borde."
            )
    if any(r["unit"] == "%" for r in changed):
        notes.append(
            "La masa efectiva cambia con la misma matriz de masas. Revisa el acoplamiento torsional, la orientación y las restricciones de diafragma."
        )
    return group(label, rows, notes)


def spectrum_groups(a, b, limits):
    from .frame_nec import SIGNS, METHODS

    notes = []
    for data in (a, b):
        if not data or not data.get("combined"):
            notes.append("Falta la respuesta excéntrica de un motor. Revisa cobertura, flexibilidad XY e interfaces.")
        if data:
            notes.extend(data["warnings"])
    for method in METHODS:
        for key in SIGNS:
            cases = [d.get("cases", {}).get(key, {}).get("rows", []) for d in (a, b)]
            rows = []
            for i in range(max(map(len, cases))):
                ends = [c[i] if i < len(c) else {} for c in cases]
                for label, field, unit in (("Excentricidad", "e", "m"), ("Ax", "Ax", "ratio"),
                                           ("Qi", "q", "ratio"), ("fP-Δ", "factor", "ratio"),
                                           ("Cortante", "shear", "kN"), ("Vuelco", "moment", "kN·m"),
                                           ("Torsión", "torque", "kN·m"), ("Deriva borde −", "low", "ppm"),
                                           ("Deriva borde +", "high", "ppm")):
                    values = [r.get(field, r.get(method, {}).get(field)) for r in ends]
                    if unit == "ppm":
                        values = [v * 1e6 if v is not None else None for v in values]
                    rows.append(metric(f"Piso {i+1} · {label}", unit, *values, limits))
            yield group(f"NEC {method} · {key}", rows or [metric(key, "kN", None, None, limits)], notes)
        for rule, title in (("independent", "Ejes independientes"), ("srss", "Raíz X² + Y²")):
            cases = [d.get("combined", {}).get(method, {}).get(rule, []) for d in (a,b)]
            rows = []
            for i in range(max(map(len, cases))):
                ends = [c[i] if i < len(c) else {} for c in cases]
                rows.append(metric(f"Piso {i+1} · Torsión", "kN·m", *[r.get("torque") for r in ends], limits))
                for axis in ("x","y"):
                    for field,label,unit in (("shear","Cortante","kN"), ("moment","Vuelco","kN·m"), ("drift","Deriva de borde","ppm")):
                        values = [r.get(axis,{}).get(field) for r in ends]
                        if unit == "ppm":
                            values = [v * 1e6 if v is not None else None for v in values]
                        rows.append(metric(f"Piso {i+1} · {label} {axis.upper()}", unit, *values, limits))
            yield group(f"NEC {method} · {title}", rows or [metric(title, "kN", None, None, limits)], notes)


def assess(model, study, static, factors):
    engines = [model["result"].get("modal"), *study["reports"]]
    limits = study["limits"]
    pairs = [
        dict(pair=[i, j], groups=[modal_group(model, engines, i, j, limits, study["matches"])])
        for i, j in combinations(range(len(engines)), 2)
    ]
    common = len({n["xyz"][2] for n in model["nodes"] if n["support"]}) == 1
    labels = ["Cortante basal X", "Cortante basal Y"]
    for k, f in enumerate(model["result"]["floors"], 1):
        labels.extend(f"Piso {k} · z {f['z']:g} m · deriva {axis}" for axis in "XY")
    for case in [*static, *factors]:
        values = static[case] if case in static else combine(static, factors[case])
        for pair in pairs:
            i, j = pair["pair"]
            pair["groups"].append(static_group(case, labels, values[i], values[j], limits, common))
    if "nec" in model["result"]:
        spectra = [model["result"]["nec"], *[report.get("nec", {}) for report in study["reports"]]]
        for pair in pairs:
            i, j = pair["pair"]
            pair["groups"].extend(spectrum_groups(spectra[i], spectra[j], limits))
    if len(engines) == 3:
        # Localise discrepancies only with complete coverage for all three comparisons.
        for groups in zip(*(p["groups"] for p in pairs)):
            if any(g["missing"] for g in groups) or sum(bool(g["outside"]) for g in groups) != 2:
                continue
            agreed = next(p["pair"] for p, g in zip(pairs, groups) if not g["outside"])
            names = study["sources"]
            first, second = agreed
            third = next(i for i in range(3) if i not in agreed)
            for item in groups:
                if item["outside"]:
                    item["notes"].append(
                        f"En este grupo coinciden {names[first]} y {names[second]}. Revisa primero la configuración de {names[third]}."
                    )
    return pairs


def csv_rows(study):
    from .frame_benchmark import owner

    yield (
        "revision",
        "motor A",
        "motor B",
        "caso",
        "magnitud",
        "unidad",
        "A",
        "B",
        "B-A",
        "margen",
        "estado",
        "MAC o subespacio",
        "hipotesis del caso",
    )
    for pair in study["seismic"]:
        a, b = (owner(study["sources"][i]) if i else "Blender" for i in pair["pair"])
        for item in pair["groups"]:
            for r in item["rows"]:
                yield (
                    study["revision"],
                    a,
                    b,
                    item["case"],
                    r["label"],
                    r["unit"],
                    r["a"],
                    r["b"],
                    r["delta"],
                    r["limit"],
                    r["state"],
                    r.get("mac"),
                    " ".join(item["notes"]),
                )
