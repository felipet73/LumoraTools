"""Rebuild competing STM topologies without changing imposed loads or supports."""

import numpy as np
from . import metal_collector_fit as fit

TARGETS = {
    "COMBINED": ("Anclaje", "Llave", "Placa"),
    "ANCHORS": ("Anclaje",),
    "KEYS": ("Anclaje", "Llave"),
}


def redundant(t, targets, *, selected=None, limit=25):
    """Keep collector feeds, rings, weight paths and pile legs, and at least
    four incident members. This is a proposal only. Stability needs a fresh solve."""
    links = t["links"]
    xyz = np.array([v["xyz"] for v in t["nodes"]])
    pairs = np.array([(v["i"], v["j"]) for v in links])
    delta = xyz[pairs[:, 0]] - xyz[pairs[:, 1]]
    axis = delta / np.linalg.norm(delta, axis=1)[:, None]
    degree = np.bincount(pairs.flatten(), minlength=len(xyz))
    demand = np.array([max(v["tensionKN"], v["compressionKN"]) for v in links])
    conflicts = []
    for n, node in enumerate(t["nodes"]):
        if node["kind"] not in targets or (selected is not None and n not in selected):
            continue
        ids = np.flatnonzero((pairs == n).any(1))
        cosine = np.abs(axis[ids] @ axis[ids].T)
        for i, j in zip(*np.where(np.triu(cosine, 1) > np.cos(np.radians(limit)))):
            conflicts.append((-cosine[i, j], ids[i], ids[j]))
    counts = np.bincount([v for _, i, j in conflicts for v in (i, j)], minlength=len(links))
    drop = set()
    for _, i, j in sorted(conflicts):
        if i in drop or j in drop:
            continue
        for k in sorted((i, j), key=lambda k: demand[k] / counts[k]):
            x, y = pairs[k]
            if links[k]["role"] != "UPPER" or min(degree[x], degree[y]) <= 4:
                continue
            degree[[x, y]] -= 1
            drop.add(k)
            break
    return {tuple(pairs[k]) for k in drop}


def acceptable(base, trial):
    """Compare like with like, including uniform EA. Reject lost seats and new deficits."""
    a, b = base["fitStudy"], trial["fitStudy"]
    if (
        trial["fit"] < base["fit"]
        or trial["blocked"] > base["blocked"]
        or b["over"] > a["over"]
        or b["uniformOver"] > a["uniformOver"]
        or b["steelDC"] > max(1, a["steelDC"])
        or trial["bearingPeak"] > max(1, base["bearingPeak"])
        or b["maxResidualKN"] > 1e-5
        or trial["angleFailures"] >= base["angleFailures"]
    ):
        return False
    for old, new in zip([a["uniform"], *a["states"]], [b["uniform"], *b["states"]], strict=True):
        if any(
            new[key] > old[key] for key in ("nodeFailures", "strutFailures", "strutPending", "angleFailures")
        ):
            return False
        if new["peak"] > max(1, old["peak"]) or new["strutPeak"] > max(1, old["strutPeak"]):
            return False
    return True


def refine(args, original):
    r = args[0]
    q = original["summary"]
    goal = r["layout"].get("angleGoal", "COMBINED")
    offsets = {(v["owner"], v["index"]): v["offsetMM"] for v in original["nodes"] if v["kind"] == "Colector"}
    study = dict(
        goal=goal, before=q["angleFailures"], after=q["angleFailures"], removed=0, rejected=[], approved=False
    )
    q["angular"] = study
    for mode in dict.fromkeys((goal, "ANCHORS")):
        drop = redundant(original, TARGETS[mode])
        if not drop:
            continue
        try:
            t = fit.size(args, q["depthMM"], offsets, drop)
            new = t["summary"]
            if not acceptable(q, new):
                study["rejected"].append(mode + " · sin mejora compatible de ángulos, secciones y asientos")
                continue
            fit.audit(r, t)
        except (ValueError, np.linalg.LinAlgError) as exc:
            study["rejected"].append(mode + " · " + str(exc)[:160])
            continue
        study.update(after=new["angleFailures"], removed=len(drop), used=mode)
        new["angular"] = study
        new["fitStudy"]["step"] = q["fitStudy"]["step"]
        return t
    return original


def joint_counts(t):
    result = {}
    for node in t["nodes"]:
        if node["kind"] != "Junta":
            continue
        row = result.setdefault(node["owner"], dict(active=0, below=0, minimum=None))
        if "angle" in node:
            angle = node["angle"]["deg"]
            row["active"] += 1
            row["below"] += int(angle < 25 - 1e-7)
            row["minimum"] = min(angle, row["minimum"] if row["minimum"] is not None else 90)
    return result


def junction(args, field):
    """Target a sector of each joint and remove nearly collinear shortcuts.
    Limit the search to one corner per support per pass. Pruning all four
    can destroy the load path to adjacent caps. Recheck the full network."""
    from .metal_joint_transfer import goal

    r, base, blocks, bottom, gravity, *_ = args
    q = field["summary"]
    before = joint_counts(field)
    review = dict(before=before, after=before, removed=0, rejected=[], approved=False)
    q["junction"] = review
    if not any(v["below"] for v in before.values()):
        return field
    pins = field["nodes"]
    offsets = {(n["owner"], n["index"]): n["offsetMM"] for n in pins if n["kind"] == "Colector"}
    depth = q["depthMM"]
    # Rebuild the full graph once to retain every previous pruning decision.
    _, _, pairs, _ = fit.co.network(r, base, blocks, bottom, gravity, depth, offsets=offsets)
    parent = set(map(tuple, pairs)) - {(v["i"], v["j"]) for v in field["links"]}
    center = np.array(pins[gravity]["xyz"])
    order = {}
    for *_, corners in blocks:
        name = pins[corners[0]]["owner"]
        order[name] = sorted(corners, key=lambda i: np.linalg.norm(np.array(pins[i]["xyz"]) - center))
    selected = {ids[1 if goal(r["layout"], name) == "SHEAR" else -1] for name, ids in order.items()}
    cut = redundant(field, ("Junta",), selected=selected) | redundant(field, ("Junta",), limit=1)
    if not cut:
        return field
    try:
        candidate = fit.size(args, depth, offsets, parent | cut)
        old, new = q, candidate["summary"]
        after = joint_counts(candidate)
        if (
            not acceptable(old, new)
            or any(
                after[n]["below"] > v["below"] or after[n]["active"] < v["active"] for n, v in before.items()
            )
            or sum(v["below"] for v in after.values()) >= sum(v["below"] for v in before.values())
        ):
            review["rejected"].append("Sin mejora compatible de ángulos, capacidad o encaje en la junta")
            return field
        fit.audit(r, candidate)
    except (ValueError, np.linalg.LinAlgError) as exc:
        review["rejected"].append(str(exc)[:160])
        return field
    new["junction"] = dict(review, after=after, removed=len(cut))
    new["fitStudy"]["step"] = q["fitStudy"]["step"]
    new["angular"] = dict(q["angular"], after=new["angleFailures"], removed=len(parent | cut))
    return candidate


def trace(checks, field, P):
    """Repeat only matched reference states with the selected field's actual EA.
    Report concurrent strut/tie pairs on the owning support and its collectors.
    The block model remains a separate check, without summing resistances.
    """
    from . import metal_direct_stm as direct

    indices = sorted({item["state"] for item in checks if "state" in item})
    if not indices:
        return
    nodes = field["nodes"]
    xyz = np.asarray([n["xyz"] for n in nodes]) / 1000
    links = field["links"]
    pairs = np.array([(v["i"], v["j"]) for v in links])
    loads = np.pad(P[indices], ((0, 0), (0, len(nodes) - P.shape[1]), (0, 0))) / 1000
    force, axis, _ = direct.truss.resolve(xyz, pairs, loads, axial_rigidity=[v["eaN"] for v in links])
    for k, idx in enumerate(indices):
        concurrent = [{} for _ in nodes]
        direct.acute_angles(pairs, force[k : k + 1], axis, [idx], concurrent)
        for item in checks:
            if item.get("state") != idx:
                continue
            active = [
                (v["angle"]["deg"], j, v["angle"])
                for j, v in enumerate(concurrent)
                if "angle" in v and nodes[j]["owner"] == item["owner"]
            ]
            if not active:
                continue
            deg, j, pair = min(active)
            item["concurrent"] = dict(
                deg=deg,
                node=j + 1,
                kind=nodes[j]["kind"],
                index=nodes[j]["index"],
                strut=pair["strut"] + 1,
                tie=pair["tie"] + 1,
                below=sum(v[0] < 25 - 1e-7 for v in active),
                active=len(active),
            )
