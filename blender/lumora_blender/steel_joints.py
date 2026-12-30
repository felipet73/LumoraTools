"""Joint detailing and finite centreline checks, in building axes and mm."""

from math import cos, sin, radians, dist, ceil, sqrt
import numpy as np
from . import reinforcement as steel, steel_checks as checks, steel_continuity as stack
from .metal_cap_ties import too_close


def segments(lines):
    # Two endpoints and diameter for each swept segment.
    return np.asarray(
        [(*a, *b, d) for d, line in lines for a, b in zip(line, line[1:]) if dist(a, b) > 1e-6], dtype=float
    ).reshape(-1, 7)


def paths(c):
    return segments((d, np.asarray(line) * 1000) for _, d, line in steel.paths(c, (1, 0)))


class Obstacles:
    def __init__(self, s):
        self.s = s
        self.lo = np.minimum(s[:, :3], s[:, 3:6]) - s[:, 6:] / 2
        self.hi = np.maximum(s[:, :3], s[:, 3:6]) + s[:, 6:] / 2

    def within(self, lo, hi):
        return Obstacles(self.s[np.all((self.hi >= lo) & (self.lo <= hi), axis=1)])

    def blocks(self, bars, clear=0):
        if not len(bars) or not len(self.s):
            return False
        if len(bars) * len(self.s) > 2000000 and len(bars) > 1:
            mid = len(bars) // 2
            return self.blocks(bars[:mid], clear) or self.blocks(bars[mid:], clear)
        a = bars[:, :3]
        b = bars[:, 3:6]
        lo = np.minimum(a, b) - bars[:, 6:] / 2 - clear
        hi = np.maximum(a, b) + bars[:, 6:] / 2 + clear
        x = (hi[:, None, 0] >= self.lo[:, 0]) & (lo[:, None, 0] <= self.hi[:, 0])
        for k in (1, 2):
            x &= (hi[:, None, k] >= self.lo[:, k]) & (lo[:, None, k] <= self.hi[:, k])
        i, j = x.nonzero()
        if not len(i):
            return False
        return bool(
            too_close(
                a[i], b[i], self.s[j, :3], self.s[j, 3:6], (bars[i, 6] + self.s[j, 6]) / 2 + clear
            ).any()
        )


def bend(c, bar, end, reach, angle=0):
    label, d, x, y = bar
    sign = 1 if end else -1
    r = (3.5 if d <= 25 else 4.5) * d
    z = (c["length"] if end else 0) + sign * (reach - d / 2 - r)
    vx, vy = sin(radians(angle)), cos(radians(angle)) * (1 if label == "Inferior" else -1)

    def point(offset, axial):
        return (x + vx * offset, y + vy * offset, z + sign * axial)

    return [point(r * (1 - cos(radians(a))), r * sin(radians(a))) for a in range(0, 91, 15)] + [
        point(r + 12 * d, r)
    ]


def global_line(c, line):
    return np.asarray(line)[:, np.argsort([c["u"], c["v"], c["axis"]])] + np.asarray(c["origin"]) * 1000


def head_size(d, settings):
    if "products" in settings:
        item = settings["products"].get(("cabeza", d))
        return dict(outer=item["exteriorMM"], thickness=item["largoMM"]) if item else None
    return dict(
        outer=settings.get("head_d", 0) or ceil(sqrt(5) * d),
        thickness=settings.get("head_t", 0) or max(12, ceil(0.75 * d)),
    )


def head_need(d, fc):
    # Geometric screening for uncoated Grade 420. Seismic qualification is separate.
    return max(150, 8 * d, 0.19 * checks.FY * d / sqrt(min(fc, 40)))


def review_head(r, label, d, size, embed, fc, count):
    ref = "ACI 25.4.4 · 18.8"
    r.bound(label + " · área neta", ref, (size["outer"] / d) ** 2 - 1, 4, " Ab", True)
    r.bound(label + " · desarrollo base", ref, embed, head_need(d, fc), minimum=True)
    r.pending(
        label + " · cabeza",
        ref,
        f"Ø{size['outer']} × {size['thickness']} mm. Verifica producto, apoyo, confinamiento y calificación sísmica.",
    )
    from .joint_catalog import device

    r.rows[-1]["device"] = device("cabeza", d, size["outer"], size["thickness"], count)


def review_sleeve(r, c, p, cut, beams, sleeve):
    _, k, start, length = cut
    d = c["options"]["vertical_d"]
    a = start - round(1000 * (p["lo"][2] - c["options"]["stack"]["base"]), 3)
    spans = checks.spans(c["length"], checks.intervals(p, 2, beams))
    title = f"Acoplador {'AB'[k]}"
    ref = "ACI 18.2.7 y 25.5.7 · NEC-SE-HM 3.4.7"
    r.check(
        title + " · zona",
        ref,
        any(x + (y - x) / 4 <= a and a + length <= y - (y - x) / 4 for x, y in spans),
        "Unión en la mitad central libre.",
    )
    r.bound(
        title + " · paso",
        stack.JOINT,
        checks.gap(c, a, a + length),
        min(100, 6 * d, c["width"] / 4, c["depth"] / 4),
    )
    need = checks.area(d) * max(1.25 * checks.FY, sleeve["fu"]) / 1000
    if sleeve["capacity"]:
        r.bound(title + " · resistencia declarada", ref, sleeve["capacity"], need, " kN", True)
    r.pending(
        title + " · tipo 2",
        ref,
        f"Ø{sleeve['outer']} × {length} mm · mínimo {need:.2f} kN con fu declarado. "
        + ("Ficha " + sleeve["ref"] + ". " if sleeve["ref"] else "Falta ficha. ")
        + "Confirmar fu, ensayos cíclicos, roscas y montaje.",
    )
    from .joint_catalog import device

    count = sum(stack.side(c, i) == k for i in range(len(c["bars"])))
    r.rows[-1]["device"] = device("acoplador", d, sleeve["outer"], length, count, sleeve["fu"])


def device_paths(c, basis):
    from .frame_geometry import world

    for label, d, pts, db in c.get("devices", ()):
        yield label, d, [world(dict(basis=basis), xyz / 1000) for xyz in global_line(c, pts)], db


def outlines(c, basis):
    """Wire cylinders in world metres so review shows the occupied diameter."""
    for label, d, (a, b), _ in device_paths(c, basis):
        axis = np.subtract(b, a)
        axis /= np.linalg.norm(axis)
        u = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
        u /= np.linalg.norm(u)
        v = np.cross(axis, u)
        circle = [d / 2000 * (cos(radians(t)) * u + sin(radians(t)) * v) for t in range(0, 360, 30)]
        for origin in (a, b):
            for x, y in zip(circle, circle[1:] + circle[:1]):
                yield label, origin + x, origin + y
        for x in circle[::3]:
            yield label, a + x, b + x


def equipment(c):
    return segments((d, global_line(c, line)) for _, d, line, _ in c.get("devices", ()))


def adjust(c, changes):
    # Shift complete hoop sets, never a lone restraining leg.
    for i, mm in changes:
        c["stations"][i] += mm
    t = c["options"]["tie"]
    minimum = (2 + len({name for name, line in c["crosses"]})) * t
    if any(b - a < minimum - 1e-6 for a, b in zip(c["stations"], c["stations"][1:])):
        raise ValueError("Sin espacio para mover el cerco")
    list(stack.detail.cross_levels(c))


def end_path(c, bar, end, spec):
    group, d, x, y = bar
    if "head" in spec:
        return [(x, y, c["length"] + spec["reach"] if end else -spec["reach"])]
    return bend(c, bar, end, spec["reach"], spec["angle"] * ((x > c["width"] / 2) - (x < c["width"] / 2)))


def beam_end(c, bar, end):
    return end_path(c, bar, end, c["options"]["joint"]["ends"][int(end)][bar[0]])


def install_beam(c, recipe):
    from .steel_shapes import hoop

    o = c["options"]
    if not o["hooked"] or o["lap"] or o["physical"]:
        raise ValueError("Conserva los empalmes y revisa cierres de la viga")
    up, down = recipe["up"], recipe["down"]
    if min(up, down) < 0 or max(up, down) > 0.2 * c["depth"]:
        raise ValueError("Cambio de capa fuera de alcance")
    ring, c["lifts"] = hoop(c["width"], c["depth"] - up - down, o)
    c["ring"] = [[x, y + up] for x, y in ring]
    c["bars"] = [(label, d, x, y + (up if label == "Inferior" else -down)) for label, d, x, y in c["bars"]]
    c["clearance"] = min(
        dist(b[2:], a[2:]) - (b[1] + a[1]) / 2 for i, b in enumerate(c["bars"]) for a in c["bars"][:i]
    )
    c["devices"] = []
    for end, rows in enumerate(recipe["ends"]):
        for bar in c["bars"]:
            label, d, x, y = bar
            spec = rows[label]
            if size := spec.get("head"):
                z = beam_end(c, bar, end)[0][2]
                c["devices"].append(
                    (
                        "Cabeza de viga",
                        size["outer"],
                        [(x, y, z), (x, y, z + (1 if end else -1) * size["thickness"])],
                        d,
                    )
                )


def beam_closure(c):
    q = c["options"]["joint"]
    o = c["options"].copy()
    o.pop("joint")
    return stack.closure(
        dict(
            c,
            options=o,
            depth=c["depth"] - q["up"] - q["down"],
            ring=[[x, y - q["up"]] for x, y in c["ring"]],
            bars=[(label, d, x, y - q["up"]) for label, d, x, y in c["bars"]],
        )
    )


def sleeve_data(d, c, settings):
    if "products" in settings:
        item = settings["products"][("acoplador", d)]
        settings = dict(
            sleeve_d=item["exteriorMM"],
            sleeve_l=item["largoMM"],
            fu=item["fuMPa"],
            capacity=item["resistenciaKN"],
            ref=item["fabricante"] + " · " + item["referencia"],
        )
    outer = settings.get("sleeve_d", 0) or ceil(1.9 * d)
    length = settings.get("sleeve_l", 0) or 4 * d
    fu = settings.get("fu", 630)
    capacity = settings.get("capacity", 0)
    if (
        not d < outer
        or length < 2 * d
        or fu < checks.FY
        or (capacity and capacity < checks.area(d) * max(1.25 * checks.FY, fu) / 1000)
    ):
        raise ValueError("Dimensiones o resistencia insuficientes del acoplador tipo 2")
    if min(min(x, y, c["width"] - x, c["depth"] - y) - outer / 2 for _, _, x, y in c["bars"]) < c["cover"]:
        raise ValueError("El acoplador invade el recubrimiento")
    return dict(outer=outer, length=length, fu=fu, capacity=capacity, ref=settings.get("ref", "")[:150])


def envelope(cages):
    return np.vstack([a for c in cages for a in (paths(c), equipment(c))] + [np.empty((0, 7))])


def clear_devices(group, new, others, clear):
    # Exclude each device's own axial bar, but keep every other segment.
    devices = np.vstack([equipment(new[p["name"]]) for p in group])
    for i, item in enumerate(devices):
        if Obstacles(devices[:i]).blocks(item[None, :], clear):
            return False
    for p in group:
        c = new[p["name"]]
        for item in equipment(c):
            a = others.s
            same = (np.abs(a[:, :2] - item[:2]) < 1e-5).all(1) & (np.abs(a[:, 3:5] - item[:2]) < 1e-5).all(
                1
            )
            if Obstacles(a[~same]).blocks(item[None, :], clear):
                return False
    return True


def fit_stack(parts, group, cages, stock, auto_foot, settings, slabs):
    base = group[0]["name"]
    first = cages[base]
    d = first["options"]["vertical_d"]
    info = dict(clear=settings.get("clear", 1))
    commercial = "products" in settings
    original = first["options"].get("joint", {})
    if commercial:
        stock = first["options"]["stack"]["stock"]
    use_coupler = "coupler" in original if commercial else settings.get("mechanical")
    if use_coupler:
        info["coupler"] = sleeve_data(d, first, settings)
    new = stack.candidate(parts, group, cages, stock, auto_foot, info)
    if "coupler" in info and not new[base]["options"]["stack"]["cuts"]:
        info.pop("coupler")
        new = stack.candidate(parts, group, cages, stock, auto_foot, info)
    clear = settings.get("clear", 1)
    lo = np.asarray(group[0]["lo"]) * 1000
    hi = np.asarray(group[-1]["hi"]) * 1000
    local = slabs.within(lo - 10, hi + 10)
    obs = Obstacles(np.vstack([local.s, *[paths(c) for c in new.values()]]))
    if not clear_devices(group, new, obs, clear):
        raise ValueError("El manguito interfiere con el armado. Revisa diámetro y largo.")
    last = group[-1]
    c = new[last["name"]]
    zones = checks.intervals(last, 2, [b for b in parts if b["kind"] == "IfcBeam"])
    depth = max([0] + [c["length"] - x for x, y, _ in zones if x < c["length"] <= y + 1e-5])
    free = depth - c["cover"]
    fc = last.get("fc", 28)
    head = head_size(
        d, settings if commercial else dict(head_d=settings.get("top_d"), head_t=settings.get("top_t"))
    )
    if (
        not head
        or (commercial and "top" not in original)
        or not settings.get("heads", True)
        or not 0 < free < max(300, checks.required_lap(c, fc) / 1.3)
        or c["clearance"] < 4 * d
        or d > 36
        or head["outer"] ** 2 < 5 * d * d
        or min(min(x, y, c["width"] - x, c["depth"] - y) for _, _, x, y in c["bars"]) - head["outer"] / 2
        < max(2 * d, c["cover"])
    ):
        return new
    # Search a common bearing plane below roof reinforcement and within the joint.
    for drop in range(0, int(free - head["thickness"] - head_need(d, fc)) + 1, 3):
        joint = dict(info, top=dict(head, drop=drop))
        proposal = {p["name"]: steel.layout(p, dict(new[p["name"]]["options"], joint=joint)) for p in group}
        if clear_devices(group, proposal, obs, clear):
            return proposal
    return new


def supports(beam, parts, cages):
    k = beam["axis"]
    pair = []
    for side, face in (("lo", "hi"), ("hi", "lo")):
        found = [
            p
            for p in parts
            if p["kind"] == "IfcColumn"
            and abs(beam[side][k] - p[face][k]) < 1e-6
            and all(
                p["lo"][j] - 1e-6 <= beam["lo"][j] and p["hi"][j] + 1e-6 >= beam["hi"][j]
                for j in (1 - k, 2)
            )
        ]
        if len(found) != 1 or "pieces" not in cages.get(found[0]["name"], {}):
            return []
        pair.append(found[0])
    return pair


def end_lines(c, bar, end, spec):
    line = end_path(c, bar, end, spec)
    paths = [(bar[1], global_line(c, [(*bar[2:], c["length"] if end else 0), *line]))]
    if head := spec.get("head"):
        x, y, z = line[-1]
        paths.append(
            (head["outer"], global_line(c, [line[-1], (x, y, z + (1 if end else -1) * head["thickness"])]))
        )
    return segments(paths)


def row_lines(c, bars, end, spec):
    return np.vstack([end_lines(c, b, end, spec) for b in bars])


def in_core(lines, q, axis, cover):
    # Both ends of each straight or discretized arc segment must remain in the support.
    xyz = lines[:, :6].reshape(-1, 3)
    lo = np.asarray(q["origin"]) * 1000
    hi = lo + [q["width"], q["depth"], q["length"]]
    return all(
        xyz[:, j].min() >= lo[j] + cover - 0.001 and xyz[:, j].max() <= hi[j] - cover + 0.001
        for j in (2, 1 - axis)
    )


def row_candidates(c, bars, end, p, q, settings):
    k = c["axis"]
    w = q["width"] if k == 0 else q["depth"]
    far = w - q["cover"]
    d = bars[0][1]
    t = q["options"]["tie"]
    fc = p.get("fc", 28)
    # Hooks stay against the far confined face, even with the bend plane rotated.
    required = checks.hook_length(d, fc)
    for angle in (0, 20, 24, 28, 32):
        for offset in (d / 2, 1, d - 1):
            reach = far - t - offset
            if reach < required:
                continue
            spec = dict(reach=reach, angle=angle)
            lines = row_lines(c, bars, end, spec)
            if in_core(lines, q, k, q["cover"] + d / 2):
                yield spec, lines
    if not settings.get("heads", True) or d > 36:
        return
    size = head_size(d, settings)
    if (
        not size
        or size["outer"] ** 2 < 5 * d * d
        or min((b[2] - a[2] for a, b in zip(bars, bars[1:])), default=0) < max(5 * d, size["outer"] + 1)
    ):
        return
    for inset in (0.18 * w, 0.22 * w, 0.26 * w, 0.30 * w):
        reach = int(w - inset - size["thickness"])
        if reach < head_need(d, fc) or inset < q["cover"]:
            continue
        spec = dict(reach=reach, head=size)
        lines = row_lines(c, bars, end, spec)
        if in_core(lines, q, k, max(2 * d, q["cover"]) + size["outer"] / 2):
            yield spec, lines


def row(c, label, shift):
    return [(l, d, x, y + (shift if l == "Inferior" else -shift)) for l, d, x, y in c["bars"] if l == label]


def layer(c, label, shift, pair, cages, obs, settings, prior=None):
    clear = settings.get("clear", 1)
    bars = row(c, label, shift)
    chosen = []
    for end, p in enumerate(pair):
        q = cages[p["name"]]
        near = obs[p["name"]]
        # Every permitted detail has a straight entry. Reject blocked lanes once.
        d = bars[0][1]
        embed = min(
            head_need(d, p.get("fc", 28)),
            checks.hook_length(d, p.get("fc", 28)) - (4 if d <= 25 else 5) * d,
        )
        if embed > 0:
            entry = row_lines(c, bars, end, dict(head={"outer": d, "thickness": 0}, reach=embed))
            if near.blocks(entry, clear) or (prior and prior[end].blocks(entry, clear)):
                return None
        for spec, lines in row_candidates(c, bars, end, p, q, settings):
            if prior and prior[end].blocks(lines, clear):
                continue
            if not near.blocks(lines, clear):
                chosen.append((spec, lines))
                break
        else:
            return None
    return chosen


def scene_obstacles(parts, cages, included, slabs, hosts=None):
    fixed = [c for n, c in cages.items() if c["kind"] in ("Viga", "Nervio") and n not in included]
    other = Obstacles(envelope(fixed))
    scenes = {}
    for p in parts:
        n = p["name"]
        if (
            (hosts is not None and n not in hosts)
            or p["kind"] != "IfcColumn"
            or "pieces" not in cages.get(n, {})
        ):
            continue
        group = cages[n]["options"]["stack"]["names"]
        lo = np.array(p["lo"]) * 1000 - 30
        hi = np.array(p["hi"]) * 1000 + 30
        solids = Obstacles(envelope([cages[name] for name in group])).within(lo, hi)
        scenes[n] = Obstacles(np.vstack((solids.s, other.within(lo, hi).s, slabs.within(lo, hi).s)))
    return scenes


def zones(parts, cages, names, pairs, slabs, settings):
    columns = {p["name"]: p for n in names for p in pairs[n]}
    fixed = scene_obstacles(parts, cages, names, slabs, columns)
    local = {}
    for n, p in columns.items():
        low = np.asarray(p["lo"]) * 1000 - 30
        high = np.asarray(p["hi"]) * 1000 + 30
        low[2] = min(1000 * cages[key]["origin"][2] - 40 - settings.get("clear", 1) for key in names)
        local[n] = fixed[n].within(low, high)
    return local


def choose_rows(cages, names, pairs, local, label, settings, previous):
    clear = settings.get("clear", 1)
    base = {n: cages[n] for n in names}
    cache = {}

    def sample(n, shift):
        if (n, shift) not in cache:
            obstacles = [previous[p["name"]] for p in pairs[n]] if previous else None
            cache[n, shift] = layer(base[n], label, shift, pairs[n], cages, local, settings, obstacles)
        return cache[n, shift]

    for first in (1, 0):
        selected = {}
        used = {}
        for k in (first, 1 - first):
            subset = sorted(n for n in names if base[n]["axis"] == k)
            if not subset:
                continue
            max_shift = min(int(0.2 * base[n]["depth"]) for n in subset)
            for shift in range(0, max_shift + 1, 4):
                staged = {}
                obs = used.copy()
                for n in subset:
                    choice = sample(n, shift)
                    if not choice:
                        break
                    for p, (_, lines) in zip(pairs[n], choice):
                        host = p["name"]
                        if host in obs and obs[host].blocks(lines, clear):
                            break
                        obs[host] = Obstacles(np.vstack((obs[host].s, lines)) if host in obs else lines)
                    else:
                        staged[n] = (shift, choice)
                        continue
                    break
                else:
                    selected.update(staged)
                    used = obs
                    break
            else:
                break
        if len(selected) == len(names):
            return selected, used
    return None, None


def fit_level(parts, cages, names, pairs, slabs, settings):
    from .steel_shapes import centrelength

    # Coordinate both beam axes. Keep the original pitch unless no pair of lanes fits.
    byname = {p["name"]: p for p in parts}
    columns = {p["name"] for n in names for p in pairs[n]}
    clean = dict(cages)
    for n in names:
        o = cages[n]["options"].copy()
        o.pop("joint", None)
        clean[n] = steel.layout(byname[n], o)
    for delta in (0, -6, -10, 6):
        new = dict(clean)
        try:
            for n in columns:
                c = clean[n]
                o = dict(c["options"])
                opt = dict(o.get("joint", {}))
                opt.pop("adjust", None)
                if delta:
                    # Pick the set immediately below the top beam row.
                    if len(c["stations"]) < 4:
                        raise ValueError("Estribos insuficientes")
                    opt["adjust"] = [[-2, delta]]
                if opt:
                    o["joint"] = opt
                else:
                    o.pop("joint", None)
                new[n] = steel.layout(byname[n], o)
                if delta:
                    r = checks.Review(n)
                    checks.member(
                        r, byname[n], new[n], [byname[k] for k in names], new, byname[n].get("fc", 28)
                    )
                    if any(i["state"] == "FUERA" for i in r.rows):
                        raise ValueError("Paso del cerco")
            local = zones(parts, new, names, pairs, slabs, settings)
            upper, occupied = choose_rows(new, names, pairs, local, "Superior", settings, None)
            if not upper:
                continue
            lower, _ = choose_rows(new, names, pairs, local, "Inferior", settings, occupied)
            if not lower:
                continue
            for n in names:
                ends = [{"Superior": upper[n][1][i][0], "Inferior": lower[n][1][i][0]} for i in (0, 1)]
                rec = dict(ends=ends, up=lower[n][0], down=upper[n][0], clear=settings.get("clear", 1))
                beam = steel.layout(byname[n], dict(new[n]["options"], joint=rec))
                limit = min(new[p["name"]]["options"]["stack"]["stock"] for p in pairs[n])
                if any(centrelength(line) > limit + 1e-5 for _, _, line in stack.detail.longitudinal(beam)):
                    raise ValueError("Largo comercial insuficiente")
                new[n] = beam
            return {n: new[n] for n in set(names) | columns}
        except ValueError:
            continue
    return {}


def levels(parts, cages, allowed):
    pairs = {}
    groups = {}
    for p in parts:
        n = p["name"]
        if n not in allowed or p["kind"] != "IfcBeam" or n not in cages:
            continue
        c = cages[n]
        if c["kind"] != "Viga" or c["options"]["lap"] or not c["lifts"]:
            continue
        support = supports(p, parts, cages)
        if len(support) != 2 or any(s["name"] not in allowed for s in support):
            continue
        pairs[n] = support
        groups.setdefault(round(p["hi"][2], 4), set()).add(n)
    return pairs, groups


def check_end(r, c, bars, end, col, support):
    label, d, *_ = bars[0]
    title = ("fin" if end else "inicio") + " " + label.lower()
    spec = c["options"]["joint"]["ends"][int(end)][label]
    ref = "NEC-SE-HM 4.2.7 · ACI 18.8"
    fc = col.get("fc", 28)
    start = len(r.rows)
    if not support or "pieces" not in support:
        r.pending(title, ref, "Revisa el apoyo y su armado continuo.")
    else:
        head = spec.get("head")
        if head:
            review_head(r, title, d, head, spec["reach"], fc, len(bars))
        else:
            paths = [beam_end(c, b, end) for b in bars]
            r.bound(
                "Cola 90° · " + title,
                "ACI 25.3",
                min(dist(line[-1], line[-2]) for line in paths),
                12 * d,
                minimum=True,
            )
            r.bound(
                "Radio exterior · " + title,
                ref,
                min(abs(line[0][2] - line[-1][2]) + d / 2 for line in paths),
                (4 if d <= 25 else 5) * d,
                minimum=True,
            )
            r.bound("ldh · " + title, ref, spec["reach"], checks.hook_length(d, fc), minimum=True)
        # Recheck against current support dimensions and concrete, including side cover and the far face.
        valid = any(
            q == spec
            for q, _ in row_candidates(
                c,
                bars,
                end,
                col,
                support,
                dict(head_d=head["outer"], head_t=head["thickness"]) if head else {},
            )
        )
        r.check("Núcleo · " + title, ref, valid, f"Proyección {spec['reach']} mm · {col['name']}.")
    for item in r.rows[start:]:
        item["support"] = col["name"]


def review(parts, cages, rows):
    active = {n for n, c in cages.items() if c["kind"] == "Viga" and "joint" in c["options"]}
    if not active and not any(c.get("devices") for c in cages.values()):
        return
    slabs = Obstacles(envelope([c for c in cages.values() if c["kind"] == "Losa"]))
    fixed = scene_obstacles(parts, cages, active, slabs)
    unchanged = envelope(
        [c for n, c in cages.items() if c["kind"] in ("Viga", "Nervio") and n not in active]
    )
    used = {}
    for p in parts:
        n = p["name"]
        if n not in active:
            continue
        r = checks.Review(n)
        c = cages[n]
        pair = supports(p, parts, cages)
        recipe = c["options"]["joint"]
        clear = recipe["clear"]
        if not pair:
            r.check("Encuentro", stack.JOINT, False, "Revisa las caras y la continuidad de ambas columnas.")
        for end, q in enumerate(pair):
            host = q["name"]
            for label, spec in recipe["ends"][end].items():
                bars = row(c, label, 0)
                lines = row_lines(c, bars, end, spec)
                clash = fixed[host].blocks(lines, clear)
                for previous, gap, record in used.get(host, []):
                    if previous.blocks(lines, max(clear, gap)):
                        clash = True
                        record.update(state="FUERA", detail=f"Interferencia con {n} en {host}.")
                title = ("fin" if end else "inicio") + " " + label.lower()
                r.check(
                    "Cruces · " + title,
                    stack.JOINT,
                    not clash,
                    f"{host} · holgura de cálculo {clear:g} mm · "
                    + ("interferencia" if clash else "sin intersección"),
                )
                record = r.rows[-1]
                record.update(support=host, anchorKind="head" if "head" in spec else "hook", bars=len(bars))
                used.setdefault(host, []).append((Obstacles(lines), clear, record))
        rows.extend(r.rows)
    for group in stack.stacks(parts):
        names = [p["name"] for p in group]
        if not all(n in cages for n in names) or not any(cages[n].get("devices") for n in names):
            continue
        # Repeat device checks after relocating ties. Beam rows were checked against all devices above.
        obs = Obstacles(np.vstack([slabs.s, unchanged, *[paths(cages[n]) for n in names]]))
        r = checks.Review(names[0])
        r.check(
            "Dispositivos · jaula y losa",
            stack.JOINT,
            clear_devices(group, cages, obs, cages[names[0]]["options"].get("joint", {}).get("clear", 1)),
            "Envolventes de montaje frente a barras, cercos y trabas.",
        )
        rows.extend(r.rows)


def summary(names, cages, rows):
    anchors = [r for r in rows if r.get("anchorKind") and r["support"] in names]
    devices = [label for n in names for label, *_ in cages[n].get("devices", ())]
    if not devices and not anchors:
        return {}
    return dict(
        joint=dict(
            beamHeads=sum(r["bars"] for r in anchors if r["anchorKind"] == "head"),
            hooks=sum(r["bars"] for r in anchors if r["anchorKind"] == "hook"),
            rows=len(anchors),
            clashes=sum(r["state"] != "OK" for r in anchors),
            topHeads=devices.count("Cabeza de columna"),
            couplers=devices.count("Acoplador"),
        )
    )


def components(groups, pairs):
    # A blocked joint should not stop unrelated frames at the same elevation.
    for z, names in sorted(groups.items()):
        linked = {}
        for n in names:
            for p in pairs[n]:
                linked.setdefault(p["name"], set()).add(n)
        remaining = set(names)
        while remaining:
            seed = min(remaining)
            queue = [seed]
            batch = set()
            while queue:
                n = queue.pop()
                if n not in remaining:
                    continue
                remaining.remove(n)
                batch.add(n)
                for p in pairs[n]:
                    queue.extend(linked[p["name"]] - batch)
            yield z, batch


def search(model, cages, stock, auto_foot, selection, locked, settings):
    """Build a detached candidate. Only fully selected, editable lines may participate."""
    parts = model["parts"]
    before = checks.audit(model, cages)
    new = dict(cages)
    skipped = {}
    attempts = 0
    eligible = set()
    slabs = Obstacles(envelope([c for c in cages.values() if c["kind"] == "Losa"]))
    for group in stack.stacks(parts):
        names = [p["name"] for p in group]
        if selection is not None and selection.isdisjoint(names):
            continue
        attempts += 1
        yield 1, attempts, "Remates y continuidad · " + names[0]
        try:
            for n in names:
                if n in locked:
                    raise ValueError(n + " · " + locked[n])
                if selection is not None and n not in selection:
                    raise ValueError("Selecciona la línea completa, incluida " + n)
            stack.connected(group, cages)
            changes = fit_stack(parts, group, cages, stock, auto_foot, settings, slabs)
            new.update(changes)
            eligible.update(names)
        except ValueError as exc:
            skipped[names[0]] = str(exc)
    if not attempts:
        raise ValueError("Selecciona las líneas de columnas completas junto con las vigas.")
    beams = {n for n, c in cages.items() if c["kind"] == "Viga" and (selection is None or n in selection)}
    pairs, groups = levels(parts, new, eligible | (beams - set(locked)))
    for n in sorted(beams - set(pairs)):
        skipped[n] = (
            locked.get(n)
            or "Revisa los dos apoyos a cara, la selección, los empalmes y los ganchos de esta viga."
        )
    for z, names in components(groups, pairs):
        attempts += 1
        yield 2, attempts, f"Retornos de {len(names)} vigas · cota {z:g} m"
        changes = fit_level(parts, new, names, pairs, slabs, settings)
        if not changes:
            for n in sorted(names):
                skipped[n] = (
                    "No caben todas las filas con el armado y largo disponibles. Revisa holguras y dispositivos."
                )
        new.update(changes)
    yield 3, attempts, "Recalculando capacidad, anclajes e interferencias"
    if skipped and "products" in settings:
        name = sorted(skipped)[0]
        raise ValueError(name + " · " + skipped[name])
    stack.validate(parts, new)
    return stack.finish_plan(
        model, cages, new, stock, auto_foot, before, attempts, skipped, "Rediseño de nudos"
    )
