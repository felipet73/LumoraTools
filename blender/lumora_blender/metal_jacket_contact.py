"""Reduced-order axial contact of a steel sleeve with concrete at annular ribs.

N, mm, MPa. Plane sections per rib, elastic sleeve between stations. Independent
opposing bearing faces with permanent indentation and unloading damage. This is
a local, force-controlled screening model, not a concrete fracture FE analysis.
"""

from math import pi, sqrt
import numpy as np
from .metal_cyclic import label, number

MESH = {"STANDARD": 24, "REFINED": 36, "DENSE": 48}
DEFAULTS = {"LIGHT": "STANDARD", "BALANCED": "REFINED", "RESERVE": "DENSE"}
ZERO = "Descarga"
MAX_CYCLES = 250
# Numerical guardrails. None of these are design limits.
BOUNDS = {
    "stiffnessMPaMM": (0.01, 1e5),
    "crackMPa": (0.01, 500),
    "hardening": (0.001, 1),
    "gapMM": (0, 10),
    "damagePerMM": (0, 100),
    "unloadingRate": (0, 10),
    "retained": (0.01, 1),
    "setLimitMM": (1e-6, 100),
    "lossLimit": (1e-6, 1),
}


def validate(config):
    records = config.get("contact", {})
    if not isinstance(records, dict) or not records.keys() <= config["tests"].keys():
        raise ValueError("Falta la ficha de ensayo para calibrar el contacto.")
    for name, row in records.items():
        if not isinstance(row, dict) or row.keys() != BOUNDS.keys() | {
            "calibration",
            "report",
            "history",
            "demandSource",
        }:
            raise ValueError("Ficha de contacto incompleta.")
        label(row["calibration"])
        test = config["tests"][name]
        if row["report"] != test["report"] or row["demandSource"] != test["demandSource"]:
            raise ValueError("Calibración e historial ajenos al ensayo de camisa.")
        for key, limits in BOUNDS.items():
            number(row[key], *limits)
        blocks = row["history"]
        if not isinstance(blocks, list) or not 1 <= len(blocks) <= 40:
            raise ValueError("Indica los bloques del historial de contacto en orden.")
        for b in blocks:
            if (
                not isinstance(b, dict)
                or b.keys() != {"low", "high", "cycles"}
                or label(b["low"]) == label(b["high"])
                or type(b["cycles"]) is not int
                or not 1 <= b["cycles"] <= 10**8
            ):
                raise ValueError("Bloque de contacto inválido.")
        if sum(b["cycles"] for b in blocks) != test["requiredCycles"]:
            raise ValueError("El historial debe cubrir exactamente los ciclos exigidos.")


def sensitivity(fc):
    # Explicit illustrative assumptions only. Never use them to qualify a detail.
    return dict(
        stiffnessMPaMM=4700 * sqrt(fc) / 360,
        crackMPa=0.20 * fc,
        hardening=0.25,
        gapMM=0,
        damagePerMM=1.5,
        unloadingRate=0.04,
        retained=0.35,
    )


def law(u, old, p):
    """Trial-state update. z is indentation beyond the gap. Set and wear
    accumulate per face only. A rejected Newton trial never updates history.
    """
    k = p["stiffnessMPaMM"]
    y = p["crackMPa"] / k
    z = np.stack((u, -u), axis=-1) - p["gapMM"]
    prior, elastic, wear = old
    plastic = np.maximum(prior, (1 - p["hardening"]) * (z - y))
    e = np.maximum(0, z - plastic)
    # Only elastic unloading after cracking contributes cycle damage.
    unload = np.maximum(0, elastic - e)
    rate = np.minimum(1, prior / y) / y
    wear = wear + unload * rate
    a = p["damagePerMM"]
    b = p["unloadingRate"]
    loss = (1 - p["retained"]) * (-np.expm1(-a * plastic - b * wear))
    pressure = k * e * (1 - loss)
    flow = np.where(plastic > prior, 1 - p["hardening"], 0.0)
    decay = (1 - p["retained"] - loss) * (a * flow - b * rate * (unload > 0))
    tangent = np.where(e > 0, k * ((1 - loss) * (1 - flow) - e * decay), 0.0)
    return (pressure[..., 0] - pressure[..., 1], tangent.sum(axis=-1), (plastic, e, wear), loss)


def flexibility(width, thickness):
    """Mean cantilever deflection per unit pressure (mm/MPa). Unit-width
    strip under uniform transverse pressure, integral of M²/EI over span.
    This idealisation omits annular plate action and root weld flexibility.
    """
    return 0.6 * width**4 / (200000 * np.asarray(thickness, float) ** 3)


def interface(total, old, p, compliance):
    """Series compatibility: steel slip = concrete slip + c * pressure.
    Recompute trials from the SAME committed concrete state, including when
    the sign changes. Condense the strip out of the consistent tangent.
    """
    if compliance is None:
        return (total, *law(total, old, p))
    k = p["stiffnessMPaMM"]
    slip = total / (1 + compliance * k)
    for _ in range(16):
        pressure, tangent, state, loss = law(slip, old, p)
        residual = slip + compliance * pressure - total
        factor = 1 + compliance * tangent
        if not np.isfinite(factor).all() or np.any(factor <= 0):
            raise ValueError("Rama inestable en serie con el nervio.")
        # A trial crossing free play can be very large before line search.
        # Include floating point resolution locally, never relax equilibrium.
        if np.all(np.abs(residual) <= 1e-12 + 16 * np.finfo(float).eps * np.abs(total)):
            return slip, pressure, tangent / factor, state, loss
        slip = slip - residual / factor
    raise ValueError("No convergió la compatibilidad entre nervio y hormigón.")


class Sleeve:
    def __init__(self, radius, ribs, sectors, detail):
        self.n = ribs
        self.sectors = sectors
        self.radius = radius
        # Two radial Gauss points. Exact integration of the uncracked annular
        # area and both second moments, including the radial Jacobian.
        width = detail["ribMM"]
        radii = radius - width / 2 + np.array([-1.0, 1.0]) * width / (2 * sqrt(3))
        angles = np.arange(sectors) * 2 * pi / sectors
        r, theta = np.meshgrid(radii, angles)
        self.area = (pi * width * r / sectors).ravel()
        self.B = np.column_stack(
            (np.ones(r.size), (r * np.cos(theta)).ravel() / radius, (r * np.sin(theta)).ravel() / radius)
        )
        outer = radius + detail["wallMM"]
        A = pi * (outer**2 - radius**2)
        I = pi * (outer**4 - radius**4) / 4
        B = np.diff(np.eye(ribs), axis=0)
        self.compliance = None
        if schedule := detail.get("schedule"):
            self.compliance = flexibility(width, schedule["thicknessMM"])[:, None]
            pitches = np.diff(schedule["depthMM"])
            if len(pitches) != ribs - 1 or len(self.compliance) != ribs or not np.all(pitches > 0):
                raise ValueError("Revisa la secuencia de nervios.")
            chain = B.T @ (B / pitches[:, None])
        else:
            chain = B.T @ B / detail["pitchMM"]
        self.K = 200000 * np.kron(chain, np.diag([A, I / radius**2, I / radius**2]))
        self.block = np.arange(ribs) * 3
        self.local = (self.B[:, :, None] * self.B[:, None, :] * self.area[:, None, None]).reshape(-1, 9)

    def target(self, forces, xy):
        # Generalised load [N, sum(F x)/R, sum(F y)/R] at the crown.
        return np.column_stack((forces.sum(1), forces @ xy / self.radius))

    def solve(self, target, p, previous=None):
        """Solve all virgin cases in a batch, or one committed reversal.
        The Jacobian regularisation is used for the step only. Acceptance
        always uses the unregularised residual of the physical contact.
        """
        n = len(target)
        loads = np.zeros((n, 3 * self.n))
        loads[:, :3] = target
        u, old = previous if previous is not None else (np.zeros_like(loads), (0.0, 0.0, 0.0))
        k = p["stiffnessMPaMM"]
        scale = np.maximum(1e3, np.max(abs(target), axis=1))

        def evaluate(q):
            slips = q.reshape(n, self.n, 3) @ self.B.T
            slips, stress, tangent, state, loss = interface(slips, old, p, self.compliance)
            resultant = (stress * self.area) @ self.B
            residual = q @ self.K.T + resultant.reshape(n, -1) - loads
            error = np.max(abs(residual), axis=1)
            return error, residual, slips, stress, tangent, state, loss

        if previous is None and p["gapMM"] > 0:
            # Rigid translation to the edge of the free play. No reaction
            # or past damage is assigned in the gap, even at very low load.
            u[:, ::3] = p["gapMM"] * np.sign(target[:, :1])
        result = evaluate(u)
        for _ in range(60):
            error, residual, slips, stress, tangent, state, loss = result
            done = error <= scale * 1e-8
            if done.all():
                if not np.isfinite(slips).all() or np.min(tangent) < -1e-8:
                    raise ValueError("Rama inestable del contacto. Revisar la calibración y el incremento.")
                return (u, state), slips, stress, loss, float(error.max())
            cold = previous is None and _ == 0 and p["gapMM"] == 0
            initial = k if self.compliance is None else k / (1 + k * self.compliance)
            slope = np.broadcast_to(initial, tangent.shape) if cold else np.maximum(tangent, 0)
            # Open sectors have no reaction. Use a small search stiffness
            # to cross a free gap or a plastically indented unloaded surface.
            slope = np.where(slope > 0, slope, (1e-7 if p["gapMM"] > 0 else 0.003) * k)
            blocks = (slope @ self.local).reshape(n, self.n, 3, 3)
            K = np.broadcast_to(self.K, (n, *self.K.shape)).copy()
            idx = self.block[:, None] + np.arange(3)
            K[:, idx[:, :, None], idx[:, None, :]] += blocks
            du = np.linalg.solve(K, -residual[..., None])[..., 0]
            du[done] = 0
            # Crossing the gap can temporarily increase a single component
            # of the residual. In that case use directional work to damp
            # the Newton step instead of rejecting a valid descent.
            for _ in range(48):
                trial = evaluate(u + du)
                back = (trial[0] > error * (1 + 1e-10)) & ~done
                if back.any() and p["gapMM"] > 0:
                    work0 = np.sum(residual * du, axis=1)
                    work1 = np.sum(trial[1] * du, axis=1)
                    back &= work1 > -0.25 * work0
                if not back.any():
                    break
                du[back] *= 0.5
            else:
                raise ValueError("Sin descenso del residuo de contacto.")
            u = u + du
            result = trial
        raise ValueError("El contacto no alcanzó el equilibrio. Revisar rigidez, holgura e historial.")


def analyse(model, loads, cases, p, history, limit):
    """Independent virgin loads, then a fresh chronological material history."""
    if (
        len(set(cases)) != len(cases)
        or ZERO in cases
        or not len(cases)
        or len(cases) != len(loads)
        or not np.isfinite(loads).all()
    ):
        raise ValueError("Estados de contacto ambiguos o inválidos.")
    by_name = dict(zip(cases, loads, strict=True))
    by_name[ZERO] = np.zeros(3)
    n = model.n
    shape = (n, model.sectors * 2)
    pos, neg, peak_slip, depth, damage = (np.zeros(shape) for _ in range(5))
    out = dict(states=0, cycles=0, residualN=0.0, criticalCase=ZERO)

    def record(solution, names):
        (_, state), slips, pressure, loss, error = solution
        if np.max(abs(pressure)) > max(pos.max(), neg.max()):
            out["criticalCase"] = names[int(np.argmax(abs(pressure).max(axis=(1, 2))))]
        out["residualN"] = max(out["residualN"], error)
        for a, b in (
            (pos, pressure),
            (neg, -pressure),
            (peak_slip, abs(slips)),
            (depth, state[0].max(axis=-1)),
            (damage, loss.max(axis=-1)),
        ):
            np.maximum(a, b.max(axis=0), out=a)

    for start in range(0, len(loads), 32):
        part = loads[start : start + 32]
        record(model.solve(part, p), cases[start : start + 32])
        out["states"] += len(part)
    # Use four increments on each half-cycle, including initial loading
    # and release. Committing only converged states preserves path dependence.
    last = np.zeros(3)
    committed = None
    trace = []
    for block in history:
        for cycle in range(block["cycles"]):
            for key in (block["low"], block["high"], block["low"]):
                goal = by_name[key]
                if np.array_equal(goal, last):
                    continue
                for i in range(1, 5):
                    now = last + (goal - last) * (i / 4)
                    solution = model.solve(now[None, :], p, committed)
                    committed = solution[0]
                    record(solution, [key])
                    _, slip, pressure, loss, _ = solution
                    trace.append(
                        [
                            *map(float, now),
                            *map(float, committed[0][0, :3]),
                            float(abs(slip).max()),
                            float(pressure.max()),
                            float(pressure.min()),
                            float(loss.max()),
                        ]
                    )
                last = goal
            out["cycles"] += 1
    rings = []
    for i in range(n):
        cracked = depth[i].reshape(-1, 2).max(1) > 1e-9
        envelope = np.maximum(pos[i], neg[i]).reshape(-1, 2).max(1)
        rings.append(
            dict(
                index=i + 1,
                peakMPa=float(envelope.max()),
                slipMM=float(peak_slip[i].max()),
                setMM=float(depth[i].max()),
                loss=float(damage[i].max()),
                cracked=int(cracked.sum()),
                sectors=envelope.tolist(),
                damaged=cracked.tolist(),
            )
        )
    out.update(
        peakMPa=float(pos.max()),
        reverseMPa=float(neg.max()),
        rangeMPa=float((pos + neg).max()),
        contactDC=float(max(pos.max(), neg.max()) / limit),
        slipMM=float(peak_slip.max()),
        setMM=float(depth.max()),
        loss=float(damage.max()),
        cracked=sum(v["cracked"] > 0 for v in rings),
        rings=rings,
    )
    return out, trace


def screen(row, site, forces, points, cases, mesh, config, limit):
    base = row["cyclic"]
    detail = base["detail"]
    data = config.get("contact", {}).get(row["name"])
    test = config["tests"].get(row["name"])
    compatible = bool(data and base["status"] not in {"MISMATCH", "NO_TEST"})
    sectors = MESH[mesh]
    report = dict(approved=False, sectors=sectors, sensitivity=not compatible, rings=[])
    model = Sleeve(detail["pileDMM"] / 2, detail["ribs"], sectors, detail)
    loads = model.target(forces, points)
    if compatible:
        history = data["history"]
        report["reference"] = data["calibration"]
        if sum(b["cycles"] for b in history) > MAX_CYCLES:
            return dict(
                report,
                status="INCOMPLETE",
                reason="El historial supera 250 ciclos. No se truncó ni extrapoló.",
            )
        if any(k not in {*cases, ZERO} for b in history for k in (b["low"], b["high"])):
            return dict(
                report, status="INCOMPLETE", reason="El historial contiene estados de otra envolvente."
            )
        p = data
    else:
        p = sensitivity(detail["fcMPa"])
        history = [dict(low=base["fromCase"], high=base["toCase"], cycles=3)]
    try:
        result, trace = analyse(model, loads, cases, p, history, limit)
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
        return dict(report, status="UNSTABLE", reason=str(exc))
    site["contact"] = dict(parameters={k: p[k] for k in BOUNDS if k in p}, history=history, trace=trace)
    report.update(result, limitMPa=limit)
    if not compatible:
        report.update(
            status="MISMATCH" if base["status"] == "MISMATCH" else "SENSITIVITY",
            reason="Tres ciclos ilustrativos entre extremos de la envolvente. Falta calibración compatible.",
        )
    else:
        ratios = dict(
            **base["ratios"],
            contact=result["contactDC"],
            modelSlip=result["slipMM"] / test["slipLimitMM"],
            indentation=result["setMM"] / p["setLimitMM"],
            loss=result["loss"] / p["lossLimit"],
            direct=result["peakMPa"] / test["positiveMPa"],
            reverse=result["reverseMPa"] / test["reverseMPa"],
            span=result["rangeMPa"] / test["rangeMPa"],
            remaining=max(result["peakMPa"], result["reverseMPa"]) / test["residualMPa"],
        )
        dc = max(ratios.values())
        report.update(dc=dc, ratios=ratios, status="COVERED" if dc <= 1 else "EXCEEDED")
        if len(history) > 1:
            report.update(
                status="INCOMPLETE",
                reason="La secuencia variable requiere un ensayo equivalente por bloques.",
            )
    return report
