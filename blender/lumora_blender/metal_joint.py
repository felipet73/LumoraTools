"""Two symmetric welded end plates. Dimensions in mm, N, MPa."""

from math import ceil, pi
from .metal_member import GRADES, fillet_limits, fillet_per_mm

# Metric standard holes, AISC 360-16 Table J3.3M.
HOLE = {16: 18, 20: 22, 22: 24, 24: 27, 27: 30, 30: 33}
# AISC Table J3.1M, Group A, kN.
PRETENSION = {16: 91, 20: 142, 22: 176, 24: 205, 27: 267, 30: 326}


def pattern(section, diameter, rows, thickness, weld):
    h, b, tw, tf = section
    if diameter not in HOLE or rows not in (4, 6, 8) or not 8 <= thickness <= 64 or not 3 <= weld <= 24:
        raise ValueError("Revisa diámetro, filas, espesor de placa y cateto")
    edge = ceil(max(40, 1.75 * diameter) / 5) * 5
    offset = ceil(max(40, 1.5 * diameter + weld + 5) / 5) * 5
    half = ceil(max(0.34 * b, tw / 2 + offset, 1.5 * diameter) / 5) * 5
    inner = h / 2 - tf - offset
    outer = h / 2 + offset
    if inner * 2 / (rows - 3) < 3 * diameter:
        raise ValueError("No caben las filas de pernos entre las alas")
    zs = [-outer] + [-inner + 2 * inner * i / (rows - 3) for i in range(rows - 2)] + [outer]
    return dict(
        width=max(2 * (half + edge), b + 2 * (weld + 5)),
        height=2 * (outer + edge),
        ys=[-half, half],
        zs=zs,
        diameter=diameter,
        rows=rows,
        hole=HOLE[diameter],
        thickness=thickness,
        weld=weld,
    )


def check(section, p, actions, options):
    """Screen one concentric end splice, symmetric bearing bolts, one shear plane.
    No credit for favourable axial compression, inner bolt tension or friction.
    """
    h, b, tw, tf = section
    fy, fu = GRADES[options["grade"]]
    t, d, weld = p["thickness"], p["diameter"], p["weld"]
    H, B, ys, zs = p["height"], p["width"], p["ys"], p["zs"]
    rows = len(zs)
    edge = H / 2 - zs[-1]
    gauge = ys[1] - ys[0]
    side = (B - gauge) / 2
    pitch = min(v - u for u, v in zip(zs, zs[1:]))
    hole = p["hole"]
    deduction = hole + 2
    ab = pi * d * d / 4
    # AISC J3.2, Group A (A325M), threads included in shear plane.
    fnt, fnv = 620.0, 372.0
    vc = 0.75 * fnv * ab
    clear = min(edge - hole / 2, pitch - hole)
    bearing = 0.75 * fu * t * min(1.2 * clear, 2.4 * d)
    gross = 0.6 * fy * B * t
    net = 0.75 * 0.6 * fu * (B - 2 * deduction) * t
    # J4.3. Two shear planes around the group, and a path to the free side.
    length = edge + zs[-1] - zs[0]
    agv = length * t
    anv = (length - (rows - 0.5) * deduction) * t
    shear = 0.6 * min(fu * anv, fy * agv)
    block = 0.75 * min(
        2 * shear + 0.5 * fu * (gauge - deduction) * t, 2 * (shear + 0.5 * fu * (side - deduction / 2) * t)
    )
    # Per bolt, cantilever strip from the outside face of the flange.
    lever = zs[-1] - h / 2
    effective = min(gauge, 2 * side, 2 * lever) - deduction
    bend = 0.9 * fy * effective * t * t / 4 / lever
    lo, hi = fillet_limits(min(t, tw, tf), max(t, tw, tf))
    unit = fillet_per_mm(weld, fy, fu)
    web = unit * 2 * (h - 2 * tf - 4 * weld)
    flange = unit * (2 * b - tw - 8 * weld)
    shortest = min((b - tw) / 2 - weld, h - 2 * tf - 2 * weld)
    if min(bend, web, flange, block, bearing, net, hi, shortest, effective) <= 0:
        raise ValueError("Sección neta, soldadura o distancia a borde insuficiente")
    # Preferred pitch of 3 diameters. Maximum spacing for protected components.
    checks = {
        "J3 · separación mínima": 3 * d / min(pitch, gauge),
        "J3 · separación máxima": max(gauge, max(v - u for u, v in zip(zs, zs[1:]))) / min(24 * t, 300),
        "J3 · borde máximo": max(side, edge) / min(12 * t, 150),
        "J2 · filete mínimo": lo / weld,
        "J2 · filete máximo": weld / hi,
        "J2 · longitud de retorno": 4 * weld / shortest,
    }
    governing = {key: "Geometría" for key in checks}
    capacities = dict(
        pretension=1000 * PRETENSION[d],
        boltShear=vc,
        boltTension=0.75 * ab * fnt,
        bearing=bearing,
        gross=gross,
        net=net,
        block=block,
        bending=bend,
        webWeld=web,
        flangeWeld=flange,
    )
    details = []
    for case, n, m, v in actions:
        # One exterior row takes the entire tensile flange force plus a specified
        # allowance for prying. Its value still requires a T-stub assessment.
        force = abs(m) / (h - tf) + max(0, -n) / 2
        tension = force / 2 * options["prying"]
        shear = abs(v) / (2 * rows)
        fnt_eff = max(0, min(fnt, 1.3 * fnt - fnt * shear / (0.75 * fnv * ab)))
        # Additional Class A slip screen. Standard holes, one plane, no
        # fillers. Conservatively charge the peak tension to every bolt.
        slip = 0.30 * max(0, 1.13 * capacities["pretension"] - tension)
        demand = {
            "J3.8/9 · deslizamiento clase A": shear / max(1.0, slip),
            "J3.6 · corte por perno": shear / vc,
            "J3.7 · tracción y corte": tension / max(0.75 * fnt_eff * ab, 1.0),
            "J3.10 · aplastamiento y desgarro": shear / bearing,
            "J4 · fluencia de placa": abs(v) / gross,
            "J4 · rotura neta": abs(v) / net,
            "J4.3 · bloque de cortante": abs(v) / block,
            "Placa · flexión de franja": tension / bend,
            "J2 · filete de alma": abs(v) / web,
            "J2 · filetes de ala": (abs(m) / (h - tf) + abs(n) / 2) / flange,
        }
        for key, ratio in demand.items():
            if key not in checks or ratio > checks[key]:
                checks[key] = ratio
                governing[key] = case
        details.append(
            dict(
                case=case, N=n, M=m, V=v, tension=tension, shear=shear, phiT=0.75 * fnt_eff * ab, slip=slip
            )
        )
    worst = (
        max(checks, key=checks.get)
        if max(checks.values()) > 1
        else max((k for k in checks if governing[k] != "Geometría"), key=checks.get)
    )
    return dict(
        pattern=p,
        checks=checks,
        capacities=capacities,
        cases=governing,
        actions=details,
        peak=checks[worst],
        critical=worst,
        kg=2 * t * (B * H - 2 * rows * pi * hole**2 / 4) * 7.85e-6,
    )


def size(section, actions, options):
    """Search discrete stock. Return the least failing detail if none pass."""
    best = None
    for d in HOLE:
        for rows in (4, 6, 8):
            for t in (10, 12, 16, 20, 22, 25, 28, 32, 36, 40, 45, 50, 56, 60):
                low, high = fillet_limits(min(*section[2:], t), max(*section[2:], t))
                for weld in range(low, int(min(14, high)) + 1):
                    try:
                        row = check(section, pattern(section, d, rows, t, weld), actions, options)
                    except ValueError:
                        continue
                    key = (
                        row["peak"] > 1,
                        row["peak"] if row["peak"] > 1 else 0,
                        2 * rows,
                        row["kg"],
                        d,
                        weld,
                    )
                    if best is None or key < best[0]:
                        best = key, row
                    if row["peak"] <= 1:
                        break
    if not best:
        raise ValueError("No hay placa y filetes compatibles con el perfil. Revisa el espesor del alma.")
    return best[1]
