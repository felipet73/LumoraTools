"""Preliminary reinforcement from concurrent Q4 actions. kN, kN m, mm and MPa."""

import json
from copy import deepcopy
from math import sqrt, ceil, floor, hypot
from . import fem_cage as cage, frame_exchange, steel_resize, wall_fem, wall_footing
from .steel_capacity import strength
from .steel_checks import area, development, hook_length
from .structural_concrete import FY
from .frame_geometry import identity

DIAM = (16, 18, 20, 22, 25, 28, 32)


def source(model):
    f = model.get("fem")
    if not f or not f.get("strengthCases"):
        raise ValueError("Se requiere recalcular el estudio MEF")
    return identity("MEF-1", frame_exchange.revision(model), frame_exchange.encode(f))


def envelope(fc, t, w, steel, loads):
    """Check each compression face with the axial load from the same combination."""
    reverse = tuple((w - x, a) for x, a in reversed(steel))
    critical = None
    for case, z, n, m, v in loads:
        layers = reverse if m > 0 else steel
        capacity = strength(t, w, layers, fc, n, reduced=True)
        if not capacity or abs(m) > capacity:
            return None
        ratio = abs(m) / capacity
        if critical is None or ratio > critical["ratio"]:
            critical = dict(case=case, z=z, N=n, M=m, V=v, capacity=capacity, ratio=ratio)
    return critical


def sections(panel, labels):
    groups = {}
    for cut in panel["cuts"]:
        key = cage.mm(cut["left"]), cage.mm(cut["right"])
        actions = groups.setdefault(key, [])
        actions.extend((name, cut["z"], *row) for name, row in zip(labels, cut["actions"], strict=True))
    return groups


def distribution(groups, t, fc):
    candidates = []
    for web in (12, 14, 16, 18):
        for step in (200, 175, 150, 125, 100):
            rho = 2 * area(web) / (step * t)
            if rho < 0.0025:
                continue
            # Lower bound for alpha_c. Use the collective ceiling for all strips.
            stress = 0.6 * min(2 * sqrt(fc) / 3, sqrt(fc) / 6 + rho * FY)
            usage, vu, resistance, case = max(
                (abs(v) / cap, abs(v), cap, name)
                for (a, b), rows in groups.items()
                for cap in [stress * (b - a) * t / 1000]
                for name, z, n, m, v in rows
            )
            if usage <= 1:
                candidates.append((rho, web, step, usage, vu, resistance, case))
    if not candidates:
        raise ValueError("Cortante excesivo para la doble malla y el espesor")
    return min(candidates)


def ties(t, b, main, web, fc):
    cover = cage.COVER + web + 2
    core = (b - 2 * cover) * (t - 2 * cover)
    for tie in (10, 12, 14, 16):
        try:
            cage.hoop(b, t, dict(cover=cover, tie=tie, tail=0))
        except ValueError:
            continue
        inset = cover + max(3 * tie, tie + main / 2)
        if max(b, t) - 2 * inset > 350 or min(b, t) - 2 * inset - main < max(40, 1.5 * main):
            continue
        per_mm = max(0.3 * (b * t / core - 1), 0.09) * fc / FY * (max(b, t) - 2 * cover)
        pitch = 5 * floor(min(75, min(b, t) / 4, 6 * main, 2 * area(tie) / per_mm) / 5)
        if pitch >= max(35, 2 * tie + 10):
            return tie, pitch, inset, per_mm * pitch
    return None


def boundary(groups, piers, t, fc, web, spacing, drift, holes):
    # Full-height end cages on both sides of every pier, including reveals.
    min_jamb = max([2 * area(16)] + [ceil((b - a) / spacing) * area(web) for a, b, c, d in holes])
    for main in DIAM:
        if 4 * area(main) < min_jamb:
            continue
        for edge in range(275, 501, 25):
            if min(b - a for a, b in piers) < 2 * edge:
                break
            tie_data = ties(t, edge, main, web, fc)
            if not tie_data:
                continue
            tie, pitch, inset, ash = tie_data
            try:
                bars = cage.vertical(piers, edge, main, web, spacing, inset)
            except ValueError:
                continue
            checks = []
            for (a, b), loads in groups.items():
                length = b - a
                steel = tuple((x - a, 2 * area(d)) for role, d, x in bars if a <= x <= b)
                if len(steel) < 4:
                    break
                peak = envelope(fc, t, length, steel, loads)
                if not peak:
                    break
                pu = max(n for _, _, n, _, _ in loads)
                neutral = max(
                    strength(t, length, layer, fc, pu, neutral=True) or 1e9
                    for layer in (steel, tuple((length - x, A) for x, A in reversed(steel)))
                )
                sigma = max(
                    1000 * n / (length * t) + 6e6 * abs(m) / (t * length**2) for _, _, n, m, _ in loads
                )
                demand = max(0, max(abs(m) * 1000 / (length - edge) - n / 2 for _, _, n, m, _ in loads))
                if demand > 0.9 * 4 * area(main) * FY / 1000 or edge <= max(
                    neutral - 0.1 * length, neutral / 2
                ):
                    break
                checks.append(
                    dict(
                        left=a,
                        right=b,
                        critical=peak,
                        c=neutral,
                        sigma=sigma,
                        required=sigma > 0.2 * fc or neutral >= length / (600 * max(0.007, drift)),
                        tension=demand,
                    )
                )
            else:
                return dict(
                    main=main,
                    edge=edge,
                    inset=inset,
                    tie=tie,
                    pitch=pitch,
                    ash=ash,
                    sections=checks,
                    pm=max(x["critical"]["ratio"] for x in checks),
                    jambMin=min_jamb,
                )
    raise ValueError(
        "No caben los bordes o se supera la capacidad P–M, el confinamiento o la tracción de jamba"
    )


def diagonals(t, h, span, vu, fc, free, face):
    # Four bars per group. Set angle from the real endpoints and retain
    # straight development beyond both faces, even at roof level.
    for d in (12, 14, 16, 18, 20, 22, 25, 28, 32):
        gap = (t - 2 * face) / 3
        if gap - d < max(40, 1.5 * d):
            continue
        ld = ceil(1.25 * max(300, development(d, fc, min(gap / 2, face), True)))
        clear = h - 2 * face - gap - 2 * (d + 30)
        rise = clear * span / (span + 2 * ld)
        if rise <= 0:
            continue
        sine = rise / hypot(rise, span)
        run = ld * span / hypot(rise, span)
        cap = 2 * 0.60 * 4 * area(d) * FY * sine / 1000
        if cap >= vu and run <= free:
            return dict(diagonal=d, gap=gap, rise=rise, run=run, ld=ld, diagonalCapacity=cap)
    raise ValueError(
        "No caben cuatro barras por diagonal con su desarrollo recto. Revisa espesor, canto y jambas."
    )


def beam_design(item, labels, hole, piers, t, fc, web, step):
    a, b, c, d = hole
    span = b - a
    depth = cage.mm(item["rect"][3]) - d
    if min(depth, span) < 275:
        raise ValueError("Acople demasiado corto o bajo para los estribos")
    left = next(y - x for x, y in piers if y == a) - 60
    right = next(y - x for x, y in piers if x == b) - 60
    loads = [
        (key, side, *row)
        for side, end in enumerate(item["ends"])
        for key, row in zip(labels, end["actions"], strict=True)
    ]
    vu = max(abs(v) for _, _, n, m, v in loads)
    if vu > item["limit"]:
        raise ValueError("El acople supera el límite de cortante de la sección")
    for tie in (10, 12, 14):
        face = cage.COVER + web + 2 + 3 * tie
        eff = depth - face
        pitch = 5 * floor(min(100, eff / 4, 2 * area(tie) * FY * eff * 0.6 / max(1, vu * 1000)) / 5)
        if pitch < 50:
            continue
        required = max(
            2 * area(16), max(0.25 * sqrt(fc), 1.4) * t * eff / FY, ceil((d - c) / step) * area(web)
        )
        for A, n, diam in sorted((n * area(dd), n, dd) for dd in DIAM for n in range(2, 6)):
            gap = (t - 2 * face) / (n - 1)
            if A < required or gap - diam < max(25, diam) or A > 0.025 * t * eff:
                continue
            peak = envelope(fc, t, depth, ((face, A), (eff, A)), loads)
            if not peak:
                continue
            ld = ceil(max(300, development(diam, fc, min(face, gap / 2), True)))
            extra = dict(diagonal=0)
            if item["diagonal"]:
                extra = diagonals(t, depth, span, vu, fc, min(left, right), face)
                pitch = min(pitch, 5 * floor(min(t / 3, 6 * extra["diagonal"]) / 5))
            radius = (3.5 if diam <= 25 else 4.5) * diam
            use_hook = (
                min(left, right) < ld
                and min(left, right) >= hook_length(diam, fc)
                and depth > 2 * face + radius + 12 * diam + diam
                and min(left, right) > hook_length(diam, fc) + 2 * diam
            )
            return dict(
                main=diam,
                count=n,
                tie=tie,
                pitch=pitch,
                inset=face,
                depth=depth,
                span=span,
                left=min(ld, left),
                right=min(ld, right),
                required=required,
                provided=A,
                critical=peak,
                development=ld,
                hook=radius if use_hook else 0,
                shear=vu,
                shearCapacity=min(
                    item["limit"],
                    extra.get("diagonalCapacity", 0.6 * 2 * area(tie) * FY * eff / pitch / 1000),
                ),
                **extra,
            )
    raise ValueError("Revisar flexión, separación o refuerzo transversal del acople")


def design(p, panel, study, pad):
    labels = study["strengthCases"]
    axis = panel["axis"]
    w, t, h = (cage.mm(p["size"][i]) for i in (axis, 1 - axis, 2))
    fc = p["fc"]
    holes = [[cage.mm(v) for v in hole] for hole in panel["holes"]]
    piers = cage.intervals(w, holes)
    if min(b - a for a, b in piers) < 550:
        raise ValueError("Se requieren 550 mm libres para dos bordes independientes")
    groups = sections(panel, labels)
    rho, web, step, shear, vu, vn, case = distribution(groups, t, fc)
    end = boundary(groups, piers, t, fc, web, step, study["drift"], holes)
    beams = [
        beam_design(item, labels, hole, piers, t, fc, web, step)
        for item, hole in zip(panel["couplings"], holes, strict=True)
    ]
    dev = ceil(
        1.25 * max(300, development(end["main"], min(fc, pad.get("fc", fc)) if pad else fc, end["inset"]))
    )
    embed = min(cage.mm(pad["size"][2]) - 100, dev + end["main"]) if pad else 0
    if embed < 0:
        raise ValueError("Revisar espesor de la zapata")
    return dict(
        axis=axis,
        width=w,
        thickness=t,
        height=h,
        holes=holes,
        web=web,
        spacing=step,
        rho=rho,
        Vu=vu,
        shear=shear,
        phiVn=vn,
        shearCase=case,
        embed=embed,
        development=dev,
        beams=beams,
        **end,
    )


def layout(p, options):
    spec = json.loads(options["spec"])
    return cage.layout(p, spec, options)


def propose(model, limit, settings):
    """Re-solve the complete building after every thickness change."""
    data = deepcopy(model["input"])
    parts = {p["name"]: p for p in data["parts"] if p["kind"] == "IfcWall"}
    if not parts or not model.get("fem"):
        raise ValueError("Calcula primero el estudio MEF")
    if not 300 <= limit <= 600:
        raise ValueError("El espesor límite debe estar entre 300 y 600 mm")
    holes = model["fem"]["additional"]

    def grow(p, w):
        a = int(p["hi"][0] - p["lo"][0] > p["hi"][1] - p["lo"][1])
        center = (p["lo"][a] + p["hi"][a]) / 2
        p["lo"][a], p["hi"][a] = round(center - w / 2000, 5), round(center + w / 2000, 5)

    for p in parts.values():
        thickness = min(p["hi"][i] - p["lo"][i] for i in (0, 1))
        if thickness > limit / 1000 + 1e-6:
            raise ValueError(p["name"] + " · el espesor existente excede el límite elegido")
        if thickness < 0.3 - 1e-6:
            grow(p, 300)
    for iteration in range(1, 9):
        trial = steel_resize.solve(data, model["format"])
        steel_resize.check_topology(model, trial)
        f = trial["fem"] = wall_fem.study(trial, holes, **settings)
        byname = {p["name"]: p for p in trial["parts"]}
        result = {}
        key = source(trial)
        for panel in f["panels"]:
            name = panel["host"]
            p = byname[name]
            if any(
                q["kind"] in ("IfcWall", "IfcColumn") and q != p and wall_footing.overlaps(p, q)
                for q in byname.values()
            ):
                raise ValueError(name + " · intersección con otra pieza vertical")
            t = cage.mm(panel["thickness"])
            try:
                spec = design(p, panel, f, wall_footing.attached(trial, p))
                result[name] = layout(p, dict(fem=1, source=key, spec=frame_exchange.encode(spec)))
            except ValueError as exc:
                if t + 50 > limit or "Jambas desalineadas" in str(exc) or "550 mm" in str(exc):
                    raise ValueError(f"{name} · {t:g} mm · {exc}") from exc
                grow(parts[name], t + 50)
        if len(result) == len(parts):
            return trial, result, iteration
    raise ValueError("No se encontró espesor factible para los muros")


def audit(model, p, c, r):
    from .reinforcement import schedule

    if c["options"]["source"] != source(model):
        raise ValueError("El armado MEF requiere un nuevo cálculo")
    f = model["fem"]
    panel = next(v for v in f["panels"] if v["host"] == p["name"])
    s = c["spec"]
    summary = {
        k: s[k] for k in ("web", "main", "spacing", "edge", "tie", "pitch", "thickness", "pm", "shear")
    }
    summary.update(
        host=p["name"],
        kg=round(sum(v[-1] for v in schedule(c)), 2),
        openings=len(s["holes"]),
        couplings=len(s["beams"]),
        diagonal=sum(bool(v["diagonal"]) for v in s["beams"]),
    )
    data = dict(
        host=p["name"],
        femSteel=summary,
        sections=s["sections"],
        beams=s["beams"],
        critical=max((v["critical"] for v in s["sections"]), key=lambda v: v["ratio"]),
        c=max(v["c"] for v in s["sections"]),
        boundary=s["edge"],
        thickness=s["thickness"],
        Vu=s["Vu"],
        phiVn=s["phiVn"],
        shear=s["shear"],
        soil=f["settings"]["bearing"],
    )
    if "footing" in panel["base"]:
        data.update(footing=panel["base"]["footing"], pressure=panel["base"]["pressure"])
        r.bound(
            "Desarrollo recto en zapata",
            "ACI 25.4",
            s["embed"] - s["main"] / 2,
            s["development"],
            "mm",
            True,
        )
        r.bound(
            "Confinamiento en zapata",
            "ACI 18.10.6",
            min(310, s["embed"] if s["embed"] >= 350 else 0),
            300,
            "mm",
            True,
        )
    for section in s["sections"]:
        crit = section["critical"]
        r.check(
            f"MEF · {section['left']:g}–{section['right']:g} mm",
            "ACI 18.10.5",
            crit["ratio"] <= 1,
            f"{crit['case']} · cota {crit['z']:.2f} · N {crit['N']:.1f} kN · M {crit['M']:.1f} kN m · uso {crit['ratio']:.1%}",
            crit["ratio"],
        )
        r.bound(
            "Extensión de borde",
            "NEC-HM 6.1.5",
            s["edge"],
            max(section["c"] / 2, section["c"] - 0.1 * (section["right"] - section["left"])) + 0.001,
            minimum=True,
        )
    r.bound("Cortante del alma · " + s["shearCase"], "NEC-HM 5.3", s["Vu"], s["phiVn"], "kN")
    r.bound("Cuantía de mallas", "NEC-HM 6.1", s["rho"] * 100, 0.25, "%", True)
    r.bound("Estribos Ash", "NEC-HM 4.3.4", 2 * area(s["tie"]), s["ash"], "mm²", True)
    if s["holes"]:
        r.bound("Refuerzo de jamba", "ACI 11.7.5", 4 * area(s["main"]), s["jambMin"], "mm²", True)
    for i, b in enumerate(s["beams"], 1):
        label = f"Acople {i}"
        ref = "ACI 18.10.7"
        r.bound(label + " · flexocompresión " + b["critical"]["case"], ref, b["critical"]["ratio"], 1)
        r.bound(label + " · longitudinal", ref, b["provided"], b["required"], "mm²", True)
        r.bound(label + " · corte", ref, b["shear"], b["shearCapacity"], "kN")
        if b["diagonal"]:
            r.pending(
                label + " · diagonales",
                ref,
                f"Dos grupos de 4 Ø{b['diagonal']}. Verificar confinamiento integral y anclaje inclinado.",
            )
        if not b["hook"] and min(b["left"], b["right"]) < b["development"]:
            r.check(
                label + " · desarrollo",
                "ACI 25.4",
                False,
                f"Longitud recta insuficiente. Se requieren {b['development']} mm. Resolver anclaje.",
            )
        else:
            r.pending(
                label + " · anclaje",
                ref,
                "Revisar ganchos, transferencia en jambas y capacidad probable en ambos sentidos.",
            )
    r.pending(
        "Anclaje y cimentación",
        "NEC-HM 6.1.5",
        f"Penetración {s['embed']:.0f} mm · desarrollo estimado {s['development']} mm. Comprobar continuidad, zapata y cruces.",
    )
    r.pending(
        "Alcance del prediseño MEF",
        "NEC-HM · ACI 18.10",
        "Revisar sobrerresistencia y amplificación de corte, interacción fuera del plano, empalmes, anclajes y colisiones.",
    )
    return data
