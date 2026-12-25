"""Staged screening of a centered pedestal and isolated square pad (N, mm).
Service soil checks and factored concrete checks use independent reactions.
These are fixed-support trials, not a soil/structure interaction analysis.
"""

from itertools import product
from math import ceil, pi, sqrt
import numpy as np

from . import metal_base, metal_stm, metal_anchor_transfer
from .metal_pedestal import shift
from .structural_loads import checked

DEFAULTS = dict(
    **metal_anchor_transfer.DEFAULTS,
    foundation=False,
    allowable=0.0,
    soilUlt=0.0,
    soilMu=0.0,
    slideFS=1.5,
    liveMax=0.0,
    pedestalLimit=2000.0,
    depthLimit=1200.0,
    footSide=2200.0,
    footThickness=500.0,
    footLimit=4400.0,
    footMaxH=1500.0,
)
WEIGHT = 24.0e-6
COVER = 75


def service_patterns(F, eccentric, live_max):
    """SLS, incl. both signs of the transverse eccentricities. No E + W."""
    D, L, *_ = np.eye(9)
    yield "D", D, F @ D, 3.0
    yield "D+L", D + L, F @ (D + L), 3.0
    if live_max:
        g = D + live_max * L
        yield "D+L máxima", g, F @ g, 2.5
    for i, name in enumerate(("Lr", "S", "R"), 2):
        if np.any(F[:, i]):
            g = D + L + np.eye(9)[i]
            yield "D+L+" + name, g, F @ g, 3.0
    for title, gravity in (("D", D), ("D+L", D + L)):
        for i, sign in product(range(5, 9), (-1, 1)):
            if not np.any(F[:, i]):
                continue
            wind = i >= 7
            tag = title + (" W" if wind else " E") + "XY"[(i - 5) % 2] + ("+" if sign > 0 else "-")
            for other in [0] if wind or not np.any(F[:, 11 - i]) else [0, -0.3, 0.3]:
                g = gravity.copy()
                g[i] = sign
                if other:
                    g[11 - i] = other
                directions = [(-1, 1) if g[5 + k] and np.any(eccentric[:, k]) else (0,) for k in range(2)]
                for signs in product(*directions):
                    suffix = (f" {other:+g}E" + "XY"[6 - i]) if other else ""
                    suffix += "".join(f" e{'xy'[k]}{s:+d}" for k, s in enumerate(signs) if s)
                    yield tag + suffix, g, F @ g + eccentric @ (g[5:7] * signs), 3.0 if wind else 1.5


def validate(o):
    metal_anchor_transfer.validate(o)
    if o["anchorMode"] == "FOUR":
        raise ValueError("Para zapatas selecciona grupos automáticos, con llave o con barras")
    for key, title, low, high in (
        ("allowable", "presión admisible", 0, 1e5),
        ("soilUlt", "presión última", 0, 1e6),
        ("soilMu", "fricción", 0, 1.5),
        ("slideFS", "factor de deslizamiento", 1, 5),
        ("liveMax", "sobrecarga máxima / normal", 0, 10),
        ("pedestalLimit", "lado máximo de pedestal", o["pedestal"], 3000),
        ("depthLimit", "altura máxima de pedestal", o["depth"], 3000),
        ("footSide", "lado de zapata", 600, 8000),
        ("footThickness", "espesor de zapata", 300, 3000),
        ("footLimit", "lado máximo de zapata", o["footSide"], 8000),
        ("footMaxH", "espesor máximo de zapata", o["footThickness"], 3000),
    ):
        checked(o[key], title, low, high)
    if 0 < o["liveMax"] < 1:
        raise ValueError("La relación de sobrecarga máxima a normal debe ser al menos uno")


def contact(F, arm, weight, L):
    a = shift(F, arm)
    a[:, 0] += weight
    mean = a[:, 0] / L**2
    delta = 6 * abs(a[:, 1:]).sum(1) / L**3
    return a, mean - delta, mean + delta


def checks(values, labels):
    return {
        k: dict(value=float(row[i]), case=labels[i]) for k, row in values.items() for i in [row.argmax()]
    }


def mesh(U, q, labels, L, h, c, pins, fc):
    """Conservative uniform strip envelope plus an independent D-region fan."""
    block, fy = c["side"], c["fy"]
    over = (L - block) / 2
    options = []
    for db in (16, 20, 25, 28, 32):
        d = h - COVER - 1.5 * db
        if max(c["ld"], pins.get("embed", 0)) > h - COVER - 2 * db - 25:
            continue
        width = block + d
        if width >= L:
            continue
        bo = 4 * width
        J = 2 * width**3 * d / 3
        punch = q * (L**2 - width**2) / (bo * d) + abs(U[:, 1:]).sum(1) * width / (2 * J)
        limit = 0.75 * sqrt(fc) * min(0.33, 0.17 * 3, 0.083 * (2 + 40 * d / bo))
        state = metal_stm.fan(U, L, d, block, fc)
        checks_stm = state["strength"]
        # Conservative lower bound 0.8d on the flexural lever arm, checked below.
        req = np.maximum(q * L * over**2 / 2 / (0.9 * fy * 0.8 * d), state["demand"].max(1) / (0.75 * fy))
        area = pi * db**2 / 4
        clear = L - 2 * COVER - db
        count = max(ceil(max(0.0018 * 420 / fy * L * h, float(req.max())) / area), 1 + ceil(clear / 200))
        pitch = clear / (count - 1)
        steel = count * area
        a = steel * fy / (0.85 * fc * L)
        if a > 0.24 * d or pitch - db < max(25, db):
            continue
        cb = min(pitch / 2, COVER + db / 2)
        ld = ceil(max(300, fy * db / (1.1 * sqrt(fc) * min(cb / db, 2.5))))
        reach = L / 2 - COVER - np.maximum(block / 2, abs(state["xy"]).max((1, 2)))
        stm_checks = checks(
            {
                **checks_stm,
                "Tirantes X": state["demand"][:, 0] / (0.75 * fy * steel),
                "Tirantes Y": state["demand"][:, 1] / (0.75 * fy * steel),
                "Desarrollo inferior": ld / np.maximum(1, reach),
            },
            labels,
        )
        ratios = checks(
            {
                "Flexión de voladizo": q * L * over**2 / 2 / (0.9 * fy * steel * (d - a / 2)),
                "Corte unidireccional": q * max(0, over - d) / (0.75 * 0.17 * sqrt(fc) * d),
                "Punzonamiento": punch / limit,
            },
            labels,
        )
        critical = max(stm_checks, key=lambda k: stm_checks[k]["value"])
        ratios.update(stm_checks)
        peak = max(r["value"] for r in ratios.values())
        kg = 2 * steel * (L - 2 * COVER) * 7.85e-6
        spec = dict(diameter=db, count=count, pitch=pitch, ld=ld, area=steel, kg=kg, lever=d)
        options.append(((max(1, peak), kg, peak), spec, ratios, state, critical))
    if not options:
        return None
    _, spec, ratios, state, critical = min(options, key=lambda v: v[0])
    if ratios["Ápice dentro del pedestal"]["value"] >= 1:
        return None
    case = ratios[critical]["case"]
    stm = metal_stm.detail(state, labels.index(case), spec["lever"], case)
    stm["critical"] = critical
    return spec, ratios, stm


def series(low, high, step):
    return sorted({high, *(low + i * step for i in range(ceil((high - low) / step)))})


def footing(b, pins, o, clear, service, strength):
    """Compare increasing volumes. Never calculate a fan on tensile soil."""
    c = b["cage"]
    B, H = c["side"], c["depth"]
    limit = min(clear, o["footLimit"])
    if not (o["allowable"] and o["soilMu"]):
        return dict(error="Faltan la presión admisible bruta o la fricción del estudio de suelos", tested=0)
    if limit < max(B + 200, o["footSide"]):
        return dict(error="Sin espacio para zapata aislada · revisar cimentación conjunta", tested=0)
    names, S, fs = service
    labels, F, factors = strength
    candidates = sorted(
        (L**2 * h, L, h)
        for L in series(o["footSide"], limit, 200)
        if L >= B + 200
        for h in series(o["footThickness"], o["footMaxH"], 100)
    )
    best = None
    for tested, (volume, L, h) in enumerate(candidates, 1):
        arm = b["thickness"] + b["grout"] + H + h
        weight = WEIGHT * (B**2 * H + volume) + b.get("transfer", {}).get("dead", 0)
        A, p, q = contact(S, arm, weight, L)
        U, lo, hi = contact(F, arm, weight * factors, L)
        # A square under q_min provides at least q_min L³/4 of torsional
        # resistance before friction. Linear interaction with translation.
        item = dict(
            side=L,
            thickness=h,
            volume=volume / 1.0e9,
            weight=weight,
            qMin=float(p.min() * 1000),
            qMax=float(q.max() * 1000),
            qCase=names[q.argmax()],
            uMin=float(lo.min() * 1000),
            uMax=float(hi.max() * 1000),
        )
        if min(p.min(), lo.min()) <= 0:
            loss = min(float(lo.min()), float(p.min()))
            rank = (3, -loss, volume)
            item.update(
                error=(
                    "Sin contacto completo · levantamiento neto"
                    if min(A[:, 0].min(), U[:, 0].min()) <= 0
                    else "Sin contacto completo · resultante excéntrica"
                )
                + " · evaluar zapata combinada, losa o pilotes",
                case=names[p.argmin()] if p.min() <= lo.min() else labels[lo.argmin()],
            )
        else:
            sliding = (
                (np.linalg.norm(S[:, :2], axis=1) / A[:, 0] + 4 * abs(S[:, 5]) / (p * L**3))
                * o["slideFS"]
                / o["soilMu"]
            )
            limits = {"Presión admisible": 1000 * q / o["allowable"], "Deslizamiento y giro": sliding}
            if o["soilUlt"]:
                limits["Capacidad portante FSIM"] = 1000 * q * fs / o["soilUlt"]
            ratios = checks(limits, names)
            design = mesh(U, hi, labels, L, h, c, pins, o["fc"])
            if design is None:
                item.update(
                    error="Revisar desarrollo, perímetro de punzonamiento o ápice fuera del pedestal"
                )
                rank = (2, max(v["value"] for v in ratios.values()), volume)
            else:
                grid, values, stm = design
                ratios.update(values)
                key = max(ratios, key=lambda k: ratios[k]["value"])
                peak = ratios[key]["value"]
                item.update(
                    grid=grid, stm=stm, checks=ratios, critical=key, peak=peak, case=ratios[key]["case"]
                )
                if peak <= 1:
                    return dict(item, tested=tested)
                item["error"] = f"Fuera de rango · {key} ({peak:.1%})"
                rank = (1, peak, volume)
        if not best or rank < best[0]:
            best = rank, item
    return dict(best[1], tested=len(candidates))


def trials(start, limit):
    return sorted({start, limit, min(limit, 50 * ceil((start + limit) / 100))})


def resize(col, actions, o, service, factors, clear, failed=False):
    validate(o)
    names, S, fs = zip(*service)
    sls = names, np.array(S, dtype=float), np.asarray(fs)
    labels, F = zip(*actions)
    F = np.array(F, dtype=float)
    if not np.isfinite(F).all() or not np.isfinite(sls[1]).all():
        raise ValueError("Reacciones no finitas")
    # NEC 7.5 component bounds are synthetic, not load combinations. Bound
    # stabilizing and destabilizing concrete weight at both ends separately.
    n = len(labels) - len(factors)
    if n < 0 or any(not k.startswith("NEC 7.5") for k in labels[len(factors) :]):
        raise ValueError("Faltan factores de peso propio de cimentación")
    strength = labels, F, np.array(factors)
    if n:
        strength = (
            labels[:-n] + tuple(k + " 0.9G" for k in labels[-n:]) + tuple(k + " 1.4G" for k in labels[-n:]),
            np.vstack((F, F[-n:])),
            np.array([*factors, *([0.9] * n), *([1.4] * n)]),
        )
    best = seed = None
    history = []
    for B, H in product(trials(o["pedestal"], o["pedestalLimit"]), trials(o["depth"], o["depthLimit"])):
        if B > clear:
            continue
        b = metal_base.design(col, actions, dict(o, pedestal=B, depth=H), retained=seed)
        row = dict(side=B, depth=H)
        history.append(row)
        if "error" in b:
            row["error"] = b["error"]
            continue
        if not seed:
            seed = b["search"]["alternatives"]
        hp = metal_stm.hairpins(b, F, labels, o["fc"])
        pad = footing(b, hp, o, clear, sls, strength)
        problems = []
        if failed:
            problems.append("PEAC incompleto")
        if b["peak"] > 1:
            problems.append(b["critical"])
        if "error" in hp:
            problems.append(hp["error"])
        elif hp["peak"] > 1:
            problems.append("Tracción de horquillas")
        if "error" in pad:
            problems.append(pad["error"])
        volume = B**2 * H / 1.0e9 + pad.get("volume", 0)
        row.update(
            base=b["peak"],
            tested=pad["tested"],
            volume=volume,
            foot=pad.get("side"),
            h=pad.get("thickness"),
        )
        if problems:
            row["error"] = " · ".join(problems)
        # Prefer full solutions. Among rejected trials preserve the best
        # anchorage utilization; never count a missing check as passing.
        rank = (
            bool(problems),
            len(problems),
            max(1, b["peak"]),
            max(1, hp.get("peak", 1)),
            max(1, pad.get("peak", 1)),
            volume,
            b["kg"],
        )
        if not best or rank < best[0]:
            b["foundation"] = dict(
                hairpins=hp,
                pad=pad,
                volume=volume,
                service=len(names),
                ultimate=len(strength[0]),
                clear=min(clear, o["footLimit"]),
                selected=len(history) - 1,
                history=history,
                error=row.get("error", ""),
            )
            best = rank, b
    if best:
        original = best[1]
        f = original["foundation"]
        if (
            o.get("resizeAnchors")
            and not failed
            and (original["peak"] > 1 or f["hairpins"].get("peak", 2) > 1)
        ):
            candidate = metal_anchor_transfer.search(col, F, labels, o, clear, original)
            if candidate:
                base, hp = candidate
                alt = base["transfer"]
                if alt["peak"] > 1:
                    f["resizeNote"] = (
                        f"Detalle especial fuera de rango · {alt['critical']} {alt['peak']:.1%} · {alt['tested']} ensayos"
                    )
                    return original
                pad = footing(base, hp, o, clear, sls, strength)
                c = base["cage"]
                volume = c["side"] ** 2 * c["depth"] / 1e9 + pad.get("volume", 0)
                note = "Detalle reforzado · validar transferencia"
                if pad.get("error"):
                    note += " · " + pad["error"]
                extra = dict(
                    side=c["side"],
                    depth=c["depth"],
                    base=base["peak"],
                    tested=pad["tested"],
                    volume=volume,
                    foot=pad.get("side"),
                    h=pad.get("thickness"),
                    error=note,
                )
                base["foundation"] = dict(
                    f,
                    hairpins=hp,
                    pad=pad,
                    volume=volume,
                    selected=len(history),
                    history=[*history, extra],
                    error=note,
                )
                return base
            f["resizeNote"] = (
                f"Sin jaula exterior verificable hasta {min(clear, o['pedestalLimit']):g} mm. Revisa espacio, retorno, capacidades y desarrollo."
                if o.get("jointCage")
                else "Sin detalle especial viable · revisar barras, lado, altura, desarrollo y holguras"
            )
        return original
    return dict(
        name=col["name"],
        node=col["i"],
        error=history[0]["error"] if history else "Sin separación para el pedestal",
    )
