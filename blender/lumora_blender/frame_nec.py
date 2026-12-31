"""NEC-SE-DS 2015 §§3.5.1, 6.2.2, 6.3.6–9. Horizontal storey effects, kN and m.

T maps structural translations to translations at the relocated masses. Virtual
work gives T.T for loads. The shifted flexibility is T C T.T, so the original
supports, elastic diaphragm deformation and the sparse factors are retained.
"""

from math import isfinite
import numpy as np

from . import frame_spectrum as sp, frame_stability

# NEC-SE-DS table 7. The available frame systems are reinforced concrete and steel.
DRIFT_LIMIT = 0.02
METHODS = ("CQC", "SRSS")
SIGNS = ("X+", "X-", "Y+", "Y-")


def stability(weight, drift, shear):
    """Drift is the reduced elastic relative displacement divided by storey height."""
    if shear <= 1e-10 or not all(isfinite(v) and v >= 0 for v in (weight, drift, shear)):
        return None, None
    q = float(weight * drift / shear)
    return q, frame_stability.magnifiers(q, 0.0)


def torsion(ends, displacements):
    """Test irregularity on edge drifts, but calculate Ax from floor displacements."""
    mean = sum(ends) / 2
    ratio = max(ends) / mean if mean > 1e-12 else 1.0
    mean_u = sum(displacements) / 2
    ax = (
        max(1.0, min(3.0, (max(displacements) / (1.2 * mean_u)) ** 2))
        if ratio > 1.2 and mean_u > 1e-12
        else 1.0
    )
    return float(ratio), float(ax)


class Layout:
    def __init__(self, model):
        result = model["result"]
        self.floors = result["floors"]
        self.modal = result["modal"]
        self.spec = self.modal["spec"]
        nodes = model["nodes"]
        self.base = min(n["xyz"][2] for n in nodes)
        self.heights = np.diff([self.base] + [f["z"] for f in self.floors])
        self.gravity = frame_stability.gravity_above(model, self.floors)[:, :3].sum(axis=1)
        self.mass = np.array(self.spec["masses"])
        ids = np.array(self.spec["dofs"])[::2, 0]
        self.xy = np.array([nodes[j]["xyz"][:2] for j in ids])
        lookup = {j: i for i, f in enumerate(self.floors) for j in f["ids"]}
        self.level = np.array([lookup[j] for j in ids])
        self.dof_level = np.repeat(self.level, 2)
        self.groups = []
        self.projected = False
        self.overhang = False
        self.edge_arms = np.zeros(len(self.mass))
        outlines = {}
        for part in model.get("input", {}).get("parts", []):
            slab = model.get("slabs", {}).get(part["name"])
            if slab:
                outlines.setdefault(slab["level"], []).extend((part["lo"][:2], part["hi"][:2]))
        previous = {}
        for i, f in enumerate(self.floors):
            ids = np.flatnonzero(self.level == i)
            xy = self.xy[ids]
            weights = self.mass[2 * ids]
            weights = weights / weights.sum()
            center = weights @ xy
            arms = (xy - center)[:, ::-1] * [-1, 1]
            j = weights @ (arms**2).sum(axis=1)
            bounds = np.array([nodes[k]["xyz"][:2] for k in f["ids"]])
            if f["z"] in outlines:
                bounds = np.vstack((bounds, outlines[f["z"]]))
            span = np.ptp(bounds, axis=0)
            if j <= 1e-12 or min(np.ptp(xy, axis=0)) <= 1e-6:
                raise ValueError(f"Piso {i+1} sin extensión XY suficiente para trasladar las masas.")
            edges = []
            for d in (1, 0):
                pair = []
                for end in (min, max):
                    edge = ids[abs(end(xy[:, d]) - xy[:, d]) < 1e-6]
                    offset = end(bounds[:, d]) - end(xy[:, d])
                    if abs(offset) > 1e-6:
                        self.overhang = True
                        self.edge_arms[2 * edge + 1 - d] = offset * (1 if d == 0 else -1)
                    pair.append(edge)
                edges.append(pair)
            below = np.array([previous.get(tuple(point.round(6)), -1) for point in xy])
            if i and min(below) < 0:
                self.projected = True
            previous = {tuple(point.round(6)): k for point, k in zip(xy, ids)}
            self.groups.append(
                dict(
                    ids=ids,
                    weights=weights,
                    center=center,
                    edges=edges,
                    below=below,
                    width=span[::-1],
                    rotation=(weights[:, None] * arms / j).ravel(),
                )
            )
        self.centers = np.array([g["center"] for g in self.groups])

    def transform(self, values, axis, e, *, transpose=False, inverse=False):
        # Best-fit in-plane rotation is exact on a rigid floor. The orthogonal
        # elastic residual stays at its own node, even for flexible diaphragms.
        out = values.copy()
        for k, g in enumerate(self.groups):
            idx = 2 * g["ids"] + axis
            dofs = np.column_stack((2 * g["ids"], 2 * g["ids"] + 1)).ravel()
            b = g["rotation"]
            arm = (-1 if axis == 0 else 1) * e[k] * (-1 if inverse else 1)
            if transpose:
                out[dofs] += arm * b[:, None] * values[idx].sum(axis=0)
            else:
                out[idx] += arm * (b @ values[dofs])
        return out

    def modes(self, flex, axis, e):
        from .frame_solver import modes

        def operator(load):
            return self.transform(flex(self.transform(load, axis, e, transpose=True)), axis, e)

        target = self.modal["target"]
        n = len(self.mass)
        if n > 48:
            out = sp.projected_modes(self.spec, operator, target)
        else:
            out = modes(self.spec, operator(np.eye(n)).T.tolist(), target)
        return dict(spec=self.spec, **out)

    def kinematics(self, u):
        """Signed relative translation at the same plan point, before modal combination."""
        cm = np.empty((len(self.groups), 2, u.shape[1]))
        relative = u.copy()
        ends = u.copy()
        points = u.reshape(-1, 2, u.shape[1])
        rotation = np.zeros(u.shape[1])
        for i, g in enumerate(self.groups):
            ids = g["ids"]
            cm[i] = np.einsum("i,ijk->jk", g["weights"], points[ids])
            if i:
                below = g["below"]
                for d in (0, 1):
                    same = below >= 0
                    relative[2 * ids[same] + d] -= u[2 * below[same] + d]
                    if not same.all():
                        prior = self.groups[i - 1]
                        arms = (self.xy[ids[~same]] - prior["center"])[:, 1 - d] * (-1 if d == 0 else 1)
                        relative[2 * ids[~same] + d] -= cm[i - 1, d] + arms[:, None] * rotation
            prior_rotation = rotation
            rotation = g["rotation"] @ points[ids].reshape(-1, u.shape[1])
            if self.overhang:
                dofs = np.column_stack((2 * ids, 2 * ids + 1)).ravel()
                ends[dofs] += self.edge_arms[dofs, None] * rotation
                relative[dofs] += self.edge_arms[dofs, None] * (rotation - prior_rotation)
        return (
            ends,
            np.diff(cm, axis=0, prepend=0.0) / self.heights[:, None, None],
            relative / self.heights[self.dof_level, None],
        )

    def cuts(self, forces):
        # Inertial loads in physical coordinates. Transfer each cut to the
        # original centre of that storey, including all forces above it.
        origin = self.centers[0]
        nodal = forces.reshape(-1, 2, forces.shape[1])
        f = np.zeros((len(self.groups), 2, forces.shape[1]))
        np.add.at(f, self.level, nodal)
        arms = (self.xy - origin)[:, ::-1] * [-1, 1]
        t = np.zeros_like(f[:, 0])
        np.add.at(t, self.level, np.einsum("ij,ijk->ik", arms, nodal))
        shear = f[::-1].cumsum(axis=0)[::-1]
        torque = t[::-1].cumsum(axis=0)[::-1] - np.einsum(
            "ij,ijk->ik", (self.centers - origin)[:, ::-1] * [-1, 1], shear
        )
        moment = (shear * self.heights[:, None, None])[::-1].cumsum(axis=0)[::-1]
        return shear, moment, torque


def run_case(layout, flex, site, reference, key, ax):
    axis = "XY".index(key[0])
    e = np.array([g["width"][axis] for g in layout.groups]) * ax * (0.05 if key[1] == "+" else -0.05)
    modal = layout.modes(flex, axis, e)
    base = sp.response(modal, layout.floors, layout.base, reference, site)
    periods = np.array(modal["periods"])
    phi = np.asarray(modal["shapes"]).T
    gamma = layout.mass[axis::2] @ phi[axis::2]
    inertia = phi * (gamma * sp.GRAVITY * np.asarray(base["Sa"]))
    forces = layout.transform(layout.mass[:, None] * inertia, axis, e, transpose=True)
    shear, moment, torque = layout.cuts(forces)
    u = layout.transform(inertia * (periods / (2 * np.pi)) ** 2, axis, e, inverse=True)
    ends_u, cm, drift = layout.kinematics(u)
    rows = [
        dict(z=f["z"], e=float(e[i]), Ax=float(ax[i]), P=float(layout.gravity[i]))
        for i, f in enumerate(layout.floors)
    ]
    peaks = {}
    required = []
    for method, rho in (("CQC", sp.correlation(periods)), ("SRSS", np.eye(len(periods)))):
        basic = base["directions"][key[0].lower()][method]
        scale = basic["base"] / basic["elasticBase"]

        if method == "CQC":
            peaks["modal"] = forces, rho, scale

        def peak(values):
            return sp.combine(values, rho) * scale

        v, m, t = peak(shear), peak(moment), peak(torque)
        disp = peak(ends_u)
        edge = peak(drift)
        center = peak(cm)[:, axis]
        factors = []
        for i, g in enumerate(layout.groups):
            left, right = g["edges"][axis]
            a, b = 2 * left + axis, 2 * right + axis
            ends = [float(max(edge[d])) for d in (a, b)]
            if method == "CQC":
                ratio, amplification = torsion(ends, [max(disp[a]), max(disp[b])])
                required.append(amplification)
                rows[i]["ratio"] = ratio
            q, factor = stability(layout.gravity[i], center[i], v[i, axis])
            factors.append(factor if factor is not None else np.nan)
            rows[i][method] = dict(
                q=q, factor=factor, firstShear=float(v[i, axis]), firstDrift=float(center[i])
            )
        factors = np.asarray(factors)
        peaks[method] = dict(
            shear=v * factors[:, None],
            moment=m * factors[:, None],
            torque=t * factors,
            drift=edge * factors[layout.dof_level] * 0.75 * site["r" + key[0].lower()],
        )
    return (
        dict(rows=rows, coverage=modal["coverage"], modes=len(periods), periods=periods.tolist()),
        peaks,
        np.asarray(required),
    )


def value(number):
    return float(number) if np.isfinite(number) else None


def combine(layout, peaks, method, orthogonal):
    """Envelope signs per response component. Combine directions at one node, then envelope edges."""

    def effect(name):
        x = np.maximum(peaks["X+"][method][name], peaks["X-"][method][name])
        y = np.maximum(peaks["Y+"][method][name], peaks["Y-"][method][name])
        return np.hypot(x, y) if orthogonal else np.maximum(x, y)

    shear, moment, torque, drift = map(effect, ("shear", "moment", "torque", "drift"))
    rows = []
    for i, g in enumerate(layout.groups):
        row = dict(z=layout.floors[i]["z"], torque=value(torque[i]))
        for d, key in enumerate("xy"):
            nodes = np.concatenate(g["edges"][d])
            row[key] = dict(
                shear=value(shear[i, d]), moment=value(moment[i, d]), drift=value(max(drift[2 * nodes + d]))
            )
        rows.append(row)
    return rows


def evaluate(model, flex, recovery=None):
    result = model["result"]
    out = dict(warnings=[], cases={}, combined={})
    warnings = out["warnings"]
    try:
        layout = Layout(model)
        if layout.projected and not result["rigid"]:
            warnings.append(
                "Pisos sin correspondencia vertical completa. Se proyectó el movimiento medio y giro del nivel inferior."
            )
        if layout.overhang:
            warnings.append(
                "Borde de planta sin nudo coincidente. Se extrapoló el desplazamiento con el giro del piso."
            )
        site = result["spectralSite"]
        reference = result["seismic"]
        peaks = {}
        factors = np.ones((2, len(layout.groups)))
        irregular = False
        for key in SIGNS:
            axis = "XY".index(key[0])
            case, peaks[key], required = run_case(
                layout, flex, site, reference, key, np.ones(len(layout.groups))
            )
            factors[axis] = np.maximum(required, factors[axis])
            irregular |= any(row["ratio"] > 1.2 for row in case["rows"])
            out["cases"][key] = case
        # Use the same Ax for both signs. Irregularity detected in either direction
        # also raises the minimum base shear for both directions.
        raised = irregular and result["spectrum"]["minimum"] < 0.85
        if irregular:
            warnings.append(
                "Irregularidad torsional en el análisis espectral. Verifica φP y la configuración en planta."
            )
            site = dict(site, irregular=True)
        out["minimum"] = 0.85 if raised else result["spectrum"]["minimum"]
        for key in SIGNS:
            axis = "XY".index(key[0])
            case = out["cases"][key]
            if raised or max(factors[axis]) > 1:
                original = case
                case, peaks[key], _ = run_case(layout, flex, site, reference, key, factors[axis])
                for before, after in zip(original["rows"], case["rows"]):
                    after["ratio"] = before["ratio"]
                out["cases"][key] = case
            for method in METHODS:
                data = peaks[key][method]
                pending = []
                for i, (g, row) in enumerate(zip(layout.groups, case["rows"])):
                    a, b = g["edges"][axis]
                    row[method].update(
                        shear=value(data["shear"][i, axis]),
                        moment=value(data["moment"][i, axis]),
                        torque=value(data["torque"][i]),
                        low=value(max(data["drift"][2 * a + axis])),
                        high=value(max(data["drift"][2 * b + axis])),
                    )
                    if row[method]["factor"] is None:
                        pending.append(str(i + 1))
                if pending:
                    warnings.append(
                        f"{key} {method} · Qi > 0,30 o indefinido. Revisa estabilidad en pisos "
                        + ", ".join(pending)
                    )
        for method in METHODS:
            out["combined"][method] = dict(
                independent=combine(layout, peaks, method, False), srss=combine(layout, peaks, method, True)
            )
        for rule, label in (("independent", "ejes independientes"), ("srss", "raíz X² + Y²")):
            # Keep the two permissible horizontal rules separate. SRSS over
            # the modes is only a diagnostic for these spatial models.
            exceedances = [
                (row[axis]["drift"], i, axis.upper())
                for i, row in enumerate(out["combined"]["CQC"][rule], 1)
                for axis in "xy"
                if row[axis]["drift"] is not None and row[axis]["drift"] > DRIFT_LIMIT
            ]
            if exceedances:
                drift, floor, axis = max(exceedances)
                warnings.append(
                    f"CQC · {label} · deriva máxima {100*drift:.3f} % > 2 % en piso {floor}, eje {axis}. "
                    f"Revisa {len(exceedances)} resultados según NEC-SE-DS, tabla 7."
                )
    except (ValueError, np.linalg.LinAlgError, MemoryError) as exc:
        warnings.append(
            "Análisis espectral con excentricidad pendiente · " + (str(exc) or "Memoria insuficiente")
        )
        out["cases"] = {}
        out["combined"] = {}
    if recovery is not None and out["combined"]:
        from . import frame_design
        try:
            out["design"], result["memberSpectrum"] = frame_design.recover(model, out, peaks, *recovery)
        except (ValueError, np.linalg.LinAlgError, MemoryError) as exc:
            out["design"] = dict(pending=str(exc) or "Memoria insuficiente")
            warnings.append("Dimensionamiento espectral pendiente · " + out["design"]["pending"])
    return out
