"""Prismatic doubly symmetric I. Vlasov torsion with end couples and uniform torque (N, mm)."""

from math import sqrt, tanh, degrees, pi
import numpy as np

from . import metal_member as steel

MODES = {"FREE": "Libre", "I": "Fijo en i", "J": "Fijo en j", "BOTH": "Fijo en i y j"}


def stiffness(p, length, mode):
    """Effective length under a unit couple. Fixed means theta' = 0, free means B = 0."""
    if mode not in MODES:
        raise ValueError("Condición de alabeo desconocida")
    beta = sqrt(steel.G * p["J"] / (steel.E * p["Cw"]))
    n = int(mode in ("I", "BOTH")) + int(mode in ("J", "BOTH"))
    eff = length
    if n:
        a = beta * length / n
        # 1 - tanh(a)/a suffers cancellation in very short restrained spans.
        eff *= 1 - tanh(a) / a if a > 0.01 else a * a * (1 / 3 - 2 * a * a / 15 + 17 * a**4 / 315)
    return dict(mode=mode, beta=beta, k=steel.G * p["J"] / eff)


def _scaled(z, a):
    # cosh(z)/cosh(a), sinh(z)/cosh(a), for |z| <= a.
    left, right = np.exp(z - a), np.exp(-z - a)
    den = 1 + np.exp(-2 * a)
    return (left + right) / den, (left - right) / den


def load_arm(warp, L):
    """i-end equivalent torque per unit uniform distributed torque, zero relative twist."""
    if warp["mode"] in ("FREE", "BOTH"):
        return L / 2
    z = warp["beta"] * L
    if z < 0.02:
        share = 5 / 8 - z * z / 240
    else:
        share = (0.5 - (1 - _scaled(0, z)[0]) / z**2) / (1 - tanh(z) / z)
    return L * (share if warp["mode"] == "I" else 1 - share)


def fields(warp, L, x, ti, tj):
    """Cut sign T(0)=s3, T(L)=-s9. T'=g, B'=Tw, (T-Tw)'=-beta² B."""
    beta, mode = warp["beta"], warp["mode"]
    x = np.asarray(x, dtype=float)
    g = (tj - ti) / L
    total = ti + g * x
    if mode in ("FREE", "BOTH"):
        a = beta * L / 2
        c, s = _scaled(beta * (x - L / 2), a)
        if mode == "FREE":
            tw = g * s / beta
            B = g * (c - 1) / beta**2
        else:
            mid = (ti + tj) / 2
            edge = g * L / (2 * tanh(a))
            tw = mid * c + edge * s
            B = (mid * s + edge * c - g / beta) / beta
    else:
        i = mode == "I"
        dist = x if i else L - x
        sign = 1 if i else -1
        fixed = ti if i else tj
        c, s = _scaled(beta * (L - dist), beta * L)
        u, v = _scaled(beta * dist, beta * L)
        tw = fixed * c + sign * g * v / beta
        B = -sign * fixed * s / beta + g * (u - 1) / beta**2
    return total - tw, tw, B


def twist(warp, L, p, ti, tj):
    """Maximum rotation relative to i, including interior peaks under eccentric load."""
    if ti == tj:
        return degrees(abs(ti) / warp["k"])
    x = np.linspace(0, L, 257)
    _, _, B = fields(warp, L, x, ti, tj)
    integral = ti * x + (tj - ti) * x * x / (2 * L) - (B - B[0])
    return degrees(float(np.max(abs(integral))) / (steel.G * p["J"]))


def verify(e, cap, o, cut=None):
    """Envelope concurrent actions by case. Bound stresses over each of 64 closed intervals."""
    d, b, w, t = e["bar"]["section"]
    if cut:
        b -= 2 * cut["c"]
    p = steel.properties((d, b, w, t))
    fy = steel.GRADES[o["grade"]][0]
    L, warp = e["L"], e["warp"]
    # All load cases have two endpoints and optionally an interior section of zero shear.
    ends = {a[0]: a for a in e["actions"] if a[1] == 1}
    starts = [a for a in e["actions"] if a[1] == 0]
    n, m, y, v, h, tor = np.array([a[2:] for a in starts]).T[:, :, None]
    n1, _, _, v1, _, _ = np.array([ends[a[0]][2:] for a in starts]).T[:, :, None]
    x = np.linspace(0, L, 65)
    tor_end = np.array([ends[a[0]][-1] for a in starts])[:, None]
    sv, tw, bm = fields(warp, L, x, tor, tor_end)

    def bound(a):
        return np.maximum(abs(a[..., 1:]), abs(a[..., :-1]))

    axial = n + (n1 - n) * x / L
    shear = bound(v + (v1 - v) * x / L)
    # The moment parabola can peak inside a cell.
    q = (v - v1) / L
    xm = np.clip(np.divide(v, q, out=np.zeros_like(v), where=q != 0), x[:-1], x[1:])
    major = np.maximum(bound(m + v * x - q * x * x / 2), abs(m + v * xm - q * xm * xm / 2))
    minor = bound(y + h * x)
    # Second derivative of Tw = beta² Tw so |Tw| is bounded by cell endpoints.
    # For nonuniform torque bound B and Tsv with endpoint derivative bounds.
    tt = bound(tw)
    dx = np.where(tor == tor_end, 0, L / 128)
    bim = bound(bm) + dx * tt
    ts = bound(sv) + dx * warp["beta"] ** 2 * bim
    # Sectorial coordinate extrema at flange tips. Warping shear peaks at flange centre.
    sw = bim * b * (d - t) / (4 * p["Cw"])
    tauw = tt * (d - t) * b * b / (16 * p["Cw"])
    bending = major / p["Sx"] + minor * b / (2 * p["Iy"])
    normal = bound(axial) / p["A"] + bending + sw
    height = d - 2 * t
    tauweb = shear * (b * t * (d - t) / 2 + w * height**2 / 8) / (w * p["Ix"]) + ts * w / p["J"]
    # Bound both transverse shear contributions, including the small weak-axis web share.
    weak = abs(h) * (b * b / 8 + height * w * w / (16 * t)) / p["Iy"]
    tauflange = shear * b * (d - t) / (4 * p["Ix"]) + weak + tauw + ts * t / p["J"]
    tau = np.maximum(tauweb + weak, tauflange)
    # Supplement H1 with flange outstand elastic buckling and combined elastic yielding.
    elastic = 0.43 * pi * pi * steel.E / (12 * (1 - 0.3**2)) * (2 * t / (b - w)) ** 2
    compression = np.maximum(axial[:, 1:], axial[:, :-1]) / p["A"] + bending + sw
    demand = {
        "H3.3 · normal": normal / (0.9 * fy),
        "H3.3 · cortante": tau / (0.9 * 0.6 * fy),
        "Pandeo local · ala libre": np.maximum(0, compression) / (0.9 * elastic),
        "Interacción elástica · von Mises": np.sqrt(normal**2 + 3 * tau**2) / (0.9 * fy),
    }
    # Use G2 reduction for web shear instability also under combined stress.
    demand["Alma · corte combinado"] = (tauweb + weak) / (cap["phiV"] / (d * w))
    # Screen instability due to additional flange compression from the bimoment.
    # This conservative additional limit does not replace global E/F/H1 checks.
    demand["Alabeo · estabilidad"] = (
        (np.maximum(0, np.maximum(axial[:, 1:], axial[:, :-1])) / p["A"] + sw) / (0.9 * cap["Fcr"])
        + major / cap["phiM"]
        + minor / (0.9 * fy * 2 * p["Iy"] / b)
    )
    # Restrict the reduced-width sensitivity study to cells intersecting the two cuts.
    active = np.ones(64, dtype=bool)
    if cut:
        a = cut["offsets"][0] + cut["a"]
        j = L - cut["offsets"][1] - cut["a"]
        active = ((x[1:] >= a) & (x[:-1] <= a + cut["b"])) | ((x[1:] >= j - cut["b"]) & (x[:-1] <= j))
    checks, cases = {}, {}
    for key, a in demand.items():
        a[:, ~active] = -1
        i, j = np.unravel_index(np.argmax(a), a.shape)
        checks[key] = float(a[i, j])
        cases[key] = f"{starts[i][0]} · {j / 64:.3f}–{(j + 1) / 64:.3f} L"
    if not cut:
        checks["Giro de servicio"] = e["twist"] / o["twistLimit"]
        cases["Giro de servicio"] = "Servicio D+L"

    def peak(values):
        return float(values[:, active].max())

    critical = max(checks, key=checks.get)
    result = dict(
        mode=warp["mode"],
        condition=MODES[warp["mode"]],
        k=warp["k"],
        peak=checks[critical],
        critical=critical,
        case=cases[critical],
        torque=peak(bound(tor + (tor_end - tor) * x / L)),
        sv=peak(ts),
        tw=peak(tt),
        bimoment=peak(bim),
        sigmaW=peak(sw),
        tauW=peak(tauw),
        tauSV=peak(ts) * max(t, w) / p["J"],
        normal=peak(normal),
        shear=peak(tau),
        twist=e["twist"],
        ultimate=e["ultimate"],
        checks=checks,
        cases=cases,
    )
    if not cut:
        idx = int(np.argmax(np.maximum(abs(tor), abs(tor_end))))
        result["load"] = [starts[idx][0], float(tor[idx, 0]), float(tor_end[idx, 0])]
    return result
