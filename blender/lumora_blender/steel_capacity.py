"""Capacity checks for regular special RC frames (NEC-SE-HM / ACI 318S-14).

Local section dimensions in mm, forces in kN, moments in kN m. Only the applied
longitudinal layout participates. Cut lengths and lap duplicates never add As.
"""

from collections import defaultdict
from functools import lru_cache
from math import pi, sqrt

import numpy as np

from . import steel_biaxial
from .structural_concrete import ES, FY, beta1

BEAM = "NEC 5.2.1 · ACI 18.6"
COLUMN = "NEC 5.2.2 · ACI 18.7"
JOINT = "ACI 18.8.2–4 y 21.2"
MOMENT = "NEC 4.3.2"


def layers(c, axis):
    """Steel by distance from the low face, including declared slab participation."""
    areas = defaultdict(float)
    for _, d, x, y in c["bars"]:
        areas[(x, y)[axis]] += pi * d * d / 4
    if c["axis"] != 2:
        areas[min(areas)] += c["options"]["as_flange_bottom"]
        areas[max(areas)] += c["options"]["as_flange_top"]
    return tuple(sorted(areas.items()))


@lru_cache(maxsize=8192)
def strength(
    width, depth, steel, fc, axial=0.0, probable=False, reduced=False, expected=False, neutral=False
):
    """Solve P(c) = Pu, using phi Pn when checking factored column resistance.

    Positive axial compression. Compression face at zero. Returns None outside
    the tied section interaction domain. Never extrapolate a failed root.
    """
    fy = 1.25 * FY if probable else FY
    if expected:
        # NEC-SE-HM 3.3.4(d) for column sections with multiple layers.
        fc, fy = 1.3 * fc, 1.1 * FY
    total = sum(a for _, a in steel)
    cap = 0.85 * fc * (width * depth - total) + fy * total
    if (
        total >= width * depth
        or axial * 1000 >= cap * (0.8 * 0.65 if reduced else 1)
        or axial * 1000 <= -fy * total * (0.9 if reduced else 1)
    ):
        return None
    low, high = 0.0, depth * 20.0
    factor = beta1(fc)
    for _ in range(48):
        c = (high + low) / 2
        a = min(depth, factor * c)
        force = 0.85 * fc * a * width
        moment = force * (depth - a) / 2
        for y, area in steel:
            fs = max(-fy, min(fy, ES * 0.003 * (1 - y / c)))
            # Subtract concrete displaced by bars inside the Whitney block.
            f = area * (fs - (0.85 * fc if y <= a else 0))
            force += f
            moment += f * (depth / 2 - y)
        strain = 0.003 * (steel[-1][0] / c - 1)
        phi = max(0.65, min(0.9, 0.65 + 0.25 * (strain - FY / ES) / (0.005 - FY / ES))) if reduced else 1.0
        if force * phi < axial * 1000:
            low = c
        else:
            high = c
    if abs(force * phi / 1000 - axial) > 1e-4 or moment <= 0:
        return None
    return c if neutral else phi * moment / 1e6


def beam_strength(c, fc):
    w, h = c["width"], c["depth"]
    low = layers(c, 1)
    high = tuple((h - y, a) for y, a in reversed(low))
    out = {}
    for name, steel in (("Superior", low), ("Inferior", high)):
        mn = strength(w, h, steel, fc)
        mpr = strength(w, h, steel, fc, probable=True)
        if not mn or not mpr:
            return None
        d, area = steel[-1]
        t = 1.25 * FY * area / 1000
        reduced = strength(w, h, steel, fc, reduced=True)
        if not reduced:
            return None
        out[name] = dict(Mn=mn, Mpr=mpr, phiMn=reduced, M0=t * (d - steel[0][0]) / 1000, T=t, d=d)
    return out


def omega(mu, height):
    peak = max(1.15, 1.15 + 0.13 * (mu / 1.8 - 1))
    return 1 + (peak - 1) * max(0, min(1, 4 * (1 - height)))


def joint_area(col, beams, axis):
    """Effective joint depth, width, number of confined faces and coefficient."""
    confined = set()
    depth = 1000 * (col["hi"][axis] - col["lo"][axis])
    width = 1000 * (col["hi"][1 - axis] - col["lo"][1 - axis])
    for k, end, p in beams:
        j = 1 - k
        lo, hi = col["lo"][j], col["hi"][j]
        l, h = p["lo"][j], p["hi"][j]
        reach = p["hi"][k] - col["hi"][k] if end == "i" else col["lo"][k] - p["lo"][k]
        if min(h, hi) - max(l, lo) >= 0.75 * (hi - lo) - 1e-6 and reach >= p["hi"][2] - p["lo"][2] - 1e-6:
            confined.add((k, end))
        if k == axis:
            mid = (l + h) / 2
            width = min(width, (h - l) * 1000 + depth, 2000 * min(mid - lo, hi - mid))
    opposed = any((i, "i") in confined and (i, "j") in confined for i in (0, 1))
    gamma = 1.7 if len(confined) == 4 else 1.25 if opposed else 1.0
    return depth * max(0, width), len(confined), gamma


def section(bar, x):
    """Internal resultants at an actual support face, for basic loads and optional spectral bounds."""
    f = -np.array(bar["actions"][:6], dtype=float)
    for a, b, q in bar["intervals"]:
        if x <= a:
            break
        dx = min(x, b) - a
        v = np.array(q[0])
        slope = (np.array(q[1]) - v) / (b - a)
        f[4] += f[2] * dx
        f[5] -= f[1] * dx
        if bar["axis"] != 2:
            f[4, :5] += v * dx**2 / 2 + slope * dx**3 / 6
        f[0 if bar["axis"] == 2 else 2, :5] += v * dx + slope * dx**2 / 2
    if "spectral" in bar:
        from .frame_design import amplitude

        bounds = amplitude(bar["spectral"], x) if bar["spectral"] else np.zeros(6)
        return np.column_stack((f, np.diag(bounds)))
    return f


def lateral(f, component, axis):
    static = abs(f[component, 5 + axis])
    return max(static, f[component, 9 + component]) if f.shape[1] > 9 else static


def shear_limit(c, axis, fc, d):
    """Lower bound: no Vc, two exterior legs only, maximum actual spacing."""
    zs = [0, *c["stations"], c["length"]]
    pitch = max(b - a for a, b in zip(zs, zs[1:]))
    b = (c["width"], c["depth"])[1 - axis]
    av = pi * c["options"]["tie"] ** 2 / 2
    return 0.75 * min(av * FY / pitch, 0.66 * min(8.3, sqrt(fc)) * b) * d / 1000


def beam_check(r, b, c, capacity, faces, combos, last=None):
    # A secondary beam can split a girder analytically without providing a
    # vertical support. Use its original physical span and both exterior pieces.
    last = last or b
    a, z = faces
    L = last["start"][b["axis"]] - b["start"][b["axis"]] + z - a
    d = max(f["d"] for f in capacity.values()) / 1000
    if L <= d:
        r.pending("Cortante de viga", BEAM, "Luz libre insuficiente para el mecanismo de rótulas.")
        return
    if a + d / 2 > b["length"] or z < d / 2:
        r.pending("Cortante de viga", BEAM, "Nodo interior demasiado próximo a la cara del apoyo.")
        return
    left, right = section(b, a), section(last, z)
    for face, sign in (("Superior", 1), ("Inferior", -1)):
        data = capacity[face]
        moment, key = max(
            (sign * (side[4] @ case), key) for key, case in combos.items() for side in (left, right)
        )
        r.check(
            f"N{b['i'] + 1}–N{last['j'] + 1} · {face}",
            "ACI 18.6 y 22.2",
            moment <= data["phiMn"],
            f"Caras de apoyo. Mu {max(0, moment):.2f} ({key}) / resistencia {data['phiMn']:.2f} kN m. Mn {data['Mn']:.2f}, Mpr {data['Mpr']:.2f}, M0 {data['M0']:.2f} kN m.",
        )
    # Remove the secant slope of M to recover simple-support gravity reactions
    # under the actual piecewise-linear loads on the clear span.
    slope = (right[4] - left[4]) / L
    vug = max(
        abs(section(segment, x)[2, 0] - slope[0]) for segment, x in ((b, a + d / 2), (last, z - d / 2))
    )
    vg = max(
        abs((side[2, :5] - slope[:5]) @ case[:5]) for case in combos.values() for side in (left, right)
    )
    vu, case = max((abs(side[2] @ v), label) for label, v in combos.items() for side in (left, right))
    nec = sum(s["M0"] for s in capacity.values()) / (L - d) + vug
    aci = sum(s["Mpr"] for s in capacity.values()) / L + vg
    design = max(vu, nec, aci)
    limit = shear_limit(c, 1, b["fc"], min(s["d"] for s in capacity.values()))
    r.check(
        f"Viga N{b['i'] + 1}–N{last['j'] + 1}",
        BEAM,
        design <= limit,
        f"L={L:.3f} m. Vu {vu:.2f} ({case}), NEC {nec:.2f} (Vug {vug:.2f}), ACI {aci:.2f} (Vg {vg:.2f}). Exige {design:.2f} / resiste {limit:.2f} kN.",
    )


def interior_check(report, bar, bounds, capacity, combos):
    """Bound gravity + spectral bending between physical faces, also on split girders."""
    from .frame_solver import cuts
    from .frame_design import amplitude

    lo, hi = bounds.get("i", 0.0), bounds.get("j", bar["length"])
    if hi <= lo:
        report.pending("Flexión interior", BEAM, "Revisar ancho de los apoyos.")
        return
    # The modal moment norm is convex on a segment. Its maximum in a
    # subinterval is at an end. Bound the gravity extremum separately.
    stations = np.linspace(lo, hi, 9)
    peaks = [amplitude(bar["spectral"], x)[4] for x in stations]
    static = np.stack([section(bar, x)[4, :9] for x in stations])
    values, groups = [], set()
    for label, case in combos.items():
        if case[9]:
            group = tuple(case[:9])
            if group in groups:
                continue
            groups.add(group)
        gravity = static @ case[:9]
        points = [(x, my) for x, *_, my, mz in cuts(bar, case[:9]) if lo < x < hi]
        if case[9]:
            for j, (a, z) in enumerate(zip(stations, stations[1:])):
                moments = gravity[j:j+2].tolist()
                moments.extend(m for x, m in points if a < x < z)
                e = max(peaks[j:j+2])
                values.append((min(moments)-e, max(moments)+e, label[:5]+" ±"))
        else:
            moments = [gravity[0], gravity[-1]]
            moments.extend(m for _, m in points)
            values.append((min(moments), max(moments), label))
    for face in ("Superior", "Inferior"):
        mu, case = max((high if face == "Superior" else -low, key) for low, high, key in values)
        limit = capacity[face]["phiMn"]
        report.check(f"N{bar['i']+1}–N{bar['j']+1} · interior {face}", "ACI 18.6 y 22.2",
                     mu <= limit, f"Cota Mu {max(0,mu):.2f} ({case}) / {limit:.2f} kN m.",
                     usage=mu/limit if limit>0 else None)


def compatible(p, q, k):
    return min(p["hi"][2], q["hi"][2]) - max(p["lo"][2], q["lo"][2]) > 1e-6 and all(
        min(p["hi"][j], q["hi"][j]) - max(p["lo"][j], q["lo"][j]) >= (-1e-6 if j == k else 1e-6)
        for j in (0, 1)
    )


def column_strengths(c, k, fc, axials):
    h, w = (c["width"], c["depth"]) if k == 0 else (c["depth"], c["width"])
    steel = layers(c, k)
    table = {}
    for label, p in axials.items():
        mn = strength(w, h, steel, fc, p)
        mpr = strength(w, h, steel, fc, p, probable=True)
        reduced = strength(w, h, steel, fc, p, reduced=True)
        m0 = strength(w, h, steel, fc, p, expected=True)
        if not mn or not mpr or not reduced or not m0:
            return None
        table[label] = (mn, mpr, reduced, m0)
    return table


def check_beams(model, parts, cages, cols, beams, combos, reports):
    strengths, faces = {}, {}
    spans = {}
    for b in model["bars"]:
        name = b["name"]
        c = cages.get(name)
        if b["axis"] == 2 or not c:
            continue
        r = reports[name]
        k = b["axis"]
        p = parts[name]
        if name not in strengths:
            strengths[name] = beam_strength(c, b["fc"])
            if not strengths[name] or c["kind"] != "Viga":
                strengths[name] = None
                r.pending("Sección de viga", BEAM, "Revisar nervio o sección fuera del dominio de cálculo.")
            else:
                if any(s["kind"] == "IfcSlab" and compatible(p, s, k) for s in parts.values()):
                    o = c["options"]
                    r.pending(
                        "Franja de losa",
                        BEAM,
                        f"Confirmar monolitismo y As eficaz adicional superior/inferior {o['as_flange_top']} / {o['as_flange_bottom']} mm², cota y desarrollo.",
                    )
        if not strengths[name]:
            continue
        bounds = {}
        for end in ("i", "j"):
            supports = [
                parts[u["name"]]
                for u, side in cols[b[end]]
                if side == "j" and compatible(p, parts[u["name"]], k)
            ]
            incident = beams[b[end]]
            if not supports and not cols[b[end]] and sum(u["name"] == name for u, _ in incident) == 1:
                # Only a continuous transverse girder can seat a terminating secondary beam.
                crossing = [u["name"] for u, _ in incident if u["axis"] != k]
                if (
                    len(crossing) == 2
                    and crossing[0] == crossing[1]
                    and compatible(p, parts[crossing[0]], k)
                ):
                    supports = [parts[crossing[0]]]
            if len(supports) == 1:
                x = supports[0]["hi" if end == "i" else "lo"][k] - b["start"][k]
                bounds[end] = x
                faces[b["i"], b["j"], end] = section(b, x)
        if b.get("spectral"):
            interior_check(r, b, bounds, strengths[name], combos)
        if "i" in bounds:
            spans[name] = (b, bounds["i"])
        if "j" in bounds and name in spans:
            start, x = spans.pop(name)
            beam_check(r, start, c, strengths[name], (x, bounds["j"]), combos, last=b)
        elif "j" in bounds or b["top"]:
            spans.pop(name, None)
            r.pending("Cortante de viga", BEAM, "Faltan dos apoyos físicos en el vano.")

    return strengths, faces


def column_sections(model, parts, cages, beams, combos, reports, sections):
    axes = {}
    # Axial force, moment and shear at both clear column ends in the SAME combination.
    for b in model["bars"]:
        if b["axis"] != 2 or b.get("wall") or b["name"] not in cages:
            continue
        name = b["name"]
        c = cages[name]
        r = reports[name]
        bottom = b["start"][2]
        high = min([parts[q["name"]]["lo"][2] for q, _ in beams[b["j"]]] + [b["end"][2]])
        length = high - bottom
        if length <= 0:
            r.pending("Luz de columna", COLUMN, "Sin altura libre.")
            continue
        for end, x in (("i", 0.0), ("j", length)):
            f = section(b, x)
            loads = {label: float(-f[0] @ v) for label, v in combos.items()}
            sections[b[end], end] = dict(length=length, f=f, loads=loads, minimum=[0.0, 0.0])
            for k in (0, 1):
                table = column_strengths(c, k, b["fc"], loads)
                if not table:
                    r.pending(
                        f"N{b[end] + 1} · P-M {'XY'[k]}",
                        COLUMN,
                        "Axial fuera de la interacción o equilibrio sin raíz. Revisar sección y cargas.",
                    )
                    continue
                axes[b[end], end, k] = dict(table=table, loads=loads, length=length, f=f)
    return axes


def check_joints(parts, beams, cols, strengths, faces, axes, combos, reports):
    results = []
    factors = {}
    for n, connections in beams.items():
        if not cols[n]:
            for b, _ in connections:
                if b["name"] in strengths:
                    reports[b["name"]].pending(
                        f"N{n + 1} · nudo", JOINT, "Sin columna. Revisar la transferencia entre vigas."
                    )
            continue
        if any(bar.get("wall") for bar, _ in cols[n]):
            for beam, _ in connections:
                reports[beam["name"]].pending(
                    f"N{n + 1} · unión con muro", JOINT, "Verificar transferencia y anclajes en el muro."
                )
            continue
        primary = next((u for u, end in cols[n] if end == "j"), cols[n][0][0])
        name = primary["name"]
        col = parts[name]
        r = reports[name]
        crossing = [
            (b["axis"], end, parts[b["name"]])
            for b, end in connections
            if compatible(parts[b["name"]], col, b["axis"])
        ]
        for k, letter in enumerate("XY"):
            arms = [(b, end) for b, end in connections if b["axis"] == k]
            if not arms:
                continue
            title = f"N{n + 1} · {letter}"
            adj = [axes.get((n, end, k)) for _, end in cols[n]]
            if (
                len(arms) > 2
                or len({e for _, e in cols[n]}) != len(cols[n])
                or not any(e == "j" for _, e in cols[n])
                or not all(adj)
                or any(
                    not strengths.get(b["name"]) or (b["i"], b["j"], end) not in faces for b, end in arms
                )
                or any(
                    any(
                        abs(parts[b["name"]][side][j] - col[side][j]) > 1e-5
                        for side in ("lo", "hi")
                        for j in (0, 1)
                    )
                    for b, _ in cols[n]
                )
            ):
                r.pending(
                    title + " · capacidad",
                    JOINT,
                    "Revisar armado, continuidad, sección de columnas, contacto y axial de todas las piezas.",
                )
                continue
            area, count, gamma = joint_area(col, crossing, k)
            if not area:
                r.pending(title + " · Aj", JOINT, "El eje de la viga está fuera de la columna.")
                continue
            fc = min([b["fc"] for b, _ in cols[n]] + [b["fc"] for b, _ in connections])
            resistance = 0.85 * gamma * sqrt(fc) * area / 1000
            ratios = []
            for sign in (1, -1):
                label = title + ("+" if sign == 1 else "-")
                cases = {key: v for key, v in combos.items() if sign * v[5 + k] > 0 or (len(v) > 9 and v[9])}
                if not cases:
                    r.pending(label, JOINT, "Sin combinaciones sísmicas en este sentido.")
                    continue
                # Left beam ends at j, right starts at i. Reversal swaps the tension faces.
                active = [
                    strengths[b["name"]]["Superior" if (end == "j") == (sign > 0) else "Inferior"]
                    for b, end in arms
                ]
                mb = sum(f["Mn"] for f in active)
                mc, key = min((sum(a["table"][key][0] for a in adj), key) for key in cases)
                r.check(
                    label + " · jerarquía",
                    "ACI 18.7.3",
                    mc >= 1.2 * mb,
                    f"Suma Mnc {mc:.2f} / Mnb {mb:.2f} kN m = {mc / mb:.3f}, mín. 1.20 ({key}).",
                    usage=1.2 * mb / mc if mc > 0 else None,
                )
                # Conservative bound on horizontal equilibrium |sum(Tpr) - Vcol|:
                # also report subtraction, but never rely on a favourable shear sign.
                tension = sum(f["T"] for f in active)
                # Frame local z for a vertical member points towards -X, local y towards +Y.
                signed = [
                    (float((-1 if k == 0 else 1) * sign * (a["f"][2 - k] @ v)), j)
                    for a in adj
                    for j, v in cases.items()
                ]
                equilibrium, eq_key = max((abs(tension - shear), key) for shear, key in signed)
                vcol, vc_key = max((abs(shear), key) for shear, key in signed)
                demand = tension + vcol
                r.check(
                    label + " · cortante",
                    JOINT,
                    demand <= resistance,
                    f"Aj {area:.0f} mm², {count} caras, factor {gamma:.2f}. Vj {equilibrium:.2f}. Cota {tension:.2f} + {vcol:.2f} ({vc_key}) = {demand:.2f} / {resistance:.2f} kN.",
                    usage=demand / resistance if resistance > 0 else None,
                )
                required = sum(
                    max(
                        0.0,
                        max(
                            (1 if (end == "j") == (sign > 0) else -1) * (faces[b["i"], b["j"], end][4] @ v)
                            for v in combos.values()
                        ),
                    )
                    for b, end in arms
                )
                m0 = sum(f["M0"] for f in active)
                ratio = max(1.0, m0 / required) if required > 1e-6 else None
                if ratio is not None:
                    ratios.append(ratio)
                else:
                    r.pending(
                        label + " · sobrerresistencia",
                        MOMENT,
                        "Sin momento requerido en las caras del nudo.",
                    )
                results.append(
                    dict(
                        node=n + 1,
                        axis=letter,
                        sign=sign,
                        host=name,
                        beams=[b["name"] for b, _ in arms],
                        Mnc=mc,
                        Mnb=mb,
                        case=key,
                        Pu=[a["loads"][key] for a in adj],
                        ratio=mc / mb,
                        Aj=area,
                        faces=count,
                        gamma=gamma,
                        fc=fc,
                        Tpr=tension,
                        Vcol=vcol,
                        shearCase=vc_key,
                        VjBound=demand,
                        Vj=equilibrium,
                        equilibriumCase=eq_key,
                        phiVn=resistance,
                        M0=m0,
                        Mreq=required,
                        overstrength=ratio,
                    )
                )
            if len(ratios) == 2:
                factors[n, k] = max(ratios)

    return results, factors


def check_columns(model, cages, axes, factors, combos, site, reports, sections):
    nodes = model["nodes"]
    base = min(n["xyz"][2] for n in nodes)
    height = max(n["xyz"][2] for n in nodes) - base
    bases = defaultdict(list)
    for b in model["bars"]:
        if b["axis"] == 2 and nodes[b["i"]]["support"]:
            bases[tuple(b["start"][:2])].append(b)
    for b in model["bars"]:
        if b["axis"] != 2 or b.get("wall") or b["name"] not in cages:
            continue
        c = cages[b["name"]]
        r = reports[b["name"]]
        for k, letter in enumerate("XY"):
            title = f"N{b['i'] + 1}–N{b['j'] + 1} {letter}"
            ends = [axes.get((b[e], e, k)) for e in ("i", "j")]
            if not all(ends):
                continue
            v, m = 2 - k, 4 + k
            reduction = site.get("r" + letter.lower())
            factors_at = [factors.get((b[e], k)) for e in ("i", "j") if not nodes[b[e]]["support"]]
            if not reduction or not factors_at or not all(factors_at):
                r.pending(title + " · capacidad", MOMENT, "Faltan R o nudos completos en este eje.")
                continue
            if site.get("irregular") or site.get("system" + letter.lower()) != "RC":
                r.pending(
                    title + " · sistema",
                    MOMENT,
                    "Confirmar regularidad y sistema. Resultados condicionados a pórtico especial de hormigón.",
                )
            mu = reduction / 2
            for end, s in zip(("i", "j"), ends):
                n = b[end]
                ampl = omega(mu, (nodes[n]["xyz"][2] - base) / height)
                fo = factors[n, k] if not nodes[n]["support"] else max(factors_at)
                if nodes[n]["support"]:
                    ampl = 1.0
                scp = ampl * fo * lateral(s["f"], m, k)
                sections[n, end]["minimum"][k] = float(scp)
                ratio, case, design = max(
                    (
                        max(abs(s["f"][m] @ case), scp if case[5 + k] or (len(case) > 9 and case[9]) else 0) / s["table"][key][2],
                        key,
                        max(abs(s["f"][m] @ case), scp if case[5 + k] or (len(case) > 9 and case[9]) else 0),
                    )
                    for key, case in combos.items()
                )
                r.check(
                    f"N{n + 1} {letter} · M columna {end}",
                    MOMENT,
                    ratio <= 1,
                    f"Fo {fo:.3f}, wf {ampl:.3f}, SCP {scp:.2f}. M {design:.2f} / {s['table'][case][2]:.2f} kN m ({case}, Pu {s['loads'][case]:.1f} kN).",
                    usage=ratio,
                )
            shear = max(lateral(s["f"], v, k) for s in ends)
            foot = bases[tuple(b["start"][:2])]
            if len(foot) != 1:
                r.pending(title + " · V base", COLUMN, "Sin columna de base alineada.")
                continue
            base_v = lateral(section(foot[0], 0), v, k)
            vu = max(abs(s["f"][v] @ case) for s in ends for case in combos.values())
            aci = max(sum(s["table"][key][1] for s in ends) for key in combos) / ends[0]["length"]
            nec_limit = max(sum(s["table"][key][3] for s in ends) for key in combos) / ends[0]["length"]
            nec = min(nec_limit, max(factors_at) * shear + 0.1 * mu * base_v)
            design = max(vu, aci, nec)
            limit = shear_limit(c, k, b["fc"], layers(c, k)[-1][0])
            r.check(
                title + " · V columna",
                COLUMN,
                design <= limit,
                f"Hc {ends[0]['length']:.3f} m. Vu {vu:.2f}, NEC {nec:.2f}, ACI {aci:.2f}. Exige {design:.2f} / resiste {limit:.2f} kN.",
                usage=design / limit if limit > 0 else None,
            )


def biaxial_checks(model, cages, sections, combos, reports, demands=None):
    results = []
    for b in model["bars"]:
        if b["axis"] != 2 or b.get("wall") or b["name"] not in cages:
            continue
        host = b["name"]
        for end in ("i", "j"):
            n = b[end]
            s = sections.get((n, end))
            if not s:
                continue
            loads = {}
            for key, case in combos.items():
                # Local y = grid Y, local z = -X. Sway in X sets the
                # minimum My. Preserve the other demand and the concurrent Pu.
                mx, my = float(-s["f"][5] @ case), float(s["f"][4] @ case)
                if case[5] or (len(case) > 9 and case[9]):
                    my = max(abs(my), s["minimum"][0]) * (-1 if my < 0 else 1)
                if case[6] or (len(case) > 9 and case[9]):
                    mx = max(abs(mx), s["minimum"][1]) * (-1 if mx < 0 else 1)
                loads[key] = (s["loads"][key], mx, my)
            if demands is not None:
                # Keep each end and all signed concurrent forces. The column
                # search reuses these only for this exact frame geometry.
                demands.setdefault(host, {})[b["id"], end] = (s["length"], loads)
            critical, failed = steel_biaxial.evaluate(cages[host], b["fc"], s["length"], loads)
            title = f"N{n + 1} · biaxial {end}"
            record = dict(
                host=host,
                node=n + 1,
                end=end,
                span=[b["i"] + 1, b["j"] + 1],
                length=s["length"],
                cases=len(loads),
            )
            if failed:
                pu, x, y = loads[failed]
                record.update(case=failed, Pu=pu, Mx=x, My=y, ratio=None)
                reports[host].check(
                    title,
                    steel_biaxial.REF,
                    False,
                    f"{failed}. Fuera del dominio de interacción o estabilidad local. Pu {pu:.1f} kN. Revisar sección.",
                )
            else:
                record.update(critical)
                reports[host].check(
                    title,
                    steel_biaxial.REF,
                    critical["ratio"] <= 1,
                    f"{critical['case']} · Pu {critical['Pu']:.1f} kN. Mx {critical['designX']:.2f}, My {critical['designY']:.2f} kN m. Uso {critical['ratio']:.4f} / 1. Factores locales X {critical['deltaX']:.3f}, Y {critical['deltaY']:.3f}.",
                    usage=critical["ratio"],
                )
            results.append(record)
    return results


def check(model, cages, review, *, demands=None):
    """Emit findings against physical hosts and numeric records for each joint sense."""
    parts = {p["name"]: p for p in model["parts"]}
    reports = {name: review(name) for name in parts}
    for p in parts.values():
        if (
            p["kind"] in ("IfcBeam", "IfcColumn")
            and p["name"] in cages
            and not model.get("result", {}).get("seismic")
        ):
            reports[p["name"]].pending(
                "Diseño por capacidad", MOMENT, "Genera y calcula el pórtico con sismo en ambos ejes."
            )
    if not model.get("result"):
        return [row for r in reports.values() for row in r.rows], [], []
    combos = {k: np.asarray(v) for k, v in model["result"]["cases"].items() if k[0].isdigit()}
    site = model.get("input", {}).get("site") or {}
    cols = defaultdict(list)
    beams = defaultdict(list)
    for b in model["bars"]:
        for end in ("i", "j"):
            (cols if b["axis"] == 2 else beams)[b[end]].append((b, end))

    sections = {}
    axes = column_sections(model, parts, cages, beams, combos, reports, sections)
    results = []
    if model["result"]["seismic"]:
        strengths, faces = check_beams(model, parts, cages, cols, beams, combos, reports)
        results, factors = check_joints(parts, beams, cols, strengths, faces, axes, combos, reports)
        check_columns(model, cages, axes, factors, combos, site, reports, sections)
    biaxial = biaxial_checks(model, cages, sections, combos, reports, demands)
    return [row for r in reports.values() for row in r.rows], results, biaxial
