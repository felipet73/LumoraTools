"""Member end compatibility and surface substructures in the building axes."""

import numpy as np

from .frame_sparse import add

from .frame_geometry import identity
from .wall_membrane import element


def member(bar, k, t, forces):
    # The same rigid arm at I and J retains the orthogonal clear span.
    if "offset" in bar:
        x, y, z = bar["offset"]
        arm = np.array([[0, z, -y], [-z, 0, x], [y, -x, 0]])
        transform = np.eye(12)
        for i in (0, 6):
            transform[i:i+3, i+3:i+6] = arm
        t = t @ transform
    released = bar.get("released")
    if released:
        # Condense both stiffness and consistent loads at the hinge, after the arm.
        transfer = np.linalg.solve(k[np.ix_(released, released)], k[released]).T
        k = k - transfer @ k[released]
        forces = forces - transfer @ forces[released]
        k[released, :] = 0
        k[:, released] = 0
        forces[released] = 0
    return k, t, forces


def block(name, kind, ids, dofs, stiffness, dead, delta=None):
    return dict(name=name, kind=kind, id=identity(kind, name, *ids), nodes=list(ids),
                dofs=list(map(int, dofs)), stiffness=stiffness.tolist(), dead=dead.tolist(),
                delta=(stiffness if delta is None else delta).tolist())


def wall(panel, corrections):
    # Product K U - f gives the actual interface reactions, distinct from the
    # correction dK for the unperforated Timoshenko member in the host.
    ids = panel.ids
    dofs = [6 * i + j for i in ids for j in range(6)]
    index = [dofs.index(d) for d in panel.global_dof]
    k = np.zeros((len(dofs), len(dofs)))
    k[np.ix_(index, index)] = panel.K * np.outer(panel.sign, panel.sign)
    f = np.zeros(len(dofs))
    f[index] = panel.f * panel.sign
    delta = k.copy()
    for idx, correction in corrections:
        pos = [dofs.index(d) for d in idx]
        delta[np.ix_(pos, pos)] += correction
    return dict(block(panel.name, "wall", ids, dofs, k, f, delta), axis=panel.axis)


def slabs(model, K):
    points = {tuple(node["xyz"]): i for i, node in enumerate(model["nodes"])}
    covered = set()
    for part in model["parts"]:
        if not part.get("membrane") or part.get("shell"):
            continue
        name = part["name"]
        for (x1, x2), (y1, y2) in part["panels"]:
            try:
                ids = [points[x, y, part["level"]] for x, y in ((x1,y1),(x2,y1),(x2,y2),(x1,y2))]
            except KeyError as exc:
                raise ValueError("La membrana necesita cuatro esquinas conectadas · " + name) from exc
            if tuple(ids) in covered:
                raise ValueError("Dos membranas ocupan el mismo paño · " + name)
            covered.add(tuple(ids))
            for x, y, z in points:
                if z == part["level"] and x1 <= x <= x2 and y1 <= y <= y2 and (x not in (x1,x2) or y not in (y1,y2)):
                    raise ValueError("Subdivide la losa para conectar todos sus nudos · " + name)
            dofs = [6 * i + j for i in ids for j in (0, 1)]
            k, _ = element(x2-x1, y2-y1, part["size"][2], 4.7e6 * np.sqrt(part.get("fc",28)))
            add(K, dofs, k)
            yield block(name, "slab", ids, dofs, k, np.zeros(8))


def reference(model):
    if "fem" not in model:
        return model
    if "analysis" not in model["fem"]:
        raise ValueError("Recalcula el estudio MEF de muros para comparar la misma malla.")
    return dict(model, **model["fem"]["analysis"])
