"""First-order tension mesh proposal. Units m, kN, MPa and mm²/m.

Uniform mesh per host, sized from simultaneous signed actions. This is a
screening estimate for review, not verification of a reinforced section.
"""

from math import ceil, floor, pi, isfinite

import numpy as np


DIAMETERS = (8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 32)


def tension(actions, axis, sign, z):
    """Concurrent face tension including twist, in kN/m."""
    twist = abs(actions[:, 2, :] / 2 + sign * actions[:, 5, :] * 1000 / z)
    return np.maximum(0, actions[:, axis, :]) / 2 + sign * actions[:, 3 + axis, :] * 1000 / z + twist


def _option(cells, cases, labels, diameter, cover, fy, minimum, pitch):
    # Use the smaller lever arm of the two layers for both directions.
    h = 1000 * cells[0][1]["t"]
    z = h - 2 * cover - 3 * diameter
    if z - diameter < max(25, diameter):
        return None
    area = pi * diameter**2 / 4
    minimum_area = minimum * h * 1000 / 2
    groups = []
    for face, sign in (("−", 1), ("+", -1)):
        for axis in (0, 1):
            # Do not take credit for axial compression. Orthogonal tensile
            # ties carry the absolute in-plane shear on the same face.
            force = tension(cases, axis, sign, z)
            i, k = np.unravel_index(force.argmax(), force.shape)
            demand = max(0.0, float(force[i, k])) * 1000 / (0.90 * fy)
            required = max(minimum_area, demand)
            spacing = int(25 * floor(min(pitch, 2 * h, area * 1000 / required) / 25))
            if spacing < max(75, diameter + max(25, diameter)):
                return None
            idx, cell = cells[i]
            groups.append(
                dict(
                    face=face,
                    axis="UV"[axis],
                    cell=idx,
                    id=cell["id"],
                    case=labels[k],
                    actions=cases[i, :, k].tolist(),
                    demand=demand,
                    required=required,
                    minimum=minimum_area,
                    diameter=diameter,
                    spacing=spacing,
                    provided=area * 1000 / spacing,
                    lever=z,
                )
            )
    return groups


def design(model, *, hosts_allowed=None):
    """Size once per physical host after solving all basic cases."""
    combinations = {name: f for name, f in model["result"]["cases"].items() if name[0].isdigit()}
    parts = {p["name"]: p for p in model["parts"]}
    hosts = {}
    for index, cell in enumerate(model.get("shells", []), 1):
        if hosts_allowed is None or cell["name"] in hosts_allowed:
            hosts.setdefault(cell["name"], []).append((index, cell))
    output = []
    for name, cells in hosts.items():
        p = parts[name]
        wall = p["kind"] == "IfcWall"
        cover = p.get("shellCover", 40.0)
        fy = p.get("shellFy", 420.0)
        minimum = p.get("shellMinimum", 0.0025 if wall else 0.0018)
        pitch = p.get("shellSpacing", 250.0)
        if not all(
            isfinite(x) and a <= x <= b
            for x, a, b in ((cover, 20, 150), (fy, 200, 600), (minimum, 0.001, 0.05), (pitch, 75, 300))
        ):
            raise ValueError("Revisa los parámetros del armado de lámina · " + name)
        values = np.array([c["resultants"] for _, c in cells]) @ np.array(list(combinations.values())).T
        choices = [
            _option(cells, values, list(combinations), d, cover, fy, minimum, pitch) for d in DIAMETERS
        ]
        groups = min(
            (rows for rows in choices if rows), key=lambda rows: sum(r["provided"] for r in rows), default=[]
        )
        reason = (
            ""
            if groups
            else "Sin solución de doble malla. Revisa espesor, recubrimiento, demanda y separaciones."
        )
        output.append(
            dict(
                name=name,
                plane=cells[0][1].get("plane", "XY"),
                cover=cover,
                fy=fy,
                ratio=minimum,
                maxSpacing=pitch,
                groups=groups,
                pending=reason,
            )
        )
    return output


def preview(part, proposal):
    """Clip straight bar axes to physical material, including cover at cuts.

    No bends, anchorage or splice allowances. Do not use for take-off.
    """
    plane = proposal["plane"]
    u, v = ("XYZ".index(s) for s in plane)
    w = 3 - u - v
    holes = part.get("voids", []) if plane == "XY" else part.get("openings", [])
    for row in proposal["groups"]:
        k = int(row["axis"] == "V")
        longitudinal, transverse = (u, v) if k == 0 else (v, u)
        d = row["diameter"]
        margin = (proposal["cover"] + d / 2) / 1000
        layer = margin + k * d / 1000
        normal = (-1 if plane == "XZ" else 1) * (1 if row["face"] == "+" else -1)
        depth = part["center"][w] + normal * (part["size"][w] / 2 - layer)
        width, length = part["size"][transverse], part["size"][longitudinal]
        count = ceil((width - 2 * margin) * 1000 / row["spacing"])
        if count < 1 or length <= 2 * margin:
            continue
        for j in range(count + 1):
            cross = margin + j * (width - 2 * margin) / count
            spans = [(margin, length - margin)]
            for hole in holes:
                x, y, a, b = hole if k == 0 else hole[2:] + hole[:2]
                if a - margin < cross < b + margin:
                    spans = [
                        (low, h)
                        for i, r in spans
                        for low, h in ((i, min(r, x - margin)), (max(i, y + margin), r))
                        if h > low
                    ]
            for low, high in spans:
                start = list(part["lo"])
                start[longitudinal] += low
                start[transverse] += cross
                start[w] = depth
                end = start[:]
                end[longitudinal] += high - low
                yield row, start, end


def local(m, z, cells, actions, labels):
    """Strip check after the convergence gate. Areas per face in mm².

    Keep the continuous mesh. Replace interrupted bars in addition to it,
    and take no credit for a fractional mesh bar in a narrow strip.
    """
    from .frame_surface import cutouts
    from math import sqrt

    draft = next(d for d in m["result"]["surfaceSteel"] if d["name"] == z["name"])
    part = next(p for p in m["parts"] if p["name"] == z["name"])
    if draft["pending"]:
        z["detail"] = draft["pending"]
        return
    a, b, c, d = z["bounds"]
    if abs((b - a) * (d - c) - z["area"]) > 1e-8 and z["kind"] == "edge":
        z["detail"] = "Franja recortada por otro vano. Revisar continuidad."
        return
    fy, cover = draft["fy"], draft["cover"]
    u, v = ("XYZ".index(k) for k in draft["plane"])
    wall = v == 2
    h = cells[0][1]["t"] * 1000
    fc = cells[0][1]["fc"]
    # Local flags only. A strip is not the gross wall section or a coupling
    # beam shear resultant. Do not infer code compliance from a low reading.
    if wall and z["kind"] == "edge":
        if z["axis"] == "V":
            compression = -actions[:, 1, :] / h + 6000 * abs(actions[:, 4, :]) / h**2
            peak = max(0.0, float(compression.max()))
            z["compressionMPa"] = peak
            if peak >= 0.2 * fc:
                z["detail"] = (
                    f"Compresión local {peak:.2f} MPa ≥ 0,20 f'c. Verificar extremo, sección bruta y confinamiento (ACI 18.10.6)."
                )
        elif z["side"] == "Dintel":
            shear = float(np.abs(actions[:, 2, :]).max()) / h
            z["shearMPa"] = shear
            z["detail"] = (
                f"Cortante local {shear:.2f} MPa. Si hay acople, verificar Vu, luz/peralte, diagonales y confinamiento (NEC-SE-HM 5.6 y ACI 18.10.7)."
            )
    for mesh in draft["groups"]:
        axis = mesh["axis"]
        if z["axis"] and axis != z["axis"]:
            continue
        k = int(axis == "V")
        cross, along = (u, v) if k else (v, u)
        lo, hi, x, y = (a, b, c, d) if k else (c, d, a, b)
        width = (hi - lo) * 1000
        area = pi * mesh["diameter"] ** 2 / 4
        credit = max(0, floor((width - 2 * cover - mesh["diameter"]) / mesh["spacing"])) * area
        # Assume all steel passing through the void is interrupted. Share
        # between two edges only when both strips exist in the host.
        replacement = 0
        if z["kind"] == "edge":
            sides = 2 if z["paired"] else 1
            # Use the actual uniform bar pitch after rounding the number of
            # intervals and exclude the cover zone at both sides of the cut.
            margin = 2 * cover + mesh["diameter"]
            span = part["size"][cross] * 1000 - margin
            if span <= 0:
                z["detail"] = "La cara no admite el recubrimiento previsto."
                z["groups"].clear()
                return
            step = span / ceil(span / mesh["spacing"])
            interrupted = floor((1000 * z["gap"] + margin) / step) + 1
            replacement = ceil(interrupted / sides) * area
            if wall:
                replacement = max(replacement, pi * 16**2 / 4)
        sign = 1 if mesh["face"] == "−" else -1
        chosen = None
        for db in DIAMETERS:
            if wall and replacement and db < 16:
                continue
            # Check two orthogonal layers per face, using the larger bar.
            bar = max(mesh["diameter"], db)
            lever = h - 2 * cover - 3 * bar
            if lever - bar < max(25, bar):
                continue
            force = tension(actions, k, sign, lever)
            i, j = np.unravel_index(force.argmax(), force.shape)
            demand = max(0.0, float(force[i, j])) * width / (0.9 * fy)
            minimum = mesh["minimum"] * width / 1000
            required = max(replacement, max(demand, minimum) - credit)
            count = ceil(required / (pi * db**2 / 4))
            # Space for bars interleaved with the distributed mesh.
            n = count + ceil(width / mesh["spacing"])
            pitch = (width - 2 * cover - bar) / max(1, n - 1)
            if count and (pitch - bar < max(25, bar) or width <= 2 * cover + bar):
                continue
            ld = 0
            note = ""
            if count:
                # ACI 318S-14 §25.4.2.3. Normal weight, uncoated, Ktr=0.
                cb = min(cover + db / 2, pitch / 2, lever / 2)
                psi = (0.8 if db <= 19 else 1.0) * (1.3 if wall and k == 0 else 1.0)
                ld = ceil(max(300, fy * db * psi / (1.1 * sqrt(fc) * min(2.5, cb / db))))
                start = x - (ld + cover) / 1000
                end = y + (ld + cover) / 1000
                if (
                    start < part["lo"][along]
                    or end > part["hi"][along]
                    or any(
                        hole["lo"][cross] < hi
                        and hole["hi"][cross] > lo
                        and hole["lo"][along] < end
                        and hole["hi"][along] > start
                        for hole in cutouts(part)
                    )
                ):
                    note = "Revisar desarrollo, prolongación o anclaje en el encuentro."
                if abs((b - a) * (d - c) - z["area"]) > 1e-8:
                    note = "Esquina recortada. Detallar continuidad y desarrollo."
            chosen = dict(
                face=mesh["face"],
                axis=axis,
                cell=cells[i][0],
                case=labels[j],
                width=width,
                demand=demand,
                credit=credit,
                minimum=minimum,
                replacement=replacement,
                required=required,
                provided=count * pi * db**2 / 4,
                count=count,
                diameter=db if count else 0,
                ld=ld,
                note=note,
            )
            break
        if not chosen:
            z["detail"] = "Revisar espesor, ancho útil y separación libre. Sin disposición completa."
            z["groups"].clear()
            return
        z["groups"].append(chosen)
