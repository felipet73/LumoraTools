"""Confinement trial for the cap/pile D-region. Geometry in mm, actions in kN.
A closed centreline is a fabrication assumption, never proof of seismic closure.
"""

from math import ceil, cos, pi, sqrt
import numpy as np

from . import metal_shaft_ties as ties
from . import metal_layout_steel as steel, metal_layout_clash as clash

GOALS = {"LIGHT": "Menor masa", "FEWER": "Menos cercos", "DENSE": "Menor separación"}
DEFAULTS = {"ECONOMY": "LIGHT", "COMPACT": "FEWER", "RESERVE": "DENSE"}


def validate(g):
    values = g.get("shaft")
    if (
        not isinstance(values, list)
        or len(values) != len(g["piles"])
        or any(v not in tuple(GOALS) for v in values)
    ):
        raise ValueError("Se requiere un objetivo de confinamiento por pilote.")


def hoop(owner, center, number, z, db, radius, zone):
    angles = np.linspace(0, 2 * pi, 65)
    pts = np.column_stack((np.cos(angles), np.sin(angles))) * radius + center
    length = 2 * pi * radius
    return dict(
        id=f"F{owner.split()[-1]}-{number}",
        kind="LINK",
        owner=owner,
        zone=zone,
        db=db,
        points=np.column_stack((pts, np.full(len(angles), z))).tolist(),
        ringCenter=list(center),
        radius=radius,
        pad=radius * (1 - cos(pi / 64)),
        lengthMM=length,
        kg=length * steel.area(db) * steel.DENSITY,
        conflict=False,
    )


def continuous(r, row, rods, vertical, fc, cover):
    """One straight bar through the joint. Never count two touching pieces as continuous."""
    head = row["origin"][2]
    center = np.array(row["origin"][:2])
    a = r["assumptions"]
    result = []
    for b in rods:
        pts = np.asarray(b["points"])
        if (
            pts.shape != (2, 3)
            or not np.isfinite(pts).all()
            or np.linalg.norm(pts[0, :2] - pts[1, :2]) > 1e-6
            or not pts[0, 2] < head < pts[1, 2]
        ):
            raise ValueError(row["name"] + " · arranque discontinuo en la junta.")
        d = b["db"]
        xy = pts[0, :2]
        cap = r["layout"]["cap"]
        edge = min(
            r["pileD"] / 2 - np.linalg.norm(xy - center), np.min(np.array(cap[2:4]) / 2 - abs(xy - cap[:2]))
        )
        # Include other starters and pedestal bars, even at the junction.
        distances = np.linalg.norm(vertical - xy, axis=1)
        cb = min(edge, np.partition(distances, 1)[1] / 2)
        if cb <= 0 or edge < cover + d / 2 - 1e-6 or pts[1, 2] > -cover:
            raise ValueError(row["name"] + " · recubrimiento o separación insuficiente.")
        cap_ld = steel.development(d, a["fyMPa"], a["fcMPa"], cb)
        ld = max(cap_ld, steel.development(d, a["fyMPa"], fc, cb))
        result.append(
            dict(
                id=b["id"],
                db=d,
                cbMM=float(cb),
                capMM=float(pts[1, 2] - head),
                oldMM=float(head - pts[0, 2]),
                capLdMM=cap_ld,
                ldMM=ld,
            )
        )
    return result


def spacing(diameter, outside, fc, fy, axial, split, count, pitch, db):
    """Circular core screen, plus a separate splitting tie steel allowance.
    Use the entire axial demand, without increasing nodal compressive strength.
    """
    core = steel.area(outside)
    rho = max(
        0.12 * fc / fy,
        0.45 * (steel.area(diameter) / core - 1) * fc / fy,
        0.35 * max(1, fc / 175 + 0.6) * axial * 1000 / (fy * core),
    )
    confinement = rho * outside * pitch / 4
    burst = split * 1000 / (0.75 * fy * 2 * count)
    return (confinement + burst) / steel.area(db)


def select_ring(diameter, cover, envelope, span, limit, fc, fy, axial, split, mode):
    outside = diameter - 2 * cover
    choices = []
    for d in (10, 12, 14, 16, 18, 20, 22, 25, 28, 32):
        radius = (outside - d) / 2
        if radius - d / 2 < envelope - 1e-6 or radius < 4 * d:
            continue
        # Keep the first and last centre lines half a pitch from the ends.
        for n in range(
            ceil(span / limit), int(span / (d + max(d, 27) + 2 * radius * (1 - cos(pi / 64)))) + 1
        ):
            pitch = span / n
            effective = max(1, min(n, int(diameter / pitch)))
            dc = spacing(diameter, outside, fc, fy, axial, split, effective, pitch, d)
            mass = radius * n * steel.area(d)
            goal = {"LIGHT": (mass, dc), "FEWER": (n, mass), "DENSE": (pitch, mass)}[mode]
            choices.append(((dc > 1, max(0, dc - 1), *goal), d, radius, n, pitch, dc, effective))
    if not choices:
        raise ValueError("No caben cercos de fuste con el recubrimiento y el paso exigidos.")
    return min(choices)[1:]


def corner_cover(diameter, radius, z, db):
    # Distance to the exposed underside at the re-entrant cap/shaft corner.
    inside = diameter / 2 - radius
    return np.hypot(max(0, inside), z) - db / 2 if z > 0 else inside - db / 2


def transition(
    owner, xy, head, low, top, cap, cover, envelope, limit, diameter, fc, fy, axial, split, active, nearby
):
    """Place additional closed hoops either side of the bottom mesh. Check actual sweeps."""
    if top - low <= limit:
        return [], top - low, 0.0
    rad_max = min(np.array(cap[2:4]) / 2 - abs(np.subtract(xy, cap[:2]))) - cover
    # A constrained search, not permission to skip a blocked interval.
    levels = ceil((top - low) / limit) - 1
    if levels > 6:
        raise ValueError(owner + " · transición extensa, revisar la posición de los cercos de cabeza.")
    # Mesh and first cage clearances are verified again in the global clash audit.
    choices = []
    for d in (12, 16, 20, 22, 25, 28, 32):
        for radius in (diameter / 2 - cover - d / 2, diameter / 2 - 30, diameter / 2, diameter / 2 + 40):
            if radius - d / 2 <= envelope + 2 or radius + d / 2 > rad_max:
                continue
            for num in range(levels, levels + 2):
                positions = np.linspace(low, top, num + 2)[1:-1]
                trials = [positions + u for u in (0, -6, 6, -12, 12, -18, 18)]
                if num == 2:
                    mesh = [z for z, _ in nearby[0] if low < z < top]
                    if mesh:
                        trials.extend(
                            np.array([min(mesh) - a, max(mesh) + b])
                            for a in (34, 39, 44, 49)
                            for b in (27, 28, 32, 36, 40)
                        )
                for z in trials:
                    gaps = np.diff([low, *z, top])
                    if min(gaps) < d + 28 or max(gaps) > limit + 1e-6:
                        continue
                    dc = spacing(
                        diameter,
                        min(diameter - 2 * cover, 2 * radius + d),
                        fc,
                        fy,
                        axial,
                        split,
                        active,
                        max(gaps),
                        d,
                    )
                    choices.append(
                        ((dc > 1, max(0, dc - 1), d * d * radius * num, dc), radius, d, z, max(gaps), dc)
                    )
    for _, radius, d, positions, gap, dc in sorted(choices, key=lambda x: x[0]):
        # The lowest hoop can be drawn inwards while the upper hoop must
        # clear the existing hook tails. Keep the same conservative core.
        radii = [
            radius
            if corner_cover(diameter, radius, z, d) >= cover
            else max(diameter / 2 - cover - d / 2, envelope + d / 2 + 2.5)
            for z in positions
        ]
        if any(
            corner_cover(diameter, r, z, d) < cover or r + d / 2 > rad_max or z + d / 2 > cap[4] - cover
            for r, z in zip(radii, positions)
        ):
            continue
        rings = [
            hoop(owner, xy, f"N{j + 1}", head + z, d, r, "NODE")
            for j, (z, r) in enumerate(zip(positions, radii))
        ]
        # Cheap vertical rejection before testing the mesh and laps.
        if any(abs(z - zm) < (d + dm) / 2 for z in positions for zm, dm in nearby[0]):
            continue
        if not clash.audit(rings + nearby[1], [], []):
            return rings, float(gap), float(dc)
    raise ValueError(owner + " · no hay paso libre entre cabeza y fuste.")


def design(r, piles, bars, reactions, cases):
    g = r["layout"]
    a = r["assumptions"]
    cover, fy = max(75, a["coverMM"]), min(420, a["fyMPa"])
    diameter, length = r["pileD"], r["pileLength"]
    vertical = steel.verticals(bars)[:, :2]
    rows, links, details = [], [], {}
    proof = r["seismic"]["proof"]
    for i, row in enumerate(piles):
        owner = row["name"]
        xy, head = row["origin"][:2], row["origin"][2]
        mode = g["shaft"][i] if "shaft" in g else DEFAULTS[g["pathway"][i]]
        source = proof["piles"][i]
        documented = source.get("pileFcMPa") if proof["attached"] and not proof["stale"] else None
        fc = documented or a["fcMPa"]
        rods = [b for b in bars if b["owner"] == owner and b["kind"] == "START"]
        if len(rods) < 2 or {b["id"] for b in rods} != set(row["ids"]):
            raise ValueError(owner + " · falta continuidad de la sección calculada.")
        schedule = continuous(r, row, rods, vertical, fc, cover)
        ld = max(b["ldMM"] for b in schedule)
        zone = max(2 * diameter, ld, max(b["oldMM"] for b in schedule))
        available = length - cover if length else zone
        if available < max(b["oldMM"] for b in schedule):
            raise ValueError(owner + " · el fuste no contiene los arranques de partida.")
        span = min(zone, available)
        # Continue the same centre lines. Unknown length draws only a conditional head zone.
        extra = 0
        for b in schedule:
            b["endZ"] = head - available
            extra += (available - b["oldMM"]) * steel.area(b["db"]) * steel.DENSITY
            details[b["id"]] = b
        envelope = max(np.linalg.norm(np.subtract(b["points"][0][:2], xy)) + b["db"] / 2 for b in rods)
        limit = min(100, 6 * min(b["db"] for b in rods), diameter / 4)
        load = reactions[:, i]
        axial = float(max(0, load[:, 2].max()))
        split = float(abs(load[:, 2]).max()) / 4
        d, radius, n, pitch, dc, active = select_ring(
            diameter, cover, envelope, span, limit, fc, fy, axial, split, mode
        )
        rings = [hoop(owner, xy, j + 1, head - (j + 0.5) * pitch, d, radius, "SHAFT") for j in range(n)]
        # A large confinement hoop alone need not touch the outer longitudinal
        # cage. Insert a concentric restraint where it fits, without adding its
        # area to the confinement or splitting resistance.
        gap_to_rods = radius - d / 2 - envelope
        restraint_db = 12 if max(b["db"] for b in rods) <= 32 else 16
        inner_radius = envelope + restraint_db / 2
        restraint = []
        if (
            gap_to_rods >= restraint_db + max(d, 27) + (radius + inner_radius) * (1 - cos(pi / 64))
            and pitch >= restraint_db + 27 + 2 * inner_radius * (1 - cos(pi / 64))
            and inner_radius >= 4 * restraint_db
        ):
            restraint = [
                hoop(
                    owner, xy, f"R{j + 1}", head - (j + 0.5) * pitch, restraint_db, inner_radius, "RESTRAINT"
                )
                for j in range(n)
            ]
        contact_radius = envelope if restraint else radius - d / 2
        touched = 0
        for b in rods:
            clearance = contact_radius - np.linalg.norm(np.subtract(b["points"][0][:2], xy)) - b["db"] / 2
            details[b["id"]]["lateralGapMM"] = max(0.0, float(clearance))
            touched += int(abs(clearance) <= 1e-6)
        interior = ties.design(rods, details, xy, head, pitch, n, (restraint or rings)[0], mode)
        returns = ties.closures(restraint, rings[0], rods, interior, pitch)
        if returns:
            for b in rods:
                detail = details[b["id"]]
                detail["returnSeat"] = detail["lateralGapMM"] <= 1e-6
                detail["lateralGapMM"] += returns[0]["playMM"]
        captured = sum("tiePlayMM" in details[b["id"]] for b in rods)
        unrestrained = len(rods) - touched - captured
        rings.extend(returns or restraint)
        rings.extend(interior)
        upper = [b for b in bars if b["owner"] == owner and b.get("nodeBand") == "PILE"]
        if not upper:
            raise ValueError(owner + " · falta la jaula nodal en el encepado.")
        top = (
            min(np.mean([min(v[2] for v in b["points"]), max(v[2] for v in b["points"])]) for b in upper)
            - head
        )
        nearby = [(b["points"][0][2] - head, b["db"]) for b in bars if b["kind"] in ("MX", "MY")]
        bridge, gap, bridge_dc = transition(
            owner,
            xy,
            head,
            -pitch / 2,
            top,
            g["cap"],
            cover,
            envelope,
            limit,
            diameter,
            max(fc, a["fcMPa"]),
            fy,
            axial,
            split,
            active,
            (set(nearby), upper[:3]),
        )
        # Net confined footprint at the joint. No increase for confinement. Keep evidence limits.
        net = steel.area(2 * radius + d) - row["areaMM2"]
        node = source["node"]
        for value in (node.get("areaMM2"), (node.get("computed") or {}).get("areaMM2")):
            if value is not None:
                net = min(net, value - row["areaMM2"])
        if net <= 0:
            raise ValueError(owner + " · no queda área nodal neta.")
        resultant = np.linalg.norm(load, axis=1)
        index = int(resultant.argmax())
        face_kn = 0.75 * 0.85 * 0.60 * min(fc, a["fcMPa"]) * net / 1000
        face = resultant[index] / face_kn
        # This conservative resultant check is not a compression credit under uplift.
        cap_ratio = max(b["capLdMM"] / b["capMM"] for b in schedule)
        dev = max(cap_ratio, ld / available)
        before = max(b["ldMM"] / b["oldMM"] for b in schedule)
        proof_length = source.get("availableMM") if documented else None
        issues = []
        if not length:
            issues.append("Longitud del pilote sin definir")
        if not documented:
            issues.append("Falta resistencia documentada del fuste")
        if not proof_length or proof_length < ld or proof_length > available:
            issues.append("Desarrollo en fuste sin acreditar")
        if span < zone:
            issues.append("No cabe la zona de confinamiento prevista")
        if length and available > span:
            issues.append("Revisar armado bajo la zona de cabeza")
        if available + max(b["capMM"] for b in schedule) > 12000:
            issues.append("Verificar suministro continuo o proyectar empalmes")
        if unrestrained:
            issues.append(f"{unrestrained} barras sin sujeción geométrica directa en el fuste")
        if returns:
            issues.append("Verificar holgura de 0,6 mm en los retornos de la corona")
        if interior:
            issues.append("Confirmar ajuste de las trabas, tolerancias y secuencia de montaje")
        issues.append("Validar cierre de cercos, apoyo lateral y ciclos")
        link_dc = max(dc, bridge_dc, max(b["bandDC"] for b in upper))
        peak = max(link_dc, dev, face, zone / span, row["dc"])
        rows.append(
            dict(
                name=owner,
                mode=GOALS[mode],
                bars=len(rods),
                zoneMM=span,
                known=bool(length),
                modelMM=available,
                ldMM=ld,
                fcMPa=fc,
                documented=bool(documented),
                reportedMM=proof_length,
                beforeDC=before,
                developmentDC=dev,
                capDC=cap_ratio,
                diameter=d,
                count=n,
                restraint=len(restraint),
                restraintDb=restraint_db if restraint else None,
                touched=0 if returns else touched,
                crown=touched,
                captured=captured,
                loose=unrestrained,
                crossTies=len(interior),
                closures=len(returns),
                hooks=2 * (len(interior) + len(returns)),
                crossKg=sum(b["kg"] for b in interior),
                pitchMM=pitch,
                bridge=len(bridge),
                bridgeMM=gap,
                bridgeDC=bridge_dc,
                shaftDC=dc,
                hoopDC=link_dc,
                splitKN=split,
                effective=active,
                netMM2=float(net),
                faceKN=float(face_kn),
                faceDC=float(face),
                case=cases[index],
                dc=float(peak),
                issues=issues,
                extraKg=extra,
                ringKg=sum(v["kg"] for v in bridge + rings),
                ids=row["ids"] + [b["id"] for b in upper + bridge + rings],
            )
        )
        links.extend(bridge + rings)
    supports = []
    for name in g["supports"]:
        cage = r["steel"]["supports"][name]["nodeCage"]
        faces = proof["supports"][name]["nodes"]
        # Retain documented shortfalls even if the theoretical footprint is larger.
        face_dc = max(max(v.get("ratio") or 0, (v.get("stress") or {}).get("ratio") or 0) for v in faces)
        supports.append(
            dict(
                name=name,
                cageDC=cage["peak"],
                faceDC=face_dc,
                legs=cage["legs"],
                expected=cage["expected"],
                blocked=bool(cage["blocked"] or cage["legs"] != cage["expected"]),
                case=cage["case"],
                splitKN=cage["splitKN"],
                dc=max(cage["peak"], face_dc),
                ids=[
                    b["id"]
                    for b in bars
                    if b["owner"] == name and b["kind"] in ("PIN", "COLLAR", "LINK", "TIE_X", "TIE_Y")
                ],
            )
        )
    summary = dict(
        supports=[{k: v for k, v in row.items() if k != "ids"} for row in supports],
        rows=[{k: v for k, v in row.items() if k != "ids"} for row in rows],
        bars=len(details),
        rings=len(links) - sum(v["crossTies"] for v in rows),
        interior={
            key: sum(v[key] for v in rows)
            for key in ("crown", "captured", "loose", "crossTies", "closures", "hooks", "crossKg")
        },
        failed=sum(v["dc"] > 1 or v.get("blocked", False) for v in rows + supports),
        pending=len(rows),
        kg=sum(v["extraKg"] + v["ringKg"] for v in rows),
        approved=False,
    )
    return dict(rows=rows, supports=supports, bars=links, details=details, summary=summary)


def extend(b, details):
    if b["id"] not in details:
        return b
    pt, end = b["points"]
    start = [*pt[:2], details[b["id"]]["endZ"]]
    length = end[2] - start[2]
    return dict(b, points=[start, end], lengthMM=length, kg=length * steel.area(b["db"]) * steel.DENSITY)
