"""Preliminary alternative paths. Coordinates and lengths in mm, loads in N.

A head below the joint is a separate load on the cap. No summation of
unreinforced breakout resistance with the capacity of developed bars.
"""

from math import ceil, pi, sqrt
import numpy as np
from .structural_loads import checked


def head(g):
    return g.get("breakout", {}).get("head", 1.6 * g["diameter"])


def depth(g):
    detail = g.get("breakout", {})
    return g["depth"] + detail["penetration"] if detail.get("mode") == "CAP" else g["embed"]


def validate(g, o):
    if "breakout" not in g:
        return
    a = g["breakout"]
    if (
        not isinstance(a, dict)
        or set(a) != {"mode", "head", "penetration"}
        or a["mode"] not in ("CAGE", "CAP")
        or not g.get("pairedPins")
    ):
        raise ValueError("El refuerzo de rotura requiere dos horquillas por anclaje y un detalle válido.")
    d = g["diameter"]
    checked(a["head"], "Cabeza del anclaje", 1.6 * d, 2.5 * d)
    cover = max(75, o["cover"])
    if a["mode"] == "CAP":
        checked(
            a["penetration"], "Penetración en el encepado", max(150, 2 * d), g["cap"][4] - cover - d - 300
        )
    else:
        checked(a["penetration"], "Anclaje en el pedestal", 0, 0)


def propose(g, r, o, mode):
    """Seed commercial-size trials from peak pullout. Recheck new contact afterwards."""
    d = g["diameter"]
    peak = max(s["transfer"]["rodKN"] for s in r["supports"].values()) * 1000
    net = peak / (0.7 * 0.75 * 8 * o["fc"])
    diameter = max(5 * ceil(1.72 * d / 5), 5 * ceil(sqrt(d * d + 4 * net / pi) / 5))
    if diameter > 2.5 * d:
        raise ValueError("La cabeza necesaria supera 2,5 diámetros. Revisa los pernos.")
    penetration = 0
    if mode != "CAGE":
        penetration = max(150, 2 * d, 5 * round(g["cap"][4] * (0.21 if mode == "CAP" else 0.3) / 5))
    g.update(
        pairedPins=True,
        breakout=dict(mode="CAP" if penetration else "CAGE", head=diameter, penetration=penetration),
    )


def split(F, bolts, loads, g, seat):
    """Add head reactions about the column datum to isolate the pedestal.
    The cap receives the opposite pedestal reaction AND the direct heads."""
    z = -g["breakout"]["penetration"]
    xyz = np.column_stack((bolts, np.full(len(bolts), z)))
    arm = xyz - [0, 0, g["depth"] + seat]
    joint = F.copy()
    joint[:, :3] += loads.sum(1)
    joint[:, 3:] += np.cross(arm, loads).sum(1)
    return joint, xyz, loads.copy()


def head_checks(g, T, shear, fc, fy, edge, pry):
    d, b = g["diameter"], head(g)
    net = pi * (b * b - d * d) / 4
    # Unit radial strip cantilever, nominal forged disc thickness d.
    pressure = T / net
    pull = pressure / (0.70 * 0.75 * 8 * fc)
    return {
        "Extracción de cabeza": pull.max(1),
        "Flexión de cabeza": (3 * pressure * ((b - d) / 2) ** 2 / (0.9 * fy * d * d)).max(1),
        "Cabezas · tracción y corte residual": pull.max(1) + shear.sum(1) / min(edge, pry),
    }


def layer_demand(keys, shear):
    # Reserve both legs once, in the depth common to all loaded keys.
    # Include effects of opposite shear from torsion, not just the resultant.
    return abs(keys).sum((1, 2)) + abs(shear).sum((1, 2))


def rings(s, H, cover, lk, levels, force, fy):
    reach = min(key[4] for key in s["keys"])
    elevations = np.linspace(cover + lk / 2, H - cover - lk / 2, levels)
    active = int((elevations - lk / 2 >= H - reach - 1e-6).sum())
    capacity = 2 * 0.75 * fy * pi * lk**2 / 4
    if not active:
        raise ValueError("La zona de las llaves no alcanza un cerco completo.")
    return active, force / (active * capacity)


def joint(F, s, tension, steel, fy, fc):
    # Conservative interface screen for normal-weight concrete, no assumed
    # roughening or permanent clamping. Reserve longitudinal demand first.
    width, length = s["size"]
    v = np.linalg.norm(F[:, :2], axis=1)
    mu = 0.6
    return np.maximum(
        tension + v / (0.75 * mu * fy * steel), v / (0.75 * min(0.2 * fc, 5.5) * width * length)
    )


PENDING = [
    "Referencia de cono y borde sin refuerzo en el pedestal. No acredita la ruta alternativa.",
    "Verificar fisuras, desprendimiento lateral, anclaje a ambos lados de la falla y nudos de transferencia.",
    "Verificar el plano de hendimiento y la contribución efectiva Ktr de los cercos del encepado.",
    "Confirmar cabeza forjada, cierres, junta, deslizamiento, ciclos y detalle sísmico con el especialista.",
]

ROUTES = ("CAGE", "CAP", "DEEP")
TITLES = dict(CAGE="Jaula en pedestal", CAP="Directa al encepado", DEEP="Embebida profunda")
CAP_CONE = "Encepado · rotura sin refuerzo"
REFERENCE = {"Hormigón · cono y extracción", "Hormigón · interacción y borde", CAP_CONE}


def overlapping(g, ref):
    """Separate group projections cannot share the same concrete."""
    prior = []
    for name, s in g["supports"].items():
        points = np.add(s["anchors"], ref[name]["xy"])
        for other, xy in prior:
            if np.any(np.all(abs(points[:, None] - xy) < 3 * g["breakout"]["penetration"], axis=2)):
                return f"{other} / {name} · proyecciones superpuestas de rotura en encepado. Recalcular como un grupo."
        prior.append((name, points))


def diagnostics(r, supports, controls):
    if "breakout" not in r["layout"]:
        return {}
    # Never equate these screens with approval of a cracked-concrete path.
    rows = {}
    for name, s in supports.items():
        local = [c for c in controls if c["owner"] == name and c["name"] not in REFERENCE]
        checks = s["checks"]
        rows[name] = dict(
            active=s["activeLinks"],
            tieLevels=s["confinement"]["levels"],
            head=checks["Extracción de cabeza"]["ratio"],
            joint=checks["Junta · fricción y reserva longitudinal"]["ratio"],
            shear=checks["Zona de rotura · cercos y V + T"]["ratio"],
            pin=max(v["ratio"] for k, v in checks.items() if "horquillas opuestas" in k),
            peak=local[0]["ratio"],
            case=local[0]["case"],
            critical=local[0]["name"],
            exceeded=sum(c["ratio"] > 1 for c in local),
        )
    return rows
