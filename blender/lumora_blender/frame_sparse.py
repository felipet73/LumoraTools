"""Block sparse assembly and static condensation using Blender's NumPy.

Cut the element graph spatially, eliminating only DOFs whose contributions
are entirely inside a subtree. Assemble loads at elimination, then recover
the internal displacements top down. A single solve per front covers all
simultaneous load cases. No dense global stiffness or constraint matrix.
"""

import numpy as np

ERROR = "Modelo inestable o mal condicionado. Revisa apoyos, conectividad y dimensiones."


def add(K, dofs, block):
    if isinstance(K, Assembly):
        K.blocks.append((np.asarray(dofs), block))
    else:
        K[np.ix_(dofs, dofs)] += block


class Assembly:
    def __init__(self, count, *, translations_only=False):
        self.width = 3 if translations_only else 6
        self.size = count * self.width
        self.blocks = []
        self.stats = dict(method="Frontal disperso", dofs=self.size, front=0)

    def __len__(self):
        return self.size

    def __matmul__(self, values):
        result = np.zeros_like(values)
        for ids, block in self.blocks:
            result[ids] += block @ values[ids]
        return result

    def solve(self, F, nodes, free, groups, *, brick_sizes=None, block_centers=None, reuse=False):
        # x,y rotate in the diaphragm. A horizontal rigid arm adds two
        # rotations to z. Eliminate the dependent DOFs before factorisation.
        ties = [(i, n["master"]) for i, n in enumerate(nodes) if "master" in n]
        if self.width == 3 and (ties or groups):
            raise ValueError("El sólido solo admite traslaciones independientes")
        omit = set()
        for i, j in ties:
            omit.update(range(6 * i, 6 * i + 6))
        locked = {j for _, j in ties} if groups else set()
        if locked:
            floors = {i for f in groups for i in f["ids"]}
            if any(i not in floors or j not in floors for i, j in ties):
                raise ValueError("El enlace rígido debe pertenecer al mismo piso")
            omit.update(6 * j + 5 for j in locked)
        if omit:
            free = np.array([i for i in free if i not in omit], dtype=int)
        index = np.full(self.size, -1, dtype=int)
        index[free] = np.arange(len(free))
        rotations = np.full(self.size, -1, dtype=int)
        arms = np.zeros(self.size)
        for g, f in enumerate(groups):
            j = len(free) + 3 * g
            for i in f["ids"]:
                dx, dy = np.array(nodes[i]["xyz"][:2]) - f["center"]
                index[6 * i : 6 * i + 2] = [j, j + 1]
                rotations[6 * i : 6 * i + 2] = j + 2
                arms[6 * i : 6 * i + 2] = [-dy, dx]
                if i in locked:
                    index[6 * i + 5] = j + 2
        lateral = np.full(self.size, -1, dtype=int)
        lever = np.zeros(self.size)
        affected = rotations >= 0
        for i, j in ties:
            dx, dy, dz = np.subtract(nodes[i]["xyz"], nodes[j]["xyz"])
            if dz or nodes[i]["support"] or nodes[j]["support"] or "master" in nodes[j]:
                raise ValueError("Enlace rígido fuera del plano o encadenado")
            a, b = 6 * i, 6 * j
            if not groups:
                index[a : a + 2] = index[b : b + 2]
                rotations[a : a + 2] = index[b + 5]
                arms[a : a + 2] = [-dy, dx]
            index[a + 2 : a + 6] = index[b + 2 : b + 6]
            rotations[a + 2] = index[b + 3]
            arms[a + 2] = dy
            lateral[a + 2] = index[b + 4]
            lever[a + 2] = -dx
            affected[a : a + 6] = True
        second = np.flatnonzero(lateral >= 0)
        size = len(free) + 3 * len(groups)
        primary = np.flatnonzero(index >= 0)
        extra = np.flatnonzero(rotations >= 0)

        def reduce_loads(values):
            out = np.zeros((size, values.shape[1]))
            np.add.at(out, index[primary], values[primary])
            np.add.at(out, rotations[extra], arms[extra, None] * values[extra])
            np.add.at(out, lateral[second], lever[second, None] * values[second])
            return out

        if not size:
            return (np.zeros_like(F), np.zeros_like) if reuse else np.zeros_like(F)
        forces = reduce_loads(F)
        diagonal = np.zeros(size)
        count = np.zeros(size, dtype=int)
        xyz = np.array([n["xyz"] for n in nodes])
        blocks = []
        centers = []
        widths = []
        for block_index, (dofs, k) in enumerate(self.blocks):
            ids = index[dofs]
            if (groups or ties) and affected[dofs].any():
                idx = np.unique(np.r_[ids, rotations[dofs], lateral[dofs]])
                idx = idx[idx >= 0]
                p = np.zeros((len(ids), len(idx)))
                for row, i in enumerate(dofs):
                    if index[i] >= 0:
                        p[row, np.searchsorted(idx, index[i])] = 1
                    if rotations[i] >= 0:
                        p[row, np.searchsorted(idx, rotations[i])] += arms[i]
                    if lateral[i] >= 0:
                        p[row, np.searchsorted(idx, lateral[i])] += lever[i]
                ids, k = idx, p.T @ k @ p
            elif (ids < 0).any():
                valid = ids >= 0
                ids, k = ids[valid], k[np.ix_(valid, valid)]
            if len(ids):
                blocks.append((ids, k))
                diagonal[ids] += k.diagonal()
                count[ids] += 1
                # After eliminating a slave the surviving DOFs can be far
                # from the element. Split at the physical centroid instead.
                centers.append(xyz[dofs // self.width].mean(axis=0) if block_centers is None
                               else block_centers[block_index])
                if brick_sizes is not None:
                    widths.append(brick_sizes[block_index])
        if not np.isfinite(diagonal).all() or np.min(diagonal) <= 0:
            raise ValueError(ERROR)
        scale = np.sqrt(diagonal)
        centers = np.array(centers)
        widths = np.asarray(widths)
        recovery = []
        # Only modal solves keep the scaled triangular factors. Static meshes and
        # solid submodels still release each front as soon as it has been reduced.
        factors = []

        def eliminate(order):
            if len(order) > 12:
                points = centers[order]
                axis = np.ptp(points, axis=0).argmax()
                mid = len(order) // 2
                perm = order[np.argsort(points[:, axis], kind="stable")]
                if brick_sizes is not None:
                    # Estimate separator size from the layers adjoining each
                    # candidate plane. Use nominal coordinates even at fillets.
                    best = np.inf
                    for k in range(3) if len(order) > 160 else (axis,):
                        ids = order[np.argsort(points[:, k], kind="stable")]
                        values = centers[ids, k]
                        breaks = np.flatnonzero(np.diff(values) > 1e-9) + 1
                        if not len(breaks):
                            continue
                        pivot = breaks[np.argmin(abs(breaks - len(ids) // 2))]
                        if not len(ids) / 4 <= pivot <= 3 * len(ids) / 4:
                            continue
                        plane = (values[pivot] + values[pivot - 1]) / 2
                        cost = np.count_nonzero(abs(values - plane) <= 0.5 * widths[ids, k] + 1e-8)
                        cost *= 1 + abs(2 * pivot / len(ids) - 1)
                        if cost < best:
                            best, perm, mid = cost, ids, pivot
                parts = (eliminate(perm[:mid]), eliminate(perm[mid:]))
            else:
                parts = [(*blocks[i], 1) for i in order]
            unique = np.unique(np.concatenate([p[0] for p in parts]))
            if len(unique) > 4800:
                raise ValueError("Frente disperso demasiado grande. Revisa la conectividad.")
            self.stats["front"] = max(self.stats["front"], len(unique))
            k = np.zeros((len(unique), len(unique)))
            seen = np.zeros(len(unique), dtype=int)
            for ids, block, occurrences in parts:
                ix = np.searchsorted(unique, ids)
                k[np.ix_(ix, ix)] += block
                seen[ix] += occurrences
            interior = seen == count[unique]
            inside, edge = unique[interior], unique[~interior]
            if not len(inside):
                return unique, k, seen
            a = k[np.ix_(interior, interior)]
            b = k[np.ix_(interior, ~interior)]
            s = scale[inside]
            a /= s[:, None] * s[None, :]
            try:
                lower = np.linalg.cholesky(a)
                if lower.diagonal().min() < 1e-5:
                    raise ValueError(ERROR)
                if reuse:
                    # W = L^-1 D^-1 so that W.T W applies the inverse of this
                    # *local* pivot. The global inverse is never assembled.
                    w = np.linalg.solve(lower, np.diag(1.0 / s))
                    factors.append((inside, edge, w))
                    r = w.T @ (w @ np.column_stack((forces[inside], b)))
                else:
                    r = np.linalg.solve(a, np.column_stack((forces[inside], b)) / s[:, None]) / s[:, None]
            except np.linalg.LinAlgError as exc:
                raise ValueError(ERROR) from exc
            v, t = r[:, : F.shape[1]], r[:, F.shape[1] :]
            recovery.append((inside, edge, v, t))
            # Each child contributes once to its parent. The force vector is
            # shared, so disjoint interiors may accumulate into a common edge.
            forces[edge] -= b.T @ v
            schur = k[np.ix_(~interior, ~interior)] - b.T @ t
            return edge, schur, seen[~interior]

        try:
            eliminate(np.arange(len(blocks)))
        finally:
            # Recursive closure keeps every Schur block alive until cyclic GC.
            # A sweep solves dozens of independent grids in one Blender operator.
            eliminate = None
        solution = np.zeros_like(forces)
        for inside, edge, v, t in reversed(recovery):
            solution[inside] = v - t @ solution[edge]
        def expand(solved):
            out = np.zeros((self.size, solved.shape[1]))
            out[primary] = solved[index[primary]]
            out[extra] += arms[extra, None] * solved[rotations[extra]]
            out[second] += lever[second, None] * solved[lateral[second]]
            return out

        U = expand(solution)
        if not np.isfinite(U).all():
            raise ValueError(ERROR)
        residual = np.max(abs(reduce_loads(self @ U - F)), axis=0)
        norm = np.maximum(1, np.max(abs(reduce_loads(F)), axis=0))
        self.stats["residual"] = float(np.max(residual / norm))
        if not self.stats["residual"] <= 1e-6:
            raise ValueError("Residuo excesivo en el sistema disperso")
        if not reuse:
            return U

        pivots = [(ids, edge, w, entry[3]) for (ids, edge, w), entry in zip(factors, recovery)]

        def apply(loads):
            """Forward elimination and back substitution for a narrow RHS block."""
            rhs = reduce_loads(loads)
            for ids, edge, _, transfer in pivots:
                rhs[edge] -= transfer.T @ rhs[ids]
            for ids, edge, w, transfer in reversed(pivots):
                rhs[ids] = w.T @ (w @ rhs[ids]) - transfer @ rhs[edge]
            return expand(rhs)

        return U, apply
