"""Concrete breakout references and independent reinforcement screens, mm and N.

No redistribution of load to concrete. No approval of the substitute path.
The key collars and stem hoops are successive links, never additive capacities.
"""

from math import pi, ceil
import numpy as np
from . import metal_layout_breakout as breakout

OPTIONS = {
    "SEAT": ("Cabeza ampliada", 0.225, 1.80),
    "BALANCED": ("Borde reforzado", 0.245, 1.88),
    "DEEP": ("Anclaje profundo", 0.335, 1.88),
}
LAYERS = {"PLUS_ONE": 1, "PLUS_TWO": 2}
BASIS = "Prediseño · NEC-SE-HM/AC · ACI 318-14 caps. 17, 23 y 25 · AISC 360 J"


def validate(g):
    if "edgeDesign" not in g:
        return
    row = g["edgeDesign"]
    if (
        "coordination" not in g
        or g.get("breakout", {}).get("mode") != "CAP"
        or not isinstance(row, dict)
        or set(row) != g["supports"].keys()
        or any(k not in tuple(LAYERS) for k in row.values())
    ):
        raise ValueError(
            "Se requiere un detalle de borde por apoyo con cabezas en el encepado y cierres físicos."
        )


def propose(g, head, collars):
    # One hardware schedule for all supports. Round upwards to the trial grid.
    _, fraction, factor = OPTIONS[head]
    a = g["breakout"]
    d = g["diameter"]
    a["head"] = max(a["head"], 5 * ceil(factor * d / 5))
    a["penetration"] = max(a["penetration"], 5 * ceil(fraction * g["cap"][4] / 5))
    g["edgeDesign"] = collars


def enclose(bar, corners, bottom, top):
    # Signed half planes of the actual convex, round-cornered collar.
    points = np.array(bar["points"])
    radius = bar["db"] / 2
    if (
        bar["conflict"]
        or not np.array_equal(points[0], points[-1])
        or points[:, 2].min() - radius < bottom - 1e-6
        or points[:, 2].max() + radius > top + 1e-6
    ):
        return False
    x = points[:-1, :2]
    dx = np.diff(points[:, :2], axis=0)
    rel = corners[:, None] - x
    distance = rel[:, :, 1] * dx[:, 0] - rel[:, :, 0] * dx[:, 1]
    return bool((distance >= (radius + bar["pad"] + 25 - 1e-5) * np.linalg.norm(dx, axis=1)).all())


def check_support(r, name, spec, plan, path, labels):
    g = r["layout"]
    host = g["supports"][name]
    fy = r["assumptions"]["fyMPa"]
    origin = np.array(r["ref"][name]["xy"])
    force = path["edgeForces"]
    collars = []
    checks = spec["checks"]
    rows = [b for b in plan if b["owner"] == name]

    def verify(title, values):
        i = int(np.argmax(values))
        if not np.isfinite(values).all():
            raise ValueError(name + " · demanda de borde no finita.")
        checks[title] = dict(ratio=float(values[i]), case=labels[i], basis=BASIS)
        return checks[title]

    for j, (x, y, w, h, depth) in enumerate(host["keys"]):
        rings = [b for b in rows if b["kind"] == "COLLAR" and b["key"] == j + 1]
        corners = (
            origin
            + [x, y]
            + np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * np.array([w + 50, h + 50]) / 2
        )
        active = [
            b
            for b in rings
            if enclose(b, corners, g["depth"] - depth, g["depth"] - r["assumptions"]["coverMM"])
        ]
        if len(active) != len(rings) or not active:
            raise ValueError(f"{name} · llave {j + 1} con cercos fuera de la zona útil o interferencias.")
        # The same two legs carry the absolute sum of both components in a
        # concurrent case. No cancellation of reversible or torsional actions.
        cap = 0.75 * fy * sum(2 * pi * b["db"] ** 2 / 4 for b in active)
        demand = np.abs(force[:, j]).sum(1)
        control = verify(f"Borde · llave {j + 1} · resultante por caso", demand / cap)
        collars.append(
            dict(
                key=j + 1,
                count=len(active),
                db=active[0]["db"],
                capacityKN=cap / 1000,
                demandKN=float(demand.max() / 1000),
                **control,
            )
        )
        for b in active:
            b.update(edgeDC=control["ratio"], edgeCase=control["case"])
    # The stem hoop check has already reserved ordinary V+T, using the
    # remeasured level count. Do not add it to the pocket capacity.
    stem = checks["Zona de rotura · cercos y V + T"]["ratio"]
    joint = checks["Junta · fricción y reserva longitudinal"]["ratio"]
    cage = spec["nodeCage"]
    pins = cage["pins"]
    loads = path["loads"]
    # Only legs crossing both group and individual cones with development
    # on both sides of the cut can participate. Do not pool reserve across rods.
    if cage["blocked"] or any(b["conflict"] for b in rows if b["kind"] == "PIN"):
        raise ValueError(name + " · el desarrollo de las horquillas no permite estudiar la ruta.")
    cap = np.array([p["capacityKN"] for p in pins]) * 1000
    t = np.maximum(0, loads[:, :, 2])
    pin = t / cap
    group = verify("Borde · horquillas del grupo simultáneo", t.sum(1) / cap.sum())
    critical = verify("Borde · horquilla individual por caso", pin.max(1))
    for b in rows:
        if b["kind"] == "PIN":
            pinrow = pins[b["anchor"] - 1]
            b.update(edgeDC=pinrow["steelDC"], edgeCase=pinrow["case"])
    # A separate residual anchor shear path or side-face blowout requires
    # its own check. Do not turn unsupported mechanisms into passing ratios.
    residual = float(np.linalg.norm(loads[:, :, :2], axis=2).max() / 1000)
    distances = np.array(g["cap"][2:4]) / 2 - abs(origin + np.array(host["anchors"]) - g["cap"][:2])
    limits = []
    if residual > 1e-6:
        limits.append("Cortante residual de pernos")
    if g["breakout"]["penetration"] > 2.5 * distances.min():
        limits.append("Desprendimiento lateral de cabeza")
    head = checks["Extracción de cabeza"]["ratio"]
    references = {k: v for k, v in r["supports"][name]["checks"].items() if k in breakout.REFERENCE}
    if len(references) != 3:
        raise ValueError("Faltan referencias de hormigón.")
    return dict(
        references=references,
        collars=collars,
        stemDC=stem,
        jointDC=joint,
        headDC=head,
        groupDC=group["ratio"],
        pinDC=critical["ratio"],
        splitDC=cage["outer"]["ratio"],
        developmentDC=max(v["geometryDC"] for v in pins),
        pinCase=critical["case"],
        active=spec["activeLinks"],
        residualKN=residual,
        limits=limits,
        areaMM2=float(cap.sum() / (0.75 * fy)),
        peak=max(stem, joint, head, critical["ratio"], cage["peak"], *(v["ratio"] for v in collars)),
    )


def summary(r):
    rows = r["steel"]["route"]["edge"]
    count = sum(c["ratio"] > 1 for a in rows.values() for c in a["references"].values())
    return dict(
        rows=rows,
        reference=count,
        peak=max(v["peak"] for v in rows.values()),
        collars=sum(t["count"] for v in rows.values() for t in v["collars"]),
        pending=len(rows),
        approved=False,
    )


def screen(reference, r, stats):
    """Reject candidates rather than omit a failed part or relax a check."""
    s = r["steel"]
    if s["conflicts"] or s["issues"] or stats["blocked"] or r["seismic"]["proof"]["computed"]["excess"]:
        raise ValueError("Revisar cruces, continuidad y confinamiento.")
    proof = r["seismic"]["proof"]
    if proof["nodes"]["failed"] or (proof["geotech"]["peak"] or 0) > 1:
        raise ValueError("Revisar capacidad documentada de nudos o pilotes.")
    for n, v in s["route"]["edge"].items():
        if v["limits"]:
            raise ValueError(n + " · " + ", ".join(v["limits"]))
    for c in s["controls"]:
        if c["ratio"] <= 1:
            continue
        if (
            c["name"] not in breakout.REFERENCE
            or c["ratio"] > reference["supports"][c["owner"]]["checks"][c["name"]]["ratio"] + 1e-8
            or reference["supports"][c["owner"]]["checks"][c["name"]]["ratio"] <= 1
        ):
            raise ValueError(c["owner"] + " · " + c["name"] + " excedido.")
