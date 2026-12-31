"""Preliminary special rectangular cantilevers. kN, kN m, mm and MPa.
Screening of one continuous pier per host, without openings or coupling beams.
"""

from math import sqrt, hypot
from . import steel_biaxial, steel_capacity, frame_stability, frame_design
from .steel_checks import Review, area, development
from .structural_concrete import FY

EDGE = "NEC-HM 6.1.5 · ACI 18.10.6"
SHEAR = "NEC-HM 5.3 · ACI 18.10.4"
JOINT = "NEC-HM 5.5 · ACI 22.9"
FLEX = "NEC-HM 6.1 · ACI 18.10.5 y 22.4"


def demands(model, p):
    """Local x=up, y=global Y, z=global -X. Retain simultaneous strong/weak actions."""
    bars = sorted(
        (b for b in model["bars"] if b.get("wall") and b["name"] == p["name"]), key=lambda b: b["start"][2]
    )
    if not bars or not model["result"].get("seismic"):
        raise ValueError("Calcula el muro y activa el sismo en ambos ejes")
    if any("spectral" in bar and bar["spectral"] is None for bar in bars):
        raise ValueError("Muro con vanos o membrana. Comprueba la envolvente en su modelo local.")
    cases = model["result"]["cases"]
    axis = int(p["size"][1] > p["size"][0])
    k = "xy"[axis]
    a, b = (1, 2) if axis else (2, 1)
    loads, base = {}, {}
    cuts = []
    for i, bar in enumerate(bars):
        for j, x in enumerate((0, bar["length"])):
            f = steel_capacity.section(bar, x)
            for case, v in cases.items():
                if not case[0].isdigit() and case not in ("D", "Servicio D+L"):
                    continue
                forces = f @ v
                pu, v1, v2, m1, m2 = map(
                    float, (-forces[0], forces[a], forces[b], forces[6 - a], forces[6 - b])
                )
                if i == j == 0:
                    base[case] = (pu, v1, v2, m1, m2, v[0])
                if case[0].isdigit():
                    label = f"{case} · T{i + 1} {'ij'[j]}"
                    loads[label] = (pu, m2, m1)
                    cuts.append((label, pu, v1, v2, m1, m2, frame_design.seismic(v)))
    seismic = [vals for name, vals in base.items() if frame_design.seismic(cases[name])]
    if not seismic:
        raise ValueError("Sin combinaciones sísmicas")
    # A floor connection receives the jump in shear in the SAME combination.
    # At roof level the upper section has zero forces.
    transfers = []
    for i, bar in enumerate(bars):
        jump = steel_capacity.section(bar, bar["length"])
        if i + 1 < len(bars):
            if bar["j"] != bars[i + 1]["i"]:
                raise ValueError("El muro no es continuo entre plantas")
            jump -= steel_capacity.section(bars[i + 1], 0)
        if bar.get("spectral"):
            # Use the combination of modal jumps, never the difference of peaks.
            jump[1, 10], jump[2, 11] = bar["spectral"]["jump"]
        force, case = max((hypot(*(jump[1:3] @ v)), name) for name, v in cases.items() if name[0].isdigit())
        transfers.append(dict(z=bar["end"][2], case=case, force=force))
    # Top displacement relative to support, amplified by the global action factor.
    du = model["nodes"][bars[-1]["j"]]["displacements"][axis][5 + axis]
    mag = max(
        (row["factor"] for row in frame_stability.stories(model) if row["action"] == "E" + k.upper()),
        default=1,
    )
    R = model["input"]["site"]["r" + k]
    return dict(
        loads=loads,
        transfers=transfers,
        cuts=cuts,
        base=base,
        period=model["result"]["seismic"]["directions"][k]["period"],
        length=max(b["length"] for b in bars),
        R=R,
        drift=max(
            0.75 * R * abs(du) * mag / p["size"][2],
            max((v for _, direction, v in frame_design.drifts(model["result"])
                 if bar.get("spectral") and direction == k and v is not None), default=0),
        ),
        V=max(abs(row[1]) for row in seismic),
        M=max(abs(row[3]) for row in seismic),
        axial=tuple(sorted({row[0] for row in seismic})),
    )


def envelope(q, mpr):
    # NEC-HM 5.3.1. Never reduce elastic demand for short periods.
    T = q["period"]
    c2 = max(0, min(1.15, 0.067 + 0.4 * (T - 0.5)))
    phi = max(1, mpr / q["M"])
    omega = 1 + q["R"] / 2 / phi * c2
    vb = phi * omega * q["V"]
    return phi, omega, vb, vb * max(0.3, 0.9 - 0.3 * T)


def boundary(r, c, fc, q, neutral, sigma):
    w, h, H = c["width"], c["depth"], c["length"]
    o = c["options"]
    b, d, t, s = o["edge"], o["main"], o["tie"], o["pitch"]
    limit = w / (600 * max(0.007, q["drift"]))
    needed = neutral >= limit or sigma > 0.2 * fc
    r.add(
        "Bordes especiales",
        EDGE,
        "OK",
        f"{'Requeridos' if needed else 'Previstos'} · c {neutral:.1f} / {limit:.1f} mm · compresión {sigma:.2f} / {0.2 * fc:.2f} MPa · deriva {q['drift']:.3%}",
    )
    r.bound("Extensión horizontal de borde", EDGE, b, max(neutral - w * 0.1, neutral / 2) + 1, minimum=True)
    if needed:
        r.bound("Extensión vertical de borde", EDGE, H, max(w, 250 * q["M"] / q["V"]) + 1, minimum=True)
        r.bound("Espesor del borde", EDGE, h, q["length"] * 1000 / 16, minimum=True)
    hx = max(b, h) - 2 * c["bars"][0][2]
    r.bound("Ramas del estribo", EDGE, hx, 350)
    r.bound(
        "Paso de confinamiento",
        EDGE,
        s,
        min(min(h, b) / 4, 6 * d, max(100, min(150, 100 + (350 - hx) / 3))),
    )
    core = (b - 2 * c["cover"]) * (h - 2 * c["cover"])
    demand = max(0.3 * (b * h / core - 1), 0.09) * s * fc / FY
    for label, span in (("largo", b), ("espesor", h)):
        r.bound(
            "Confinamiento Ash · " + label,
            "NEC-HM 4.3.4",
            2 * area(t),
            demand * (span - 2 * c["cover"]),
            "mm²",
            True,
        )
    # Four corner bars per end, no web steel credited to the end couple.
    lever = (w - b) / 1000
    tension = max(abs(m) / lever - p / 2 for _, p, _, _, m, _, _ in q["cuts"])
    r.bound("Tracción de borde", EDGE, max(tension, 0), 0.9 * 4 * area(d) * FY / 1000, "kN")
    r.bound("Luz entre verticales", "ACI 25.2", c["clearance"], max(40, 1.5 * d), minimum=True)
    return needed


def anchorage(c, fc):
    return max(
        300,
        1.25
        * max(
            development(d, fc, min(x, y, c["width"] - x, c["depth"] - y, (c["clearance"] + d) / 2))
            for _, d, x, y in c["bars"]
        ),
    )


def verify(p, c, q):
    r = Review(p["name"])
    fc = p["fc"]
    w, h, H = c["width"], c["depth"], c["length"]
    o = c["options"]
    steel = tuple(sorted((x, area(d)) for _, d, x, y in c["bars"]))
    data = dict(
        host=p["name"],
        thickness=h,
        boundary=o["edge"],
        embed=o["embed"],
        axialMax=max(v[0] for v in q["loads"].values()),
    )
    if min(q["V"], q["M"]) < 1e-6:
        raise ValueError("Sin cortante o momento sísmico de base para calcular sobrerresistencia")
    critical, invalid = steel_biaxial.evaluate(c, fc, q["length"], q["loads"])
    data["critical"] = critical
    r.check(
        "Flexocompresión P–M débil–M fuerte",
        FLEX,
        critical is not None and critical["ratio"] <= 1,
        f"{critical['case']} · Pu {critical['Pu']:.1f} kN · Md {critical['designX']:.1f} / {critical['designY']:.1f} kN m · uso {critical['ratio']:.1%}"
        if critical
        else "Fuera del dominio o inestabilidad local · " + invalid,
        critical and critical["ratio"],
    )
    cn = steel_capacity.strength(h, w, steel, fc, data["axialMax"], neutral=True)
    probable = [steel_capacity.strength(h, w, steel, fc, p, probable=True) for p in q["axial"]]
    if cn is None or None in probable:
        r.check("Eje neutro y momento probable", FLEX, False, "No se encontró equilibrio de la sección")
        return r, data
    phi, omega, vb, vt = envelope(q, max(probable))
    vu = max(vb, max(abs(v) for _, _, v, *_ in q["cuts"]))
    rho_h = 2 * area(o["web"]) / (o["spacing"] * h)
    rho_v = 2 * area(o["web"]) / (c["verticalStep"] * h)
    r.bound("Malla horizontal", EDGE, rho_h * 100, 0.25, "%", True)
    r.bound("Malla vertical", EDGE, rho_v * 100, max(0.25, rho_h * 100 if H <= 2 * w else 0), "%", True)
    r.bound("Paso de doble malla", "NEC-HM 6.1.3", max(c["verticalStep"], o["spacing"]), 250)
    alpha = max(1 / 6, min(0.25, 0.25 - (H / w - 1.5) / 6))
    capacity = 0.60 * w * h * min(2 * sqrt(fc) / 3, alpha * sqrt(fc) + rho_h * FY) / 1000
    r.check(
        "Cortante en el plano",
        SHEAR,
        vu <= capacity,
        f"Vu {vu:.1f} / {capacity:.1f} kN · uso {vu / capacity:.1%} · V superior {vt:.1f} kN",
        vu / capacity,
    )
    r.add(
        "Amplificación basal",
        SHEAR,
        "OK",
        f"V {q['V']:.1f} kN · M {q['M']:.1f} · Mpr {max(probable):.1f} kN m · factor {phi:.3f} · dinámico {omega:.3f}",
    )
    transverse = max(abs(row[3]) for row in q["cuts"])
    if min(v[0] for v in q["loads"].values()) >= 0:
        r.bound(
            "Cortante fuera del plano",
            "ACI 22.5",
            transverse,
            0.6 * 0.17 * sqrt(fc) * w * (h - c["bars"][0][3]) / 1000,
            "kN",
        )
    else:
        r.pending("Cortante fuera del plano", "ACI 22.5", "Revisar tracción axial simultánea.")
    sigma = max(
        p * 1000 / (w * h) + 6e6 * (abs(m1) / w + abs(m2) / h) / (w * h)
        for _, p, _, _, m1, m2, seis in q["cuts"]
        if seis
    )
    needed = boundary(r, c, fc, q, cn, sigma)
    data.update(
        c=cn,
        required=needed,
        stress=sigma,
        overstrength=phi,
        omega=omega,
        Vu=vu,
        Vtop=vt,
        phiVn=capacity,
        shear=vu / capacity,
    )
    # Specify clean, intentionally roughened 6 mm normal-weight joints (mu=1).
    # Reserve steel for concurrent tension and an approximate pair of internal
    # couples before checking friction. Do not credit permanent compression.
    av = sum(a for x, a in steel)
    joint = max(hypot(vu, v2) for _, _, _, v2, *_ in q["cuts"])
    cover = c["bars"][0][3]
    reserve = max(
        (max(0, -p) + abs(m1) * 1000 / (w - o["edge"]) + abs(m2) * 1000 / (h - 2 * cover)) / 0.75
        for _, p, _, _, m1, m2, _ in q["cuts"]
    )
    force = max(0, av * FY - 1000 * reserve)
    limit = 0.6 * min(0.8 * force + 2.8 * w * h, force, w * h * min(0.2 * fc, 5.5)) / 1000
    data.update(roughness=6, reservedSteel=reserve * 1000 / FY)
    r.add(
        "Acero de junta",
        JOINT,
        "REVISAR",
        f"Especificar junta limpia con rugosidad mínima de 6 mm. Reserva estimada para tracción y flexión {data['reservedSteel']:.0f} mm² de {av:.0f} mm². Verificar equilibrio y desarrollo.",
    )
    r.bound("Juntas de piso y base · fricción", JOINT, joint, limit, "kN")
    data.update(joint=joint, jointCapacity=limit)
    data["transfers"] = []
    for transfer in q["transfers"]:
        tie_area = transfer["force"] * 1000 / (0.9 * FY)
        data["transfers"].append(dict(transfer, tieArea=tie_area))
        r.pending(
            f"Conexión a {transfer['z']:+.2f} m",
            "NEC-HM 5.4 · ACI 18.12",
            f"{transfer['case']} · transferencia {transfer['force']:.1f} kN. Tirante equivalente {tie_area:.0f} mm² antes de amplificar. Definir colectores, anclajes de losa y acople.",
        )

    r.pending(
        "Modelo de superficie",
        FLEX,
        "Verificar torsión, cortante transversal, pandeo, aberturas, continuidad, rótula y envolvente de momentos por capacidad.",
    )
    return r, data
