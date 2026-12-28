"""Displacement-driven local solids for pending shell checks. No feedback to global stiffness."""

import numpy as np

from . import frame_refine as ref, frame_hex, frame_patch, frame_transfer, frame_fillet


def step(m, boundary, zone, margin, divisions, limit):
    mesh = frame_patch.mesh(
        m,
        zone,
        margin,
        divisions,
        limit,
        radius=zone.get("radiusMm", 0) / 1000,
        surfaces=bool(zone.get("cutTest")),
    )
    locked, prescribed = boundary.impose(mesh)
    loads = boundary.loads(mesh)
    if zone.get("coupledMargins"):
        from . import frame_coupling

        U, recovery, stats = frame_coupling.solve(m, boundary, mesh, zone, loads, locked, prescribed)
    else:
        U, recovery, stats = frame_hex.solve(
            mesh["points"],
            mesh["cells"],
            mesh["sizes"],
            mesh["fc"],
            loads,
            locked,
            prescribed,
            mesh.get("mapped"),
            mesh.get("nominal"),
        )
    w = mesh["axes"][2]
    host = mesh["host"]
    t = host["size"][w]
    boxes, actions = frame_hex.sections(mesh, U, recovery, mesh["axes"], host["center"][w], t)
    factors = ref._factors(m)
    field = ref._fields(actions @ np.array(list(factors.values())).T, t)
    if mesh.get("surfaces"):
        face, transferred = frame_transfer.section(mesh, zone, U, recovery, factors)
        if zone.get("joint"):
            from . import frame_equilibrated

            pairs = list(frame_transfer.faces(mesh, zone))
            if not pairs:
                raise ValueError("Sin interfaz para recuperar tensiones equilibradas")
            stats["joints"] = mesh["joints"]
            stats["equilibrated"], mesh["balanced"] = frame_equilibrated.recover(
                mesh, pairs, U, recovery, factors, loads
            )
        if zone.get("volume"):
            from . import frame_border, frame_volume

            stats["junction"] = frame_volume.describe(mesh)
            if "replay" in mesh:
                _, alternate = frame_equilibrated.recover(
                    mesh, pairs, mesh.pop("replay"), recovery, factors, loads
                )
                frame_border.finish(mesh, factors, m["result"]["refinement"]["percent"]/100,
                                    zone["transferKN"], alternate)
            stats["border"] = mesh.get("border", dict(passed=False, reason="Sin comparación de borde"))
        mesh["force"] = transferred
        stats.update(
            interface=face,
            spread=mesh.get("spread", 0),
            lo=mesh["points"].min(axis=0).tolist(),
            hi=mesh["points"].max(axis=0).tolist(),
        )
    if zone.get("transition"):
        z = host["lo"][2] if host["kind"] == "IfcSlab" else zone["bounds"][2]
        line = mesh["lines"][2]
        index = int(np.argmin(abs(line - z)))
        if not 0 < index < len(line) - 1 or abs(line[index] - z) > 1e-8:
            raise ValueError("No se pudo localizar la cara de transmisión")
        stats["layersMm"] = (1000 * np.diff(line[index-1:index+2])).round(5).tolist()
    areas = boxes[:, 2] * boxes[:, 3]
    if "polygons" in mesh:
        polys = mesh["polygons"]
        areas = frame_fillet.overlap(polys, zone["bounds"])
        touched = areas > 1e-12
        areas, boxes, field, mesh["polygons"] = (
            areas[touched],
            boxes[touched],
            field[touched],
            polys[touched],
        )
        stats.update(added=mesh["added"], arcs=len(mesh["arcs"]))
        gain = 0
        for point, sign in mesh["arcs"]:
            # The new material is the square corner outside the circular void.
            d = frame_fillet.D
            w = frame_fillet.SHIFT
            arc = np.vstack((np.c_[w, d + w][::-1], np.c_[d + w, w][1:]))
            # Convex triangles from the old corner to the arc.
            xy = point + arc * sign * mesh["radius"]
            gain += frame_fillet.overlap(
                np.array([[point, p, q, point] for p, q in zip(xy, xy[1:])]), zone["bounds"]
            ).sum()
    else:
        gain = 0
    stats["area"] = float(areas.sum())
    if not np.isclose(areas.sum(), zone["area"] + gain, atol=1e-10, rtol=1e-8):
        raise ValueError("Cambió el área de la zona de control")
    if not np.isfinite(field).all():
        raise ValueError("Esfuerzos sólidos no finitos")
    mean = np.einsum("i,ijk->jk", areas / areas.sum(), field)
    sample = np.stack([mean, field.min(axis=0), field.max(axis=0)])
    stats.update(
        divisions=divisions,
        nodes=len(U),
        cells=len(mesh["cells"]),
        fixed=len(locked),
        volume=float(np.prod(mesh["sizes"], axis=1).sum() + mesh.get("added", 0)),
        sections=len(boxes),
    )
    return mesh, U, boxes, field, sample, stats


def bands(zone, boxes, field, t, polygons=None):
    """Same physical gauges on all grids. Do not use them to replace raw peaks."""
    cuts = [
        np.linspace(a, b, max(1, int(np.ceil((b - a) / t - 1e-8))) + 1)
        for a, b in np.reshape(zone["bounds"], (2, 2))
    ]
    uv = boxes[:, [0, 0, 1, 1]].copy()
    uv[:, [1, 3]] += boxes[:, 2:]
    gauges = {}
    for a, b in zip(cuts[0], cuts[0][1:]):
        for c, d in zip(cuts[1], cuts[1][1:]):
            area = (
                ref._overlap(uv, (a, b, c, d))
                if polygons is None
                else frame_fillet.overlap(polygons, (a, b, c, d))
            )
            if area.sum() > 1e-10:
                gauges[(a, b, c, d)] = (area.sum(), np.einsum("i,ijk->jk", area / area.sum(), field))
    return gauges


def gauge_change(old, new, names, tol, opts, *, geometry=False):
    # A fillet can introduce material in a formerly empty gauge. Compare
    # like-for-like by physical coordinates, never by position in a list.
    checks = []
    for key in sorted(old.keys() | new.keys()):
        if (
            key not in old
            or key not in new
            or not np.isclose(old[key][0], new[key][0], atol=1e-10, rtol=1e-8)
        ):
            if geometry:
                continue
            raise ValueError("Cambió la superficie neta de una banda")
        checks.append(
            dict(
                bounds=[float(x) for x in key],
                **ref._difference(old[key][1][None], new[key][1][None], names, tol, opts),
            )
        )
    return max(checks, key=lambda e: e["error"], default=None)


def movement(mesh, U, last, V, opts, tol):
    """Compare at all previous nodes, even with non-nested subdivisions."""
    old = last.get("nominal", last["points"])
    shape = [len(a) for a in mesh["lines"]]
    lookup = np.full(shape, -1, dtype=int)
    lookup[
        tuple(
            np.searchsorted(line, mesh.get("nominal", mesh["points"])[:, i])
            for i, line in enumerate(mesh["lines"])
        )
    ] = np.arange(len(U))
    start = np.array(
        [
            np.searchsorted(line, old[:, i]).clip(1, len(line) - 1) - 1
            for i, line in enumerate(mesh["lines"])
        ]
    ).T
    r = np.array(
        [
            (old[:, i] - line[start[:, i]]) / np.diff(line)[start[:, i]]
            for i, line in enumerate(mesh["lines"])
        ]
    ).T
    interpolated = np.zeros_like(V)
    for bit in frame_hex.BITS:
        ids = lookup[tuple((start + bit).T)]
        weight = np.prod(np.where(bit, r, 1 - r), axis=1)
        if (weight[ids < 0] > 1e-8).any():
            raise ValueError("El sólido cambió de contorno")
        interpolated += U[ids] * weight[:, None, None]
    norm = np.maximum(abs(V), abs(interpolated)).max(axis=(0, 1))
    return float(
        np.max(abs(interpolated - V).max(axis=(0, 1)) / np.maximum(norm, opts["mm"] * 0.001 / tol))
    )


def compare(m, zone, margin, levels, limit, boundary, progress=None, observations=None):
    opts = m["result"]["refinement"]
    tol = opts["percent"] / 100
    names = list(ref._factors(m))
    history = []
    passes = mean_passes = band_passes = 0
    reason = ""
    marker = None
    prism = None
    previous = V = old = old_gauges = None
    for level in levels:
        if progress:
            progress()
        try:
            grid, U, boxes, field, sample, stats = step(m, boundary, zone, margin, level, limit)
            t = grid["host"]["size"][grid["axes"][2]]
            gauges = bands(zone, boxes, field, t, grid.get("polygons"))
            force = grid.get("force")
            floor = zone.get("transferKN", 0.5)
            if zone.get("cutTest") and zone["kind"] == "support" and force is None:
                raise ValueError("Apoyo sin superficie de transmisión recuperable")
            if history and (force is None) != (previous.get("force") is None):
                raise ValueError("Cambió la superficie de transmisión")
            if force is not None:
                stats["jumpControl"] = frame_transfer.difference(force[:1], force[1:], names, tol, floor)
                if history and not np.isclose(
                    history[-1]["interface"]["area"], stats["interface"]["area"], atol=1e-10
                ):
                    raise ValueError("Cambió el área de transmisión")
            if history:
                if (
                    stats["cells"] <= history[-1]["cells"]
                    or stats["sections"] <= history[-1]["sections"]
                    or abs(stats["volume"] - history[0]["volume"]) > 1e-8 * stats["volume"]
                    or not np.allclose(stats["loads"], history[0]["loads"], atol=1e-7, rtol=1e-8)
                ):
                    raise ValueError("Sin subdivisión efectiva o cambio de cargas y volumen")
                delta = movement(grid, U, previous, V, opts, tol)
                control = ref._difference(old, sample, names, tol, opts)
                mean = ref._difference(old[:1], sample[:1], names, tol, opts)
                gauge = gauge_change(old_gauges, gauges, names, tol, opts)
                if gauge is None:
                    raise ValueError("Sin bandas comunes")
                transfer = frame_transfer.difference(previous.get("force"), force, names, tol, floor)
                if transfer:
                    stats["transfer"] = transfer
                if zone.get("joint"):
                    stats["balancedTransfer"] = frame_transfer.difference(
                        previous["balanced"], grid["balanced"], names, tol, floor
                    )
                stats.update(translation=delta, control=control, mean=mean, gauge=gauge)
                mean_passes = mean_passes + 1 if max(delta, mean["error"]) <= tol else 0
                band_passes = band_passes + 1 if max(delta, gauge["error"]) <= tol else 0
                passes = (
                    passes + 1
                    if max(
                        delta,
                        mean["error"],
                        gauge["error"],
                        control["error"],
                        (transfer or {}).get("error", 0),
                        stats.get("jumpControl", {}).get("error", 0),
                        stats.get("balancedTransfer", {}).get("error", 0),
                    )
                    <= tol
                    else 0
                )
                marker = prism = None
                if control["metric"] != "Media":
                    values = field[:, ref.FIELDS.index(control["field"]), names.index(control["case"])]
                    j = values.argmax() if control["metric"] == "Máximo" else values.argmin()
                    marker = boxes[j].tolist()
                    if "polygons" in grid:
                        prism = grid["polygons"][j].tolist()
            if observations is not None:
                observations[level] = (sample, gauges, force, grid.get("balanced"))
        except (ValueError, np.linalg.LinAlgError, MemoryError, FloatingPointError) as exc:
            reason = str(exc) or "Memoria insuficiente para el sólido"
            break
        previous, V, old, old_gauges = grid, U, sample, gauges
        history.append(stats)
    return dict(
        history=history,
        passes=0 if reason else passes,
        meanPasses=mean_passes,
        bandPasses=band_passes,
        reason=reason,
        marker=marker,
        prism=prism,
    )


def variant(zone, settings, choice):
    base = zone["solid"]
    if choice == "SHARP" and base.get("sharp"):
        return dict(zone, solid=base["sharp"], radiusMm=0), settings
    if choice in ("MID", "FAR") and base.get("cuts"):
        record = base["cuts"][int(choice == "FAR")]
        return dict(zone, solid=record), dict(settings, margin=record["margin"])
    return zone, settings


def recreate(m, zone, settings):
    last = zone["solid"]["history"][-1]
    return frame_patch.mesh(
        m,
        zone,
        settings["margin"],
        last["divisions"],
        settings["limit"],
        radius=zone.get("radiusMm", 0) / 1000,
        surfaces=bool(zone.get("cutTest")),
    )


def interface_geometry(m, zone, settings):
    if not zone["solid"]["history"] or not zone["solid"]["history"][-1].get("interface"):
        return []
    grid = recreate(m, zone, settings)
    return [
        grid["points"][i]
        for _, _, ids in frame_transfer.faces(grid, zone)
        for i in ids[[0, 1, 2, 0, 2, 3]]
    ]


def contrast(a, b, m, floor, *, geometry=False):
    names = list(ref._factors(m))
    opts = m["result"]["refinement"]
    tol = opts["percent"] / 100
    return dict(
        control=ref._difference(a[0], b[0], names, tol, opts),
        mean=ref._difference(a[0][:1], b[0][:1], names, tol, opts),
        gauge=gauge_change(a[1], b[1], names, tol, opts, geometry=geometry),
        transfer=frame_transfer.difference(a[2], b[2], names, tol, floor),
        balancedTransfer=frame_transfer.difference(a[3], b[3], names, tol, floor) if len(a)>3 else None,
    )


def sweep(m, z, margins, levels, limit, boundary, advance, source):
    from itertools import combinations

    opts = m["result"]["refinement"]
    tol = opts["percent"] / 100
    details = []
    records = []
    for i, margin in enumerate(margins):
        obs = {}
        result = compare(m, z, margin, levels if not i else levels[-3:], limit, boundary, advance, obs)
        result["margin"] = margin
        records.append(obs)
        details.append(result)
    first = details[0]
    first["cuts"] = details[1:]
    first["meshPasses"] = first["passes"]
    first["sensitivity"] = []
    messages = []
    for i, j in combinations(range(3), 2):
        a, b = details[i], details[j]
        if a["history"] and b["history"]:
            x, y = a["history"][-1], b["history"][-1]
            if not np.isclose(
                (x.get("interface") or {}).get("area", 0),
                (y.get("interface") or {}).get("area", 0),
                atol=1e-10,
                rtol=1e-8,
            ):
                messages.append("Cambió la superficie de transmisión entre cortes")
            if z.get("coupledMargins") and (
                x["coupling"]["outer"] != y["coupling"]["outer"]
                or not np.allclose(x["loads"], y["loads"], atol=1e-7, rtol=1e-8)
            ):
                messages.append("Cambió la carga o el contorno exterior del conjunto")
            if np.allclose(x["lo"] + x["hi"], y["lo"] + y["hi"], rtol=0, atol=1e-8):
                messages.append("Dos márgenes repiten el mismo dominio físico")
        for level in levels[-2:]:
            if level not in records[i] or level not in records[j]:
                continue
            try:
                diff = contrast(records[i][level], records[j][level], m, z["transferKN"])
                first["sensitivity"].append(
                    dict(start=margins[i], end=margins[j], divisions=level, **diff)
                )
            except ValueError as exc:
                messages.append(str(exc))
    if any(c["passes"] < 2 for c in details):
        messages.append("Malla o interfaz sin dos pasos estables en todos los cortes")
    if any(c["reason"] for c in details[1:]):
        messages.extend(c["reason"] for c in details[1:] if c["reason"])
    if len(first["sensitivity"]) != 6:
        messages.append("Comparación de cortes incompleta")
    if first["sensitivity"]:
        first["worstCut"] = max(
            (
                dict(measure=key, start=r["start"], end=r["end"], divisions=r["divisions"], **r[key])
                for r in first["sensitivity"]
                for key in ("control", "mean", "gauge", "transfer", "balancedTransfer")
                if r.get(key)
            ),
            key=lambda v: v["error"],
        )
        if first["worstCut"]["error"] > tol:
            messages.append("Los resultados dependen del corte")
    if z["radiusMm"] and any(row.get("arcs") for row in first["history"]):
        sharp = {}
        reference = compare(
            m, dict(z, radiusMm=0), margins[0], levels[-3:], limit, boundary, advance, sharp
        )
        first["sharp"] = reference
        if levels[-1] in sharp and levels[-1] in records[0]:
            try:
                first["radiusEffect"] = contrast(
                    sharp[levels[-1]], records[0][levels[-1]], m, z["transferKN"], geometry=True
                )
            except ValueError as exc:
                messages.append(str(exc))
        else:
            messages.append("Falta el contraste con arista recta")
    if z.get("volume"):
        checks = [row["border"] for c in details for row in c["history"]]
        first["borderVerified"] = bool(len(checks) == len(levels)+6 and all(r["passed"] for r in checks))
        if not first["borderVerified"]:
            messages.extend(r["reason"] for r in checks if not r["passed"])
            messages.append("Verificación de borde pendiente")
    if not source:
        messages.append("Hipótesis pendiente de detalle de obra")
    first["reason"] = " · ".join(dict.fromkeys(x for x in [first["reason"], *messages] if x))
    if first["reason"]:
        first["passes"] = 0
    return first


def verify(m, settings, progress):
    """Attach diagnostics before the host design gate. Only called on a new result."""
    margin, end = settings["margin"], settings["divisions"]
    if not 1 <= margin <= 3 or not isinstance(end, int) or not 4 <= end <= 8:
        raise ValueError("Revisa el margen y las divisiones del sólido")
    study = m["result"]["refinement"]
    targets = [z for z in study["zones"] if z.pop("checkSolid", False)]
    boundary = frame_patch.Boundary(m)
    levels = range(2, end + 1)
    limit = min(study["limit"], 32000)
    span = settings.get("cutSpan", 0)
    radius = settings.get("radiusMm", 0)
    source = settings.get("source", "").strip()
    floor = settings.get("transferKN", 0.5)
    if not (
        np.isfinite([span, radius, floor]).all()
        and 0 <= radius <= 1000
        and 0.001 <= floor <= 2
        and (span == 0 or 0.2 <= span <= 3 - margin)
    ):
        raise ValueError("Revisa el radio, el intervalo de cortes y la tolerancia de transferencia")
    if not span and (radius or any(z.get("cutTest") for z in targets)):
        raise ValueError("Mantén activa la comprobación de cortes")
    margins = [margin, margin + span / 2, margin + span]
    count = len(targets) * (len(levels) + (9 if span and radius else 6 if span else 0))
    counter = 0

    def advance():
        nonlocal counter
        counter += 1
        if progress:
            progress(study["limit"] * (1 + counter / count))

    blocked = set()
    for z in targets:
        z.pop("coupledMargins", None)
        z.pop("transition", None)
        z.pop("joint", None)
        z.pop("volume", None)
        if span:
            if settings.get("coupled"):
                z["coupledMargins"] = margins
                if settings.get("transition") and (
                    z["kind"] == "support" or any(
                        p["name"] == z["name"] and p["kind"] == "IfcWall" for p in m["parts"]
                    )
                ):
                    z["transition"] = True
                    if settings.get("joint") and z["kind"] in ("corner","support"):
                        z["joint"] = True
                        if settings.get("volume"):
                            from . import frame_border

                            z["volume"] = True
                            if not hasattr(boundary, "external"):
                                boundary.external = frame_border.reference(m)
            z.update(cutTest=True, radiusMm=radius, transferKN=floor)
            detail = sweep(m, z, margins, levels, limit, boundary, advance, source)
        else:
            detail = compare(m, z, margin, levels, limit, boundary, advance)
        z["solid"] = detail
        if detail["passes"] < 2:
            blocked.add(z["name"])
    study["stable"] = sorted(set(study["stable"]) - blocked)
    pending = sum(z["solid"]["passes"] < 2 for z in targets)
    study["solid"] = dict(
        margin=margin,
        divisions=end,
        limit=limit,
        count=len(targets),
        pending=pending,
        means=sum(z["solid"]["meanPasses"] >= 2 for z in targets),
        bands=sum(z["solid"]["bandPasses"] >= 2 for z in targets),
    )
    if span:
        study["solid"].update(
            margins=margins,
            coupled=bool(settings.get("coupled")),
            transition=bool(settings.get("coupled") and settings.get("transition")),
            transitions=sum(bool(z.get("transition")) for z in targets),
            volume=any(z.get("volume") for z in targets),
            borders=sum(z["solid"].get("borderVerified", False) for z in targets),
            joint=any(z.get("joint") for z in targets),
            radiusMm=radius,
            source=source,
            transferKN=floor,
            independent=sum(
                len(z["solid"]["sensitivity"]) == 6
                and z["solid"]["worstCut"]["error"] <= study["percent"] / 100
                for z in targets
            ),
        )
    if pending:
        m["warnings"].append(
            f"Sólidos · {pending} de {len(targets)} pendientes. Revisar extremos y cortes antes del armado."
        )


def outline(m, zone, settings):
    """Boundary wireframe of the last solved brick grid and peak section prism."""
    local = zone["solid"]
    if not local["history"]:
        return [], []
    grid = recreate(m, zone, settings)
    # Opposite faces have the same ordering for all axis-aligned bricks.
    cells = grid["cells"]
    rim = set()
    for d in range(3):
        faces = np.vstack([cells[:, frame_hex.BITS[:, d] == side] for side in range(2)])
        unique, counts = np.unique(faces, axis=0, return_counts=True)
        for a, b, c, e in unique[counts == 1]:
            rim.update(((a, b), (a, c), (b, e), (c, e)))
    frame = [grid["points"][i] for edge in sorted(rim) for i in edge]
    marker = []
    if local["marker"]:
        x, y, dx, dy = local["marker"]
        u, v, w = grid["axes"]
        corners = np.empty((8, 3))
        corners[:, u] = x + dx * frame_hex.BITS[:, u]
        corners[:, v] = y + dy * frame_hex.BITS[:, v]
        corners[:, w] = grid["host"]["lo"][w] + grid["host"]["size"][w] * frame_hex.BITS[:, w]
        if local.get("prism"):
            polygon = np.array(local["prism"])
            corners[:, [u, v]] = polygon[
                np.array([0, 1, 3, 2])[2 * frame_hex.BITS[:, u] + frame_hex.BITS[:, v]]
            ]
        marker = [corners[i] for a in range(8) for d in (1, 2, 4) if not a & d for i in (a, a + d)]
    return frame, marker
