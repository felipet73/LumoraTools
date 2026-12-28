"""Galerkin coupling on an internal cut. Only the remote perimeter is driven
by global displacements. Small rotations, bonded interface, SI (kN, m).
"""

from collections import defaultdict
from itertools import product

import numpy as np

from . import frame_hex, frame_patch as patch, frame_shell, frame_solver
from .frame_sparse import Assembly, add
from .frame_surface import cutouts

EPS = patch.EPS


def trace(r):
    """[I,-skew(r)] maps translation and infinitesimal rotation to a point."""
    x, y, z = r
    return np.array([[1.0, 0, 0, 0, z, -y], [0, 1, 0, -z, 0, x], [0, 0, 1, y, -x, 0]])


def _members(m, b, outer):
    for p in m["parts"]:
        if np.any(np.minimum(p["hi"], outer[1]) - np.maximum(p["lo"], outer[0]) < -EPS):
            continue
        name = p["name"]
        if p.get("shell"):
            faces = b.shells[name]
            if not faces or any(f["loads"] != faces[0]["loads"] for f in faces):
                raise ValueError("Revisa las cargas de la lámina · " + name)
            axes = ["XYZ".index(d) for d in faces[0].get("plane", "XY")]
            w = 3 - sum(axes)
            box = np.array([p["lo"], p["hi"]], float)
            box[:, w] = b.xyz[faces[0]["nodes"][0], w]
        else:
            bars = b.bars[name]
            if not bars or any(e.get("offset") or e.get("released") or e.get("patches") for e in bars):
                raise ValueError("Revisa la conexión o cargas de la barra · " + name)
            axes = [p["axis"]]
            coords = b.xyz[[e[k] for e in bars for k in ("i", "j")]]
            box = np.array([coords.min(axis=0), coords.max(axis=0)])
            if (
                sum(np.ptp(box, axis=0) > EPS) != 1
                or abs(sum(e["length"] for e in bars) - np.ptp(box[:, axes[0]])) > EPS
            ):
                raise ValueError("Eje discontinuo · " + name)
        if np.all(box[1] >= outer[0] - EPS) and np.all(box[0] <= outer[1] + EPS):
            yield p, axes, box


def _lines(outer, domains, members, h):
    anchors = [set(pair) for pair in outer.T]
    for limits in domains:
        for line, pair in zip(anchors, np.array(limits).T):
            line.update(pair)
    for p, axes, box in members:
        for line, pair in zip(anchors, box.T):
            line.update(pair)
        if len(axes) == 1:
            d = axes[0]
            anchors[d].update([p["lo"][d], p["hi"][d]])
        for hole in cutouts(p):
            for d in axes:
                anchors[d].update([hole["lo"][d], hole["hi"][d]])
    for line, (left, right) in zip(anchors, outer.T):
        xs = np.unique(np.round([x for x in line if left - EPS <= x <= right + EPS], 8))
        if (right - left) / h > 1000 or len(xs) > 1000:
            raise ValueError("Banda de transición demasiado extensa")
        yield np.round(
            np.r_[
                xs[0],
                np.concatenate(
                    [
                        np.linspace(x, y, max(1, int(np.ceil((y - x) / h - EPS))) + 1)[1:]
                        for x, y in zip(xs, xs[1:])
                    ]
                ),
            ],
            9,
        )


def _element(m, b, p, axes, size, mid, transition=False, band_limits=None, section=None):
    name = p["name"]
    dx = size[axes[0]]
    if len(axes) == 2:
        dy = size[axes[1]]
        c = b.shells[name][0]
        u, v = np.eye(3)[axes]
        rotation = np.array([u, v, np.cross(u, v)])
        # The analytical slab joint is at floor level. Translate to the
        # actual midsurface before forming the membrane/bending strains.
        r = np.zeros(3)
        w = 3 - sum(axes)
        r[w] = p["center"][w] - mid[w]
        arm = np.eye(6)
        arm[:3] = trace(r)
        T = np.kron(np.eye(4), np.kron(np.eye(2), rotation) @ arm)
        k = frame_shell.element(dx, dy, c["t"], c["fc"])[0]
        f = np.zeros((24, 9))
        f[2::6, :5] = -np.array(c["loads"]) * dx * dy / 4
        if p["kind"] == "IfcWall" and abs(mid[2] + dy / 2 - p["hi"][2]) < EPS:
            _top(f.reshape(4, 6, 9)[2:], p, dx / p["size"][axes[0]])
        return T.T @ k @ T, f
    bars = b.bars[name]
    d = axes[0]
    # Match the gravity density used on the solid portion, including
    # physical beam ends that stop short of their analytical axes.
    q = sum(e["length"] * (e["weight"] + (e["extra"] if d != 2 else 0)) for e in bars) / p["size"][d]
    bar = dict(bars[0], length=dx, weight=q if p["lo"][d] <= mid[d] <= p["hi"][d] else 0, extra=0)
    bar["transverseShear"] = transition
    factor = m["input"]["column" if d == 2 else "beam"]
    if transition and band_limits is not None:
        from .frame_transition import bending_factor

        factor = bending_factor(factor, d, mid, *band_limits)
    k, T = frame_solver.stiffness(bar, factor)
    if transition:
        from .frame_transition import section_offset

        # Conjugate map for stiffness and distributed loads at the physical
        # centroid. Leave the analytical line (and its shared DOFs) in place.
        arm = np.eye(6)
        arm[:3] = trace(section_offset(p, mid))
        T = T @ np.kron(np.eye(2), arm)
    f = T.T @ frame_solver.equivalent(bar, {})[0]
    if d == 2 and abs(mid[2] + dx / 2 - p["hi"][2]) < EPS:
        _top(f.reshape(2, 6, 9)[1:], p, 1)
    if section is not None:
        from . import frame_joint

        # Self-weight has already been reduced by union in frame_geometry.
        # Keep the project load line for equality of all six resultants.
        return frame_joint.stiffness(bar, factor, section), f
    return T.T @ k @ T, f


def _top(f, p, share):
    for axis, case, key, sign in [(0, 7, "wx", 1), (1, 8, "wy", 1), (2, 0, "fixed", -1)]:
        f[:, axis, case] += sign * share * p.get(key, 0) / len(f)


def _locate(points, axes, vertices, ids):
    """Interpolate on an existing cell. Never bridge a void with nearest nodes."""
    a = vertices[:, 0, axes]
    span = vertices[:, len(vertices[0]) // 2, axes] - a
    for x in points:
        offsets = x[axes] - a
        hits = np.flatnonzero(((offsets >= -EPS) & (offsets <= span + EPS)).all(axis=1))
        if not len(hits):
            yield None
            continue
        j = hits[0]
        r = np.clip(offsets[j] / span[j], 0, 1)
        if len(axes) == 2:
            u, v = r
            weights = [(1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v]
        else:
            weights = [1 - r[0], r[0]]
        yield [(n, w) for n, w in zip(ids[j], weights) if w > 1e-12]


def _geometry(m, b, grid, zone, preview=False):
    t = grid["host"]["size"][grid["axes"][2]]
    patches = [patch.parts_in(m, zone, x, True) for x in zone["coupledMargins"]]
    domains = [item[2] for item in patches]
    width = 2 * t
    if zone.get("joint"):
        # Same remote perimeter for all three cuts. Add one physical beam
        # depth to let the eccentric web and the shell distribute forces.
        width += max(
            (p["size"][2] for item in patches for p in item[3] if p["kind"] == "IfcBeam"),
            default=0,
        )
    outer = np.round(
        [
            np.min(np.array(domains)[:, 0], axis=0) - width,
            np.max(np.array(domains)[:, 1], axis=0) + width,
        ],
        8,
    )
    members = list(_members(m, b, outer))
    lines = list(_lines(outer, domains, members, t / 3))
    nodes = {}
    elements = []
    edges = defaultdict(set)
    cells = defaultdict(list)
    counts = [0, 0]
    inner = np.asarray(grid["domain"])
    slabs = [p for p, _, _ in members if p["kind"] == "IfcSlab"] if zone.get("joint") else []
    joints = {}
    if preview and slabs:
        grid["webLines"] = []
    for p, axes, box in members:
        name = p["name"]
        ranges = []
        for d in axes:
            line = lines[d]
            line = line[(line >= box[0, d] - EPS) & (line <= box[1, d] + EPS)]
            ranges.append(list(zip(line, line[1:])))
        holes = list(cutouts(p))
        shape = np.array([[0], [1]]) if len(axes) == 1 else np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
        for intervals in product(*ranges):
            pair = box.copy()
            pair[:, axes] = np.array(intervals).T
            mid = pair.mean(axis=0)
            if name in grid["masks"] and np.all((mid >= inner[0] - EPS) & (mid <= inner[1] + EPS)):
                continue
            if any(all(h["lo"][d] < mid[d] < h["hi"][d] for d in axes) for h in holes):
                continue
            verts = np.tile(pair[0], (len(shape), 1))
            verts[:, axes] += shape * (pair[1] - pair[0])[axes]
            ids = [nodes.setdefault(tuple(v), len(nodes)) for v in verts.round(9)]
            for d in axes:
                for side in range(2):
                    if (
                        abs(pair[side, d] - outer[side, d]) < EPS
                        and (box[side, d] - outer[side, d]) * (2 * side - 1) > EPS
                    ):
                        edges[name].update(
                            i for i, v in zip(ids, verts) if abs(v[d] - outer[side, d]) < EPS
                        )
            if p["kind"] in ("IfcColumn", "IfcWall") and box[0, 2] >= outer[0, 2] - EPS:
                raise ValueError("La franja alcanza la base · revisa los apoyos")
            if len(nodes) > 12000:
                raise ValueError("Demasiados nudos en la franja exterior")
            cells[name].append(ids)
            if preview and slabs and p["kind"] == "IfcBeam":
                from . import frame_joint

                grid["webLines"].extend(frame_joint.outline(p, slabs, pair, inner))
            if not preview:
                section = None
                if slabs and p["kind"] == "IfcBeam":
                    from . import frame_joint

                    section = frame_joint.web(p, slabs, mid)
                    if section is not None:
                        a = joints.setdefault(
                            name, dict(name=name, segments=0, sharedM3=0.0, minWebM2=section["area"])
                        )
                        a["segments"] += 1
                        a["sharedM3"] += float(
                            section["shared"] * (pair[1, p["axis"]] - pair[0, p["axis"]])
                        )
                        a["minWebM2"] = min(a["minWebM2"], section["area"])
                k, f = _element(
                    m,
                    b,
                    p,
                    axes,
                    (pair[1] - pair[0]).round(10),
                    mid,
                    zone.get("transition", False),
                    (inner, outer),
                    section,
                )
                elements.append(((np.array(ids)[:, None] * 6 + np.arange(6)).ravel(), k, f))
            counts[len(axes) - 1] += 1
    if zone.get("joint") and not preview:
        grid["joints"] = list(joints.values())
    if not edges or not counts[1]:
        raise ValueError("Se necesita una lámina y un contorno exterior recuperable")
    xyz = np.array(list(nodes))
    return xyz, elements, edges, cells, counts, members, outer


def wire(m, grid, zone):
    xyz, _, edges, cells, _, _, _ = _geometry(m, patch.Boundary(m), grid, zone, preview=True)
    border = set().union(*edges.values())
    lines = set()
    for faces in cells.values():
        for face in faces:
            lines.update(tuple(sorted(pair)) for pair in zip(face, face[1:] + face[:1]))
    inner = []
    remote = []
    for i, j in sorted(lines):
        (remote if i in border and j in border else inner).extend((xyz[i], xyz[j]))
    return inner, remote


def band(m, b, grid, zone):
    xyz, elements, edges, cells, counts, members, outer = _geometry(m, b, grid, zone)
    F = np.zeros((len(xyz), 6, 9))
    for ids, _, force in elements:
        F.reshape(-1, 9)[ids] += force
    seismic = (
        patch.inside(b.xyz, dict(lo=outer[0], hi=outer[1])) & b.quake.any(axis=1) & ~b.inertia_nodes(grid)
    )
    fixed = {}
    ties = {}
    # The slab owns the flange in the composite section. Retain its trace
    # in the overlap instead of making the entire strip a rigid beam end.
    flange = set()
    if zone.get("joint"):
        for p in grid["parts"]:
            if p["kind"] == "IfcSlab":
                flange.update(grid["cuts"].get(p["name"], ()))
    for p, axes, box in sorted(members, key=lambda item: -len(item[1])):
        name = p["name"]
        if not cells[name]:
            continue
        ids = np.asarray(cells[name])
        verts = xyz[ids]
        if edges[name]:
            keys = sorted(edges[name])
            fixed.update(zip(keys, b.interpolate(p, xyz[keys], full=True)))
        cuts = sorted(grid["cuts"].get(name, ()))
        for i, weights in zip(cuts, _locate(grid["points"][cuts], axes, verts, ids)):
            if weights is None:
                raise ValueError("Sin lámina o barra adyacente en el corte · " + name)
            if not (i in flange and i in ties and p["kind"] == "IfcBeam"):
                ties[i] = weights
        ix = np.flatnonzero(seismic & patch.inside(b.xyz, dict(lo=box[0], hi=box[1])))
        for i, weights in zip(ix, _locate(b.xyz[ix], axes, verts, ids)):
            if weights is None:
                continue
            for j, w in weights:
                for d in (0, 1):
                    F[j, d, 5 + d] += w * b.quake[i, d]
            seismic[i] = False
    if zone.get("volume") and hasattr(b, "external"):
        from . import frame_border

        frame_border.trace(b, members, edges, xyz, fixed, grid)
    if seismic.any():
        raise ValueError("Inercia sin transferir en la franja exterior")
    if not ties or set(ties) != set().union(*grid["cuts"].values()):
        raise ValueError("Corte sin conexión completa")
    if any(j in fixed for row in ties.values() for j, _ in row):
        raise ValueError("Corte demasiado próximo al contorno exterior")
    return xyz, elements, F, ties, fixed, counts, outer


def _condense(solid, cells, mixed, maps):
    """Eliminate slave DOFs elementwise. Interior blocks can be shared."""
    affected = np.zeros(len(solid) // 3, bool)
    affected[list(maps)] = True
    cut = affected[cells].any(axis=1)
    for hit, cell, (ids, k) in zip(cut, cells, solid.blocks, strict=True):
        if not hit:
            add(mixed, ids, k)
            continue
        keys = np.unique(
            np.concatenate(
                [maps[n][0] if n in maps else ids[j * 3 : j * 3 + 3] for j, n in enumerate(cell)]
            )
        )
        P = np.zeros((24, len(keys)))
        for j, n in enumerate(cell):
            if n in maps:
                dofs, a = maps[n]
                P[3 * j : 3 * j + 3, np.searchsorted(keys, dofs)] = a
            else:
                rows = np.arange(3) + 3 * j
                P[rows, np.searchsorted(keys, ids[rows])] = 1
        add(mixed, keys, P.T @ k @ P)


def wrench(points, origin, forces):
    moments = np.cross((points - origin)[:, None, :], forces[:, :3].transpose(0, 2, 1))
    total = np.vstack([forces[:, :3].sum(axis=0), moments.sum(axis=0).T])
    if forces.shape[1] == 6:
        total[3:] += forces[:, 3:].sum(axis=0)
    return total


def audit(points, xyz, ties, U, q, residual, band_residual):
    """Independent nodal action/reaction check with r cross F and virtual work."""
    nodal = np.zeros_like(q)
    jump = 0.0
    for i, row in ties.items():
        u = np.zeros_like(U[i])
        for j, w in row:
            r = points[i] - xyz[j]
            u += w * (q[j, :3] + np.cross(q[j, 3:].T, r).T)
            nodal[j, :3] += w * residual[i]
            nodal[j, 3:] += w * np.cross(r, residual[i].T).T
        jump = max(jump, float(abs(U[i] - u).max()))
    masters = np.unique([j for row in ties.values() for j, _ in row])
    defect = nodal[masters] + band_residual[masters]
    cut = list(ties)
    work = np.einsum("ijk,ijl->kl", residual[cut], U[cut]) + np.einsum(
        "ijk,ijl->kl", band_residual[masters], q[masters]
    )
    errors = [np.max(abs(defect[:, :3])), np.max(abs(defect[:, 3:])), np.max(abs(work))]
    if not (jump <= 1e-10 and np.all(np.array(errors) <= 1e-6)):
        raise ValueError("Revisa la compatibilidad, fuerzas, momentos y trabajo en el corte")
    return dict(
        masters=len(masters),
        slaves=len(cut),
        gapMm=float(1000 * jump),
        forceKN=float(errors[0]),
        momentKNm=float(errors[1]),
        workKNm=float(errors[2]),
    )


def solve(m, b, grid, zone, loads, locked, prescribed):
    xyz, elements, F, ties, fixed, counts, outer = band(m, b, grid, zone)
    points = grid["points"]
    solid, recover = frame_hex.assemble(
        points, grid["cells"], grid["sizes"], grid["fc"], grid.get("mapped")
    )
    offset = len(solid)
    mixed = Assembly(len(points) + 2 * len(xyz), translations_only=True)
    rhs = np.vstack([loads.reshape(-1, 9), F.reshape(-1, 9)])
    free = np.ones(len(mixed), bool)
    maps = {}
    for i, row in ties.items():
        ids = (offset + np.array([j for j, _ in row])[:, None] * 6 + np.arange(6)).ravel()
        H = np.hstack([w * trace(points[i] - xyz[j]) for j, w in row])
        maps[i] = ids, H
        rhs[ids] += H.T @ loads[i]
        free[i * 3 : i * 3 + 3] = False
    _condense(solid, grid["cells"], mixed, maps)
    widths = []
    centers = []
    for ids, k, _ in elements:
        add(mixed, offset + ids, k)
        centers.append(xyz[ids[::6] // 6].mean(axis=0))
        widths.append(np.ptp(xyz[ids[::6] // 6], axis=0))
    lift = np.zeros_like(rhs)
    for j, val in fixed.items():
        dofs = offset + j * 6 + np.arange(6)
        free[dofs] = False
        lift[dofs] = val
    if "otherTrace" in grid:
        # Identical loads and local stiffness. Only the displacement/rotation
        # field imposed on the remote perimeter changes in the second solve.
        alternate = np.zeros_like(lift)
        for j, value in grid["otherTrace"].items():
            alternate[offset + 6*j:offset + 6*j + 6] = value
        lift = np.hstack([lift, alternate])
        rhs = np.hstack([rhs, rhs])
    coords = np.vstack([grid.get("nominal", points), np.repeat(xyz, 2, axis=0)])
    state = lift + mixed.solve(
        rhs - mixed @ lift,
        [{"xyz": p} for p in coords],
        np.flatnonzero(free),
        [],
        brick_sizes=np.vstack([grid["sizes"], widths]),
        block_centers=np.vstack([coords[grid["cells"]].mean(axis=1), centers]),
    )
    for i, (ids, H) in maps.items():
        state[i * 3 : i * 3 + 3] = H @ state[ids]
    if "otherTrace" in grid:
        from . import frame_border

        state, replay = np.hsplit(state, 2)
        grid["replay"] = replay[:offset].reshape(loads.shape)
        frame_border.check(m, grid, xyz, fixed, state[:offset].reshape(loads.shape), grid["replay"])
    U = state[:offset].reshape(loads.shape)
    q = state[offset:].reshape(F.shape)
    R = (solid @ state[:offset]).reshape(loads.shape) - loads
    B = -F
    for ids, k, _ in elements:
        B.reshape(-1, 9)[ids] += k @ state[offset + ids]
    report = audit(points, xyz, ties, U, q, R, B)
    origin = outer.mean(axis=0)
    total = wrench(points, origin, loads)
    combined = total + wrench(xyz, origin, F)
    remote = list(fixed)
    balance = max(
        np.max(abs(total + wrench(points[locked], origin, R[locked])) / np.maximum(1, abs(total))),
        np.max(abs(combined + wrench(xyz[remote], origin, B[remote])) / np.maximum(1, abs(combined))),
    )
    if not balance < 1e-6:
        raise ValueError("Desequilibrio de fuerzas o momentos en el conjunto acoplado")
    report.update(
        shells=counts[1],
        bars=counts[0],
        outer=outer.tolist(),
        remote=len(fixed),
        correctionMm=float(abs(U[locked] - prescribed).max() * 1000),
    )
    return U, recover, dict(mixed.stats, balance=float(balance), loads=combined.tolist(), coupling=report)
