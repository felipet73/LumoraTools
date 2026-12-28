"""Local transition from frame/shell centre lines to physical concrete sections."""

import numpy as np


def protect(parts, host, zone, lo, hi):
    """Keep floor crossings in the solid for all wall cuts, including tangent ones.
    Use the same transverse extent at such a crossing. Still vary the other faces.
    At columns, add half the beam depth along crossing beams for stress diffusion.
    """
    t = host["size"][2] if host["kind"] == "IfcSlab" else min(host["size"][:2])
    reach = max(zone["coupledMargins"]) * t
    if host["kind"] == "IfcWall":
        low, high = zone["bounds"][2:]
        for p in parts:
            if p["kind"] not in ("IfcSlab", "IfcBeam"):
                continue
            if min(high + reach, p["hi"][2]) < max(low - reach, p["lo"][2]) - 1e-8:
                continue
            if np.any(np.minimum(hi[:2], p["hi"][:2]) <= np.maximum(lo[:2], p["lo"][:2])):
                continue
            if p["lo"][2] <= low:
                lo[2] = min(lo[2], round(p["lo"][2] - t, 8))
            if p["hi"][2] >= high:
                hi[2] = max(hi[2], round(p["hi"][2] + t, 8))
        return
    inside = [p for p in parts if np.all(np.minimum(hi, p["hi"]) - np.maximum(lo, p["lo"]) > 1e-8)]
    if not any(p["kind"] == "IfcColumn" for p in inside):
        return
    allowance = np.zeros(2)
    for p in inside:
        if p["kind"] == "IfcBeam" and p["axis"] in (0, 1):
            d = p["axis"]
            allowance[d] = max(allowance[d], p["size"][2] / 2)
    lo[:2] = np.round(lo[:2] - allowance, 8)
    hi[:2] = np.round(hi[:2] + allowance, 8)


def layers(host, axes, zone, arcs, radius, extra, step, domain, parts):
    """Insert matching planes, never move an existing material or opening edge."""
    for point, sign in arcs:
        for j, d in enumerate(axes[:2]):
            extra[d].update(np.round(point[j] - sign[j] * radius * np.arange(1, 4) / 4, 10))
    z = host["lo"][2] if host["kind"] == "IfcSlab" else zone["bounds"][2]
    h = round(step / (5 if zone.get("volume") else 9), 10)
    from .frame_surface import cutouts

    edges = {x[2] for x in domain} | extra[2]
    for part in parts:
        for box in [part, *cutouts(part)]:
            edges.update((box["lo"][2], box["hi"][2]))
    if axes[1] == 2:
        edges.update(zone["bounds"][2:])
    for sign in (-1, 1):
        x = round(z + sign * h, 10)
        if domain[0][2] < x < domain[1][2] and all(abs(x - y) >= step / 12 for y in edges):
            extra[2].add(x)


def bending_factor(factor, axis, point, inner, outer):
    """C1 blend from gross elastic concrete at HEX8 to the building's EI multiplier.

    Only for a member crossing a face normal to its longitudinal axis.
    Do not increase stiffness on a bar alongside the core.
    """
    if any(point[d] < inner[0, d] - 1e-8 or point[d] > inner[1, d] + 1e-8 for d in range(3) if d != axis):
        return factor
    side = int(point[axis] >= inner[1, axis])
    start = inner[side, axis]
    gap = outer[side, axis] - start
    if abs(gap) < 1e-8:
        raise ValueError("Franja de transferencia sin longitud")
    s = (point[axis] - start) / gap
    if not 0 <= s <= 1:
        return factor
    return 1 + (factor - 1) * s * s * (3 - 2 * s)


def section_offset(p, mid):
    """Offset from the analytical line to the centroid, transverse to the bar."""
    offset = (np.array(p["lo"]) + p["hi"]) / 2 - mid
    offset[p["axis"]] = 0
    return offset


def indicators(detail, end):
    """Same final discretisation and all three cuts, never a partial envelope."""
    cuts = [detail, *detail.get("cuts", [])]
    if len(cuts) != 3 or len(detail.get("sensitivity", [])) != 6 or not detail.get("worstCut"):
        return None
    rows = [c["history"][-1] for c in cuts if c.get("history")]
    if len(rows) != 3 or any(r["divisions"] != end or not r.get("interface") for r in rows):
        return None
    return dict(
        cut=detail["worstCut"]["error"],
        jumpKN=max(r["interface"]["jump"] for r in rows),
        face=max(r["jumpControl"]["error"] for r in rows),
    )


def compare(previous, current):
    """Diagnostic only. Called only when reusing the same global solution."""
    old, new = previous.get("solid", {}), current["solid"]
    if not new.get("transition"):
        return
    comparable = (
        (new.get("volume") and old.get("joint") and not old.get("volume"))
        or (not new.get("volume") and new.get("joint") and old.get("transition") and not old.get("joint"))
        or (not new.get("joint") and not old.get("transition"))
    ) and all(
        old.get(key) == new.get(key)
        for key in ("coupled", "margins", "divisions", "radiusMm", "source", "transferKN")
    )
    for before, zone in zip(previous["zones"], current["zones"], strict=True):
        if not zone.get("transition") or not zone.get("solid"):
            continue
        d = zone["solid"]
        now = indicators(d, new["divisions"])
        if now:
            d["transition"] = dict(current=now)
            if comparable and all(before[k] == zone[k] for k in ("name", "kind", "bounds")):
                prior = indicators(before.get("solid") or {}, new["divisions"])
                if prior:
                    d["transition"]["previous"] = prior
