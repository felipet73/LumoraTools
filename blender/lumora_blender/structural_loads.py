"""NEC 2015, gravity envelopes and equivalent static forces. kN, m, s."""

from math import isfinite, pi, sqrt

BASIS = "NEC 2015 · SE-CG, SE-DS, SE-HM, SE-GC · ACI 318S-14"
ZONES = (0.15, 0.25, 0.30, 0.35, 0.40, 0.50)
# SE-DS tables 3, 4, 5. Rows in each group are Fa, Fd, Fs.
SOILS = {
    "A": ((0.9,) * 6, (0.9,) * 6, (0.75,) * 6),
    "B": ((1.0,) * 6, (1.0,) * 6, (0.75,) * 6),
    "C": (
        (1.4, 1.3, 1.25, 1.23, 1.2, 1.18),
        (1.36, 1.28, 1.19, 1.15, 1.11, 1.06),
        (0.85, 0.94, 1.02, 1.06, 1.11, 1.23),
    ),
    "D": (
        (1.6, 1.4, 1.3, 1.25, 1.2, 1.12),
        (1.62, 1.45, 1.36, 1.28, 1.19, 1.11),
        (1.02, 1.06, 1.11, 1.19, 1.28, 1.40),
    ),
    "E": ((1.8, 1.4, 1.25, 1.1, 1.0, 0.85), (2.1, 1.75, 1.7, 1.65, 1.6, 1.5), (1.5, 1.6, 1.7, 1.8, 1.9, 2.0)),
}
REGIONS = {"COAST": 1.8, "ANDES": 2.48, "EAST": 2.60}
# SE-CG table 9, selected uniform minima in kN/m² and concentrated loads in kN.
USES = {
    "HOME": ("Vivienda uni o bifamiliar", 2.0, 0.0),
    "OFFICE": ("Oficinas", 2.4, 9.0),
    "CLASS": ("Aulas", 2.0, 4.5),
    "LIBRARY": ("Sala de lectura", 2.9, 4.5),
    "FOOD": ("Comedor o restaurante", 4.8, 0.0),
    "LIGHT": ("Bodega liviana", 6.0, 0.0),
    "HEAVY": ("Bodega pesada", 12.0, 0.0),
}
SYSTEMS = {"RC": (0.055, 0.9), "WALL": (0.055, 0.75), "STEEL": (0.072, 0.8), "BRACED": (0.073, 0.75)}


def checked(x, label, lo=0.0, hi=1e9):
    if type(x) not in (int, float) or not isfinite(x) or not lo <= x <= hi:
        raise ValueError("Valor fuera de rango · " + label)
    return x


def combinations(dead, live, roof=0.0, hail=0.0, rain=0.0):
    """SE-CG §3.4. One compatible scalar gravity effect plus signed W/E multipliers.
    Full L, no optional live-load reductions. Envelop both directions, never W+E.
    """
    D, L, Lr, S, R = [
        checked(x, k) for x, k in zip((dead, live, roof, hail, rain), ("D", "L", "Lr", "S", "R"))
    ]
    top = max(Lr, S, R)
    cases = [
        ("1", 1.4 * D, 0, 0),
        ("2", 1.2 * D + 1.6 * L + 0.5 * top, 0, 0),
        ("3L", 1.2 * D + 1.6 * top + L, 0, 0),
    ]
    for sign, n in ((1, "+"), (-1, "−")):
        cases.extend(
            [
                ("3W" + n, 1.2 * D + 1.6 * top, 0.5 * sign, 0),
                ("4" + n, 1.2 * D + L + 0.5 * top, sign, 0),
                ("5" + n, 1.2 * D + L + 0.2 * S, 0, sign),
                ("6" + n, 0.9 * D, sign, 0),
                ("7" + n, 0.9 * D, 0, sign),
            ]
        )
    return cases


def spectrum(zone, soil, region, period):
    """Fundamental mode, 5% damping. The initial ramp is for higher modes only."""
    if soil not in SOILS or region not in REGIONS or zone not in range(6):
        raise ValueError("Se requiere clasificación A–E o estudio de sitio")
    checked(period, "T", 1e-7, 100)
    fa, fd, fs = (row[zone] for row in SOILS[soil])
    tc = 0.55 * fs * fd / fa
    eta = REGIONS[region]
    r = 1.5 if soil == "E" else 1.0
    sa = eta * ZONES[zone] * fa * min(1.0, (tc / period) ** r)
    return dict(Fa=fa, Fd=fd, Fs=fs, T0=0.10 * fs * fd / fa, Tc=tc, Z=ZONES[zone], eta=eta, r=r, Sa=sa)


def _response(weights, heights, stiffness, period, base):
    k = max(1.0, min(2.0, 0.75 + 0.5 * period))
    terms = [w * h**k for w, h in zip(weights, heights)]
    total = sum(terms)
    shear = base
    last = u = 0.0
    rows = []
    for w, h, k_i, a in zip(weights, heights, stiffness, terms):
        force = base * a / total
        row = dict(height=h, weight=w, force=force, shear=shear)
        if all(stiffness):
            delta = shear / k_i
            u += delta
            row.update(displacement=u, elasticDrift=delta / (h - last))
        rows.append(row)
        shear -= force
        last = h
    return k, rows


def seismic(floors, site):
    """Independent X/Y shear-building approximations, NEC-SE-DS 6.1.7 and 6.3."""
    if not 1 <= len(floors) <= 100:
        raise ValueError("Define de 1 a 100 pisos")
    heights = []
    weights = []
    for f in floors:
        h = checked(f["height"], "altura desde la base", 0.1, 500)
        if heights and h <= heights[-1]:
            raise ValueError("Las cotas deben crecer desde la base")
        heights.append(h)
        d = checked(f["dead"], "D total del piso", 0.001)
        l = checked(f["live"], "L total del piso")
        weights.append(d + (0.25 * l if f["storage"] else 0.0))
    w = sum(weights)
    importance = checked(site["importance"], "I", 1, 1.5)
    if importance not in (1.0, 1.3, 1.5):
        raise ValueError("Revisa categoría de importancia")
    phip = checked(site["plan"], "φP", 0.1, 1)
    phie = checked(site["elevation"], "φE", 0.1, 1)
    output = dict(basis=BASIS, weight=w, directions={}, warnings=[])
    warnings = output["warnings"]
    for axis in ("x", "y"):
        stiffness = [checked(f["k" + axis], "rigidez de entrepiso", 0, 1e10) for f in floors]
        if any(stiffness) and not all(stiffness):
            raise ValueError("Completa todas las rigideces en " + axis.upper() + " o deja todas en cero")
        reduction = checked(site["r" + axis], "R", 1, 8)
        system = site["system" + axis]
        if system not in SYSTEMS:
            raise ValueError("Sistema desconocido")
        ct, alpha = SYSTEMS[system]
        empirical = ct * heights[-1] ** alpha
        period = empirical
        rayleigh = None
        if all(stiffness):
            # Trial force distribution using method 1 and linear shear springs in series.
            _, trial = _response(weights, heights, stiffness, empirical, w)
            rayleigh = (
                2
                * pi
                * sqrt(
                    sum(r["weight"] * r["displacement"] ** 2 for r in trial)
                    / (9.80665 * sum(r["force"] * r["displacement"] for r in trial))
                )
            )
            period = min(1.3 * empirical, rayleigh)
            if period < rayleigh:
                warnings.append(axis.upper() + " · T limitado a 1,30 Ta")
        else:
            warnings.append(axis.upper() + " · faltan rigideces, sin cálculo de derivas")
        sp = spectrum(site["zone"], site["soil"], site["region"], period)
        local = checked(site["sa" + axis], "Sa de sitio", 0, 20)
        if (importance > 1 or site["specific"]) and not local:
            raise ValueError(
                "Introduce Sa de estudio de sitio en " + axis.upper() + f" para T = {period:.4f} s"
            )
        sa = max(sp["Sa"], local)
        base = w * importance * sa / (reduction * phip * phie)
        k, rows = _response(weights, heights, stiffness, period, base)
        for i, r in enumerate(rows):
            if "elasticDrift" in r:
                r["drift"] = 0.75 * reduction * r["elasticDrift"]
                if r["drift"] > 0.02:
                    warnings.append(f"{axis.upper()} · deriva superior al 2 % en piso {i + 1}")
        output["directions"][axis] = dict(
            spectrum=sp,
            usedSa=sa,
            empirical=empirical,
            rayleigh=rayleigh,
            period=period,
            k=k,
            base=base,
            overturning=sum(r["force"] * r["height"] for r in rows),
            rows=rows,
        )
        if all(stiffness):
            if site["specific"] or importance > 1 or local:
                warnings.append(
                    axis.upper() + " · se necesita espectro de sitio completo para análisis modal"
                )
                continue
            modal = _modal(weights, heights, stiffness, site, importance / (reduction * phip * phie), base)
            modal["drifts"] = [0.75 * reduction * r for r in modal["elasticDrifts"]]
            if max(modal["drifts"]) > 0.02:
                warnings.append(axis.upper() + " · deriva modal superior al 2 %")
            output["directions"][axis]["modal"] = modal
    if min(phip, phie) < 1 or site.get("irregular"):
        warnings.append("Irregularidad · comprobar respuesta espacial y torsión")
    output["scope"] = (
        "Método estático y comparación modal si hay rigideces y espectro general. Verificar sistema, R, microzonificación, torsión, P-Δ, modos y efectos ortogonales."
    )
    return output


def _modal(weights, heights, stiffness, site, scale, static):
    """Fixed base with one horizontal degree of freedom per floor. SE-DS §6.2.2.
    Normalized eigenvectors in mass coordinates. Combine signed modal responses
    before taking magnitudes. Peak floor shears are not simultaneous forces.
    """
    import numpy as np

    mass = np.array(weights) / 9.80665
    diff = np.eye(len(weights)) - np.eye(len(weights), k=-1)
    root = np.sqrt(mass)
    k = diff.T @ (np.array(stiffness)[:, None] * diff)
    try:
        eigen, vec = np.linalg.eigh(k / np.outer(root, root))
    except np.linalg.LinAlgError as exc:
        raise ValueError("No se pudieron resolver los modos. Revisa masas y rigideces") from exc
    if eigen[0] <= 1e-12 * eigen[-1]:
        raise ValueError("Rigideces o masas mal condicionadas para el cálculo modal")
    omega = np.sqrt(eigen)
    factors = vec.T @ root
    fractions = np.square(factors) / sum(mass)
    if abs(float(fractions.sum()) - 1) > 1e-7:
        raise ValueError("Masa modal inconsistente")
    modes = []
    for i, freq in enumerate(omega):
        t = float(2 * pi / freq)
        sp = spectrum(site["zone"], site["soil"], site["region"], t)
        sa = sp["Sa"]
        if i and t < sp["T0"]:
            sa = sp["Z"] * sp["Fa"] * (1 + (sp["eta"] - 1) * t / sp["T0"])
        modes.append(dict(period=t, Sa=sa, massRatio=float(fractions[i])))
    # Elastic accelerations in m/s². Equivalent signed forces in kN.
    accelerations = 9.80665 * np.array([m["Sa"] for m in modes])
    forces = root[:, None] * vec * (factors * accelerations)
    shears = np.cumsum(forces[::-1, :], axis=0)[::-1, :]
    # Complete quadratic combination (CQC), 5% damping in every mode.
    ratio = omega[:, None] / omega
    z2 = 0.05**2
    rho = 8 * z2 * (1 + ratio) * ratio**1.5 / ((1 - ratio**2) ** 2 + 4 * z2 * ratio * (1 + ratio) ** 2)

    def cqc(x):
        return np.sqrt(np.maximum(0, np.sum((x @ rho) * x, axis=1)))

    elastic = cqc(shears)
    minimum = 0.85 if min(site["plan"], site["elevation"]) < 1 or site.get("irregular") else 0.80
    adjustment = max(1.0, minimum * static / (float(elastic[0]) * scale))
    factor = scale * adjustment
    delta = shears / np.array(stiffness)[:, None]
    return dict(
        modes=modes,
        participation=float(fractions.sum()),
        elasticBase=float(elastic[0]),
        minimumRatio=minimum,
        adjustment=adjustment,
        base=float(elastic[0] * factor),
        shears=(elastic * factor).tolist(),
        displacements=(cqc(np.cumsum(delta, axis=0)) * factor).tolist(),
        elasticDrifts=(cqc(delta) * factor / np.diff([0.0, *heights])).tolist(),
    )
