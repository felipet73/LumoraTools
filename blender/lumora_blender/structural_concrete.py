"""Screen regular RC members, not a frame analysis or a detailing package.

Input geometry in metres, loads in kN and kN/m². Internal section calculations
use N, mm, MPa. Steel fy=420 MPa, E=200 GPa. Normal-weight concrete.
"""

from math import ceil, floor, pi, sqrt

from .structural_loads import BASIS, checked, combinations

KINDS = {
    "IfcBeam": "Viga",
    "IfcSlab": "Losa unidireccional",
    "IfcColumn": "Columna",
    "IfcFooting": "Zapata aislada",
}
FY = 420.0
ES = 200000.0
PHIV = 0.75


def BAR_AREA(dia):
    return pi * dia**2 / 4


DEFAULTS = dict(
    dead=0.0,
    live=0.0,
    roof=0.0,
    hail=0.0,
    rain=0.0,
    tributary=0.0,
    fixed=0.0,
    span=0.0,
    eq_m=0.0,
    eq_v=0.0,
    eq_n=0.0,
    wind_m=0.0,
    wind_v=0.0,
    wind_n=0.0,
    fc=28.0,
    density=24.0,
    cover=40.0,
    bar=16.0,
    tie=10.0,
    ratio=0.015,
    support_x=0.35,
    support_y=0.35,
    allowable=0.0,
    overburden=0.0,
    effective=1.0,
)


def beta1(fc):
    return max(0.65, 0.85 - 0.05 * max(0, fc - 28) / 7)


def _flex(moment, b, h, d, fc, bar, edge, beam):
    # Rectangular stress block, tension controlled. Do not clamp an impossible root.
    minimum = max(1.4, 0.25 * sqrt(fc)) * b * d / FY if beam else 0.0018 * b * h
    discriminant = d * d - 2 * moment * 1e6 / (0.9 * 0.85 * fc * b)
    if discriminant < 0:
        return None
    required = max(minimum, 0.85 * fc * b * (d - sqrt(discriminant)) / FY)
    if beam:
        number = max(2, ceil(required / BAR_AREA(bar)))
        if number * bar + (number - 1) * max(25, bar) > b - 2 * edge:
            return None
        provided = number * BAR_AREA(bar)
        layout = f"{number} Ø{bar:g}"
    else:
        spacing = 5 * floor(min(1000 * BAR_AREA(bar) / required, 3 * h, 450) / 5)
        if spacing < bar + max(25, bar):
            return None
        provided = 1000 * BAR_AREA(bar) / spacing
        layout = f"Ø{bar:g} cada {spacing} mm"
    a = provided * FY / (0.85 * fc * b)
    strain = 0.003 * (d * beta1(fc) / a - 1)
    balanced = 0.85 * beta1(fc) * fc / FY * 0.003 / (0.003 + FY / ES)
    capacity = 0.9 * provided * FY * (d - a / 2) / 1e6
    if strain < 0.005 or (beam and provided > min(0.025, 0.5 * balanced) * b * d) or capacity < moment:
        return None
    return dict(required=required, provided=provided, layout=layout, phiMn=capacity, strain=strain)


def _stirrups(v, b, d, fc, tie, bar, column=False):
    # Size two legs for the entire input shear (no Vc credit). Capacity design
    # from probable end moments, hoop anchorage and joint detailing are separate.
    av = 2 * BAR_AREA(tie)
    if v * 1000 > PHIV * 0.66 * sqrt(fc) * b * d:
        return None
    av_per_mm = max(v * 1000 / (PHIV * FY * d), 0.062 * sqrt(fc) * b / FY, 0.35 * b / FY)
    limit = min(b / 4, 100) if column else 150
    spacing = 5 * floor(min(d / 4, 6 * bar, limit, av / av_per_mm) / 5)
    if spacing < 50:
        return None
    return dict(spacing=spacing, phiVs=PHIV * av * FY * d / spacing / 1000)


def _cases(kind, b, h, length, params):
    span = params["span"] or length
    strip = kind in ("IfcBeam", "IfcSlab")
    factor = 1 if kind == "IfcSlab" else params["tributary"]
    volume = {"IfcBeam": b * h, "IfcSlab": h, "IfcColumn": b * h * length, "IfcFooting": 0.0}[kind]
    dead = params["dead"] * factor + params["fixed"] + volume * params["density"]
    live, roof, hail, rain = (params[k] * factor for k in ("live", "roof", "hail", "rain"))
    rows = []
    for label, g, w, e in combinations(dead, live, roof, hail, rain):
        n = 0 if strip else g + w * params["wind_n"] + e * params["eq_n"]
        m = (g * span**2 / 8 if strip else 0) + w * params["wind_m"] + e * params["eq_m"]
        # Both ends are checked. The gravity shear reverses at the other support.
        v = (g * span / 2 if strip else 0) + abs(w * params["wind_v"] + e * params["eq_v"])
        row = dict(case=label, gravity=g, Pu=n, Mu=m, Vu=v)
        if strip:
            row["supportMu"] = w * params["wind_m"] + e * params["eq_m"]
        rows.append(row)
    return dict(D=dead, L=live, Lr=roof, S=hail, R=rain), rows


def _strip(kind, b, h, length, p, rows, out, issues):
    beam = kind == "IfcBeam"
    span = 1000 * (p["span"] or length)
    b = 1000 * b if beam else 1000.0
    h *= 1000
    edge = p["cover"] + (p["tie"] if beam else 0)
    d = h - edge - p["bar"] / 2
    fc = p["fc"]
    if d <= 0:
        issues.append("Peralte útil insuficiente")
        return
    if 2 * edge + 2 * p["bar"] + max(25, p["bar"]) > h:
        issues.append("Espesor insuficiente para dos capas de acero")
    if beam and (b < max(250, 0.3 * h) - 1e-5 or span <= 4 * d):
        issues.append("Ancho o luz libre fuera del rango de viga")
    if h + 1e-4 < span / (16 if beam else 20):
        issues.append("Revisar espesor mínimo por deflexión")
    out["d"] = d
    out["span"] = span / 1000
    for key, sign in (("bottom", 1), ("top", -1)):
        moment = max(0, max(max(sign * r["Mu"], sign * r["supportMu"]) for r in rows))
        if not moment and not beam:
            continue
        a = _flex(moment, b, h, d, fc, p["bar"], edge, beam)
        if a is None:
            issues.append("Revisar flexión, cuantía o cabida de barras")
        else:
            out[key] = dict(a, demand=moment)
    if beam:
        ties = _stirrups(out["Vu"], b, d, fc, p["tie"], p["bar"])
        if ties is None:
            issues.append("Cortante o separación de estribos fuera del rango")
        else:
            out["ties"] = ties
    else:
        out["phiVc"] = PHIV * 0.17 * sqrt(fc) * b * d / 1000
        if out["Vu"] > out["phiVc"]:
            issues.append("Cortante unidireccional excesivo")
        out["transverseMin"] = 0.0018 * b * h


def _column_layers(b, h, p):
    cover = p["cover"] + p["tie"] + p["bar"] / 2
    if 2 * cover >= min(b, h):
        return None
    clear = max(40, 1.5 * p["bar"])
    area = BAR_AREA(p["bar"])
    needed = ceil(p["ratio"] * b * h / area)
    # Perimeter bars including shared corners, equal reinforcement on opposite faces.
    best = None
    for nx in range(2, min(32, 1 + floor((b - 2 * cover) / (clear + p["bar"]))) + 1):
        ny = max(2, ceil((needed + 4 - 2 * nx) / 2))
        n = 2 * (nx + ny) - 4
        if (h - 2 * cover) / (ny - 1) < clear + p["bar"] or n * area > 0.03 * b * h:
            continue
        score = n, abs((b - 2 * cover) / (nx - 1) - (h - 2 * cover) / (ny - 1))
        if best is None or score < best[0]:
            best = (score, nx, ny)
    if not best:
        return None
    _, nx, ny = best
    return [
        (cover + (h - 2 * cover) * i / (ny - 1), area * (nx if i in (0, ny - 1) else 2)) for i in range(ny)
    ]


def _column_moment(pu, b, h, fc, layers):
    """Conservative constant phi for tied columns. Solve P(c)=Pu by bisection."""
    lo, hi = 0.0001, 20 * h
    for _ in range(48):
        c = (lo + hi) / 2
        a = min(h, beta1(fc) * c)
        n = 0.85 * fc * b * a
        m = n * (h - a) / 2
        for y, area in layers:
            stress = max(-FY, min(FY, ES * 0.003 * (1 - y / c)))
            force = area * (stress - (0.85 * fc if y <= a else 0))
            n += force
            m += force * (h / 2 - y)
        if 0.65 * n < pu * 1000:
            lo = c
        else:
            hi = c
    return max(0, 0.65 * m / 1e6)


def _column(b, h, length, p, rows, out, issues):
    b *= 1000
    h *= 1000
    if min(b, h) < 300 - 1e-4 or min(b, h) / max(b, h) <= 0.4:
        issues.append("Dimensiones de columna fuera del rango")
    out["slenderness"] = p["effective"] * length * 1000 / (0.3 * min(b, h))
    if out["slenderness"] > 22:
        issues.append("Esbeltez · incluir efectos de segundo orden")
    layers = _column_layers(b, h, p)
    if not layers:
        issues.append("No cabe el armado perimetral dentro del 1–3 %")
        return
    area = sum(a for _, a in layers)
    fc = p["fc"]
    cap = 0.65 * 0.80 * (0.85 * fc * (b * h - area) + FY * area) / 1000
    out.update(
        phiPn=cap,
        provided=area,
        ratio=area / (b * h),
        bars=round(area / BAR_AREA(p["bar"])),
        barsAcross=round(layers[0][1] / BAR_AREA(p["bar"])),
        layers=len(layers),
    )
    if out["Pu"] > cap:
        issues.append("Exceso de compresión axial")
    if min(r["Pu"] for r in rows) < 0:
        issues.append("Tracción axial fuera del alcance")
    moments = {}
    for r in rows:
        if 0 <= r["Pu"] <= cap:
            if r["Pu"] not in moments:
                moments[r["Pu"]] = _column_moment(r["Pu"], b, h, fc, layers)
            r["phiMn"] = moments[r["Pu"]]
            if abs(r["Mu"]) > r["phiMn"]:
                issues.append("Interacción P–M excedida")
    ties = _stirrups(out["Vu"], b, h - layers[0][0], fc, p["tie"], p["bar"], True)
    if ties is None:
        issues.append("Revisar cortante de columna")
    else:
        out["ties"] = ties


def _footing(b, h, length, p, loads, out, issues):
    cx, cy = p["support_x"], p["support_y"]
    if cx >= b or cy >= length:
        issues.append("El apoyo excede la zapata")
        return
    fc = p["fc"]
    bar = p["bar"]
    d = h * 1000 - p["cover"] - 1.5 * bar
    if d < 150:
        issues.append("Peralte útil menor a 150 mm")
        return
    service = loads["D"] + loads["L"] + max(loads["Lr"], loads["S"], loads["R"])
    gross = service / (b * length) + h * p["density"] + p["overburden"]
    if gross > p["allowable"]:
        issues.append("Presión de servicio superior a la admisible")
    q = out["Pu"] / (b * length)
    phi_vc = PHIV * 0.17 * sqrt(fc) * d
    out.update(service=gross, ultimateNet=q, phiVc=phi_vc, d=d)
    for axis, l in (("x", (b - cx) / 2), ("y", (length - cy) / 2)):
        moment = q * l * l / 2
        shear = q * max(0, l - d / 1000)
        if shear > phi_vc:
            issues.append("Cortante unidireccional excesivo")
        steel = _flex(moment, 1000, h * 1000, d, fc, bar, 0, False)
        if not steel:
            issues.append("Revisar espesor o refuerzo de la zapata")
        out[axis] = dict(Mu=moment, Vu=shear, steel=steel)
    # Interior concentric column, rectangular perimeter at d/2. No moment transfer.
    x, y = cx + d / 1000, cy + d / 1000
    if x >= b or y >= length:
        issues.append("Perímetro crítico fuera de la zapata")
        return
    bo = 2 * (x + y) * 1000
    stress = min(0.17 * (1 + 2 * min(cx, cy) / max(cx, cy)), 0.083 * (2 + 40 * d / bo), 0.33) * sqrt(fc)
    out["punch"] = q * (b * length - x * y)
    out["phiPunch"] = PHIV * stress * bo * d / 1000
    if out["punch"] > out["phiPunch"]:
        issues.append("Punzonamiento excesivo")


def check(kind, dimensions, p):
    b, h, length = dimensions
    loads, rows = _cases(kind, b, h, length, p)
    issues = []
    out = dict(dimensions=list(dimensions), loads=loads, cases=rows)
    for key in ("Mu", "Pu", "Vu"):
        r = max(rows, key=lambda row: abs(row[key]) if key == "Mu" else row[key])
        out[key] = abs(r[key])
        out[key + "Case"] = r["case"]
    if kind == "IfcColumn":
        _column(b, h, length, p, rows, out, issues)
    elif kind == "IfcFooting":
        if min(r["Pu"] for r in rows) <= 0:
            issues.append("Levantamiento o carga axial nula")
        _footing(b, h, length, p, loads, out, issues)
    else:
        _strip(kind, b, h, length, p, rows, out, issues)
    out["issues"] = list(dict.fromkeys(issues))
    return out


def design(kind, dimensions, inputs):
    if kind not in KINDS or len(dimensions) != 3:
        raise ValueError("Geometría no compatible")
    b, h, length = [checked(x, "dimensiones en metros", 0.02, 200) for x in dimensions]
    if set(inputs) - DEFAULTS.keys():
        raise ValueError("Datos desconocidos")
    p = {**DEFAULTS, **inputs}
    for k, v in p.items():
        checked(v, k, -1e6 if k.startswith(("eq_", "wind_")) else 0, 1e6)
    checked(p["fc"], "f'c", 21, 55)
    checked(p["density"], "peso unitario", 20, 26)
    checked(p["cover"], "recubrimiento", 75 if kind == "IfcFooting" else 20 if kind == "IfcSlab" else 40, 300)
    checked(p["bar"], "barra", 10, 36)
    checked(p["tie"], "estribo", 10, 16)
    checked(p["effective"], "K", 0.5, 5)
    checked(p["ratio"], "cuantía", 0.00999999, 0.03000001)
    p["ratio"] = max(0.01, min(0.03, p["ratio"]))
    if kind == "IfcBeam":
        checked(p["tributary"], "ancho tributario", 0.01, 100)
    if kind in ("IfcSlab", "IfcBeam"):
        if p["eq_n"] or p["wind_n"]:
            raise ValueError("Flexión simple · no admite axial")
        if p["span"] > length + 0.001:
            raise ValueError("Luz mayor que la pieza")
    elif not p["fixed"] and not (p["tributary"] and p["dead"]):
        raise ValueError("Define carga permanente tributaria o axial adicional")
    if (
        not p["tributary"]
        and kind != "IfcSlab"
        and any(p[k] for k in ("dead", "live", "roof", "rain", "hail"))
    ):
        raise ValueError("Define el área tributaria para cargas superficiales")
    if kind == "IfcFooting":
        checked(p["allowable"], "q admisible bruta del estudio geotécnico", 1, 10000)
        for key in ("support_x", "support_y"):
            checked(p[key], "apoyo", 0.1, 20)
        if any(p[k] for k in ("eq_m", "eq_v", "wind_m", "wind_v")):
            raise ValueError("Solo zapatas con carga centrada")
    current = check(kind, (b, h, length), p)
    warnings = []
    if kind == "IfcFooting" and (p["wind_n"] or p["eq_n"]):
        warnings.append("Presión admisible contrastada solo con gravedad · revisar servicio con W y E")
    if not any(p[k] for k in ("eq_m", "eq_n", "eq_v")):
        warnings.append("Sin esfuerzos sísmicos locales E")
    if not any(p[k] for k in ("wind_m", "wind_n", "wind_v")):
        warnings.append("Sin efectos locales de viento W")
    if kind in ("IfcBeam", "IfcSlab") and not any(
        p[k] for k in ("dead", "live", "roof", "rain", "hail", "fixed")
    ):
        warnings.append("Solo peso propio como carga gravitatoria")
    scope = {
        "IfcBeam": "Biapoyada · revisar continuidad, cortante por capacidad, anclajes y nudos.",
        "IfcSlab": "Franja biapoyada de 1 m · revisar continuidad, flecha y acción bidireccional.",
        "IfcColumn": "Flexocompresión uniaxial · revisar segundo eje, confinamiento y columna fuerte.",
        "IfcFooting": "Apoyo interior centrado · revisar asentamiento, excentricidad, deslizamiento y vuelco.",
    }
    candidate = None
    if current["issues"]:
        # Recalculate self-weight at every candidate. Do not edit the actual model.
        for i in range(1, 41):
            if kind == "IfcBeam":
                dims = (max(0.25, b, 0.3 * (h + i * 0.025)), h + i * 0.025, length)
            elif kind == "IfcSlab":
                dims = (b, h + i * 0.01, length)
            elif kind == "IfcColumn":
                dims = (b + i * 0.025, h + i * 0.025, length)
            else:
                dims = (b + i * 0.05, h + i * 0.025, length + i * 0.05)
            trial = check(kind, dims, p)
            if not trial["issues"]:
                candidate = trial
                break
    return dict(
        kind=kind,
        basis=BASIS,
        scope=scope[kind],
        parameters=p,
        current=current,
        proposal=candidate,
        warnings=warnings,
    )
