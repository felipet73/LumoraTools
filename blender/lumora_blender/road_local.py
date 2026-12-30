"""Independent quadtree panels, constrained edges and sparse deck solve (SI)."""

from bisect import bisect_right
import numpy as np
from . import road_sections as section, road_quadratic as q9
from .road_shell import panel, plan, web

UNIT = 64
LIMIT = 1800


def initial(lines, ys):
    return [
        (i * UNIT, j * UNIT, UNIT) for i in range(sum(len(x) - 1 for x in lines)) for j in range(len(ys) - 1)
    ]


def corners(cell):
    i, j, d = cell
    return [(i, j), (i + d, j), (i + d, j + d), (i, j + d)]


def coord(axis, i, order=1):
    k, r = divmod(i, UNIT * order)
    return axis[k] + (axis[k + 1] - axis[k]) * r / (UNIT * order) if r else axis[k]


def points(cell, order):
    if order == 1:
        return corners(cell)
    i, j, d = cell
    return [(2 * i + a * d, 2 * j + b * d) for a in range(3) for b in range(3)]


def refine(cells, field, fraction, m, xs, ys, tracks):
    """Rank locally, favouring high moments and bearing/tyre strips. No through cuts."""
    peak = max(1e-9, max(field))

    def key(item):
        (i, j, d), v = item
        pad = i % (m * UNIT) == 0 or (i + d) % (m * UNIT) == 0
        y, z = coord(ys, j), coord(ys, j + d)
        area = (coord(xs, i + d) - coord(xs, i)) * (z - y)
        score = area * (
            0.12 + v / peak + (0.5 if pad else 0) + (0.18 if any(y <= t <= z for t in tracks) else 0)
        )
        return (-int(score * 1e6 + 0.5), i, j)

    count = (len(cells) * fraction + 99) // 100
    selected = {c for c, _ in sorted(zip(cells, field), key=key)[:count]}
    return split(cells, selected)


def split(cells, selected):
    out = []
    for c in cells:
        if c not in selected:
            out.append(c)
        else:
            i, j, d = c
            h = d // 2
            out.extend((x, y, h) for x in (i, i + h) for y in (j, j + h))
    return out


def node_count(cells, m, continuous, order=1):
    return len(
        {
            (0 if continuous else i // (m * UNIT), x, y)
            for i, j, d in cells
            for x, y in points((i, j, d), order)
        }
    )


class Sparse:
    """Lower block storage. Allocate fill on demand and reuse LDLᵀ for all load cases."""

    def __init__(self, size, fixed):
        self.rows = [slice(i, min(i + 50, size)) for i in range(0, size, 50)]
        self.cols = [{} for _ in self.rows]
        self.fixed = set(fixed)
        self.size = size
        self.ready = False
        self.elements = None

    def add(self, ids, k):
        if self.elements is not None:
            self.elements.append((ids, k))
        parts = {}
        for pos, i in enumerate(ids):
            if i not in self.fixed:
                parts.setdefault(i // 50, []).append((i % 50, pos))
        for j, cols in parts.items():
            col, src = zip(*cols)
            for i, rows in parts.items():
                if i < j:
                    continue
                row, dst = zip(*rows)
                if i not in self.cols[j]:
                    self.cols[j][i] = np.zeros(tuple(self.rows[t].stop - self.rows[t].start for t in (i, j)))
                self.cols[j][i][np.ix_(row, col)] += k[np.ix_(dst, src)]

    def factor(self):
        for i in self.fixed:
            self.cols[i // 50][i // 50][i % 50, i % 50] = 1
        for j, col in enumerate(self.cols):
            D = col.pop(j)
            # Cholesky rejects a mechanism rather than regularizing it.
            R = np.linalg.inv(np.linalg.cholesky((D + D.T) * 0.5))
            inv = R.T @ R
            others = sorted(col)
            for i in others:
                L = col[i] @ inv
                for t in others:
                    if t > i:
                        continue
                    block = L @ col[t].T
                    if i in self.cols[t]:
                        self.cols[t][i] -= block
                    else:
                        self.cols[t][i] = -block
            for i in others:
                col[i] = col[i] @ inv
            col[j] = inv
        self.ready = True

    def solve_loads(self, F):
        """Solve in-place. On fine patches correct the residual element by element.

        For very short webs EI/L³ amplifies cancellation. Compute internal
        forces in a translating frame, using virtual work to recover the
        eliminated vertical force. Springs act in the absolute frame.
        """
        if self.elements is None:
            return self.solve(F, overwrite=True)
        block = min(512, max(64, 6_000_000 // self.size))
        for j in range(0, F.shape[1], block):
            residual = F[:, j : j + block]
            u = self.solve(residual)
            for ids, k in self.elements:
                v = u[ids]
                if ids[0] % 5 == 2:  # bearing quadrature
                    residual[ids] -= k @ v
                else:
                    v[2::5] -= v[2].copy()
                    q = k @ v
                    q[2] = -q[7::5].sum(axis=0)
                    residual[ids] -= q
            residual[:] = u + self.solve(residual)
        return F

    def solve(self, F, *, overwrite=False):
        if not self.ready:
            self.factor()
        u = F if overwrite else F.copy()
        u[list(self.fixed)] = 0
        for j, col in enumerate(self.cols):
            v = u[self.rows[j]]
            for i, L in col.items():
                if i != j:
                    u[self.rows[i]] -= L @ v
            v[:] = col[j] @ v
        for j in reversed(range(len(self.cols))):
            for i, L in self.cols[j].items():
                if i != j:
                    u[self.rows[j]] -= L.T @ u[self.rows[i]]
        return u


class Mesh:
    def __init__(self, cells, xs, ys, s, transverse=None):
        self.spec = s
        self.ys = ys  # Only physical girders have web segments, loads, cuts and pads.
        if transverse is not None:
            ys = transverse
        self.sections = None
        self.trace = {}
        self.cells = cells
        self.boxes = []
        self.order = order = s.get("contact", {}).get("order", 1)
        nodes = {p for c in cells for p in points(c, order)}
        self.count = len(nodes)
        slaves = {}
        for i, j, d in cells:
            i *= order
            j *= order
            for r in range(1, d * order):
                if r == d:
                    continue
                t = r / (d * order)
                weights = q9.basis(t) if order == 2 else (1 - t, t)
                for a in (0, d * order):
                    if (i + r, j + a) in nodes:
                        slaves[i + r, j + a] = [((i + k * d, j + a), v) for k, v in enumerate(weights)]
                    if (i + a, j + r) in nodes:
                        slaves[i + a, j + r] = [((i + a, j + k * d), v) for k, v in enumerate(weights)]
        free = sorted(nodes - slaves.keys())
        locks = [5 * k for k, (i, j) in enumerate(free) if i == 0]
        # The supplementary end study needs only the three rigid in-plane modes.
        if "_endZone" in s:
            locks = [locks[0], locks[-1]]
        self.K = Sparse(5 * len(free), [1, *locks])
        if s.get("contact", {}).get("submodel") and (self.count > LIMIT or min(c[2] for c in cells) <= 4):
            self.K.elements = []
        self.xy = np.array([plan(s, coord(xs, i, order), coord(ys, j, order)) for i, j in free])
        self.weights = {p: {k: 1.0} for k, p in enumerate(free)}

        def expand(p):
            if p not in self.weights:
                w = {}
                for parent, t in slaves[p]:
                    for i, v in expand(parent).items():
                        w[i] = w.get(i, 0.0) + v * t
                self.weights[p] = w
            return self.weights[p]

        for i, j, d in cells:
            coeff = [expand(v) for v in points((i, j, d), order)]
            ids = sorted(set().union(*coeff))
            T = np.array([[row.get(k, 0) for k in ids] for row in coeff])
            self.boxes.append(([coord(xs, i), coord(xs, i + d)], [coord(ys, j), coord(ys, j + d)], ids, T))
        self.segments = []
        for g, center in enumerate(self.ys[1:-1], 1):
            at = UNIT * ys.index(center) * order
            row = [(coord(xs, i, order), k) for k, (i, j) in enumerate(free) if j == at]
            for (x, i), (z, j) in zip(row, row[1:]):
                self.segments.append((g, x, z, i, j))

    def assemble(self, E, h, width, depth, loc):
        panels = []
        beams = [[] for _ in loc[:-1]]
        self.face_width = width if self.spec.get("review", {}).get("transfer") else None
        self.unions = []
        self.moments = {}
        self.degree = {}
        if "cut" in self.spec["contact"]:
            self.sections = section.Sections(self.spec, loc, self.ys, width, self.boxes)
        for g, x, z, i, j in self.segments:
            for node, station in ((i, x), (j, z)):
                if node not in self.trace:
                    self.trace[node] = (
                        section.trace(self.boxes, station, self.ys[g], width, loc[-1])
                        if self.sections
                        else {node: 1.0}
                    )
                    for master in self.trace[node]:
                        self.moments[master] = {}
                self.degree[node] = self.degree.get(node, 0) + 1

        def assemble(idx, k):
            self.K.add(idx, k)
            # Only w carries applied loads or springs. The two rotational
            # balances on each common node are therefore homogeneous.
            for z in range(0, len(idx), 5):
                node = idx[z] // 5
                if node in self.moments:
                    rows = self.moments[node]
                    for j, c in enumerate(idx):
                        rows[c] = rows.get(c, 0) + k[z + 3 : z + 5, j]

        for number, (_, _, ids, T) in enumerate(self.boxes):
            xy = T @ self.xy[ids]
            k, r = q9.panel(xy, E, h, self.sections.regions[number]) if self.order == 2 else panel(xy, E, h)
            A = np.kron(T, np.eye(5))
            idx = [i * 5 + d for i in ids for d in range(5)]
            assemble(idx, A.T @ k @ A)
            panels.append((idx, r @ A))
        for g, x, z, i, j in self.segments:
            nodes, P = section.projection(self.trace[i], self.trace[j])
            idx = [v * 5 + d for v in nodes for d in range(5)]
            xy = P @ self.xy[nodes]
            k, r = web(xy, E, width, depth - h, depth / 2)
            if self.sections:
                A = np.kron(P, np.eye(5))
                k, r = A.T @ k @ A, r @ A
            assemble(idx, k)
            b = bisect_right(loc, x) - 1
            beams[b].append((idx, r))
            self.unions.append((b, g, idx, r, xy, i, j, x, z))
        return panels, beams

    def line(self, F, y, col, load):
        for (x, z), (l, h), ids, T in self.boxes:
            if l <= y < h:
                t = (y - l) / (h - l)
                if self.order == 2:
                    f = np.outer(q9.average(0, 1), q9.basis(t)).ravel() @ T * (load * (z - x))
                else:
                    f = np.array([1 - t, 1 - t, t, t]) @ T * (load * (z - x) / 2)
                for i, v in zip(ids, f):
                    F[5 * i + 2, col] += v

    def wheel(self, at, y, c, k, footprint):
        out = {}
        width = c["wheelW"] / 2
        reach = c["wheelL"] / 2 + abs(k) * width
        center = at - k * y
        for xs, ys, ids, T in self.boxes:
            if xs[1] <= center - reach or xs[0] >= center + reach or ys[1] <= y - width or ys[0] >= y + width:
                continue
            if self.order == 2:
                values = q9.tire(xs, ys, at, y, c, k)
                if values is not None:
                    for i, v in zip(ids, values @ T):
                        key = 5 * i + 2
                        out[key] = out.get(key, 0.0) + v
                continue
            for j, v in footprint(xs, ys, at, y, c, k).items():
                for i, t in zip(ids, T[(0, 3, 1, 2)[j // 5]]):
                    if t:
                        out[5 * i + 2] = out.get(5 * i + 2, 0) + t * v
        return out

    def springs(self, x, y, L, W, gauss):
        if self.face_width:
            yield from section.face_springs(self.boxes, x, y, L, W, self.face_width)
            return
        for xs, ys, ids, T in self.boxes:
            if xs[1] <= x - L / 2 or xs[0] >= x + L / 2 or ys[1] <= y - W / 2 or ys[0] >= y + W / 2:
                continue
            if self.order == 2:
                for a, dx in q9.gauss(max(xs[0], x - L / 2), min(xs[1], x + L / 2)):
                    for b, dy in q9.gauss(max(ys[0], y - W / 2), min(ys[1], y + W / 2)):
                        N = q9.shape((a - xs[0]) / (xs[1] - xs[0]), (b - ys[0]) / (ys[1] - ys[0])) @ T
                        yield [5 * i + 2 for i in ids], N, dx * dy
                continue
            for _, _, t, dx in gauss(xs, x - L / 2, x + L / 2):
                for _, _, u, dy in gauss(ys, y - W / 2, y + W / 2):
                    N = np.array([(1 - t) * (1 - u), t * (1 - u), t * u, (1 - t) * u]) @ T
                    yield [5 * i + 2 for i in ids], N, dx * dy

    def recover(self, U, extrema, b, h):
        """Reconstruct a statically admissible section at the web–slab interface.
        Impose M0-M1=VL with least change to the end couples, preserve N.
        Combine axial and bending at the upper web fibre BEFORE enveloping.
        """
        err = 0.0
        joints = {}
        # Accumulate the projection as each nodal residual is recovered.
        # Avoid storing a second full history at every face node.
        projected = {}
        targets = {i: [] for i in self.moments}
        for node, weights in self.trace.items():
            values = projected[node] = np.zeros((2,U.shape[1]))
            for i,w in weights.items():
                targets[i].append((values,w))
        for i, row in self.moments.items():
            gap = np.array(list(row.values())).T @ U[list(row)]
            err = max(err, float(abs(gap).max()))
            for values,w in targets[i]:
                values += w*gap
        for span, g, idx, r, xy, i, j, x, z in self.unions:
            L = float(np.linalg.norm(xy[1] - xy[0]))
            left, right, V, T, N = r @ U[idx]
            err = max(err, float(abs(left - right - V * L).max()))
            direction = (xy[1] - xy[0]) / L
            left = left - direction @ projected[i] / self.degree[i]
            right = right + direction @ projected[j] / self.degree[j]
            mid = (left + right) / 2
            if self.sections:
                self.sections.beam(span, g, x, z, mid + V * L / 2, mid - V * L / 2, V, T, N)
                if self.order == 2:
                    gp = self.sections.gauss[span]
                    p, n, d, *_ = extrema(T)
                    gp[3] = max(gp[3], float(p), float(n))
                    gp[5] = max(gp[5], float(d))
            peak, ran = joints.get((span, g), (0.0, 0.0))
            for M in (mid + V * L / 2, mid - V * L / 2):
                # Same sign as the eccentric axial row. At the top z=-h/2, curvature=-M/EI.
                pos, neg, swing, *_ = extrema((N + 6 * M / h) / (1000 * b * h))
                peak = max(peak, float(pos), float(neg))
                ran = max(ran, float(swing))
            joints[span, g] = peak, ran
        data = dict(masters=len(self.xy), equilibrium=err, joints=[list(joints[k]) for k in sorted(joints)])
        if self.sections:
            data["cuts"] = self.sections.finish(extrema, h)
        return data


def merge(items):
    return dict(
        masters=sum(x["masters"] for x in items),
        equilibrium=max(x["equilibrium"] for x in items),
        joints=[v for x in items for v in x["joints"]],
        **(
            dict(
                cuts=dict(
                    items[0]["cuts"],
                    rows=[v for x in items for v in x["cuts"]["rows"]],
                    **(
                        dict(gauss=[v for x in items for v in x["cuts"]["gauss"]])
                        if "gauss" in items[0]["cuts"]
                        else {}
                    ),
                )
            )
            if "cuts" in items[0]
            else {}
        ),
    )
