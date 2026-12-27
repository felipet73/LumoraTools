"""Local, finite inventory of structural additions. Lengths in building axes (metres)."""

import re
from collections import Counter, defaultdict
from copy import deepcopy

from . import frame_geometry as geo, steel_ideas as ideas

KINDS = {"wall": geo.WALL, "beam": geo.BEAM, "column": geo.COLUMN}
LABEL = {"wall": "Muro de corte", "beam": "Viga secundaria", "column": "Columna"}
RISKS = {
    "wall": "Contrastar deriva y torsión. Revisar bordes, conexiones, sistema sísmico y cimentación.",
    "beam": "Redistribuir cargas de losa. Revisar gálibo, anclajes y transferencia entre vigas.",
    "column": "Acortar vanos. Verificar empotramiento, reacciones y cimentación nueva.",
}


def prism(kind, name, level, low, high):
    vertical = kind != "beam"
    return dict(
        name=name,
        kind=KINDS[kind],
        storey=level,
        support="FIXED" if vertical else "AUTO",
        distribution="AUTO",
        lo=[round(x, 5) for x in low],
        hi=[round(x, 5) for x in high],
        usage="CUSTOM",
        density=24.0,
        fc=28.0,
        fixed=0.0,
        **dict.fromkeys(geo.LOADS, 0.0),
        **(dict(wx=0.0, wy=0.0) if vertical else {}),
    )


def catalog(model, targets):
    """Find repeated midspan lines. A vertical line must touch a beam at every floor."""
    members = {p["name"]: p for p in model["parts"]}
    z0 = min(n["xyz"][2] for n in model["nodes"])
    levels = sorted({b["start"][2] for b in model["bars"] if b["axis"] != 2 and b["start"][2] > z0})
    if not 1 <= len(levels) <= 40:
        return []
    first = next(
        (p.get("storey") for p in model["parts"] if p["kind"] == geo.COLUMN and p["ends"][0] == z0), None
    )
    lines = defaultdict(lambda: defaultdict(dict))
    for b in model["bars"]:
        i = b["axis"]
        if i != 2 and b["length"] >= 2.5 and b["start"][2] > z0:
            lines[i, b["start"][i], b["end"][i]][b["start"][1 - i]][b["start"][2]] = b
    obstacles = [p for p in members.values() if p["kind"] in (*geo.VERTICAL, geo.FOOTING)]
    candidates = defaultdict(list)
    previous = {}

    def offer(kind, axis, section, span, contacts, pieces):
        if not contacts or len(pieces) + len(members) > 800:
            return
        for p in pieces:
            if any(
                all(p["lo"][k] < q["hi"][k] + 0.01 and q["lo"][k] < p["hi"][k] + 0.01 for k in range(3))
                for q in obstacles
            ):
                return
        brief = dict(
            kind=kind,
            axis="XY"[axis],
            count=len(pieces),
            levels=len(levels),
            spanMm=round(1000 * span),
            sectionMm=[round(1000 * v) for v in section],
            contacts=len(contacts),
            newSupports=len(pieces) if kind != "beam" else 0,
        )
        candidates[kind].append((brief, pieces))

    for (i, a, b), family in sorted(lines.items()):
        j, mid = 1 - i, round((a + b) / 2, 5)
        offsets = sorted(family)
        for start, end in zip(offsets, offsets[1:]) if len(offsets) > 1 else [(offsets[0], offsets[0])]:
            pair = sorted({start, end})
            if any(len(family[offset]) != len(levels) for offset in pair):
                continue
            contacts = set()
            for offset in pair:
                for bar in family[offset].values():
                    contacts.add(bar["name"])
                    contacts.update(p["slab"] for p in bar["patches"])
                    for idx in ("i", "j"):
                        contacts.update(model["nodes"][bar[idx]]["members"])
            contacts &= targets
            if not contacts:
                continue
            # A pier is continuous from the assumed support to the last loaded level.
            for kind, width, depth in (
                ("wall", 0.2, min(2.4, round((b - a) / 3, 1))),
                ("column", 0.4, 0.4),
            ):
                pieces = []
                for offset in pair:
                    lo, hi = [0, 0, z0], [0, 0, levels[-1]]
                    lo[i], hi[i] = mid - depth / 2, mid + depth / 2
                    lo[j], hi[j] = offset - width / 2, offset + width / 2
                    pieces.append(prism(kind, "", first or "Nivel 0", lo, hi))
                offer(kind, i, [width, depth], levels[-1] - z0, contacts, pieces)
                # Compare paired adjacent bays as well, so a one-sided intervention
                # is not the only option offered in a multi-span building.
                key = (kind, i, start, end, depth, round(b - a, 5))
                prior = previous.get((key, a))
                if prior:
                    near, other = prior
                    offer(
                        kind, i, [width, depth], levels[-1] - z0, near | contacts, deepcopy(other + pieces)
                    )
                previous[key, b] = contacts, pieces
            # One secondary beam at each floor, from bearing centre to bearing centre.
            if 2.5 <= end - start <= 9:
                pieces = []
                depth = min(0.75, max(0.35, round((end - start) / 12, 2)))
                for z in levels:
                    lo, hi = [0, 0, z - depth], [0, 0, z]
                    lo[i], hi[i] = mid - 0.15, mid + 0.15
                    lo[j], hi[j] = start, end
                    level = members[family[start][z]["name"]].get("storey") or "Nivel 0"
                    pieces.append(prism("beam", "", level, lo, hi))
                offer("beam", j, [0.30, depth], end - start, contacts, pieces)

    # Interleave mechanisms and directions. Slot numbers have no meaning outside this snapshot.
    result = []
    for kind, rows in candidates.items():
        rows.sort(key=lambda v: (-v[0]["contacts"], -v[0]["count"]))
        seen = set()
        ranked = []
        for item in rows:
            axis = item[0]["axis"]
            if axis not in seen:
                ranked.append(item)
                seen.add(axis)
        candidates[kind] = (ranked + [v for v in rows if v not in ranked])[:4]
    for rank in range(4):
        for kind, rows in candidates.items():
            if rank >= len(rows):
                continue
            brief, pieces = rows[rank]
            slot = len(result) + 1
            brief["slot"] = slot
            for number, p in enumerate(pieces, 1):
                stem = f"LM {LABEL[kind]} {slot:02d}-{number:02d}"
                p["name"] = stem
                suffix = 0
                while p["name"] in members:
                    suffix += 1
                    p["name"] = f"{stem}.{suffix}"
            result.append(dict(brief=brief, pieces=pieces))
    return result


def choices(rows, proposals=None):
    if proposals is None:
        proposals = [dict(slot=r["brief"]["slot"], reason=RISKS[r["brief"]["kind"]]) for r in rows[:3]]
    by_id = {row["brief"]["slot"]: row["brief"] for row in rows}
    if not rows or not isinstance(proposals, list) or not min(len(rows), 2) <= len(proposals) <= 3:
        raise ValueError("STEEL_INVALID")
    result = []
    for entry in proposals:
        if not isinstance(entry, dict) or entry.keys() != {"slot", "reason"}:
            raise ValueError("STEEL_INVALID")
        slot, reason = entry["slot"], entry["reason"]
        if (
            type(slot) != int
            or slot not in by_id
            or not isinstance(reason, str)
            or not reason.strip()
            or len(reason) > 240
            or any(not ch.isprintable() or ch in "<>" for ch in reason)
        ):
            raise ValueError("STEEL_INVALID")
        result.append(dict(strategy="layout", reason=reason, layout=by_id.pop(slot)))
    return result


def verify(base, solved, additions):
    """Splits of existing members are permitted, relocating their joints or supports isn't."""
    nodes = {n["id"]: n for n in solved["nodes"]}
    for old in base["nodes"]:
        n = nodes.get(old["id"])
        if (
            not n
            or any(n.get(k) != old.get(k) for k in ("xyz", "support", "footing"))
            or not set(old["members"]) <= set(n["members"])
        ):
            raise ValueError("Se alteraría una conexión o un apoyo existente.")
    old_names = {p["name"] for p in base["parts"]}
    if {p["name"] for p in solved["parts"]} != old_names | set(additions):
        raise ValueError("Inventario inesperado.")
    levels = {b["start"][2] for b in base["bars"] if b["axis"] != 2}
    for name in additions:
        bars = [b for b in solved["bars"] if b["name"] == name]
        if not bars:
            raise ValueError("Elemento sin eje calculable.")
        if bars[0]["axis"] == 2:
            foot = solved["nodes"][bars[0]["i"]]
            if (
                foot["support"] != "FIXED"
                or foot.get("footing")
                or {b["end"][2] for b in bars} != {z for z in levels if z > foot["xyz"][2]}
            ):
                raise ValueError("Apoyo o continuidad vertical incompatible.")
            joints = [b["j"] for b in bars]
        else:
            joints = [bars[0]["i"], bars[-1]["j"]]
        if any(not old_names.intersection(solved["nodes"][i]["members"]) for i in joints):
            raise ValueError("La pieza no conecta en todos los niveles previstos.")


def metrics(model, audit):
    return dict(
        drift=max((s["drift"] for s in audit["stability"] if s["drift"] is not None), default=None),
        dead=model["result"]["totals"][0],
        nodes=len(model["nodes"]),
        supports=sum(bool(n["support"]) for n in model["nodes"]),
    )


def evaluate(base, cages, row):
    parts = deepcopy(row["pieces"])
    data = deepcopy(base["input"])
    data["parts"] = sorted(data["parts"] + parts, key=lambda p: p["name"])
    # Starter detailing is an estimate, never an optimized design or a wall cage.
    recipes = {
        p["name"]: (
            dict(hooked=1, tie=12, pitch=100, vertical_d=20, faces=4, side=2, cross=1)
            if p["kind"] == geo.COLUMN
            else dict(
                hooked=1,
                tie=12,
                pitch=65,
                start_pitch=65,
                end_pitch=65,
                bottom_d=16,
                top_d=16,
                bottom=3,
                top=3,
            )
        )
        for p in parts
        if p["kind"] != geo.WALL
    }
    names = [p["name"] for p in parts]
    updated, new, audit = ideas.rebuild(base, cages, dict(data=data, recipes=recipes, additions=names))
    verify(base, updated, names)
    return updated, new, audit, names


def coverage(report):
    # The solver renumbers nodes and splits spans. Compare multiplicity of
    # each evaluated capacity check per original host, direction and end.
    return Counter(
        (r["host"] if "storeyZ" not in r else r["storeyZ"], re.sub(r"N[0-9]+", "N", r["item"]))
        for r in report["rows"]
        if r.get("category") and r["state"] != "REVISAR"
    )


def block(before, after):
    a, b = before["summary"], after["summary"]
    if b["unstable"] or any(end["ratio"] is None for end in after["biaxial"]):
        return "P-Delta o interacción biaxial fuera del método."
    if (
        b["biaxialEnds"] < a["biaxialEnds"]
        or b["joints"] < a["joints"]
        or b["jointCases"] < a["jointCases"]
    ):
        return "Se pierde cobertura de verificación de nudos o columnas."
    lost = coverage(before) - coverage(after)
    if lost:
        host, item = next(iter(lost))
        return f"Se pierde una verificación de capacidad en {host} · {item}."
    if b["outside"] > a["outside"]:
        return "Aumentan los controles fuera de límite."
    if a["maxBiaxial"] is not None and (
        b["maxBiaxial"] is None or b["maxBiaxial"] > a["maxBiaxial"] + 1e-8
    ):
        return "Empeora la utilización biaxial máxima o queda sin verificar."
    return ""


def describe(m):
    drift = f"{m['drift']:.3%}" if m["drift"] is not None else "sin dato"
    return f"Deriva {drift} · D {m['dead']:.1f} kN · {m['supports']} apoyos"


def notice(layout):
    a, b = layout["sectionMm"]
    text = f"{a} × {b} mm · {layout['levels']} niveles. "
    if layout["newSupports"]:
        text += f"{layout['newSupports']} bases empotradas supuestas, sin cimentación diseñada. "
    if layout["kind"] == "wall":
        return (
            text
            + "Muro equivalente centrado. Al aplicarlo, usa Hormigón armado → Muros de corte. Revisar conexiones, torsión y factores sísmicos."
        )
    return text + "Armado inicial estimado. Revisar anclajes, uniones y transferencia de cargas."
