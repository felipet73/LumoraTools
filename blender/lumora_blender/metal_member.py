"""LRFD screening of doubly symmetric built-up I sections. N, mm, MPa."""

from math import pi, sqrt
from .structural_loads import checked

E, G = 200000.0, 77200.0
GRADES = {"A36": (248.0, 400.0), "A572-50": (345.0, 450.0)}
# Plate-built candidates (d, bf, tw, tf), not proprietary rolled sections.
SIZES = (
    (180, 120, 8, 10),
    (220, 140, 8, 12),
    (260, 150, 9, 12),
    (300, 160, 10, 14),
    (340, 180, 10, 16),
    (380, 200, 12, 16),
    (420, 220, 12, 18),
    (460, 240, 14, 21),
    (520, 260, 16, 22),
    (580, 280, 18, 24),
    (650, 300, 20, 26),
    (720, 320, 22, 28),
    (800, 340, 24, 32),
    (900, 380, 28, 36),
    (1000, 420, 30, 40),
)


def properties(section):
    d, b, w, t = [checked(x, "sección I", 4, 1800) for x in section]
    h = d - 2 * t
    if h < 60 or b - w < 50 or w > t * 2:
        raise ValueError("Perfil I fuera del rango geométrico")
    area = h * w + 2 * b * t
    ix = (b * d**3 - (b - w) * h**3) / 12
    iy = (h * w**3 + 2 * t * b**3) / 12
    sx = 2 * ix / d
    cw = (2 * t * b**3 / 12) * (d - t) ** 2 / 4
    return dict(
        A=area,
        Ix=ix,
        Iy=iy,
        Sx=sx,
        Zx=b * t * (d - t) + w * h**2 / 4,
        rx=sqrt(ix / area),
        ry=sqrt(iy / area),
        J=(h * w**3 + 2 * b * t**3) / 3,
        Cw=cw,
        rts=sqrt(sqrt(iy * cw) / sx),
        kgm=0.00785 * area,
    )


def fillet_limits(thin, thick):
    # Use the thicker plate to set a conservative minimum. No full-size edge exception.
    return (
        3 if thick <= 6 else 5 if thick <= 13 else 6 if thick <= 19 else 8,
        thin if thin < 6 else thin - 2,
    )


def fillet_per_mm(leg, fy, fu):
    return min(0.75 * 0.6 * 490 * leg / sqrt(2), 0.6 * fy * leg, 0.75 * 0.6 * fu * leg)


def capacities(section, L, o, shear=0):
    d, b, w, t = section
    h = d - 2 * t
    p = properties(section)
    fy, fu = GRADES[o["grade"]]
    root = sqrt(E / fy)
    kc = max(0.35, min(0.76, 4 / sqrt(h / w)))
    constraints = {
        "B4.1b · ala compacta": b / (2 * t) / (0.38 * root),
        "B4.1b · alma compacta": h / w / (3.76 * root),
        "B4.1a · ala en compresión": b / (2 * t) / (0.64 * sqrt(kc) * root),
        "B4.1a · alma en compresión": h / w / (1.49 * root),
    }
    # Effective column lengths about both axes. Out-of-plane restraints
    # apply only to lateral-torsional bending, not axial compression.
    lx, ly = L * o["kx"], L * o["ky"]
    slender = max(lx / p["rx"], ly / p["ry"])
    fe = min(
        pi**2 * E / slender**2, (pi**2 * E * p["Cw"] / max(lx, ly) ** 2 + G * p["J"]) / (p["Ix"] + p["Iy"])
    )
    fcr = fy * 0.658 ** (fy / fe) if fy / fe <= 2.25 else 0.877 * fe
    # AISC F2, doubly symmetric I, Cb=1.
    lb = min(L, o["lb"] * 1000) if o["lb"] else L
    lp = 1.76 * p["ry"] * root
    a = p["J"] / (p["Sx"] * (d - t))
    lr = 1.95 * p["rts"] * E / (0.7 * fy) * sqrt(a + sqrt(a**2 + 6.76 * (0.7 * fy / E) ** 2))
    mp = fy * p["Zx"]
    if lb <= lp:
        mn = mp
    elif lb <= lr:
        mn = mp - (mp - 0.7 * fy * p["Sx"]) * (lb - lp) / (lr - lp)
    else:
        k = lb / p["rts"]
        mn = pi**2 * E / k**2 * sqrt(1 + 0.078 * a * k**2) * p["Sx"]
    # Unstiffened welded web. Retain the smaller of G2 (2010) and G2.1 (2016).
    kw = sqrt(5 * E / fy)
    slender_web = h / w
    cv10 = min(1, 1.1 * kw / slender_web) if slender_web <= 1.37 * kw else 1.51 * (kw / slender_web) ** 2
    cv = min(cv10, 1.1 * sqrt(5.34 * E / fy) / slender_web)
    v = 0.9 * 0.6 * fy * d * w * cv
    lo, hi = fillet_limits(min(w, t), max(w, t))
    q = b * t * (d - t) / 2
    from math import ceil

    needed = shear * q / (2 * p["Ix"] * fillet_per_mm(1, fy, fu))
    seam = min(hi, max(lo, ceil(needed))) if o["autoSeam"] else o["seam"]
    constraints["J2 · filete longitudinal mínimo"] = lo / seam
    constraints["J2 · filete longitudinal máximo"] = seam / hi
    return dict(
        **p,
        phiPc=0.9 * p["A"] * fcr,
        phiPt=min(0.9 * fy, 0.75 * fu) * p["A"],
        phiM=0.9 * min(mp, mn),
        phiV=v,
        seam=seam,
        phiVseam=2 * fillet_per_mm(seam, fy, fu) * p["Ix"] / q,
        Fe=fe,
        Fcr=fcr,
        Lp=lp,
        Lr=lr,
        Lb=lb,
        slender=slender,
        constraints=constraints,
    )


def utilization(cap, n, m, v):
    # H1 interaction in the plane of the web. Compression positive.
    p = abs(n) / (cap["phiPc"] if n >= 0 else cap["phiPt"])
    f = abs(m) / cap["phiM"]
    return {
        "E3/E4 · compresión" if n >= 0 else "D2 · tracción": p,
        "F2 · flexión": f,
        "G2 · cortante": abs(v) / cap["phiV"],
        "H1 · interacción": p + 8 * f / 9 if p >= 0.2 else p / 2 + f,
        "J2 · alma a alas": abs(v) / cap["phiVseam"],
    }


def seismic_limits(section, area, fy, compression):
    """NEC-SE-AC, Table 4. Built-up I shapes, without PEM relaxations."""
    d, b, w, t = section
    ca = max(0, compression) / (0.9 * area * fy)
    web = 2.45 * (1 - 0.93 * ca) if ca <= 0.125 else max(0.77 * (2.93 - ca), 1.49)
    root = sqrt(E / fy)
    return {
        "NEC-SE-AC tabla 4 · ala": b / (2 * t) / (0.30 * root),
        "NEC-SE-AC tabla 4 · alma": (d - 2 * t) / w / (web * root),
    }
