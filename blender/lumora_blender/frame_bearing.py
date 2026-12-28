"""Monolithic connections between orthogonal shells and vertical supports (m)."""

from collections import defaultdict
from math import isclose

from .frame_geometry import COLUMN, WALL


def boundaries(parts, grids):
    """Insert the physical faces before the shared-edge closure of the first mesh."""
    for grid in grids:
        if grid["axes"][1] != 1:
            continue
        slab = grid["part"]
        footprints = {}
        for p in parts:
            if p["kind"] not in (COLUMN, WALL) or not p["ends"][0] < slab["level"] <= p["ends"][1]:
                continue
            if not all(p["lo"][k] < slab["hi"][k] and p["hi"][k] > slab["lo"][k] for k in (0, 1)):
                continue
            bounds = []
            for k in (0, 1):
                lines = grid["cuts"][k]
                lo = max(p["lo"][k], slab["lo"][k], min(lines))
                hi = min(p["hi"][k], slab["hi"][k], max(lines))
                bounds.extend((lo, hi))
            if any(bounds[j] >= bounds[j + 1] for j in (0, 2)):
                continue
            footprints[p["name"]] = bounds
            for k in (0, 1):
                grid["cuts"][k].update(bounds[2 * k : 2 * k + 2])
        slab["footprints"] = footprints


def grade(grids, tol, divisions):
    """Optional geometric grading at faces, axes and opening edges (+h,+2h,+4h...)."""
    if type(divisions) is not int or not 1 <= divisions <= 12:
        raise ValueError("Revisa las divisiones por espesor")
    for g in grids:
        u, v, w = g["axes"]
        h = max(tol * 1.5, g["part"]["size"][w] / divisions)
        for k in (u, v):
            cuts = g["cuts"][k]
            initial = sorted(cuts)
            for a, b in zip(initial, initial[1:]):
                offset = h
                while 2 * offset + h < b - a:
                    cuts.update((round(a + offset, 8), round(b - offset, 8)))
                    offset = 2 * offset + h


def crown(p, cells, nodes):
    """Consistent line forces on the upper edge, including nonuniform subdivisions."""
    loads = defaultdict(float)
    for c in cells:
        left, right = c["nodes"][3], c["nodes"][2]
        if nodes[left]["xyz"][2] == p["ends"][1]:
            for i in left, right:
                loads[i] += c["dx"] / 2
    length = sum(loads.values())
    if not length or any(
        not isclose(
            sum(nodes[i]["xyz"][k] * w for i, w in loads.items()) / length, p["center"][k], abs_tol=1e-8
        )
        for k in (0, 1)
    ):
        raise ValueError("Coronación incompleta o excéntrica · " + p["name"])
    p["crown"] = [[i, w / length] for i, w in loads.items()]
    for i, share in p["crown"]:
        if p.get("fixed"):
            n = nodes[i]
            n["wallGravity"] = n.get("wallGravity", 0.0) + p["fixed"] * share
    return dict(
        name=p["name"],
        length=length,
        nodes=len(loads),
        dead=p.get("fixed", 0),
        wx=p.get("wx", 0),
        wy=p.get("wy", 0),
    )


def connect(m):
    """Use one 6-DOF master per column and independent cross sections along walls."""
    nodes = m["nodes"]
    parts = {p["name"]: p for p in m["parts"]}
    by_host = defaultdict(list)
    for i, c in enumerate(m["shells"]):
        by_host[c["name"]].append((i, c))
    coords = {tuple(n["xyz"]): i for i, n in enumerate(nodes)}
    faces = []
    crowns = []
    masters = set()
    for host, items in by_host.items():
        slab = parts[host]
        if slab["kind"] == WALL:
            crowns.append(crown(slab, (c for _, c in items), nodes))
            continue
        claimed = set()
        for name, bounds in slab["footprints"].items():
            a, b, d, e = bounds
            owner = parts[name]
            contacts = []
            area = 0.0
            for i, c in items:
                x, y, _ = nodes[c["nodes"][0]]["xyz"]
                if a <= x + c["dx"] / 2 <= b and d <= y + c["dy"] / 2 <= e:
                    if i in claimed:
                        raise ValueError("Superficies de apoyo solapadas · " + host + " · " + name)
                    claimed.add(i)
                    contacts.append(i)
                    area += c["dx"] * c["dy"]
            if not contacts:
                m["warnings"].append(f"Sin contacto neto bajo {host} · {name}. Revisa el recorte.")
                continue
            ids = {i for j in contacts for i in m["shells"][j]["nodes"]}
            groups = set()
            for i in sorted(ids):
                pt = nodes[i]["xyz"]
                xy = owner["center"][:2]
                if owner.get("shell"):
                    axis = int(owner["size"][1] > owner["size"][0])
                    xy[axis] = pt[axis]
                master = coords.get((*xy, slab["level"]))
                if master not in ids or name not in nodes[master]["members"]:
                    raise ValueError("Apoyo sin eje continuo sobre material · " + host + " · " + name)
                if owner.get("eccentricity") and any(owner["eccentricity"]):
                    raise ValueError("Revisa la posición física del apoyo excéntrico · " + name)
                if master == i:
                    continue
                if (
                    nodes[i]["support"]
                    or nodes[master]["support"]
                    or nodes[i].get("master", master) != master
                ):
                    raise ValueError("Enlaces rígidos incompatibles · " + name)
                nodes[i]["master"] = master
                groups.add(master)
            if not groups:
                raise ValueError("Superficie sin ancho para transmitir esfuerzos · " + name)
            masters.update(groups)
            faces.append(
                dict(
                    slab=host,
                    support=name,
                    bounds=bounds,
                    area=area,
                    level=slab["level"],
                    sections=len(groups),
                    cells=contacts,
                    points=len(ids),
                )
            )
    if any("master" in nodes[i] for i in masters):
        raise ValueError("Ejes de apoyo superpuestos. Revisa las caras de conexión.")
    m["bearings"] = dict(faces=faces, crowns=crowns, links=sum("master" in n for n in nodes))


def spread(m, forces):
    """Consistent nodal tributaries on the clipped head, preserving P and r×P.

    Move only the explicit loads at the top of a column. Rigid projection
    preserves the original resultant even for an eccentric edge support.
    Gravity mass and lateral inertia remain at the original line of action.
    """
    import numpy as np

    nodes = m["nodes"]
    parts = {p["name"]: p for p in m["parts"]}
    loads = defaultdict(lambda: defaultdict(float))
    for face in m["bearings"]["faces"]:
        p = parts[face["support"]]
        if p.get("shell") or p["ends"][1] != face["level"]:
            continue
        for idx in face["cells"]:
            c = m["shells"][idx]
            for i in c["nodes"]:
                loads[p["name"]][i] += c["dx"] * c["dy"] / 4
    # The ordinary exchange packet already contains the column load and
    # the original nodal wind. Send the redistribution separately.
    adjustment = []
    for name, shares in loads.items():
        p = parts[name]
        axis = next(b["j"] for b in m["bars"] if b["name"] == name and b["top"])
        if any(nodes[i].get("master", i) != axis for i in shares):
            raise ValueError("Revisa el eje de reparto · " + name)
        area = sum(shares.values())
        if area <= 0:
            raise ValueError("Apoyo sin área efectiva · " + name)
        for case, vector in (
            (0, [0, 0, -p.get("fixed", 0)]),
            (7, [p.get("wx", 0), 0, 0]),
            (8, [0, p.get("wy", 0), 0]),
        ):
            if not any(vector):
                continue
            couple = np.zeros(3)
            for i, w in shares.items():
                f = np.array(vector) * (w / area)
                couple += np.cross(np.subtract(nodes[i]["xyz"], nodes[axis]["xyz"]), f)
                adjustment.append([i, case, [*f.tolist(), 0.0, 0.0, 0.0]])
            adjustment.append([axis, case, [-x for x in vector] + (-couple).tolist()])
    # Check the six resultants per case independently of the global solve.
    totals = defaultdict(lambda: np.zeros(6))
    sizes = defaultdict(float)
    origin = nodes[0]["xyz"]
    for i, case, v in adjustment:
        q = np.array(v, dtype=float)
        q[3:] += np.cross(np.subtract(nodes[i]["xyz"], origin), q[:3])
        totals[case] += q
        sizes[case] += float(abs(q).sum())
    if any(max(abs(q)) > 1e-9 * max(1.0, sizes[k]) for k, q in totals.items()):
        raise ValueError("El reparto no conserva las fuerzas y momentos de la carga aplicada")
    m["bearingLoads"] = adjustment
    for i, case, v in adjustment:
        forces[6 * i : 6 * i + 6, case] += v


def compatible(old, new):
    """Refinement may change the discretization but not the support model."""

    def values(model):
        b = model.get("bearings", {})
        return {
            (face["slab"], face["support"], face["level"], *face["bounds"]): face["area"]
            for face in b.get("faces", [])
        } | {(c["name"],): c["length"] for c in b.get("crowns", [])}

    a, b = values(old), values(new)
    if a.keys() != b.keys() or any(not isclose(v, b[k], rel_tol=1e-8, abs_tol=1e-10) for k, v in a.items()):
        raise ValueError("Cambió la superficie de apoyo o la longitud de coronación")
