"""Preliminary rigid base on compression-only concrete and headed rods.
Concurrent global actions, mm / N / MPa. No credit for friction or confinement.
"""

from math import ceil, pi, sqrt
import numpy as np
from .metal_member import E, GRADES
from .structural_loads import checked

# ASTM F1554 Gr.55, UNC nominal size (in), threads/in
RODS = ((0.75, 10), (0.875, 9), (1, 8), (1.125, 7), (1.25, 7), (1.5, 6), (1.75, 5), (2, 4.5))
PLATES = (16, 20, 22, 25, 28, 32, 36, 40, 45, 50, 56, 60, 64, 70, 75, 80, 90, 100)
SIGNS = np.array([[-1, -1], [-1, 1], [1, -1], [1, 1]])


def contact(width, height, centers, loads, stiffness, pocket=0, *, openings=(), return_cells=False):
    """Solve N, Mx, My equilibrium by active set on 16x16 equal cells.
    Reactions positive up, rods negative. Evaluate peak bearing at corners.
    """
    t = (np.arange(16) + 0.5) / 16 - 0.5
    xy = np.array(np.meshgrid(t * width, t * height)).reshape(2, -1).T

    if pocket:
        # Ignore cells even partially over the uncredited key pocket.
        xy = xy[np.any(abs(xy) >= pocket / 2 + np.array([width, height]) / 32, axis=1)]
        if not len(xy):
            raise ValueError("Sin superficie de apoyo fuera del cajeado")

    for x, y, w, h in openings:
        # Exclude cells touching any unbonded recess, even off centre.
        xy = xy[np.any(abs(xy - [x, y]) >= np.array([w, h]) / 2 + np.array([width, height]) / 32, axis=1)]
    if not len(xy):
        raise ValueError("Sin superficie de contacto fuera de los cajeados")

    def basis(points):
        return np.column_stack((np.ones(len(points)), points[:, 1], -points[:, 0]))

    A = basis(xy)
    B = basis(centers)
    area = width * height / 256
    ka = (A[:, :, None] * A[:, None, :] * area).reshape(len(A), 9)
    kb = (B[:, :, None] * B[:, None, :] * np.asarray(stiffness).reshape(-1, 1, 1)).reshape(len(centers), 9)
    k = (ka.sum(0) + kb.sum(0)).reshape(3, 3)
    z = np.linalg.solve(k, loads.T).T
    rows = np.arange(len(z))
    for _ in range(24):
        prev = z[rows]
        active = (prev @ A.T >= 0) @ ka + (prev @ B.T < 0) @ kb
        trial = np.linalg.solve(active.reshape(-1, 3, 3), loads[rows, :, None])[..., 0]
        z[rows] = trial
        rows = rows[np.any(abs(prev - trial) > 1e-12 + 1e-9 * abs(trial), axis=1)]
        if not len(rows):
            break
    pressure = np.maximum(0, z @ A.T)
    tension = np.maximum(0, -z @ B.T) * stiffness
    balance = area * pressure @ A - tension @ B
    if not np.allclose(balance, loads, atol=0.001, rtol=1e-7) or not np.isfinite(z).all():
        raise ValueError("Sin equilibrio de contacto en la placa")
    corners = basis(SIGNS * [width / 2, height / 2])
    result = np.maximum(0, z @ corners.T).max(1), tension
    if return_cells:
        return (*result, xy, pressure * area)
    return result


def union_area(lo, hi):
    """Sweep rectangles clipped at the concrete edge, including disconnected strips."""
    xs = sorted(set(lo[:, 0]) | set(hi[:, 0]))
    area = 0.0
    for a, b in zip(xs, xs[1:]):
        top = -float("inf")
        for c, d in sorted((y, v) for (x, y), (u, v) in zip(lo, hi) if x < b and u > a):
            area += (b - a) * max(0.0, d - max(top, c))
            top = max(top, d)
    return area


def concrete(fc, pedestal, depth, centers, d, hef, T, *, openings=()):
    """Cracked normal-weight concrete, no supplementary reinforcement.
    Conservative single-edge shear bound. Anchor tension projected area
    uses the union of the rectangles for the loaded rods only.
    """
    edge = float(np.min(pedestal / 2 - abs(centers)))
    sr = 1.5 * hef
    phi = 0.70 * 0.75
    nb = 10 * sqrt(fc) * hef**1.5
    tension = np.zeros(len(T))
    total = T.sum(1)
    masks = (T > 0) @ (1 << np.arange(len(centers), dtype=np.int64))
    for mask in np.unique(masks):
        if not mask:
            continue
        which = masks == mask
        pts = centers[(mask & (1 << np.arange(len(centers), dtype=np.int64))) != 0]
        lo = np.maximum(-pedestal / 2, pts - sr)
        hi = np.minimum(pedestal / 2, pts + sr)
        area = union_area(lo, hi)
        # The explicit layout has non-overlapping pockets. Clip each
        # subtraction to the actual union of projected breakout rectangles.
        for x, y, w, h in openings:
            a = np.maximum(lo, [x - w / 2, y - h / 2])
            b = np.minimum(hi, [x + w / 2, y + h / 2])
            inside = np.all(b > a, axis=1)
            area -= union_area(a[inside], b[inside])
        if area <= 0:
            raise ValueError("Sin área de cono fuera de los cajeados")
        e = np.abs((T[which] @ centers) / total[which, None] - pts.mean(0))
        psi = np.prod(1 / (1 + e / sr), axis=1)
        tension[which] = total[which] / (phi * psi * min(1, 0.7 + 0.3 * edge / sr) * area / (9 * hef**2) * nb)
        # Do not let an unloaded neighbour increase an isolated rod's capacity.
        solo = (min(sr, edge) + sr) ** 2 / (9 * hef**2)
        tension[which] = np.maximum(
            tension[which], T[which].max(1) / (phi * min(1, 0.7 + 0.3 * edge / sr) * solo * nb)
        )
    le = min(8 * d, hef)
    vb = min(3.7, 0.6 * (le / d) ** 0.2 * sqrt(d)) * sqrt(fc) * edge**1.5
    projected = min(depth, 1.5 * edge) * min(float(np.min(pedestal)), 2.5 * edge)
    shear = phi * 0.9 * vb * projected / (4.5 * edge**2)
    pry = phi * 2 * nb * ((min(sr, edge) + sr) ** 2 / (9 * hef**2)) * min(1, 0.7 + 0.3 * edge / sr)
    return tension, shear, pry


def design(col, loadcases, o, *, retained=None):
    mode = o.get("anchorMode", "FOUR")
    if mode not in ("FOUR", "AUTO", "KEY", "RODS"):
        raise ValueError("Selecciona un modo de anclaje")

    fc = checked(o["fc"], "hormigón", 17, 55)
    block = checked(o["pedestal"], "lado del pedestal", 350, 3000)
    depth = checked(o["depth"], "altura del pedestal", 250, 3000)
    fy, fu = GRADES[o["grade"]]
    d, b, tw, tf = col["section"]
    if col["web"] == 1:
        d, b = b, d
    labels, forces = zip(*loadcases)
    F = np.asarray(forces)
    if not np.isfinite(F).all():
        raise ValueError("Reacciones no finitas")
    if F.shape != (len(labels), 6):
        raise ValueError("Se requieren seis componentes por reacción")
    if mode != "FOUR":
        from .metal_pedestal import optimize

        return optimize(col, labels, F, o, d, b, retained)
    candidates = []
    for inch, tpi in RODS:
        dia = 25.4 * inch
        area = pi / 4 * (dia - 0.9743 * 25.4 / tpi) ** 2
        gross = pi * dia**2 / 4
        hole = ceil(dia + 6)
        edge = ceil(max(55, 2 * dia) / 5) * 5
        gap = ceil(max(55, 1.65 * dia) / 5) * 5
        x, y = [ceil((a / 2 + gap) / 5) * 5 for a in (d, b)]
        W, H = 2 * (x + edge), 2 * (y + edge)
        ca = block / 2 - max(x, y)
        if max(W, H) > block - 60 or ca < max(6 * dia, 100) or min(2 * x, 2 * y) < 6 * dia:
            continue
        centers = SIGNS * [x, y]
        shear = F[:, None, :2] / 4 + F[:, None, 5:6] * np.column_stack((-centers[:, 1], centers[:, 0])) / (
            4 * (x * x + y * y)
        )
        v = np.linalg.norm(shear, axis=2)
        vgroup = v.sum(1)
        vmax = v.max(1)
        ft = min(0.75 * 0.75 * 517 * gross, 0.75 * 517 * area)
        fv = min(0.75 * 0.45 * 517 * gross, 0.65 * 0.6 * 517 * area)
        for hef in (160, 200, 240, 280):
            if hef + dia + 75 > depth or hef < 6 * dia or ca < 0.4 * hef:
                continue
            stiffness = E * area / hef * min(W, H) / (4700 * sqrt(fc))
            q, T = contact(W, H, centers, F[:, 2:5], stiffness)
            tmax = T.max(1)
            tension, shear_edge, pry = concrete(fc, block, depth, centers, dia, hef, T)
            # Net bearing under a nominal forged head, diameter 1.6d.
            pull = tmax / (0.70 * 0.75 * 8 * fc * (1.6**2 - 1) * gross)
            cu = np.maximum(tension, pull)
            cv = vgroup / min(shear_edge, pry)
            strip = min(2 * edge, 2 * x, 2 * y) - hole
            m = max((W - 0.95 * d) / 2, (H - 0.80 * b) / 2, 0.25 * sqrt(d * b))
            req = np.sqrt(4 * (q * m * m / 2 + tmax * m / strip) / (0.9 * fy))
            thickness = next((k for k in PLATES if k >= max(req)), PLATES[-1])
            checks = {
                "J8 · apoyo": q / (0.65 * 0.85 * fc),
                "Placa · flexión": (req / thickness) ** 2,
                "J3 · borde de placa": vmax
                / (0.75 * fu * thickness * min(1.2 * (edge - hole / 2), 2.4 * dia)),
                "Acero · T + V": (T / ft + v / fv).max(1),
                "Cono de tracción": tension,
                "Extracción": pull,
                "Rotura de borde": vgroup / shear_edge,
                "Desprendimiento": vgroup / pry,
                "Hormigón · T + V": cu + cv,
            }
            peak, key, i = max((float(max(u)), k, int(np.argmax(u))) for k, u in checks.items())
            result = dict(
                name=col["name"],
                node=col["i"],
                width=W,
                height=H,
                thickness=thickness,
                diameter=dia,
                inches=inch,
                hef=hef,
                edge=ca,
                hole=hole,
                x=x,
                y=y,
                area=area,
                peak=peak,
                critical=key,
                case=labels[i],
                actions=F[i].tolist(),
                pressure=float(max(q)),
                tension=float(T.max()),
                shear=float(v.max()),
                ft=ft,
                fv=fv,
                checks={k: float(max(u)) for k, u in checks.items()},
            )
            candidates.append(result)
            if peak <= 1:
                return result
    if candidates:
        return min(candidates, key=lambda t: t["peak"])
    return dict(
        name=col["name"],
        node=col["i"],
        error="Sin espacio para placa, recubrimiento o anclajes en el pedestal",
    )
